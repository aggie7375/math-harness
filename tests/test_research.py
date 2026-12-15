"""Saved evidence, safety gates and finite mathematics with no live providers."""

import json
import threading
import unittest
from unittest.mock import patch

from math_harness import costs, fixture, lab, novelty, performance, prooftrace, reviews
from math_harness.runtime import BudgetExhausted
from tests import test_coordination as cases
from tests.test_costs import ASTRA, TOKENS


class Research(unittest.TestCase):
    def case(self):
        c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.target["attack"] = "Let x=y and y=z. Thus x=z by transitivity."
        c.responses = {
            "branch0-1": cases.advance(
                "n = 7",
                decision="candidate",
                source_inputs="Equation (4)",
                new_steps="specialization",
            ),
            "referee-0": fixture.respond("pass", "referee"),
            "check-0": dict(
                fixture.respond("check-0", "check"),
                alternative_proof="A short alternate argument by parity.",
            ),
        }
        return c

    def test_proof_history(self):
        c = self.case()
        c.run_case(strategies=1)
        trace = cases.load(c.folder / "proofs.json")
        self.assertEqual(trace["alternatives"][0]["status"], "unreviewed")
        self.assertTrue(trace["alternatives"][0]["same_draft"])
        self.assertEqual(trace["draft_sources"], [3])
        self.assertEqual(trace["lineage"][2]["source_inputs"], "Equation (4)")
        brief = next(iter(trace["briefs"].values()))
        self.assertTrue(brief["proof_like"])
        self.assertEqual(brief["recipients"], [3])
        self.assertNotIn("alternate argument", json.dumps(c.inputs("root")))
        before = {p.name: p.read_bytes() for p in c.folder.iterdir() if p.is_file()}
        self.assertEqual(
            performance.generate(c.folder), before["performance.md"].decode()
        )
        self.assertEqual(
            before, {p.name: p.read_bytes() for p in c.folder.iterdir() if p.is_file()}
        )
        path = c.folder / "branch0-1.prompt.txt"
        original = path.read_text()
        path.write_text(original + " ")
        with self.assertRaisesRegex(ValueError, "Changed prompt"):
            performance.generate(c.folder)
        path.write_text(original)
        check = cases.load(c.folder / "check-0.json")
        check["output"]["alternative_proof"] = "another proof"
        (c.folder / "check-0.json").write_text(json.dumps(check))
        with self.assertRaisesRegex(ValueError, "Changed output"):
            performance.generate(c.folder)

    def test_rank_and_parallel(self):
        c = self.case()
        c.responses["branch0-1"]["proof"] = (
            "By Lagrange inversion and a characteristic zero lift, n = 7."
        )
        c.responses["branch1-1"] = cases.advance("k = 3", decision="candidate")
        barrier = threading.Barrier(2, timeout=3)
        original = fixture.respond

        def respond(step, role):
            if role in ("referee", "check"):
                barrier.wait()
            return original(step, role)

        with patch("math_harness.fixture.respond", respond):
            c.run_case(review_schedule="adaptive")
        self.assertTrue(cases.load(c.folder / "review-plan-0.json")["parallel"])
        self.assertEqual(c.inputs("synthesis")["branches"][0]["claim"], "k = 3")
        self.assertEqual(
            c.inputs("check-0")["draft_sha256"], c.inputs("referee-0")["draft_sha256"]
        )
        self.assertNotIn("referee", c.inputs("check-0"))
        self.assertGreater(prooftrace.simplicity("Lagrange inversion")["score"], 400)
        self.assertEqual(len(cases.load(c.folder / "usage.json")["review_timing"]), 1)

    def test_veto_and_guards(self):
        c = self.case()
        del c.responses["referee-0"]
        c.run_case(review_schedule="parallel", repairs=0)
        self.assertIn("check-0", c.calls)
        self.assertTrue(
            cases.load(c.folder / "usage.json")["review_timing"][0]["speculative"]
        )
        self.assertNotIn("root", c.calls)
        self.assertNotIn(
            "draft",
            [v["step"] for v in cases.load(c.folder / "proofs.json")["ranking"]],
        )
        for guard in (dict(workers=1), dict(tokens=200000), dict(cap=7)):
            c = self.case()
            del c.responses["referee-0"]
            c.run_case(strategies=1, review_schedule="parallel", repairs=0, **guard)
            self.assertNotIn("check-0", c.calls)
        c = self.case()
        r = c.run_case(review_schedule="adaptive", strategies=1)
        self.assertFalse(reviews.plan(r, 0)[0])

    def test_accounting_and_active_time(self):
        cost = costs.estimate(ASTRA, dict(TOKENS, web_search_calls=2), web=True)
        rows = [
            dict(
                job=job,
                role=role,
                step=step,
                api_cost=cost,
                started="2026-01-01T00:00:00+00:00",
                duration=2,
            )
            for job, role, step in [
                ("a", "scout", "screen"),
                ("a", "priority", "before-2"),
                ("a", "worker", "one"),
                ("a", "worker", "two"),
                ("a", "priority", "refresh"),
                ("b", "scout", "screen"),
            ]
        ]
        u = dict(records=rows)
        performance.account(u, "a", True)
        self.assertEqual(
            [
                u[k + "_calls"]
                for k in (
                    "campaign",
                    "job",
                    "discovery",
                    "post_clearance",
                    "investigation",
                )
            ],
            [6, 5, 2, 3, 3],
        )
        self.assertEqual(u["investigation_api_cost"]["known_web_search_calls"], 6)
        self.assertTrue(u["reconciled"])
        phases = performance.phases(rows)
        self.assertEqual(phases["proof search"]["active_seconds"], 2)
        self.assertEqual(phases["proof search"]["worker_seconds"], 4)
        rows[2]["api_cost"] = costs.estimate("other", TOKENS, web=True)
        performance.account(u, "a", False)
        self.assertTrue(u["reconciled"])
        self.assertIsNone(u["job_api_cost"]["total_usd"])
        self.assertEqual(u["investigation_calls"], 5)

    def test_pause_report(self):
        c = self.case()
        with self.assertRaises(BudgetExhausted):
            c.run_case(cap=2)
        self.assertIn("budget_exhausted", (c.folder / "performance.md").read_text())
        report = cases.load(c.folder / "usage.json")
        self.assertEqual(report["failure"]["category"], "budget-related")
        self.assertEqual(
            report["failure"]["reason"], cases.load(c.folder / "pause.json")["reason"]
        )
        t = report["timing"]
        self.assertAlmostEqual(t["discovery"] + t["post_clearance"], t["job"])

    def test_formal_series_and_recipe_selection(self):
        self.assertEqual(
            lab.calculate("series_inverse", [7, [0, 1, 1, 0, 0]])["coefficients"],
            [0, 1, 6, 2, 2],
        )
        self.assertEqual(
            lab.calculate("series_inverse", [5, [0, 2]])["coefficients"], [0, 3]
        )
        for args in ([6, 30], [5, 9999], [True, 20]):
            with self.assertRaises(ValueError):
                lab.calculate("digit_inverse", args)
        with self.assertRaises(ValueError):
            lab.calculate("series_inverse", [7, [0, 7]])
        c = self.case()
        c.target.update(
            identity="1810.03533#conjecture-2.15",
            statement="Does the compositional inverse of the digit-sum series have prescribed zeros?",
        )
        c.run_case(search=2)
        x = c.inputs("branch1-1")
        self.assertEqual(set(x["recipes"]), {"series_inverse", "digit_inverse"})
        evidence = x["experiments"][0]["output"]
        self.assertTrue(evidence["finite_only"])
        self.assertGreater(evidence["checked"], 0)
        self.assertIsNone(evidence["first_violation"])

    def test_graph_deposit_scope(self):
        spec = novelty.scoped(
            dict(
                names=["Example", "Author"],
                named="",
                tag="Conjecture 1.8",
                identifier="2408.12345",
            ),
            "For all n ≥ 0 and ℓ ≥ 1, for every 1 ≤ k < n.",
        )

        def classify(text):
            return novelty.classify(
                dict(
                    title="Example and Author on powers",
                    text=text,
                    url="https://zenodo.org/records/101",
                    date="",
                ),
                spec,
            )

        for text in (
            "For all n ≥ 0 and ℓ ≥ 1, the ratio is log concave. A proof of the conjecture of Example and Author, Conjecture 1.7 (arXiv:2408.12345, Conjecture 1.8).",
            r"Conjecture 1.8 has an affirmative answer for every \(n\ge0\), \(r\ge1\), and \(1\le k\le n-1\).",
        ):
            self.assertEqual(classify(text)["scope_hint"], "possible_prior")
        for limit in ("only for trees", "n ≥ 3", "n ≤ 30", "n=7"):
            h = classify("We prove Conjecture 1.8 for " + limit + ".")
            self.assertFalse(h["flagged"])
            self.assertIn(limit, h["scope_comparison"]["clause"])
        self.assertEqual(
            classify("We prove Conjecture 1.8 for m ≥ 2.")["scope_hint"], "compare"
        )

    def test_reuse_and_failures(self):
        spec = novelty.plan("Example Author Conjecture 1.8 arXiv:2408.12345")
        spec["queries"] = [["a", "b"], ["B", "a"], ["other"]]

        def lookup(source, terms):
            if terms == ["other"]:
                raise ValueError("bad response")
            return []

        with patch("math_harness.novelty.search", side_effect=lookup) as fetch:
            data = novelty.scan(spec)
        self.assertEqual(sum(c.args[0] == "Zenodo" for c in fetch.call_args_list), 2)
        self.assertEqual(data["queries"]["Zenodo"][-1]["failure_kind"], "format")
        row = dict(
            url="https://zenodo.org/records/999",
            abstract="We prove the result only for small graphs of order at most ten.",
            title="Result",
            score=9,
            parent_id="998",
            date="",
            flagged=False,
        )
        with (
            patch("math_harness.deposits.read_deposit", side_effect=AssertionError("duplicate")),
            patch("math_harness.deposits.history", return_value=["999"]) as history,
        ):
            logs = list(novelty.follow_deposits(spec, [("Zenodo", [], [row])], None))
        self.assertTrue(history.called)
        self.assertIn("reuse", logs[0][0])
