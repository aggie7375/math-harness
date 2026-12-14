"""Automatic discovery exercises. No live search, worker or account calls."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import harness
from math_harness import (
    candidate_pool,
    costs,
    discovery,
    fixture,
    novelty,
    profiles,
    pursuit,
)
from math_harness.director import Config, Run
from math_harness.runtime import BudgetExhausted, Pause, Store, write
from tests.test_discovery import assessment, lead
from tests.test_profiles import MODEL, answer, candidate, scout


class Automatic(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.home = self.root / "live"
        self.store = Store(self.home)
        self.calls = []
        self.batches = []
        self.ratings = []
        self.verdicts = []
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.query = stack.enter_context(patch("math_harness.novelty.search", return_value=[]))
        stack.enter_context(patch("math_harness.director.agent", side_effect=self.agent))
        stack.enter_context(
            patch(
                "math_harness.meter.read_window",
                side_effect=AssertionError("unexpected account access"),
            )
        )

    def agent(self, prompt, schema, route, timeout, web, usage, monitor=None):
        role = prompt.split("Your assigned role is ")[1].split(".")[0]
        data = json.loads(prompt.split("Input data\n")[-1])
        self.calls.append((role, data))
        usage.update(
            input_tokens=400,
            cached_input_tokens=30,
            output_tokens=100,
            web_search_calls=int(web),
        )
        self.assertEqual(web, role in ("scout", "priority", "referee"))
        if role == "scout":
            self.assertEqual(
                schema["properties"]["candidates"]["maxItems"], data["width"]
            )
            return self.batches.pop(0)
        if role == "assessor":
            scores = self.ratings.pop(0)
            self.assertEqual(len(scores), len(data["leads"]))
            return dict(
                assessments=[
                    dict(assessment(i), ratings=dict.fromkeys(profiles.WEIGHTS, s))
                    for i, s in enumerate(scores)
                ]
            )
        if role == "priority":
            return dict(
                fixture.respond(role, role),
                decision=self.verdicts.pop(0) if self.verdicts else "clear",
            )
        if role == "worker":
            return answer()
        return fixture.respond(role, role)

    def cli(self, *args):
        out = io.StringIO()
        with (
            patch.object(sys, "argv", ["harness.py", "--root", str(self.root), *args]),
            contextlib.redirect_stdout(out),
        ):
            harness.main()
        return out.getvalue()

    def launch(self, name="auto", profile="economy", *args):
        return self.cli(
            "--live", "--name", name, "--model", MODEL, "--profile", profile, *args
        )

    def read(self, file, name="auto"):
        return discovery.read(self.home / name / (file + ".json"))

    def test_until_selected_crosses_default_without_new_target_after_success(self):
        self.batches = [scout(lead(str(i))) for i in range(6)]
        self.ratings = [[62]] * 5 + [[21]]
        args = ("auto", "economy", "--until-selected", "--discovery-cap", "16")
        self.launch(*args)
        self.assertEqual(self.read("status")["status"], "partial")
        self.assertEqual(self.read("status")["selection"]["identity"], "5")
        d = self.read("discovery")
        self.assertEqual((d["fresh_rounds"], d["eligible"]), (6, 1))
        self.assertEqual(len({r["policy"] for r in d["rounds"]}), 6)
        self.assertIn("0", self.calls[2][1]["avoid_ids"])
        self.assertIn("adjustment", self.calls[2][1]["routing"])
        self.assertEqual(self.read("proof-search")["status"], "proof_search_started")
        self.assertEqual(self.read("usage")["discovery_calls"], 13)
        self.assertEqual(self.read("usage")["investigation_calls"], 2)
        self.launch(*args)
        self.assertEqual(len(self.calls), 15)
        self.assertEqual(self.read("usage")["fresh_calls"], 0)
        stats = json.loads(self.cli("--stats"))
        self.assertEqual(stats["discovery"]["total"]["retries_per_100_scouts"], 0)
        self.assertEqual(len(stats["discovery_strategies"]), 6)

    def test_prior_then_uncertain_then_clear_and_continuation(self):
        self.batches = [scout(lead("a"), lead("b"), lead("c"))]
        self.ratings = [[15, 16, 17]]
        self.verdicts = ["prior", "uncertain", "clear"]
        self.launch()
        status = self.read("status")
        self.assertEqual(status["initial_review"], "before-3")
        self.assertEqual(status["selection"]["identity"], "c")
        self.assertEqual(
            self.read("discovery")["rounds"][0]["reviews"][0]["decision"], "prior"
        )
        self.assertEqual(
            self.read("usage")["records"][4]["telemetry"]["purpose"]["candidate"], "c"
        )
        self.cli("--live", "--continue", "auto", "--search", "8", "--cap", "24")
        self.assertEqual(sum(r == "scout" for r, _ in self.calls), 1)
        self.assertEqual(sum(r == "priority" for r, _ in self.calls), 3)
        self.assertEqual(self.read("status")["continuation"], 8)

    def test_skip_filtered_and_rejected_then_new_round(self):
        self.batches = [scout(), scout(lead("a")), scout(lead("a"), lead("b"))]
        self.ratings = [[18], [19]]
        self.verdicts = ["prior", "clear"]
        self.launch()
        self.assertEqual(self.read("status")["selection"]["identity"], "b")
        self.assertEqual(self.read("discovery")["rounds"][0]["outcome"], "valid_skip")
        self.assertEqual(self.read("discovery")["rounds"][1]["outcome"], "prior")
        self.assertEqual(len(self.read("discovery")["rounds"]), 3)

    def test_pool_recovers_other_profile_without_repeating_scout(self):
        self.batches = [scout(lead("saved"))]
        self.ratings = [[62]]
        self.launch("auto", "economy", "--discovery-rounds", "1")
        self.assertEqual(self.read("status")["status"], "discovery_exhausted")
        self.assertEqual(self.read("discovery")["stop_reason"], "round_limit")
        pool = json.loads(self.cli("--candidate-pool"))
        self.assertEqual(pool[0]["profile"], "balanced")
        previous = self.query.call_count
        self.launch("second", "balanced")
        self.assertGreater(self.query.call_count, previous)
        self.assertTrue(self.read("status", "second")["pool_selection"])
        self.assertEqual(
            [r for r, _ in self.calls],
            ["scout", "assessor", "priority", "worker", "worker", "worker"],
        )
        self.cli("--live", "--continue", "second", "--search", "10", "--cap", "30")
        self.assertEqual(sum(r == "priority" for r, _ in self.calls), 1)
        self.assertEqual(sum(r == "scout" for r, _ in self.calls), 1)

    def test_aged_pool_requires_fresh_screen_and_honors_exclusions(self):
        for name in ("old", "excluded", "other"):
            candidate_pool.save(
                self.store,
                "past",
                "geometry" if name == "other" else "graphs",
                candidate(name, 13),
                13,
                1.0,
            )
        self.batches = [scout()]
        with patch(
            "math_harness.novelty.scan",
            return_value=dict(decision="possible_prior", queries={}, gaps=[]),
        ):
            self.launch(
                "auto",
                "economy",
                "--area",
                "graphs",
                "--exclude-id",
                "excluded",
                "--discovery-rounds",
                "1",
            )
        d = self.read("discovery")
        self.assertEqual(d["rounds"][0]["submitted"], 1)
        self.assertEqual(d["leads"][0]["identity"], "old")
        self.assertEqual(d["leads"][0]["reason"], "possible_prior")
        self.assertEqual([r for r, _ in self.calls], ["scout"])

    def test_stagnation_even_without_round_limit(self):
        self.batches = [scout()] * 3
        self.launch("auto", "economy", "--until-selected")
        self.assertEqual(self.read("discovery")["stop_reason"], "stagnation")
        self.assertEqual(len(self.calls), 3)

    def test_split_and_combined_limits(self):
        self.batches = [scout(lead("x")), scout(lead("y"))]
        self.ratings = [[50], [20]]
        with self.assertRaises(BudgetExhausted):
            self.launch("auto", "economy", "--discovery-cap", "3")
        self.assertEqual(self.read("pause")["status"], "budget_exhausted")
        self.assertEqual(len(self.calls), 2)
        self.launch("auto", "economy", "--discovery-cap", "5")
        self.assertEqual(self.read("usage")["discovery_calls"], 5)
        self.assertEqual(self.read("usage")["investigation_calls"], 2)
        with self.assertRaises(BudgetExhausted):
            self.launch("tiny", "economy", "--cap", "7")
        self.assertEqual(self.read("usage", "tiny")["calls"], 0)

    def test_corrupt_round_cannot_trigger_more_calls(self):
        self.batches = [scout()] * 2
        self.launch("auto", "economy", "--discovery-rounds", "2")
        write(self.home / "auto/round-1.json", {})
        with self.assertRaisesRegex(Pause, "checkpoint"):
            self.launch("auto", "economy", "--discovery-rounds", "2")
        self.assertEqual(self.read("pause")["status"], "blocked")
        self.assertEqual(len(self.calls), 2)

    def test_cli_scope_and_width(self):
        for profile, (rounds, width, cap) in profiles.DISCOVERY.items():
            plan = json.loads(self.cli("--plan", "--profile", profile))
            self.assertEqual(
                (
                    plan["discovery_rounds"],
                    plan["candidates_per_round"],
                    plan["discovery_launches"],
                ),
                (rounds, width, cap),
            )
        self.batches = [scout(*(lead(str(i)) for i in range(5)))]
        self.ratings = [[11, 22, 33, 44, 79]]
        self.launch("auto", "intensive")
        self.assertEqual(self.read("status")["selection"]["identity"], "4")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli(
                "--plan",
                "--topic",
                "Conjecture 1",
                "--profile",
                "economy",
                "--until-selected",
            )

    def test_no_tractable_route_dropped_before_search(self):
        self.batches = [scout(dict(lead("impossible"), tractability="none"))]
        self.launch("auto", "economy", "--discovery-rounds", "1")
        self.query.assert_not_called()
        self.assertEqual(
            self.read("discovery")["leads"][0]["reason"], "no_tractable_route"
        )

    def test_metadata_and_partial_results_survive_pool(self):
        meta = dict(
            lead("2505.09821#conjecture-1"),
            title="Gaussian polynomials",
            field="combinatorics",
            authors="Rodelet-Causse, Tevlin",
            keywords="q-Narayana, unimodality",
            partial_results="Only the classical specialization is known.",
            tractability="Test coefficients exactly",
        )
        self.batches = [scout(meta)]
        self.ratings = [[62]]
        self.launch("auto", "economy", "--discovery-rounds", "1")
        self.assertEqual(
            self.calls[1][1]["leads"][0]["partial_results"], meta["partial_results"]
        )
        self.launch("next", "balanced", "--area", "combinatorics")
        self.assertTrue(self.read("status", "next")["pool_selection"])
        self.assertEqual(
            self.read("literature-before", "next")["body"]["evidence"]["scout_claims"],
            meta["partial_results"],
        )
        self.assertIn(
            ["q-Narayana", "unimodality"],
            self.read("novelty-before", "next")["result"]["spec"]["queries"],
        )
        self.assertEqual(
            json.loads(self.cli("--stats"))["discovery"]["total"][
                "assessments_by_size"
            ]["1"]["batches"],
            1,
        )

    def test_automatic_guard_and_resume_no_unintended_cap_raise(self):
        self.batches = [scout(lead("x"))]
        with self.assertRaises(BudgetExhausted):
            self.launch(
                "auto",
                "economy",
                "--cap",
                "7",
                "--discovery-cap",
                "6",
                "--investigation-cap",
                "8",
            )
        with self.assertRaises(BudgetExhausted):
            self.launch()
        self.assertFalse(self.calls)
        self.ratings = [[14]]
        self.launch("auto", "economy", "--cap", "10")
        usage = self.read("usage")
        self.assertEqual(
            (
                usage["discovery_limit"],
                usage["call_limit"],
                usage["campaign_call_limit"],
            ),
            (6, 8, 10),
        )

    def test_pool_must_refresh_despite_cached_prior_job(self):
        self.batches = [scout(lead("new"))]
        self.ratings = [[60]]
        self.launch("auto", "economy", "--discovery-rounds", "1")
        self.batches = [scout()]
        with patch(
            "math_harness.novelty.scan",
            return_value=dict(decision="possible_prior", queries={}, gaps=[]),
        ) as check:
            self.launch("next", "balanced", "--discovery-rounds", "1")
        check.assert_called_once()
        self.assertEqual(self.read("status", "next")["status"], "discovery_exhausted")
        self.assertNotIn("worker", [r for r, _ in self.calls])

    def test_routing_learns_only_after_repeated_rounds(self):
        r = Run(
            Config(root=self.root, profile="economy", automatic=True), "job", "open"
        )
        for i in range(3):
            with self.store.db() as db:
                db.execute(
                    "INSERT INTO strategies VALUES(?,?,?,?,?,?,?,?,?)",
                    (str(i), 1, "economy", "general", "testable", "graphs", 2, 1, 1),
                )
            order, fields = pursuit.strategy_order(r)
            self.assertEqual(order[1], "testable" if i == 2 else "diversify")
            self.assertEqual(fields, ["graphs"] if i == 2 else [])

    def test_topic_phrases_replace_notation(self):
        c = dict(
            lead("2505.09821#conjecture-1"),
            authors="Rodelet-Causse, Tevlin",
            keywords="q-Narayana, unimodality",
            statement="Conjecture 1. Unimodal coefficient sequence where brackets denote Gaussian binomials.",
        )
        spec = novelty.discovery_plan(c)
        self.assertEqual(
            spec["queries"],
            [
                ["2505.09821"],
                ["q-Narayana", "unimodality"],
                ["Rodelet-Causse", "Tevlin", "Conjecture 1"],
            ],
        )
        self.assertNotIn(
            "brackets denote",
            json.dumps(novelty.discovery_plan(dict(c, keywords="unknown"))),
        )

    def test_search_action_and_repeat_annotation(self):
        def event(i, kind):
            return json.dumps(
                dict(
                    type="item.completed",
                    item=dict(
                        type="web_search",
                        id=i,
                        action=dict(
                            type=kind,
                            query="hidden term",
                            url="https://example.org/page",
                        ),
                        result_bytes=8,
                    ),
                )
            )

        data = costs.codex_usage(
            "\n".join(
                [event("1", "search"), event("2", "search"), event("3", "open_page")]
            ),
            True,
        )
        self.assertEqual(
            [r["possible_repeat"] for r in data["search_receipts"]],
            [False, True, False],
        )
        self.assertNotIn("hidden term", json.dumps(data))
