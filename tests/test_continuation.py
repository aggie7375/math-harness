"""Exercise the live continuation path with offline model and source adapters."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import harness
from math_harness import fixture
from math_harness.director import Config
from math_harness.runtime import Pause


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = self.root / "live" / "graphs"
        self.requests = []
        self.used = 12
        self.reset = 4102444800
        for mock in (
            contextlib.redirect_stdout(io.StringIO()),
            patch("math_harness.novelty.search", return_value=[]),
            patch("math_harness.director.agent", side_effect=self.agent),
            patch("math_harness.meter.read_window", side_effect=self.sample),
        ):
            mock.__enter__()
            self.addCleanup(mock.__exit__, None, None, None)
        cfg = Config(root=self.root, model="gpt-6.3-astra", usage_cap=15, search=2)
        harness.campaign(cfg, "graphs", ["public graphs"])
        self.assertEqual(self.read("status.json")["status"], "partial")
        self.requests.clear()
        self.used = 50

    def sample(self):
        return dict(usedPercent=self.used, windowDurationMins=300, resetsAt=self.reset)

    def agent(self, prompt, schema, route, timeout, web, usage, monitor=None):
        role = prompt.split("Your assigned role is ")[1].split(".")[0]
        data = json.loads(prompt.split("Input data\n")[-1])
        self.requests.append((role, data, web))
        usage.update(input_tokens=1200, output_tokens=80, web_search_calls=int(web))
        if role == "worker" and getattr(self, "candidate", False):
            return fixture.worker("candidate", "At n=40 both factors are 41.")
        if role == "worker":
            return dict(
                fixture.worker("partial"),
                next_step="try " + str(len(data["avoid"])),
            )
        response = fixture.respond(role, role)
        if role == "synthesis":
            response["decision"] = "partial"
        return response

    def read(self, name):
        return json.loads((self.job / name).read_text())

    def extend(self, limit=6, mode="--live", guard=15, *extra):
        args = [
            "harness.py",
            mode,
            "--continue",
            "graphs",
            "--root",
            str(self.root),
            "--search",
            str(limit),
            "--cap",
            "24",
            "--tokens",
            "200000",
        ]
        if guard:
            args += ["--usage-cap", str(guard)]
        with (
            patch.object(sys, "argv", args + list(extra)),
            patch(
                "math_harness.novelty.scan",
                side_effect=AssertionError("Unexpected source scan"),
            ),
        ):
            harness.main()

    def test_replay_extension_and_repeated_limits(self):
        original = self.read("usage.json")
        self.extend(mode="--plan")
        self.assertFalse((self.job / "continuations.json").exists())
        self.assertFalse(self.requests)
        self.extend()
        self.assertEqual(len(self.requests), 4)
        for role, data, web in self.requests:
            self.assertEqual(role, "worker")
            self.assertFalse(web)
            self.assertTrue(data["previous"])
        u = self.read("usage.json")
        self.assertEqual(u["calls"], 8)
        self.assertEqual(u["cache_hits"], 4)
        self.assertEqual(u["five_hour"]["ceiling"], 65)
        self.assertEqual(self.read("continuations/6/usage.json"), original)
        self.assertEqual(self.read("../graphs.window.json")["baseline"], 12)
        self.assertEqual(u["continuation"]["api_cost"]["total_usd"], 0.0512)
        self.assertEqual(u["continuation"]["api_cost"]["known_web_search_calls"], 0)
        self.assertEqual(self.read("tree.json")["attempts"], 6)
        self.extend()
        self.assertEqual(len(self.requests), 4)
        self.used = 55
        self.extend(8)
        self.assertEqual(len(self.requests), 6)
        self.assertEqual(self.read("tree.json")["attempts"], 8)
        self.assertEqual(self.read("usage.json")["five_hour"]["baseline"], 55)

    def test_candidate_still_requires_fresh_final_review(self):
        self.candidate = True
        with patch("math_harness.novelty.scan", wraps=harness.novelty.scan) as scan:
            with patch.object(
                sys,
                "argv",
                [
                    "harness.py",
                    "--live",
                    "--continue",
                    "graphs",
                    "--root",
                    str(self.root),
                    "--search",
                    "6",
                    "--cap",
                    "24",
                    "--tokens",
                    "200000",
                    "--usage-cap",
                    "15",
                ],
            ):
                harness.main()
            scan.assert_called_once()
        self.assertEqual(
            [r for r, _, _ in self.requests],
            ["worker", "worker", "referee", "check", "priority", "integrate"],
        )
        self.assertEqual(self.read("status.json")["status"], "human_review")
        with self.assertRaisesRegex(ValueError, "completed partial"):
            self.extend(8)

    def test_resume_interrupted_search_preserves_charges(self):
        def interrupt(prompt, *args, **kwargs):
            data = json.loads(prompt.split("Input data\n")[-1])
            if data["remaining"]["steps"] == 2:
                raise Pause("offline interruption")
            return self.agent(prompt, *args, **kwargs)

        with (
            patch("math_harness.director.agent", side_effect=interrupt),
            self.assertRaises(Pause),
        ):
            self.extend()
        original = self.read("usage.json")["calls"]
        self.assertGreater(original, 6)
        self.used = 52
        self.extend()
        u = self.read("usage.json")
        self.assertEqual(u["calls"], original + 2)
        self.assertEqual(u["five_hour"]["baseline"], 50)
        self.assertEqual(u["continuation"]["api_cost"]["launches"], u["calls"] - 4)
        self.assertEqual(
            u["continuation"]["api_cost"]["incomplete_launches"], original - 6
        )
        self.assertFalse((self.job / "pause.json").exists())

    def test_meter_persists_on_interruption(self):
        self.used = 99
        with self.assertRaisesRegex(Pause, "headroom"):
            self.extend()
        with self.assertRaisesRegex(ValueError, "same continuation"):
            self.extend(guard=16)
        with self.assertRaisesRegex(ValueError, "completed partial"):
            self.extend(10)
        self.used = 60
        with self.assertRaisesRegex(Pause, "five-hour usage decreased"):
            self.extend()
        self.assertEqual(self.read("continuations/6/window.json")["baseline"], 99)
        self.assertFalse(self.requests)

    def renew(self, limit=6):
        args = [
            "harness.py",
            "--live",
            "--continue",
            "graphs",
            "--search",
            str(limit),
            "--cap",
            "24",
            "--tokens",
            "200000",
            "--usage-cap",
            "15",
            "--renew-clearance",
            "--root",
            str(self.root),
        ]
        with patch.object(sys, "argv", args):
            harness.main()

    def test_expired_renewal(self):
        for name in ("before.json", "novelty-before.json"):
            receipt = self.read(name)
            receipt["epoch"] -= 15000
            (self.job / name).write_text(json.dumps(receipt))
        original = (self.job / "before.json").read_bytes()
        self.renew()
        self.assertEqual(
            [r for r, _, _ in self.requests], ["priority"] + ["worker"] * 4
        )
        self.assertEqual((self.job / "before.json").read_bytes(), original)
        self.assertEqual(
            self.requests[0][1]["target"], self.read("plan.json")["target"]
        )
        self.requests.clear()
        self.renew()
        self.assertFalse(self.requests)

    def test_second_renewal_and_final_refresh(self):
        self.renew()
        self.requests.clear()
        self.candidate = True
        self.renew(8)
        self.assertEqual(
            [r for r, _, _ in self.requests],
            [
                "priority",
                "worker",
                "worker",
                "referee",
                "check",
                "priority",
                "integrate",
            ],
        )
        status = self.read("status.json")
        self.assertEqual(status["status"], "human_review")
        for key in ("renew-bounded-6", "renew-bounded-8", "refresh"):
            self.assertIn(key, status["evidence"])

    def test_uncertain_renewal_stops_before_solver(self):
        def unresolved(*args, **kwargs):
            return dict(
                self.agent(*args, **kwargs),
                decision="uncertain",
                closest="Unresolved date",
            )

        with patch("math_harness.director.agent", side_effect=unresolved):
            self.renew()
        self.assertEqual(self.read("status.json")["status"], "uncertain")
        self.assertEqual([r for r, _, _ in self.requests], ["priority"])

    def test_require_fresh_intact_review(self):
        path = self.job / "before.json"
        receipt = self.read("before.json")
        receipt["epoch"] -= 15000
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(Pause, "expired"):
            self.extend()
        receipt["output"]["decision"] = "prior"
        path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "Changed evidence"):
            self.extend()
        self.assertFalse(self.requests)

    def test_refuse_changed_configuration_and_invalid_limits(self):
        for args in [
            (2,),
            (6, "--live", None),
            (6, "--live", 15, "--model", "different"),
            (6, "--live", 15, "--cap", "11"),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.extend(*args)
        self.assertFalse(self.requests)

    def test_missing_historical_batch_never_redispatched(self):
        (self.job / "batch-0.json").rename(self.job / "lost.json")
        with self.assertRaisesRegex(Pause, "historical batch"):
            self.extend()
        self.assertFalse(self.requests)
