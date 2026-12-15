"""Offline budget boundaries and prompt equivalence checks."""

import tempfile
import unittest
from pathlib import Path

from math_harness import budget, costs, novelty, prompts, runtime
from math_harness.common import BudgetExhausted, Pause, write
from math_harness.config import Config
from math_harness.director import Run


class CreditPolicy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def job(self, name="test", **limits):
        cfg = Config(root=self.root, model="gpt-6.3-astra", profile="economy", **limits)
        return Run(cfg, name, "example")

    def test_shared_review_path(self):
        self.assertIs(runtime.Budget, budget.Budget)
        for opts, size in [({}, 4), ({"lean": True}, 6), ({"lean_modules": True}, 8)]:
            b = self.job(str(size), cap=size + 1, **opts).budget
            self.assertEqual(b.review_reserve, size)
            self.assertEqual(b.authorize("worker", ["direct", "counter"]), 1)
            b.begin(b.name, "one", "worker", "gpt-6.3-astra", "x", 8000)
            self.assertFalse(b.authorize("solve"))
            with self.assertRaisesRegex(BudgetExhausted, "review"):
                b.begin(b.name, "two", "synthesis", "gpt-6.3-astra", "x", 8000)
            self.assertEqual(b.authorize("referee"), 1)
            self.assertEqual(len(b.store.cost_rows(b.name)), 1)

    def test_exact_prompt_rechecked_inside_reservation(self):
        b = self.job(tokens=40000).budget
        self.assertEqual(b.authorize("worker"), 1)
        message = "π" * 9003
        with self.assertRaisesRegex(BudgetExhausted, "token"):
            b.begin(
                "test",
                "one",
                "worker",
                "gpt-6.3-astra",
                message,
                b.message_reserve(message),
            )
        self.assertFalse(b.store.cost_rows(b.name))
        self.assertTrue(b.authorize("worker"))

    def test_scout_needs_assessment_clearance_and_proof(self):
        for name, limits in [
            ("launch", dict(campaign_cap=7)),
            ("token", dict(tokens=63999)),
            ("price", dict(cost_cap=costs.parse_cap("2.59"))),
            (
                "exact",
                dict(tokens=64000, campaign_cap=8, cost_cap=costs.parse_cap("2.60")),
            ),
        ]:
            b = self.job(name, automatic=True, **limits).budget
            self.assertEqual(b.authorize("scout"), int(name == "exact"))
            if name == "exact":
                b.begin(name, "screen", "scout", "gpt-6.3-astra", "x", 8000)
            else:
                with self.assertRaises(BudgetExhausted):
                    b.begin(name, "screen", "scout", "gpt-6.3-astra", "x", 8000)

    def test_compact_clearance_keeps_inputs_and_contract(self):
        job = self.job()
        data = dict(
            target={"statement": "For every n ≥ 3, including n=3."},
            public_search=dict(
                gaps=["example.org"],
                leads=[dict(url="https://example.org", abstract="n ≥ 4")],
            ),
            prior_evidence=dict(comparison_policy=2, results=[dict(id="one")]),
        )
        fresh = prompts.prepare(job, "before", "priority", None, data)
        write(job.dir / "run.json", {})
        write(job.dir / "proof-v2.json", dict(version=2))
        for marker in ("research-v3", "knowledge-v1", "search-v2"):
            write(job.dir / (marker + ".json"), {})
        old = prompts.prepare(self.job(), "before", "priority", None, data)
        self.assertEqual(old.inputs, fresh.inputs)
        self.assertEqual(old.contract, fresh.contract)
        self.assertLess(len(fresh.message.encode()), len(old.message.encode()))
        for rule in (
            "ONLY results IDs",
            "additional",
            "site:DOMAIN",
            "format_retry",
            "version_fallback",
            "fresh final review",
        ):
            self.assertIn(rule, fresh.message)
        write(job.dir / "prompts-v2.json", dict(version=2))
        self.assertEqual(
            prompts.prepare(self.job(), "before", "priority", None, data).key, fresh.key
        )

    def test_exact_optional_repetitions_only(self):
        job = self.job()
        a, b = dict(id=1, text="same"), dict(id=2, text="same")
        data = dict(
            notes=[a, a, b], experiments=[a, a], dependencies=[a, b], target="x" * 500
        )
        req = prompts.prepare(job, "one", "worker", None, data)
        self.assertEqual(req.inputs, dict(data, notes=[a, b]))
        self.assertEqual(len(data["notes"]), 3)
        job.cfg.context = 300
        with self.assertRaisesRegex(Pause, "context ceiling"):
            prompts.prepare(job, "one", "worker", None, data)

    def test_repeated_queries_preserve_coverage(self):
        spec = novelty.plan("Erdős #1082(i)")

        def screen(n):
            calls = []

            def lookup(source, terms):
                calls.append(source)
                return [
                    novelty.hit(
                        "Erdős #1082(i)",
                        "https://example.org/" + source.split()[-1],
                        "",
                        "",
                    )
                ]

            result = novelty.scan(
                dict(spec, queries=spec["queries"][:1] * n), replay=lookup
            )
            self.assertCountEqual(calls, novelty.DOMAINS)
            return tuple(result[k] for k in ("hits", "gaps", "decision"))

        self.assertEqual(screen(3), screen(1))
