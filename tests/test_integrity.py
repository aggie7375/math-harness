"""Cross-component regressions. All investigations use disposable offline doubles."""

import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from math_harness import (
    evaluation,
    fixture,
    knowledge,
    modular,
    outcomes,
    planning,
    profiles,
    progress,
    supervision,
    targets,
)
from math_harness.prooftrace import read
from math_harness.runtime import digest, encode, write
from tests import test_coordination as cases
from tests import test_evaluation as histories
from tests.test_profiles import candidate, scout


class Integrity(unittest.TestCase):
    def setUp(self):
        self.t = histories.Evaluation()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
        self.c = self.t.c
        self.store = self.c.store
        self.live = self.c.root / "live"
        self.run = SimpleNamespace(
            store=self.store,
            name="later",
            cfg=SimpleNamespace(home=self.live, lean_use=["one"]),
            dir=self.live / "later",
        )

    def scripted(self):
        c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        return c

    def test_mathematical_changes_survive(self):
        for left, right in [
            ("x != y", "x = y"),
            ("n! = m", "n = m"),
            ("1.2", "1 2"),
            ("∀ x ∃ y", "∃ x ∀ y"),
            ("A: B", "A B"),
            (
                "For every connected finite graph G with a unique edge the bound holds",
                "For every connected finite graph G with a unique edge the bound does not hold",
            ),
            ("For n > 0 assume a b = c", "For n > 0 assume ab = c"),
        ]:
            self.assertFalse(progress.similar(left, right))
            self.assertFalse(planning.same_deduction(left, right))
        self.assertTrue(progress.similar(" n!  =  m", "n! = m"))
        c = self.scripted()
        c.responses = {
            "branch0-1": cases.advance("n! = m"),
            "branch1-1": cases.advance("n = m"),
        }
        r = c.run_case(search=2)
        self.assertEqual(len(r.tree.register.entries), 2)

    def test_changed_relation_reaches_referee(self):
        c = self.scripted()
        c.responses = {
            "branch0-1": cases.advance("x = y", decision="candidate", proof="x = y"),
            "repair-0": dict(fixture.respond("repair-0", "solve"), proof="x != y"),
        }
        r = c.run_case(strategies=1)
        self.assertIn("referee-1", r.records)
        self.assertEqual(c.inputs("referee-1")["draft"]["proof"], "x != y")

    def test_changed_draft_cannot_receive_review(self):
        f = self.t.job("one", candidate=True)
        write(f / "draft.json", dict(read(f, "draft"), proof="changed"))
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            outcomes.record(self.store, "one", "verified", "review")
        self.assertFalse(list(knowledge.reviewed(self.run)))
        self.assertIn("one", evaluation.evaluate(self.c.root)["data"]["excluded"])

    def test_review_bound_to_prompt_even_after_local_rehash(self):
        f = self.t.job("one", "verified", "direct")
        self.assertTrue(list(knowledge.reviewed(self.run)))
        path = f / "branch0-1.prompt.txt"
        changed = "changed instructions\n" + path.read_text()
        path.write_text(changed)
        write(
            f / "branch0-1.json",
            dict(read(f, "branch0-1"), prompt_hash=digest(changed)),
        )
        self.assert_withheld(f, "unbound")

    def assert_withheld(self, f, verdict):
        self.assertFalse(list(knowledge.reviewed(self.run)))
        self.assertEqual(
            outcomes.statistics(self.store, self.store.cost_rows())["total"][
                "verified"
            ],
            0,
        )
        out = self.c.root / "export"
        state = supervision.inspect_job(f, export=out)["sections"]["state"]
        self.assertEqual(state["independent_review"], verdict)
        self.assertFalse((out / "publication").exists())
        self.assertIsNone(read(out, "mathematics")["selected"])
        self.assertEqual(
            evaluation.evaluate(self.c.root)["data"]["totals"]["verified"], 0
        )
        return state

    def test_dissent_propagates_and_history_survives(self):
        f = self.t.job("one", "verified", "direct")
        self.c.cli(
            "--record",
            "one",
            "--verdict",
            "unsuccessful",
            "--evidence",
            "private-reassessment",
            "--review-issue",
            "novelty",
        )
        state = self.assert_withheld(f, "unsuccessful")
        self.assertEqual(state["review_issue"], "novelty")
        self.assertNotIn("private-reassessment", encode(state))
        with self.store.db() as db:
            old = db.execute(
                "SELECT review FROM review_history WHERE job='one'"
            ).fetchone()
        self.assertEqual(json.loads(old[0])["verdict"], "verified")
        self.assertFalse(self.store.recall("Questionone"))
        with self.assertRaisesRegex(ValueError, "undisputed"):
            modular.dependencies(self.run)
        outcomes.record(self.store, "one", "verified", "adjudication")
        self.assertTrue(list(knowledge.reviewed(self.run)))

    def test_legacy_feedback_requires_rebinding(self):
        f = self.t.job("one", "verified", "direct")
        with self.store.db() as db:
            row = json.loads(db.execute("SELECT review FROM feedback").fetchone()[0])
            del row["binding"]
            db.execute("UPDATE feedback SET review=?", (encode(row),))
        self.assert_withheld(f, "unbound")

    def test_missing_review_and_pause(self):
        f = self.t.job("one", "verified", "direct")
        write(f / "pause.json", dict(reason="superseded"))
        self.assertFalse(list(knowledge.reviewed(self.run)))
        self.assertEqual(outcomes.calibration(self.store, "graphs")["ratings"], 0)
        (f / "pause.json").unlink()
        (f / "check-0.json").unlink()
        self.assertFalse(list(knowledge.reviewed(self.run)))
        self.assertEqual(outcomes.calibration(self.store, "graphs")["ratings"], 0)
        with self.assertRaises(ValueError):
            supervision.inspect_job(f)

    def test_legacy_alias_and_sibling(self):
        old = "https://arxiv.org/pdf/1810.03533v2.pdf#conjecture-2.15"
        new = "arXiv:1810.03533v1#conjecture-2.15"
        sibling = "1810.03533#conjecture-2.16"
        c = self.scripted()
        c.folder.parent.mkdir()
        path = c.folder.parent / (digest(old) + ".json")
        write(path, dict(job="old", status="human_review", target=dict(identity=old)))
        before = path.read_bytes()
        c.target.update(identity=new)
        c.run_case(mocked=True)
        f = c.folder
        self.assertEqual(read(f, "status")["status"], "duplicate")
        self.assertFalse((f / "before.json").exists())
        self.assertEqual(path.read_bytes(), before)
        self.assertNotEqual(targets.identity(old), targets.identity(sibling))
        with self.assertRaises(ValueError):
            profiles.choose(
                scout(candidate(new, 10), candidate(old, 11)),
                "economy",
                dict(offset=0, families={}),
            )

    def test_aliases_cannot_multiply_calibration(self):
        ids = [
            "1810.03533#2.15",
            "arXiv:1810.03533v1#2.15",
            "https://arxiv.org/abs/1810.03533v2#2.15",
        ]
        rows = [
            dict(
                area="x",
                feedback=dict(verdict="verified", difficulty=60),
                target=i,
                assessment=dict(raw=40, family="identity"),
            )
            for i in ids
        ]
        with patch.object(outcomes, "samples", return_value=rows):
            self.assertEqual(
                outcomes.calibration(None, "x"), dict(offset=0, ratings=0, families={})
            )

    def test_provider_and_legacy_simulation_isolation(self):
        c = self.scripted()
        c.responses = {"branch0-1": cases.advance("x=7", decision="candidate")}
        r = c.run_case(strategies=1)
        self.assertTrue(read(c.folder, "usage")["synthetic"])
        self.assertEqual(read(c.folder, "status")["status"], "human_review")
        self.assertFalse((c.folder.parent / (digest("example") + ".json")).exists())
        # Reconstruct a pre-manifest archive, including its unsealed proof plan.
        for key in ("usage", "run", "plan"):
            obj = read(c.folder, key)
            obj.pop("synthetic", None)
            if key == "run":
                obj.pop("capabilities")
            if key == "plan":
                obj.pop("sha256")
                obj.pop("target")
            write(c.folder / (key + ".json"), obj)
        out = c.root / "export"
        state = supervision.inspect_job(c.folder, export=out)["sections"]["state"]
        self.assertTrue(state["synthetic"])
        self.assertFalse((out / "publication").exists())
        self.assertFalse(list(outcomes.samples(r.store)))
        with self.assertRaisesRegex(ValueError, "non-simulated"):
            outcomes.record(r.store, "sample", "verified", "mock")
        self.assertEqual(
            evaluation.evaluate(c.root)["data"]["excluded"]["sample"],
            "simulation_or_training",
        )

    @unittest.skipUnless(os.getenv("LEAN_BIN"), "Set LEAN_BIN for compiler test")
    def test_formal_dissent_and_tampering(self):
        f = self.t.job("one", "verified", "direct", flags=("--lean", "--cap", "20"))
        receipt = read(f, "status")["lean"]
        self.run.lean = SimpleNamespace(
            version=receipt["version"], lib=receipt["library"]
        )
        self.run.dir.mkdir()
        self.assertIn("one", modular.dependencies(self.run)["receipts"])
        outcomes.record(
            self.store, "one", "unsuccessful", "scope review", issue="scope"
        )
        with self.assertRaisesRegex(ValueError, "undisputed"):
            modular.dependencies(self.run)
        outcomes.record(self.store, "one", "verified", "new review")
        (f / "formal-0" / "replay.log").write_text("changed")
        self.assertFalse(list(knowledge.reviewed(self.run)))
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            outcomes.record(self.store, "one", "verified", "review")

    def test_unattempted_strategy_cannot_receive_credit(self):
        self.t.job("one", candidate=True, flags=("--strategies", "1"))
        with self.store.db() as db:
            data = json.loads(
                db.execute("SELECT notes FROM results WHERE job='one'").fetchone()[0]
            )
            data["branches"]["deferred"] = dict(strategy="experiment", steps=0)
            db.execute("UPDATE results SET notes=? WHERE job='one'", (encode(data),))
        with self.assertRaisesRegex(ValueError, "attempted strategy"):
            outcomes.record(
                self.store, "one", "verified", "review", credit="experiment"
            )
        outcomes.record(self.store, "one", "verified", "review", credit="direct")
        self.assertEqual(next(outcomes.samples(self.store))["strategies"], ["direct"])

    def test_paused_snapshot_hash_uses_saved_bytes(self):
        folder = self.t.job("one")
        write(folder / "pause.json", dict(reason="stop"))
        expected = read(folder, "pause")
        with patch.object(evaluation, "digest", wraps=digest) as hasher:
            row = evaluation.evaluate(self.c.root)["data"]["history"][0]
        self.assertEqual(row["status"], "paused")
        snapshot = next(
            json.loads(call.args[0])
            for call in hasher.call_args_list
            if digest(call.args[0]) == row["archive"]
        )
        self.assertEqual(snapshot[1], expected)

    def test_repair_scope_matters_but_whitespace_does_not(self):
        for boundary, expected in [("all n", False), ("even n", True)]:
            with self.subTest(boundary=boundary):
                c = self.scripted()
                c.responses = {
                    "branch0-1": cases.advance(
                        "x = y", decision="candidate", proof="x = y", boundary="all n"
                    ),
                    "repair-0": dict(
                        fixture.respond("repair-0", "solve"),
                        proof="x   = y",
                        claim="x = y",
                        boundary=boundary,
                    ),
                }
                r = c.run_case(strategies=1)
                self.assertEqual("referee-1" in r.records, expected)
