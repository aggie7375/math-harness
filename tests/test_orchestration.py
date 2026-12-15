"""Lifecycle and replay contracts shared by fixed, automatic and resumed runs."""

import ast
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from math_harness import config, director, fixture, prompts
from math_harness.common import Pause, digest, encode, write


class Orchestration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.cfg = config.Config(root=Path(tmp.name), demo=True)
        self.job = director.Run(self.cfg, "example", fixture.TOPIC)

    def test_legacy_prompt_and_replay(self):
        self.assertIs(director.Config, config.Config)
        self.assertIs(director.new_budget, config.new_budget)
        job = self.job
        request = prompts.prepare(
            job, "screen", "scout", None, {"request": fixture.TOPIC}
        )
        # Screen receipt from the Phase 10 offline demo.
        self.assertEqual(
            request.key,
            "c7881f11ad7e10eb7bbd91f9c792ff4a9864db6c888f7d1ca5118a92c6b6312e",
        )
        self.assertEqual(job.calls, 0)
        self.assertEqual(job.run(), "demo_complete")
        retry = director.Run(self.cfg, job.name, job.topic)
        with patch.object(fixture, "respond", side_effect=AssertionError):
            self.assertEqual(retry.run(), "demo_complete")
        self.assertEqual(retry.calls, 0)
        self.assertEqual(retry.cache_hits, len(job.records))

    def test_reject_invalid_fresh_and_cached_response(self):
        job = self.job
        invalid = dict(decision="select")
        with (
            patch.object(fixture, "respond", return_value=invalid),
            self.assertRaises(ValueError),
        ):
            job.ask("screen", "scout", request=job.topic)
        self.assertEqual(len(job.store.cost_rows(job.name)), 1)
        path = job.dir / "screen.json"
        self.assertFalse(path.exists())
        job.ask("screen", "scout", request=job.topic)
        packet = json.loads(path.read_text())
        packet.update(output=invalid, output_hash=digest(encode(invalid)))
        write(path, packet)
        with self.assertRaises(ValueError):
            job.ask("screen", "scout", request=job.topic)
        self.assertEqual(job.calls, 2)
        self.assertEqual(job.cache_hits, 0)

    def test_changed_target_stops_before_search(self):
        job = self.job
        original = job.investigate

        def alter(frozen, first):
            job.target["statement"] = "Another question"
            return original(frozen, first)

        with (
            patch.object(job, "investigate", side_effect=alter),
            self.assertRaisesRegex(Pause, "clearance"),
        ):
            job.run()
        self.assertEqual(set(job.records), {"screen", "before"})
        self.assertEqual(job.events[-1]["event"], "released")
        self.assertFalse((job.dir / "plan.json").exists())
        self.assertTrue((job.dir / "pause.json").exists())
        self.assertTrue((job.dir / "usage.json").exists())

    def test_changed_approval_blocks_handoff(self):
        job = self.job
        original = job.handoff

        def alter(*args, **kwargs):
            kwargs["ref"]["objections"] = "Changed after review"
            return original(*args, **kwargs)

        with (
            patch.object(job, "handoff", side_effect=alter),
            self.assertRaisesRegex(Pause, "two approvals"),
        ):
            job.run()
        self.assertEqual(job.stage, "candidate_review")
        self.assertNotIn("refresh", job.records)
        self.assertNotIn("root", job.records)
        with self.assertRaises(Pause):
            job.finish("human_review", "premature")
        self.assertFalse((job.dir / "status.json").exists())

    def test_lifecycle(self):
        job = self.job
        stages = {}

        def worker(step, role):
            stages[step] = job.stage
            return fixture.respond(step, role)

        job.provider = worker
        self.assertEqual(job.run(), "demo_complete")
        self.assertEqual(stages["before"], "literature_screening")
        self.assertEqual(stages["branch0-1"], "proof_search")
        self.assertEqual(stages["referee-0"], "candidate_review")
        self.assertEqual(stages["root"], "candidate_review")
        self.assertEqual(job.stage, "human_review")

    def test_no_mutual_package_imports(self):
        edges = set()
        for path in Path(director.__file__).parent.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom):
                    if node.module == "math_harness" or (
                        node.level == 1 and not node.module
                    ):
                        edges.update((path.stem, a.name) for a in node.names)
                    elif node.level == 1 or (node.module or "").startswith(
                        "math_harness."
                    ):
                        edges.add((path.stem, node.module.split(".")[-1]))
                elif isinstance(node, ast.Import):
                    edges.update(
                        (path.stem, a.name.split(".")[1])
                        for a in node.names
                        if a.name.startswith("math_harness.")
                    )
        self.assertFalse(edges.intersection((b, a) for a, b in edges))
