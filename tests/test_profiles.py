"""Offline CLI and scheduling checks for profiled investigations."""

import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import harness
from math_harness import costs, fixture, outcomes, profiles, progress
from math_harness.director import Config, new_budget
from math_harness.learning import analytics
from math_harness.runtime import Pause, Store

MODEL = "gpt-6.3-astra"


def candidate(key, score, family="identity"):
    c = fixture.respond("screen", "scout")
    del c["decision"], c["comparison"]
    return dict(
        c,
        identity=key,
        ratings=dict.fromkeys(profiles.WEIGHTS, score),
        rationale="Elementary arithmetic",
        family=family,
    )


def scout(*items, scope="discovery"):
    return dict(
        decision="select" if items else "skip",
        scope=scope,
        comparison="Comparison",
        candidates=list(items),
    )


def priority():
    return dict(
        fixture.respond("before", "priority"),
        source_review=dict(
            classification="no_match",
            primary_status="checked",
            primary_locator="Training exercise, section 1",
            source_check="The fictional source only poses the question.",
            candidate_check="No supplied result implies the proposed construction.",
            missing_step="none",
        ),
        assessment=dict(
            coverage="none",
            covered="none",
            remaining="Full question",
            conflicts="none",
            comparisons=[],
            additional=[],
        ),
    )


def answer(
    state="partial", deduction="none", obstacle="factorization", label="blocked"
):
    return dict(
        fixture.worker(state),
        method_check="Tested n=40 by substitution and checked the boundary",
        suggested_lemma="none",
        progress=label,
        deduction=deduction,
        obstacle=obstacle,
    )


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "live")
        self.roles = []
        self.scout = scout(
            candidate("hard", 85), candidate("easy", 20), candidate("medium", 55)
        )
        self.worker = lambda data: answer()

    def agent(self, prompt, schema, route, timeout, web, usage, monitor=None):
        usage.update(
            input_tokens=1000, output_tokens=100, web_search_calls=2 if web else 0
        )
        role = prompt.split("Your assigned role is ")[1].split(".")[0]
        self.roles.append(role)
        data = json.loads(prompt.split("Input data\n")[-1])
        if role == "scout":
            self.assertTrue(web)
            self.assertIn("candidates", schema["required"])
            return self.scout
        if role == "worker":
            self.assertIn("deduction", schema["required"])
            return self.worker(data)
        if role == "priority" and "source_review" in schema["properties"]:
            return priority()
        return fixture.respond(role, role)

    def cli(self, *args):
        out = io.StringIO()
        with (
            patch.object(sys, "argv", ["harness.py", "--root", str(self.root), *args]),
            contextlib.redirect_stdout(out),
            patch("math_harness.novelty.search", return_value=[]),
            patch("math_harness.director.agent", side_effect=self.agent),
            patch("math_harness.meter.read_window", side_effect=AssertionError("No meter expected")),
        ):
            harness.main()
        return out.getvalue()

    def run_job(self, name, *extra):
        return self.cli(
            "--live",
            "--name",
            name,
            "--topic",
            "open graph questions",
            "--area",
            "graphs",
            "--model",
            MODEL,
            *extra,
        )

    def read(self, job, filename="status"):
        return json.loads((self.root / "live" / job / (filename + ".json")).read_text())

    def test_profiles_and_independent_guards(self):
        for name, cap in zip(profiles.BANDS, [12, 18, 32]):
            plan = json.loads(self.cli("--plan", "--profile", name))
            self.assertEqual(plan["investigation_launches"], cap)
            self.assertEqual(
                plan["campaign_call_limit"], cap + profiles.DISCOVERY[name][2]
            )
            self.assertIsNone(plan["token_allowance"])
            self.assertIsNone(plan["cost_cap_usd"])
            self.assertIsNone(plan["usage_cap_points"])
            self.assertEqual(plan["target_difficulty"], list(profiles.BANDS[name]))
        plan = json.loads(
            self.cli(
                "--plan",
                "--profile",
                "balanced",
                "--cost-cap",
                "1.35",
                "--tokens",
                "99000",
                "--usage-cap",
                "5",
            )
        )
        self.assertEqual(
            (plan["cost_cap_usd"], plan["token_allowance"], plan["usage_cap_points"]),
            (1.35, 99000, 5),
        )
        self.assertFalse(self.roles)

    def test_ranking_and_boundaries(self):
        prior = outcomes.calibration(self.store, "graphs")
        for p, key in zip(profiles.LIMITS, ["easy", "medium", "hard"]):
            report, pick = profiles.choose(self.scout, p, prior)
            self.assertEqual(pick["identity"], key)
            self.assertEqual(report["selected"]["band"], p)
        self.assertEqual(
            [profiles.band(n) for n in (0, 35, 36, 65, 66, 100)],
            ["economy", "economy", "balanced", "balanced", "intensive", "intensive"],
        )
        self.assertEqual(
            profiles.score(
                dict(dict.fromkeys(profiles.WEIGHTS, 0), proof_complexity=100)
            ),
            20,
        )
        for bad in (-1, 101, False, 4.5):
            with self.assertRaises(ValueError):
                profiles.choose(scout(candidate("bad", bad)), "economy", prior)

    def test_exact_question_preserved(self):
        self.scout = scout(candidate("fixed", 88), scope="exact")
        self.run_job("x")
        status = self.read("x")
        self.assertEqual(status["selection"]["identity"], "fixed")
        self.assertEqual(status["progress"]["recommended_profile"], "intensive")

    def test_no_match_stops_before_review(self):
        self.scout = scout(candidate("hard", 87))
        self.run_job("skip")
        self.assertEqual(self.roles, ["scout"])
        self.assertEqual(self.read("skip")["status"], "skipped")

    def test_shared_obstacle_and_continuation(self):
        self.run_job("shared", "--cost-cap", "4")
        self.assertEqual(self.roles, ["scout", "priority", "worker", "worker"])
        s = self.read("shared")
        self.assertEqual(set(s["progress"]["stops"].values()), {"shared obstacle"})
        self.assertEqual(s["progress"]["recommended_profile"], "balanced")
        self.assertEqual(self.read("shared", "usage")["api_cost"]["total_usd"], 0.088)
        self.assertEqual(
            self.read("shared", "selection")["selected"]["identity"], "easy"
        )
        self.run_job("shared", "--cost-cap", "4")
        self.assertEqual(len(self.roles), 4)
        self.worker = lambda data: answer("candidate", "n=40", "none", "advance")
        self.cli("--live", "--continue", "shared", "--search", "8", "--cap", "20")
        self.assertEqual(self.read("shared")["status"], "human_review")
        self.assertEqual(self.roles.count("scout"), 1)
        self.assertEqual(self.roles.count("priority"), 2)
        u = self.read("shared", "usage")
        self.assertEqual(u["cost_cap_usd"], 4)
        self.assertIsNone(u["token_allowance"])
        self.assertEqual(u["continuation"]["api_cost"]["launches"], 6)

    def test_productive_sibling_survives(self):
        def worker(data):
            if "algebraic" in data["approach"]:
                return (
                    answer("candidate", "n=40", "none", "advance")
                    if data["previous"]
                    else answer("partial", "one factor", "other", "advance")
                )
            return answer()

        self.worker = worker
        self.run_job("mixed", "--profile", "balanced")
        self.assertEqual(self.roles.count("worker"), 4)
        self.assertEqual(self.read("mixed")["status"], "human_review")

    def test_rephrases_do_not_earn_repeat_attempts(self):
        def worker(data):
            return dict(
                answer(deduction="n > 5.", label="advance"),
                next_step=str(data["remaining"]["steps"]),
            )

        self.worker = worker
        self.run_job("p", "--strategies", "1")
        self.assertEqual(self.roles.count("worker"), 3)
        self.assertIn("two attempts", self.read("p")["progress"]["stops"]["branch0"])
        self.assertFalse(
            progress.similar(
                "the longest path has length >= 7", "the longest path has length >= 8"
            )
        )

    def test_only_human_labels_change_calibration(self):
        for i in range(3):
            name = f"job{i}"
            self.scout = scout(candidate(name, 20))
            self.run_job(name)
            with self.assertRaises(ValueError):
                outcomes.record(self.store, name, "verified", "review")
            self.cli(
                "--record",
                name,
                "--verdict",
                "unsuccessful",
                "--evidence",
                "review notes",
                "--difficulty",
                "45",
            )
        self.assertEqual(outcomes.calibration(self.store, "graphs")["offset"], 10)
        self.assertEqual(outcomes.calibration(self.store, "other")["offset"], 0)
        self.scout = scout(candidate("new", 28))
        self.run_job("four")
        self.assertEqual(self.read("four", "selection")["ranking"][0]["score"], 38)
        self.assertEqual(self.read("four")["status"], "skipped")
        self.worker = lambda data: answer("candidate", "n=40", "none", "advance")
        self.scout = scout(candidate("fifth", 12))
        self.run_job("five")
        self.assertEqual(analytics(self.store)["research"]["total"]["verified"], 0)
        self.cli(
            "--record",
            "five",
            "--verdict",
            "verified",
            "--evidence",
            "review",
            "--credit",
            "direct",
            "--difficulty",
            "22",
        )
        stats = json.loads(self.cli("--stats"))["research"]
        self.assertEqual(stats["by_field"]["graphs"]["success_rate"], 0.25)
        self.assertEqual(stats["by_difficulty"]["economy"]["reviewed"], 4)
        self.assertEqual(
            stats["strategy_by_family"]["identity"]["direct"]["credited"], 1
        )
        self.assertEqual(stats["prediction"]["band_accuracy"], 0.25)
        self.assertEqual(stats["by_verdict"]["unsuccessful"]["mean_usd"], 0.088)
        self.assertEqual(stats["by_verdict"]["verified"]["mean_usd"], 0.176)
        self.run_job("five")
        self.assertEqual(self.read("five", "usage")["fresh_calls"], 0)

    def test_dollar_reservations_include_web_and_persist(self):
        for bad in ["0", "-1", "nan", "1e3", "1.0000000001"]:
            with self.assertRaises(ValueError):
                costs.parse_cap(bad)
        cfg = Config(root=self.root, cost_cap=costs.parse_cap("0.33"))
        b = new_budget(cfg, "guard")
        first = b.begin("guard", "screen", "scout", MODEL, "q", 8000)
        with self.assertRaisesRegex(Pause, "Cost cap"):
            b.begin("guard", "worker", "worker", MODEL, "q", 8000)
        b.end(
            first,
            time.monotonic(),
            dict(input_tokens=100, output_tokens=10, web_search_calls=1),
            web=True,
        )
        with self.assertRaisesRegex(Pause, "Cost cap"):
            new_budget(cfg, "guard").begin(
                "guard", "worker", "worker", MODEL, "q", 8000
            )
        with self.assertRaises(Pause):
            new_budget(Config(root=self.root), "guard")
        with self.assertRaisesRegex(Pause, "priced model"):
            b.begin("guard", "worker", "worker", "other", "q", 1)

    def test_concurrent_cost_reservations_and_missing_charges(self):
        b = new_budget(Config(root=self.root, cost_cap=costs.parse_cap(".5")), "guard")

        def try_reserve(i):
            try:
                return b.begin("guard", str(i), "worker", MODEL, "prompt", 8000)
            except Pause:
                return None

        with ThreadPoolExecutor(max_workers=4) as executor:
            tickets = list(filter(None, executor.map(try_reserve, range(4))))
        self.assertEqual(len(tickets), 1)
        b.end(tickets[0], time.monotonic(), {})
        with self.assertRaisesRegex(Pause, "incomplete"):
            b.begin("guard", "next", "worker", MODEL, "prompt", 1)

    def test_token_limit_optional_but_sticky(self):
        b = new_budget(Config(root=self.root, tokens=100), "guard")
        b.begin("guard", "first", "worker", MODEL, "x", 90)
        with self.assertRaisesRegex(Pause, "token allowance"):
            b.begin("guard", "second", "worker", MODEL, "x", 90)
        with self.assertRaisesRegex(Pause, "--tokens"):
            new_budget(Config(root=self.root), "guard")

    def test_tight_cost_guard_then_explicit_increase(self):
        with self.assertRaisesRegex(Pause, "Cost cap"):
            self.run_job("spend", "--cost-cap", "0.34")
        self.assertEqual(self.roles, ["scout"])
        self.assertEqual(
            self.read("spend", "usage")["cost_guard"]["remaining_usd"], 0.308
        )
        with self.assertRaisesRegex(Pause, "--cost-cap"):
            self.run_job("spend")
        self.run_job("spend", "--cost-cap", "2")
        self.assertEqual(self.roles.count("scout"), 1)
        self.assertEqual(self.read("spend", "usage")["calls"], 4)
        with self.assertRaisesRegex(Pause, "Cost cap"):
            self.cli(
                "--live", "--continue", "spend", "--search", "7", "--cost-cap", "0.30"
            )
        self.cli("--live", "--continue", "spend", "--search", "7", "--cost-cap", "2")
        self.assertEqual(self.roles.count("scout"), 1)
        self.assertEqual(
            self.read("spend", "usage")["continuation"]["api_cost"]["launches"], 2
        )

    def test_stale_cost_hold_blocks_restart(self):
        cfg = Config(root=self.root, cost_cap=costs.parse_cap("4"))
        new_budget(cfg, "interrupted").begin("a", "one", "worker", MODEL, "x", 8000)
        with self.assertRaisesRegex(Pause, "earlier invocation"):
            new_budget(cfg, "interrupted").begin("a", "two", "worker", MODEL, "x", 8000)

    def test_unscoped_profile_discovery(self):
        self.cli("--live", "--profile", "intensive", "--name", "auto", "--model", MODEL)
        self.assertEqual(self.read("auto")["selection"]["identity"], "hard")
        self.assertEqual(self.read("auto", "usage")["call_limit"], 32)
        self.assertEqual(self.roles.count("worker"), 4)

    def test_unchanged_inputs_and_tampered_evidence(self):
        self.run_job("tamper")
        packet = self.read("tamper", "branch0-1")
        packet["output"]["claim"] = "different"
        (self.root / "live/tamper/branch0-1.json").write_text(json.dumps(packet))
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            outcomes.record(self.store, "tamper", "unsuccessful", "independent review")

    def test_feedback_changes_only_close_ranking(self):
        prior = dict(offset=0, families={"bounds": {"bonus": 1.5}})
        report, pick = profiles.choose(
            scout(candidate("a", 18), candidate("b", 19, "bounds"), candidate("c", 39)),
            "economy",
            prior,
        )
        self.assertEqual(pick["identity"], "b")
        self.assertFalse(report["ranking"][-1]["eligible"])
