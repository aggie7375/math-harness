"""Offline scheduling, exact experiments and obligation provenance."""

import unittest
from unittest.mock import patch

import replay
from math_harness import deductions, fixture, lab, performance, planning, prooftrace
from math_harness.runtime import BudgetExhausted, encode
from tests import test_coordination as cases
from tests.test_knowledge import review

BRIEF = "Set Y=X+1. Hence Y-1=X proving the claim."


class Allocation(unittest.TestCase):
    def setUp(self):
        self.c = c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.target["attack"] = BRIEF
        c.responses.update(
            {
                "referee-0": fixture.respond("pass", "referee"),
                "check-0": fixture.respond("pass", "check"),
            }
        )

    def graph(self):
        return cases.load(self.c.folder / "obligations.json")["data"]

    def test_narrow_opening_and_independence(self):
        c = self.c
        c.responses["branch0-1"] = cases.advance("x=7", decision="candidate")
        r = c.run_case(strategies=3, workers=3)
        self.assertEqual(r.tree.schedule, [["branch0", "branch1"]])
        self.assertEqual(c.inputs("branch0-1")["attack_brief"], BRIEF)
        second = c.inputs("branch1-1")
        self.assertNotIn(BRIEF, encode(second))
        self.assertNotIn("notes", second)
        self.assertIn("minimal witness", second["method"])
        self.assertNotIn("branch2-1", c.calls)
        self.assertEqual(
            cases.load(c.folder / "proofs.json")["planning"]["independent"],
            ["branch1-1"],
        )
        self.assertEqual(cases.load(c.folder / "status.json")["status"], "human_review")
        self.assertEqual(c.run_case(strategies=3, workers=3).calls, 0)

    def test_gap_does_not_suppress_broad_exploration(self):
        self.c.target["attack"] = BRIEF + " The unresolved step is uniform control."
        r = self.c.run_case(strategies=3, workers=3)
        self.assertEqual(len(r.tree.schedule[0]), 3)
        self.assertEqual(self.graph()["opening"], "parallel exploration")

    def test_deferred_route_after_failure(self):
        r = self.c.run_case(strategies=3, workers=3, search=3)
        self.assertEqual(r.tree.schedule, [["branch0", "branch1"], ["branch2"]])
        self.assertNotIn("attack_brief", self.c.inputs("branch2-1"))

    def test_prioritize_refutation(self):
        self.c.target.update(attack="Test boundaries.")
        self.c.target["ratings"].update(
            proof_complexity=90, counterexample_difficulty=15
        )
        r = self.c.run_case(strategies=4, workers=2, search=4)
        self.assertEqual(
            [r.tree.nodes[k]["strategy"] for k in r.tree.schedule[0]],
            ["counter", "experiment"],
        )

    def test_focus_rotation_and_dependency_status(self):
        c = self.c
        c.responses.update(
            {
                "before": review(
                    comparisons=[],
                    remaining="1. Establish density.\n2. Produce intervals.",
                ),
                "branch0-1": cases.advance("density one", focus_status="addressed"),
                "branch0-2": cases.advance("length p", focus_status="open"),
            }
        )
        c.run_case(strategies=1, search=2)
        self.assertIn("density", c.inputs("branch0-1")["focus"])
        self.assertIn("intervals", c.inputs("branch0-2")["focus"])
        graph = self.graph()
        self.assertEqual(graph["obligations"]["gap1"]["state"], "provisional")
        self.assertEqual(graph["obligations"]["gap2"]["state"], "open")
        self.assertEqual(cases.load(c.folder / "status.json")["status"], "partial")

    def test_targeted_algebra_child_reserves_parent(self):
        c = self.c
        c.responses.update(
            {
                "branch0-1": cases.advance(
                    "a=b",
                    obstacle="It suffices to show that the polynomial is divisible by X.",
                ),
                "branch0L0-1": cases.advance("X divides P", decision="candidate"),
            }
        )
        r = c.run_case(strategies=3, workers=3, search=4)
        self.assertEqual(
            r.tree.schedule, [["branch0", "branch1"], ["branch0L0"], ["branch0"]]
        )
        self.assertEqual(r.tree.nodes["branch0L0"]["strategy"], "algebra")
        self.assertEqual(self.graph()["tasks"]["branch0"]["children"], ["branch0L0"])
        self.assertEqual(self.graph()["tasks"]["branch0L0"]["state"], "candidate")
        self.assertIn("branch0L0", c.inputs("branch0-2")["dependencies"])
        self.assertEqual(c.run_case(strategies=3, workers=3, search=4).calls, 0)

    def test_normalization_preserves_scope(self):
        for left, right in [
            ("a=b", "b = a"),
            ("b ≥ a", r"a \le b"),
            ("x − y=0", "0=x-y"),
        ]:
            self.assertEqual(planning.signature(left), planning.signature(right))
        for left, right in [
            ("a>b", "a≥b"),
            ("m+n=0", "m-n=0"),
            ("m=n", "M=n"),
            ("x=0 for n>1", "x=0 for n>2"),
        ]:
            self.assertNotEqual(planning.signature(left), planning.signature(right))

    def test_overlap_does_not_double_count(self):
        c = self.c
        c.responses.update(
            {
                "branch0-1": cases.advance("x ≤ 4", reduction="x+1=y"),
                "branch1-1": cases.advance("4>=x", reduction="y = x+1"),
            }
        )
        r = c.run_case(search=3)
        self.assertEqual(
            self.graph()["overlaps"], [dict(step="branch1-1", earlier="branch0-1")]
        )
        self.assertEqual(len(r.tree.register.entries), 1)
        self.assertEqual(r.tree.schedule[-1], ["branch0"])
        self.assertEqual(r.tree.nodes["branch1"]["history"][0]["score"], 0)

    def test_new_consequence_of_same_route_survives(self):
        c = self.c
        c.responses.update(
            {
                "branch0-1": cases.advance("x ≤ 4", reduction="x+1=y"),
                "branch1-1": cases.advance("x ≥ 2", reduction="y = x+1"),
            }
        )
        r = c.run_case(search=4)
        self.assertEqual(len(r.tree.register.entries), 2)
        self.assertIn("Change representation", c.inputs("branch1-2")["approach"])

    def test_quarantine_and_isolation(self):
        c = self.c
        c.responses.update(
            {
                "branch0-1": cases.advance("x=7", reduction="I withdraw this claim."),
                "blind-1": cases.advance("blind private argument"),
            }
        )
        c.run_case(search=2, blind=True)
        self.assertNotIn("blind private argument", encode(self.graph()))
        self.assertNotIn("branch0-1", self.graph()["steps"])
        self.assertNotIn("attack_brief", c.inputs("blind-1"))

    def test_falsification_detail_and_replay(self):
        c = self.c
        c.responses["branch1-1"] = cases.advance("x=9", method_check="Tested a witness")
        r = c.run_case(search=2)
        self.assertIn(
            "missing_falsification_detail",
            r.tree.nodes["branch1"]["history"][-1]["advisories"],
        )
        self.assertNotIn("branch1-1", r.tree.register.quarantine)
        self.assertEqual(replay.audit_proof(c.folder)["flagged"], 0)
        self.assertFalse(
            deductions.inspect_packet(
                c.responses["branch1-1"], "counter", True, strict=True
            )
        )

    def test_digit_run_receipt(self):
        c = self.c
        c.target.update(
            identity="arXiv:1810.03533v3#Conjecture-2.16",
            statement="Does the digit-sum compositional inverse have bounded nonzero runs?",
        )
        c.run_case(search=2)
        exp = c.inputs("branch1-1")["experiments"][0]
        self.assertEqual(exp["name"], "digit_runs")
        self.assertEqual(exp["output"]["bound"], 5)
        self.assertTrue(exp["output"]["finite_only"])
        self.assertIsNone(exp["output"]["first_violation"])
        with patch(
            "math_harness.search.experiment", side_effect=AssertionError("must replay")
        ):
            self.assertEqual(c.run_case(search=2).calls, 0)

    def test_small_prime_and_invalid_inputs(self):
        result = lab.calculate("digit_runs", [2, 32])
        self.assertIsNone(result["bound"])
        self.assertEqual(result["longest_constant_nonzero"], 4)
        for p, n in [(4, 30), (5, 257), (True, 100)]:
            with self.assertRaises(ValueError):
                lab.calculate("digit_runs", [p, n])

    def test_formalization_ranking_and_alternate(self):
        c = self.c
        c.responses["branch0-1"] = cases.advance(
            "x=7",
            decision="candidate",
            proof="Claim 1. By Theorem A, convergence and formal series suffice.",
        )
        c.responses["check-0"]["alternative_proof"] = "Direct parity argument."
        c.run_case(strategies=1)
        trace = cases.load(c.folder / "proofs.json")
        self.assertTrue(trace["alternatives"][0]["review_recommended"])
        self.assertEqual(trace["alternatives"][0]["status"], "unreviewed")
        self.assertNotIn("Direct parity", encode(c.inputs("root")))
        self.assertGreater(
            prooftrace.simplicity("By theorem exact_band", [])["score"],
            prooftrace.simplicity("By theorem exact_band", ["exact_band"])["score"],
        )

    def test_different_scope_keeps_both_advances(self):
        c = self.c
        c.responses.update(
            {
                "branch0-1": cases.advance("x=7", boundary="even n"),
                "branch1-1": cases.advance("x=7", boundary="odd n"),
            }
        )
        r = c.run_case(search=2)
        self.assertEqual(len(r.tree.register.entries), 2)
        self.assertEqual(len(self.graph()["overlaps"]), 1)

    def test_unrelated_lean_name_does_not_discount_other_citations(self):
        text = "By Theorem A. Compare exact_band."
        self.assertEqual(
            prooftrace.simplicity(text, [])["score"],
            prooftrace.simplicity(text, ["exact_band"])["score"],
        )

    def test_graph_integrity(self):
        self.c.run_case(search=2)
        graph = self.c.folder / "obligations.json"
        graph.write_text(graph.read_text().replace("branch0", "other"))
        with self.assertRaisesRegex(ValueError, "Changed obligation"):
            performance.generate(self.c.folder)

    def test_pause_retains_guards(self):
        with self.assertRaises(BudgetExhausted):
            self.c.run_case(cap=6)
        self.assertNotIn("branch0-1", self.c.calls)
        self.assertEqual(self.graph()["attempts"], 0)
