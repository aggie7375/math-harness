"""Offline supervision and private preparation with scripted receipts."""

import hashlib
import json
import subprocess
import sys
import unittest

from math_harness import efficiency, fixture
from math_harness.runtime import digest, encode, lock, write
from math_harness.supervision import inspect_job
from tests import test_coordination as cases
from tests.test_coordination import load


class Supervision(unittest.TestCase):
    def setUp(self):
        self.c = c = cases.Coordination()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.folder = c.folder
        self.out = c.root / "bundle"
        self.path = c.root / "snapshot.json"

    def candidate(self):
        self.c.responses.update(
            {
                "branch0-1": cases.advance("x=7", decision="candidate"),
                "referee-0": fixture.respond("pass", "referee"),
                "check-0": fixture.respond("pass", "check"),
            }
        )
        self.c.run_case(strategies=1, mocked=True)

    def test_export_and_provenance(self):
        self.candidate()
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        result = inspect_job(self.folder, export=self.out)
        self.assertEqual(result, load(self.out / "summary.json"))
        other = self.c.root / "other"
        inspect_job(self.folder, export=other)
        self.assertEqual(
            before, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        )
        self.assertEqual(
            load(other / "manifest.json"), load(self.out / "manifest.json")
        )
        for key, sha in load(self.out / "manifest.json").items():
            self.assertEqual(
                hashlib.sha256((self.out / key).read_bytes()).hexdigest(), sha
            )
        math = load(self.out / "mathematics.json")
        selected = math["selected"]
        self.assertEqual(selected["draft"], load(self.folder / "draft.json"))
        self.assertEqual(selected["target"], self.c.inputs("root")["target"])
        self.assertEqual(selected["reviews"]["check"]["decision"], "pass")
        md = (self.out / "publication/candidate.md").read_text()
        self.assertIn(selected["draft"]["proof"], md)
        self.assertIn("Unpublished", md)
        self.assertNotIn("api_cost", md)
        strategy = load(self.out / "analysis.json")["strategies"]["direct"]
        self.assertEqual(
            strategy["direct_sources"], result["sections"]["search"]["draft_sources"]
        )
        self.assertTrue(strategy["direct_sources"])
        for dest in (self.out, self.folder / "inside"):
            with self.assertRaises(ValueError):
                inspect_job(self.folder, export=dest)

    def test_deltas_and_pause_override(self):
        self.candidate()
        write(self.path, inspect_job(self.folder))
        same = inspect_job(self.folder, self.path)
        self.assertEqual(same["changes"], {})
        write(self.path, same)
        write(self.folder / "pause.json", dict(reason="limit"))
        delta = inspect_job(self.folder, self.path, export=self.out)
        self.assertEqual(set(delta["changes"]), {"state"})
        self.assertEqual(delta["changes"]["state"]["status"], "paused")
        self.assertFalse((self.out / "publication").exists())
        self.assertIsNone(load(self.out / "mathematics.json")["selected"])
        for name in ("job", "checksum"):
            write(self.path, dict(same, **{name: "bad"}))
            with self.assertRaises(ValueError):
                inspect_job(self.folder, self.path)

    def test_active_ledger_supersedes_completion(self):
        self.candidate()
        saved = inspect_job(self.folder)
        write(self.path, saved)
        with lock(self.folder / ".lock"):
            delta = inspect_job(self.folder, self.path)
            self.assertEqual(delta["changes"]["state"]["status"], "active")
            self.assertIn("search", delta["removed"])
            self.assertEqual(
                inspect_job(self.folder)["sections"]["job_api_cost"],
                saved["sections"]["job_api_cost"],
            )
            with self.assertRaises(ValueError):
                inspect_job(self.folder, export=self.out)
        self.assertFalse(self.out.exists())

    def test_reject_missing_and_substituted_reviews(self):
        self.candidate()
        path = self.folder / "check-0.prompt.txt"
        prompt = path.read_text()
        path.unlink()
        with self.assertRaises(ValueError):
            inspect_job(self.folder, export=self.out)
        data = self.c.inputs("referee-0")
        data["target"]["statement"] = "substitute"
        altered = prompt.rsplit("Input data\n", 1)[0] + "Input data\n" + encode(data)
        write(path, altered)
        packet = self.folder / "check-0.json"
        write(packet, dict(load(packet), prompt_hash=digest(altered)))
        with self.assertRaisesRegex(ValueError, "Unbound review"):
            inspect_job(self.folder, export=self.out)
        self.assertFalse(self.out.exists())

    def test_changed_draft(self):
        self.candidate()
        path = self.folder / "draft.json"
        write(path, dict(load(path), proof="different"))
        with self.assertRaisesRegex(ValueError, "draft source"):
            inspect_job(self.folder, export=self.out)

    def test_cli_no_dispatch(self):
        self.c.run_case(strategies=1)
        args = [sys.executable, "-B", "harness.py", "--root", str(self.c.root)]
        for flags in (
            ["--summary", "sample", "--live"],
            ["--export", str(self.out)],
            ["--summary", "../bad"],
        ):
            p = subprocess.run(args + flags, capture_output=True)
            self.assertEqual(p.returncode, 2)
        raw = subprocess.check_output(
            args + ["--summary", "sample", "--export", str(self.out)]
        )
        self.assertEqual(json.loads(raw)["sections"]["state"]["status"], "partial")
        self.assertFalse((self.out / "publication").exists())

    def test_redundancy(self):
        self.c.responses.update(
            {"branch0-1": cases.advance("x=7"), "branch1-1": cases.advance("x=7")}
        )
        self.c.run_case(strategies=2, workers=2)
        result = inspect_job(self.folder, export=self.out)
        self.assertGreaterEqual(
            result["sections"]["possible_repetition"]["signals"]["same_proof"], 1
        )
        self.assertTrue(load(self.out / "analysis.json")["repeat_signals"])

    def test_parent_scope(self):
        self.c.run_case(strategies=1)
        row = dict(
            id="private",
            model="gpt-6.3-astra",
            phase="research",
            input_tokens=1000,
            cached_input_tokens=500,
            output_tokens=100,
            reasoning_output_tokens=90,
            web_search_calls=1,
        )
        data = dict(
            job="sample",
            complete=True,
            sessions=[row, dict(row, id="second", phase="publication")],
        )
        write(self.path, data)
        result = inspect_job(self.folder, parent=self.path, export=self.out)
        text = (self.out / "performance.md").read_text()
        self.assertIn("0.0364", text)
        self.assertNotIn("private", text)
        self.assertNotIn("private", encode(result))
        parent = result["sections"]["parent"]
        self.assertEqual(parent["before_publication"]["total_usd"], 0.0182)
        self.assertEqual(parent["including_publication"]["total_usd"], 0.0364)
        row.pop("web_search_calls")
        write(self.path, data)
        parent = inspect_job(self.folder, parent=self.path)["sections"]["parent"]
        self.assertEqual(
            parent["before_publication"], dict(known_usd=0.0082, total_usd=None)
        )
        self.assertIsNone(parent["including_publication"]["total_usd"])

    def test_parent_validation(self):
        row = dict(
            id="s",
            model="gpt-6.3-astra",
            phase="lean",
            input_tokens=10,
            output_tokens=1,
            cached_input_tokens=0,
            web_search_calls=0,
        )
        data = dict(job="sample", complete=False, sessions=[row])

        def calculate(item):
            write(self.path, item)
            return efficiency.parent_costs(
                self.path, "sample", dict(known_usd=1, total_usd=1)
            )

        self.assertIsNone(calculate(data)["before_publication"]["total_usd"])
        for item in (
            dict(data, job="other"),
            dict(data, sessions=[row, row]),
            dict(data, sessions=[dict(row, cached_input_tokens=12)]),
            dict(data, sessions=[dict(row, reasoning_output_tokens=2)]),
            dict(data, sessions=[dict(row, phase="worker")]),
        ):
            with self.assertRaises(ValueError):
                calculate(item)
