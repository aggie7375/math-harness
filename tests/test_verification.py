"""One evidence path from a proposed handoff to a reviewed result."""

import json
import unittest
from unittest.mock import patch

from math_harness import (
    evaluation,
    evidence,
    fixture,
    integrity,
    knowledge,
    literature,
    outcomes,
    supervision,
)
from math_harness.common import digest, encode, write
from math_harness.prooftrace import read
from tests import test_coordination as cases
from tests import test_evaluation as histories
from tests.test_knowledge import review
from tests.test_literature import EVIDENCE, REQUIRED, rerun


class Verification(unittest.TestCase):
    def setUp(self):
        self.history = histories.Evaluation()
        self.history.setUp()
        self.addCleanup(self.history.doCleanups)
        self.c = self.history.c

    def test_invalid_live_receipt_prevents_terminal_handoff(self):
        c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.responses["branch0-1"] = cases.advance("x=7", decision="candidate")
        c.responses["referee-0"] = fixture.respond("pass", "referee")
        original = integrity.Archive.check_handoff

        def damage(run, summary):
            packet = read(run.dir, "check-0")
            packet["input_hash"] = "substituted"
            write(run.dir / "check-0.json", packet)
            original(run, summary)

        with (
            patch.object(integrity.Archive, "check_handoff", side_effect=damage),
            self.assertRaisesRegex(ValueError, "Changed live receipt"),
        ):
            c.run_case(strategies=1, mocked=True)
        self.assertFalse((c.folder / "status.json").exists())
        self.assertFalse((c.folder / "dossier.md").exists())
        self.assertEqual(read(c.folder, "pause")["status"], "blocked")
        self.assertEqual(read(c.folder, "usage")["calls"], len(c.calls))

    def test_candidate_and_accepted_result_are_separate(self):
        folder = self.history.job("one", candidate=True)
        archive = integrity.Archive(folder)
        pending = archive.admission()
        self.assertEqual(pending.disposition, "unreviewed")
        self.assertTrue(pending.candidate)
        self.assertIsNone(pending.verified)
        outcomes.record(self.c.store, "one", "verified", "independent-review")
        self.assertEqual(archive.admission().verified, pending.candidate)
        outcomes.record(
            self.c.store, "one", "unsuccessful", "reassessment", issue="scope"
        )
        self.assertIsNone(archive.admission().candidate)
        self.assertFalse(integrity.reusable_notes(folder))

    def test_bad_selection_blocks_every_consumer(self):
        folder = self.history.job("one", "verified", "direct")
        write(folder / "calibration.json", dict(offset=9, families={}))
        with self.assertRaisesRegex(ValueError, "selection policy"):
            supervision.inspect_job(folder, export=self.c.root / "bundle")
        self.assertFalse((self.c.root / "bundle").exists())
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            outcomes.record(self.c.store, "one", "verified", "another review")
        self.assertFalse(list(knowledge.reviewed(self.c)))
        self.assertIn("one", evaluation.evaluate(self.c.root)["data"]["excluded"])

    def test_source_must_address_same_question_before_review(self):
        folder = self.history.job("one", candidate=True, flags=("--strategies", "1"))
        archive = integrity.Archive(folder)
        _, _, _, trace, packets = archive.analysis
        step = next(
            row["step"]
            for row in trace["lineage"]
            if row["ticket"] in trace["draft_sources"]
        )
        packets[step]["ticket"] = packets["root"]["ticket"] + 1
        trace["draft_sources"] = [packets[step]["ticket"]]
        for row in trace["lineage"]:
            if row["step"] == step:
                row["ticket"] = packets[step]["ticket"]
        with self.assertRaisesRegex(ValueError, "draft source"):
            evidence.handoff(
                folder, archive.status, packets, archive.draft, trace=trace
            )

    def test_rehashed_opinion_cannot_be_injected_into_other_review(self):
        folder = self.history.job("one", candidate=True)
        prompt = folder / "check-0.prompt.txt"
        header, data = prompt.read_text().rsplit("Input data\n", 1)

        altered = (
            header
            + "Input data\n"
            + encode(
                dict(json.loads(data), referee=read(folder, "referee-0")["output"])
            )
        )
        write(prompt, altered)
        write(
            folder / "check-0.json",
            dict(read(folder, "check-0"), prompt_hash=digest(altered)),
        )
        with self.assertRaisesRegex(ValueError, "another opinion"):
            integrity.Archive(folder)

    def test_literature_blocker_is_independent_of_clearance(self):
        old = dict(results=EVIDENCE["results"], omitted=0)
        for raw, data, kind in (
            (rerun(), old, "format"),
            (review(comparisons=[]), EVIDENCE, "format"),
            (review(comparisons=[REQUIRED], coverage="uncertain"), EVIDENCE, "scope"),
            (review(comparisons=[REQUIRED]), dict(EVIDENCE, omitted=1), "evidence"),
        ):
            audit = {}
            outcome = literature.decide(raw, data, audit=audit)
            self.assertEqual(audit["blocker"], kind)
            self.assertEqual(
                (raw["decision"], outcome["decision"]), ("clear", "uncertain")
            )
        self.assertEqual(literature.decide(rerun(), EVIDENCE)["decision"], "clear")

    def test_reviewer_uncertainty_is_not_a_format_error(self):
        c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.responses["before"] = dict(review(comparisons=[]), decision="uncertain")
        c.run_case(strategies=1, mocked=True)
        report = supervision.inspect_job(c.folder)["sections"]
        self.assertEqual(
            report["literature"]["before"],
            dict(reviewer="uncertain", decision="uncertain", blocker="reviewer"),
        )
        self.assertNotIn("branch0-1", c.calls)
