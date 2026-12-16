import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from test_repair_agent import BUGGY, FIXED, FakeClient, FakeGitHub, make_agent, reply, run, tool
from review_agent.__main__ import review
from audit_agent.critic import SYSTEM_PROMPT, inspect_changes


class ResultTests(TestCase):
    def test_handoff_and_replay(self):
        path = "10_validate.sas"
        gh = FakeGitHub({path: BUGGY}, {"abc0001": [run(1)], "def0001": [run(2, conclusion="success")]})
        client = FakeClient([
            reply(tool("a", "write_file", path=path, content=FIXED)),
            reply(tool("b", "finish", commit_message="Typo", explanation="Correct spelling")),
        ])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "repair_log.jsonl"
            old = make_agent(gh, client, log).repair(13)
            self.assertEqual(old["outcome"], "fixed")
            repair = json.loads((root / "repair_result.json").read_text())
            report = json.loads((root / "review_result.json").read_text())
            self.assertEqual(repair["outcome"], "ci_passed_pending_review")
            self.assertEqual(repair["changes"][path], {"before": BUGGY, "after": FIXED})
            entry = repair["attempt_history"][0]
            self.assertIn("Height_cm", "".join(entry["changes"][0]["diff"]))
            self.assertEqual(entry["ci_status"], "success")
            self.assertEqual(report, review(repair))
            critic = Mock()
            review(repair, critic, "model")
            call = critic.messages.create.call_args.kwargs
            self.assertEqual(call["system"], SYSTEM_PROMPT)
            self.assertEqual(len(call["messages"]), 1)
            self.assertIn("Correct spelling", call["messages"][0]["content"])
            self.assertNotIn("tools", call)
            with self.assertRaises(ValueError):
                review(dict(repair, repaired_sha="wrong"))
            for state in ("skipped", "cancelled", "neutral"):
                gh.runs_by_sha[gh.pr["head"]["sha"]] = [run(3, conclusion=state)]
                make_agent(gh, FakeClient([]), log).repair(13)
                pending = json.loads((root / "review_result.json").read_text())
                self.assertEqual(pending["status"], "pending")
                self.assertNotEqual(pending["run_id"], report["run_id"])
                self.assertIsNone(pending["reviewed_sha"])
            self.assertEqual(len(log.read_text().splitlines()), 4)

    def test_semantic_rules(self):
        for old, new in [("length x $20;", "length x $5;"),
                         ("format d date9.;", "format d year4.;"),
                         ("x=a>=b;", "x=a>b;")]:
            self.assertTrue(inspect_changes({"a": old}, {"a": new}))
        self.assertFalse(inspect_changes({"a": "SUM(x)"}, {"a": "/* by id; */ sum(x)"}))
