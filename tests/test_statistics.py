import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_repair_agent import BUGGY, FIXED, FakeClient, FakeGitHub, make_agent, reply, run, tool
from agents.statistical_testing_agent import assess, check_commit
from evaluation.statistics_benchmark import evaluate, ROOT

DATA = ROOT.parent / "data_quality" / "data.csv"
BASE = ROOT / "baseline.json"


class StatisticalTests(TestCase):
    def test_labeled_cases(self):
        self.assertEqual(evaluate(), {"cases": 20, "counts": {
            "python_only": 6, "failed": 7, "error": 7}, "errors": []})

    def test_missing_and_stale_exports(self):
        self.assertEqual(check_commit(ROOT, BASE, "def0001")["status"], "error")
        self.assertEqual(check_commit(None, None, "def0001")["status"], "not_run")
        self.assertEqual(assess(DATA, DATA)["status"], "error")

    @patch("agents.statistical_testing_agent.agent.run_sas")
    def test_three_way_conflict(self, runner):
        metrics = json.loads(BASE.read_text())["expected"]
        runner.return_value = (0, dict(metrics, mean=47))
        self.assertEqual(assess(DATA, BASE, executable="fake")["status"], "failed")
        runner.return_value = (4096, metrics)
        self.assertEqual(assess(DATA, BASE, executable="fake")["status"], "failed")
        runner.side_effect = subprocess.CalledProcessError(115, "sas")
        result = assess(DATA, BASE, executable="fake")
        self.assertEqual((result["status"], result["python_status"]), ("error", "passed"))

    @patch("agents.statistical_testing_agent.agent.subprocess.run")
    def test_batch_interface_and_pipeline(self, batch):
        def simulate(args, cwd, **kwargs):
            self.assertEqual((cwd / "values.txt").read_text().split(), ["18.0", "44.0", "56.0", "65.0"])
            (cwd / "run.log").write_text("NOTE: simulated SAS")
            (cwd / "observed.txt").write_text("0 4 0 45.75 20.402205763103165 18 65 183")
            (cwd / "compare.html").write_text("mock ODS")
            return subprocess.CompletedProcess(args, 0)

        batch.side_effect = simulate
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "def0001").mkdir()
            (root / "def0001" / "data.csv").write_bytes(DATA.read_bytes())
            path = "10_validate.sas"
            gh = FakeGitHub({path: BUGGY}, {"abc0001": [run(1)], "def0001": [run(2, conclusion="success")]})
            client = FakeClient([
                reply(tool("edit", "write_file", path=path, content=FIXED)),
                reply(tool("done", "finish", commit_message="Fixture", explanation="Typo"))])
            agent = make_agent(gh, client, root / "repair_log.jsonl")
            agent.quality_dir, agent.quality_rules = root, DATA.with_name("rules.json")
            agent.stats_baseline, agent.sas_exe = BASE, "fake"
            record = agent.repair(13)
            report = json.loads((root / "statistical_testing_result.json").read_text())
            self.assertEqual(report["run_id"], record["run_id"])
            self.assertEqual(report["checked_sha"], record["audit"]["reviewed_sha"])
            self.assertEqual(record["data_quality"]["status"], "passed")
            self.assertEqual(report["status"], "passed")
            self.assertTrue((root / report["ods_file"]).exists())
            self.assertIn("45.75", (root / "statistical_report.md").read_text(encoding="utf-8"))
            gh.runs_by_sha["abc0001"] = [run(3, conclusion="cancelled")]
            agent.repair(13)
            self.assertEqual(json.loads((root / "statistical_testing_result.json").read_text())["status"],
                             "not_run")
            batch.assert_called_once()

    @patch("agents.statistical_testing_agent.agent.run_sas")
    def test_wrong_baseline_even_when_calculations_agree(self, runner):
        config = json.loads(BASE.read_text())
        runner.return_value = (4096, config["expected"].copy())
        config["expected"]["mean"] = 100
        with TemporaryDirectory() as tmp:
            baseline = Path(tmp) / "wrong.json"
            baseline.write_text(json.dumps(config))
            result = assess(DATA, baseline, executable="fake")
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["python_status"], "failed")
