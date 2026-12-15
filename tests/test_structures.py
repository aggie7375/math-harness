"""Problem routing, exact finite controls and replay without external workers."""

import json
import unittest
from unittest.mock import patch

from math_harness import benchmarks, domain_benchmark, lab, modular, structures
from tests import test_coordination as cases


class Domains(unittest.TestCase):
    def setUp(self):
        self.c = cases.Coordination()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def test_renamed_target_and_cached_receipt(self):
        c = self.c
        c.target.update(
            identity="sample#renamed",
            statement="Does the compositional inverse of the sum of digits series have prescribed zeros?",
        )
        c.run_case(search=2)
        self.assertIn("coefficient uniqueness", c.inputs("branch0-1")["approach"])
        self.assertEqual(
            c.inputs("branch1-1")["experiments"][0]["name"], "digit_inverse"
        )
        with patch("math_harness.search.experiment", side_effect=AssertionError):
            self.assertEqual(c.run_case(search=2).calls, 0)

    def test_source_alone_never_selects(self):
        c = self.c
        c.target.update(
            identity="1810.03533#conjecture-2.15",
            statement="Is the inverse of a digit map continuous?",
        )
        r = c.run_case(search=2)
        self.assertFalse(r.tree.experiments)
        self.assertEqual(c.inputs("branch1-1")["recipes"], {})
        self.assertIn("compactness", c.inputs("branch0-1")["approach"])

    def test_automatic_exact_and_cap(self):
        c = self.c
        c.target["statement"] = "Compute determinant of [[1,2],[3,4]]"
        c.run_case(search=2, experiments=1)
        x = c.inputs("branch1-1")
        self.assertEqual(x["experiments"][0]["output"], -2)
        self.assertEqual(x["recipes"], {})
        self.assertEqual(
            json.loads((c.folder / "plan.json").read_text())["structure"]["domains"],
            ["linear"],
        )

    def test_blind_has_no_seed(self):
        c = self.c
        c.target["statement"] = "Orientation of [[0,0],[1,0],[0,1]]"
        r = c.run_case(search=2, blind=True)
        self.assertFalse(r.tree.experiments)
        self.assertNotIn("configurations", c.inputs("blind-1")["approach"])

    def test_mix(self):
        profile = structures.recognize("Adjacency matrix of a graph", lab.RECIPES)
        self.assertEqual(profile["recipes"], ["determinant", "graph"])
        self.assertEqual(structures.method(profile, "algebra", 0)["domain"], "linear")
        self.assertIn(
            "incidences", structures.method(profile, "algebra", 1)["guidance"]
        )
        self.assertIn("extremal", structures.method(profile, "counter", 1)["guidance"])
        self.assertIsNone(structures.method(profile, "experiment", 0))
        self.assertIsNone(structures.recognize("Differences: [1,2]", {})["probe"])

    def test_out_of_scope(self):
        for s in [
            "Digit sum inverse map with zeros",
            "Does the compositional inverse of a base-3 digit sum series have prescribed zeros?",
            "Is G(2m,m)G(n,k)G(n,K+m)/G(n,m) unimodal?",
            "Is G(2m,m)G(n,k)G(n,k+m)/G(n,m) unimodal for unrelated data?",
            "Is a Narayana polynomial unimodal?",
            "Determinant of [[1,2]]",
            "Orientation: [[1,2],[2,1],[0,0]] plus another term",
            "Modular roots of [[1],9999]",
            "Differences: [1,2] and [1,3]",
            "G(2m,m)G(n,k)G(n,k+m)/G(n,m) is unrelated to unimodality",
        ]:
            self.assertIsNone(structures.recognize(s, lab.RECIPES)["probe"], s)

    def test_exact(self):
        for k, args, want in [
            ("determinant", [[1, 2, 3], [2, 4, 7], [3, 8, 9]], -2),
            ("orientation", [[3, 4], [3, 5], [1, 2]], 2),
            ("differences", [1, 4, 9, 16], [1, 3, 2, 0]),
            ("modular_roots", [[0, 0, 1], 12], [0, 6]),
        ]:
            self.assertEqual(lab.experiment(k, args), want)
        for k, args in [
            ("determinant", []),
            ("determinant", [[True]]),
            ("determinant", [[1] * 13] * 13),
            ("orientation", [[0, 0]] * 2),
            ("orientation", [[1, 1000001]] * 3),
            ("differences", [0] * 65),
            ("modular_roots", [[1], 1]),
            ("modular_roots", [[], 3]),
        ]:
            with self.assertRaises(ValueError):
                lab.calculate(k, args)
        with self.assertRaises(ValueError):
            lab.recipe("graph", "duplicate", None)(lambda x: x)

    def test_restructure_gate(self):
        self.assertFalse(modular.redesign_allowed([], "L1", "type mismatch"))
        self.assertTrue(modular.redesign_allowed([], "L1", "Unknown identifier"))
        self.assertFalse(
            modular.redesign_allowed(
                [dict(module="L1", redesign=True)], "L1", "Unknown identifier"
            )
        )

    def test_benchmark_and_revision_guard(self):
        result = domain_benchmark.benchmark()
        self.assertEqual(result["routing"], dict(passed=18, total=18))
        self.assertEqual(result["exact"], dict(passed=8, total=8))
        base = dict(
            evaluator="test",
            history=[],
            novelty=dict(suite_sha256="test", cases=[]),
            domains=result,
        )
        self.assertEqual(benchmarks.compare(base, base)["domain_changes"], [])
        other = dict(base, domains=dict(result, suite_sha256="other"))
        self.assertIsNone(benchmarks.compare(base, other)["domain_changes"])
