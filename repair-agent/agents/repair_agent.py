#!/usr/bin/env python3
"""SAS Repair Agent: reads a failing pull request's CI logs and fixes the SAS code.

For one pull request it loops (at most --max-attempts times):

    read the failure digest -> let the model inspect the SAS files with tools
    -> stage a fix -> commit it to the PR branch -> wait for the CI result
    -> if it still fails, show the new failure to the model and try again

The model only chooses WHAT to change. Everything risky is plain Python:
which files may be edited (guardrails.py), the commit, the waiting, the retry
limit. The agent never merges: a person reviews and merges the pull request.

Setup (PowerShell):
    pip install -r agents\\requirements.txt
    $env:GITHUB_TOKEN = "github_pat_..."   # Contents + Pull requests (read/write), Actions (read)
    $env:ANTHROPIC_API_KEY = "sk-ant-..."
    $env:GITHUB_REPOSITORY = "jingzhanAI/SAS-Workflow-Automation"   # default

Usage:
    python agents\\repair_agent.py --pr 13               # fix PR #13
    python agents\\repair_agent.py --pr 13 --dry-run     # show the proposed fix, commit nothing
"""
import argparse
import difflib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guardrails  # noqa: E402
import logs  # noqa: E402

AUTHOR = ("SAS Repair Agent", "sas-repair-agent@users.noreply.github.com")
DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TURNS = 12            # model calls per attempt
POLL_SECONDS = 15
APPEAR_TIMEOUT = 240      # how long to wait for CI to start after a push
CI_TIMEOUT = 20 * 60      # how long to wait for CI to finish
UPDATE_POLL_SECONDS = 3
UPDATE_TIMEOUT = 90       # how long to wait for GitHub to merge the base into the branch

SYSTEM_PROMPT = """You are the SAS Repair Agent for a team repository of SAS programs.
A pull request has failing CI checks. Find the cause and fix it with the smallest
correct change.

How the repository works:
- Programs are numbered files in the repository root (01_prep.sas, 04_age_groups.sas, ...).
  CI runs them in file-name order in ONE SAS session, so a WORK dataset created by an
  earlier program is visible to later ones.
- Team rules checked by the lint: R2 every program starts with a /* header comment */;
  R3 no hard-coded personal paths (use e.g. %sysfunc(pathname(work)) instead); R4 every
  DATA or PROC step ends with run; or quit;; R5 a program may only read WORK datasets
  that it or an earlier-numbered program creates; R6 no operating-system commands.
- After the lint, CI really runs the programs in SAS and fails on any ERROR line in the log.

How to work:
1. Read the failure digest. Use list_files and read_file to look at the programs involved,
   including earlier programs that create the datasets and variables they use.
2. Decide the root cause from the evidence. Do not guess. Prefer fixing the code over
   working around it, and keep the change minimal. Never rename datasets, delete programs,
   or change what a program is meant to compute beyond what the fix needs.
3. Use write_file to stage the COMPLETE new content of each file you change. If a write is
   rejected, read the reason and adjust.
4. Call finish with a short commit message and a one or two sentence explanation.
5. If the failure cannot be fixed by editing these SAS programs (for example a runner or
   infrastructure problem), or you are not confident, call give_up and explain why.
Only files you can list may be edited. You cannot edit workflows, CI scripts or notes."""

TOOLS = [
    {"name": "list_files",
     "description": "List the SAS programs on the pull request branch.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "read_file",
     "description": "Read a SAS program from the branch (shows your staged edit if you made one).",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"}},
                      "required": ["path"]}},
    {"name": "write_file",
     "description": "Stage the complete new content of an existing SAS program. "
                    "Nothing is committed until you call finish.",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"},
                                     "content": {"type": "string"}},
                      "required": ["path", "content"]}},
    {"name": "finish",
     "description": "Finish this attempt: commit the staged edits.",
     "input_schema": {"type": "object",
                      "properties": {"commit_message": {"type": "string"},
                                     "explanation": {"type": "string"}},
                      "required": ["commit_message", "explanation"]}},
    {"name": "give_up",
     "description": "Stop without a fix and hand the pull request to a person.",
     "input_schema": {"type": "object",
                      "properties": {"reason": {"type": "string"}},
                      "required": ["reason"]}},
]


# ---------------------------------------------------------------- CI state


def ci_state(runs):
    """'none', 'pending', 'failure' or 'success' for the newest run of each workflow."""
    latest = {}
    for run in runs:                       # GitHub lists newest first
        if run.get("event") == "pull_request":
            latest.setdefault(run["workflow_id"], run)
    runs = list(latest.values())
    if not runs:
        return "none", []
    if any(r["status"] != "completed" for r in runs):
        return "pending", runs
    if any(r["conclusion"] in ("failure", "timed_out", "startup_failure") for r in runs):
        return "failure", runs
    return "success", runs


class RepairAgent:
    def __init__(self, gh, client, model=DEFAULT_MODEL, sleep=time.sleep,
                 clock=time.monotonic, log_path="repair_log.jsonl", say=print):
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
            state, runs = ci_state(self.gh.workflow_runs(sha))
            waited = self.clock() - started
            if state in ("success", "failure"):
                return state, runs
            if state == "none" and waited > APPEAR_TIMEOUT:
                return "timeout", runs
            if waited > CI_TIMEOUT:
                return "timeout", runs
            self.sleep(POLL_SECONDS)

    # --------------------------------------------------------------- one attempt

    def attempt(self, pr, digest, history):
        """Let the model work once. Returns a dict: files, message, explanation or gave_up."""
        branch = pr["head"]["ref"]
        files = self.gh.list_sas_files(branch)
        original, staged = {}, {}

        def current(path):
            if path in staged:
                return staged[path]
            if path not in original:
                original[path] = self.gh.read_file(path, branch) or ""
            return original[path]

        def run_tool(name, args):
            if name == "list_files":
                return "\n".join(files)
            if name in ("read_file", "write_file"):
                path = args.get("path", "")
                error = guardrails.check_path(path)
                if error:
                    return "Rejected: " + error
                if path not in files:
                    return f"Rejected: {path} does not exist on the branch."
                if name == "read_file":
                    return current(path)
                new = args.get("content", "")
                error = guardrails.check_change(current(path), new)
                if error:
                    return "Rejected: " + error
                before = current(path)
                if new == before:
                    return "No change: the content is identical."
                staged[path] = new
                diff = "".join(difflib.unified_diff(
                    before.splitlines(True), new.splitlines(True), path, path, n=1))
                return "Staged. Diff of this write:\n" + diff
            return "Unknown tool."

        prompt = (f"Pull request #{pr['number']} \"{pr['title']}\" (branch {branch}) has "
                  f"failing CI checks.\n\nFailure digest from the latest run:\n{digest}\n")
        if history:
            prompt += "\nEarlier attempts on this pull request:\n" + "\n".join(history) + "\n"
        prompt += "\nFix it with the tools. Call finish when your edit is complete."
        messages = [{"role": "user", "content": prompt}]

        for _ in range(MAX_TURNS):
            response = self.client.messages.create(
                model=self.model, max_tokens=8192, system=SYSTEM_PROMPT,
                tools=TOOLS, messages=messages)
            self.tokens_in += response.usage.input_tokens
            self.tokens_out += response.usage.output_tokens
            messages.append({"role": "assistant",
                             "content": [_block_param(b) for b in response.content]})
            calls = [b for b in response.content if b.type == "tool_use"]
            if not calls:
                text = " ".join(b.text for b in response.content if b.type == "text")
                return {"gave_up": text or "The model stopped without a fix."}
            results = []
            for call in calls:
                if call.name == "give_up":
                    return {"gave_up": call.input.get("reason", "no reason given")}
                if call.name == "finish":
                    if not staged:
                        output = "Nothing is staged. Use write_file first, or call give_up."
                    else:
                        return {"files": dict(staged),
                                "original": {p: original.get(p, "") for p in staged},
                                "message": call.input.get("commit_message", "Fix SAS CI failure"),
                                "explanation": call.input.get("explanation", "")}
                else:
                    output = run_tool(call.name, call.input)
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": output})
            messages.append({"role": "user", "content": results})
        return {"gave_up": f"No finished fix after {MAX_TURNS} model turns."}

    # ------------------------------------------------------------------- main loop

    def repair(self, number, max_attempts=3, dry_run=False):
        started = self.clock()
        pr = self.gh.get_pr(number)
        refusal = self.preflight(pr)
        if refusal:
            return self.finish_run(number, "refused", 0, refusal, [], started)

        pr, refusal = self.sync_with_base(pr, dry_run)
        if refusal:
            return self.finish_run(number, "refused", 0, refusal, [], started)

        sha = pr["head"]["sha"]
        state, runs = ci_state(self.gh.workflow_runs(sha))
        if state in ("none", "pending"):
            self.say(f"PR #{number}: checks are not finished yet, waiting...")
            state, runs = self.wait_for_ci(sha)
        if state == "success":
            return self.finish_run(number, "nothing_to_fix", 0, "The checks already pass.", [], started)
        if state != "failure":
            return self.finish_run(number, "no_ci_result", 0, f"CI state: {state}.", [], started)

        history, changed = [], []
        for attempt in range(1, max_attempts + 1):
            digest = logs.build_digest(self.gh, runs)
            self.say(f"\nAttempt {attempt}/{max_attempts} on PR #{number}")
            result = self.attempt(pr, digest, history)
            if "gave_up" in result:
                self.say("The agent gave up: " + result["gave_up"])
                return self.finish_run(number, "gave_up", attempt - 1, result["gave_up"],
                                       changed, started, comment=True, digest=digest)
            for path in result["files"]:
                self.say(f"  proposes a change to {path}")
                self.say(_diff(result["original"][path], result["files"][path], path))
            if dry_run:
                return self.finish_run(number, "dry_run", attempt, result["explanation"],
                                       list(result["files"]), started)
            body = (result["message"] + "\n\nAutomated fix by the SAS Repair Agent "
                    f"(attempt {attempt}).")
            sha = self.gh.commit_files(pr["head"]["ref"], body, result["files"], AUTHOR)
            changed += [p for p in result["files"] if p not in changed]
            self.say(f"  committed {sha[:7]}, waiting for the checks...")
            state, runs = self.wait_for_ci(sha)
            if state == "success":
                note = (f"The SAS Repair Agent fixed this in {attempt} attempt(s).\n\n"
                        f"{result['explanation']}\n\nFiles changed: {', '.join(changed)}.\n\n"
                        "Please review the change before merging.")
                self.gh.comment(number, note)
                return self.finish_run(number, "fixed", attempt, result["explanation"],
                                       changed, started)
            history.append(f"Attempt {attempt} changed {', '.join(result['files'])} "
                           f"({result['message']}) but the checks still failed ({state}).")
        digest = logs.build_digest(self.gh, runs) if runs else ""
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
        record = {"pr": number, "outcome": outcome, "attempts": attempts, "model": self.model,
                  "files": files, "branch_updated": self.branch_updated,
                  "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
                  "seconds": round(self.clock() - started), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        self.say(f"\nResult for PR #{number}: {outcome} - {detail}")
        return record


# ---------------------------------------------------------------- helpers


def _block_param(block):
    """Turn a response block back into a request block for the next model call."""
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    if block.type == "text":
        return {"type": "text", "text": block.text}
    # Thinking blocks (and any other kind) must be sent back exactly as received,
    # or the model rejects the next turn after a tool call.
    if hasattr(block, "model_dump"):
        return block.model_dump(exclude_none=True)
    return {k: v for k, v in vars(block).items() if v is not None}


def _diff(before, after, path):
    return "".join("    " + l for l in difflib.unified_diff(
        before.splitlines(True), after.splitlines(True), path, path, n=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pr", type=int, required=True, help="pull request number")
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true",
                        help="show the proposed fix but commit nothing")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Set GITHUB_TOKEN (Contents + Pull requests read/write, Actions read).")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY.")
    import anthropic
    from github_api import GitHub

    gh = GitHub(token, os.environ.get("GITHUB_REPOSITORY", "jingzhanAI/SAS-Workflow-Automation"))
    model = os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)
    agent = RepairAgent(gh, anthropic.Anthropic(), model=model)
    record = agent.repair(args.pr, max_attempts=args.max_attempts, dry_run=args.dry_run)
    sys.exit(0 if record["outcome"] in ("fixed", "nothing_to_fix", "dry_run") else 1)


if __name__ == "__main__":
    main()
