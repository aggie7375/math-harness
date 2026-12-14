"""Offline coverage of unbounded proof search, reviews, guards and replay."""

import contextlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import replay
from math_harness import fixture, profiles
from math_harness.director import Config, Run
from math_harness.runtime import BudgetExhausted, Pause, encode
from tests import test_pursuit
from tests.test_coordination import advance
from tests.test_discovery import lead
from tests.test_profiles import answer, candidate, scout


class AutomaticSearch(unittest.TestCase):
    def setUp(self):
        self.cli = test_pursuit.Automatic()
        self.cli.setUp()
        self.addCleanup(self.cli.doCleanups)

    def test_profiles_and_optional_guards(self):
        for profile, limits in profiles.LIMITS.items():
            plan = json.loads(
                self.cli.cli("--plan", "--profile", profile, "--until-solved")
            )
            self.assertEqual(plan["target_difficulty"], list(profiles.BANDS[profile]))
            self.assertEqual(plan["initial_workers"], limits["workers"])
            self.assertEqual(plan["initial_solver_batch_budget"], limits["search"])
            for guard in (
                "campaign_call_limit",
                "max_solver_launches",
                "draft_repairs",
                "wall_seconds",
                "investigation_launches",
            ):
                self.assertIsNone(plan[guard])
        plan = json.loads(
            self.cli.cli(
                "--plan",
                "--profile",
                "economy",
                "--until-selected",
                "--until-solved",
                "--cap",
                "25",
                "--investigation-cap",
                "17",
                "--workers",
                "1",
                "--seconds",
                "180",
                "--cost-cap",
                "5",
                "--usage-cap",
                "15",
                "--tokens",
                "120000",
            )
        )
        self.assertEqual(
            [
                plan[k]
                for k in (
                    "campaign_call_limit",
                    "investigation_launches",
                    "max_simultaneous_calls",
                    "wall_seconds",
                    "cost_cap_usd",
                    "usage_cap_points",
                    "token_allowance",
                )
            ],
            [25, 17, 1, 180, 5, 15, 120000],
        )
        self.assertIsNone(plan["discovery_rounds"])

    def test_conflicting_options(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for opts in [
                ("--continuous",),
                ("--search", "10"),
                ("--queue", "file"),
                ("--adaptive-extra", "1"),
                ("--repairs", "3"),
                ("--cycles", "2"),
                ("--continue", "other"),
                ("--demo",),
            ]:
                with self.assertRaises(SystemExit):
                    self.cli.cli(
                        "--plan", "--profile", "balanced", "--until-solved", *opts
                    )

    def test_all_profiles_rotate_then_stop_without_rediscovery(self):
        for name, score in zip(profiles.BANDS, (12, 51, 82)):
            self.cli.batches = [scout(lead(name))]
            self.cli.ratings = [[score]]
            self.cli.calls = []
            self.cli.launch(name, name, "--until-solved")
            waves = self.cli.read("until-solved", name)["waves"]
            self.assertEqual(len(waves), 3)
            self.assertEqual(waves[0]["workers"], profiles.LIMITS[name]["workers"])
            self.assertEqual(waves[-1]["workers"], 4)
            self.assertEqual(self.cli.read("status", name)["status"], "partial")
            self.assertEqual(
                [role for role, _ in self.cli.calls if role != "worker"],
                ["scout", "assessor", "priority"],
            )
            self.assertEqual(
                {
                    data["target"]["identity"]
                    for role, data in self.cli.calls
                    if role == "worker"
                },
                {name},
            )
            self.assertIsNone(self.cli.read("usage", name)["call_limit"])
            self.cli.calls = []
            self.cli.launch(name, name, "--until-solved")
            self.assertFalse(self.cli.calls)

    def test_explicit_guard_and_resume(self):
        self.cli.batches = [scout(lead("fixed"))]
        self.cli.ratings = [[20]]
        with self.assertRaises(BudgetExhausted):
            self.cli.launch(
                "auto", "economy", "--until-solved", "--investigation-cap", "6"
            )
        old = self.cli.read("usage")
        self.assertEqual(old["investigation_calls"], 2)
        self.cli.calls = []
        self.cli.launch(
            "auto", "economy", "--until-solved", "--investigation-cap", "32"
        )
        self.assertTrue(self.cli.calls)
        self.assertEqual(set(r for r, _ in self.cli.calls), {"worker"})
        self.assertEqual(
            self.cli.read("usage")["calls"], old["calls"] + len(self.cli.calls)
        )

    def test_new_meter_window_requires_expiry_and_explicit_opt_in(self):
        self.cli.batches = [scout(lead("fixed"))]
        self.cli.ratings = [[20]]
        now = int(time.time())
        meter = dict(usedPercent=10, windowDurationMins=300, resetsAt=now + 100)
        args = [
            "auto",
            "economy",
            "--until-solved",
            "--usage-cap",
            "15",
            "--investigation-cap",
        ]
        with patch("math_harness.meter.read_window", return_value=meter):
            with self.assertRaises(BudgetExhausted):
                self.cli.launch(*args, "6")
            with self.assertRaises(Pause):
                self.cli.launch(*args, "32", "--new-usage-window")
            meter.update(usedPercent=3, resetsAt=now + 20000)
            with patch("time.time", return_value=now + 101):
                with self.assertRaises(Pause):
                    self.cli.launch(*args, "32")
                self.cli.launch(*args, "32", "--new-usage-window")
        five = self.cli.read("usage")["five_hour"]
        self.assertEqual(five["previous_windows"][0]["baseline"], 10)
        self.assertEqual(five["baseline"], 3)
        self.assertEqual(five["cap"], 15)

    def test_no_clearance_no_solver(self):
        self.cli.batches = [scout(lead("fixed"))]
        self.cli.ratings = [[20]]
        self.cli.verdicts = ["prior"]
        self.cli.launch("auto", "economy", "--until-solved", "--discovery-rounds", "1")
        self.assertNotIn("worker", [role for role, _ in self.cli.calls])
        self.assertFalse((self.cli.home / "auto" / "until-target.json").exists())


class SameTarget(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / "live" / "job"
        self.calls = []
        self.solver = lambda step: answer("stalled")
        self.response = {}
        self.method = "Tested n=40 by substitution to verify the boundary and reverse implication."

    def case(self, **kwargs):
        cfg = Config(root=self.home, profile="economy", until_solved=True, **kwargs)

        def provider(step, role):
            self.calls.append(step)
            if step in self.response:
                return self.response[step]
            if role == "scout":
                return scout(candidate("fixed", 20), scope="exact")
            if role == "worker":
                return dict(self.solver(step), method_check=self.method)
            return fixture.respond(step, role)

        run = Run(cfg, "job", "single question", provider=provider)
        with contextlib.redirect_stdout(io.StringIO()):
            run.run()
        return run

    def data(self, name):
        return json.loads((self.folder / (name + ".json")).read_text())

    def test_breaks_past_100_and_caches(self):
        def work(step):
            if step == "branch0-101":
                return advance("x = 101", decision="candidate")
            return advance("x = " + step.split("-")[-1])

        self.solver = work
        cfg = dict(
            workers=1, strategies=1, fixed_search_settings=["workers", "strategies"]
        )
        self.response["referee-0"] = fixture.respond("pass", "referee")
        r = self.case(**cfg)
        self.assertEqual(r.tree.total, 101)
        self.assertEqual(self.data("status")["status"], "human_review")
        self.assertEqual(replay.audit_proof(self.folder)["attempts"], 101)
        self.assertEqual(self.case(**cfg).calls, 0)

    def test_new_strategy_solves_after_stall(self):
        self.solver = lambda step: (
            advance("x = 7", decision="candidate")
            if step == "branch2-1"
            else answer("stalled")
        )
        self.case()
        self.assertEqual(self.data("status")["status"], "human_review")
        self.assertEqual(self.data("until-solved")["summary"]["waves"], 2)
        self.assertEqual(self.calls.count("before"), 1)
        for step in (
            "referee-0",
            "repair-0",
            "referee-1",
            "check-1",
            "refresh",
            "root",
        ):
            self.assertIn(step, self.calls)

    def test_repairs_continue_beyond_profile(self):
        self.solver = lambda step: advance("x = 7", decision="candidate")
        self.response["referee-1"] = dict(
            fixture.respond("referee-0", "referee"), objections="other gap"
        )
        self.response["repair-1"] = dict(
            fixture.respond("repair-0", "solve"),
            proof="An alternative valid proof at n=40.",
        )
        self.case(strategies=1)
        self.assertIn("check-2", self.calls)
        self.assertEqual(self.data("status")["status"], "human_review")

    def test_failed_draft_returns_to_search(self):
        self.solver = lambda step: advance("unique " + step, decision="candidate")
        self.response["repair-0"] = dict(
            fixture.respond("repair-0", "solve"), decision="partial"
        )
        self.case(strategies=1, fixed_search_settings=["strategies"])
        self.assertIn("branch1-1", self.calls)
        self.assertIn("referee-1", self.calls)
        self.assertEqual(self.data("status")["status"], "human_review")
        self.assertIn("branch0-1", self.data("register")["quarantine"])

    def test_late_conflict_prevents_handoff(self):
        self.solver = lambda step: advance("x = 7", decision="candidate")
        self.response["refresh"] = dict(
            fixture.respond("refresh", "priority"), decision="prior"
        )
        self.case(strategies=1)
        self.assertEqual(self.data("status")["status"], "prior")
        self.assertNotIn("root", self.calls)

    def test_renewal_rechecks_only_selected_target(self):
        with self.assertRaises(BudgetExhausted):
            self.case(cap=8)
        self.calls.clear()
        with patch("time.time", return_value=time.time() + 15000):
            self.case(cap=24)
        self.assertEqual(self.calls.count("renew-1"), 1)
        self.assertNotIn("screen", self.calls)
        self.assertNotIn("before", self.calls)
        self.assertEqual(self.data("usage")["until_solved"]["renewals"], 1)

    def test_renewal_conflict_stops_before_dispatch(self):
        with self.assertRaises(BudgetExhausted):
            self.case(cap=8)
        self.calls.clear()
        self.response["renew-1"] = dict(
            fixture.respond("priority", "priority"), decision="prior"
        )
        with patch("time.time", return_value=time.time() + 15000):
            self.case(cap=24)
        self.assertEqual(self.calls, ["renew-1"])
        self.assertEqual(self.data("status")["status"], "prior")

    def test_explicit_limits_not_dropped(self):
        with self.assertRaises(BudgetExhausted):
            self.case(cap=8, seconds=180)
        with self.assertRaises(ValueError):
            self.case(seconds=180)
        with self.assertRaises(ValueError):
            self.case(cap=24)
        self.assertEqual(self.data("until-solved")["phase"], "paused")

    def test_lean_repairs_and_semantic_check(self):
        self.solver = lambda step: advance("x = 7", decision="candidate")
        self.response["lean-1"] = dict(
            fixture.respond("lean-1", "formal"), body="bad second try"
        )

        class Lean:
            def __init__(self, *args):
                self.lib, self.version = "Std", "fixture"

            def verify(self, path, prop, body, remaining):
                if body != fixture.GOOD:
                    raise ValueError("bad proof " + body)
                return {"readback": "exercise"}

        with patch("math_harness.director.Lean", Lean):
            self.case(strategies=1, lean=True)
        self.assertIn("lean-2", self.calls)
        self.assertEqual(self.calls[-1], "equivalence")
        self.assertEqual(self.data("status")["status"], "human_review")

    def test_lost_solver_packet_cannot_trigger_repurchase(self):
        with self.assertRaises(BudgetExhausted):
            self.case(cap=8)
        (self.folder / "branch0-1.json").rename(self.folder / "missing")
        self.calls.clear()
        with self.assertRaisesRegex(Pause, "Missing proof evidence"):
            self.case(cap=24)
        self.assertFalse(self.calls)

    def test_changed_target_cannot_resume(self):
        with self.assertRaises(BudgetExhausted):
            self.case(cap=8)
        pin = self.data("until-target")
        pin["data"]["frozen"]["statement"] = "Other conjecture"
        (self.folder / "until-target.json").write_text(encode(pin))
        self.calls.clear()
        with self.assertRaises(Pause):
            self.case(cap=24)
        self.assertFalse(self.calls)

    def test_stop_file_blocks_new_calls(self):
        def stop(step):
            (self.home / "live" / "job.stop").touch()
            return answer("stalled")

        self.solver = stop
        with self.assertRaises(Pause):
            self.case(workers=1)
        self.assertEqual(self.calls, ["screen", "before", "branch0-1"])
