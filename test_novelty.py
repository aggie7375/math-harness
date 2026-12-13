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

import deposits
import fixture
import harness
import novelty
from director import Config, Run

PDF = b"%PDF-1.4\n%%EOF"
RAMSEY = "Huang, Zhang and Chen, A note on tree-cycle Ramsey numbers, arXiv:2607.17831v1, Conjecture 1. Check arXiv:2609.00944."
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
    elif base.endswith("/versions"):
        obj = dict(hits=dict(hits=[dict(id=25035834, conceptrecid=25035833)]))
    elif base.endswith("/content"):
        return PDF
    elif "zenodo.org" in base:
        obj = dict(
            id=25035834,
            conceptrecid=25035833,
            files=[dict(key="proof.pdf", size=len(PDF))],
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
                    "MATH_HARNESS_BRAVE_API_KEY": "",
                    "OPENALEX_API_KEY": "",
                    "MATH_HARNESS_GITHUB_TOKEN": "",
                },
            )
        )
        stack.enter_context(patch("deposits.read_excerpt", return_value="Opening text"))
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
            if source.startswith("X"):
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
        self.assertEqual(self.fetch.call_count, 7)  # Includes the second X index.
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

        with patch(
            "novelty.search",
            side_effect=lambda s, t: (
                [novelty.hit("Discussion", "https://x.com/j/status/1", "", "")]
                if s.startswith("X")
                else []
            ),
        ):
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

    def test_title_and_author_terms_survive_formal_restatement(self):
        original = novelty.plan(RAMSEY)
        self.assertEqual(original["names"], ["Huang", "Zhang", "Chen"])
        self.assertEqual(original["topic"], ["ramsey", "tree", "cycle"])
        frozen = dict(
            statement="Huang, Zhang and Chen, Conjecture 1. For every odd integer m and every finite simple tree on n vertices.",
            identity="arXiv:2607.17831#Conjecture-1",
            primary="https://arxiv.org/pdf/2607.17831v1",
        )
        selected = novelty.target_plan(frozen, {"spec": original})
        self.assertEqual(selected, original)
        self.assertNotIn("odd integer", str(novelty.plan(frozen["statement"])))
        self.assertNotIn("finite simple", str(novelty.plan(frozen["statement"])))
        frozen["statement"] = frozen["statement"].replace(
            "Conjecture 1", "Conjecture 2"
        )
        self.assertNotEqual(novelty.target_plan(frozen, {"spec": original}), original)
        self.assertEqual(
            novelty.plan("Huang–Zhang–Chen, Conjecture 1")["names"], original["names"]
        )

    def test_citation_relevance_does_not_claim_proof(self):
        spec = novelty.plan(RAMSEY)
        related = novelty.hit(
            "Ramsey bounds for trees and odd cycles", URL, "Partial results", ""
        )
        related["references"] = ["https://arxiv.org/abs/2607.17831v1"]
        unrelated = novelty.hit("Proof of Conjecture 1 about primes", URL, "", "")
        rank = novelty.classify(related, spec)
        self.assertGreater(rank["score"], novelty.classify(unrelated, spec)["score"])
        self.assertFalse(rank["flagged"])
        self.assertFalse(
            novelty.classify(dict(unrelated, references=related["references"]), spec)[
                "flagged"
            ]
        )

    def test_x_api_failure_indexes_and_post_validation(self):
        page = b'<a class="result__a" href="https://x.com.bad.example/u/status/123">False proof</a><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Ftwitter.com%2Fexample%2Fstatus%2F245%3Fs%3D4">Proof of Brown and Cameron Conjecture 4.4</a>'
        self.fetch.side_effect = [
            HTTPError("https://api.x.com", 429, "", {}, None),
            b"<rss><channel><item><link>https://example.org</link></item></channel></rss>",
            page,
        ]
        with patch.dict(os.environ, {"MATH_HARNESS_X_BEARER_TOKEN": "secret"}):
            _, log, hits = novelty.x_queries(dict(self.spec, queries=[["topic"]]), None)
        self.assertEqual(
            [p["provider"] for p in log[0]["providers"]],
            ["recent API", "Bing", "DuckDuckGo"],
        )
        self.assertEqual(log[0]["count"], 1)
        self.assertEqual(hits[0]["url"], "https://x.com/example/status/245")
        self.assertTrue(hits[0]["flagged"])
        self.assertNotIn("secret", json.dumps(log))
        for call in self.fetch.call_args_list[1:]:
            self.assertEqual(len(call.args), 2)

    def test_x_challenge_and_empty_index_are_inconclusive(self):
        self.fetch.side_effect = [
            b"<rss><channel/></rss>",
            b'<form id="challenge-form"></form>',
        ]
        _, log, hits = novelty.x_queries(dict(self.spec, queries=[["topic"]]), None)
        self.assertFalse(hits)
        self.assertIn("error", log[0])
        self.assertEqual(log[0]["providers"][1]["error"], "index challenge")

    def test_opt_in_brave_only_receives_its_own_key(self):
        self.fetch.side_effect = [
            TimeoutError(),
            TimeoutError(),
            json.dumps(
                {
                    "web": {
                        "results": [
                            {
                                "title": "Post",
                                "url": "https://x.com/alice/status/777",
                                "description": BODY,
                            }
                        ]
                    }
                }
            ).encode(),
        ]
        with patch.dict(os.environ, {"MATH_HARNESS_BRAVE_API_KEY": "brave-key"}):
            _, log, hits = novelty.x_queries(dict(self.spec, queries=[["topic"]]), None)
        self.assertTrue(hits[0]["flagged"])
        self.assertNotIn("brave-key", json.dumps(log))
        self.assertEqual(self.fetch.call_args.args[2], "brave-key")
        self.assertTrue(
            self.fetch.call_args.args[0].startswith("https://api.search.brave.com/")
        )

    def test_version_followup_is_bounded_and_ignores_unrelated_dois(self):
        records = [
            dict(relationType="HasVersion", relatedIdentifier=f"10.5281/zenodo.{i}")
            for i in [1, 2, 3, 4]
        ]
        records.append(
            dict(relationType="References", relatedIdentifier="10.5281/zenodo.10")
        )
        versions = deposits.versions(dict(relatedIdentifiers=records))
        self.assertEqual(versions, ["4", "3", "2"])
        rows = [
            (
                "DataCite",
                [],
                [dict(url=URL, score=10, versions=versions), dict(url=URL, score=1)],
            )
        ]
        with patch(
            "deposits.read_deposit", side_effect=lambda n, *a: ({"record": n}, None)
        ):
            results = list(novelty.follow_deposits(self.spec, rows, None))
        self.assertEqual([r["record"] for r, h in results], versions)

    def test_deposit_export_and_public_pdf_fallback(self):
        exported = dict(
            id="88",
            metadata=dict(title=TITLE),
            files=dict(
                entries={
                    "paper": dict(
                        key="a paper.pdf",
                        size=len(PDF),
                        links={"self": "https://example.org/injected"},
                    )
                }
            ),
        )
        self.fetch.side_effect = [
            TimeoutError(),
            json.dumps(exported).encode(),
            b"not pdf",
            PDF,
        ]
        log, data = deposits.read_deposit("88", self.fetch)
        self.assertEqual(log["metadata"], "JSON export")
        self.assertEqual(
            log["pdf"]["url"], "https://zenodo.org/records/88/files/a%20paper.pdf"
        )
        self.assertEqual(log["pdf"]["excerpt"], "Opening text")
        self.assertNotIn("error", log)
        self.assertNotIn("example.org", str(self.fetch.call_args_list))
        summary = novelty.summary(
            dict(
                gaps=[],
                x_mode="test",
                decision="review",
                hits=[],
                queries={"Zenodo": [log]},
                spec=self.spec,
            )
        )
        self.assertEqual(summary["papers"][0]["opening"], "Opening text")

    def test_datacite_metadata_does_not_mask_bad_pdf(self):
        meta = dict(
            data=dict(
                id="10.5281/zenodo.88", attributes=dict(titles=[dict(title=TITLE)])
            )
        )
        files = dict(
            entries=[
                dict(key="../test.pdf", size=10),
                dict(key="test.pdf", size=len(PDF), checksum="md5:wrong"),
            ]
        )
        self.fetch.side_effect = [
            TimeoutError(),
            TimeoutError(),
            json.dumps(meta),
            json.dumps(files),
            PDF,
            PDF,
        ]
        log, data = deposits.read_deposit("88", self.fetch)
        self.assertEqual(log["metadata"], "DataCite DOI")
        self.assertIn("error", log)
        self.assertNotIn("pdf", log)
        self.assertNotIn("../", str(self.fetch.call_args_list))
        with self.assertRaises(ValueError):
            deposits.read_deposit("123/other", self.fetch)

    def test_zenodo_history_recovers_when_datacite_is_unavailable(self):
        def lookup(base, params, token=None):
            if "datacite.org" in base:
                raise TimeoutError()
            if base.endswith("/versions"):
                return json.dumps(
                    {
                        "hits": {
                            "hits": [
                                {"id": 25035834, "conceptrecid": 25035833},
                                {"id": 500, "conceptrecid": 25035833},
                                {"id": 901, "conceptrecid": 990},
                            ]
                        }
                    }
                ).encode()
            if base.endswith("/records/500"):
                return json.dumps(
                    dict(
                        id=500,
                        conceptrecid=25035833,
                        metadata=dict(title="Earlier bound"),
                        files=[dict(key="proof.pdf", size=len(PDF))],
                    )
                ).encode()
            return response(base, params, token)

        self.fetch.side_effect = lookup
        report = novelty.scan(self.spec)
        self.assertIn("datacite.org", report["gaps"])
        self.assertEqual(
            [r["record"] for r in report["queries"]["Zenodo"] if r.get("pdf")],
            ["25035834", "500"],
        )
        self.assertNotIn("/records/901", str(self.fetch.call_args_list))

    def test_explicit_followups_get_direct_openalex_lookup(self):
        spec = novelty.plan(RAMSEY)
        report = novelty.scan(spec)
        self.assertEqual(
            report["queries"]["OpenAlex"][-1]["terms"], ["2607.17831", "2609.00944"]
        )
        filters = [
            c.args[1]["filter"]
            for c in self.fetch.call_args_list
            if "filter" in c.args[1]
        ]
        self.assertEqual(
            filters,
            [
                "doi:https://doi.org/10.48550/arxiv.2607.17831|https://doi.org/10.48550/arxiv.2609.00944"
            ],
        )
        self.assertEqual(spec["queries"][-1], ["2607.17831"])
