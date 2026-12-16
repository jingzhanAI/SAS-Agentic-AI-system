import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from test_repair_agent import BUGGY, FIXED, SAS_LOG, FakeClient, FakeGitHub, make_agent, reply, run, tool
from agents.diagnosis_agent import diagnose, diagnose_jobs
from agents.diagnosis_agent.prompts import SYSTEM_PROMPT


class DiagnosisTests(TestCase):
    def test_model_has_no_tools_and_cannot_override_block(self):
        client = Mock()
        client.messages.create.return_value = SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(text=json.dumps(
                {"explanation": "Check credentials", "allow_repair": True}))])
        result = diagnose("ERROR: Permission denied", "abc", client, "mock")
        self.assertEqual(result["model_status"], "completed")
        self.assertFalse(result["auto_repairable"])
        request = client.messages.create.call_args.kwargs
        self.assertEqual(request["system"], SYSTEM_PROMPT)
        self.assertNotIn("tools", request)

    def test_veto_invalid_and_timeout(self):
        client = Mock()
        client.messages.create.side_effect = [
            SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(
                text='{"allow_repair":false,"explanation":"Upstream schema unclear"}')]),
            SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(text="bad")]),
            TimeoutError()]
        for status in ("completed", "unavailable", "unavailable"):
            result = diagnose(SAS_LOG, "abc", client, "mock")
            self.assertEqual(result["model_status"], status)
            self.assertEqual(result["next_agent"], "human")

    def test_multiple_jobs_and_long_logs(self):
        for other in ("", "ERROR: Permission denied", "ERROR: Unknown fault"):
            jobs = [("sas", SAS_LOG), ("other", other)]
            self.assertFalse(diagnose_jobs(jobs, "abc")["auto_repairable"])
        self.assertEqual(diagnose(SAS_LOG + "x" * 9000 + "\nERROR: Access denied")["category"],
                         "permission")

    def test_diagnosis_changes_between_attempts(self):
        path = "10_validate.sas"
        gh = FakeGitHub({path: BUGGY}, {"abc0001": [run(1)], "def0001": [run(2)]})
        gh.job_log = Mock(side_effect=[SAS_LOG, "ERROR: Permission denied"])
        client = FakeClient([
            reply(tool("write", "write_file", path=path, content=FIXED)),
            reply(tool("done", "finish", commit_message="Typo", explanation="Spelling")),
        ])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = make_agent(gh, client, root / "repair_log.jsonl").repair(13)
            result = json.loads((root / "diagnosis_result.json").read_text())
            self.assertEqual(result["run_id"], record["run_id"])
            self.assertEqual(result["diagnosed_sha"], "def0001")
            self.assertEqual(result["diagnosis_history"][0]["files"], [path])
            self.assertEqual(result["category"], "permission")
            self.assertEqual(record["repair_status"], "needs_human")
            self.assertIn("variable", client.seen[0][0]["content"])
            self.assertEqual(len(gh.commits), 1)
            self.assertIsNone(record["audit"])

    def test_no_stale_diagnosis_or_dry_run_comment(self):
        gh = FakeGitHub({}, {"abc0001": [run(1)]})
        gh.job_log = Mock(side_effect=RuntimeError("unavailable"))
        with TemporaryDirectory() as tmp:
            agent = make_agent(gh, FakeClient([]), Path(tmp) / "repair_log.jsonl")
            self.assertEqual(agent.repair(13, dry_run=True)["repair_status"], "needs_human")
            self.assertFalse(gh.comments)
            gh.runs_by_sha["abc0001"] = [run(2, conclusion="success")]
            agent.repair(13)
            result = json.loads((Path(tmp) / "diagnosis_result.json").read_text())
            self.assertEqual(result["category"], "not_run")
            self.assertEqual(result["diagnosis_history"], [])
