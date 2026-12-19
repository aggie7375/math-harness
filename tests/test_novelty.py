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

import harness
from math_harness import deposits, fixture, novelty
from math_harness.director import Config, Run

PDF = b"%PDF-1.4\n%%EOF"
RAMSEY = "Huang, Zhang and Chen, A note on tree-cycle Ramsey numbers, arXiv:2607.17831v1, Conjecture 1. Check arXiv:2609.00944."
TOPIC = "Brown and Cameron, Maximum Modulus of Independence Roots of Graphs and Trees, Conjecture 4.4, arXiv:1812.09775v1"
TITLE = "Sharp coefficient bounds and the unique extremal independence-root trees"
BODY = "We settle Brown–Cameron, Conjecture 4.4 for all even orders."
URL = "https://doi.org/10.5281/zenodo.25035834"
PR = "https://github.com/aliromman/math/pull/25"


def response(base, params, token=None):
    if base == "https://hexagonmath.org/api/v1/works":
        return b'{"works":[]}'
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
                    "OPENALEX_API_KEY": "",
                    "MATH_HARNESS_GITHUB_TOKEN": "",
                },
            )
        )
        stack.enter_context(
            patch("math_harness.deposits.read_excerpt", return_value="Opening text")
        )
        self.fetch = stack.enter_context(
            patch("math_harness.novelty.fetch", side_effect=response)
        )
        self.spec = novelty.plan(TOPIC)

    def test_discovery_and_doi_followup(self):
        r = novelty.scan(self.spec)
        self.assertEqual(r["decision"], "possible_prior")
        self.assertFalse(r["gaps"])
        self.assertEqual(
            set(r["queries"]),
            set(novelty.DOMAINS),
        )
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

    def test_hexagon_versioned_claim_and_query_limits(self):
        work = dict(
            id="hexagon:2612.01234v2",
            title=TITLE,
            abstract=BODY,
            publishedAt="2026-12-19T03:23:10Z",
        )
        self.fetch.side_effect = None
        self.fetch.return_value = json.dumps(dict(works=[work])).encode()

        def lookup(source, terms):
            return novelty.search(source, terms) if source == "Hexagon" else []

        report = novelty.scan(self.spec, replay=lookup)
        self.assertEqual(report["decision"], "possible_prior")
        self.assertEqual(report["hexagon"], "searched")
        (article,) = report["hits"]
        self.assertEqual(article["url"], "https://hexagonmath.org/abs/2612.01234v2")
        self.assertEqual(article["date"], "2026-12-19")
        self.assertEqual(article["sources"], ["Hexagon"])
        self.assertEqual(
            [c.args[1]["q"] for c in self.fetch.call_args_list],
            ["Cameron", "independence roots", "1812.09775"],
        )
        self.assertTrue(
            all(c.args[1]["limit"] == 15 for c in self.fetch.call_args_list)
        )
        self.assertEqual(
            list(novelty.hexagon_queries(dict(queries=[["a" + "é" * 30]]))),
            [["a" + "é" * 23]],
        )

    def test_hexagon_refresh_and_independent_identifier(self):
        job = Run(Config(root=self.root, profile="economy"), "hexrefresh", TOPIC)
        row = novelty.hit(TITLE, "https://hexagonmath.org/abs/2612.01234v1", BODY, "")
        spec = dict(self.spec, followups=["2612.01234"])
        self.assertEqual(
            novelty.classify(row, spec)["score"],
            novelty.classify(row, self.spec)["score"],
        )
        with patch.object(novelty, "search", return_value=[]) as search:
            self.assertEqual(
                novelty.screen_stage(job, "before", spec)["decision"], "review"
            )
            search.side_effect = lambda source, terms: (
                [row] if source == "Hexagon" else []
            )
            final = novelty.screen_stage(job, "refresh", spec)
        self.assertEqual(final["decision"], "possible_prior")
        self.assertEqual(final["hits"][0]["sources"], ["Hexagon"])

    def test_hexagon_supplemental_coverage(self):
        for payload in (b'{"works":{}}', b'{"works":[{"id":"invalid"}]}'):
            self.fetch.side_effect = None
            self.fetch.return_value = payload

            def lookup(source, terms):
                return novelty.search(source, terms) if source == "Hexagon" else []

            report = novelty.scan(self.spec, replay=lookup)
            self.assertEqual(report["decision"], "review")
            self.assertEqual(novelty.summary(report)["hexagon"], "incomplete")
            self.assertFalse(novelty.fallback_queries(report))
            self.assertEqual(report["queries"]["Hexagon"][0]["failure_kind"], "format")

        def outage(source, terms):
            if source in ("Zenodo", "DataCite"):
                raise TimeoutError()
            return []

        self.assertEqual(
            novelty.scan(self.spec, replay=outage)["decision"], "insufficient"
        )
        del report["hexagon"]
        self.assertNotIn("hexagon", novelty.summary(report))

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

    def test_numbered_subpart_locators(self):
        for text, expected in [
            ("Erdős #1082(i). Part (ii) is different.", "i"),
            ("https://www.erdosproblems.com/1082 part (II)", "ii"),
            ("Erdős Problem 1082 (part ii)", "ii"),
            ("Part (iii) of Erdős Problem #1082", "iii"),
            ("erdos_1082.parts.i", "i"),
            ("erdos:1082#part-i", "i"),
            ("erdosproblems:1082/ii", "ii"),
            ("#1082(ii)", "ii"),
            ("arXiv:2401.12345#Question-2.5/b", "b"),
            ("Conjecture 2.5b", "b"),
            ("Problem 12 Part 2", "2"),
            ("Problem 12. Compare with part (ii).", None),
            ("Question 1.2(a) and (b)", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(novelty.plan(text).get("part"), expected)

    def test_subpart_scope_does_not_transfer(self):
        spec = novelty.plan("Erdős Problem #1082(i)")
        for text in [
            "Counterexample to Erdős #1082(ii)",
            "Erdős Problem 1082 Part II solved",
            "Proof of part (ii) of Erdős problem #1082",
            "Formalized erdos_1082.parts.ii",
            "Proof of Erdos-1082-part-ii-lean4",
            "Proof of erdosproblems.com/1082#part-ii",
        ]:
            with self.subTest(text=text):
                hit = novelty.hit(text, "https://example.org/paper", "", "")
                result = novelty.classify(hit, spec)
                self.assertFalse(result["flagged"])
                self.assertEqual(result["scope_hint"], "other_part")
                self.assertTrue(novelty.classify(hit, dict(spec, part="ii"))["flagged"])
        for text in [
            "Proof of both parts of Erdős #1082",
            "Erdős #1082(i) solved",
            "Counterexample to Erdős Problem #1082 part (i) for n ≤ 7",
        ]:
            self.assertTrue(
                novelty.classify(novelty.hit(text, URL, "", ""), spec)["flagged"], text
            )
        for text in [
            "Proof of Erdős #1082",
            "Erdős problem 1082: (i) is open, (ii) proved",
            "Erdős #1082(i) discussed, (ii) solved",
            "Erdős Problem 1082(i) is unsolved. Part ii is proved.",
            "Erdős #1082(i) proof for n ≤ 7",
            "Formalized erdos_1082.parts.i.R1.H2",
            "Proof of Erdős #10820(i)",
            "Erdős #1082(i) proved for part (ii)",
        ]:
            self.assertFalse(
                novelty.classify(novelty.hit(text, URL, "", ""), spec)["flagged"], text
            )
        parent = novelty.plan("Erdős Problem #1082")
        self.assertFalse(
            novelty.classify(
                novelty.hit("Proof of Erdős #1082(ii)", URL, "", ""), parent
            )["flagged"]
        )

    def test_article_parts_and_summary(self):
        a = novelty.plan("Brown and Cameron, Conjecture 4.4(a), arXiv:1812.09775")
        b = novelty.plan("Brown and Cameron, Conjecture 4.4(b), arXiv:1812.09775")
        self.assertEqual(a["queries"], b["queries"])
        frozen = dict(
            identity="arXiv:1812.09775#Conjecture-4.4/b",
            statement="Brown and Cameron, Conjecture 4.4(b)",
            primary="https://arxiv.org/abs/1812.09775",
        )
        self.assertEqual(novelty.target_plan(frozen, dict(spec=a))["part"], "b")
        self.assertEqual(novelty.discovery_plan(frozen)["part"], "b")
        for text in [
            "Brown and Cameron, Conjecture 4.4b solved",
            "Proof of Brown and Cameron, Conjecture 4.4(b)",
        ]:
            hit = novelty.hit(text, URL, "", "")
            self.assertTrue(novelty.classify(hit, b)["flagged"])
            other = novelty.classify(hit, a)
            self.assertFalse(other["flagged"])
            result = novelty.summary(
                dict(spec=a, hits=[other], decision="review", gaps=[])
            )
            self.assertEqual(result["target_part"], "a")
            self.assertEqual(result["leads"][0]["part_comparison"]["observed"], ["b"])

    def test_live_target_stops_before_any_model_or_meter(self):
        job = Run(Config(root=self.root, usage_cap=15), "test", TOPIC)
        with (
            patch("math_harness.director.agent") as agent,
            patch("math_harness.meter.read_window") as read,
        ):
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
            if source == "GitHub issues":
                raise TimeoutError()
            return []

        with (
            patch("math_harness.novelty.search", side_effect=down),
            patch.object(
                job, "ask", return_value=fixture.respond("before", "priority")
            ) as ask,
        ):
            self.assertEqual(
                job.literature_review("before", target)["decision"], "uncertain"
            )
            self.assertIn("github.com", ask.call_args.kwargs["public_search"]["gaps"])
            ask.return_value["search_log"] += " site:github.com Brown Cameron"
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
        self.assertEqual(
            set(r["gaps"]), set(novelty.DOMAINS.values()) - {"hexagonmath.org"}
        )
        self.assertNotIn("secret", json.dumps(r))
        self.assertEqual(self.fetch.call_count, len(novelty.DOMAINS))
        self.fetch.reset_mock()
        self.assertEqual(
            novelty.scan(self.spec, time.monotonic())["decision"], "insufficient"
        )
        self.fetch.assert_not_called()

    def test_cache_integrity_and_expiration(self):
        path = self.root / "cache.json"
        expected = novelty.screen(path, self.spec)
        self.fetch.reset_mock()
        self.assertEqual(expected, novelty.screen(path, self.spec))
        self.fetch.assert_not_called()
        with (
            patch("math_harness.novelty.time.time", return_value=time.time() + 14401),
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
                self.assertIn("hexagonmath.org", message)
            return fixture.respond(
                step, job.store.report("late")["records"][-1]["role"]
            )

        with patch("math_harness.novelty.search", return_value=[]):
            clear = novelty.scan(self.spec)
        conflict = novelty.scan(self.spec)
        with (
            patch("math_harness.novelty.scan", side_effect=[clear, conflict]),
            patch("math_harness.director.agent", side_effect=agent),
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
            "math_harness.deposits.read_deposit",
            side_effect=lambda n, *a: ({"record": n}, None),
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
                decision="review",
                hits=[],
                queries={"Zenodo": [log]},
                spec=self.spec,
            )
        )
        self.assertEqual(summary["papers"][0]["local_text"], "Opening text")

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
            [r["record"] for r in report["queries"]["Zenodo"] if r.get("record")],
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

    def test_restatement_uses_locator_without_names_or_number_in_prose(self):
        spec = novelty.plan(RAMSEY)
        target = dict(
            statement="For every odd integer m and every finite simple connected acyclic graph, compare with a simple cycle.",
            primary="https://arxiv.org/pdf/2607.17831v1#page=2",
        )
        for suffix in ("#Conjecture-1", "#Conjecture_1", "#1", "#Conjecture-1/a"):
            with self.subTest(suffix=suffix):
                frozen = dict(target, identity="arXiv:2607.17831" + suffix)
                expected = dict(spec, part="a") if suffix.endswith("/a") else spec
                self.assertEqual(novelty.target_plan(frozen, dict(spec=spec)), expected)
        for other in ("arXiv:2607.17831#Conjecture-2", "arXiv:2609.00944#Conjecture-1"):
            self.assertNotEqual(
                novelty.target_plan(dict(target, identity=other), dict(spec=spec)), spec
            )

    def test_restricted_results_do_not_block_the_full_problem(self):
        subject = "Brown and Cameron's Conjecture 4.4"
        for body in (
            f"We prove {subject} for sufficiently large orders.",
            f"A partial solution to {subject}.",
            f"We prove {subject} for n ≤ 30.",
            f"We prove {subject} for planar graphs.",
            f"We prove {subject} for trees of diameter at most five.",
            f"We prove a special case of {subject}.",
            f"We do not prove {subject}.",
            f"We give a conditional proof of {subject}.",
        ):
            row = novelty.hit("Trees", URL, body, "")
            self.assertFalse(novelty.classify(row, self.spec)["flagged"], body)
        for body in (
            f"We prove {subject} in full.",
            f"A counterexample to {subject} with n ≤ 30.",
        ):
            self.assertTrue(
                novelty.classify(novelty.hit("Trees", URL, body, ""), self.spec)[
                    "flagged"
                ]
            )
        self.assertEqual(
            novelty.clean("<p>For n < 8 and m > 4</p>"), "For n < 8 and m > 4"
        )

    def test_abstract_alone_stops_without_pdf_or_worker(self):
        def search(source, terms):
            return [novelty.hit(TITLE, URL, BODY, "")] if source == "DataCite" else []

        job = Run(Config(root=self.root), "solved", TOPIC)
        with (
            patch("math_harness.novelty.search", side_effect=search),
            patch("math_harness.director.agent") as agent,
        ):
            self.assertEqual(job.run(), "uncertain")
            agent.assert_not_called()
        self.assertEqual(job.novelty["topic"]["decision"], "possible_prior")
        self.assertFalse(
            any("/files" in call.args[0] for call in self.fetch.call_args_list)
        )

    def test_inline_abstract_handoff_and_fresh_review(self):
        limited = "We prove Brown and Cameron's Conjecture 4.4 only for n ≤ 60. The remaining orders are open."

        def lookup(base, params, token=None):
            if base.endswith("/issues"):
                return b'{"items":[]}'
            if base.endswith("/versions"):
                return response(base, params)
            if base.endswith("/25035834"):
                return json.dumps(
                    dict(id=25035834, metadata=dict(title=TITLE, description=limited))
                ).encode()
            if "openalex.org" in base:
                return b'{"results":[]}'
            if "datacite.org" in base:
                return json.dumps(
                    dict(
                        data=[
                            dict(
                                id="10.5281/zenodo.25035834",
                                attributes=dict(
                                    titles=[dict(title=TITLE)],
                                    descriptions=[
                                        dict(
                                            descriptionType="Other",
                                            description="Unrelated supplement",
                                        ),
                                        dict(
                                            descriptionType="Abstract",
                                            description=limited,
                                        ),
                                    ],
                                ),
                            )
                        ]
                    )
                ).encode()
            return response(base, params)

        self.fetch.side_effect = lookup
        job = Run(Config(root=self.root, workers=1), "handoff", TOPIC)
        seen = []

        def agent(message, contract, route, timeout, web, usage, monitor):
            usage.update(input_tokens=100, output_tokens=50)
            row = job.store.report("handoff")["records"][-1]
            role, step = row["role"], row["step"]
            self.assertIn(f"Your assigned role is {role}.", message)
            self.assertEqual(web, role in ("scout", "priority", "referee"))
            self.assertIn(
                "Public web search is "
                + ("enabled and authorized" if web else "disabled"),
                message,
            )
            if role in ("scout", "priority"):
                data = json.loads(message.split("Input data\n")[-1])
                evidence = data["public_search"]
                self.assertEqual(evidence["gaps"], [])
                self.assertIn(limited, [x.get("abstract") for x in evidence["leads"]])
                self.assertNotIn("Unrelated supplement", message)
                seen.append(step)
            if role == "priority":
                refs = data["prior_evidence"]["results"]
                self.assertEqual(len(refs), 1)
                return dict(
                    fixture.respond(step, role),
                    closest=limited,
                    assessment=dict(
                        coverage="partial",
                        covered="orders through 60",
                        remaining="orders above 60",
                        conflicts="none",
                        comparisons=[
                            dict(
                                id=refs[0]["id"],
                                effect="partial",
                                implication="Only for n ≤ 60. This leaves all larger orders open.",
                            )
                        ],
                        additional=[],
                    ),
                )
            if role == "worker" and step == "branch0-1":
                self.assertIn("prior_claims_to_verify", message)
                self.assertIn(limited, message)
            if role == "scout":
                return dict(
                    fixture.respond(step, role),
                    identity="arXiv:1812.09775#Conjecture-4.4",
                    statement="For every tree of even order, bound each root.",
                    primary="https://arxiv.org/pdf/1812.09775v1",
                )
            return fixture.respond(step, role)

        with (
            patch("math_harness.director.agent", side_effect=agent),
            patch("math_harness.novelty.scan", wraps=novelty.scan) as scan,
        ):
            self.assertEqual(job.run(), "human_review")
            self.assertEqual(scan.call_count, 2)  # Original and independent refresh
        self.assertEqual(seen, ["screen", "before", "refresh"])
        self.assertFalse(any("/files" in c.args[0] for c in self.fetch.call_args_list))

    def test_missing_abstract_supplies_local_pdf_text(self):
        def search(source, terms):
            return (
                [novelty.hit("Brown and Cameron Conjecture 4.4", URL, "", "")]
                if source == "OpenAlex"
                else []
            )

        def lookup(base, params, token=None):
            if base.endswith("/25035834"):
                return json.dumps(
                    dict(
                        id=25035834,
                        metadata=dict(title=TITLE),
                        files=[dict(key="proof.pdf", size=len(PDF))],
                    )
                ).encode()
            return response(base, params)

        self.fetch.side_effect = lookup
        with patch("math_harness.novelty.search", side_effect=search):
            r = novelty.scan(self.spec)
        self.assertEqual(r["decision"], "review")
        self.assertEqual(novelty.summary(r)["papers"][0]["local_text"], "Opening text")

    def test_long_abstract_preserves_scope_at_end(self):
        text = "Initial result. " + "Methods. " * 600 + "Only for diameter two."
        h = dict(title="Study", url=URL, score=5, abstract=text)
        summary = novelty.summary(
            dict(gaps=[], decision="review", hits=[h], spec=self.spec)
        )
        row = summary["leads"][0]
        self.assertTrue(row["truncated"])
        self.assertTrue(row["abstract"].endswith("Only for diameter two."))
        self.assertLessEqual(len(row["abstract"]), 1800)
