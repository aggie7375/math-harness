"""Budget, meter and worker isolation tests. No live account needed."""

import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from math_harness import fixture, runtime
from math_harness.director import Config, Run, new_budget
from math_harness.meter import Window, guarded
from math_harness.runtime import Pause, charge


def sample(percent, reset=4102444800):
    return dict(usedPercent=percent, resetsAt=reset, windowDurationMins=300)


class BudgetTests(unittest.TestCase):
    def setUp(self):
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.path = self.root / "campaign.window.json"
        self.model = "gpt-6.3-astra"
        self.usage = dict(
            input_tokens=111715, cached_input_tokens=94208, output_tokens=1148
        )

    def test_previous_scout(self):
        b = new_budget(Config(root=self.root), "scout")
        ticket = b.begin("A", "screen", "scout", self.model, "test", 8000)
        self.assertTrue(b.end(ticket, time.monotonic(), self.usage))
        report = b.store.report("scout")
        self.assertEqual(report["tokens_charged"], 5592)
        self.assertEqual(report["raw_tokens"], 112863)
        self.assertGreaterEqual(b.capacity(8000), 9)
        self.assertEqual(charge(self.usage, "unknown"), 112863)
        self.assertEqual(
            charge(
                dict(input_tokens=100, cached_input_tokens=100, output_tokens=1),
                self.model,
            ),
            2,
        )

    def test_raw_and_invalid(self):
        b = new_budget(Config(root=self.root, raw_tokens=True), "raw")
        t = b.begin("A", "screen", "scout", self.model, "test", 8000)
        b.end(t, time.monotonic(), self.usage)
        self.assertEqual(b.store.report("raw")["tokens_charged"], 112863)
        b = new_budget(Config(root=self.root), "bad")
        t = b.begin("A", "screen", "scout", self.model, "test", 8000)
        self.assertFalse(
            b.end(t, time.monotonic(), dict(self.usage, cached_input_tokens=200000))
        )
        self.assertEqual(b.store.report("bad")["tokens_charged"], 8000)

    def test_cap_across_resume(self):
        cfg = Config(root=self.root, usage_cap=15)
        with patch(
            "math_harness.meter.read_window",
            side_effect=[sample(23), sample(25), sample(37)],
        ):
            b = new_budget(cfg, "test")
            t = b.begin("A", "x", "worker", self.model, "test", 8000)
            b.end(t, time.monotonic(), self.usage)
            b = new_budget(cfg, "test")
            with self.assertRaisesRegex(Pause, "headroom"):
                b.begin("B", "y", "worker", self.model, "test", 8000)
            self.assertEqual(b.window.data["used_points"], 14)
            self.assertEqual(b.store.report("test")["calls"], 1)
        for cap in (None, 30):
            with self.assertRaises(Pause):
                new_budget(Config(root=self.root, usage_cap=cap), "test")

    def test_guard_stops_active_worker_and_concurrent_launch(self):
        w = Window(self.path, 15)
        with patch(
            "math_harness.meter.read_window",
            side_effect=[sample(3), sample(16), sample(17)],
        ):
            w.start("first")
            with self.assertRaises(Pause):
                w.start("second")
            w.last = -10
            with self.assertRaisesRegex(Pause, "active worker"):
                w.poll()
            self.assertEqual(w.data["ceiling"], 18)
            self.assertEqual(w.active, {"first"})

    def test_reset_jitter_uses_saved_anchor_across_resume(self):
        anchor = 4102444800
        with patch(
            "math_harness.meter.read_window",
            side_effect=[
                sample(20),
                sample(21, anchor - 1),
                sample(21, anchor + 2),
                sample(22, anchor + 3),
                sample(22, anchor + 3),
            ],
        ) as read:
            w = Window(self.path, 15)
            w.start("review")
            w.last = -10
            w.poll()
            w.finish("review")
            self.assertEqual(read.call_count, 3)
            self.assertEqual(guarded(w)["used_points"], 1)
            w = Window(self.path, 15)
            with self.assertRaisesRegex(Pause, "reset timestamp changed"):
                w.start("next")
            self.assertFalse(w.active)
            self.assertEqual(read.call_count, 5)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["resets_at"], anchor)
        self.assertEqual(data["ceiling"], 35)
        self.assertEqual(data["latest"], 21)
        self.assertEqual(data["samples"][1]["observed_reset"], anchor - 1)
        self.assertEqual([r["reset"] for r in data["rejected"]], [anchor + 3] * 2)
        self.assertIsNone(guarded(w)["used_points"])

    def test_transient_reset_and_decrease_confirm_once(self):
        w = Window(self.path, 15)
        with patch(
            "math_harness.meter.read_window",
            side_effect=[
                sample(3),
                dict(sample(4, 4102444900), private="omit"),
                sample(4, 4102444798),
                sample(2),
                sample(5),
            ],
        ) as read:
            w.start("review")
            w.last = -10
            w.poll()
            w.finish("review")
            self.assertEqual(read.call_count, 5)
        self.assertIsNone(w.error)
        data = json.loads(self.path.read_text())
        self.assertNotIn("private", self.path.read_text())
        self.assertEqual([r["used"] for r in data["rejected"]], [4, 2])
        self.assertEqual([r["used"] for r in data["samples"]], [3, 4, 5])
        self.assertEqual(data["used_points"], 2)

    def test_persistent_decrease_and_failed_confirmation(self):
        for confirm in (sample(6), OSError("offline")):
            w = Window(self.path, 15)
            with patch(
                "math_harness.meter.read_window",
                side_effect=[sample(10), sample(5), confirm],
            ) as read:
                w.start("first")
                w.last = -10
                with self.assertRaises(Pause):
                    w.poll()
                with self.assertRaises(Pause):
                    w.start("second")
                self.assertEqual(read.call_count, 3)
            self.assertEqual(w.data["latest"], 10)
            self.assertIn("decreased", w.data["rejected"][0]["reason"])
            self.assertIsNone(guarded(w)["used_points"])

    def test_reset_jitter_cannot_extend_expired_baseline(self):
        w = Window(self.path, 15)
        with patch(
            "math_harness.meter.read_window",
            side_effect=[sample(20), sample(21, 4102444802)],
        ):
            w.start("first")
            w.last = -10
            with (
                patch("time.time", return_value=4102444800),
                self.assertRaisesRegex(Pause, "Expired"),
            ):
                w.poll()
        self.assertEqual(w.data["latest"], 20)

    def test_jitter_and_recheck_cannot_bypass_reserve(self):
        for readings in (
            [sample(34, 4102444801)],
            [sample(34, 4102444810)],
            [sample(19), sample(34)],
        ):
            w = Window(self.root / str(readings[0]["resetsAt"]), 15)
            with patch(
                "math_harness.meter.read_window", side_effect=[sample(20), *readings]
            ) as read:
                w.start("first")
                w.last = -10
                with self.assertRaises(Pause):
                    w.poll()
                self.assertEqual(read.call_count, 1 + len(readings))
                self.assertEqual(w.data["ceiling"], 35)

    def test_concurrent_launch_cannot_retry_past_headroom(self):
        w = Window(self.path, 15)
        with patch(
            "math_harness.meter.read_window",
            side_effect=[sample(20), sample(33, 4102444810), sample(21)],
        ) as read:
            w.start("first")
            with self.assertRaisesRegex(Pause, "reset timestamp"):
                w.start("second")
            self.assertEqual(read.call_count, 2)
            self.assertEqual(w.active, {"first"})

    def test_window_fails_closed(self):
        for bad in (
            sample(30, 4102444803),
            dict(sample(12), windowDurationMins=10080),
            sample(105),
            sample(12, 0),
            sample(float("nan")),
            None,
            OSError("offline"),
        ):
            w = Window(self.path, 15)
            with patch("math_harness.meter.read_window", side_effect=[sample(10), bad]):
                w.start("first")
                w.finish("first")
                with self.assertRaises(Pause):
                    w.start("second")

    def test_final_receipt_survives_lost_meter(self):
        def fake(message, contract, model, timeout, web, usage, monitor):
            usage.update(self.usage)
            return fixture.respond("screen", "scout")

        r = Run(
            Config(root=self.root, usage_cap=15, model=self.model), "run", fixture.TOPIC
        )
        with (
            patch(
                "math_harness.meter.read_window", side_effect=[sample(12), OSError()]
            ),
            patch("math_harness.director.agent", side_effect=fake),
            self.assertRaises(Pause),
        ):
            r.run()
        self.assertEqual(
            json.loads((r.dir / "screen.json").read_text())["expense"], 5592
        )
        self.assertEqual(json.loads((r.dir / "usage.json").read_text())["calls"], 1)

    def test_budgeted_full_run(self):
        r = Run(
            Config(root=self.root, usage_cap=15, model=self.model),
            "job",
            fixture.TOPIC,
            provider=fixture.respond,
        )
        with patch("math_harness.meter.read_window", return_value=sample(1)) as read:
            self.assertEqual(r.run(), "human_review")
            self.assertEqual(read.call_count, 2 * r.calls)
            self.assertEqual(r.calls, 12)
            self.assertEqual(
                json.loads((r.dir / "usage.json").read_text())["five_hour"]["baseline"],
                1,
            )

    def test_unmeterable_configs(self):
        for kw in [
            dict(usage_cap=1),
            dict(usage_cap=101),
            dict(usage_cap=15, demo=True),
            dict(usage_cap=15, routes={"worker": {"command": [sys.executable]}}),
        ]:
            with self.assertRaises(ValueError):
                Config(**kw)

    def test_guard_interrupts_running_process(self):
        def stop():
            raise Pause("stop worker")

        with (
            patch("math_harness.runtime.POLL_SECONDS", 0.05),
            self.assertRaisesRegex(Pause, "stop worker"),
        ):
            runtime.process(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                self.root,
                2,
                monitor=stop,
            )

    def test_window_absolute_limit(self):
        w = Window(self.path, 15)
        with (
            patch("math_harness.meter.read_window", return_value=sample(99)),
            self.assertRaises(Pause),
        ):
            w.start("screen")
        self.assertEqual(w.data["ceiling"], 100)

    def test_minimal_worker(self):
        def fake(cmd, root, timeout, stdin, monitor=None):
            for opt in (
                "memories",
                "skills.include_instructions=false",
                "plugins",
                "project_doc_max_bytes=0",
                "image_generation",
                "multi_agent_v2",
                "--search",
            ):
                self.assertIn(opt, cmd)
            (root / "reply.json").write_text("{}")
            return 0, "", ""

        with patch("math_harness.runtime.process", side_effect=fake):
            runtime.agent("prompt", {}, dict(model=self.model), 10, True, {})
