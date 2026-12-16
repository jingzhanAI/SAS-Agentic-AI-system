"""Tests for the repair agent with a fake GitHub and a fake model (no network).

Run from the repository root:  python -m unittest discover -s tests -v
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agents"))
sys.path.insert(0, os.path.dirname(ROOT))
from shared import guardrails, logs
import repair_agent  # noqa: E402

BUGGY = """/* 10_validate.sas - data quality checks (Jia) */
proc sql;
  select count(*) as n_rows,
         sum(missing(Heigth_cm)) as n_missing_height,
         sum(missing(Weight_kg)) as n_missing_weight
  from work.class_prep;
quit;
"""
FIXED = BUGGY.replace("Heigth_cm", "Height_cm")

SAS_LOG = """2026-12-11T19:01:02.123Z ##[group]Run powershell -NoProfile -File ci/run_sas.ps1
2026-12-11T19:01:03.000Z Running 3 program(s) with sas.exe ...
2026-12-11T19:01:09.000Z SAS exit code: 2
2026-12-11T19:01:09.000Z FAIL  10_validate.sas
2026-12-11T19:01:09.000Z       log line 8: ERROR: The following columns were not found in the contributing tables: Heigth_cm.
2026-12-11T19:01:09.000Z 3 program(s), 1 failed. Full log: ci_out/sas.log
2026-12-11T19:01:10.000Z ##[error]Process completed with exit code 1.
"""


def run(run_id, status="completed", conclusion="failure", workflow_id=7):
    return {"id": run_id, "workflow_id": workflow_id, "event": "pull_request",
            "status": status, "conclusion": conclusion}


class FakeGitHub:
    repo = "o/r"

    def __init__(self, files, runs_by_sha, new_sha_results=("def0001",)):
        self.files = dict(files)
        self.runs_by_sha = runs_by_sha
        self.pending_shas = list(new_sha_results)
        self.commits, self.comments = [], []
        self.behind, self.update_result, self.updates = 0, (True, "update started"), []
        self.merge_sha = "mrg0001"
        self.pr = {"number": 13, "title": "Add data quality checks", "state": "open",
                   "head": {"ref": "feature/validate", "sha": "abc0001", "repo": {"full_name": "o/r"}},
                   "base": {"ref": "main"}}

    def get_pr(self, number):
        return copy.deepcopy(self.pr)

    def behind_by(self, base, head):
        return self.behind

    def update_branch(self, number, expected_head_sha):
        self.updates.append(expected_head_sha)
        if self.update_result[0]:
            self.behind = 0
            self.pr["head"]["sha"] = self.merge_sha   # GitHub's merge commit
        return self.update_result

    def workflow_runs(self, sha):
        return self.runs_by_sha.get(sha, [])

    def jobs(self, run_id):
        return [{"id": 99, "name": "sas_run", "conclusion": "failure",
                 "steps": [{"name": "Run all SAS programs", "conclusion": "failure"}]}]

    def job_log(self, job_id):
        return SAS_LOG

    def list_sas_files(self, ref):
        return sorted(self.files)

    def read_file(self, path, ref):
        return self.files.get(path)

    def commit_files(self, branch, message, files, author, expected_sha=None):
        sha = self.pending_shas.pop(0)
        self.commits.append({"branch": branch, "message": message, "files": dict(files),
                             "author": author, "sha": sha})
        self.files.update(files)
        return sha

    def comment(self, number, body):
        self.comments.append(body)


def tool(call_id, name, **args):
    return NS(type="tool_use", id=call_id, name=name, input=args)


def reply(*blocks):
    return NS(content=list(blocks), usage=NS(input_tokens=100, output_tokens=20))


class FakeClient:
    """Plays back a scripted list of model replies and records what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []
        self.messages = NS(create=self._create)

    def _create(self, **kwargs):
        self.seen.append(copy.deepcopy(kwargs["messages"]))
        return self.replies.pop(0)


def make_agent(gh, client, log_path=None):
    ticks = iter(range(0, 10_000))
    return repair_agent.RepairAgent(gh, client, sleep=lambda s: None,
                                    clock=lambda: next(ticks),
                                    log_path=log_path, say=lambda *a: None)


class RepairLoopTests(unittest.TestCase):
    def test_fixed_on_first_attempt(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY},
                        {"abc0001": [run(1)], "def0001": [run(2, conclusion="success")]})
        client = FakeClient([
            reply(tool("t1", "read_file", path="10_validate.sas")),
            reply(tool("t2", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("t3", "finish", commit_message="Fix column name typo",
                       explanation="Heigth_cm should be Height_cm.")),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "repair_log.jsonl")
            record = make_agent(gh, client, log_path).repair(13)
            with open(log_path) as fh:
                written = [json.loads(l) for l in fh]
        self.assertEqual(record["outcome"], "fixed")
        self.assertEqual(record["attempts"], 1)
        self.assertEqual(gh.commits[0]["files"], {"10_validate.sas": FIXED})
        self.assertEqual(gh.commits[0]["branch"], "feature/validate")
        self.assertEqual(gh.commits[0]["author"][0], "SAS Repair Agent")
        self.assertIn("Please review", gh.comments[0])
        self.assertEqual((record["tokens_in"], record["tokens_out"]), (300, 60))
        self.assertEqual(written[0]["outcome"], "fixed")
        # the model was shown the failure digest, with timestamps removed
        first_prompt = client.seen[0][0]["content"]
        self.assertIn("Heigth_cm", first_prompt)
        self.assertNotIn("2026-12-11T19", first_prompt)
        self.assertIn("failed at step 'Run all SAS programs'", first_prompt)
        # and it was given the file content by the read_file tool
        tool_result = client.seen[1][-1]["content"][0]
        self.assertIn("proc sql", tool_result["content"])

    def test_second_attempt_after_first_fix_fails(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY},
                        {"abc0001": [run(1)], "def0001": [run(2)],
                         "def0002": [run(3, conclusion="success")]},
                        new_sha_results=("def0001", "def0002"))
        half = BUGGY.replace("Heigth_cm", "Height")
        client = FakeClient([
            reply(tool("a1", "write_file", path="10_validate.sas", content=half)),
            reply(tool("a2", "finish", commit_message="Try Height", explanation="guess")),
            reply(tool("b1", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("b2", "finish", commit_message="Use Height_cm", explanation="fix")),
        ])
        record = make_agent(gh, client).repair(13)
        self.assertEqual((record["outcome"], record["attempts"]), ("fixed", 2))
        self.assertEqual([a["reason"] for a in record["attempt_history"]], ["guess", "fix"])
        self.assertEqual(record["audit"]["reviewed_sha"], "def0002")
        self.assertEqual(record["semantic_status"], "needs_review")
        self.assertEqual(len(gh.commits), 2)
        # the second attempt's prompt mentions the first attempt
        self.assertIn("Attempt 1 changed 10_validate.sas", client.seen[2][0]["content"])

    def test_gives_up_after_max_attempts(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY},
                        {"abc0001": [run(1)], "def0001": [run(2)], "def0002": [run(3)]},
                        new_sha_results=("def0001", "def0002"))
        script = []
        for n in range(2):
            script += [reply(tool(f"w{n}", "write_file", path="10_validate.sas",
                                  content=BUGGY + f"\n/* try {n} */\n")),
                       reply(tool(f"f{n}", "finish", commit_message="try", explanation="x"))]
        record = make_agent(gh, FakeClient(script)).repair(13, max_attempts=2)
        self.assertEqual(record["outcome"], "escalated")
        self.assertEqual(len(gh.commits), 2)
        self.assertIn("A person needs to look at it", gh.comments[-1])

    def test_guardrails_reject_unsafe_writes_and_agent_gives_up(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY}, {"abc0001": [run(1)]})
        client = FakeClient([
            reply(tool("g1", "write_file", path="10_validate.sas",
                       content=BUGGY + '\nx "del c:\\\\*";\n'),
                  tool("g2", "write_file", path=".github/workflows/sas-ci.yml", content="on: push"),
                  tool("g3", "read_file", path="../secrets.sas")),
            reply(tool("g4", "finish", commit_message="m", explanation="e")),
            reply(tool("g5", "give_up", reason="cannot fix safely")),
        ])
        record = make_agent(gh, client).repair(13)
        self.assertEqual(record["outcome"], "gave_up")
        self.assertEqual(gh.commits, [])
        results = client.seen[1][-1]["content"]
        self.assertTrue(all(r["content"].startswith("Rejected") for r in results))
        self.assertIn("operating-system command", results[0]["content"])
        self.assertIn("Nothing is staged", client.seen[2][-1]["content"][0]["content"])

    def test_refuses_fork_and_closed_pull_requests(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY}, {"abc0001": [run(1)]})
        gh.pr["head"]["repo"] = {"full_name": "stranger/r"}
        self.assertEqual(make_agent(gh, FakeClient([])).repair(13)["outcome"], "refused")
        gh.pr["head"]["repo"] = {"full_name": "o/r"}
        gh.pr["state"] = "closed"
        self.assertEqual(make_agent(gh, FakeClient([])).repair(13)["outcome"], "refused")

    def test_updates_a_branch_that_is_behind_main_then_repairs_it(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY},
                        {"mrg0001": [run(1)], "def0001": [run(2, conclusion="success")]})
        gh.behind = 4
        client = FakeClient([
            reply(tool("u1", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("u2", "finish", commit_message="m", explanation="e")),
        ])
        record = make_agent(gh, client).repair(13)
        self.assertEqual(gh.updates, ["abc0001"])      # asked GitHub to merge main in
        self.assertEqual(record["outcome"], "fixed")
        self.assertTrue(record["branch_updated"])      # and CI was read for the merge commit

    def test_branch_that_is_up_to_date_is_not_touched(self):
        gh = FakeGitHub({"10_validate.sas": FIXED}, {"abc0001": [run(1, conclusion="success")]})
        record = make_agent(gh, FakeClient([])).repair(13)
        self.assertEqual(gh.updates, [])
        self.assertFalse(record["branch_updated"])

    def test_merge_conflict_while_updating_stops_the_agent(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY}, {"abc0001": [run(1)]})
        gh.behind = 2
        gh.update_result = (False, "GitHub 422: merge conflict between base and head")
        agent = make_agent(gh, FakeClient([]))
        said = []
        agent.say = said.append
        record = agent.repair(13)
        self.assertEqual(record["outcome"], "refused")
        self.assertIn("merge conflict", " ".join(said))
        self.assertIn("by hand", " ".join(said))
        self.assertEqual(gh.commits, [])

    def test_dry_run_does_not_update_the_branch(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY}, {"abc0001": [run(1)]})
        gh.behind = 3
        client = FakeClient([
            reply(tool("w1", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("w2", "finish", commit_message="m", explanation="e")),
        ])
        record = make_agent(gh, client).repair(13, dry_run=True)
        self.assertEqual(gh.updates, [])
        self.assertEqual(record["outcome"], "dry_run")

    def test_nothing_to_fix_when_checks_pass(self):
        gh = FakeGitHub({"10_validate.sas": FIXED}, {"abc0001": [run(1, conclusion="success")]})
        record = make_agent(gh, FakeClient([])).repair(13)
        self.assertEqual(record["outcome"], "nothing_to_fix")

    def test_dry_run_commits_nothing(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY}, {"abc0001": [run(1)]})
        client = FakeClient([
            reply(tool("d1", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("d2", "finish", commit_message="m", explanation="e")),
        ])
        record = make_agent(gh, client).repair(13, dry_run=True)
        self.assertEqual(record["outcome"], "dry_run")
        self.assertEqual(gh.commits, [])


class ThinkingBlockTests(unittest.TestCase):
    def test_thinking_blocks_are_passed_back_unchanged(self):
        import anthropic
        block = anthropic.types.ThinkingBlock(type="thinking", thinking="check the log", signature="sig123")
        param = repair_agent._block_param(block)
        self.assertEqual(param, {"type": "thinking", "thinking": "check the log", "signature": "sig123"})

    def test_agent_handles_a_reply_that_starts_with_thinking(self):
        import anthropic
        thinking = anthropic.types.ThinkingBlock(type="thinking", thinking="typo?", signature="s")
        gh = FakeGitHub({"10_validate.sas": BUGGY},
                        {"abc0001": [run(1)], "def0001": [run(2, conclusion="success")]})
        client = FakeClient([
            reply(thinking, tool("t1", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("t2", "finish", commit_message="Fix typo", explanation="e")),
        ])
        record = make_agent(gh, client).repair(13)
        self.assertEqual(record["outcome"], "fixed")
        sent_back = client.seen[1][1]["content"][0]
        self.assertEqual(sent_back["type"], "thinking")


class GuardrailTests(unittest.TestCase):
    def test_paths(self):
        for ok in ("01_prep.sas", "14_save_output.sas"):
            self.assertIsNone(guardrails.check_path(ok), ok)
        for bad in ("../01_prep.sas", ".github/workflows/sas-ci.yml", "ci/run_sas.ps1",
                    "README.md", "sub/04_x.sas", "04_X.sas", "", None):
            self.assertIsNotNone(guardrails.check_path(bad), bad)

    def test_dangerous_statements(self):
        for code in ('x "del c:\\\\*";', "systask command 'dir' wait;", 'filename p pipe "dir";',
                     "data a; call system('dir'); run;", "%sysexec dir;",
                     "%let r = %sysfunc(system(dir));", 'filename u url "http://x.example/a";',
                     "proc http url='http://x'; run;"):
            self.assertTrue(guardrails.dangerous_statements(code), code)

    def test_ordinary_code_is_allowed(self):
        code = """/* x - note: pipe and x in a comment */
        data work.a; set work.b; x = 1; y = x * 2; run;
        proc print data=work.a; run;"""
        self.assertEqual(guardrails.dangerous_statements(code), [])

    def test_big_deletions_and_empty_files_are_rejected(self):
        old = "\n".join(f"line{i};" for i in range(10))
        self.assertIsNotNone(guardrails.check_change(old, ""))
        self.assertIsNotNone(guardrails.check_change(old, "line1;"))
        self.assertIsNone(guardrails.check_change(old, old + "\nrun;"))


class LogAndStateTests(unittest.TestCase):
    def test_trim_log_keeps_problem_lines_only(self):
        out = logs.trim_log(SAS_LOG)
        self.assertIn("ERROR: The following columns", out)
        self.assertIn("FAIL  10_validate.sas", out)
        self.assertNotIn("2026-12-11T", out)

    def test_ci_state_uses_newest_run_per_workflow(self):
        newest_first = [run(2, conclusion="success"), run(1, conclusion="failure")]
        self.assertEqual(repair_agent.ci_state(newest_first)[0], "success")
        self.assertEqual(repair_agent.ci_state([run(3, status="in_progress", conclusion=None)])[0], "pending")
        self.assertEqual(repair_agent.ci_state([])[0], "none")


class LintTests(unittest.TestCase):
    def test_lint_rule_r6_blocks_os_commands(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "01_bad.sas"), "w") as fh:
                fh.write('/* 01_bad.sas - test */\nx "del c:\\\\*";\ndata work.a; x = 1; run;\n')
            result = subprocess.run([sys.executable, os.path.join(ROOT, "ci", "lint_sas.py"), tmp],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("R6", result.stdout)
        self.assertEqual(result.stdout.count("R6"), 1)   # 'x = 1;' is not flagged


if __name__ == "__main__":
    unittest.main()
