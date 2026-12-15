"""Offline compatibility, replay and checkpoint ownership."""

import unittest

from math_harness import persistence
from math_harness.common import Pause, digest, encode, write
from tests import test_coordination as cases


class Persistence(unittest.TestCase):
    def setUp(self):
        self.case = c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.folder = c.folder
        self.run = c.run_case(search=2)
        c.calls.clear()

    def read(self, name):
        return cases.load(self.folder / (name + ".json"))

    def test_one_manifest_replay_preserves_receipts(self):
        manifest = self.read("run")["capabilities"]
        self.assertEqual(manifest["version"], 1)
        self.assertTrue(manifest["features"]["intelligent"])
        self.assertEqual(manifest["policies"], dict(recipe_policy=4, search_policy=1))
        self.assertEqual(self.read("plan")["target"], self.run.selected)
        for marker in persistence.MARKERS.values():
            self.assertFalse((self.folder / (marker + ".json")).exists())
        files = [
            self.folder / (name + ".json")
            for name in ["run", "plan", *self.run.records]
        ]
        before = {p: (p.stat().st_ino, p.read_bytes()) for p in files}
        self.assertEqual(self.case.run_case(search=2).calls, 0)
        self.assertEqual(before, {p: (p.stat().st_ino, p.read_bytes()) for p in files})

    def test_legacy_markers_and_plan_are_read_only(self):
        cfg = self.read("run")
        flags = cfg.pop("capabilities")["features"]
        plan = self.read("plan")
        for key in ("sha256", "target"):
            plan.pop(key)
        write(self.folder / "plan.json", plan)
        write(self.folder / "run.json", cfg)
        files = [self.folder / "run.json", self.folder / "plan.json"]
        for key, marker in persistence.MARKERS.items():
            if flags[key]:
                path = self.folder / (marker + ".json")
                write(path, dict(version=int(marker[-1])))
                files.append(path)
        before = {p: (p.stat().st_ino, p.read_bytes()) for p in files}
        self.assertEqual(self.case.run_case(search=2).calls, 0)
        self.assertEqual(before, {p: (p.stat().st_ino, p.read_bytes()) for p in files})
        for version in range(1, 5):
            write(self.folder / "plan.json", dict(recipe_policy=version))
            self.assertEqual(
                persistence.load(self.folder, cfg)[1]["recipe_policy"], version
            )

    def test_invalid_manifest_never_falls_back_to_markers(self):
        for field, value in (
            ("version", 2),
            ("version", True),
            ("features", {}),
            ("sha256", "changed"),
        ):
            cfg = self.read("run")
            cfg["capabilities"][field] = value
            with self.assertRaises(ValueError):
                persistence.load(self.folder, cfg)
        cfg = self.read("run")
        cfg.pop("capabilities")
        with self.assertRaisesRegex(ValueError, "Missing investigation capabilities"):
            persistence.load(self.folder, cfg)
        cfg = self.read("run")
        cfg["synthetic"] = False
        write(self.folder / "run.json", cfg)
        with self.assertRaisesRegex(Pause, "configuration"):
            self.case.run_case(search=2)
        self.assertFalse(self.case.calls)

    def test_missing_checkpointed_worker_stops_before_repurchase(self):
        (self.folder / "status.json").rename(self.folder / "interrupted")
        (self.folder / "branch0-1.json").rename(self.folder / "lost")
        tree = (self.folder / "tree.json").read_bytes()
        with self.assertRaisesRegex(Pause, "Missing proof evidence"):
            self.case.run_case(search=2)
        self.assertFalse(self.case.calls)
        self.assertEqual(tree, (self.folder / "tree.json").read_bytes())

    def test_rehashed_worker_cannot_replace_saved_attempt(self):
        (self.folder / "status.json").rename(self.folder / "interrupted")
        packet = self.read("branch0-1")
        packet["output"]["claim"] = "substitute"
        packet["output_hash"] = digest(encode(packet["output"]))
        write(self.folder / "branch0-1.json", packet)
        with self.assertRaisesRegex(Pause, "Changed evidence"):
            self.case.run_case(search=2)
        self.assertFalse(self.case.calls)

    def test_changed_plan_and_receipt_identity(self):
        plan = self.read("plan")
        plan["target"]["statement"] = "another statement"
        write(self.folder / "plan.json", plan)
        with self.assertRaisesRegex(Pause, "frozen target"):
            self.case.run_case(search=2)
        self.assertFalse(self.case.calls)
        for field in ("step", "role", "input_hash", "ticket", "output_hash"):
            packet = self.read("screen")
            checks = dict(
                role="scout", key=packet["input_hash"], ticket=packet["ticket"]
            )
            packet[field] = "changed"
            with self.assertRaises(ValueError):
                persistence.validate(packet, "screen", **checks)
        with self.assertRaisesRegex(ValueError, "Invalid receipt"):
            persistence.receipt(self.folder, "../unknown")
