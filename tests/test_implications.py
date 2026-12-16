"""Sanitized Erey Question 4.1. All searches and worker answers are scripted."""

import unittest
from unittest.mock import patch

from math_harness import implications, literature, prooftrace, targets
from math_harness.common import Pause, encode
from tests import test_discovery as discovery
from tests.test_profiles import priority, scout

QUESTION = dict(
    identity="2104.00600#question-4.1",
    primary="https://arxiv.org/pdf/2104.00600v1",
    statement=(
        "For finite simple graphs other than disjoint unions of stars or empty "
        "graphs, must deleting some non-pendant edge strictly increase the "
        "average cardinality of a dominating set?"
    ),
)
LEAD = dict(
    impact="A single counterexample resolves the universal question.",
    attack="Delete the middle edge of the four-vertex path. Both means equal 8/3.",
    rationale="P4 has one eligible edge. Both leaf pairs must be met.",
)
FORMULA = (
    "Adding one leaf per base vertex gives average domination order 2n/3 on n vertices."
)
MAPPING = "Base K2 gives P4. Two isolated base vertices give two disjoint edges. Both have n=4."
POLICY = dict(results=[], omitted=0, comparison_policy=3, source_review=1)


def prior():
    answer = priority()
    answer.update(decision="prior", closest=FORMULA)
    answer["source_review"].update(
        classification="immediate_consequence",
        primary_locator="Erey v1, section 2, p. 3",
        source_check=FORMULA,
        candidate_check=MAPPING,
    )
    answer["assessment"].update(
        coverage="full",
        covered=MAPPING,
        remaining="none",
        additional=[
            dict(
                id="Erey-p3",
                source=QUESTION["primary"],
                effect="full",
                implication=MAPPING,
            )
        ],
    )
    return answer


class Implications(unittest.TestCase):
    def test_erey_before_proof_and_replay(self):
        c = self.script()
        job = c.job(automatic=True, discovery_rounds=1)
        with patch("tests.test_discovery.priority", side_effect=prior):
            self.assertEqual(job.run(), "discovery_exhausted")
        self.assertEqual(c.roles(), ["scout", "assessor", "priority"])
        inputs = c.events[-1][1]
        self.assertEqual(inputs["target"], QUESTION)
        evidence = inputs["prior_evidence"]
        self.assertEqual(evidence["candidate_lead"], LEAD)
        self.assertEqual(evidence["results"], [])
        self.assertIn(implications.GUIDE, (job.dir / "before.prompt.txt").read_text())
        self.assertIn("immediate_consequence", (job.dir / "performance.md").read_text())
        self.assertEqual(job.discovery["rounds"][0]["outcome"], "prior")
        self.assertEqual(
            job.records["before"]["output"]["source_review"]["classification"],
            "immediate_consequence",
        )
        self.assertFalse((job.dir / "tree.json").exists())
        c.events.clear()
        self.assertEqual(
            c.job(automatic=True, discovery_rounds=1).run(), "discovery_exhausted"
        )
        self.assertFalse(c.events)
        job.candidate_lead = dict(LEAD, attack="changed")
        with self.assertRaisesRegex(Pause, "Changed literature inputs"):
            literature.prepare(job, "before", QUESTION, job.novelty["before"])

    def script(self):
        c = discovery.Discovery()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.batch = scout(QUESTION)
        c.scores = [dict(discovery.assessment(0), **LEAD)]
        return c

    def test_incomplete_intake_and_changed_policy_stop(self):
        c = self.script()
        # A reviewer returning the old clearance packet must never start solving.
        old = priority()
        del old["source_review"]
        job = c.job(automatic=True, discovery_rounds=1)
        with patch("tests.test_discovery.priority", return_value=old):
            self.assertEqual(job.run(), "discovery_exhausted")
        self.assertEqual(c.roles(), ["scout", "assessor", "priority"])
        self.assertEqual(job.discovery["rounds"][0]["outcome"], "uncertain")
        data = prooftrace.inputs(job.dir, "before")
        del data["prior_evidence"]["source_review"]
        with self.assertRaisesRegex(ValueError, "Changed source review policy"):
            literature.replay(job.dir, "before", job.records["before"], data)

    def test_explicit_and_implicit_answers_stay_distinct(self):
        for kind in ("explicit_resolution", "immediate_consequence"):
            with self.subTest(kind=kind):
                answer = prior()
                answer["source_review"]["classification"] = kind
                audit = {}
                self.assertEqual(
                    literature.decide(answer, POLICY, audit=audit)["decision"], "prior"
                )
                self.assertEqual(audit["source_review"]["classification"], kind)

    def test_independent_opening_even_with_one_slot(self):
        for width in (1, 2):
            with self.subTest(width=width):
                c = self.script()
                job = c.job(
                    automatic=True, search=width, strategies=width, workers=width
                )
                self.assertEqual(job.run(), "partial")
                workers = [d for r, d in c.events if r == "worker"]
                self.assertEqual(len(workers), width)
                independent = [d for d in workers if "attack_brief" not in d]
                self.assertEqual(len(independent), 1)
                opening = independent[0]
                self.assertEqual(opening["target"], QUESTION)
                for text in (
                    "8/3",
                    "P4",
                    "candidate_lead",
                    "prior_results",
                    "source_review",
                    "notes",
                    "focus",
                ):
                    self.assertNotIn(text, encode(opening))
                if width == 2:
                    self.assertIn(
                        LEAD["attack"], [d.get("attack_brief") for d in workers]
                    )
                self.assertEqual(
                    job.literature_review("refresh", QUESTION)["decision"], "clear"
                )
                fresh = c.events[-1][1]["prior_evidence"]
                self.assertEqual(fresh["source_review"], 1)
                self.assertNotIn("candidate_lead", fresh)

    def test_candidate_specific_rationale(self):
        other = dict(identity="other", rationale="unrelated")
        selection = dict(ranking=[other, dict(**QUESTION, **LEAD)], selected=other)
        self.assertEqual(
            targets.candidate_lead(dict(**QUESTION, **LEAD), selection), LEAD
        )

    def test_missing_or_contradictory_checks_cannot_clear(self):
        historical = priority()
        del historical["source_review"]
        old = dict(POLICY)
        del old["source_review"]
        self.assertEqual(literature.decide(historical, old)["decision"], "clear")
        self.assertEqual(literature.decide(historical, POLICY)["decision"], "uncertain")
        for field, value in [
            ("classification", "immediate_consequence"),
            ("classification", "explicit_resolution"),
            ("classification", "possible_new_application"),
            ("classification", "unresolved"),
            ("classification", "unrecognized"),
            ("source_check", "none"),
            ("primary_locator", ""),
            ("primary_status", "incomplete"),
            ("candidate_check", "unknown"),
        ]:
            with self.subTest(field=field, value=value):
                result = priority()
                result["source_review"][field] = value
                self.assertEqual(
                    literature.decide(result, POLICY)["decision"], "uncertain"
                )
        for decision in ("duplicate", "prior", "uncertain"):
            self.assertEqual(
                literature.decide(dict(historical, decision=decision), POLICY)[
                    "decision"
                ],
                decision,
            )

    def test_application_needs_new_work_and_all_other_gates(self):
        answer = priority()
        answer["source_review"].update(
            classification="possible_new_application",
            missing_step="Prove a strict inequality for graphs without pendant vertices.",
        )
        self.assertEqual(literature.decide(answer, POLICY)["decision"], "clear")
        for change in (
            dict(omitted=1),
            dict(exact_matches=["known"]),
            dict(results=[dict(id="absent")]),
        ):
            self.assertEqual(
                literature.decide(answer, dict(POLICY, **change))["decision"],
                "uncertain",
            )
        self.assertEqual(
            literature.decide(dict(answer, assessment=prior()["assessment"]), POLICY)[
                "decision"
            ],
            "uncertain",
        )
