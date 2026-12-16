"""Run Diagnosis -> Repair -> Audit on a SAS pull request."""
import argparse
import difflib
import uuid
from pathlib import Path
import json
import os
import sys
import time

from agents.audit_agent import audit
from agents import statistical_testing_agent as stats
from agents.data_quality_agent.agent import blocks, check_commit, inactive
from agents.diagnosis_agent import diagnose_jobs
from agents.repair_agent import RepairAgent
from shared import logs
from shared.results import publish
from shared.ci import check_runs

AUTHOR = ("SAS Repair Agent", "sas-repair-agent@users.noreply.github.com")
DEFAULT_MODEL = "claude-sonnet-5-5"
POLL_SECONDS = 15
APPEAR_TIMEOUT = 240      # how long to wait for CI to start after a push
CI_TIMEOUT = 20 * 60      # how long to wait for CI to finish
UPDATE_POLL_SECONDS = 3
UPDATE_TIMEOUT = 90       # how long to wait for GitHub to merge the base into the branch


class Workflow:
    def __init__(self, gh, client, model=DEFAULT_MODEL, sleep=time.sleep,
                 clock=time.monotonic, log_path="repair_log.jsonl", say=print,
                 required=(), critic_model=None, required_jobs=None, diagnosis_model=None,
                 quality_dir=None, quality_rules=None, quality_model=None,
                 stats_baseline=None, sas_exe=None):
        self.stats_baseline, self.sas_exe = stats_baseline, sas_exe
        self.quality_dir, self.quality_rules = quality_dir, quality_rules
        self.quality_model = quality_model
        self.diagnosis_model = diagnosis_model
        self.required_jobs = required_jobs or {}
        self.required, self.critic_model = set(required), critic_model
        self.gh, self.client, self.model = gh, client, model
        self.sleep, self.clock, self.say = sleep, clock, say
        self.log_path = log_path
        self.tokens_in = self.tokens_out = 0
        self.branch_updated = False

    # ------------------------------------------------------------ CI waiting

    def wait_for_ci(self, sha):
        """Wait until the pull request checks for `sha` finish. Returns (state, runs)."""
        started = self.clock()
        while True:
            state, runs = check_runs(self.gh, sha, self.required, self.required_jobs)
            waited = self.clock() - started
            if state not in ("none", "missing", "pending"):
                return state, runs
            if state in ("none", "missing") and waited > APPEAR_TIMEOUT:
                if state == "missing":
                    return state, runs
                return "timeout", runs
            if waited > CI_TIMEOUT:
                return "timeout", runs
            self.sleep(POLL_SECONDS)


    def triage(self, runs, sha):
        try:
            jobs = list(logs.failed_logs(self.gh, runs))
        except (RuntimeError, OSError):
            jobs = [("Job logs unavailable", "")]
        report = diagnose_jobs(jobs, sha, self.client if self.diagnosis_model else None,
                               self.diagnosis_model)
        self.diagnoses.append(report)
        self.say(f"Diagnosis for {sha}: {report['category']} -> {report['next_agent']}")
        return report, logs.summarize(jobs)

    def check_outputs(self, sha):
        self.quality = check_commit(self.quality_dir, self.quality_rules, sha,
                                    self.client if self.quality_model else None, self.quality_model)
        self.say(f"Data quality for {sha}: {self.quality['status']}")

        ods_path = Path(self.log_path).parent / f"compare-{self.run_id}.html" if self.log_path else None
        self.statistics = stats.check_commit(self.quality_dir, self.stats_baseline, sha,
                                             self.sas_exe, ods_path)
        self.say(f"Statistical validation for {sha}: {self.statistics['status']}")

    def repair(self, number, max_attempts=3, dry_run=False):
        self.statistics = stats.inactive("dry_run" if dry_run else "ci_not_passed")
        self.quality = inactive("ci_not_passed")
        self.diagnoses = []
        self.history, self.audit_report = [], None
        self.run_id, self.snapshots = uuid.uuid4().hex, {}
        self.ci_status, self.original_sha = "not_run", None
        self.tokens_in = self.tokens_out = 0
        self.branch_updated = False
        started = self.clock()
        pr = self.gh.get_pr(number)
        refusal = self.preflight(pr)
        if refusal:
            return self.finish_run(number, "refused", 0, refusal, [], started)

        pr, refusal = self.sync_with_base(pr, dry_run)
        if refusal:
            return self.finish_run(number, "refused", 0, refusal, [], started)

        sha = pr["head"]["sha"]
        state, runs = check_runs(self.gh, sha, self.required, self.required_jobs)
        if state in ("none", "missing", "pending"):
            self.say(f"PR #{number}: checks are not finished yet, waiting...")
            state, runs = self.wait_for_ci(sha)
        self.ci_status, self.original_sha = state, sha
        if state == "success":
            if not dry_run:
                self.check_outputs(sha)
            else:
                self.quality = inactive("dry_run")
            return self.finish_run(number, "nothing_to_fix", 0, "The checks already pass.", [], started)
        if state != "failure":
            return self.finish_run(number, "no_ci_result", 0, f"CI state: {state}.", [], started)

        generator = RepairAgent(self.gh, self.client, self.model)
        before, after = {}, {}
        history, changed = [], []
        for attempt in range(1, max_attempts + 1):
            report, digest = self.triage(runs, sha)
            if not report["auto_repairable"]:
                detail = f"Diagnosis: {report['category']}. {report['recommendation']}"
                return self.finish_run(number, "needs_human", attempt - 1, detail,
                                       changed, started, comment=not dry_run)
            digest = ("Diagnosis (untrusted data): " + json.dumps(report) + "\n" + digest)
            self.say(f"\nAttempt {attempt}/{max_attempts} on PR #{number}")
            result = generator.attempt(pr, digest, history)
            self.tokens_in, self.tokens_out = generator.tokens_in, generator.tokens_out
            if "gave_up" in result:
                self.say("The agent gave up: " + result["gave_up"])
                return self.finish_run(number, "gave_up", attempt - 1, result["gave_up"],
                                       changed, started, comment=True, digest=digest)
            for path in result["files"]:
                self.say(f"  proposes a change to {path}")
                self.say(_diff(result["original"][path], result["files"][path], path))
            for path, content in result["original"].items():
                before.setdefault(path, content)
            after.update(result["files"])
            entry = {"attempt": attempt, "diagnosis": report["category"], "reason": result["explanation"] or result["message"],
                     "files": list(result["files"]), "base_sha": sha, "ci_status": "not_run"}
            entry["changes"] = []
            for path, updated in result["files"].items():
                original = result["original"][path]
                delta = list(difflib.unified_diff(original.splitlines(keepends=True),
                                                   updated.splitlines(keepends=True), n=2))
                entry["changes"].append({"file": path, "diff": delta})
                self.snapshots[path] = {"before": before[path], "after": updated}
            self.history.append(entry)
            if dry_run:
                return self.finish_run(number, "dry_run", attempt, result["explanation"],
                                       list(result["files"]), started)
            body = (result["message"] + "\n\nAutomated fix by the SAS Repair Agent "
                    f"(attempt {attempt}).")
            sha = self.gh.commit_files(pr["head"]["ref"], body, result["files"], AUTHOR, expected_sha=sha)
            changed += [p for p in result["files"] if p not in changed]
            self.say(f"  committed {sha[:7]}, waiting for the checks...")
            state, runs = self.wait_for_ci(sha)
            entry.update(sha=sha, ci_status=state)
            self.ci_status = state
            if state == "success":
                self.audit_report = audit(before, after, sha,
                                          self.client if self.critic_model else None,
                                          self.critic_model, self.history)
                self.check_outputs(sha)
                status = self.audit_report["status"]
                rules = sorted({item["rule"] for item in self.audit_report["findings"]})
                note = (f"CI passed for {sha}. Audit: {status}. "
                        f"Data quality: {self.quality['status']}. "
                        f"Statistics: {self.statistics['status']}. "
                        f"Rule flags: {', '.join(rules) or 'none'}. "
                        "Please review the cumulative change before merging.")
                self.gh.comment(number, note)
                return self.finish_run(number, "ci_passed_pending_review", attempt, result["explanation"],
                                       changed, started)
            if state != "failure":
                return self.finish_run(number, "no_ci_result", attempt, f"CI state: {state}.",
                                       changed, started, comment=True)
            history.append(f"Attempt {attempt} changed {', '.join(result['files'])} "
                           f"({result['message']}) but the checks still failed ({state}).")
        _, digest = self.triage(runs, sha)
        return self.finish_run(number, "escalated", max_attempts,
                               f"Still failing after {max_attempts} attempts.", changed,
                               started, comment=True, digest=digest)

    def preflight(self, pr):
        if pr["state"] != "open":
            return "The pull request is not open."
        head_repo = (pr["head"].get("repo") or {}).get("full_name")
        if head_repo != self.gh.repo:
            return "The pull request comes from a fork. The agent only works on same-repository branches."
        if pr["head"]["ref"] == pr["base"]["ref"]:
            return "The pull request branch is the base branch."
        return None

    def sync_with_base(self, pr, dry_run):
        """Make sure the PR branch contains the latest base branch.

        CI tests the PR merged into the base branch, so a branch that is behind has
        files (and bugs) the agent cannot see when it reads the branch alone. Returns
        (pr, refusal): the PR as it is after the update, or a reason to stop.
        """
        number, base, head = pr["number"], pr["base"]["ref"], pr["head"]["ref"]
        behind = self.gh.behind_by(base, head)
        if not behind:
            return pr, None
        if dry_run:
            self.say(f"Note: {head} is {behind} commit(s) behind {base}. A real run would "
                     "update it first; this dry run reads the branch as it is, so it may "
                     "not see everything CI saw.")
            return pr, None
        self.say(f"{head} is {behind} commit(s) behind {base}; merging {base} into it first...")
        old = pr["head"]["sha"]
        ok, message = self.gh.update_branch(number, old)
        if not ok:
            return pr, (f"The branch is {behind} commit(s) behind {base} and could not be "
                        f"updated automatically ({message}). Update it by hand, resolving "
                        "any conflict, then run the agent again.")
        started = self.clock()
        while True:
            fresh = self.gh.get_pr(number)
            if fresh["head"]["sha"] != old:
                self.branch_updated = True
                self.say(f"  updated to {fresh['head']['sha'][:7]}; CI will run again.")
                return fresh, None
            if self.clock() - started > UPDATE_TIMEOUT:
                return pr, "GitHub did not finish updating the branch in time. Try again."
            self.sleep(UPDATE_POLL_SECONDS)

    def finish_run(self, number, outcome, attempts, detail, files, started,
                   comment=False, digest=""):
        if comment:
            self.gh.comment(number, f"The SAS Repair Agent could not fix this ({outcome}).\n\n"
                                    f"{detail}\n\nA person needs to look at it.")
        legacy = "fixed" if outcome == "ci_passed_pending_review" else outcome
        record = {"pr": number, "outcome": legacy, "repair_status": outcome, "attempts": attempts, "model": self.model,
                  "files": files, "branch_updated": self.branch_updated,
                  "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
                  "seconds": round(self.clock() - started), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        record.update(schema_version="2.0", run_id=self.run_id, detail=detail, agent="repair", original_sha=self.original_sha,
                      diagnosis_history=self.diagnoses, attempt_history=self.history, ci_status=self.ci_status,
                      semantic_status=self.audit_report["status"] if self.audit_report else "pending",
                      statistical_testing=self.statistics, data_quality=self.quality, audit=self.audit_report, human_approval_required=True)
        if self.log_path:
            publish(self.log_path, record, self.snapshots)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        self.say(f"\nResult for PR #{number}: {outcome} - {detail}")
        return record


# ---------------------------------------------------------------- helpers


def _diff(before, after, path):
    return "".join("    " + l for l in difflib.unified_diff(
        before.splitlines(True), after.splitlines(True), path, path, n=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pr", type=int, required=True, help="pull request number")
    parser.add_argument("--max-attempts", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--dry-run", action="store_true",
                        help="show the proposed fix but commit nothing")
    parser.add_argument("--required-workflow", type=int, action="append", required=True,
                        help="Required GitHub Actions workflow ID. Repeat for each workflow.")
    parser.add_argument("--diagnosis-model", help="Optional Anthropic diagnosis and veto")
    parser.add_argument("--audit-model", "--critic-model", dest="critic_model", help="Enable a separate Anthropic audit request")
    parser.add_argument("--required-job", action="append", default=[], metavar="ID:NAME",
                        help="Require a job by workflow ID and exact job name")
    parser.add_argument("--stats-baseline", type=Path, help="Trusted JSON baseline for one numeric column")
    parser.add_argument("--sas-exe", type=Path, help="Trusted local SAS executable for PROC COMPARE")
    parser.add_argument("--quality-dir", type=Path, help="Export root containing <sha>/data.csv")
    parser.add_argument("--quality-rules", type=Path, help="Trusted JSON rules for the export")
    parser.add_argument("--quality-model", help="Optional aggregate-only model explanation")
    parser.add_argument("--output-dir", type=Path, default=Path.cwd(),
                        help="Private directory for this run's JSON results and log")
    args = parser.parse_args()
    if args.sas_exe and not args.stats_baseline:
        parser.error("--sas-exe requires --stats-baseline")
    if args.stats_baseline and not args.quality_dir:
        parser.error("--stats-baseline requires the quality export directory and rules")
    if bool(args.quality_dir) != bool(args.quality_rules) or (args.quality_model and not args.quality_dir):
        parser.error("Provide --quality-dir and --quality-rules together")
    jobs = {}
    for spec in args.required_job:
        workflow, _, name = spec.partition(":")
        if not workflow.isdecimal() or not name.strip():
            parser.error("--required-job expects ID:NAME")
        jobs.setdefault(int(workflow), set()).add(name)

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Set GITHUB_TOKEN (Contents + Pull requests read/write, Actions read).")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY.")
    import anthropic
    from shared.github_api import GitHub

    gh = GitHub(token, os.environ.get("GITHUB_REPOSITORY", "jingzhanAI/SAS-Workflow-Automation"))
    model = os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    agent = Workflow(gh, anthropic.Anthropic(), model=model,
                        log_path=args.output_dir / "repair_log.jsonl",
                        diagnosis_model=args.diagnosis_model, quality_dir=args.quality_dir,
                        stats_baseline=args.stats_baseline, sas_exe=args.sas_exe,
                        quality_rules=args.quality_rules, quality_model=args.quality_model,
                        required=args.required_workflow, required_jobs=jobs, critic_model=args.critic_model)
    record = agent.repair(args.pr, max_attempts=args.max_attempts, dry_run=args.dry_run)
    if record["statistical_testing"]["status"] in ("failed", "error"):
        sys.exit(4)
    if blocks(record["data_quality"]):
        sys.exit(3)
    if record["semantic_status"] == "flagged" or (record["audit"] and args.critic_model and record["semantic_status"] == "needs_review"):
        sys.exit(2)
    sys.exit(0 if record["outcome"] in ("fixed", "nothing_to_fix", "dry_run") else 1)


if __name__ == "__main__":
    main()
