import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from test_repair_agent import BUGGY, FIXED, FakeClient, FakeGitHub, make_agent, reply, run, tool
from agents.audit_agent import audit
from shared.ci import check_runs, ci_state
from shared.logs import trim_log


class Checks(unittest.TestCase):
    def test_unconfirmed_results(self):
        for result in ("cancelled", "skipped", "timed_out", "startup_failure", "action_required"):
            self.assertEqual(ci_state([run(1, conclusion=result)])[0], result)
        for result in (None, "neutral", "future"):
            self.assertEqual(ci_state([run(1, conclusion=result)])[0], "unknown")

    def test_latest_and_required(self):
        runs = [run(1), run(2, conclusion="success")]
        self.assertEqual(ci_state(runs, {7})[0], "success")
        self.assertEqual(ci_state(runs, {7, 8})[0], "missing")

    def test_required_job(self):
        gh = Mock()
        gh.workflow_runs.return_value = [run(2, conclusion="success")]
        for result in ("skipped", "cancelled", "success"):
            gh.jobs.return_value = [dict(name="sas", status="completed", conclusion=result)]
            self.assertEqual(check_runs(gh, "abc", {7}, {7: {"sas"}})[0], result)
        gh.jobs.return_value = []
        self.assertEqual(check_runs(gh, "abc", {7}, {7: {"sas"}})[0], "missing")

    def test_cancelled_after_commit_stops_retry(self):
        gh = FakeGitHub({"10_validate.sas": BUGGY},
                        {"abc0001": [run(1)], "def0001": [run(2, conclusion="cancelled")]})
        client = FakeClient([
            reply(tool("a", "write_file", path="10_validate.sas", content=FIXED)),
            reply(tool("b", "finish", commit_message="Fix typo", explanation="Spelling")),
        ])
        record = make_agent(gh, client).repair(13)
        self.assertEqual(record["ci_status"], "cancelled")
        self.assertEqual(len(gh.commits), 1)
        self.assertIsNone(record["audit"])

    def test_notes(self):
        for note in ("Variable X is uninitialized.", "Invalid numeric data, x",
                     "Missing values were generated.", "Division by zero detected.",
                     "MERGE statement has more than one data set with repeats of BY values."):
            self.assertIn("[SAS warning]", trim_log("NOTE: " + note))
            self.assertIn("[SAS critical]", trim_log("NOTE: " + note + "\nERROR: failure"))
        self.assertEqual(trim_log("NOTE: PROCEDURE SORT used 1 second"), "")


class Critic(unittest.TestCase):
    def test_rules(self):
        for old, new in [("sort nodupkey", "sort"), ("left join", "inner join"),
                         ("sum(x)", "mean(x)"), ("where x>2;", "where x>=2;"),
                         ("by id;", "by x;"), ("keep x;", "drop x;"), ("missing(x)", "x")]:
            self.assertEqual(audit({"a": old}, {"a": new}, "abc")["status"], "flagged")

    def test_independent_model_cannot_clear_rule(self):
        client = Mock()
        answer = json.dumps(dict(verdict="no_issue_found", evidence="a.sas: typo only"))
        client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(text=answer)], stop_reason="end_turn")
        report = audit({"a.sas": "sum(x)"}, {"a.sas": "mean(x)"}, "abc", client, "fake")
        self.assertEqual(report["status"], "flagged")
        self.assertNotIn("tools", client.messages.create.call_args.kwargs)
        self.assertEqual(audit({"a.sas": BUGGY}, {"a.sas": FIXED}, "abc", client, "fake")
                         ["status"], "no_issue_found")

    def test_bad_response_and_outage(self):
        client = Mock()
        client.messages.create.return_value = SimpleNamespace(content=[SimpleNamespace(text="bad")])
        for error in (None, TimeoutError()):
            client.messages.create.side_effect = error
            report = audit({"a": BUGGY}, {"a": FIXED}, "abc", client, "fake")
            self.assertEqual(report["status"], "needs_review")
            self.assertEqual(report["critic"], "unavailable")
