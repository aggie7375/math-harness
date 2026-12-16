"""Offline acceptance, cost and recovery tests for staged research."""

import contextlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from math_harness import costs, discovery, fixture, meter, novelty, scouting
from math_harness.director import Config, Run
from math_harness.runtime import Pause, write
from tests.test_profiles import MODEL, answer, candidate, priority, scout


def lead(key="training#1"):
    item = candidate(key, 20)
    return {k: item[k] for k in scouting.BASE}


def assessment(i):
    c = candidate(str(i), 20)
    return dict(index=i, **{k: c[k] for k in scouting.DETAIL})


class Discovery(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.search = stack.enter_context(patch("math_harness.novelty.search", return_value=[]))
        stack.enter_context(patch("math_harness.director.agent", side_effect=self.worker))
        self.events = []
        self.batch = scout(lead())
        self.fix = {"primary": lead()["primary"]}
        self.scores = None

    def worker(self, prompt, schema, route, timeout, web, usage, monitor=None):
        role = prompt.split("Your assigned role is ")[1].split(".")[0]
        data = json.loads(prompt.split("Input data\n")[-1])
        self.events.append((role, data))
        self.assertEqual(web, role in ("scout", "priority", "referee"))
        usage.update(
            input_tokens=1000,
            cached_input_tokens=500,
            output_tokens=100,
            reasoning_output_tokens=27,
            web_search_calls=int(web),
        )
        if role == "scout":
            self.assertIn(
                "pattern",
                schema["properties"]["candidates"]["items"]["properties"]["primary"],
            )
            return self.batch
        if role == "assessor":
            return dict(
                assessments=self.scores
                or [assessment(i) for i in range(len(data["leads"]))]
            )
        if role == "discovery_repair":
            return dict(decision="correct", patch=self.fix)
        if role == "worker":
            return answer()
        if role == "priority" and data.get("prior_evidence", {}).get("results"):
            # The supplied sibling claim is now a required comparison.
            (prior,) = data["prior_evidence"]["results"]
            self.assertEqual(prior["statement"], "Part (ii) was disproved.")
            return dict(
                priority(),
                assessment=dict(
                    coverage="none",
                    covered="none",
                    remaining="All of part (i)",
                    conflicts="none",
                    comparisons=[
                        dict(
                            id=prior["id"],
                            effect="unrelated",
                            implication="The pinned-point disproof addresses only part (ii).",
                        )
                    ],
                    additional=[],
                ),
            )
        if role == "priority":
            return priority()
        return fixture.respond(role, role)

    def job(self, name="a", topic="open questions", **kwargs):
        return Run(
            Config(root=self.root, profile="economy", model=MODEL, **kwargs),
            name,
            topic,
        )

    def roles(self):
        return [role for role, _ in self.events]

    def test_mixed_batch_with_duplicates(self):
        one = lead("ArXiv:2401.12345v1#1")
        other = dict(
            one, identity=" 2401.12345V2 #1 ", primary="[link](" + one["primary"] + ")"
        )
        bad = dict(one, identity="b", primary="https://a.org/p more")
        r = scouting.inspect(scout(one, other, bad))
        self.assertEqual(r["accepted"]["candidates"], [one])
        self.assertEqual({e["code"] for e in r["errors"]}, {"duplicate", "invalid_url"})
        self.assertEqual([c["valid"] for c in r["checks"]], [True, False, False])
        self.assertNotEqual(
            scouting.identity(one["identity"]), scouting.identity("2401.12345#2")
        )

    def test_conflicts_quarantined_even_when_sibling_malformed(self):
        a = lead()
        b = dict(a, statement="opposite claim", primary="not a source")
        result = scouting.inspect(scout(a, b, lead("different")))
        self.assertEqual(result["accepted"]["candidates"], [lead("different")])
        self.assertEqual(sum(e["code"] == "conflict" for e in result["errors"]), 2)
        self.assertIsNone(scouting.inspect(scout(a, lead("b")), exact=True)["accepted"])
        self.assertIsNone(scouting.inspect(dict(scout(a), decision="skip"))["accepted"])

    def test_exact_locator_rejects_substitution(self):
        self.batch = scout(
            candidate("arXiv:2601.12345#Conjecture-9", 20), scope="exact"
        )
        job = self.job(topic="arXiv:2601.12345 Conjecture 4")
        with self.assertRaises(Pause):
            job.run()
        self.assertEqual(self.roles(), ["scout"])
        self.assertEqual(
            discovery.replay(job.dir / "attempts/1.json")["errors"][0]["code"],
            "target_mismatch",
        )

    def test_exact_sibling_reaches_review_but_same_part_stops(self):
        self.search.side_effect = lambda src, terms: (
            [
                novelty.hit(
                    "example/erdos-1082-part-ii-lean4",
                    "https://github.com/example/erdos-1082-part-ii-lean4",
                    "Erdos Problem #1082 Part ii formalized in Lean 4",
                    "",
                )
            ]
            if src == "GitHub repositories"
            else []
        )
        self.batch = scout(
            dict(
                candidate("erdos_1082.parts.i", 20),
                primary="https://www.erdosproblems.com/1082",
                statement="Erdős Problem #1082(i), distinct distances",
            ),
            scope="exact",
        )
        job = self.job(
            topic="Erdős Problem #1082(i), distinct distances. Part (ii) was disproved."
        )
        self.assertEqual(job.run(), "partial")
        self.assertEqual(self.roles()[:2], ["scout", "priority"])
        self.assertEqual(self.events[0][1]["locator"]["part"], "i")
        self.assertEqual(len(self.events[1][1]["prior_evidence"]["results"]), 1)
        self.assertIn("worker", self.roles())
        self.assertEqual(
            job.literature_review("refresh", job.target)["decision"], "clear"
        )
        for step in ("topic", "refresh"):
            self.assertEqual(job.novelty[step]["decision"], "review")
            self.assertEqual(job.novelty[step]["spec"]["part"], "i")
        self.assertEqual(self.events[1][1]["public_search"]["target_part"], "i")
        self.events.clear()
        other = self.job("b", topic="Erdős Problem #1082(ii), distinct distances")
        self.assertEqual(other.run(), "uncertain")
        self.assertEqual(other.novelty["topic"]["decision"], "possible_prior")
        self.assertEqual(self.roles(), [])

    def test_exact_subpart_cannot_be_dropped_or_switched(self):
        for index, (key, statement) in enumerate(
            [
                ("erdos_1082.parts.ii", "the other question"),
                ("erdos#1082", "the parent"),
                ("erdos_1082.parts.i", "Erdős #1082(ii)"),
            ]
        ):
            self.events.clear()
            self.batch = scout(
                dict(
                    candidate(key, 20),
                    statement=statement,
                    primary="https://www.erdosproblems.com/1082",
                ),
                scope="exact",
            )
            job = self.job("wrong" + str(index), topic="Erdős Problem #1082(i)")
            with self.assertRaises(Pause):
                job.run()
            self.assertEqual(self.roles(), ["scout"])
            self.assertEqual(
                discovery.replay(job.dir / "attempts" / f"{index + 1}.json")["errors"][
                    0
                ]["code"],
                "target_mismatch",
            )

    def test_exact_no_assessment(self):
        self.batch = scout(
            candidate("arXiv:2601.12345#Conjecture-4", 80), scope="exact"
        )
        job = self.job(topic="arXiv:2601.12345 Conjecture 4")
        self.assertEqual(job.run(), "partial")
        self.assertNotIn("assessor", self.roles())
        self.assertTrue(job.selection["exact"])

    def test_url_fails_closed(self):
        for url in (
            "javascript:x",
            "https://host",
            "https://me@host/a",
            "https://a:bad/b",
            "https:///a",
            "https://x/a https://y/b",
        ):
            self.assertIsNone(scouting.plain_url(url))
        self.assertEqual(scouting.plain_url(" <https://a/b#2> "), "https://a/b#2")

    def test_invalid_response_kept_no_rediscovery(self):
        self.batch = scout(dict(lead(), primary="missing"))
        r = self.job()
        for job in (r, self.job()):
            with self.assertRaisesRegex(Pause, "No automatic rediscovery"):
                job.run()
        self.assertEqual(self.roles(), ["scout"])
        self.assertFalse((r.dir / "screen.json").exists())
        path = r.dir / "attempts/1.json"
        rejection = discovery.read(path)
        self.assertEqual(rejection["packet"]["usage"]["reasoning_output_tokens"], 27)
        self.assertEqual(
            discovery.replay(path)["errors"],
            [dict(index=0, field="primary", code="invalid_url")],
        )
        self.assertEqual(
            r.store.cost_rows()[0]["telemetry"]["uncached_input_tokens"], 500
        )
        self.assertIsNone(discovery.analytics(r.store)["total"]["usd_per_clearance"])
        rejection["packet"]["output"] = scout()
        write(path, rejection)
        with self.assertRaises(ValueError):
            discovery.replay(path)
        with self.assertRaisesRegex(Pause, "Changed discovery"):
            self.job().run()

    def test_repair_only_once_and_charged(self):
        self.batch = scout(dict(lead(), primary="Source " + lead()["primary"]))
        for _ in range(2):
            r = self.job()
            self.assertEqual(r.run(), "partial")
        self.assertEqual(
            self.roles(),
            ["scout", "discovery_repair", "assessor", "priority", "worker", "worker"],
        )
        self.assertEqual(self.events[1][1]["fields"], ["primary"])
        info = discovery.analytics(r.store)["total"]
        self.assertEqual((info["jobs"], info["cleared"], info["repairs"]), (1, 1, 1))
        self.assertEqual(info["known_usd"], 0.0528)
        self.assertEqual(info["uncached_input_per_valid_candidate"], 2000)

    def test_no_fabricated_link_or_second_repair(self):
        self.batch = scout(dict(lead(), primary="Source " + lead()["primary"]))
        self.fix = {"primary": "https://elsewhere.org/substitution"}
        for _ in range(2):
            with self.assertRaises(Pause):
                self.job().run()
        self.assertEqual(self.roles(), ["scout", "discovery_repair"])

    def test_repair_respects_cap(self):
        self.batch = scout(dict(lead(), primary="Source " + lead()["primary"]))
        with self.assertRaises(Pause):
            self.job(cap=1).run()
        self.assertEqual(self.roles(), ["scout"])
        self.assertEqual(self.job(cap=12).run(), "partial")
        self.assertEqual(self.roles().count("scout"), 1)

    def test_fresh_partial_and_explicit_exclusion(self):
        self.job().run()
        self.batch = scout(lead(), lead("other"), lead("fresh"))
        r = self.job("b", exclude_ids=["Other"])
        self.assertEqual(r.run(), "partial")
        scout_data = self.events[5][1]
        self.assertIn("training#1", scout_data["avoid_ids"])
        self.assertEqual([x["identity"] for x in self.events[6][1]["leads"]], ["fresh"])
        self.assertEqual(r.target["identity"], "fresh")

    def test_legacy_and_cooldown(self):
        r = self.job()
        write(
            r.cfg.home / ("a" * 64 + ".json"),
            dict(job="old", target=lead(), status="partial"),
        )
        discovery.remember(r, lead("x"), "out_of_band", 75)
        discovery.remember(r, lead("y"), "prior")
        other = self.job("other")
        self.assertEqual(
            discovery.history(other),
            {"x": "out_of_band", "y": "prior", "training#1": "partial"},
        )
        with patch("math_harness.discovery.time.time", return_value=time.time() + 15000):
            self.assertNotIn("x", discovery.history(other))
            self.assertIn("y", discovery.history(other))

    def test_batch_assessment_salvages_good_sibling(self):
        self.batch = scout(lead("a"), lead("b"), dict(lead("c"), primary="bad"))
        self.scores = [dict(assessment(0), family="bad"), assessment(1)]
        r = self.job()
        self.assertEqual(r.run(), "partial")
        self.assertEqual(self.roles().count("assessor"), 1)
        self.assertNotIn("discovery_repair", self.roles())
        self.assertEqual(r.target["identity"], "b")
        self.assertEqual(self.roles().count("priority"), 1)
        self.assertEqual(
            discovery.read(r.dir / "discovery.json")["rejected"][0]["identity"], "c"
        )

    def test_filtered_lead_is_never_assessed(self):
        with patch(
            "math_harness.novelty.scan",
            return_value=dict(decision="possible_prior", queries={}, gaps=[]),
        ):
            r = self.job()
            self.assertEqual(r.run(), "skipped")
        self.assertEqual(self.roles(), ["scout"])
        self.assertEqual(r.discovery["outcome"], "filtered")
        self.assertEqual(
            discovery.history(self.job("other"))["training#1"], "possible_prior"
        )

    def test_skip_included_in_clearance_cost_and_meter(self):
        self.batch = scout()
        window = dict(
            usedPercent=100, windowDurationMins=300, resetsAt=int(time.time() + 5000)
        )
        with patch("math_harness.meter.read_window", return_value=window) as read:
            r = self.job(measure_usage=True)
            self.assertEqual(r.run(), "skipped")
            self.assertEqual(read.call_count, 2)
        self.assertEqual(self.roles(), ["scout"])
        info = discovery.read(r.dir / "usage.json")["meter"]
        self.assertEqual(info["reason"], "saturated")
        self.assertIsNone(info["used_points"])
        self.batch = scout(lead())
        self.job("b").run()
        stats = discovery.analytics(r.store)["total"]
        self.assertEqual(stats["saturated"], 1)
        self.assertEqual(stats["usd_per_clearance"], 0.0628)

    def test_query_cache_expiry_integrity_and_independent_refresh(self):
        r = self.job()
        spec = novelty.plan("open questions")
        spec["queries"] = [["Some   terms"], ["some terms"]]
        n = len(novelty.DOMAINS)
        novelty.scan(spec, store=r.store)
        self.assertEqual(self.search.call_count, n)
        data = novelty.scan(spec, store=r.store)
        self.assertTrue(all(q[0]["cached"] for q in data["queries"].values()))
        r.screen_sources("refresh", spec)
        self.assertEqual(self.search.call_count, 2 * n)
        with r.store.db() as db:
            db.execute("UPDATE public_cache SET checksum='bad'")
        novelty.scan(spec, store=r.store)
        with patch("math_harness.novelty.time.time", return_value=time.time() + 14401):
            novelty.scan(spec, store=r.store)
        self.assertEqual(self.search.call_count, 4 * n)

    def test_no_cache_for_unavailable_services(self):
        r = self.job()
        spec = novelty.plan("open questions")
        spec["queries"] = [["query"]]
        self.search.side_effect = TimeoutError()
        self.assertEqual(novelty.scan(spec, store=r.store)["decision"], "insufficient")
        self.search.side_effect = None
        self.assertEqual(novelty.scan(spec, store=r.store)["decision"], "review")
        self.assertEqual(self.search.call_count, 2 * len(novelty.DOMAINS))

    def test_redacted_web_metadata(self):
        def event(i, q):
            return dict(
                type="item.completed",
                item=dict(
                    id=i,
                    type="web_search",
                    action=dict(queries=[q]),
                    results=[
                        dict(url="https://example.org/page?secret", text="hidden")
                    ],
                ),
            )

        usage = costs.codex_usage(
            "\n".join(
                map(
                    json.dumps,
                    [
                        event("1", "SOME  query"),
                        event("2", "some query"),
                        dict(
                            type="turn.completed",
                            usage=dict(output_tokens_details=dict(reasoning_tokens=4)),
                        ),
                    ],
                )
            ),
            True,
        )
        for term in ["SOME", "some query", "secret", "hidden"]:
            self.assertNotIn(term, json.dumps(usage))
        data = costs.observed([dict(telemetry=costs.telemetry(usage, True, None))])
        self.assertEqual(data["known_reasoning_tokens"], 4)
        self.assertEqual(data["repeated_queries"], 1)
        self.assertGreater(usage["search_receipts"][0]["result_bytes"], 0)

    def test_meter_headroom_reset_or_unavailable(self):
        start = dict(minutes=300, used=25, reset=10)
        self.assertEqual(
            meter.measurement(start, dict(start, used=27))["used_points"], 2
        )
        for end in (
            {},
            dict(start, reset=11),
            dict(start, used=24),
            dict(start, used=100),
        ):
            self.assertIsNone(meter.measurement(start, end)["used_points"])
