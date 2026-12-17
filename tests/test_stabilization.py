"""Scripted discovery, historical replay and guard checks. No live adapters."""

import json
import time
import unittest
from copy import deepcopy
from unittest.mock import patch

from math_harness import discovery, evaluation, literature, pursuit
from math_harness.runtime import BudgetExhausted, Pause
from tests import test_pursuit as auto
from tests.test_literature import EVIDENCE, finding, rerun


def proposal(name, field="algebra"):
    return dict(
        auto.lead(name),
        field=field,
        tractability="Use a parity invariant",
        partial_results="The even case is open",
        title="Finite sums",
        authors="Sample",
        keywords="finite sums, polynomials",
    )


class Stabilization(unittest.TestCase):
    def setUp(self):
        self.c = c = auto.Automatic()
        c.setUp()
        self.addCleanup(c.doCleanups)

    def test_collect_and_replay(self):
        c = self.c
        c.batches = [auto.scout(proposal(str(i))) for i in range(3)]
        c.ratings = [[58], [56, 22]]
        c.launch()
        self.assertEqual(
            [r for r, _ in c.calls[:5]],
            ["scout", "assessor", "scout", "scout", "assessor"],
        )
        steering = c.calls[3][1]["routing"]
        self.assertIn("algebra", steering["diversify_from"])
        self.assertEqual(steering["obstacles"][0]["score"], 58)
        self.assertEqual(c.read("status")["selection"]["identity"], "2")
        self.assertEqual(
            c.read("usage")["yield_metrics"]["candidates_per_assessment"], 1.5
        )
        calls = len(c.calls)
        c.launch()
        self.assertEqual(len(c.calls), calls)

    def test_difficulty_before_retrieval_and_no_repurchase(self):
        c = self.c
        c.batches = [auto.scout(proposal("A"))] * 2
        c.ratings = [[57]]
        c.launch("old", "economy", "--discovery-rounds", "1")
        self.assertEqual(c.query.call_count, 0)
        with patch("time.time", return_value=time.time() + 25000):
            c.launch("same", "economy", "--discovery-rounds", "1")
        self.assertEqual(
            c.read("discovery", "same")["leads"][0]["reason"], "known_difficulty"
        )
        self.assertEqual([r for r, _ in c.calls], ["scout", "assessor", "scout"])
        c.batches = [
            auto.scout(
                dict(proposal("A"), partial_results="A new reduction to the odd case")
            )
        ]
        c.ratings = [[25]]
        c.launch("new")
        self.assertGreater(c.query.call_count, 0)
        self.assertIn("priority", [r for r, _ in c.calls])

    def test_expired_rejected_round_reuses_history_only(self):
        c = self.c
        c.batches = [auto.scout(proposal("first")), auto.scout(proposal("next"))]
        c.ratings = [[18], [19]]
        c.verdicts = ["prior", "clear"]
        with self.assertRaises(BudgetExhausted):
            c.launch("auto", "economy", "--discovery-cap", "3")
        baseline = (c.home / "auto/round-1.json").read_bytes()
        self.assertEqual(
            evaluation.evaluate(c.root)["data"]["totals"]["rounds_replayed"], 1
        )
        with patch("time.time", return_value=time.time() + 25000):
            c.launch("auto", "economy", "--discovery-cap", "7")
        self.assertEqual((c.home / "auto/round-1.json").read_bytes(), baseline)
        self.assertEqual(c.read("status")["selection"]["identity"], "next")
        self.assertEqual(sum(r == "priority" for r, _ in c.calls), 2)

    def test_interrupted_launch(self):
        c = self.c
        with (
            patch("math_harness.director.agent", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            c.launch()
        self.assertEqual(c.read("pause")["reason"], "KeyboardInterrupt")
        self.assertEqual(c.read("usage")["failure"]["stage"], "discovery")
        with self.assertRaisesRegex(Pause, "already recorded"):
            c.launch()
        self.assertEqual(len(c.calls), 0)

    def test_no_credit_for_final_prior(self):
        c = self.c
        r = auto.Run(
            auto.Config(root=c.root, profile="economy", automatic=True), "trial", "open"
        )
        with c.store.db() as db:
            for i in range(3):
                db.execute(
                    "INSERT INTO strategies VALUES(?,?,?,?,?,?,?,?,?)",
                    (str(i), 1, "economy", "general", "testable", "graphs", 1, 1, 1),
                )
                db.execute(
                    "INSERT INTO discoveries VALUES(?,?)",
                    (str(i), json.dumps(dict(status="prior"))),
                )
        self.assertEqual(pursuit.strategy_order(r)[1], [])

    def test_reserve_attempted_not_uncertain(self):
        c = self.c
        cfg = auto.Config(root=c.root, profile="economy", automatic=True)
        a = auto.Run(cfg, "first", "general")
        for identity, reason in [("done", "partial"), ("gap", "uncertain")]:
            discovery.remember(a, proposal(identity), reason)
        with patch("time.time", return_value=time.time() + 25000):
            self.assertEqual(
                discovery.history(auto.Run(cfg, "second", "general")),
                {"done": "partial"},
            )

    def test_citations_do_not_change_historical_policy(self):
        result = rerun()
        extra = dict(finding(99), source="[Source](https://example.org/paper/99)")
        result["assessment"]["additional"] = [extra]
        original = deepcopy(result)
        self.assertEqual(literature.gate(result, EVIDENCE)["decision"], "uncertain")
        evidence = dict(EVIDENCE, plain_citations=1)
        self.assertEqual(literature.gate(result, evidence)["decision"], "clear")
        self.assertEqual(result, original)
        extra["source"] = "[https://other.org](https://example.org/paper/99)"
        self.assertEqual(literature.gate(result, evidence)["decision"], "uncertain")

    def test_unknown_public_evidence_never_authorizes_work(self):
        c = self.c
        c.batches = [auto.scout(proposal("first"))]
        c.ratings = [[20]]
        args = ("auto", "economy", "--discovery-rounds", "1")
        with patch(
            "math_harness.novelty.scan",
            return_value=dict(decision="insufficient", queries={}, gaps=["GitHub"]),
        ):
            c.launch(*args)
        self.assertEqual(c.read("status")["status"], "discovery_exhausted")
        c.launch(*args)
        self.assertEqual([role for role, _ in c.calls], ["scout", "assessor"])

    def test_history_cannot_rewrite_unselected_assessment(self):
        c = self.c
        c.batches = [auto.scout(proposal("one"))]
        c.ratings = [[58]]
        with self.assertRaises(BudgetExhausted):
            c.launch("auto", "economy", "--discovery-cap", "3")
        old = c.read("round-1")
        old["report"]["candidates"][0]["statement"] = "A different question."
        auto.write(c.home / "auto/round-1.json", old)
        self.assertIn("auto", evaluation.evaluate(c.root)["data"]["excluded"])
        with self.assertRaises(Pause):
            c.launch("auto", "economy", "--discovery-cap", "8")
        self.assertEqual(len(c.calls), 2)

    def test_limited_round_assesses_singleton_without_waiting(self):
        c = self.c
        c.batches = [auto.scout(proposal("a")), auto.scout(proposal("b"))]
        c.ratings = [[50], [19]]
        c.launch("auto", "economy", "--discovery-cap", "5")
        self.assertEqual(c.read("status")["selection"]["identity"], "b")
        self.assertEqual(c.read("usage")["yield_metrics"]["eligible_fraction"], 0.5)
        self.assertIn("Sample", str(c.read("novelty-before")["result"]["spec"]))

    def test_conflicting_carryover_keeps_valid_sibling(self):
        c = self.c
        c.batches = [
            auto.scout(proposal("one")),
            auto.scout(proposal("two")),
            auto.scout(
                dict(proposal("two"), statement="A different target."),
                proposal("three"),
            ),
        ]
        c.ratings = [[55], [21]]
        c.launch()
        self.assertEqual(c.read("status")["selection"]["identity"], "three")
        self.assertEqual([x["identity"] for x in c.calls[4][1]["leads"]], ["three"])

    def test_no_extra_public_lookup_on_rejected_history(self):
        c = self.c
        c.batches = [auto.scout(proposal("x")), auto.scout(proposal("y"))]
        c.ratings = [[57], [58]]
        c.launch("auto", "economy", "--discovery-rounds", "2")
        self.assertEqual(c.query.call_count, 0)
        with patch("time.time", return_value=time.time() + 25000):
            c.launch("auto", "economy", "--discovery-rounds", "2")
        self.assertEqual(c.read("usage")["fresh_calls"], 0)
        self.assertEqual(c.query.call_count, 0)

    def test_guard_preview(self):
        data = json.loads(
            self.c.cli(
                "--plan",
                "--profile",
                "economy",
                "--until-selected",
                "--until-solved",
                "--usage-cap",
                "15",
            )
        )
        self.assertEqual(data["controls"]["account"], "guarded")
        self.assertEqual(data["controls"]["usage_cap_points"], 15)
        self.assertIsNone(data["controls"]["solver_limit"])
