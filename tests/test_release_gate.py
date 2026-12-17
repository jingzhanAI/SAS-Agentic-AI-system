import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import release_gate as gate


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sha = "a" * 40
        self.source = "data work.class_prep;\nset sashelp.class;\nrun;\n"
        (self.root / gate.PROGRAM).write_text(self.source)
        self.error = "ERROR 180-322: Invalid statement\nERROR: Errors printed on page 1."

    def exercise(self, logs):
        with patch.object(gate, "batch", side_effect=logs):
            gate.exercise(self.root, self.sha, self.root, "sas", None, None)

    def test_round_trip(self):
        self.exercise([(2, self.error), (0, "REPAIR_SYSINFO=0")])
        self.assertEqual((self.root / gate.PROGRAM).read_text(), self.source)
        report = json.loads((self.root / "repair_result.json").read_text())
        self.assertTrue(report["attempt_history"][0]["verified"])

    def test_fail_closed(self):
        for logs in [[(0, self.error)], [(2, self.error + "\nERROR: Access denied")],
                     [(2, self.error), (0, "REPAIR_SYSINFO=1")],
                     [(2, self.error), (0, "WARNING: issue\nREPAIR_SYSINFO=0")]]:
            with self.subTest(logs=logs), self.assertRaises(ValueError):
                self.exercise(logs)

    def test_no_authority_to_edit_policy_or_ambiguous_source(self):
        d = gate.diagnose(self.error)
        for path, source in [("../expected/a.sas", "runnn;"), (gate.PROGRAM, self.source),
                             (gate.PROGRAM, "runnn;\nrunnn;")]:
            self.assertIn("gave_up", gate.RepairAgent.repair_terminator(path, source, d))

    def test_changed_filter_blocked(self):
        with patch.object(gate, "propose", return_value={
                "files": {gate.PROGRAM: self.source.replace("run;", "where age>10;\nrun;")},
                "explanation": "test"}), self.assertRaises(ValueError):
            gate.review(self.source, {}, self.sha, self.root, None, None)

    def test_stale_and_incomplete(self):
        base = dict(commit=self.sha, run_id="job")
        gate.write(self.root, "stat_result", dict(base, passed=True, sysinfo=0, reference="ci_2026"))
        for job, count in [("previous", 1), ("job", 2)]:
            gate.write(self.root, "dq_result", dict(base, gate="passed", required=count,
                       observed=1, checks=[{}], missing_checks=[], critical=0, warning=0))
            with self.assertRaises(ValueError):
                gate.validate_bundle(self.root, self.sha, job)
