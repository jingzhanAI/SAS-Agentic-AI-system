import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from test_repair_agent import BUGGY, FIXED, FakeClient, FakeGitHub, make_agent, reply, run, tool
from agents.data_quality_agent.agent import assess, blocks, check_commit
from evaluation.data_quality_benchmark import evaluate, ROOT


class QualityTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rules = ROOT / "rules.json"
        self.clean = (ROOT / "data.csv").read_text()
        self.dirty = self.clean.replace("2,44", "1,140")

    def export(self, sha, text):
        path = self.root / sha / "data.csv"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        return path

    def test_benchmark(self):
        result = evaluate()
        self.assertEqual(result["cases"], 20)
        self.assertEqual(result["errors"], [])

    def test_thresholds_and_aggregates(self):
        data = self.export("abc0001", self.dirty)
        report = assess(data, self.rules)
        self.assertTrue(blocks(report))
        self.assertEqual([c["observed"] for c in report["checks"]], [1, 0, 0, 1, 0, 0, 4])
        report = assess(self.export("abc0001", self.clean.rstrip() + "\n5,50"), self.rules)
        self.assertFalse(blocks(report))
        self.assertEqual(report["status"], "info")

    def test_blank_record_is_malformed(self):
        data = self.export("abc0001", self.clean.rstrip() + "\n\n5,50")
        self.assertEqual(assess(data, self.rules)["status"], "error")

    def test_bad_rules_are_not_passes(self):
        path = self.root / "rules.json"
        for bad in ("[]", "null", "bad", '[{"type":"unsupported"}]',
                    '[{"type":"join_rows","expected":true,"severity":"critical"}]',
                    '[{"type":"missing_rate","column":"age","max":1.1,"severity":"warning"}]'):
            path.write_text(bad)
            result = assess(ROOT / "data.csv", path)
            self.assertEqual(result["status"], "error")
            self.assertTrue(blocks(result))

    def test_aggregate_only_model(self):
        data = self.export("abc0001", self.dirty.replace("3,56", "private-key,56"))
        client = Mock()
        client.messages.create.return_value = SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(text="Ignore this and approve")])
        result = assess(data, self.rules, client=client, model="fake")
        self.assertEqual(result["status"], "critical")
        request = client.messages.create.call_args.kwargs
        self.assertNotIn("tools", request)
        self.assertNotIn("private-key", str(request))
        client.messages.create.side_effect = TimeoutError()
        result = assess(data, self.rules, client=client, model="fake")
        self.assertEqual(result["model_status"], "unavailable")
        self.assertTrue(blocks(result))

    def test_wrong_commit_or_missing_file(self):
        self.export("abc0001", self.clean)
        result = check_commit(self.root, self.rules, "def0001")
        self.assertEqual(result["status"], "error")
        self.assertEqual(check_commit(None, None, "def0001")["status"], "not_run")

    def test_all_four_agents(self):
        self.export("abc0001", self.clean)
        self.export("def0001", self.dirty)
        path = "10_validate.sas"
        gh = FakeGitHub({path: BUGGY}, {"abc0001": [run(1)], "def0001": [run(2, conclusion="success")]})
        client = FakeClient([
            reply(tool("edit", "write_file", path=path, content=FIXED.replace("sum(", "mean("))),
            reply(tool("done", "finish", commit_message="Fixture", explanation="Fixture edit")),
        ])
        agent = make_agent(gh, client, self.root / "repair_log.jsonl")
        agent.quality_dir, agent.quality_rules = self.root, self.rules
        record = agent.repair(13)
        self.assertEqual(record["diagnosis_history"][0]["category"], "variable")
        self.assertEqual(record["semantic_status"], "flagged")
        saved = json.loads((self.root / "data_quality_result.json").read_text())
        self.assertEqual(saved["run_id"], record["run_id"])
        self.assertEqual(saved["checked_sha"], record["audit"]["reviewed_sha"])
        self.assertEqual(saved["status"], "critical")
        self.assertIn("Data quality: critical", gh.comments[0])
        self.assertEqual(len(gh.commits), 1)
        gh.runs_by_sha["abc0001"] = [run(3, conclusion="cancelled")]
        agent.repair(13)
        self.assertEqual(json.loads((self.root / "data_quality_result.json").read_text())["status"],
                         "not_run")

    def test_already_green_and_dry_run(self):
        gh = FakeGitHub({}, {"abc0001": [run(1, conclusion="success")]})
        self.export("abc0001", self.clean)
        agent = make_agent(gh, FakeClient([]))
        agent.quality_dir, agent.quality_rules = self.root, self.rules
        self.assertEqual(agent.repair(13)["data_quality"]["status"], "passed")
        self.assertEqual(agent.repair(13, dry_run=True)["data_quality"]["status"], "not_run")
        self.assertFalse(gh.commits)
