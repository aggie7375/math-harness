"""Offline empirical benchmarks with simulated histories and explicit labels."""

import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from math_harness import benchmarks, evaluation, outcomes, revisions
from math_harness.runtime import encode, lock, write
from tests import test_profiles as cases


class Evaluation(unittest.TestCase):
    def setUp(self):
        self.c = self.history()
        self.path = self.c.root / "report.json"

    def history(self):
        c = cases.ProfileTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        return c

    def job(
        self,
        name,
        verdict=None,
        credit=None,
        *,
        case=None,
        identity=None,
        revision="a",
        candidate=False,
        flags=(),
    ):
        c = case or self.c
        key = identity or name
        c.scout = cases.scout(
            dict(
                cases.candidate(key, 15),
                statement="Question" + key,
                primary="https://" + key + ".invalid/" + key,
            )
        )
        if candidate or verdict == "verified":
            c.worker = lambda data: cases.answer("candidate", "n=40", "none", "advance")
        else:
            c.worker = lambda data: cases.answer()
        with (
            patch("math_harness.revisions.revision", return_value=revision * 64),
            patch("math_harness.knowledge.reviewed", return_value=[]),
        ):
            c.run_job(name, *flags)
        if verdict:
            outcomes.record(
                c.store, name, verdict, "private-review-reference", 25, credit
            )
        return c.root / "live" / name

    def test_bundled_labels_and_custom_errors(self):
        result = benchmarks.challenge()
        self.assertEqual(result["overall"]["cases"], 64)
        self.assertEqual(
            result, json.loads((benchmarks.ROOT / "evidence/novelty.json").read_text())
        )
        self.assertEqual(result["overall"]["accuracy"], 1)
        c = dict(
            id="case",
            topic="Erdős Problem #1082(i)",
            group="test",
            title="Proof of Erdős #1082(ii)",
            flag=True,
        )
        write(self.path, [c])
        result = benchmarks.challenge(self.path)
        self.assertEqual(result["overall"]["fn"], 1)
        self.assertIsNone(result["overall"]["precision"])
        self.assertEqual(result["overall"]["recall"], 0)
        for bad in (
            [],
            [dict(c, flag=1)],
            [c, dict(c, id="other")],
            [c, dict(c, title="other")],
        ):
            write(self.path, bad)
            with self.assertRaises(ValueError):
                benchmarks.challenge(self.path)

    def test_read_only_replay_and_no_self_credit(self):
        folder = self.job("new", candidate=True)
        self.job("partial", "unsuccessful")
        live = folder.parent

        def snapshot():
            return {p: p.read_bytes() for p in live.rglob("*") if p.is_file()}

        before = snapshot()
        with (
            patch("math_harness.director.agent", side_effect=AssertionError),
            patch("math_harness.novelty.search", side_effect=AssertionError),
        ):
            report = evaluation.evaluate(self.c.root)
            self.assertEqual(report, evaluation.evaluate(self.c.root))
        self.assertEqual(before, snapshot())
        self.assertNotIn("private-review-reference", encode(report))
        self.assertNotIn("Euler polynomial", encode(report))
        data = report["data"]
        self.assertEqual(data["totals"]["handoffs"], 1)
        self.assertEqual(data["totals"]["verified"], 0)
        self.assertEqual(data["totals"]["scouts_replayed"], 2)
        self.assertGreater(data["totals"]["unsuccessful_cost"]["total_usd"], 0)
        self.assertEqual(data["reviewed"]["reviews"], 1)
        self.assertFalse(data["reviewed"]["recommendations"])
        self.assertEqual(data["strategy_activity"]["direct"]["jobs"], 2)
        write(self.path, report)
        with patch("math_harness.profiles.score", return_value=90):
            compared = evaluation.evaluate(self.c.root, baseline=self.path)["data"]
        self.assertEqual(compared["comparison"]["same_archive_replays"], 2)
        self.assertEqual(compared["comparison"]["matched"], 0)
        self.assertEqual(compared["totals"]["selection_changes"], 2)
        self.assertEqual(compared["comparison"]["replay_changes"]["new"], ["selection"])

    def test_stale_and_damaged_evidence(self):
        folder = self.job("one", "verified", "direct")
        with self.c.store.db() as db:
            row = json.loads(db.execute("SELECT review FROM feedback").fetchone()[0])
            db.execute(
                "UPDATE feedback SET review=?",
                (encode(dict(row, fingerprint="changed")),),
            )
        data = evaluation.evaluate(self.c.root)["data"]
        self.assertEqual(data["reviewed"]["reviews"], 0)
        self.assertTrue(data["history"][0]["ignored_feedback"])
        with lock(folder / ".lock"):
            self.assertEqual(
                evaluation.evaluate(self.c.root)["data"]["excluded"]["one"], "active"
            )
        (folder / "branch0-1.json").unlink()
        data = evaluation.evaluate(self.c.root)["data"]
        self.assertIn("one", data["excluded"])
        self.assertFalse(data["history"])

    def test_missing_telemetry_and_pause(self):
        folder = self.job("one", "verified", "direct")
        usage = self.c.read("one", "usage")
        usage.pop("provenance")
        usage["records"][0]["api_cost"]["total_usd"] = None
        write(folder / "usage.json", usage)
        write(folder / "pause.json", dict(status="budget_exhausted", reason="test"))
        report = evaluation.evaluate(self.c.root)["data"]
        self.assertEqual(report["totals"]["handoffs"], 0)
        self.assertIsNone(report["totals"]["total_usd"])
        self.assertGreater(report["totals"]["known_usd"], 0)
        self.assertIsNone(report["history"][0]["revision"])
        self.assertFalse(report["reviewed"]["reviews"])

    def test_recommendations_only_from_distinct_reviews(self):
        for i in range(3):
            self.job("job" + str(i), "verified", "direct")
        report = evaluation.evaluate(self.c.root)["data"]["reviewed"]
        self.assertEqual(report["calibration"]["graphs"]["leave_one_out"]["mae"], 10)
        self.assertEqual(report["recommendations"][0]["first"], "direct")
        self.job("four", "unsuccessful")
        data = evaluation.evaluate(self.c.root)["data"]
        report = data["reviewed"]
        self.assertEqual(report["calibration"]["graphs"]["leave_one_out"]["mae"], 0)
        self.assertEqual(report["calibration"]["graphs"]["recorded"]["mae"], 7.5)
        self.assertEqual(
            report["recommendations"][0]["action"], "validate_difficulty_offset"
        )
        duplicate = benchmarks.reviewed(data["history"] + data["history"][:1])
        self.assertEqual(duplicate["excluded_repeated"], 2)
        self.assertEqual(duplicate["distinct_used"], 3)

    def test_no_attribution_for_uncredited_success(self):
        self.job("one", "verified")
        for strategy in evaluation.evaluate(self.c.root)["data"]["reviewed"][
            "strategies"
        ]:
            self.assertEqual(strategy["verified_jobs"], 1)
            self.assertIsNone(strategy["credit_rate"])

    def test_matched_revisions(self):
        self.job("first", "unsuccessful", identity="same")
        write(self.path, evaluation.evaluate(self.c.root))

        def compare(current):
            return evaluation.evaluate(current.root, baseline=self.path)["data"][
                "comparison"
            ]

        current = self.history()
        self.job(
            "next", "verified", "direct", case=current, identity="same", revision="b"
        )
        report = compare(current)
        self.assertEqual(report["matched"], 1)
        group = report["by_revision"][0]
        self.assertEqual(group["reviewed_success"]["mean_delta"], 1)
        self.assertGreater(group["metrics"]["total_usd"]["mean_delta"], 0)
        self.assertEqual(group["metrics"]["candidate"]["increased"], 1)
        for revision, identity, flags in [
            ("a", "same", ()),
            ("b", "other", ()),
            ("b", "same", ("--cap", "19")),
        ]:
            other = self.history()
            self.job(
                "other", case=other, identity=identity, revision=revision, flags=flags
            )
            self.assertEqual(compare(other)["matched"], 0)
        altered = json.loads(self.path.read_text())
        altered["data"]["history"][0]["total_usd"] = 0
        write(self.path, altered)
        with self.assertRaisesRegex(ValueError, "baseline"):
            compare(current)

    def test_missing_pairs_and_ambiguity(self):
        self.job("job")
        old = evaluation.evaluate(self.c.root)["data"]
        row = dict(old["history"][0], revision="b" * 64, archive="new", total_usd=None)
        current = dict(old, history=[row])
        pair = benchmarks.compare(old, current)["by_revision"][0]
        self.assertEqual(pair["metrics"]["total_usd"]["pairs"], 0)
        self.assertIsNone(pair["reviewed_success"]["mean_delta"])
        current["history"].append(row)
        self.assertEqual(benchmarks.compare(old, current)["matched"], 0)

    def test_provenance_and_cli(self):
        first = dict(revision="a", settings="s")
        second = dict(first, revision="b")
        self.assertEqual(revisions.provenance(first, 3, 0, second), first)
        self.assertTrue(revisions.provenance(first, 4, 1, second)["mixed_or_unknown"])
        self.assertTrue(revisions.provenance(None, 4, 1, second)["mixed_or_unknown"])
        self.job("job")
        cmd = [sys.executable, "-B", "harness.py", "--root", str(self.c.root)]
        output = subprocess.check_output(cmd + ["--evaluate"])
        self.assertEqual(json.loads(output), evaluation.evaluate(self.c.root))
        for args in [
            ["--evaluate", "--live"],
            ["--novelty-benchmark", "--plan"],
            ["--baseline", "missing"],
        ]:
            self.assertEqual(
                subprocess.run(cmd + args, capture_output=True).returncode, 2
            )
