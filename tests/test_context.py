"""Offline historical discovery and worker input regressions."""

import time
import unittest
from types import SimpleNamespace

from math_harness import analysis, candidate_pool, discovery, formal, search
from math_harness.common import encode
from tests import test_pursuit as auto
from tests.test_stabilization import proposal


class Context(unittest.TestCase):
    def setUp(self):
        self.c = c = auto.Automatic()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.lead = dict(
            proposal("arXiv:2609.05358v1#54(i)"),
            primary="https://arxiv.org/pdf/2609.05358v1.pdf#page=6",
        )

    def save(self, lead, score, job):
        rated = dict(auto.candidate(lead["identity"], score), **lead)
        candidate_pool.save(self.c.store, job, "general", rated, score, time.time())

    def test_matching_edition_avoids_assessment_but_sibling_is_fresh(self):
        c = self.c
        self.save(self.lead, 59, "previous")
        self.save(dict(self.lead, statement="A different description"), 61, "second")
        same = dict(self.lead, primary="https://arxiv.org/html/2609.05358v1#S6")
        sibling = dict(same, identity="2609.05358#54(ii)")
        c.batches = [auto.scout(same, sibling)]
        c.ratings = [[24]]
        c.launch()
        steer = c.calls[0][1]["routing"]
        self.assertEqual(
            steer["deprioritize_unless_new_route"]["2609.05358#54(i)"], [61, 59]
        )
        self.assertEqual(c.calls[1][1]["leads"][0]["identity"], sibling["identity"])
        self.assertNotIn("previous_obstacle_to_recheck", c.calls[1][1]["leads"][0])
        self.assertIn("priority", [role for role, _ in c.calls])
        usage = c.read("usage")
        self.assertEqual(usage["yield_metrics"]["reused_difficulty"], 1)
        self.assertEqual(
            usage["context_by_role"]["assessor"]["uncached_per_launch"], 370
        )
        before = len(c.calls)
        c.launch()
        self.assertEqual(len(c.calls), before)

    def test_changed_scope_or_evidence_needs_review(self):
        key = "2609.05358#54(i)"
        run = SimpleNamespace(
            difficulty_memory={key: dict(matches=[discovery.assessment_key(self.lead)])}
        )
        self.assertTrue(discovery.unchanged(run, self.lead))
        for update in (
            dict(primary="https://arxiv.org/abs/2609.05358v2"),
            dict(primary="https://arxiv.org/html/2609.05358v1#S6.Thm2"),
            dict(primary="https://arxiv.org/pdf/2609.05358"),
            dict(statement="Reverse the inequality"),
            dict(partial_results="A reduction"),
            dict(tractability="New proof"),
        ):
            self.assertFalse(discovery.unchanged(run, dict(self.lead, **update)))
        run.difficulty_memory[key] = discovery.fingerprint(self.lead)
        self.assertTrue(discovery.unchanged(run, self.lead))
        self.assertFalse(
            discovery.unchanged(
                run, dict(self.lead, primary="https://arxiv.org/abs/2609.05358v1")
            )
        )

    def test_reworded_lead_gets_advice_and_fresh_rating(self):
        c = self.c
        self.save(self.lead, 61, "previous")
        c.batches = [
            auto.scout(
                dict(
                    self.lead,
                    statement=self.lead["statement"] + " For positive integers.",
                )
            )
        ]
        c.ratings = [[19]]
        c.launch()
        self.assertIn("previous_obstacle_to_recheck", c.calls[1][1]["leads"][0])
        self.assertEqual(c.read("usage")["yield_metrics"]["reused_difficulty"], 0)
        self.assertIn("priority", [role for role, _ in c.calls])

    def test_only_latest_evidence_reused_after_a_new_route(self):
        c = self.c
        self.save(self.lead, 59, "initial")
        latest = dict(self.lead, tractability="Check a sharper bound")
        self.save(latest, 67, "later")
        c.batches = [auto.scout(latest), auto.scout(self.lead)]
        c.ratings = [[30]]
        c.launch("unchanged", "economy", "--discovery-rounds", "1")
        self.assertEqual([role for role, _ in c.calls], ["scout"])
        c.launch("revisit")
        self.assertEqual(c.calls[2][0], "assessor")

    def test_scout_receives_in_band_example_without_reopening_target(self):
        c = self.c
        self.save(self.lead, 22, "example")
        c.batches = [auto.scout(proposal("new"))]
        c.ratings = [[55]]
        c.launch(
            "contrast",
            "economy",
            "--exclude-id",
            self.lead["identity"],
            "--discovery-rounds",
            "1",
        )
        self.assertEqual(
            c.calls[0][1]["routing"]["difficulty_examples"][0]["in_band_route"],
            self.lead["tractability"],
        )
        self.assertEqual(c.calls[1][1]["leads"][0]["identity"], "new")

    def test_reports_exclude_missing_and_partial(self):
        row = dict(role="worker", cached=25, telemetry=dict(uncached_input_tokens=50))
        data = analysis.context_usage(
            [
                row,
                dict(row, telemetry=None),
                dict(row, telemetry=dict(row["telemetry"], partial_stream=True)),
                dict(role="other"),
            ]
        )
        self.assertEqual(
            data["worker"],
            dict(
                launches=3, measured=1, uncached=50, cached=25, uncached_per_launch=50
            ),
        )
        self.assertIsNone(data["other"]["uncached_per_launch"])

    def test_repetition_preserves_order_types_and_witnesses(self):
        evidence = {
            "sequence": [0] * 100 + [False, 1, True, -4] + [0] * 50,
            "witness": [3, 5],
        }
        compact = search.compact_output(evidence)
        self.assertLess(len(encode(compact)), len(encode(evidence)))
        self.assertEqual(compact["witness"], [3, 5])
        restored = [
            value
            for n, value in compact["sequence"]["ordered_runs_count_value"]
            for _ in range(n)
        ]
        self.assertEqual(encode(restored), encode(evidence["sequence"]))
        original = "error: failed at goal 2\n" * 8 + "unique: goal 3"
        short = formal.diagnostic(original)
        self.assertIn("8 identical lines", short)
        self.assertTrue(short.endswith("unique: goal 3"))
        self.assertEqual(formal.diagnostic("A\nB\nA"), "A\nB\nA")

    def test_focus_keeps_distinct_sources(self):
        other = dict(body="graph colouring", source="one")
        note = dict(body="parity of coefficients", source="two")
        another = dict(note, source="three")
        self.assertEqual(
            search.focused_notes([other, note, note, another], "odd parity"),
            [note, another, other],
        )
