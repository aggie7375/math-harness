"""Offline screening, retrieval, reservation, replay and pricing boundaries."""

import json
import unittest
from unittest.mock import patch

from math_harness import (
    benchmarks,
    costs,
    evaluation,
    lab,
    ledger,
    novelty,
    retrieval,
    search,
    supervision,
)
from math_harness.director import Config, Run
from math_harness.prooftrace import read
from math_harness.runtime import BudgetExhausted, write
from tests import test_evaluation as histories
from tests import test_profiles as profiles
from tests import test_pursuit as pursuit


class Reliability(unittest.TestCase):
    def setUp(self):
        self.t = histories.Evaluation()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
        self.c = self.t.c
        self.root = self.c.root
        self.path = self.root / "cases.json"

    def test_qualifications_and_subparts(self):
        topic = "Erdős Problem #1082(i)"
        spec = novelty.scoped(novelty.plan(topic), topic)
        for title, reason in [
            ("Can we prove Erdős #1082(i)?", "question"),
            ("An attempted proof of Erdős #1082(i)", "failed"),
            ("A withdrawn solution to Erdős #1082(i)", "withdrawn"),
            ("If we prove Erdős #1082(i), new consequences follow", "conditional"),
            ("A solution to Erdős #1082(i) remains unknown", "tentative"),
        ]:
            result = novelty.classify(
                novelty.hit(title, "https://example.org", "", ""), spec
            )
            self.assertEqual(result["claim_qualifier"], reason)
            self.assertFalse(result["flagged"])
        for suffix, flag in [("(i)", True), ("(ii)", False), ("", False)]:
            result = novelty.classify(
                novelty.hit(
                    "We give a negative answer to Erdős #1082" + suffix,
                    "https://example.org",
                    "",
                    "",
                ),
                spec,
            )
            self.assertEqual(result["flagged"], flag)

    def test_offline_retrieval_and_failures(self):
        with (
            patch.object(novelty, "search", side_effect=AssertionError("network")),
            patch.object(
                novelty, "follow_deposits", side_effect=AssertionError("deposit")
            ),
        ):
            result = retrieval.benchmark()
            self.assertEqual(result, read(benchmarks.ROOT / "evidence", "retrieval"))
            data = result["overall"]
            self.assertEqual(data["cases"], 10)
            for key in (
                "query_recall",
                "recall_at_20",
                "inline_recall",
                "decision_accuracy",
            ):
                self.assertEqual(data[key], 1)
            case = read(benchmarks.ROOT / "benchmarks", "retrieval")[0]
            case["responses"][0]["terms"] = ["missing query"]
            write(self.path, [case])
            data = retrieval.benchmark(self.path)["overall"]
            self.assertEqual(data["query_recall"], 0)
            self.assertEqual(data["missed_stops"], 1)
            self.assertEqual(data["decision_accuracy"], 0)

    def test_retrieval_rank_and_inline_limits(self):
        case = read(benchmarks.ROOT / "benchmarks", "retrieval")[0]
        hits = case["responses"][0]["hits"]
        hits.insert(
            0, dict(title="Solution of Erdős #1082(i)", url="https://example.org/high")
        )
        hits.extend(
            dict(title="Erdős #1082(i) is false.", url=f"https://example.org/{i}")
            for i in range(25)
        )
        case["expected"] = [hits[8]["url"], hits[-1]["url"]]
        row = retrieval.score(case)
        self.assertEqual((row["retrieved"], row["ranked"], row["inline"]), (2, 1, 0))
        with self.assertRaises(ValueError):
            retrieval.score(dict(case, expected=["not present"]))

    def test_retrieval_cli(self):
        self.assertEqual(
            json.loads(self.c.cli("--retrieval-benchmark")), retrieval.benchmark()
        )
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            self.c.cli("--retrieval-benchmark", "--live")

    def test_review_prices_follow_routes(self):
        for opts, price in [
            ({}, 1.30),
            ({"lean": True}, 1.94),
            ({"lean_modules": True}, 2.58),
        ]:
            cfg = Config(model=profiles.MODEL, **opts)
            self.assertEqual(cfg.review_usd(), price)
            self.assertEqual(cfg.downstream("integrate"), cfg.formal_calls * 320000000)
        cfg = Config(
            model=profiles.MODEL,
            raw_tokens=True,
            routes={"check": dict(model="gpt-6-luna")},
        )
        self.assertEqual(cfg.review_usd(), 0.984)
        self.assertEqual(cfg.downstream("check"), 650000000)
        self.assertIsNone(Config().review_usd())
        plan = json.loads(
            self.c.cli("--plan", "--topic", "math", "--model", profiles.MODEL)
        )
        self.assertEqual(plan["review_reserve_usd"], 1.30)

    def test_atomic_shared_review_allowance(self):
        cfg = Config(
            root=self.root, model=profiles.MODEL, cost_cap=costs.parse_cap("1.94")
        )
        run = Run(cfg, "test", "example")
        self.assertEqual(run.affordable(["direct", "counter", "algebra"]), 2)
        for index in range(2):
            run.budget.begin("test", str(index), "worker", profiles.MODEL, "msg", 8000)
        with self.assertRaisesRegex(BudgetExhausted, "preserving"):
            run.budget.begin("test", "other", "worker", profiles.MODEL, "msg", 8000)
        self.assertEqual(run.affordable(["direct"]), 0)
        self.assertEqual(len(run.store.cost_rows()), 2)

    def test_expensive_batch_narrows_and_finishes(self):
        self.c.worker = lambda data: profiles.answer(
            "candidate", "x=7", "none", "advance"
        )
        self.c.run_job("narrow", "--cost-cap", "1.80")
        self.assertEqual(self.c.roles.count("worker"), 1)
        self.assertEqual(self.c.read("narrow")["status"], "human_review")
        self.assertEqual(
            self.c.read("narrow", "usage")["cost_guard"]["review_reserve_usd"], 1.3
        )
        self.assertIn("integrate", self.c.roles)

    def test_pause_then_increase_without_rebuying_clearance(self):
        with self.assertRaisesRegex(BudgetExhausted, "review"):
            self.c.run_job("tight", "--cost-cap", "1.40")
        self.assertNotIn("worker", self.c.roles)
        self.c.run_job("tight", "--cost-cap", "3")
        self.assertEqual(self.c.roles.count("scout"), 1)
        self.assertEqual(self.c.roles.count("priority"), 1)
        self.assertIn("worker", self.c.roles)

    def test_cost_mismatch_with_consistent_arithmetic(self):
        folder = self.t.job("one", "verified", "direct")
        before = evaluation.evaluate(self.root)["data"]["totals"]["known_usd"]
        usage = read(folder, "usage")
        usage["records"][0]["api_cost"].update(known_usd=999, total_usd=999)
        write(folder / "usage.json", usage)
        out = self.root / "bundle"
        summary = supervision.inspect_job(folder, export=out)["sections"]
        state = summary["state"]
        self.assertTrue(state["phase_reconciled"])
        self.assertFalse(state["reconciled"])
        self.assertEqual(state["ledger_state"], "mismatch")
        self.assertEqual(
            read(out, "analysis")["ledger_check"]["changed"],
            [usage["records"][0]["id"]],
        )
        self.assertIn("Ledger mismatch", (out / "performance.md").read_text())
        data = evaluation.evaluate(self.root)["data"]
        self.assertEqual(data["totals"]["known_usd"], before)
        self.assertIsNone(data["totals"]["usd_per_outcome"]["verified"])
        self.assertIsNone(data["history"][0]["match"])
        self.assertIsNone(data["history"][0]["strategies"]["direct"]["usd"])

    def test_ticket_sets_and_unavailable_ledger(self):
        folder = self.t.job("one")
        rows = read(folder, "usage")["records"]
        self.assertEqual(ledger.check(folder, rows)["state"], "matched")
        self.assertEqual(ledger.check(folder, rows[1:])["missing"], [rows[0]["id"]])
        self.assertEqual(ledger.check(folder, rows + rows[:1])["duplicates"], 1)
        self.assertEqual(
            ledger.check(self.root / "outside" / "one", rows)["state"], "unavailable"
        )
        self.assertFalse((self.root / "outside").exists())

    def test_failed_archive_preserves_spend(self):
        self.t.job("good", "verified", "direct")
        f = self.t.job("damaged")
        amount = read(f, "usage")["job_api_cost"]["known_usd"]
        (f / "branch0-1.json").unlink()
        d = evaluation.evaluate(self.root)["data"]
        self.assertEqual(d["excluded_known_usd"]["damaged"], amount)
        self.assertIsNone(d["totals"]["usd_per_outcome"]["verified"])

    def test_clearance_is_not_reranking(self):
        c = pursuit.Automatic()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.test_prior_then_uncertain_then_clear_and_continuation()
        replay = evaluation.replay_selection(c.read("selection"))
        self.assertFalse(replay["changed"])
        self.assertTrue(replay["screened_past_first"])
        with patch("math_harness.profiles.score", return_value=95):
            changed = evaluation.replay_selection(c.read("selection"))
        self.assertTrue(changed["eligibility_changed"])
        self.assertFalse(changed["final_choice_known"])

    def test_structure_based_recipes(self):
        tools = lab.RECIPES
        self.assertEqual(
            search.relevant_tools("A smooth map between compact manifolds", tools), {}
        )
        mixed = search.relevant_tools(
            "A graph polynomial, formal series reversion and CNF clauses", tools
        )
        self.assertEqual(
            set(mixed), {"graph", "poly_factor", "smt", "series_inverse", "sat"}
        )
        self.assertEqual(
            set(search.relevant_tools("prime factors", tools)), {"pari", "composite"}
        )
        self.assertEqual(
            search.relevant_tools("prime factors", {"sage": "S", "wolfram": "W"}),
            {"sage": "S"},
        )
        self.assertNotIn("graph", search.relevant_tools("autobiography", tools))

    def test_interrogative_title_requires_separate_body_claim(self):
        topic = "Erdős Problem #1082(i)"
        spec = novelty.scoped(novelty.plan(topic), topic)
        for body, flag in [
            ("We disprove Erdős #1082(i).", True),
            ("We prove Erdős #1082(ii).", False),
            ("We prove a lemma.", False),
        ]:
            row = novelty.hit(
                "Can we solve Erdős #1082(i)?", "https://example.org", body, ""
            )
            self.assertEqual(novelty.classify(row, spec)["flagged"], flag)

    def test_withdrawal_cannot_be_outvoted_by_stale_index(self):
        case = read(benchmarks.ROOT / "benchmarks", "retrieval")[0]
        url = case["expected"][0]
        case["responses"].append(
            dict(
                source="DataCite",
                terms=["Erdős"],
                hits=[dict(title="Withdrawn proof of Erdős #1082(i)", url=url)],
            )
        )
        self.assertEqual(retrieval.score(case)["decision"], "review")
        case["responses"][1]["hits"][0]["url"] = url + "/different-paper"
        self.assertEqual(retrieval.score(case)["decision"], "possible_prior")

    def test_discovery_reserves_solver_and_reviews(self):
        cfg = Config(
            root=self.root,
            automatic=True,
            profile="economy",
            model=profiles.MODEL,
            cost_cap=costs.parse_cap("2"),
        )
        self.assertEqual(cfg.downstream("scout"), 1950000000)
        self.assertEqual(cfg.downstream("priority", "before-1"), 1620000000)
        self.assertEqual(cfg.downstream("priority", "refresh"), 320000000)
        self.assertEqual(cfg.downstream("solve"), 1300000000)

    def test_unavailable_ledger_keeps_archive_separate(self):
        self.t.job("one", "verified", "direct")
        with patch.object(ledger, "receipts", return_value=None):
            data = evaluation.evaluate(self.root)["data"]
        self.assertEqual(data["totals"]["ledger_states"], {"unavailable": 1})
        self.assertGreater(data["totals"]["known_usd"], 0)
        self.assertIsNone(data["totals"]["total_usd"])
        self.assertIsNone(data["history"][0]["match"])

    def test_sibling_retained_in_receipt_and_legacy_prompt(self):
        topic = "Erdős Problem #1082(i)"
        spec = novelty.scoped(novelty.plan(topic), topic)
        report = novelty.scan(
            spec,
            replay=lambda source, terms: [
                novelty.hit(
                    "Proof of Erdős #1082(ii)", "https://example.org/sibling", "", ""
                ),
                novelty.hit(
                    "Notes on Erdős #1082(i)", "https://example.org/exact", "", ""
                ),
            ],
        )
        self.assertEqual(len(report["hits"]), 2)
        self.assertEqual(novelty.summary(report)["sibling_hits_in_receipt"], 1)
        self.assertEqual(len(novelty.summary(report)["leads"]), 1)
        report.pop("inline_policy")
        self.assertEqual(len(novelty.summary(report)["leads"]), 2)
