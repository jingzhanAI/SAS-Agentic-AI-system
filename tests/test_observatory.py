import json
import tempfile
from pathlib import Path
import unittest

import observatory as o
import fault_bank as bank


class Platform(unittest.TestCase):
    def test_contract(self):
        root = o.HERE / "evaluation/phase12"
        packets, report = [o.read(root / name) for name in ("frozen.json", "report.json")]
        self.assertEqual(o.fingerprint(), packets["fingerprint"])
        self.assertEqual(o.summarize(report["rows"], report["timing"]), report["summary"])
        self.assertNotIn("seed", packets)
        self.assertEqual(report["summary"]["splits"]["holdout"]["n"], 20)
        self.assertEqual(len({r["case"] for r in report["rows"]}), 60)
        for r in report["rows"]:
            self.assertNotEqual(r["before"]["sysinfo"], 0)
            if r["passed"]:
                self.assertEqual((r["after"]["sysinfo"], r["verdict"]), (0, "pass"))

    def test_distinct_programs(self):
        programs = [bank.source(n, faults) for n in bank.FAMILIES for faults in bank.cases(n).values()]
        self.assertEqual(len(set(programs)), 60)
        for name in o.HOLDOUT:
            self.assertNotIn("expected", json.dumps(o.context(name)))
            self.assertNotEqual(bank.inputs(name, 1), bank.inputs(name, 2))

    def test_untrusted_slot(self):
        with self.assertRaises(ValueError):
            bank.source("macro", {"days"}, {"days": ">=; x 'unsafe';"})

    def test_metrics(self):
        rows = [{"after": None, "passed": False, "verdict": "invalid"},
                {"after": {"sysinfo": 1}, "passed": False, "verdict": "pass"}]
        m = o.aggregate(rows)
        self.assertEqual((m["invalid"], m["wrong_rate"], m["false_accepts"]), (1, 1, 1))

    def test_html_escaping(self):
        with tempfile.TemporaryDirectory() as tmp:
            o.dashboard(Path(tmp), {"note": "</script><script>bad()"}, {"batches": {}})
            html = (Path(tmp)/"dashboard.html").read_text(encoding="utf8")
            self.assertNotIn("</script><script>bad()", html)
