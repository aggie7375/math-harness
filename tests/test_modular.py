"""Modular proof construction with scripted workers and optional real Lean."""

import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from math_harness import fixture, lean_project, modular, supervision
from math_harness.director import Config
from math_harness.prooftrace import inputs, read
from math_harness.runtime import BudgetExhausted, write
from tests import test_harness as cases
from tests.mock_dispatch import dispatch


def example():
    return dict(
        job="trial",
        uses=[],
        spec=fixture.respond("", "specification"),
        proof=fixture.respond("", "development"),
    )


class Projects(unittest.TestCase):
    def setUp(self):
        t = cases.Tests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        self.t = t

    @unittest.skipUnless(os.getenv("LEAN_BIN"), "Set LEAN_BIN for modular replay")
    def test_helper_redesign(self):
        def answer(step, role):
            if role == "development":
                return dict(
                    fixture.respond(step, role),
                    lemmas=[
                        dict(
                            proposition="True"
                            if step == "lean-development"
                            else "1 = 1",
                            body="trivial" if step == "lean-development" else "rfl",
                            needs=[],
                        ),
                        dict(proposition="1 = 1", body="exact L1", needs=[1]),
                        dict(proposition=fixture.PROP, body=fixture.GOOD, needs=[]),
                    ],
                    body="exact L3",
                )
            if role == "lean_patch":
                return dict(decision="submit", body="exact (L1)", reason="retry")

        job = self.t.job("reshape", lean_modules=True, lean_repairs=2, custom=answer)
        self.assertEqual(dispatch(job), "human_review")
        manifest = read(job.dir / "formal-project", "manifest")
        self.assertTrue(manifest["patches"][1]["redesign"])
        self.assertEqual(
            inputs(job.dir, "lean-patch-1")["specification"],
            manifest["programs"][-1]["spec"],
        )
        ns = lean_project.namespace(job.name)
        self.assertEqual(manifest["compiles"].count(ns + "Specification"), 1)
        self.assertEqual(manifest["compiles"].count(ns + "L1"), 2)
        self.assertEqual(manifest["compiles"].count(ns + "L2"), 3)
        supervision.inspect_job(job.dir, export=self.t.root / "reshaped")
        self.assertTrue(
            (self.t.root / "reshaped" / "publication" / "Candidate.lean").exists()
        )

    def test_redesign_cannot_bypass_guards(self):
        def answer(step, role):
            if role == "development" and step != "lean-development":
                return dict(
                    fixture.respond(step, role),
                    lemmas=[dict(proposition="True", body="sorry", needs=[])],
                )

        for limit in [0, 1]:
            job = self.t.job(
                "guard" + str(limit),
                lean_modules=True,
                lean_repairs=limit,
                root=self.t.root / str(limit),
                custom=answer,
            )
            ns = lean_project.namespace(job.name)
            with (
                patch("math_harness.director.Lean") as tool,
                patch.object(
                    lean_project.Build,
                    "compile",
                    side_effect=[
                        None,
                        lean_project.CompileError(ns + "L1", "unknown identifier"),
                    ],
                ) as compile_mock,
                patch.object(lean_project.Build, "inspect", return_value="type"),
            ):
                tool.return_value.version = "test"
                tool.return_value.lib = "Std"
                self.assertEqual(job.run(), "lean_blocked")
                self.assertEqual("lean-patch-0" in job.records, bool(limit))
                self.assertEqual(compile_mock.call_count, 2)
                self.assertNotIn("equivalence", job.records)

    def test_closed_graph(self):
        p = example()
        n = lean_project.namespace("trial")
        p["proof"]["lemmas"].append(dict(proposition="True", body="trivial", needs=[1]))
        nodes = lean_project.graph([p], "Std", "trial")
        self.assertIn(n + "L1", nodes[n + "L2"]["imports"])
        self.assertEqual(nodes["Candidate"]["imports"], [n + "Main"])
        for invalid in [[0], [2], [1, 1], [True], [-1]]:
            p["proof"]["lemmas"][1]["needs"] = invalid
            with self.assertRaises(ValueError):
                lean_project.graph([p], "Std", "trial")
        p = example()
        p["uses"] = ["trial"]
        with self.assertRaisesRegex(ValueError, "cyclic"):
            lean_project.graph([p], "Std", "trial")

    def test_reject_commands(self):
        for value in [
            "sorry",
            "by admit",
            "0\nimport Bad",
            "by native_decide",
            "axiom X : False",
        ]:
            p = example()
            p["spec"]["definitions"] = [dict(type="Nat", value=value)]
            with self.assertRaises(ValueError):
                lean_project.graph([p], "Std", "trial")
            p = example()
            p["proof"]["lemmas"][0]["body"] = value
            with self.assertRaises(ValueError):
                lean_project.graph([p], "Std", "trial")

    def test_audit_ignores_printed_text(self):
        with self.assertRaises(ValueError):
            lean_project.audit("""def D1 := "'HarnessResult' does not depend on any axioms"
'HarnessResult' depends on axioms: [sorryAx]""")

    def test_plans(self):
        self.assertEqual(Config().formal_calls, 0)
        self.assertEqual(Config(lean=True).formal_calls, 2)
        with self.assertRaises(ValueError):
            Config(lean_modules=True, lean_use=["../bad"])
        with self.assertRaises(ValueError):
            Config(lean_use=["trial"])
        raw = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "harness.py",
                "--plan",
                "--topic",
                "example",
                "--lean-modules",
                "--lean-use",
                "trial",
            ]
        )
        self.assertEqual(json.loads(raw)["formal_calls"], 4)

    def test_frozen_specification_and_budget(self):
        r = self.t.job(lean_modules=True)
        r.lean_dependencies = dict(programs=[], receipts={})
        r.lean = type("Tool", (), dict(lib="Std", version="test"))()
        with patch.object(r.budget, "capacity", return_value=3):
            with self.assertRaises(BudgetExhausted):
                modular.develop(r, None, {}, dict(claim="test"))
        self.assertFalse((r.dir / "lean-spec.json").exists())

    def test_spec_mismatch_stops_development(self):
        with (
            patch("math_harness.director.Lean") as tool,
            patch.object(lean_project.Build, "compile"),
            patch.object(lean_project.Build, "inspect", return_value="type"),
        ):
            tool.return_value.version = "test"
            tool.return_value.lib = "Std"
            r = self.t.job(
                lean_modules=True, changes={"lean-spec-check": {"decision": "mismatch"}}
            )
            self.assertEqual(r.run(), "lean_mismatch")
            self.assertNotIn("lean-development", r.records)
            self.assertNotIn("draft", inputs(r.dir, "lean-spec-check"))

    @unittest.skipUnless(os.getenv("LEAN_BIN"), "Set LEAN_BIN for modular replay")
    def test_incremental_repair_and_import(self):
        def answer(step, role):
            if role == "specification":
                return dict(
                    fixture.respond(step, role),
                    definitions=[
                        dict(type="Nat", value="false" if step == "lean-spec" else "41")
                    ],
                )
            if role == "development":
                return dict(
                    fixture.respond(step, role),
                    lemmas=[
                        dict(proposition="D1 = 41", body="rfl", needs=[]),
                        dict(proposition=fixture.PROP, body="exact L1", needs=[1]),
                    ],
                    body="exact L2",
                )
            if role == "lean_patch":
                return dict(decision="submit", body=fixture.GOOD, reason="witness")

        t = self.t
        first = t.job("one", lean_modules=True, lean_repairs=2, custom=answer)
        self.assertEqual(dispatch(first), "human_review")
        directory = first.dir / "formal-project"
        manifest = read(directory, "manifest")
        ns = lean_project.namespace("one")
        self.assertEqual(manifest["compiles"].count(ns + "Specification"), 2)
        self.assertTrue(inputs(first.dir, "lean-spec-fix-1")["diagnostics"])
        self.assertEqual(manifest["compiles"].count(ns + "L1"), 1)
        self.assertEqual(manifest["compiles"].count(ns + "L2"), 2)
        self.assertEqual(
            inputs(first.dir, "lean-patch-0")["available"], {"L1": "D1 = 41"}
        )
        self.assertNotIn("draft", inputs(first.dir, "lean-patch-0"))
        bundle = t.root / "bundle"
        supervision.inspect_job(first.dir, export=bundle)
        exported = read(bundle / "publication", "manifest")
        self.assertEqual(exported["modules"], manifest["modules"])
        self.assertNotIn("programs", exported)
        self.assertEqual(exported["order"][-1], "Candidate")
        for name in manifest["modules"]:
            self.assertTrue((bundle / "publication" / (name + ".lean")).exists())
            self.assertIn("replay-" + name, first.formal_receipt["steps"])

        def use(step, role):
            if role == "scout":
                return dict(
                    fixture.respond(step, role),
                    identity="training#conjunction",
                    statement="Prove the Euler counterexample and True.",
                )
            if role == "specification":
                return dict(
                    fixture.respond(step, role),
                    proposition="(" + fixture.PROP + ") ∧ True",
                )
            if role == "development":
                return dict(
                    fixture.respond(step, role),
                    lemmas=[],
                    body="exact ⟨" + ns + ".Result, trivial⟩",
                )

        second = t.job("two", lean_modules=True, lean_use=["one"], custom=use)
        self.assertEqual(dispatch(second), "human_review")
        self.assertIn(
            "one", read(second.dir / "formal-project", "manifest")["dependencies"]
        )
        self.assertEqual(second.formal_receipt["axioms"], [])
        supervision.inspect_job(second.dir, export=t.root / "second")
        path = directory / (ns + "L1.lean")
        path.write_text("changed")
        with self.assertRaisesRegex(ValueError, "Changed Lean module"):
            supervision.inspect_job(first.dir)
        third = t.job("three", lean_modules=True, lean_use=["one"])
        with self.assertRaisesRegex(ValueError, "Changed Lean module"):
            third.run()
        self.assertFalse(third.records)
        write(second.dir / "formal-project" / "manifest.json", {})
        with self.assertRaisesRegex(ValueError, "manifest"):
            supervision.inspect_job(second.dir)
