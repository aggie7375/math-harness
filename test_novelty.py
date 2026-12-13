"""Prior-art checks. Fixtures are synthetic and no network or accounts are required."""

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
from urllib.error import HTTPError

import fixture
import harness
import novelty
from director import Config, Run

TOPIC = "Brown and Cameron, Maximum Modulus of Independence Roots of Graphs and Trees, Conjecture 4.4, arXiv:1812.09775v1"
TITLE = "Sharp coefficient bounds and the unique extremal independence-root trees"
BODY = "We settle Brown–Cameron, Conjecture 4.4 for all even orders."
URL = "https://doi.org/10.5281/zenodo.25035834"
PR = "https://github.com/aliromman/math/pull/25"


def response(base, params, token=None):
    if "openalex.org" in base:
        index = {w: [i] for i, w in enumerate(BODY.split())}
        obj = {
            "results": [
                dict(
                    id="https://openalex.org/W1",
                    doi=URL,
                    title=TITLE,
                    abstract_inverted_index=index,
                )
            ]
        }
    elif "datacite.org" in base:
        a = dict(titles=[dict(title=TITLE)], descriptions=[dict(description=BODY)])
        obj = dict(data=[dict(id="10.5281/zenodo.25035834", attributes=a)])
    elif base.endswith("/records"):
        obj = dict(hits=dict(hits=[]))
    elif "zenodo.org" in base:
        obj = dict(
            id=25035834,
            conceptrecid=25035833,
            metadata=dict(title=TITLE, description="<p>" + BODY + "</p>"),
        )
    elif base.endswith("/issues"):
        obj = dict(
            items=[
                dict(
                    html_url=PR,
                    title="Proof of Brown and Cameron’s Conjecture 4.4",
                    body="Even-order trees",
                )
            ]
        )
    elif base.endswith("/repositories"):
        obj = dict(
            items=[
                dict(
                    full_name="example/research",
                    description="Related research",
                    html_url="https://github.com/example/research",
                )
            ]
        )
    elif "bing.com" in base:
        return b"<rss><channel><item><title>Posts</title><link>https://x.com/example/status/123</link><description>Discussion</description></item></channel></rss>"
    else:
        raise AssertionError("Unexpected endpoint " + base)
    return json.dumps(obj).encode()


class NoveltyTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(
            patch.dict(
                os.environ,
                {
                    "MATH_HARNESS_X_BEARER_TOKEN": "",
                    "OPENALEX_API_KEY": "",
                    "MATH_HARNESS_GITHUB_TOKEN": "",
                },
            )
        )
        self.fetch = stack.enter_context(patch("novelty.fetch", side_effect=response))
        self.spec = novelty.plan(TOPIC)

    def test_discovery_and_doi_followup(self):
        r = novelty.scan(self.spec)
        self.assertEqual(r["decision"], "possible_prior")
        self.assertFalse(r["gaps"])
        self.assertEqual(len(r["queries"]), 6)
        self.assertIn(["maximum modulus", "independence roots"], self.spec["queries"])
        self.assertEqual(
            self.spec["queries"][0], ["Brown", "Cameron", "Conjecture 4.4"]
        )
        flagged = [h for h in r["hits"] if h["flagged"]]
        self.assertEqual(len(flagged), 2)
        self.assertIn(PR, [h["url"] for h in flagged])
        article = next(h for h in flagged if "Zenodo" in h["sources"])
        self.assertEqual(article["sources"], ["DataCite", "OpenAlex", "Zenodo"])
        self.assertEqual(article["url"], "https://zenodo.org/records/25035834")
        self.assertTrue(any("x.com" in h["url"] for h in r["hits"]))

    def test_exact_claim_and_neighbors(self):
        for text in [
            "Brown–Cameron, Conjecture 4.2 proved",
            "Proof of Conjecture 4.40 of Brown and Cameron",
            "Conjecture 4.4 by other authors is solved",
            "Brown and Cameron prove Conjecture 4.2. Conjecture 4.4 remains open.",
            "We have no proof of Brown and Cameron’s Conjecture 4.4.",
        ]:
            self.assertFalse(
                novelty.classify(novelty.hit(text, URL, "", ""), self.spec)["flagged"],
                text,
            )
        for label, claim in [
            ("Brown–Cameron 4.4", BODY),
            ("Riemann hypothesis", "Claimed proof of the Riemann hypothesis"),
            ("https://www.erdosproblems.com/123", "Counterexample to Erdős #123"),
            ("arXiv:1812.09775#4.4", "Proof of Conjecture 4.4 in arXiv:1812.09775v1"),
        ]:
            self.assertTrue(
                novelty.classify(novelty.hit(claim, URL, "", ""), novelty.plan(label))[
                    "flagged"
                ],
                label,
            )

    def test_live_target_stops_before_any_model_or_meter(self):
        job = Run(Config(root=self.root, usage_cap=15), "test", TOPIC)
        with patch("director.agent") as agent, patch("meter.read_window") as read:
            self.assertEqual(job.run(), "uncertain")
            agent.assert_not_called()
            read.assert_not_called()
        self.assertEqual(job.calls, 0)
        self.assertFalse((job.dir / "tree.json").exists())
        self.assertIn(PR, (job.dir / "dossier.md").read_text())

    def test_broad_topic_checks_selected_question_before_solver(self):
        job = Run(Config(root=self.root), "example", "Open questions in graph theory")
        target = dict(
            fixture.respond("screen", "scout"),
            statement=TOPIC,
            identity="arXiv:1812.09775#4.4",
        )
        with (
            patch.object(job, "ask", return_value=target) as ask,
            patch.object(job, "investigate") as investigate,
        ):
            self.assertEqual(job.run(), "uncertain")
            ask.assert_called_once()
            investigate.assert_not_called()
        self.assertIn("before", job.novelty)

    def test_fallback_evidence_and_recheck(self):
        job = Run(Config(root=self.root), "test", "graphs")
        target = dict(statement=TOPIC, primary=URL, identity="arXiv:1812.09775#4.4")

        def down(source, terms):
            if source == "X":
                raise TimeoutError()
            return []

        with (
            patch("novelty.search", side_effect=down),
            patch.object(
                job, "ask", return_value=fixture.respond("before", "priority")
            ) as ask,
        ):
            self.assertEqual(
                job.literature_review("before", target)["decision"], "uncertain"
            )
            self.assertIn("x.com", ask.call_args.kwargs["public_search"]["gaps"])
            ask.return_value["search_log"] += " site:x.com Brown Cameron"
            self.assertEqual(
                job.literature_review("before", target)["decision"], "clear"
            )
        with patch.object(job, "ask") as ask:
            self.assertEqual(
                job.literature_review("refresh", target)["decision"], "uncertain"
            )
            ask.assert_not_called()

    def test_failure_is_not_absence(self):
        self.fetch.side_effect = HTTPError(
            "https://example.org/?api_key=secret", 429, "", {}, None
        )
        r = novelty.scan(self.spec)
        self.assertEqual(r["decision"], "insufficient")
        self.assertEqual(set(r["gaps"]), set(novelty.DOMAINS.values()))
        self.assertNotIn("secret", json.dumps(r))
        self.assertEqual(self.fetch.call_count, 6)
        self.fetch.reset_mock()
        self.assertEqual(
            novelty.scan(self.spec, time.monotonic())["decision"], "insufficient"
        )
        self.fetch.assert_not_called()

    def test_authenticated_x_and_off_domain_results(self):
        self.fetch.side_effect = None
        self.fetch.return_value = b"<rss><channel><item><link>https://example.com/status/1</link></item></channel></rss>"
        with self.assertRaises(ValueError):
            novelty.search("X", ["Alpha"])
        self.fetch.return_value = json.dumps(
            dict(meta=dict(result_count=1), data=[dict(id="25", text=BODY)])
        ).encode()
        with patch.dict(os.environ, {"MATH_HARNESS_X_BEARER_TOKEN": "test-token"}):
            row = novelty.search("X", self.spec["queries"][0])[0]
            self.assertEqual(self.fetch.call_args.args[2], "test-token")
            self.assertNotIn("test-token", json.dumps(row))
            self.assertTrue(novelty.classify(row, self.spec)["flagged"])

    def test_cache_integrity_and_expiration(self):
        path = self.root / "cache.json"
        expected = novelty.screen(path, self.spec)
        self.fetch.reset_mock()
        self.assertEqual(expected, novelty.screen(path, self.spec))
        self.fetch.assert_not_called()
        with (
            patch("novelty.time.time", return_value=time.time() + 14401),
            self.assertRaises(ValueError),
        ):
            novelty.screen(path, self.spec)
        saved = json.loads(path.read_text())
        saved["result"]["decision"] = "review"
        path.write_text(json.dumps(saved))
        with self.assertRaises(ValueError):
            novelty.screen(path, self.spec)

    def test_new_claim_blocks_final_handoff(self):
        job = Run(Config(root=self.root), "late", "Open graph theory questions")
        selected = dict(
            fixture.respond("screen", "scout"),
            statement=TOPIC,
            identity="arXiv:1812.09775#4.4",
        )
        calls = []

        def agent(message, contract, route, timeout, web, usage, monitor):
            usage.update(input_tokens=100, output_tokens=50)
            step = job.store.report("late")["records"][-1]["step"]
            calls.append(step)
            if step == "screen":
                return selected
            if step == "before":
                self.assertIn("public_search", message)
            return fixture.respond(
                step, job.store.report("late")["records"][-1]["role"]
            )

        with patch("novelty.search", return_value=[]):
            clear = novelty.scan(self.spec)
        conflict = novelty.scan(self.spec)
        with (
            patch("novelty.scan", side_effect=[clear, conflict]),
            patch("director.agent", side_effect=agent),
        ):
            job.cfg.workers = 1
            self.assertEqual(job.run(), "uncertain")
        self.assertIn("check-1", calls)
        self.assertNotIn("refresh", calls)
        self.assertNotIn("root", calls)
        self.assertTrue((job.dir / "novelty-refresh.json").exists())

    def test_standalone_preflight(self):
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["harness.py", "--preflight", "--topic", TOPIC]),
            patch("harness.campaign") as campaign,
            contextlib.redirect_stdout(buf),
        ):
            harness.main()
            campaign.assert_not_called()
        self.assertEqual(json.loads(buf.getvalue())["decision"], "possible_prior")
