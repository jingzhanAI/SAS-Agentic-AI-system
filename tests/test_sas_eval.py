import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import sas_eval as e


class Evaluation(unittest.TestCase):
    def test_frozen_contract(self):
        report = json.loads((e.HERE / "evaluation/live_sas.json").read_text(encoding="utf8"))
        self.assertEqual(report["fingerprint"], e.fingerprint())
        self.assertEqual(set(report["cases"]), set(e.CASES))
        self.assertEqual(e.metrics(list(report["cases"].values())), report["metrics"])
        for name, r in report["cases"].items():
            self.assertEqual(e.candidate(e.BASE | e.CASES[name], r["proposal"]), e.BASE)
            self.assertEqual(r["audit"]["verdict"], "no_issue_found")
            self.assertTrue(r["recovered"])
            if r["before"]["error"]:
                self.assertEqual(e.diagnose(r["before"]["error"])["category"], "variable")

    def test_no_model_code(self):
        for edits in [{"key": "l.id; x 'test';"}, {"sql": "run;"}, {}, {"pass": ">="}]:
            with self.assertRaises(ValueError):
                e.candidate(e.BASE, {"edits": edits, "reason": "test"})

    def test_replay_cannot_fall_back_to_network(self):
        with self.assertRaises(ValueError):
            e.ask(NS(provider="replay"), "", {}, [])

    def test_failure_denominators(self):
        result = e.metrics([dict(usage=[], failure="timeout"), dict(
            usage=[], after={"passed": False}, audit={"verdict": "flagged"})])
        self.assertEqual((result["cases"], result["scored"], result["wrong_rate"]), (2, 1, 1))
        self.assertIsNone(result["mttr_seconds"])

    @patch("anthropic.Anthropic")
    def test_sdk_contract(self, sdk):
        sdk.return_value.messages.create.return_value = NS(
            usage=NS(input_tokens=20, output_tokens=10, cache_read_input_tokens=0,
                     cache_creation_input_tokens=0),
            model="test", stop_reason="end_turn", content=[NS(text='{"ok":true}')])
        usage = []
        self.assertEqual(e.ask(NS(provider="api", model="test", input_rate=1, output_rate=2),
                               "role", {}, usage), {"ok": True})
        self.assertEqual(usage[0]["usd"], 0.00004)
        self.assertNotIn("tools", sdk.return_value.messages.create.call_args.kwargs)
