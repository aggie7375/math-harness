"""Offline checks for policy selection, allocation and scoped progress."""

import unittest
from unittest.mock import patch

from math_harness import lab, progress, scheduling
from math_harness.common import BudgetExhausted, Pause, write
from tests import test_coordination as cases
from tests.test_profiles import answer


def request(recipe, args):
    return dict(
        answer("experiment", label="pending"), experiment=recipe, arguments=args
    )


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.c = c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)

    def test_priority_and_replay(self):
        c = self.c
        c.responses = {
            "branch0-1": cases.advance("x ≤ 4", reduction="x+1=y"),
            "branch1-1": cases.advance("4>=x", reduction="y=x+1"),
        }
        run = c.run_case(search=3)
        tree = cases.load(c.folder / "tree.json")
        allocation = tree["allocations"][-1]
        self.assertEqual(allocation["remaining"], 1)
        self.assertEqual(allocation["review_reserve"], 4)
        self.assertEqual(allocation["selected"], ["branch0"])
        self.assertEqual(
            sum(allocation["eligible"]["branch0"].values()),
            run.tree.nodes["branch0"]["priority"],
        )
        self.assertLess(allocation["eligible"]["branch1"]["repeated_reduction"], 0)
        self.assertIn(
            "new_deduction", tree["nodes"]["branch0"]["history"][0]["signals"]
        )
        duplicate = tree["nodes"]["branch1"]["history"][0]
        self.assertEqual(duplicate["score"], 0)
        self.assertTrue(
            {"reformulation", "repeated_approach"} <= set(duplicate["signals"])
        )
        self.assertEqual(c.run_case(search=3).calls, 0)
        self.assertEqual(
            tree["allocations"], cases.load(c.folder / "tree.json")["allocations"]
        )

    def test_finite_exclusion_is_scoped_and_not_a_deduction(self):
        c = self.c
        c.target["statement"] = "Find polynomial roots modulo a prime"
        c.responses["branch0-1"] = request("modular_roots", "[[1,0,1],3]")
        c.responses["branch0-2"] = request("modular_roots", "[[1,0,1],3]")
        with patch("math_harness.search.experiment", wraps=lab.experiment) as execute:
            tree = c.run_case(strategies=1, search=3).tree
        self.assertEqual(execute.call_count, 1)
        first, second = tree.nodes["branch0"]["history"]
        self.assertIn("finite_exclusion", first["signals"])
        self.assertIn("repeated_approach", second["signals"])
        self.assertNotIn("finite_exclusion", second["signals"])
        receipt = tree.experiments[first["finite_exclusions"][0]]
        self.assertEqual(receipt["arguments"], [[1, 0, 1], 3])
        self.assertEqual(receipt["output"], [])
        self.assertFalse(tree.register.entries)

    def test_no_credit_for_unknown_or_failed_test(self):
        for receipt in (
            dict(name="smt", output="unknown"),
            dict(name="sat", error="timeout"),
        ):
            self.assertFalse(progress.usable(receipt))
            self.assertFalse(progress.exclusion(receipt))
        c = self.c
        c.target["statement"] = "Find polynomial roots modulo a prime"
        c.responses["branch0-1"] = request("modular_roots", "[[1],0]")
        tree = c.run_case(strategies=1, search=2).tree
        self.assertEqual(tree.allocations[-1]["eligible"]["branch0"]["experiments"], 0)
        self.assertIn("error", next(iter(tree.experiments.values())))

    def test_quarantine_stays_out_of_credit(self):
        self.c.responses["branch0-1"] = cases.advance(
            "x=1", proof="The deduction must be withdrawn."
        )
        tree = self.c.run_case(strategies=1).tree
        item = tree.nodes["branch0"]["history"][0]
        self.assertEqual(item["signals"], ["quarantined"])
        self.assertEqual(item["score"], 0)
        self.assertFalse(tree.register.entries)

    def test_unoffered_method_never_executes(self):
        c = self.c
        c.target["statement"] = "Prove continuity of a smooth function."
        c.responses["branch0-1"] = request("determinant", "[[1]]")
        with patch("math_harness.search.experiment", side_effect=AssertionError):
            tree = c.run_case(strategies=1, search=2).tree
        self.assertFalse(tree.experiments)
        self.assertEqual(
            tree.nodes["branch0"]["reason"], "experiment outside offered methods"
        )

    def test_parent_return_capacity(self):
        c = self.c
        c.responses["branch0-1"] = cases.advance(
            "n = 7", suggested_lemma="For every odd n, n + 1 is even."
        )
        tree = c.run_case(strategies=1, search=3).tree
        tree.limit = tree.total + 2
        child = tree.nodes["branch0L0"]
        self.assertEqual(scheduling.admission(tree, [child], 1), 0)
        with patch.object(tree.r, "affordable", return_value=1) as afford:
            self.assertEqual(scheduling.admission(tree, [child], 2), 0)
        afford.assert_called_once_with(["lemma", "direct"])

    def test_unfinished_batch_rechecks_review_capacity(self):
        c = self.c
        with self.assertRaises(BudgetExhausted):
            c.run_case(cap=6)
        write(c.folder / "batch-0.json", ["branch0"])
        with self.assertRaises(BudgetExhausted):
            c.run_case(cap=6)
        self.assertNotIn("branch0-1", c.calls)

    def test_unknown_policy_stops_before_search(self):
        c = self.c
        with self.assertRaises(BudgetExhausted):
            c.run_case(cap=6)
        path = c.folder / "plan.json"
        write(path, dict(cases.load(path), recipe_policy=99))
        with self.assertRaisesRegex(Pause, "Unknown saved"):
            c.run_case()
        self.assertNotIn("branch0-1", c.calls)
