"""Local pipeline checks with fixed registry rows and review receipts."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from math_harness import literature, novelty, performance, sources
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
