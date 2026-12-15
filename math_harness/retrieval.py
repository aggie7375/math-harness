"""Offline registry replay through production queries, ranking and reviewer selection."""

import json

from math_harness import benchmarks, novelty
from math_harness.runtime import digest, encode


def strings(values):
    return isinstance(values, list) and all(
        isinstance(x, str) and x.strip() for x in values
    )


def query_key(source, terms):
    return source, tuple(" ".join(t.casefold().split()) for t in terms)


def score(case):
    topic, expected = case["topic"], case["expected"]
    if case.keys() - {
        "topic",
        "expected",
        "id",
        "statement",
        "offline",
        "insufficient",
        "responses",
        "flag",
    }:
        raise ValueError("Unexpected retrieval fields")
    offline = case.get("offline", [])
    if (
        not strings([topic, case["id"], case.get("statement", topic)])
        or not strings(expected)
        or len(set(expected)) != len(expected)
        or type(case["flag"]) is not bool
        or type(case.get("insufficient", False)) is not bool
        or not strings(offline)
        or set(offline) - novelty.DOMAINS.keys()
        or (case["flag"] and (not expected or case.get("insufficient")))
        or not isinstance(case["responses"], list)
    ):
        raise ValueError("Invalid retrieval labels")
    table = {}
    urls = set()
    for record in case["responses"]:
        source, terms = record["source"], record["terms"]
        if (
            source not in novelty.DOMAINS
            or not strings(terms)
            or not terms
            or not isinstance(record["hits"], list)
        ):
            raise ValueError("Invalid recorded query")
        key = query_key(source, terms)
        if key in table:
            raise ValueError("Duplicate recorded query")
        table[key] = []
        for h in record["hits"]:
            if not strings([h["title"], h["url"]]) or not isinstance(
                h.get("text", ""), str
            ):
                raise ValueError("Invalid retrieval hit")
            table[key].append(
                novelty.hit(h["title"], h["url"], h.get("text", ""), h.get("date", ""))
            )
            urls.add(h["url"])
    if set(expected) - urls:
        raise ValueError("Expected URL absent from fixture")

    def lookup(source, terms):
        if source in offline:
            raise OSError("Recorded outage")
        return table.get(query_key(source, terms), [])

    spec = novelty.scoped(novelty.plan(topic), case.get("statement", topic))
    report = novelty.scan(spec, replay=lookup)
    hits = [h["url"] for h in report["hits"]]
    inline = [h["url"] for h in novelty.summary(report, deduplicate=True)["leads"]]
    decision = report["decision"]
    wanted = (
        "possible_prior"
        if case["flag"]
        else "insufficient"
        if case.get("insufficient")
        else "review"
    )
    retrieved = {
        sha
        for logs in report["queries"].values()
        for log in logs
        for sha in log.get("source_ids", [])
    }
    return dict(
        id=case["id"],
        expected=len(expected),
        retrieved=sum(digest(url) in retrieved for url in expected),
        ranked=len(set(expected) & set(hits)),
        inline=len(set(expected) & set(inline)),
        inline_urls=len(set(inline)),
        first_rank=min(
            (i for i, url in enumerate(hits, 1) if url in expected), default=None
        ),
        queries=sum(map(len, report["queries"].values())),
        decision=decision,
        wanted=wanted,
        missed=[url for url in expected if url not in inline],
    )


def benchmark(path=None):
    fixtures = json.loads(
        (path or benchmarks.ROOT / "benchmarks/retrieval.json").read_text()
    )
    if not isinstance(fixtures, list) or not fixtures:
        raise ValueError("Expected nonempty retrieval fixtures")
    rows = [score(c) for c in fixtures]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate retrieval ID")
    count = sum(r["expected"] for r in rows)
    return dict(
        suite_sha256=digest(encode(fixtures)),
        cases=rows,
        overall=dict(
            cases=len(rows),
            expected=count,
            query_recall=benchmarks.ratio(sum(r["retrieved"] for r in rows), count),
            recall_at_20=benchmarks.ratio(sum(r["ranked"] for r in rows), count),
            inline_recall=benchmarks.ratio(sum(r["inline"] for r in rows), count),
            inline_precision=benchmarks.ratio(
                sum(r["inline"] for r in rows), sum(r["inline_urls"] for r in rows)
            ),
            decision_accuracy=benchmarks.ratio(
                sum(r["decision"] == r["wanted"] for r in rows), len(rows)
            ),
            false_stops=sum(
                r["decision"] == "possible_prior" != r["wanted"] for r in rows
            ),
            missed_stops=sum(
                r["wanted"] == "possible_prior" != r["decision"] for r in rows
            ),
        ),
    )
