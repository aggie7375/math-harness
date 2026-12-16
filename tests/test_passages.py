"""Offline public evidence benchmarks. No research records or network access."""

import json
import unittest
from unittest.mock import Mock

from math_harness import deposits, literature, novelty, passages
from tests.test_knowledge import review

TARGET = "Larsson, Saha and Yokoo, Problem 58 arXiv:2307.12458"
LOG = "ATTEMPTS.md Larsson, Saha and Yokoo Problem 58 arXiv:2307.12458. Strongly eventually periodic solutions are impossible. A counterexample was set aside."
LONG = ("Earlier notes. " * 500)[:6351] + LOG + " Later notes." * 180
URL = "https://zenodo.org/records/88"
DOI = "https://doi.org/10.5281/zenodo.88"
REASON = "The strongly eventually periodic solutions are impossible only under the added restriction. The unrestricted case remains open."


def screen(*rows, target=TARGET):
    spec = novelty.scoped(novelty.plan(target), target)
    return novelty.scan(
        spec,
        replay=lambda source, terms: [
            novelty.hit("Research notes", url, body, "") for url, body in rows
        ],
    )


class Passages(unittest.TestCase):
    def setUp(self):
        self.report = screen((URL, LONG), (DOI, TARGET))
        self.public = novelty.summary(self.report)
        self.refs = passages.references(self.public)
        self.assertEqual(len(self.refs), 1)
        self.evidence = dict(comparison_policy=3, results=self.refs, omitted=0)
        self.row = dict(id=self.refs[0]["id"], effect="partial", implication=REASON)
        self.audit = {}

    def decide(self, rows, extra=None, **kwargs):
        decision = kwargs.pop("decision", "clear")
        result = review(
            comparisons=rows,
            additional=extra or [],
            covered="Restricted sequences",
            remaining="Unrestricted sequences",
            **kwargs,
        )
        return literature.decide(
            dict(result, decision=decision),
            self.evidence,
            self.report,
            audit=self.audit,
        )["decision"]

    def test_late_passage_and_doi_alias(self):
        self.assertEqual(self.report["decision"], "review")
        for scout, limit in [(True, 500), (False, 1800)]:
            lead = novelty.summary(self.report, scout=scout)["leads"][0]
            self.assertIn(LOG, lead["abstract"])
            self.assertLessEqual(len(lead["abstract"]), limit)
            self.assertEqual(lead["evidence_id"], self.row["id"])
        self.assertGreater(self.report["hits"][0]["passage"]["offset"], 6000)
        self.assertEqual(self.decide([self.row]), "clear")
        self.assertEqual(self.audit["grounded_public"], [self.row["id"]])

    def test_missing_superficial_conflicting_or_unresolved(self):
        for rows in (
            [],
            [self.row] * 2,
            [dict(self.row, implication="This is unrelated to the question.")],
            [dict(self.row, effect="uncertain")],
            [dict(self.row, implication=TARGET + " is irrelevant.")],
            [dict(self.row, implication=REASON + " The date remains unverified.")],
        ):
            self.assertEqual(self.decide(rows), "uncertain")
        self.assertEqual(
            self.decide([self.row], conflicts="conflicting versions"), "uncertain"
        )
        for verdict in ("prior", "uncertain"):
            self.assertEqual(self.decide([self.row], decision=verdict), verdict)
        self.report["omitted_public"] = 1
        self.assertEqual(self.decide([self.row]), "uncertain")

    def test_only_unique_same_publication_recovered(self):
        finding = dict(self.row, id="log", source=DOI)
        self.assertEqual(self.decide([], [finding]), "clear")
        self.assertEqual(self.audit["recovered_public"][0]["original"], "log")
        for extra in (
            [dict(finding, source=URL + "9")],
            [finding, dict(finding, id="other")],
        ):
            self.assertEqual(self.decide([], extra), "uncertain")

    def test_overflow_and_distinct_versions(self):
        report = screen(
            *[("https://arxiv.org/abs/2307.12458v" + str(i), LONG) for i in range(1, 8)]
        )
        public = novelty.summary(report)
        self.assertEqual(len({r["id"] for r in passages.references(public)}), 5)
        self.assertEqual(public["omitted_public"], 2)

    def test_sibling_and_uncertain_date(self):
        report = screen(
            (URL, "Erdős Problem 1082(ii) is false."), target="Erdős Problem 1082(i)"
        )
        self.assertEqual(report["decision"], "review")
        self.assertFalse(passages.references(novelty.summary(report)))
        result = dict(
            review(),
            decision="uncertain",
            closest="Cannot establish publication date or access the original.",
        )
        self.assertEqual(literature.decide(result, None, report), result)

    def test_withdrawal_and_neighbor(self):
        claim = "We prove Larsson, Saha and Yokoo Problem 58 (arXiv:2307.12458). "
        self.assertEqual(
            screen((URL, claim + "The proof was withdrawn."))["decision"], "review"
        )
        self.assertEqual(
            screen((URL, claim + "Problem 59 was withdrawn."))["decision"],
            "possible_prior",
        )

    def test_deposit_log(self):
        raw = LONG.encode()
        meta = dict(
            id=88,
            metadata=dict(title="Notes"),
            files=[dict(key="ATTEMPTS.md", size=len(raw))],
        )
        fetch = Mock(side_effect=[json.dumps(meta).encode(), raw])
        receipt, _ = deposits.read_deposit("88", fetch)
        self.assertEqual(receipt["document"]["excerpt"], LONG)
        self.assertEqual(fetch.call_count, 2)
