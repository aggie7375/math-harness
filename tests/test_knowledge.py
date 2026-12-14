"""Scripted scope, provenance, handoff and replay regressions. No public lookups."""

import contextlib
import hashlib
import io
import json
import sys
import unittest
from unittest.mock import patch

import harness
from math_harness import fixture, knowledge, literature, novelty, outcomes, performance
from math_harness.director import Run
from math_harness.runtime import Pause, encode
from tests import test_coordination as cases

RESULT = dict(
    id="merta215",
    identity="1810.03533#conjecture-2.15",
    statement="The inverse coefficients vanish on the periodic band.",
    scope="p prime > 3, a >= 0, (p+1)/2 <= i <= p-2",
    source="https://arxiv.org/abs/1810.03533v3",
    proof="https://example.org/215/PROOF.md",
    evidence="https://example.org/215/check",
    status="formal",
    lean_theorem="band",
    verification_sha256=hashlib.sha256(b"receipt").hexdigest(),
    definitions="Inverse series",
    dependencies="Digit identity",
    methods="Frobenius",
    limitations="Does not establish density.",
)


def review(**kw):
    fields = dict(
        coverage="partial",
        covered="Sharp run bound via periodic forced zeros",
        remaining="Prove density one",
        conflicts="none",
        comparisons=[
            dict(
                id="merta215",
                effect="partial",
                implication="The gap bounds runs, not density.",
            )
        ],
    )
    return dict(fixture.respond("before", "priority"), assessment={**fields, **kw})


class Knowledge(unittest.TestCase):
    def setUp(self):
        c = self.c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.receipt = c.root / "verification.txt"
        self.receipt.write_bytes(b"receipt")
        c.target.update(
            identity="1810.03533#conjecture-2.16",
            primary=RESULT["source"],
            statement="Merta inverse series density and run bound",
        )
        c.responses = {
            "branch0-1": cases.advance("n = 7", decision="candidate"),
            "before": review(),
            "refresh": review(),
            "referee-0": fixture.respond("pass", "referee"),
            "check-0": fixture.respond("pass", "check"),
        }

    def cli(self, *args):
        with (
            patch.object(
                sys, "argv", ["harness.py", "--root", str(self.c.root), *args]
            ),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            harness.main()
        return json.loads(out.getvalue())

    def test_catalog_lifecycle(self):
        with self.assertRaisesRegex(ValueError, "Supply"):
            knowledge.update(self.c.root, RESULT)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            knowledge.update(
                self.c.root,
                dict(RESULT, verification_sha256="b" * 64),
                verification=self.receipt,
            )
        path = self.c.root / "entry.json"
        path.write_text(encode(RESULT))
        self.assertFalse(
            self.cli(
                "--register-result", str(path), "--verification-file", str(self.receipt)
            )["retired"]
        )
        self.assertIn("merta215", self.cli("--knowledge"))
        self.assertFalse((self.c.root / "live").exists())
        with self.assertRaises(ValueError):
            knowledge.update(
                self.c.root, dict(RESULT, scope="all"), verification=self.receipt
            )
        self.assertTrue(self.cli("--retire-result", "merta215")["retired"])
        self.c.responses["before"] = review(comparisons=[])
        self.c.run_case(strategies=1)
        self.assertFalse(self.c.inputs("before")["prior_evidence"]["results"])

    def test_bad_attestations_and_tampering(self):
        for change in (
            dict(id="../bad"),
            dict(status="human_review"),
            dict(verification_sha256="bad"),
            dict(scope=""),
            dict(unknown="field"),
        ):
            with self.assertRaises(ValueError):
                knowledge.update(self.c.root, dict(RESULT, **change))
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        path = self.c.root / "knowledge.json"
        path.write_text(path.read_text().replace("periodic", "forged"))
        with self.assertRaisesRegex(ValueError, "Changed"):
            knowledge.read(self.c.root)

    def test_merta_follow_up(self):
        c = self.c
        knowledge.update(c.root, RESULT, verification=self.receipt)
        knowledge.update(
            c.root,
            dict(
                RESULT,
                id="unrelated",
                identity="other",
                statement="Longest cycles",
                source="other",
            ),
            verification=self.receipt,
        )
        r = c.run_case(strategies=1)
        for step in ("before", "refresh"):
            self.assertEqual(c.inputs(step)["prior_evidence"]["results"], [RESULT])
        for step in ("branch0-1", "check-0", "referee-0", "root"):
            self.assertEqual(c.inputs(step)["prior_results"]["results"], [RESULT])
        self.assertEqual(
            c.inputs("branch0-1")["prior_results"]["assessment"]["remaining"],
            "Prove density one",
        )
        self.assertIn("changes", c.inputs("refresh")["prior_evidence"])
        self.assertIn("merta215", performance.generate(c.folder))
        self.assertEqual(cases.load(c.folder / "status.json")["status"], "human_review")
        self.assertEqual(len(r.records), 7)

    def test_no_implicit_acceptance(self):
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        self.c.responses["before"] = fixture.respond("before", "priority")
        self.c.run_case(strategies=1)
        self.assertEqual(self.c.calls, ["screen", "before"])
        self.assertEqual(
            cases.load(self.c.folder / "status.json")["status"], "uncertain"
        )

    def test_unresolved_refresh_blocks_handoff(self):
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        self.c.responses["refresh"] = review(conflicts="Different index shift")
        self.c.run_case(strategies=1)
        self.assertNotIn("root", self.c.calls)
        self.assertEqual(
            cases.load(self.c.folder / "status.json")["status"], "uncertain"
        )

    def test_exact_identity_keeps_subparts_and_normalizes_source_versions(self):
        r = self.c.run_case(search=1, strategies=1)
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        target = dict(
            identity="arXiv:1810.03533v3#Conjecture-2.15",
            primary=RESULT["source"],
            statement="Band",
        )
        packet = knowledge.relevant(r, target)
        self.assertEqual(packet["exact_matches"], ["merta215"])
        self.assertEqual(literature.gate(review(), packet)["decision"], "uncertain")
        target["identity"] += "/ii"
        self.assertFalse(knowledge.relevant(r, target)["exact_matches"])

    def test_withdrawn_dependency_and_conflicting_comparisons(self):
        packet = dict(results=[RESULT], omitted=0)
        for effect in ("full", "conflict", "uncertain"):
            result = review(
                comparisons=[
                    dict(id="merta215", effect=effect, implication="Check scope")
                ]
            )
            self.assertEqual(literature.gate(result, packet)["decision"], "uncertain")
        packet["changes"] = dict(retired_or_missing=["job:old"])
        self.assertEqual(literature.gate(review(), packet)["decision"], "uncertain")

    def test_assessment_gate(self):
        evidence = dict(results=[RESULT], omitted=0)
        for change in (
            dict(coverage="full"),
            dict(coverage="uncertain"),
            dict(comparisons=[]),
            dict(remaining="none"),
            dict(covered="none"),
        ):
            self.assertEqual(
                literature.gate(review(**change), evidence)["decision"], "uncertain"
            )
        for decision in ("prior", "duplicate", "uncertain"):
            self.assertEqual(
                literature.gate(dict(review(), decision=decision), evidence)[
                    "decision"
                ],
                decision,
            )
        with self.assertRaises(ValueError):
            literature.validate(review(comparisons=[{}])["assessment"])

    def test_blind_and_legacy(self):
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        self.c.run_case(blind=True, search=2)
        self.assertNotIn("prior_results", self.c.inputs("blind-1"))
        self.assertNotIn("merta215", encode(self.c.inputs("blind-1")))

    def test_legacy(self):
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        self.c.responses.pop("before")
        self.c.responses["branch0-1"] = cases.advance("n = 7")
        self.c.run_case(legacy=True, strategies=1, search=1)
        self.assertNotIn("prior_evidence", self.c.inputs("before"))
        self.assertFalse((self.c.folder / "knowledge-v1.json").exists())

    def test_feedback_is_required(self):
        self.c.responses.update(
            before=review(comparisons=[]), refresh=review(comparisons=[])
        )
        r = self.c.run_case(strategies=1)
        later = Run(r.cfg, "later", "other")
        self.assertFalse(list(knowledge.reviewed(later)))
        outcomes.record(r.store, "sample", "verified", "private local notes")
        items = list(knowledge.reviewed(later))
        self.assertEqual(items[0]["status"], "independent")
        self.assertNotIn("private local notes", encode(items))
        (self.c.folder / "root.prompt.txt").write_text("changed")
        with self.assertRaises(Pause):
            list(knowledge.reviewed(later))

    def test_snapshot_changes_and_supplied_context(self):
        self.c.responses.update(
            before=review(comparisons=[]), refresh=review(comparisons=[])
        )
        r = self.c.run_case(strategies=1)
        r.topic = "Use our verified 2.15 (https://example.org/215) for the run bound. Try a triple digit argument."
        r.initial_review = "before-2"
        r.records["before-2"] = r.records["before"]
        first = dict(
            hits=[dict(url="A", title="One"), dict(url="B", title="Two")],
            gaps=["Zenodo"],
        )
        target = r.tree.target
        old = literature.prepare(r, "before-2", target, first)
        self.assertIn("2.15", encode(old))
        self.assertNotIn("triple digit", encode(old))
        knowledge.update(self.c.root, RESULT, verification=self.receipt)
        self.assertEqual(literature.prepare(r, "before-2", target, first), old)
        new = literature.prepare(
            r,
            "refresh-2",
            target,
            dict(hits=[dict(url="A", title="One", abstract="new"), dict(url="C")]),
        )
        self.assertEqual(new["changes"]["new_or_changed"], ["A", "C"])
        self.assertEqual(new["changes"]["missing_count"], 1)
        self.assertEqual(new["changes"]["initial_gaps"], ["Zenodo"])
        self.assertEqual(len(new["results"]), 2)
        with self.assertRaises(Pause):
            literature.prepare(r, "before-2", target, {})
        p = self.c.folder / "literature-before-2.json"
        p.write_text(p.read_text().replace("supplied_claim", "formal"))
        with self.assertRaises(Pause):
            literature.read(self.c.folder, "before-2")


class Scope(unittest.TestCase):
    def setUp(self):
        self.spec = novelty.scoped(
            novelty.plan("Merta Conjecture 2.16 arXiv:1810.03533v3"), "For every n ≥ 1"
        )

    def row(self, text, url="https://example.org/a"):
        return dict(url=url, title="Merta 1810.03533", text=text, date="")

    def test_scope_hints(self):
        for clause in (
            "for some n",
            "for almost all n",
            "for a special family",
            "assuming a necessary condition",
            "only if A",
            "provided that B",
            "via an equivalent formulation",
        ):
            result = novelty.classify(
                self.row("We prove Conjecture 2.16 " + clause), self.spec
            )
            self.assertFalse(result["flagged"], clause)
        h = novelty.classify(
            self.row("Our stronger theorem proves Conjecture 2.16 for all n ≥ 0"),
            self.spec,
        )
        self.assertTrue(h["flagged"])
        self.assertIn("stronger", h["scope_comparison"]["relations"])
        self.assertTrue(
            novelty.classify(
                self.row("A counterexample to Conjecture 2.16 for n=3"), self.spec
            )["flagged"]
        )

    def test_joint_coverage_requires_review(self):
        for a, b in (("n ≤ 4", "n ≥ 5"), ("even n", "odd n")):
            rows = [
                self.row("We prove Conjecture 2.16 for " + a),
                self.row("We prove Conjecture 2.16 for " + b, "https://example.org/b"),
            ]
            with patch("math_harness.novelty.search", return_value=rows):
                report = novelty.scan(self.spec)
            self.assertEqual(report["decision"], "review")
            self.assertIn("possible_joint_coverage", novelty.summary(report))

    def test_existential_refutation_and_nonadjacent_intervals(self):
        spec = novelty.scoped(self.spec, "There exists n ≥ 1 with a witness")
        result = novelty.classify(
            self.row("A counterexample to Conjecture 2.16 for n=3"), spec
        )
        self.assertFalse(result["flagged"])
        rows = [
            self.row("We prove Conjecture 2.16 for n ≤ 4"),
            self.row("We prove Conjecture 2.16 for n ≥ 6", "https://example.org/b"),
        ]
        with patch("math_harness.novelty.search", return_value=rows):
            self.assertNotIn("joint_checks", novelty.scan(self.spec))

    def test_erdos_sibling(self):
        spec = novelty.scoped(novelty.plan("Erdős Problem #1082(i)"), "For every n ≥ 1")
        h = novelty.classify(
            self.row("We disprove Erdős Problem #1082(ii) for n=18"), spec
        )
        self.assertEqual(h["scope_hint"], "other_part")
        self.assertFalse(h["flagged"])
