"""Offline literature recovery, including a sanitized #1082(i) rerun."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from math_harness import integrity, literature, novelty, performance
from math_harness.runtime import encode
from tests import test_knowledge as cases
from tests.test_coordination import load

INSTRUCTION = "Distinguish claims from verified results."
REFERENCE = "Audit https://example.org/2610.00534v3 classification claim for 16 points with at most seven distances, both types with collinear triples."
REQUIRED = dict(
    id="request:prior",
    effect="unrelated",
    implication="This instruction makes no mathematical claim.",
)
EVIDENCE = dict(
    comparison_policy=2,
    results=[dict(id="request:prior", statement=INSTRUCTION)],
    omitted=0,
)


def finding(i):
    return dict(
        id=f"paper-{i}",
        effect="partial",
        implication=f"[Source](https://example.org/paper/{i}) treats a restricted configuration only.",
    )


def rerun():
    return cases.review(
        covered="Special configurations only",
        remaining="General configurations for n ≥ 16",
        comparisons=[REQUIRED] + [finding(i) for i in range(9)],
    )


class Literature(unittest.TestCase):
    def test_instruction_and_reference(self):
        claims = [
            "The conjecture was verified for n ≤ 15.",
            "A recent paper claims a classification for 16 points.",
            "Check whether this published proof applies.",
            REFERENCE,
        ]
        topic = " ".join(
            [
                INSTRUCTION,
                "Do not assume previously proved results are correct.",
                *claims,
            ]
        )
        self.assertEqual(list(literature.request_leads(topic)), claims)

    def test_locator_alone_is_not_a_prior_claim(self):
        target = dict(identity="arXiv:2401.12345v2#conjecture-4")
        locator = "arXiv:2401.12345 Conjecture 4"
        self.assertFalse(list(literature.request_leads(locator, target)))
        for claim in [
            locator + " was proved for n ≤ 15.",
            "arXiv:2401.12345 Conjecture 5",
        ]:
            self.assertEqual(list(literature.request_leads(claim, target)), [claim])

    def test_rerun_frozen_and_recovered(self):
        raw = rerun()
        saved = deepcopy(raw)
        old = dict(results=EVIDENCE["results"], omitted=0)
        self.assertEqual(literature.gate(raw, old)["decision"], "uncertain")
        audit = {}
        result = literature.gate(raw, EVIDENCE, audit=audit)
        self.assertEqual(raw, saved)
        self.assertEqual(result["decision"], "clear")
        self.assertEqual(result["assessment"]["comparisons"], [REQUIRED])
        self.assertEqual(
            result["assessment"]["remaining"], "General configurations for n ≥ 16"
        )
        self.assertEqual(len(result["assessment"]["additional"]), 9)
        self.assertEqual(audit["addressed"], 1)
        self.assertEqual(audit["additional"], 9)
        self.assertEqual(len(audit["moves"]), 9)
        self.assertEqual(literature.gate(result, EVIDENCE), result)
        self.assertEqual(
            literature.gate(raw, dict(EVIDENCE, results=[dict(id="new-16")]))[
                "decision"
            ],
            "uncertain",
        )

    def test_multi_source_rerun(self):
        raw = rerun()
        for i in [1, 2, 9]:
            raw["assessment"]["comparisons"][i]["implication"] += (
                " Compare https://example.org/second."
            )
        audit = {}
        self.assertEqual(
            literature.gate(raw, EVIDENCE, audit=audit)["decision"], "uncertain"
        )
        self.assertEqual(audit["ambiguous"], ["paper-0", "paper-1", "paper-8"])
        self.assertEqual(audit["missing"], [])
        self.assertEqual(len(audit["moves"]), 6)

    def test_required_and_additional_scope(self):
        extra = dict(finding(1), source="https://example.org/paper/1")

        def gate(rows, more, **options):
            return literature.gate(
                cases.review(comparisons=rows, additional=more, **options), EVIDENCE
            )

        self.assertEqual(gate([REQUIRED], [extra])["decision"], "clear")
        self.assertEqual(gate([REQUIRED, extra], [])["decision"], "clear")
        for rows, more, reason in [
            ([], [extra], "missing"),
            ([REQUIRED, REQUIRED], [], "duplicate"),
            ([REQUIRED], [extra, extra], "duplicate"),
            ([], [dict(extra, id=REQUIRED["id"])], "misplaced"),
            ([REQUIRED], [dict(extra, source="file:///tmp/paper")], "source"),
            ([REQUIRED], [dict(extra, implication="unknown")], "implication"),
            (
                [REQUIRED, dict(finding(3), implication="https://example.org/source")],
                [],
                "implication",
            ),
            ([REQUIRED, dict(finding(3), implication="No source")], [], "ambiguous"),
        ]:
            result = gate(rows, more)
            self.assertEqual(result["decision"], "uncertain")
            self.assertIn(reason, result["closest"])
        for effect in ("conflict", "uncertain", "full"):
            self.assertEqual(
                gate([REQUIRED], [dict(extra, effect=effect)])["decision"], "uncertain"
            )
            self.assertEqual(
                gate([REQUIRED, dict(finding(4), effect=effect)], [])["decision"],
                "uncertain",
            )
        for options in [
            dict(coverage="none", covered="none"),
            dict(coverage="full"),
            dict(covered="unknown"),
            dict(remaining="unknown"),
            dict(conflicts="incompatible bounds"),
        ]:
            self.assertEqual(
                gate([REQUIRED], [extra], **options)["decision"], "uncertain"
            )
        for verdict in ["prior", "uncertain", "duplicate"]:
            self.assertEqual(
                literature.gate(dict(rerun(), decision=verdict), EVIDENCE)["decision"],
                verdict,
            )

    def test_target_and_sibling(self):
        spec = novelty.scoped(novelty.plan("Erdős Problem #1082(i)"), "For every n ≥ 1")
        row = dict(
            url="https://example.org/claim",
            title="We disprove Erdős Problem #1082(ii)",
            text="",
            date="",
        )
        self.assertEqual(novelty.classify(row, spec)["scope_hint"], "other_part")
        self.assertTrue(
            novelty.classify(
                dict(row, title="We disprove Erdős Problem #1082(i)"), spec
            )["flagged"]
        )


class Dispatch(unittest.TestCase):
    def setUp(self):
        t = cases.Knowledge()
        t.setUp()
        self.addCleanup(t.doCleanups)
        self.c = t.c

    def test_original_receipts_replay_and_handoff(self):
        c = self.c
        raw = cases.review(comparisons=[finding(1)])
        c.responses.update(before=raw, refresh=raw)
        r = c.run_case(strategies=1, mocked=True)
        self.assertEqual(len(r.records), 7)
        self.assertEqual(load(c.folder / "before.json")["output"], raw)
        self.assertEqual(len(c.inputs("root")["before"]["assessment"]["additional"]), 1)
        self.assertIn("reclassified 1", performance.generate(c.folder))
        self.assertTrue(integrity.Archive(c.folder).selected)
        self.assertEqual(c.run_case(strategies=1, mocked=True).calls, 0)

    def test_bad_receipt_stops_without_rebuying(self):
        c = self.c
        raw = cases.review(
            comparisons=[], additional=[dict(finding(1), source="invalid")]
        )
        c.responses["before"] = raw
        c.run_case(strategies=1)
        self.assertEqual(c.calls, ["screen", "before"])
        self.assertEqual(load(c.folder / "before.json")["output"], raw)
        self.assertEqual(load(c.folder / "status.json")["status"], "uncertain")
        self.assertIn("Invalid additional source", performance.generate(c.folder))
        self.assertEqual(c.run_case(strategies=1).calls, 0)

    def test_request_visible_and_uncompared(self):
        c = self.c
        c.responses["before"] = cases.review(comparisons=[])
        original = literature.prepare

        def prepare(run, *args):
            run.topic = INSTRUCTION + " " + REFERENCE
            return original(run, *args)

        with patch("math_harness.director.literature.prepare", side_effect=prepare):
            c.run_case(strategies=1)
        records = c.inputs("before")["prior_evidence"]["results"]
        self.assertEqual([r["statement"] for r in records], [REFERENCE])
        self.assertEqual(c.calls, ["screen", "before"])
        self.assertIn("missing IDs", performance.generate(c.folder))
        f = load(c.folder / "usage.json")["failure"]
        self.assertEqual((f["category"], f["blocker"]), ("structural", "format"))
        self.assertEqual(
            (f["reviewer_decision"], f["decision"]), ("clear", "uncertain")
        )
        self.assertEqual((f["expenditure"]["launches"], f["worker_launches"]), (2, 0))
        self.assertEqual(f["offline_evidence"], ["before", "screen"])
        self.assertFalse(f["local_recovery"])
        self.assertNotIn(INSTRUCTION, encode(records))
