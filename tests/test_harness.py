"""Local regression tests. No network or paid APIs."""

import contextlib
import io
import json
import os
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import replay
from harness import campaign, shortlist
from math_harness import fixture, formal, lab, runtime, supervision
from math_harness.director import Config, Run, new_budget
from math_harness.learning import analytics, policy
from math_harness.roles import validate
from math_harness.runtime import Pause, Store, digest, lock
from tests.mock_dispatch import dispatch


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.cfg = Config(root=self.root, cap=18, tokens=150000)

    def job(self, name="job", changes=None, custom=None, **opts):
        def worker(step, role):
            if custom:
                result = custom(step, role)
                if result is not None:
                    return result
            data = fixture.respond(step, role)
            data.update((changes or {}).get(step, {}))
            return data

        return Run(replace(self.cfg, **opts), name, fixture.TOPIC, provider=worker)

    def test_four_strategy_dispatch(self):
        """A barrier will time out if the four approaches run sequentially."""
        gate = threading.Barrier(4, timeout=5)

        def reply(step, role):
            if role == "worker":
                gate.wait()
                return fixture.worker("stalled")

        r = self.job(custom=reply, workers=4, strategies=4, search=4)
        self.assertEqual(r.run(), "partial")
        self.assertEqual(
            {a["route"] for a in r.records.values() if a["role"] == "worker"},
            {"direct", "counter", "algebra", "experiment"},
        )
        self.assertEqual(len(r.tree.schedule), 1)

    def test_return_to_parent_after_failure(self):
        def reply(step, role):
            if step == "branch0L0-1":
                return fixture.worker("stalled", "Factorization route abandoned.")
            if step == "branch0-2":
                return fixture.worker("candidate", "Direct witness at n=40.")

        r = self.job(custom=reply, strategies=1, workers=1)
        self.assertEqual(r.run(), "human_review")
        self.assertEqual(r.tree.nodes["branch0L1"]["status"], "pruned")
        self.assertEqual(r.tree.schedule, [["branch0"], ["branch0L0"], ["branch0"]])
        self.assertIn(
            "Factorization route abandoned.",
            (r.dir / "branch0-2.prompt.txt").read_text(),
        )

    def test_priority_allocates_last_solver_slot(self):
        def reply(step, role):
            if role == "worker" and step.endswith("-1"):
                return dict(
                    fixture.worker("partial"),
                    difficulty="hard" if step == "branch0-1" else "easy",
                )
            if role == "worker":
                return fixture.worker("stalled")

        r = self.job(custom=reply, search=3)
        r.run()
        self.assertEqual(r.tree.schedule, [["branch0", "branch1"], ["branch1"]])
        self.assertEqual(r.tree.total, 3)

    def test_memory_in_next_investigation(self):
        first = self.job(
            "one", changes={"screen": {"statement": "Primality of Euler polynomials"}}
        )
        dispatch(first)
        second = self.job(
            "two",
            changes={
                "screen": {
                    "identity": "another#statement",
                    "statement": "Factors of Euler polynomials",
                }
            },
        )
        second.run()
        self.assertTrue(any(item["job"] == "one" for item in second.plan["memory"]))
        self.assertIn('"job":"one"', (second.dir / "branch0-1.prompt.txt").read_text())

    def test_calibration_changes_next_investigation(self):
        def reply(step, role):
            prompt = (self.cfg.home / "heldout" / (step + ".prompt.txt")).read_text()
            correct = "negate the weakest" in prompt
            return dict(
                decision="answer", answer="8" if correct else "3", method="fixture"
            )

        suite = dict(
            policies=["direct/forward", "counter/reverse"],
            tasks=[dict(question=f"test {i}", answer="8") for i in range(3)],
        )
        self.job("heldout", custom=reply, area="graph").run(suite)
        research = self.job("new", area="graph")
        research.run()
        self.assertEqual(research.records["branch0-1"]["route"], "counter")
        self.assertIn(
            "negate the weakest", (research.dir / "branch0-1.prompt.txt").read_text()
        )

    def test_early_veto_and_repair(self):
        r = self.job()
        self.assertEqual(r.run(), "human_review")
        self.assertEqual(r.calls, 12)
        self.assertNotIn("check-0", r.records)
        for step in ("referee-1", "check-1", "refresh", "root"):
            self.assertIn(
                digest(runtime.encode(r.records["repair-0"]["output"])),
                (r.dir / (step + ".prompt.txt")).read_text(),
            )
        self.assertNotIn("objections", (r.dir / "check-1.prompt.txt").read_text())
        self.assertFalse(json.loads((r.dir / "status.json").read_text())["published"])
        self.assertTrue(r.store.inbox("job", "director"))

    def test_gate(self):
        for decision in ("prior", "uncertain", "duplicate"):
            r = self.job(
                decision,
                changes={
                    "before": {"decision": decision},
                    "screen": {"identity": decision},
                },
            )
            self.assertEqual(r.run(), decision)
            self.assertEqual(r.calls, 2)

    def test_prior_log_required(self):
        with self.assertRaises(ValueError):
            self.job(changes={"before": {"search_log": "no links"}}).run()

    def test_late_prior(self):
        r = self.job(changes={"refresh": {"decision": "prior"}})
        self.assertEqual(r.run(), "prior")
        self.assertNotIn("root", r.records)

    def test_cache_skips_real_experiments(self):
        self.job().run()
        with patch(
            "math_harness.search.experiment",
            side_effect=AssertionError("repeated computation"),
        ):
            r = self.job()
            r.run()
            self.assertEqual(r.calls, 0)

    def test_frozen_synthesis_decision(self):
        def f(step, role):
            if role == "worker":
                return fixture.worker("candidate", step)

        r = self.job(custom=f, cap=8, changes={"referee-0": {"decision": "pass"}})
        self.assertEqual(r.run(), "human_review")
        self.assertNotIn("synthesis", r.records)
        later = self.job(custom=f, cap=16, changes={"referee-0": {"decision": "pass"}})
        later.run()
        self.assertEqual(later.calls, 0)

    def test_custom_adapter(self):
        import sys

        stub = self.root / "adapter.py"
        stub.write_text(
            'import sys,json; p=json.load(sys.stdin); print(json.dumps(dict(result=p["model"],usage={"input_tokens":1,"output_tokens":2})))'
        )
        usage = {}
        result = runtime.agent(
            "abc",
            {},
            dict(model="second", command=[sys.executable, str(stub)]),
            6,
            False,
            usage,
        )
        self.assertEqual(result, "second")
        self.assertEqual(usage["input_tokens"], 1)

    def test_budget_includes_failed_attempts(self):
        def broken(step, role):
            raise RuntimeError("process failure")

        r = self.job(custom=broken)
        with self.assertRaises(RuntimeError):
            r.run()
        self.assertEqual(r.store.report("job")["calls"], 1)

    def test_cached_inputs_explicit(self):
        r = self.job()
        r.run()
        with self.assertRaises(ValueError):
            self.job(area="different").run()

    def test_checker_veto(self):
        r = self.job(
            changes={"referee-0": {"decision": "pass"}, "check-0": {"decision": "gap"}},
            repairs=0,
        )
        self.assertEqual(r.run(), "blocked")

    def test_hold(self):
        self.assertEqual(self.job(changes={"root": {"decision": "hold"}}).run(), "hold")

    def test_duplicate_stops_before_paid_audit(self):
        r = self.job()
        with (
            lock(r.cfg.home / (digest("training#euler") + ".lock")),
            self.assertRaises(Pause),
        ):
            r.run()
        self.assertEqual(self.job().run(), "human_review")
        other = self.job("other")
        self.assertEqual(other.run(), "duplicate")
        self.assertEqual(other.calls, 1)

    def test_budget_resume_cache_tamper(self):
        with self.assertRaises(Pause):
            self.job(cap=3).run()
        with self.assertRaises(Pause):
            self.job(cap=3).run()
        r = self.job()
        r.run()
        self.assertEqual(r.calls, 10)
        finished = self.job()
        finished.run()
        self.assertEqual(finished.calls, 0)
        path = r.dir / "repair-0.json"
        packet = json.loads(path.read_text())
        packet["output"]["proof"] = "altered"
        path.write_text(json.dumps(packet))
        with self.assertRaises(ValueError):
            self.job().run()

    def test_stale(self):
        self.job().run()
        with (
            patch("math_harness.runtime.time.time", return_value=10**11),
            self.assertRaises(Pause),
        ):
            self.job().run()

    def test_concurrent_claims_and_token_guard(self):
        b = new_budget(replace(self.cfg, tokens=10000), "low")
        b.begin("A", "x", "worker", "m", "test", 8000)
        with self.assertRaises(Pause):
            b.begin("B", "y", "worker", "m", "test", 8000)

    def test_cli_meter_and_tools(self):
        def fake(cmd, root, timeout, stdin, monitor=None):
            self.assertIn("read-only", cmd)
            self.assertIn("multi_agent", cmd)
            self.assertNotIn("--search", cmd)
            self.assertEqual(stdin, "example")
            (root / "reply.json").write_text('{"ok":true}')
            return (
                0,
                '{"type":"turn.completed","usage":{"input_tokens":321,"output_tokens":123,"cached_input_tokens":120}}',
                "",
            )

        usage = {}
        with (
            patch("math_harness.runtime.process", side_effect=fake),
            patch("math_harness.meter.default_model", return_value="gpt-6.3-astra"),
        ):
            self.assertTrue(runtime.agent("example", {}, {}, 10, False, usage)["ok"])
            self.assertTrue(usage["inferred_model"])
            self.assertEqual(usage["input_tokens"], 321)

    def test_missing_usage_pauses(self):
        with patch(
            "math_harness.director.agent",
            return_value=fixture.respond("screen", "scout"),
        ):
            r = Run(self.cfg, "missing", fixture.TOPIC)
            with self.assertRaises(Pause):
                r.run()
        self.assertEqual(r.store.report("missing")["tokens_charged"], self.cfg.reserve)

    def test_cycle_rejected(self):
        with self.assertRaises(ValueError):
            validate(
                "worker",
                fixture.worker("delegate", lemmas=[dict(task="bad", needs=[0])]),
            )

    def test_parallel_blind_and_synthesis(self):
        gate = threading.Barrier(2, timeout=5)

        def f(step, role):
            if role == "worker":
                gate.wait()
                return fixture.worker("candidate", step)

        r = self.job(custom=f, blind=True, changes={"referee-0": {"decision": "pass"}})
        r.run()
        self.assertIn("synthesis", r.records)
        self.assertNotIn("attack_brief", (r.dir / "blind-1.prompt.txt").read_text())

    def test_decomposition_recursive(self):
        def f(step, role):
            if step == "branch0L0-1":
                return fixture.worker(
                    "delegate", lemmas=[dict(task="Expansion law", needs=[])]
                )
            if step == "branch0L0L0-1":
                return fixture.worker("candidate", "distributivity")

        r = self.job(custom=f, strategies=1, search=6)
        r.run()
        self.assertIn("branch0L0L0-1", r.records)
        self.assertIn("n²+n = n(n+1)", (r.dir / "branch0L1-1.prompt.txt").read_text())
        self.assertEqual(r.tree.nodes["branch0"]["status"], "candidate")

    def test_dependency_failure(self):
        def f(step, role):
            if step == "branch0L0-1":
                return fixture.worker("stalled")

        r = self.job(custom=f, strategies=1)
        r.run()
        self.assertNotIn("branch0L1-1", r.records)

    def test_stalls_terminate(self):
        def f(step, role):
            if role == "worker":
                return fixture.worker("partial")

        r = self.job(custom=f, strategies=1)
        self.assertEqual(r.run(), "partial")
        self.assertEqual(r.calls, 4)

    def test_no_duplicate_experiment(self):
        def f(step, role):
            if role == "worker":
                return fixture.worker(
                    "experiment", recipe="composite", args="[[41,1,1],0,45]"
                )

        r = self.job(custom=f)
        r.run()
        self.assertEqual(len(r.tree.experiments), 1)
        self.assertNotIn("referee-0", r.records)

    def test_bound_context(self):
        with self.assertRaises(Pause):
            self.job(context=100).run()
        self.assertEqual(Store(self.cfg.home).report("job")["calls"], 0)

    def test_memory_retrieval_integrity(self):
        store = Store(self.cfg.home)
        store.remember(
            "a", "subtree polynomials", [("lemma", "∀ n ≥ 1, n + 0 = n", "x")]
        )
        self.assertEqual(store.recall("subtree")[0]["body"], "∀ n ≥ 1, n + 0 = n")
        self.assertEqual(store.recall("subtree", "a"), [])
        self.assertEqual(store.recall("subtree", limit=5), [])

    def test_learning_holdout_and_cache(self):
        def f(step, role):
            prompt = (self.cfg.home / "calibrate" / (step + ".prompt.txt")).read_text()
            return dict(
                decision="answer",
                answer="5" if "negate the weakest" in prompt else "7",
                method="fixture",
            )

        suite = dict(
            policies=["direct/forward", "counter/reverse"],
            tasks=[dict(question="fixture" + str(x), answer="5") for x in range(3)],
        )
        r = self.job("calibrate", custom=f)
        r.run(suite)
        self.assertEqual(policy(r.store, "general", 2)[0], ("counter", "reverse"))
        self.assertEqual(policy(r.store, "other", 2)[0], ("direct", "forward"))
        self.assertEqual(len(analytics(r.store)["held_out"]), 2)

    def test_queue_shares_cap_and_stops(self):
        result = campaign(
            replace(self.cfg, cap=13),
            "queue",
            ["a", "b", "a"],
            wait=0,
            provider=fixture.respond,
        )
        self.assertLessEqual(Store(self.cfg.home).report("queue")["calls"], 13)
        self.assertEqual(len(result), 1)

    def test_continuous_stop(self):
        self.cfg.home.mkdir(parents=True)
        (self.cfg.home / "loop.stop").touch()
        self.assertEqual(
            campaign(
                self.cfg, "loop", ["a"], continuous=True, provider=fixture.respond
            ),
            [],
        )

    def test_replay(self):
        result = replay.checks()
        self.assertEqual(len(result["screening"]["newly_excluded"]), 8)
        ids = [r["number"] for i in range(13) for r in shortlist(i)["rows"]]
        self.assertEqual(len(set(ids)), 173)
        self.assertNotIn("1155", ids)

    def test_fixed_recipes(self):
        self.assertEqual(lab.experiment("composite", [[41, 1, 1], 0, 50])["x"], 40)
        with self.assertRaises(ValueError):
            lab.experiment("pari", "1+1")
        with self.assertRaises(ValueError):
            lab.experiment("shell", [])
        available = lab.available()
        if "poly_factor" in available:
            self.assertIn("x - 1", lab.experiment("poly_factor", [-1, 0, 1]))
        if "smt" in available:
            self.assertIn("3", lab.experiment("smt", [[0, 0, 1], 0, 5, 9]))
        if "sat" in available:
            self.assertEqual(lab.experiment("sat", [[1], [-1]]), "unsat")
        if "graph" in available:
            self.assertEqual(
                lab.experiment("graph", [3, [[0, 1], [0, 2], [1, 2]]])["triangles"], 1
            )

    def test_lean_guards(self):
        for body in (
            "sorry",
            "native_decide",
            "run_tac hello",
            "axiom cheating : True",
        ):
            with self.assertRaises(ValueError):
                formal.source("False", body)
        with self.assertRaises(ValueError):
            formal.audit("'HarnessResult' depends on axioms: [sorryAx]")

    @unittest.skipUnless(os.getenv("LEAN_BIN"), "Set LEAN_BIN for compiler test")
    def test_real_lean(self):
        r = self.job(lean=True)
        self.assertEqual(dispatch(r), "human_review")
        self.assertIn("lean-1", r.records)
        self.assertEqual(r.formal_receipt["steps"]["independent"]["exit"], 0)
        self.assertEqual(r.formal_receipt["axioms"], [])
        bundle = self.root / "bundle"
        supervision.inspect_job(r.dir, export=bundle)
        verification = json.loads((bundle / "verification.json").read_text())
        self.assertEqual(verification["theorem"], "HarnessResult")
        self.assertEqual(verification["receipt"], r.formal_receipt)
        self.assertEqual(
            digest((bundle / "publication/Candidate.lean").read_text()),
            r.formal_receipt["source_sha256"],
        )
        from math_harness import modular

        importer = self.job("importer", lean_modules=True, lean_use=[r.name])
        importer.lean = r.lean
        prior = modular.dependencies(importer)
        self.assertEqual(prior["programs"][0]["proof"]["body"], fixture.GOOD)
        (r.dir / "formal-1/replay.log").write_text("changed")
        with self.assertRaisesRegex(ValueError, "replay"):
            supervision.inspect_job(r.dir)

    def test_formal_upgrade_reuses_math(self):
        class FakeLean:
            def __init__(self, *args):
                self.version, self.lib = "fake", "Std"

            def verify(self, *args):
                return {"readback": "demo"}

        self.job().run()
        with patch("math_harness.director.Lean", FakeLean):
            r = self.job(lean=True)
            r.run()
            self.assertEqual(r.calls, 2)
            self.assertEqual(r.cache_hits, 12)

    def test_semantic_mismatch(self):
        class FakeLean:
            def __init__(self, *args):
                self.version, self.lib = "fake", "Std"

            def verify(self, *args):
                return {"readback": "True"}

        with patch("math_harness.director.Lean", FakeLean):
            r = self.job(lean=True, changes={"equivalence": {"decision": "mismatch"}})
            self.assertEqual(r.run(), "lean_mismatch")


if __name__ == "__main__":
    unittest.main()
