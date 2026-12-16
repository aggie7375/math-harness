"""End-to-end recovery fixtures use isolated ledgers and offline adapters."""

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import harness
from math_harness import discovery, dispatch, fixture, prompts, scheduling, scouting
from math_harness.director import Config, Run
from math_harness.runtime import Pause
from tests import test_coordination as cases
from tests.test_discovery import assessment, lead
from tests.test_profiles import answer, candidate, scout
from tests.test_scheduling import request


class Recovery(unittest.TestCase):
    def setUp(self):
        c = self.c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)

    def test_shared_obstacle_one_distinct_probe(self):
        c = self.c
        c.responses.update(
            {
                "branch0-1": dict(answer(), proof="Reduce by symmetry."),
                "branch1-1": dict(answer(), proof="Try substitution."),
            }
        )
        run = c.run_case(search=5)
        self.assertEqual(run.tree.total, 3)
        self.assertEqual(c.inputs("branch0-2")["recovery"]["obstacle"], "factorization")
        self.assertEqual(
            cases.load(c.folder / "status.json")["recoveries"][-1]["reason"],
            "shared obstacle",
        )
        self.assertEqual(c.run_case(search=5).calls, 0)

    def test_advisory_and_retraction(self):
        c = self.c
        c.responses["branch0-1"] = cases.advance(
            "x=7", method_check="A bijection pairs the summands."
        )
        c.responses["branch1-1"] = cases.advance(
            "x=8", method_check="I withdraw this claim."
        )
        r = c.run_case(search=2)
        self.assertEqual(
            r.tree.nodes["branch0"]["history"][0]["advisories"], ["strategy_drift"]
        )
        self.assertNotIn("branch0-1", r.tree.register.quarantine)
        self.assertIn("branch1-1", r.tree.register.quarantine)

    def test_bad_dependency_retains_raw_packet(self):
        c = self.c
        c.responses["branch0-1"] = dict(
            answer("delegate", label="pending"), lemmas=[dict(task="x", needs=[0])]
        )
        r = c.run_case(search=2, strategies=1)
        packet = r.records["branch0-1"]
        self.assertEqual(packet["original_worker"]["decision"], "delegate")
        self.assertEqual(packet["output"]["decision"], "partial")
        self.assertEqual(r.tree.total, 2)
        self.assertFalse(r.tree.nodes["branch0"]["children"])
        self.assertEqual(c.run_case(search=2, strategies=1).calls, 0)

    def test_admission_tries_affordable_sibling(self):
        t = self.c.run_case(search=2).tree
        t.limit = 3
        for node in t.nodes.values():
            node["status"] = "ready"
        cheap = t.worker_route(t.nodes["branch1"])
        with (
            patch.object(
                t.r, "affordable", side_effect=lambda routes: int(routes[0] == cheap)
            ),
            patch.object(t.r.budget, "slots", return_value=1),
        ):
            self.assertEqual(scheduling.batch(t)[0]["id"], "branch1")

    def test_productive_route_can_use_remaining_attempt(self):
        c = self.c
        c.responses = {
            f"branch0-{i}": cases.advance(f"x < {10 - i}", reduction=f"x < {10 - i}")
            for i in range(1, 6)
        }
        run = c.run_case(strategies=1, search=5)
        self.assertEqual(run.tree.total, 5)
        self.assertEqual(len(run.tree.register.entries), 5)

    def test_failed_test_is_context_only(self):
        c = self.c
        c.target["statement"] = "Find polynomial roots modulo a prime"
        c.responses["branch0-1"] = request("modular_roots", "[[1,0,1],3]")
        with patch(
            "math_harness.search.experiment", side_effect=ValueError("unavailable")
        ):
            tree = c.run_case(strategies=1, search=2).tree
        context = c.inputs("branch0-2")
        self.assertEqual(context["recovery"]["reason"], "experiment failed")
        self.assertEqual(context["experiments"][0]["error"], "unavailable")
        self.assertFalse(tree.register.entries)

    def test_partial_envelope(self):
        data = dict(scout(lead()), exclusions=[{}, dict(identity="b", reason="prior")])
        audit = scouting.inspect(data)
        self.assertEqual(audit["accepted"]["candidates"], [lead()])
        self.assertEqual(audit["accepted"]["exclusions"], data["exclusions"][1:])
        self.assertTrue(audit["errors"])

    def test_history_cooldown_respects_explicit_and_prior(self):
        first = Run(Config(root=self.c.root, profile="economy"), "first", "public")
        for key, state in (
            ("old", "partial"),
            ("explicit", "partial"),
            ("prior", "prior"),
        ):
            discovery.remember(first, lead(key), state)
        other = Run(
            Config(root=self.c.root, profile="economy", exclude_ids=["explicit"]),
            "next",
            "public",
        )
        self.assertIn("old", discovery.history(other))
        with patch(
            "math_harness.discovery.time.time", return_value=time.time() + 15000
        ):
            self.assertEqual(
                discovery.history(other), {"prior": "prior", "explicit": "explicit"}
            )

    def test_reassess_borderline_with_fresh_partial(self):
        run = Run(Config(root=self.c.root, profile="economy"), "near", "public")
        run.cfg.automatic = True
        data = scout(dict(candidate("near", 36), tractability="Check endpoints"))
        hit = dict(
            score=8,
            title="Finite range",
            url="https://example.org/finite",
            date="",
            sources=[],
            scope_hint="limited",
            excerpt="n through 8",
        )
        with (
            patch(
                "math_harness.novelty.screen",
                return_value=dict(
                    spec=dict(queries=[]),
                    hits=[hit],
                    gaps=[],
                    queries={},
                    decision="review",
                ),
            ),
            patch.object(
                run, "ask", return_value=dict(assessments=[assessment(0)])
            ) as ask,
        ):
            result = discovery.assess_batch(run, data, {})
        self.assertEqual(result["candidates"][0]["ratings"], assessment(0)["ratings"])
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(
            ask.call_args.kwargs["leads"][0]["abstracts"][0]["excerpt"], hit["excerpt"]
        )

    def test_safe_worker_defaults(self):
        text = fixture.worker("candidate", "definitive argument")
        incomplete = {
            k: v
            for k, v in text.items()
            if k not in ("arguments", "lemmas", "experiment")
        }
        self.assertEqual(dispatch.normalize_worker(incomplete), text)
        self.assertNotIn("proof", dispatch.normalize_worker(dict(decision="candidate")))

    def test_prompt_overflow_keeps_proof(self):
        r = self.c.run_case(search=2)
        data = dict(
            target=r.selected, draft={"proof": "x" * 500}, avoid=["a" * 500] * 12
        )
        r.cfg.context = 4000
        req = prompts.prepare(r, "check-overflow", "check", None, data)
        self.assertEqual(req.inputs["draft"], data["draft"])
        self.assertLessEqual(len(req.message), 4000)
        data["draft"]["proof"] = "x" * 5000
        with self.assertRaises(Pause):
            prompts.prepare(r, "check-overflow", "check", None, data)


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "live" / "sample"
        self.calls = []
        self.stop = ""
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        for mock in (
            contextlib.redirect_stdout(io.StringIO()),
            patch("math_harness.novelty.search", return_value=[]),
            patch("math_harness.director.agent", side_effect=self.agent),
        ):
            self.stack.enter_context(mock)

    def agent(self, message, contract, route, timeout, web, usage, monitor):
        role = message.split("Your assigned role is ")[1].split(".")[0]
        data = json.loads(message.split("Input data\n")[-1])
        self.calls.append(role)
        usage.update(input_tokens=300, output_tokens=120, web_search_calls=int(web))
        if role == "worker":
            if (
                self.stop == "reject"
                and len(self.calls) > 3
                or self.stop == "extend"
                and "disprove" in data["approach"]
            ):
                return fixture.worker("partial")
            return fixture.worker(
                "candidate",
                "At n=40 both factors are 41."
                if not data.get("recovery")
                else "At n=41 the value is divisible by 41.",
            )
        if role == "priority":
            if self.stop == ("final" if "draft_sha256" in data else "intake"):
                return dict(
                    fixture.respond(role, role),
                    decision="uncertain",
                    closest="Access gap",
                )
            if "prior_evidence" in data:
                return dict(
                    fixture.respond(role, role),
                    assessment=dict(
                        covered="none",
                        remaining="All cases",
                        coverage="none",
                        conflicts="none",
                        additional=[],
                        comparisons=[
                            dict(
                                id=r["id"],
                                effect="unrelated",
                                implication="Original text only poses this question.",
                            )
                            for r in data["prior_evidence"]["results"]
                        ],
                    ),
                )
        if (
            role == "referee"
            and self.stop in ("reject", "extend", "pivot")
            and self.calls.count("referee") == 1
        ):
            return fixture.respond("referee-0", role)
        if role == "formal" and self.stop == "lean":
            return fixture.respond("lean-0", role)
        return fixture.respond(role, role)

    def launch(self, **kwargs):
        cfg = Config(
            root=self.root,
            search=2,
            model="gpt-6.3-astra",
            workers=kwargs.pop("workers", 1),
            repairs=0,
            **kwargs,
        )
        harness.campaign(cfg, "sample", ["public graphs"])
        self.stop = ""
        self.calls.clear()

    def extend(self, *extra):
        args = [
            "harness.py",
            "--live",
            "--continue",
            "sample",
            "--root",
            str(self.root),
            "--search",
            "6",
            "--cap",
            "28",
            *extra,
        ]
        with patch.object(sys, "argv", args):
            harness.main()

    def status(self):
        return cases.load(self.folder / "status.json")["status"]

    def retry_literature(self, stage):
        self.stop = stage
        self.launch()
        self.assertEqual(self.status(), "uncertain")
        with self.assertRaises(ValueError):
            self.extend("--renew-clearance")
        self.assertFalse(self.calls)
        args = [
            "--renew-clearance",
            "--review-source",
            "https://example.org/new-edition",
        ]
        self.extend(*args)
        self.assertEqual(self.status(), "human_review")
        self.assertNotIn("scout", self.calls)
        if stage == "final":
            self.assertEqual(self.calls, ["priority", "integrate"])
            self.assertIn(
                "refresh", cases.load(self.folder / "status.json")["evidence"]
            )
        self.calls.clear()
        self.extend(*args)
        self.assertFalse(self.calls)

    def test_uncertain_intake(self):
        self.retry_literature("intake")

    def test_uncertain_refresh(self):
        self.retry_literature("final")

    def test_survivor_after_rejection(self):
        self.stop = "reject"
        self.launch()
        self.assertEqual(self.status(), "partial")
        self.assertNotIn("refresh", cases.load(self.folder / "status.json")["evidence"])

    def test_new_draft_gets_its_own_approvals(self):
        self.stop = "pivot"
        self.launch()
        self.assertEqual(self.status(), "human_review")
        evidence = cases.load(self.folder / "status.json")["evidence"]
        self.assertTrue(
            {"referee-0", "referee-1", "check-1", "refresh", "root"} <= evidence.keys()
        )
        self.assertNotIn("check-0", evidence)

    def test_rejected_extension(self):
        self.stop = "extend"
        self.launch(workers=2)
        self.assertEqual(self.status(), "blocked")
        self.extend()
        self.assertEqual(self.status(), "human_review")
        self.assertEqual(
            self.calls, ["worker", "referee", "check", "priority", "integrate"]
        )

    @unittest.skipUnless(os.getenv("LEAN_BIN"), "Set LEAN_BIN for Lean recovery")
    def test_continue_frozen_lean(self):
        self.stop = "lean"
        self.launch(lean=True, lean_repairs=0)
        self.assertEqual(self.status(), "lean_blocked")
        self.extend("--lean-repairs", "1")
        self.assertEqual(self.status(), "human_review")
        self.assertEqual(self.calls, ["formal", "equivalence"])

    @unittest.skipUnless(
        os.getenv("LEAN_BIN"), "Set LEAN_BIN for expired Lean continuation"
    )
    def test_expired_formal_continuation(self):
        self.stop = "lean"
        self.launch(lean=True, lean_repairs=0)
        for name in ("before", "refresh", "novelty-before", "novelty-refresh"):
            path = self.folder / (name + ".json")
            packet = cases.load(path)
            packet["epoch"] -= 15000
            path.write_text(json.dumps(packet))
        self.extend("--lean-repairs", "1", "--renew-clearance")
        self.assertEqual(self.status(), "human_review")
        self.assertEqual(self.calls, ["priority", "formal", "equivalence"])

    def test_interrupted_final_review(self):
        original = dispatch.preflight

        def interrupt(run, request):
            if request.step == "refresh":
                raise Pause("temporary outage")
            return original(run, request)

        with (
            patch.object(dispatch, "preflight", side_effect=interrupt),
            self.assertRaises(Pause),
        ):
            self.launch()
        self.assertEqual(
            self.calls, ["scout", "priority", "worker", "referee", "check"]
        )
        self.calls.clear()
        self.launch_again()

    def launch_again(self):
        cfg = Config(
            root=self.root, search=2, model="gpt-6.3-astra", workers=1, repairs=0
        )
        harness.campaign(cfg, "sample", ["public graphs"])
        self.assertEqual(self.calls, ["priority", "integrate"])
        self.assertEqual(self.status(), "human_review")

    def test_lost_charged_result(self):
        run = Run(Config(root=self.root), "lost", "fixed")
        run.ask("screen", "scout", request="fixed")
        (run.dir / "screen.json").unlink()
        with self.assertRaisesRegex(Pause, "already recorded"):
            run.ask("screen", "scout", request="fixed")
        self.assertEqual(self.calls, ["scout"])
