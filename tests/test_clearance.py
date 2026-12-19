"""Local pipeline checks with fixed registry rows and review receipts."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from math_harness import literature, novelty, performance, prompts, sources
from math_harness.common import digest, encode, write
from math_harness.config import Config
from math_harness.director import Run
from tests.test_literature import EVIDENCE, rerun


class Clearance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = Run(Config(root=Path(tmp.name)), "job", "Erdős #1082(i)")
        self.spec = novelty.plan(self.job.topic)
        self.target = dict(
            identity="Erdős #1082(i)",
            statement="Exact statement",
            primary="https://example.org/1082",
        )

    def test_identity_is_not_equivalence(self):
        a = sources.reference(
            "https://arxiv.org/pdf/2301.12345v1.pdf", spec=self.spec, statement="x > 1"
        )
        b = sources.reference(
            "arXiv:2301.12345v2",
            spec=novelty.plan("Erdős #1082(ii)"),
            statement="x ≥ 1",
        )
        self.assertEqual(a["publication"], b["publication"])
        self.assertEqual((a["version"], a["number"], a["part"]), ("v1", "1082", "i"))
        self.assertEqual((b["version"], b["part"]), ("v2", "ii"))
        self.assertNotEqual(a["statement"], b["statement"])
        self.assertNotEqual(
            sources.identity("2301.12345v1#3(i)"),
            sources.identity("2301.12345v2#3(ii)"),
        )

    def test_same_title_different_doi_and_versions(self):
        urls = [
            "https://doi.org/10.5281/zenodo.12",
            "https://zenodo.org/records/12",
            "https://doi.org/10.5281/zenodo.13",
            "https://doi.org/10.1234/other",
            "https://arxiv.org/abs/2301.12345v1",
            "https://arxiv.org/abs/2301.12345v2",
        ]

        def lookup(source, terms):
            return (
                [novelty.hit("Same title", url, "", "") for url in urls]
                if source == "OpenAlex"
                else []
            )

        hits = novelty.scan(self.spec, replay=lookup)["hits"]
        self.assertEqual({h["url"] for h in hits}, set(urls[1:]))
        self.assertEqual(len(hits), 5)

    def test_reordered_conjunctions_and_revision_change(self):
        def scan(terms, version):
            return novelty.scan(
                dict(self.spec, queries=[terms]), store=self.job.store, revision=version
            )

        with patch.object(novelty, "search", return_value=[]) as search:
            scan(["root", "graph"], "v1")
            result = scan(["graph", "root"], "v1")
            self.assertEqual(
                {k for k, v in result["queries"].items() if v[0]["cached"]},
                {"Zenodo", "DataCite", "Hexagon"},
            )
            self.assertEqual(search.call_count, 9)
            scan(["graph", "root"], "v2")
            self.assertEqual(search.call_count, 15)

    def test_reclassified_collision_survives_failed_retry(self):
        row = novelty.hit(
            "Solution of Erdős #1082(i)", "https://example.org/proof", "", ""
        )
        spec = dict(self.spec, queries=[["Erdős", "1082"]])

        def lookup(source, terms):
            return [row] if source == "OpenAlex" else []

        with patch.object(novelty, "search", side_effect=lookup):
            first = novelty.scan(dict(spec, part="ii"), store=self.job.store)
        self.assertEqual(first["decision"], "review")
        with patch.object(novelty, "search", side_effect=TimeoutError) as retry:
            second = novelty.scan(spec, store=self.job.store)
        self.assertEqual(retry.call_count, 1)
        self.assertEqual(second["decision"], "possible_prior")
        self.assertIn("openalex.org", second["gaps"])

    def test_historical_scope_policy_cannot_be_upgraded_by_replay(self):
        old = dict(results=EVIDENCE["results"], omitted=0)
        raw = rerun()
        original = encode([raw, old])
        saved = literature.decide(raw, old)
        comparison = literature.comparison_replay(raw, old, None, saved)
        self.assertEqual(
            comparison,
            dict(
                policy=1,
                decision="uncertain",
                reevaluation=dict(policy=2, decision="clear"),
            ),
        )
        self.assertEqual(original, encode([raw, old]))
        self.assertEqual(literature.decide(raw, old), saved)

    def test_fallback_parity_and_tampered_summary(self):
        def lookup(source, terms):
            if source.startswith("GitHub"):
                raise TimeoutError
            return []

        report = novelty.scan(self.spec, replay=lookup)
        public = novelty.summary(report)
        self.assertEqual(public["required_fallbacks"], ["site:github.com"])
        output = dict(rerun(), search_log="website:github.com site:github.com.invalid")
        for step in ("before", "renew-1", "refresh-2"):
            with self.subTest(step=step):
                data = dict(target=self.target, public_search=public)
                folder = self.job.dir
                write(
                    folder / f"novelty-{step}.json",
                    dict(result=report, digest=digest(encode(report))),
                )
                prompt = "Input data\n" + encode(data)
                write(folder / f"{step}.prompt.txt", prompt)
                packet = dict(
                    step=step,
                    role="priority",
                    output=output,
                    output_hash=digest(encode(output)),
                    prompt_hash=digest(prompt),
                )
                self.job.records[step] = packet
                live = literature.decide(output, public=report)
                self.assertEqual(live["decision"], "uncertain")
                self.assertEqual(literature.restore(self.job, step, self.target), live)
                replay = performance.retrieval(folder, {step: packet}, [])
                self.assertEqual(replay["clearance"][step]["decision"], "uncertain")
                with self.assertRaisesRegex(ValueError, "public evidence"):
                    literature.replay(
                        folder,
                        step,
                        packet,
                        dict(data, public_search=dict(public, gaps=[])),
                    )
        self.assertEqual(
            literature.decide(
                dict(output, search_log="site:github.com no result"), public=report
            )["decision"],
            "clear",
        )

    def test_refresh_delivers_unranked_titles_and_replays_saved_evidence(self):
        job = self.job
        titles = [
            "A cone multiplier conjecture in every dimension",
            "Core-shell inversion by a generalized quotient",
        ]
        hits = [
            dict(
                url=f"https://doi.org/10.5281/zenodo.{i}",
                title=title,
                score=0,
                abstract="Not needed " * 200,
                scope_hint="private classification",
            )
            for i, title in enumerate(titles, 1)
        ]
        report = dict(
            inline_policy=4, decision="review", hits=hits, gaps=[], spec=self.spec
        )
        public = novelty.summary(report)
        self.assertFalse(public["leads"])
        job.initial_review = "before"
        literature.prepare(job, "before", self.target, report)
        job.records["before"] = dict(
            output=dict(closest="earlier judgment", limits="earlier limits")
        )
        with (
            patch.object(job, "screen_sources", return_value=report),
            patch.object(job, "ask", return_value=rerun()) as ask,
        ):
            job.literature_review("refresh", self.target)
        data = ask.call_args.kwargs
        request = prompts.prepare(job, "refresh", "priority", None, data)
        evidence = data["prior_evidence"]
        self.assertEqual(evidence["results"], [])
        self.assertEqual(
            evidence["changes"]["initial_sources"],
            [dict(url=h["url"], title=h["title"]) for h in hits],
        )
        for title in titles:
            self.assertIn(title, request.message)
        for private in (
            "earlier judgment",
            "earlier limits",
            "private classification",
            "Not needed",
        ):
            self.assertNotIn(private, request.message)
        with patch.object(literature, "refresh_citations", side_effect=AssertionError):
            self.assertEqual(
                literature.prepare(job, "refresh", self.target, report), evidence
            )

    def test_refresh_excerpts_respect_aliases_versions_and_inline_context(self):
        doi = "https://doi.org/10.5281/zenodo.17"
        url = "https://zenodo.org/records/17"
        paper = "https://arxiv.org/abs/2501.12345"
        old = [
            dict(url=doi, title="Notes"),
            dict(url=paper + "v1", title="Notes"),
            dict(url="https://example.org/a", title="Previous title"),
            dict(url="https://example.org/b", title="Full title"),
            dict(url="https://example.org/c"),
            dict(url="https://example.org/d"),
        ]
        fresh = [
            dict(url=url, title="Notes", abstract="Public text " * 100),
            dict(url=paper + "v2", title="Notes", abstract="Wrong version"),
            dict(url=old[2]["url"], title="Revised title", abstract="Revised abstract"),
            dict(old[3], abstract="Already supplied"),
        ]
        rows = literature.refresh_citations(
            old, dict(hits=fresh), dict(leads=[fresh[-1]])
        )
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["url"], doi)
        self.assertTrue(rows[0]["current_excerpt"].startswith("Public text"))
        self.assertLessEqual(len(rows[0]["current_excerpt"]), 240)
        self.assertEqual(rows[1], old[1])
        self.assertEqual(
            rows[2],
            dict(
                old[2],
                current_title="Revised title",
                current_excerpt="Revised abstract",
            ),
        )
        self.assertEqual(rows[3], dict(url=old[3]["url"]))
        self.assertEqual(rows[4], old[4])

    def test_local_screen_veto_precedes_review(self):
        report = dict(
            decision="possible_prior",
            hits=[dict(flagged=True, url="https://example.org/claim")],
        )
        with (
            patch.object(self.job, "screen_sources", return_value=report),
            patch.object(self.job, "ask", side_effect=AssertionError),
        ):
            self.assertEqual(
                self.job.literature_review("refresh", self.target)["decision"],
                "uncertain",
            )

    def test_version_change_prevents_topic_reuse(self):
        self.job.topic = "Brown and Cameron, Independence Roots of Graphs and Trees, Conjecture 4.4, arXiv:1812.09775v1"
        original = novelty.plan(self.job.topic)
        self.job.novelty["topic"] = dict(spec=original, inline_policy=3)
        target = dict(
            identity="arXiv:1812.09775#Conjecture-4.4",
            statement="For every tree of even order, bound each root.",
            primary="https://arxiv.org/pdf/1812.09775v2",
        )
        with patch.object(
            self.job, "screen_sources", return_value=dict(decision="insufficient")
        ) as scan:
            self.assertEqual(
                self.job.literature_review("before", target)["decision"], "uncertain"
            )
        self.assertEqual(scan.call_args.args[1]["revision"], "1812.09775v2")

    def test_clearance_age_includes_the_earliest_screen(self):
        self.job.records["before"] = dict(epoch=500)
        write(self.job.dir / "novelty-topic.json", dict(epoch=100))
        write(self.job.dir / "novelty-before.json", dict(epoch=200))
        self.assertEqual(literature.clearance_epoch(self.job, "before"), 100)
        self.job.records["renew-1"] = dict(epoch=900)
        write(self.job.dir / "novelty-renew-1.json", dict(epoch=850))
        self.assertEqual(literature.clearance_epoch(self.job, "renew-1"), 850)
