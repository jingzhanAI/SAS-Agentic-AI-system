import json
from pathlib import Path
import unittest

from usage_report import aggregate


class Usage(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).resolve().parents[1] / "evaluation/phase12"
        self.r, self.p = [json.loads((base / f).read_text(encoding="utf8"))
                          for f in ("report.json", "frozen.json")]

    def test_roles(self):
        rows = aggregate(self.r, self.p, "test")["roles"]
        self.assertEqual({r["role"] for r in rows}, {"gen", "critic"})
        self.assertEqual(sum(r["calls"] for r in rows), 13)
        self.assertAlmostEqual(sum(r["usd"] for r in rows), 0.1818476)

    def test_no_replay(self):
        self.r["mode"] = "replay"
        with self.assertRaises(ValueError):
            aggregate(self.r, self.p, "test")

    def test_cost_drift(self):
        self.r["summary"]["totals"]["usd"] += .01
        with self.assertRaises(ValueError):
            aggregate(self.r, self.p, "test")
