"""Offline end-to-end evaluation, independent labels and held-out controls."""

import json
import unittest
from unittest.mock import patch

from math_harness import benchmarks, evaluation, outcomes
from math_harness.runtime import encode, write
from tests import test_evaluation as cases
from tests import test_pursuit as pursuit
from tests.test_profiles import candidate, scout


class Optimization(unittest.TestCase):
    def setUp(self):
        self.t = cases.Evaluation()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
        self.c = self.t.c

    def report(self):
        return evaluation.evaluate(self.c.root)["data"]

    def test_bound_import(self):
        self.t.job("first", candidate=True)
        self.t.job("second")
        rows = self.report()["history"]
        batch = [
            dict(
                job=r["job"],
                binding=r["review_binding"],
                verdict="unsuccessful",
                evidence="private external note",
                difficulty=25,
            )
            for r in rows
        ]
        batch[0].update(verdict="verified", credit="direct")
        for change in [
            dict(binding="stale"),
            dict(difficulty=True),
            dict(credit="direct"),
            dict(verdict="verified"),
            dict(evidence="  "),
            dict(job="../second"),
            dict(job="first"),
        ]:
            with self.assertRaises(ValueError):
                outcomes.ingest(self.c.store, [batch[0], dict(batch[1], **change)])
            self.assertEqual(self.report()["totals"]["reviewed"], 0)
        write(self.t.path, batch)
        for n in [2, 0]:
            result = self.c.cli("--import-reviews", str(self.t.path))
            self.assertEqual(json.loads(result), dict(imported=n, unchanged=2 - n))
        self.assertNotIn("private external note", encode(self.report()))
        self.assertEqual(self.report()["totals"]["verified"], 1)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            outcomes.ingest(self.c.store, [dict(batch[0], evidence="replacement")])
        self.assertEqual(outcomes.calibration(self.c.store, "graphs")["ratings"], 2)
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            self.c.cli("--import-reviews", str(self.t.path), "--live")

    def test_attempt_tamper_and_missing(self):
        folder = self.t.job("one")
        pointer = folder / "attempts/screen.json"
        ref = json.loads(pointer.read_text())
        path = pointer.parent / (str(ref["ticket"]) + ".json")
        record = json.loads(path.read_text())
        write(path, dict(record, usable=not record["usable"]))
        self.assertIn("one", self.report()["excluded"])
        path.unlink()
        report = self.report()
        self.assertEqual(report["totals"]["unavailable_attempts"], 1)
        self.assertIsNone(report["history"][0]["match"])

    def test_selection_snapshot(self):
        folder = self.t.job("one")
        write(folder / "calibration.json", dict(offset=20, families={}))
        self.assertIn("one", self.report()["excluded"])

    def test_all_rounds_including_early_change(self):
        c = pursuit.Automatic()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.batches = [pursuit.scout(pursuit.lead("x")), pursuit.scout(pursuit.lead("y"))]
        c.ratings = [[50], [15]]
        c.launch()

        def report():
            return evaluation.evaluate(c.root)["data"]

        data = report()
        self.assertEqual(data["totals"]["rounds_replayed"], 2)
        self.assertEqual(data["totals"]["other_attempts_replayed"], 2)
        with patch("math_harness.profiles.score", return_value=15):
            data = report()
        self.assertEqual(data["totals"]["round_changes"], 1)
        self.assertFalse(
            data["history"][0]["replay"]["selection"]["final_choice_known"]
        )
        (c.home / "auto/round-1.json").unlink()
        self.assertEqual(report()["totals"]["missing_rounds"], 1)

    def test_skip_and_solve_request_comparison(self):
        self.c.scout = scout(candidate("high", 85))
        with patch("math_harness.revisions.revision", return_value="a" * 64):
            self.c.run_job("skipped")
        old = self.report()
        self.assertFalse(old["history"][0]["searched"])
        now = self.t.history()
        self.t.job("next", "verified", "direct", case=now, revision="b")
        fresh = evaluation.evaluate(now.root)["data"]
        current = dict(fresh, history=old["history"] + fresh["history"])
        comparison = benchmarks.compare(old, current)
        self.assertEqual(comparison["same_archive_replays"], 1)
        self.assertEqual(comparison["matched"], 0)
        group = comparison["end_to_end"]["by_revision"][0]
        self.assertEqual(group["metrics"]["searched"]["mean_delta"], 1)
        self.assertEqual(group["reviewed_success"]["pairs"], 0)
        self.assertEqual(group["matched_costs"]["pairs"], 0)

    def test_paired_costs(self):
        self.t.job("old", "unsuccessful", identity="fixed")
        old = self.report()
        now = self.t.history()
        self.t.job(
            "next", "verified", "direct", case=now, revision="b", identity="fixed"
        )
        fresh = evaluation.evaluate(now.root)["data"]
        report = benchmarks.compare(old, fresh)
        stats = report["by_revision"][0]["matched_costs"]
        self.assertEqual(stats["pairs"], 1)
        self.assertIsNone(stats["baseline"]["usd_per_verified"])
        self.assertEqual(
            stats["current"]["usd_per_verified"], fresh["history"][0]["total_usd"]
        )
        self.assertEqual(report["end_to_end"]["matched"], 1)

    def test_selector_uses_only_training_tasks(self):
        def add(task, win):
            with self.c.store.db() as db:
                db.executemany(
                    "INSERT INTO ratings VALUES(?,?,?,?,?)",
                    [
                        (task, "graphs", "direct/forward", win, 10),
                        (task, "graphs", "counter/reverse", 1 - win, 20),
                    ],
                )

        for i in range(3):
            add(str(i), i % 2)
        self.assertEqual(self.report()["exact_answer_holdouts"]["graphs"]["tested"], 0)
        add("last", 1)
        panel = self.report()["exact_answer_holdouts"]["graphs"]
        # A tied panel forces each training majority to lose on the unseen task.
        self.assertEqual(panel["selected"], dict(correct=0, charged=60))
        self.assertEqual(panel["direct_forward"], dict(correct=2, charged=40))
        self.assertEqual(panel["tested"], 4)
        self.assertEqual(self.report()["reviewed"]["reviews"], 0)

    def test_strategy_abstention(self):
        rows = [dict(verdict="verified", credit=s) for s in ["a", "a", "b", "b", None]]
        result = benchmarks.strategy_test(rows, "a", "b")
        self.assertEqual(result["tested"], 4)
        self.assertEqual(result["first_credits"], 0)
        self.assertEqual(result["other_credits"], 4)
        self.assertEqual(benchmarks.strategy_test(rows[:2], "a", "b")["tested"], 0)

    def test_family_and_budget_controls(self):
        rows = []
        for i in range(12):
            win = i % 6 < 4
            rows.append(
                dict(
                    area="a",
                    family=str(i // 6),
                    profile="economy",
                    identity=str(i),
                    verdict="verified" if win else "unsuccessful",
                    credit=None,
                    strategies={},
                    score=20,
                    raw=20,
                    difficulty=30 if i < 6 else 10,
                    search_launches=2 if win else 5,
                    request_match="r",
                    budget_scope="v",
                    total_usd=1,
                )
            )
        result = benchmarks.reviewed(rows)
        recs = [r["action"] for r in result["recommendations"]]
        self.assertEqual(recs.count("validate_family_offset"), 2)
        self.assertEqual(recs.count("test_worker_checkpoint"), 2)
        self.assertEqual(result["budget_holdouts"][0]["excess_worker_launches"], 6)
        rows[0]["search_launches"] = 4
        risk = benchmarks.reviewed(rows[:6])
        self.assertEqual(risk["budget_holdouts"][0]["verified_above_threshold"], 1)
        self.assertNotIn(
            "test_worker_checkpoint", [x["action"] for x in risk["recommendations"]]
        )
        rows[0]["total_usd"] = None
        self.assertNotIn(
            "test_worker_checkpoint",
            [x["action"] for x in benchmarks.reviewed(rows[:6])["recommendations"]],
        )
