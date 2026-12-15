"""The same validated stop reaches reports, supervision and private evaluation."""

import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from math_harness import costs, evaluation, integrity, ledger, performance, supervision
from math_harness.prooftrace import read
from math_harness.runtime import digest, write
from tests import test_evaluation as histories


class Reporting(unittest.TestCase):
    def setUp(self):
        self.history = histories.Evaluation()
        self.history.setUp()
        self.addCleanup(self.history.doCleanups)
        self.root = self.history.c.root

    def test_consistent_stop_and_redaction(self):
        folder = self.history.job("partial")
        archive = integrity.Archive(folder)
        failure = archive.failure
        self.assertEqual(failure, read(folder, "usage")["failure"])
        self.assertFalse(failure["inferred"])
        self.assertEqual(failure["stage"], "proof_search")
        self.assertTrue(failure["paid_launch_required"])
        out = self.root / "bundle"
        with patch.object(costs, "observed", wraps=costs.observed) as observations:
            state = supervision.inspect_job(folder, export=out)["sections"]["state"]
            self.assertEqual(observations.call_count, 1)
        self.assertEqual(state["failure"], failure)
        self.assertEqual(read(out, "analysis")["failure"], failure)
        self.assertIn(failure["reason"], (out / "performance.md").read_text())
        data = evaluation.evaluate(self.root)["data"]
        row = data["history"][0]
        self.assertEqual(row["total_usd"], failure["expenditure"]["total_usd"])
        self.assertEqual(data["totals"]["failure_categories"], {failure["category"]: 1})
        self.assertEqual(row["failure"]["reason_hash"], digest(failure["reason"]))
        self.assertNotIn(failure["reason"], json.dumps(row))
        self.assertNotIn("offline_evidence", row["failure"])

    def test_no_stale_or_unreconciled_diagnosis(self):
        folder = self.history.job("stop")
        usage = read(folder, "usage")
        usage["failure"] = dict(reason="stale")
        write(folder / "usage.json", usage)
        write(folder / "pause.json", dict(reason="transport failed"))
        with patch.object(ledger, "receipts", return_value=None):
            a = integrity.Archive(folder)
            self.assertEqual(a.failure["reason"], "transport failed")
            self.assertTrue(a.failure["inferred"])
            self.assertEqual(a.failure["category"], "operational")
            self.assertIsNone(a.failure["expenditure"]["total_usd"])
            self.assertIsNone(a.failure["paid_launch_required"])
            self.assertTrue(all(p["total_usd"] is None for p in a.phases.values()))
            self.assertNotIn("stale", performance.generate(folder))

    def test_handoff_has_no_failure_and_rejects_bad_pins(self):
        folder = self.history.job("good", candidate=True)
        self.assertIsNone(integrity.Archive(folder).failure)
        status = read(folder, "status")
        status["evidence"]["before"] = "changed"
        write(folder / "status.json", status)
        with self.assertRaises(ValueError):
            performance.generate(folder)

    def test_damaged_receipts_keep_pause_and_cost(self):
        from math_harness.runtime import BudgetExhausted
        from tests.test_coordination import Coordination

        case = Coordination()
        case.setUp()
        self.addCleanup(case.doCleanups)
        with patch.object(
            performance, "generate", side_effect=ValueError("broken receipt")
        ):
            with self.assertRaises(BudgetExhausted):
                case.run_case(cap=2)
        text = (case.folder / "performance.md").read_text()
        self.assertIn(read(case.folder, "pause")["reason"], text)
        self.assertIn("broken receipt", text)
        self.assertIn("USD known", text)
        self.assertIn("unknown", text)

    def test_live_imports(self):
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import harness, sys\nfor module in ('learning','evaluation','benchmarks','domain_benchmark'):\n assert 'math_harness.'+module not in sys.modules, module",
            ],
            check=True,
        )
