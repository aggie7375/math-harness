"""Offline proofs and small exact computations. Never launch a model or a web search."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import replay
from math_harness import costs, deductions, fixture, lab, novelty
from math_harness.director import Config, Run
from math_harness.runtime import Store, encode
from tests.mock_dispatch import dispatch
from tests.test_profiles import answer, candidate, scout


def advance(fact, **changes):
    packet = answer("partial", fact, "pending " + fact, "advance")
    packet.update(
        proof="By substitution, " + fact, claim=fact, next_step="extend " + fact
    )
    packet.update(changes)
    return packet


def load(path):
    return json.loads(path.read_text())


class Coordination(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = candidate("example", 10)
        self.responses = {}
        self.calls = []
        self.folder = self.root / "live" / "sample"

    def run_case(self, legacy=False, stages=(), mocked=False, **overrides):
        def scripted(step, role):
            self.calls.append(step)
            if role == "scout":
                return scout(self.target, scope="exact")
            if role == "worker":
                a = self.responses.get(step, answer("stalled")).copy()
                if legacy:
                    for k in ("method_check", "suggested_lemma"):
                        a.pop(k)
                return a
            return self.responses.get(step, fixture.respond(step, role))

        cfg = Config(root=self.root, profile="economy", **overrides)
        r = Run(cfg, "sample", "exercise", provider=scripted, stages=stages)
        if legacy:
            r.coordinated = False
        with contextlib.redirect_stdout(io.StringIO()):
            if mocked:
                dispatch(r)
            else:
                r.run()
        return r

    def inputs(self, step):
        return json.loads(
            (self.folder / (step + ".prompt.txt")).read_text().split("Input data\n")[-1]
        )

    def test_withdrawn_never_reaches_notes_or_review(self):
        self.responses["branch0-1"] = advance(
            "PRIVATE_WITHDRAWN",
            decision="candidate",
            proof="The deduction must be withdrawn.",
        )
        r = self.run_case(strategies=1)
        self.assertEqual(self.calls, ["screen", "before", "branch0-1"])
        for file in ["register.json", "tree.json", "dossier.md", "messages.json"]:
            self.assertNotIn("PRIVATE_WITHDRAWN", (self.folder / file).read_text())
        self.assertIn("PRIVATE_WITHDRAWN", (self.folder / "branch0-1.json").read_text())
        self.assertNotIn("PRIVATE_WITHDRAWN", encode(r.store.recall(fixture.TOPIC)))
        self.assertEqual(replay.audit_proof(self.folder)["flagged"], 1)
        path = self.folder / "branch0-1.json"
        packet = load(path)
        packet["output"]["proof"] = "replacement"
        path.write_text(encode(packet))
        with self.assertRaises(ValueError):
            replay.audit_proof(self.folder)

    def test_inconsistent_repair_ends_review(self):
        self.responses["branch0-1"] = advance("a witness", decision="candidate")
        self.responses["repair-0"] = dict(
            fixture.respond("repair-0", "solve"), proof="I withdraw this deduction."
        )
        self.run_case(strategies=1)
        self.assertIn("repair-0", load(self.folder / "register.json")["quarantine"])
        self.assertNotIn("referee-1", self.calls)
        self.assertNotIn("refresh", self.calls)

    def test_cross_branch_link_and_resume(self):
        self.responses = {"branch0-1": advance("n = 7"), "branch1-1": advance("k = 3")}
        r = self.run_case(search=4)
        self.assertEqual(len(r.tree.register.links), 1)
        self.assertNotIn("provisional", self.inputs("branch0-1"))
        self.assertIn("k = 3", encode(self.inputs("branch0-2")["provisional"]))
        self.assertIn("synthesize", self.inputs(r.tree.register.links[0]["step"]))
        self.assertNotIn("q_narayana", self.inputs("branch0-1")["recipes"])
        self.assertEqual(self.run_case(search=4).calls, 0)

    def test_blind_isolation(self):
        self.responses = {"branch0-1": advance("n = 7"), "blind-1": advance("k = 3")}
        r = self.run_case(search=4, blind=True)
        self.assertFalse(r.tree.register.links)
        self.assertNotIn("notes", self.inputs("blind-2"))
        self.assertNotIn("provisional", self.inputs("blind-2"))
        self.assertNotIn("provisional", self.inputs("branch0-2"))
        self.assertNotIn("k = 3", encode(r.store.recall(fixture.TOPIC)))

    def test_identical_deductions_score_once(self):
        self.responses = {"branch0-1": advance("n = 7"), "branch1-1": advance("n = 7")}
        r = self.run_case(search=3)
        self.assertEqual(len(r.tree.register.entries), 1)
        self.assertEqual(r.tree.nodes["branch1"]["history"][0]["score"], 0)
        self.assertEqual(r.tree.schedule[-1], ["branch0"])

    def test_automatic_lemma_returns_to_parent(self):
        self.responses = {
            "branch0-1": advance(
                "n = 7", suggested_lemma="For every odd n, n + 1 is even."
            ),
            "branch0L0-1": advance("n+1 is even", decision="candidate"),
        }
        r = self.run_case(strategies=1, search=3)
        self.assertEqual(r.tree.schedule, [["branch0"], ["branch0L0"], ["branch0"]])
        self.assertEqual(
            self.inputs("branch0-2")["dependencies"]["branch0L0"]["status"], "candidate"
        )
        self.assertEqual(r.tree.register.entries[1]["kind"], "lemma")
        self.assertEqual(self.run_case(strategies=1, search=3).calls, 0)

    def test_no_lemma_without_merge_capacity(self):
        self.responses = {
            "branch0-1": advance("n = 7", next_step="Lemma: For odd n, n + 1 is even.")
        }
        r = self.run_case(strategies=1, search=3, cap=8)
        self.assertNotIn("branch0L0", r.tree.nodes)

    def test_adaptive_extra_and_replay(self):
        self.responses = {"branch0-1": advance("n = 7"), "branch0-2": advance("m = 4")}
        r = self.run_case(strategies=1, search=1, adaptive_extra=1)
        self.assertEqual(r.tree.total, 2)
        self.assertEqual(
            load(self.folder / "usage.json")["proof_search"]["adaptive_extra_used"], 1
        )
        self.assertEqual(
            self.run_case(strategies=1, search=1, adaptive_extra=1).calls, 0
        )

    def test_no_extra_for_stalled_or_duplicate(self):
        self.responses = {
            "branch0-1": advance("n = 7"),
            "branch0-2": advance("n = 7", next_step="new wording"),
        }
        r = self.run_case(strategies=1, search=2, adaptive_extra=2)
        self.assertEqual(r.tree.total, 2)
        self.assertEqual(r.tree.bonus, 0)

    def test_adaptive_extra_reserves_reviews(self):
        self.responses = {"branch0-1": advance("n = 7")}
        r = self.run_case(strategies=1, search=1, adaptive_extra=2, cap=7)
        self.assertEqual(r.tree.total, 1)
        self.assertFalse(load(self.folder / "allocation-1.json")["granted"])

    def test_legacy_continuation_screens_old_evidence(self):
        self.responses = {
            "branch0-1": advance("wrong parity", proof="I withdraw the claim.")
        }
        self.run_case(strategies=1, search=1, legacy=True)
        self.calls.clear()
        (self.folder / "continuations" / "2").mkdir(parents=True)
        r = self.run_case(
            strategies=1,
            search=1,
            stages=[
                dict(
                    start=1, search=2, coordinated=True, start_calls=3, start_charged=0
                )
            ],
        )
        self.assertEqual(self.calls, ["branch0-2"])
        self.assertNotIn("wrong parity", encode(self.inputs("branch0-2")))
        self.assertIn("branch0-1", r.tree.register.quarantine)

    def test_automatic_finite_test(self):
        self.target.update(
            identity="arXiv:2505.09821v1#Conjecture-1",
            statement="Is G(2m,m) G(n,k) G(n,k+m) / G(n,m) unimodal?",
        )
        r = self.run_case(search=2)
        recipe = self.inputs("branch1-1")["experiments"][0]
        self.assertEqual(recipe["output"]["checked"], 729)
        self.assertIsNone(recipe["output"]["witness"])
        self.assertEqual(len(r.tree.experiments), 1)
        with patch("math_harness.search.experiment", side_effect=AssertionError("must use receipt")):
            self.assertEqual(self.run_case(search=2).calls, 0)

    def test_memory_subject_and_source(self):
        store = Store(self.root)
        for key, title in [
            ("a", "Conjecture 1. For all integers, Ramsey tree numbers"),
            ("b", "Narayana polynomials"),
            ("c", "arXiv:2505.09821"),
        ]:
            store.remember(key, title, [("lemma", "a complete statement", "file")])
        self.assertEqual(
            [
                n["job"]
                for n in store.recall(
                    "Conjecture 1. For all integers, Narayana polynomials"
                )
            ],
            ["b"],
        )
        self.assertEqual(
            [n["job"] for n in store.recall("https://arxiv.org/pdf/2505.09821v1")],
            ["c"],
        )
        self.assertEqual(store.recall("For all integers, Conjecture 1"), [])


class Checks(unittest.TestCase):
    def test_retractions_and_scope(self):
        for field, value, flag in [
            ("proof", "The deduction must be withdrawn.", "withdrawal"),
            (
                "proof",
                "The derivation fails to establish its proposed conclusion.",
                "unsupported_scope",
            ),
            (
                "proof",
                "This corrects the parity condition in the claim field.",
                "field_correction",
            ),
            ("proof", "Hence m odd.", "parity_conflict"),
            ("proof", "Thus it holds only for m = 2.", "quantifier_conflict"),
            ("next_step", "Already proved for m odd.", "parity_conflict"),
        ]:
            self.assertIn(
                flag,
                deductions.issues(advance("For all n and m even", **{field: value})),
            )
        self.assertFalse(
            deductions.issues(advance("m even", next_step="Investigate m odd."))
        )

    def test_method_checks(self):
        for strategy in deductions.METHODS:
            self.assertIn(
                "strategy_drift",
                deductions.inspect_packet(
                    advance("n=7", method_check="Unrelated"), strategy
                ),
            )
        self.assertIn(
            "missing_support",
            deductions.inspect_packet(advance("n=7", checks="none"), "direct"),
        )

    def test_exact_polynomials(self):
        self.assertEqual(lab.gaussian(4, 2), (1, 1, 2, 1, 1))
        self.assertEqual(
            lab.experiment("gaussian_ratio", [[[4, 2]], [[3, 1]]])["value_at_one"], 2
        )
        self.assertEqual(lab.calculate("unimodality", [2, 1, 1, 3])["rise"], [3, 1, 3])
        self.assertEqual(
            lab.experiment("q_narayana", [[0, 10]] * 3),
            dict(checked=1331, witness=None, scope="finite box only"),
        )
        for args in [
            ([], [[2, 1]]),
            ([[4, 2]], [[2, 1]]),
            ([[61, 1]], []),
            ([[60, 30]] * 2, []),
        ]:
            with self.assertRaises(ValueError):
                lab.quotient(*args)
        with self.assertRaises(ValueError):
            lab.narayana([[0, 20]] * 3)

    def test_review_compaction_preserves_distinct_scope(self):
        hit = dict(
            score=1,
            url="https://example.org",
            abstract="One partial result",
            sources=["a"],
        )
        report = dict(
            hits=[hit, dict(hit, sources=["b"]), dict(hit, abstract="Further results")],
            gaps=["example.net"],
            decision="review",
            spec=dict(queries=["one"]),
        )
        short = novelty.summary(report, deduplicate=True)
        self.assertEqual(len(short["leads"]), 2)
        self.assertEqual(short["leads"][0]["sources"], ["a", "b"])
        self.assertEqual(short["gaps"], report["gaps"])

    def test_repeated_web_actions_preserve_purpose(self):
        item = dict(
            action="open_page",
            completed=True,
            sources=["redacted"],
            result_bytes=10,
            query_hashes=None,
        )
        rows = [
            dict(id=i, role=role, telemetry=dict(searches=[item] * i))
            for i, role in [(1, "scout"), (2, "priority")]
        ]
        matches = costs.observed(rows)["matching_actions"]
        self.assertEqual(matches[0]["first"]["purpose"], "scout")
        self.assertEqual(matches[0]["repeat"]["purpose"], "priority")
        self.assertFalse(matches[0]["within_launch"])
        self.assertTrue(matches[1]["within_launch"])
