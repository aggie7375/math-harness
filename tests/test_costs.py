"""API price accounting tests, using local event and ledger fixtures only."""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import harness
from math_harness import costs, fixture, runtime
from math_harness.director import Config, Run, new_budget
from math_harness.learning import analytics

ASTRA = "gpt-6.3-astra"
TOKENS = dict(
    input_tokens=1000,
    cached_input_tokens=400,
    output_tokens=100,
    reasoning_output_tokens=50,
)
TURN = dict(type="turn.completed", usage=TOKENS)


def event(kind, key, action="search"):
    return dict(
        type="item." + kind,
        item=dict(
            type="web_search",
            id=key,
            call_id="call-" + key,
            action=dict(type=action, queries=["first", "second"]),
        ),
    )


def stream(*packets):
    return "\n".join(map(json.dumps, packets))


class CostTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.cfg = Config(root=self.root, model=ASTRA)
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def test_observed_search_ids_and_cumulative_tokens(self):
        packet = event("completed", "1")
        stdout = stream(
            event("started", "1"),
            event("updated", "1"),
            packet,
            packet,
            dict(type="turn.completed", usage=dict(input_tokens=100, output_tokens=10)),
            event("completed", "2", "open_page"),
            event("completed", "3", "find_in_page"),
            TURN,
        )
        usage = costs.codex_usage(stdout, True)
        self.assertEqual(usage["web_search_calls"], 3)
        self.assertNotIn("second", json.dumps(usage))
        c = costs.estimate(ASTRA, usage, web=True)
        self.assertEqual(c["token_usd"], 0.00896)
        self.assertEqual(c["web_search_usd"], 0.03)
        self.assertEqual(c["total_usd"], 0.03896)

    def test_astra_reference_and_model_rates(self):
        previous = dict(
            input_tokens=575427, cached_input_tokens=444032, output_tokens=12662
        )
        self.assertEqual(
            costs.estimate(ASTRA, previous, web=False)["total_usd"], 1.7352528
        )
        sol = costs.estimate("gpt-6.2-sol", TOKENS, web=False)
        self.assertEqual(sol["total_usd"], 0.00224)
        for ttl, amount in (("30m", 0.00916), ("12h", 0.01016)):
            usage = dict(TOKENS, cache_write_input_tokens=100, cache_write_ttl=ttl)
            self.assertEqual(
                costs.estimate(ASTRA, usage, web=False)["total_usd"], amount
            )
        self.assertIsNone(
            costs.estimate(
                ASTRA, dict(TOKENS, cache_write_input_tokens=100), web=False
            )["total_usd"]
        )

    def test_unknown_costs_keep_known_components(self):
        c = costs.estimate("other", dict(TOKENS, web_search_calls=2), web=True)
        self.assertEqual(c["known_usd"], 0.02)
        self.assertIsNone(c["total_usd"])
        self.assertIsNone(costs.estimate(ASTRA, TOKENS, web=True)["total_usd"])
        c = costs.estimate(ASTRA, dict(TOKENS, web_search_calls=-2), web=True)
        self.assertIsNone(c["web_search_usd"])
        self.assertEqual(c["known_usd"], 0.00896)
        self.assertIsNone(
            costs.estimate(ASTRA, dict(TOKENS, cached_input_tokens=1500), web=False)[
                "total_usd"
            ]
        )
        for stdout in (stream(event("started", "a"), TURN), "garbage\n" + stream(TURN)):
            c = costs.estimate(ASTRA, costs.codex_usage(stdout, True), web=True)
            self.assertIsNone(c["total_usd"])

    def test_timeout_preserves_search_fees(self):
        exc = subprocess.TimeoutExpired("codex", 1)
        exc.partial_stdout = stream(event("completed", "a"))
        usage = {}
        with (
            patch("math_harness.runtime.process", side_effect=exc),
            self.assertRaises(subprocess.TimeoutExpired),
        ):
            runtime.agent("x", {}, {"model": ASTRA}, 5, True, usage)
        self.assertEqual(usage["web_search_calls"], 1)
        self.assertTrue(usage["partial_stream"])

    def test_failed_process_ledger(self):
        run = Run(self.cfg, "failure", "graphs")
        output = stream(event("completed", "a"), event("started", "b"))
        with (
            patch("math_harness.runtime.process", return_value=(1, output, "failed")),
            self.assertRaises(runtime.Pause),
        ):
            run.run()
        saved = json.loads((run.dir / "usage.json").read_text())
        self.assertEqual(saved["api_cost"]["known_usd"], 0.01)
        self.assertIsNone(saved["api_cost"]["total_usd"])
        self.assertEqual(saved["tokens_charged"], self.cfg.reserve)
        self.assertIn("incomplete", (run.dir / "costs.md").read_text())

    def test_campaign_reporting_and_historical_snapshots(self):
        b = new_budget(self.cfg, "batch")
        for name in ("first", "second"):
            t = b.begin(name, "screen", "scout", ASTRA, "test", 8000)
            b.end(t, time.monotonic(), dict(TOKENS, web_search_calls=1), web=True)
        with patch.dict(costs.PRICES, {}, clear=True):
            report = b.store.report("batch")
            stats = analytics(b.store)["api_costs"]
        self.assertEqual(report["api_cost"]["total_usd"], 0.03792)
        self.assertEqual(stats["investigations"]["first"]["total_usd"], 0.01896)
        self.assertEqual(stats["campaigns"]["batch"], stats["total"])
        self.assertEqual(stats["models"][ASTRA]["known_web_search_calls"], 2)
        self.assertEqual(stats["roles"]["scout"]["launches"], 2)

    def test_legacy_search_counts_remain_unknown(self):
        b = new_budget(self.cfg, "old")
        with b.store.db() as db:
            db.execute("DROP TABLE api_costs")
            db.execute(
                "INSERT INTO calls(campaign,job,model,input,cached,output,charged,state) VALUES(?,?,?,?,?,?,?,?)",
                ("old", "old", ASTRA, 1000, 400, 100, 150, "measured"),
            )
        report = runtime.Store(self.cfg.home).report("old")
        self.assertIsNone(report["api_cost"]["total_usd"])
        self.assertEqual(report["api_cost"]["known_usd"], 0.00896)
        self.assertTrue(report["records"][0]["api_cost"]["legacy"])
        self.assertIn("fees are unknown", costs.markdown(report["records"], "Old"))

    def test_child_investigation_report_excludes_siblings(self):
        budget = new_budget(self.cfg, "queue")
        for job, searches in (("queue", 2), ("queue-2", 1)):
            t = budget.begin(job, "screen", "scout", ASTRA, "test", 8000)
            budget.end(
                t, time.monotonic(), dict(TOKENS, web_search_calls=searches), web=True
            )
        child = self.cfg.home / "queue-2"
        child.mkdir()
        (child / "run.json").write_text(json.dumps(dict(campaign="queue")))
        (self.cfg.home / "queue.campaign.json").write_text("{}")
        for name, expected in (("queue", "$0.04792"), ("queue-2", "$0.01896")):
            buf = io.StringIO()
            with (
                patch.object(
                    sys,
                    "argv",
                    ["harness.py", "--root", str(self.root), "--costs", name],
                ),
                contextlib.redirect_stdout(buf),
            ):
                harness.main()
            self.assertIn(expected, buf.getvalue())
            self.assertEqual("$0.02896" in buf.getvalue(), name == "queue")

    def test_reported_model_beats_configured_price(self):
        usage = costs.codex_usage(
            stream(
                dict(type="turn.completed", usage=dict(TOKENS, model="gpt-6.2-sol"))
            ),
            True,
        )
        price = costs.estimate(ASTRA, usage, web=True)
        self.assertEqual(price["total_usd"], 0.00224)
        self.assertEqual(price["model"], "gpt-6.2-sol")

    def test_price_cli_and_resume(self):
        def fake(cmd, root, timeout, stdin, monitor=None):
            (root / "reply.json").write_text(
                json.dumps(dict(fixture.respond("screen", "scout"), decision="skip"))
            )
            return 0, stream(event("completed", "s"), TURN), ""

        with patch("math_harness.runtime.process", side_effect=fake) as runner:
            for _ in range(2):
                job = Run(self.cfg, "reused", "graphs")
                self.assertEqual(job.run(), "skipped")
            runner.assert_called_once()
        data = json.loads((job.dir / "usage.json").read_text())
        price = data["records"][0]["api_cost"]
        self.assertEqual(data["investigation_api_cost"]["total_usd"], 0.01896)
        self.assertEqual(data["fresh_calls"], 0)
        self.assertEqual(
            price, json.loads((job.dir / "screen.json").read_text())["api_cost"]
        )
        buf = io.StringIO()
        with (
            patch.object(
                sys,
                "argv",
                ["harness.py", "--root", str(self.root), "--costs", "reused"],
            ),
            contextlib.redirect_stdout(buf),
        ):
            harness.main()
        self.assertIn("$0.01896", buf.getvalue())
        self.assertIn("$0.01", buf.getvalue())
        self.assertIn("screen", buf.getvalue())

    def test_adapter_search_count(self):
        data = dict(result={}, usage=dict(TOKENS, web_search_calls=7))
        usage = {}
        with patch("math_harness.runtime.process", return_value=(0, json.dumps(data), "")):
            runtime.agent(
                "x", {}, dict(model=ASTRA, command=["/example"]), 10, True, usage
            )
        self.assertEqual(costs.estimate(ASTRA, usage, web=True)["total_usd"], 0.07896)

    def test_simulated_and_empty_runs(self):
        run = Run(
            Config(root=self.root, demo=True, cap=18, model=ASTRA),
            "demo",
            fixture.TOPIC,
        )
        run.run()
        report = run.store.report("demo")
        self.assertEqual(report["api_cost"]["total_usd"], 0)
        self.assertEqual(run.store.report("zero")["api_cost"]["total_usd"], 0)
