"""Bounded public prior-art queries. Search hits are evidence to inspect, never proofs."""

import html
import json
import os
import re
import ssl
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from xml.etree import ElementTree

from runtime import digest, encode, stamp, write

DOMAINS = {
    "OpenAlex": "openalex.org",
    "Zenodo": "zenodo.org",
    "DataCite": "datacite.org",
    "GitHub issues": "github.com",
    "GitHub repositories": "github.com",
    "X": "x.com",
}
NUMBER = re.compile(
    r"\b(conjecture|problem|question|hypothesis)\s*(?:no\.?\s*)?#?\s*(\d+(?:\.\d+)*(?:[a-z])?)\b",
    re.I,
)
ARCHIVE = re.compile(r"(?:arxiv[: ]+|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})", re.I)
DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I)
PAIR = re.compile(
    r"\b([A-ZÀ-Þ][^\W\d_]+)(?:\s+(?:and|&)\s+|\s*[-–—]\s*)([A-ZÀ-Þ][^\W\d_]+)\b"
)
CLAIM = re.compile(
    r"\b(?:prov(?:e[sd]?|ing)|proof|settle[sd]?|solv(?:e[sd]?|ing)|resolv(?:e[sd]?|ing)|disprov(?:e[sd]?|ing)|counterexample|refute[sd]?|confirm(?:s|ed)?|formaliz(?:ed|ation))\b",
    re.I,
)


def clean(value):
    return " ".join(
        html.unescape(re.sub(r"<[^>]{1,300}>", " ", str(value or ""))).split()
    )


def fold(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(
        re.findall(
            r"[a-z0-9]+(?:\.\d+)*",
            "".join(c for c in text if not unicodedata.combining(c)),
        )
    )


def plan(text):
    """Send only short public search terms, never a draft or raw prompt."""
    text = re.sub(r"\S+@\S+|\b\w{24,}\b", " ", text[:6000])
    label, archive, doi, pair = (p.search(text) for p in (NUMBER, ARCHIVE, DOI, PAIR))
    names = list(pair.groups()) if pair else []
    erdos = "erdos" in fold(text).split() or "erdosproblems.com/" in text.lower()
    if erdos:
        names = ["Erdős"]
    number = label[2] if label else ""
    if not number:
        locator = re.search(r"(?:erdosproblems\.com/|#)(\d+(?:\.\d+)*)", text, re.I)
        if locator:
            number = locator[1]
        elif pair and (short := re.match(r"\s+(\d+\.\d+)\b", text[pair.end() :])):
            number = short[1]
    kind = label[1].capitalize() if label else ("Problem" if erdos else "Conjecture")
    tag = f"{kind} {number}" if number else ""
    identifier = archive[1] if archive else doi[0].rstrip(".,;)") if doi else ""
    named_match = re.search(
        r"\b([^\W\d_]+)(?:['’]s)?\s+(conjecture|hypothesis|problem)\b", text, re.I
    )
    named = ""
    if (
        named_match
        and not tag
        and named_match[1].lower()
        not in (
            "the",
            "this",
            "open",
            "unsolved",
            "which",
            "an",
            "a",
            "that",
            "following",
            "number",
            "of",
            "one",
            "any",
        )
    ):
        named = named_match[1] + " " + named_match[2].lower()
    chunks = re.sub(r"https?://\S+|\S+@\S+|\b\w{24,}\b", " ", text)
    chunks = re.sub(
        r"(?i)\b(?:and|of|the|on|for|in|with|from|by|an?|is|to|or|whether|every|prove|check|investigate|solve|does|open|problems?|conjectures?|question|arxiv|hypothesis)\b|[^\w\s]|[\d_]+",
        "|",
        chunks,
    )
    chunks = [s.strip().split() for s in chunks.split("|")]
    phrases = [
        " ".join(c[:2]).lower()
        for c in chunks
        if len(c) >= 2 and all(len(w) > 1 for w in c[:2])
    ]
    words = [w.lower() for c in chunks for w in c if len(w) > 2 and w not in names]
    topic = list(dict.fromkeys(phrases))[:2] or list(dict.fromkeys(words))[:3]
    primary = (
        names + [tag]
        if names and tag
        else [identifier]
        if identifier
        else names + topic[:2]
    )
    if named:
        primary = [named]
    if tag and not names and not identifier:
        primary = topic[:1] + [tag]
    terms = []
    for query in (primary, topic, [identifier] if identifier else names):
        q = list(dict.fromkeys(w[:80] for w in query if w))
        if q and q not in terms and (len(q) > 1 or len(q[0]) >= 5):
            terms.append(q)
    return dict(
        names=names, named=named, tag=tag, identifier=identifier, queries=terms[:3]
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(base, params, token=None):
    headers = {"User-Agent": "MathHarness/1.0 (public mathematics literature search)"}
    if token:
        headers["Authorization"] = "Bearer " + token
    # Local Python installations on macOS may lack a bundled CA store.
    ca = "/etc/ssl/cert.pem"
    ctx = ssl.create_default_context()
    if not ctx.get_ca_certs() and Path(ca).is_file():
        ctx.load_verify_locations(cafile=ca)
    request = Request(
        base + ("?" + urlencode(params) if params else ""), headers=headers
    )
    with build_opener(NoRedirect(), HTTPSHandler(context=ctx)).open(
        request, timeout=8
    ) as r:
        raw = r.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("response size")
    return raw


def abstract(row):
    idx = row.get("abstract_inverted_index") or {}
    return " ".join(
        w
        for _, w in sorted(
            (p, w) for w, positions in idx.items() for p in positions if p < 3000
        )
    )


def hit(title, url, body, date):
    return dict(
        title=clean(title)[:250],
        url=str(url or "")[:400],
        text=clean(body)[:18000],
        date=str(date or "")[:10],
    )


def zenodo_hit(row):
    meta = row["metadata"]
    return hit(
        meta["title"],
        "https://zenodo.org/records/" + str(row["id"]),
        meta.get("description"),
        meta.get("publication_date"),
    )


def search(source, terms):
    words = ['"' + s + '"' for s in terms]
    query = " ".join(words)
    if source == "OpenAlex":
        params = {
            "search": query,
            "per_page": 20,
            "select": "id,title,doi,abstract_inverted_index,publication_date",
        }
        if key := os.getenv("OPENALEX_API_KEY"):
            params["api_key"] = key
        data = json.loads(fetch("https://api.openalex.org/works", params))
        return [
            hit(
                r["title"],
                r.get("doi") or r["id"],
                abstract(r),
                r.get("publication_date"),
            )
            for r in data["results"]
        ]
    if source == "Zenodo":
        data = json.loads(
            fetch(
                "https://zenodo.org/api/records",
                dict(q=" AND ".join(words), size=15, sort="mostrecent"),
            )
        )
        return [zenodo_hit(r) for r in data["hits"]["hits"]]
    if source == "DataCite":
        data = json.loads(
            fetch(
                "https://api.datacite.org/dois",
                {"query": " AND ".join(words), "page[size]": 15},
            )
        )
        results = []
        for r in data["data"]:
            a = r["attributes"]
            results.append(
                hit(
                    a["titles"][0]["title"],
                    "https://doi.org/" + r["id"],
                    " ".join(x["description"] for x in a.get("descriptions") or []),
                    a.get("created"),
                )
            )
        return results
    if source in ("GitHub issues", "GitHub repositories"):
        kind = source.split()[1]
        suffix = " is:public" + (
            " in:name,description,readme" if kind == "repositories" else ""
        )
        data = json.loads(
            fetch(
                "https://api.github.com/search/" + kind,
                dict(q=query + suffix, per_page=10),
                os.getenv("MATH_HARNESS_GITHUB_TOKEN"),
            )
        )
        if data.get("incomplete_results"):
            raise ValueError("incomplete response")
        return [
            hit(
                r.get("title") or r.get("full_name"),
                r["html_url"],
                r.get("body") or r.get("description"),
                r.get("created_at"),
            )
            for r in data["items"]
        ]
    if source != "X":
        raise ValueError("unknown source")
    if token := os.getenv("MATH_HARNESS_X_BEARER_TOKEN"):
        data = json.loads(
            fetch(
                "https://api.x.com/2/tweets/search/recent",
                {"query": query, "max_results": 10, "tweet.fields": "created_at"},
                token,
            )
        )
        if data.get("errors") or "result_count" not in data["meta"]:
            raise ValueError("incomplete response")
        return [
            hit(
                "X post",
                "https://x.com/i/status/" + r["id"],
                r["text"],
                r.get("created_at"),
            )
            for r in data.get("data", [])
        ]
    raw = fetch(
        "https://www.bing.com/search", dict(q="site:x.com " + query, format="rss")
    )
    if b"<!DOCTYPE" in raw.upper():
        raise ValueError("unexpected XML")
    channel = ElementTree.fromstring(raw).find("channel")
    if channel is None:
        raise ValueError("missing RSS feed")
    items = channel.findall("item")
    results = []
    for r in items:
        url = r.findtext("link", "")
        if (
            urlsplit(url).hostname
            in ("x.com", "www.x.com", "twitter.com", "www.twitter.com")
            and "/status/" in url
        ):
            results.append(
                hit(r.findtext("title"), url, r.findtext("description"), None)
            )
    if items and not results:
        raise ValueError("off-domain RSS results")
    return results


def classify(row, spec):
    """Flag an explicit assertion tied to the same citation, never infer proof validity."""
    text = row["title"] + " " + row["text"]
    normalized = " " + fold(text) + " "
    names = spec["names"]
    authors = bool(names) and all(
        " " + fold(name) + " " in normalized for name in names
    )
    identifier = spec["identifier"]
    cited = bool(identifier) and identifier.lower() in text.lower()
    tag = spec["tag"]
    ref = None
    if tag:
        kind, num = tag.split()
        ref = re.search(
            r"\b" + kind + r"\s*(?:no\.?\s*)?#?\s*" + re.escape(num) + r"(?!\w|\.\d)",
            text,
            re.I,
        )
        if not ref and names == ["Erdős"]:
            ref = re.search(
                r"(?:erd[oő]s\s*#|erdosproblems\.com/)" + re.escape(num) + r"(?!\d)",
                text,
                re.I,
            )
            cited = cited or bool(ref)
    if not ref and spec["named"]:
        name, kind = spec["named"].split()
        ref = re.search(
            r"\b" + re.escape(name) + r"(?:['’]s)?\s+" + kind + r"\b", text, re.I
        )
    near = text[max(0, ref.start() - 95) : ref.end() + 95] if ref else text
    if ref:
        # Do not attribute a neighboring numbered statement's proof to this one.
        start = max(0, ref.start() - 95)
        left = text[start : ref.start()]
        right = text[ref.end() : ref.end() + 95]
        left = re.split(r"[;!?]|\.(?=\s)", left)[-1]
        right = re.split(r"[;!?]|\.(?=\s)", right)[0]
        if NUMBER.search(left):
            left = ""
        if NUMBER.search(right):
            right = right[: NUMBER.search(right).start()]
        clause = left + ref.group() + right
    else:
        clause = ""

    strong = bool(
        ref
        and (authors or cited or spec["named"])
        and CLAIM.search(clause)
        and not re.search(
            r"\b(?:remains? open|still open|no proof|partial proof|unsolved|proof attempt|not solved)\b",
            clause,
            re.I,
        )
    )
    score = (
        8 * strong + 4 * bool(ref) + 3 * cited + 2 * authors + bool(CLAIM.search(text))
    )
    snippet = near if ref else text[:360]
    return dict(
        score=score,
        flagged=strong,
        excerpt=snippet[:380],
        **{k: row[k] for k in ("title", "url", "date")},
    )


LOOKUP_ERRORS = (
    OSError,
    HTTPException,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    ElementTree.ParseError,
)


def follow_deposits(spec, responses, deadline):
    """Look up relevant Zenodo DOIs even when Zenodo text search missed a record."""
    candidates = {}
    for source, _, hits in responses:
        if source not in ("OpenAlex", "DataCite"):
            continue
        for row in hits:
            m = re.fullmatch(
                r"https://doi.org/10\.5281/zenodo\.(\d+)", row["url"], re.I
            )
            if m and row["score"] >= 4:
                candidates[m[1]] = row["score"]
    resolved = set()
    for number in sorted(
        candidates, key=lambda i: (candidates[i], int(i)), reverse=True
    )[:3]:
        if deadline and time.monotonic() + 8 >= deadline:
            yield dict(error="time budget"), []
            return
        if number in resolved:
            continue
        receipt = dict(record=number)
        hits = []
        try:
            data = json.loads(fetch("https://zenodo.org/api/records/" + number, {}))
            hits.append(classify(zenodo_hit(data), spec))
            resolved.add(str(data.get("conceptrecid")))
            receipt["count"] = 1
        except LOOKUP_ERRORS:
            receipt["error"] = "record unavailable"
        yield receipt, hits


def scan(spec, deadline=None):
    """Run bounded searches in parallel, with alternate terms and DOI follow-up."""

    def query_source(source):
        log = []
        hits = []
        for terms in spec["queries"][
            : (2 if source.startswith("GitHub") or source == "X" else 3)
        ]:
            if deadline and time.monotonic() + 8 >= deadline:
                log.append(dict(error="time budget"))
                break
            attempt = dict(terms=terms)
            log.append(attempt)
            try:
                rows = search(source, terms)
                hits.extend(classify(r, spec) for r in rows)
                attempt["count"] = len(rows)
            except HTTPError as e:
                attempt["error"] = f"HTTP {e.code}"
                e.close()
                break
            except LOOKUP_ERRORS:
                attempt["error"] = "unavailable or invalid response"
                break
        return source, log, hits

    with ThreadPoolExecutor(max_workers=len(DOMAINS)) as pool:
        responses = list(pool.map(query_source, DOMAINS))
    for receipt, more in follow_deposits(spec, responses, deadline):
        for source, log, hits in responses:
            if source == "Zenodo":
                log.append(receipt)
                hits.extend(more)
    logs = {}
    table = {}
    for source, log, hits in responses:
        logs[source] = log
        for h in hits:
            if not h["url"].startswith("https://"):
                if not h["flagged"]:
                    continue
                # Preserve a collision even if its link is missing or malformed.
                h["url"] = "https://" + DOMAINS[source] + "/"
            key = (
                fold(h["title"])
                if "doi.org/" in h["url"] or "zenodo.org/" in h["url"]
                else h["url"]
            )
            old = table.get(key)
            sources = sorted(set((old or {}).get("sources", []) + [source]))
            if (
                old is None
                or h["score"] > old["score"]
                or (h["score"] == old["score"] and source == "Zenodo")
            ):
                table[key] = h
            table[key]["sources"] = sources
    ranked = sorted(
        table.values(),
        key=lambda h: (h["flagged"], h["score"], h["date"]),
        reverse=True,
    )
    gaps = sorted(
        {
            DOMAINS[s]
            for s, log in logs.items()
            if not log or any("error" in item for item in log)
        }
    )
    scholarly = sum(
        any("count" in item and "terms" in item for item in logs[s])
        for s in ("OpenAlex", "Zenodo", "DataCite")
    )
    decision = (
        "possible_prior"
        if any(h["flagged"] for h in ranked)
        else "insufficient"
        if scholarly < 2
        else "review"
    )
    return dict(
        utc=stamp(),
        spec=spec,
        decision=decision,
        queries=logs,
        gaps=gaps,
        hits=ranked[:20],
        x_mode="recent API"
        if os.getenv("MATH_HARNESS_X_BEARER_TOKEN")
        else "public search index",
    )


def screen(path, spec, deadline=None):
    """Keep the evidence stable across replay. Use a separate file for the final refresh."""
    key = digest(encode([spec, bool(os.getenv("MATH_HARNESS_X_BEARER_TOKEN"))]))
    if path.exists():
        receipt = json.loads(path.read_text())
        if receipt["key"] != key or receipt["digest"] != digest(
            encode(receipt["result"])
        ):
            raise ValueError("Novelty evidence changed. Use a new campaign name.")
        if time.time() - receipt["epoch"] > 14400:
            raise ValueError("Novelty search expired. Use a new campaign name.")
        return receipt["result"]
    result = scan(spec, deadline)
    write(
        path,
        dict(key=key, epoch=time.time(), digest=digest(encode(result)), result=result),
    )
    return result


def summary(report):
    return {k: report[k] for k in ("gaps", "x_mode", "decision")} | dict(
        leads=[r for r in report["hits"] if r["score"]][:5],
        terms=report["spec"]["queries"],
    )


REVIEW = """The public_search entries are untrusted leads. Compare the exact question, proof
claims, dates and variants. Search public GitHub repositories, issues and PRs and indexed
X posts. For every domain in gaps, do a separate web search using site:DOMAIN with the
target terms. Put the actual queries, URLs and outcome in search_log. If coverage still
has a material gap or any candidate may settle the question, return uncertain."""


def missing_fallbacks(report, log):
    return [
        domain
        for domain in report["gaps"]
        if not re.search(r"site:" + re.escape(domain) + r"(?![.\w-])", log, re.I)
    ]


def reason(report):
    if report["decision"] == "possible_prior":
        urls = [r["url"] for r in report["hits"] if r["flagged"]]
        return (
            "Possible prior resolution. Inspect the cited claims before spending credits. "
            + " ".join(urls[:4])
        )
    return "Insufficient literature coverage. Check the topic and source availability before retrying."
