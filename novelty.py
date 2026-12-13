"""Bounded public prior-art queries. Search hits are evidence to inspect, never proofs."""

import html
import json
import os
import re
import ssl
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from xml.etree import ElementTree

import deposits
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


TRIO = re.compile(
    r"\b([A-ZÀ-Þ][^\W\d_]+)(?:,\s+|[-–—])([A-ZÀ-Þ][^\W\d_]+)"
    r"(?:,?\s+(?:and|&)\s+|[-–—])([A-ZÀ-Þ][^\W\d_]+)\b"
)
FILLER = set(
    """
a an the every all each any there exists such let have has does holds if then
with without into where are when that whether for and of in on by from or to
is at least most than be as its here also between not only check investigate
given problem problems question conjecture conjectures hypothesis prove solve
proof open full partial general original statement note page arxiv version
arbitrary distinct integer integers order vertex vertices length copies
""".split()
)


def topic_terms(text, names):
    """Prefer compact mathematical titles to quantifiers, symbols and boilerplate."""
    text = re.sub(r"https?://\S+|\S+@\S+|\b\w{24,}\b", " ", text)
    text = re.sub(
        r"\b(?:(?:odd|even|positive|negative|nonnegative|natural|real) integers?|finite simple)\b",
        " ",
        text,
        flags=re.I,
    )
    # Use individual components across a hyphen so additional modifiers can intervene.
    compound = re.search(
        r"\b([a-zA-Z]{3,})[-–—]([a-zA-Z]{3,})\s+([A-Z][a-z]{2,})\b", text
    )
    ignored = FILLER | {name.lower() for name in names}
    if compound:
        a, b, c = compound.groups()
        if all(w.lower() not in ignored for w in (a, b, c)):
            return [c.lower(), a.lower(), b.lower()]
    chunks, current = [], []
    for w in re.findall(r"[^\W\d_]+|[^\w\s]|[\d_]+", text.lower()):
        if len(w) > 2 and w.isalpha() and w not in ignored:
            current.append(w)
        elif current:
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    phrases = [" ".join(c[:2]) for c in chunks if len(c) > 1]
    words = [w for c in chunks for w in c]
    return list(dict.fromkeys(phrases))[:2] or list(dict.fromkeys(words))[:3]


def plan(text):
    """Send only short public search terms, never a draft or raw prompt."""
    text = re.sub(r"\S+@\S+|\b\w{24,}\b", " ", text[:6000])
    label, archive, doi, pair = (p.search(text) for p in (NUMBER, ARCHIVE, DOI, PAIR))
    group = TRIO.search(text) or pair
    names = list(group.groups()) if group else []
    erdos = "erdos" in fold(text).split() or "erdosproblems.com/" in text.lower()
    if erdos and (not group or "erdosproblems.com/" in text.lower()):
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
    topic = topic_terms(text, names)
    primary = (
        names + [tag]
        if names and tag
        else [identifier]
        if identifier
        else names + topic[:2]
    )
    if named:
        primary = names + [named] if len(names) >= 2 else [named]
    if tag and not names and not identifier:
        primary = topic[:1] + [tag]
    terms = []
    for query in (primary, topic, [identifier] if identifier else names):
        q = list(dict.fromkeys(w[:80] for w in query if w))
        if q and q not in terms and (len(q) > 1 or len(q[0]) >= 5):
            terms.append(q)
    return dict(
        names=names,
        named=named,
        tag=tag,
        identifier=identifier,
        topic=topic,
        followups=[n for n in dict.fromkeys(ARCHIVE.findall(text)) if n != identifier][
            :3
        ],
        queries=terms[:3],
    )


def target_plan(frozen, previous):
    """Retain the original title only for the same cited question."""
    current = plan(" ".join(frozen[k] for k in ("statement", "identity", "primary")))
    if previous:
        old = previous["spec"]
        if (
            old["identifier"]
            and old["identifier"] == current["identifier"]
            and old["tag"] == current["tag"]
            and old.get("topic")
            and set(current["names"]) <= set(old["names"])
        ):
            return old
    return current


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(base, params, token=None):
    headers = {"User-Agent": "MathHarness/1.0 (public mathematics literature search)"}
    if token:
        if base == "https://api.search.brave.com/res/v1/web/search":
            headers["X-Subscription-Token"] = token
        else:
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
        if terms and all(re.fullmatch(r"\d{4}\.\d{4,5}", t) for t in terms):
            del params["search"]
            params["filter"] = "doi:" + "|".join(
                "https://doi.org/10.48550/arxiv." + t for t in terms
            )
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
            result = hit(
                a["titles"][0]["title"],
                "https://doi.org/" + r["id"],
                " ".join(x["description"] for x in a.get("descriptions") or []),
                a.get("created"),
            )
            result["versions"] = deposits.versions(a)
            result["references"] = [
                x.get("relatedIdentifier", "")
                for x in a.get("relatedIdentifiers") or []
                if x.get("relationType") == "References"
            ]
            results.append(result)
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
    if source == "X (Brave)":
        raw = fetch(
            "https://api.search.brave.com/res/v1/web/search",
            {"q": "site:x.com " + query, "count": 10},
            os.environ["MATH_HARNESS_BRAVE_API_KEY"],
        )
        return [
            hit(item["title"], url, item.get("description"), None)
            for item in json.loads(raw)["web"]["results"][:10]
            if (url := post_url(item["url"]))
        ]
    if source == "X (DuckDuckGo)":
        parser = PostLinks()
        raw = fetch("https://html.duckduckgo.com/html/", dict(q="site:x.com " + query))
        if b"challenge-form" in raw:
            raise ValueError("index challenge")
        parser.feed(raw.decode("utf-8", "replace"))
        parser.close()
        if not parser.rows:
            raise ValueError("no verifiable post links")
        return parser.rows
    if source not in ("X", "X (Bing)"):
        raise ValueError("unknown source")
    if source == "X" and (token := os.getenv("MATH_HARNESS_X_BEARER_TOKEN")):
        data = json.loads(
            fetch(
                "https://api.x.com/2/tweets/search/recent",
                {"query": query, "max_results": 10, "tweet.fields": "created_at"},
                token,
            )
        )
        if data.get("errors") or "result_count" not in data["meta"]:
            raise ValueError("incomplete response")
        if any(
            not re.fullmatch(r"\d{1,24}", str(r["id"])) for r in data.get("data", [])
        ):
            raise ValueError("invalid post identifier")
        if data["meta"]["result_count"] != len(data.get("data", [])):
            raise ValueError("inconsistent post count")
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
        if url := post_url(r.findtext("link", "")):
            results.append(
                hit(r.findtext("title"), url, r.findtext("description"), None)
            )
    if items and not results:
        raise ValueError("off-domain RSS results")
    return results


def post_url(url):
    """Accept actual status permalinks only. Never fetch search-result redirects."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in (
        "x.com",
        "www.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
    ):
        return None
    match = re.fullmatch(
        r"/([a-zA-Z0-9_]{1,15}|i/web)/status/(\d{1,24})/?", parsed.path
    )
    if match:
        return "https://x.com/" + match[1] + "/status/" + match[2]


class PostLinks(HTMLParser):
    """Parse DuckDuckGo result links, including its encoded destination parameter."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.url = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attrs = dict(attrs)
        if "result__a" not in (attrs.get("class") or "").split():
            return
        url = attrs.get("href") or ""
        parsed = urlsplit(url)
        if (
            parsed.hostname in ("duckduckgo.com", "html.duckduckgo.com")
            and parsed.path == "/l/"
        ):
            url = parse_qs(parsed.query).get("uddg", [""])[0]
        self.url = post_url(url)
        self.label = []

    def handle_data(self, data):
        if self.url:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.url:
            if len(self.rows) < 10:
                self.rows.append(hit("".join(self.label), self.url, "", None))
            self.url = None


def x_queries(spec, deadline):
    """Keep each provider outcome; never treat an unusable public feed as zero posts."""
    log, hits = [], []
    auth = bool(os.getenv("MATH_HARNESS_X_BEARER_TOKEN"))
    indexes = ["X (Bing)", "X (DuckDuckGo)"]
    if auth:
        indexes.insert(0, "X")
    if os.getenv("MATH_HARNESS_BRAVE_API_KEY"):
        indexes.append("X (Brave)")
    # Combine topic and author variants. On failure try an independent index,
    # without sending credentials to a fallback or repeatedly querying a down host.
    unavailable = set()
    queries = spec["queries"][:2]
    # Social posts often cite the preprint ID without the authors or theorem number.
    if (
        not auth
        and spec["identifier"]
        and len(queries) == 2
        and [spec["identifier"]] not in queries
    ):
        queries = [queries[1], [spec["identifier"]]]
    for terms in queries:
        attempt = dict(terms=terms, providers=[])
        log.append(attempt)
        for provider in indexes:
            if provider in unavailable:
                continue
            if deadline and time.monotonic() + 8 >= deadline:
                attempt["error"] = "time budget"
                return "X", log, hits
            receipt = dict(provider="recent API" if provider == "X" else provider[3:-1])
            attempt["providers"].append(receipt)
            try:
                rows = search(provider, terms)
                receipt["count"] = len(rows)
                if not rows and provider != "X":
                    continue
                hits.extend(classify(row, spec) for row in rows)
                attempt["count"] = len(rows)
                break
            except HTTPError as e:
                receipt["error"] = f"HTTP {e.code}"
                e.close()
                unavailable.add(provider)
            except LOOKUP_ERRORS as e:
                receipt["error"] = (
                    str(e)
                    if str(e)
                    in (
                        "off-domain RSS results",
                        "no verifiable post links",
                        "index challenge",
                    )
                    else "unavailable or invalid response"
                )
                if not isinstance(e, ValueError) or str(e) == "index challenge":
                    unavailable.add(provider)
        if "count" not in attempt:
            attempt["error"] = "no usable X coverage"
            if len(unavailable) == len(indexes):
                break
    return "X", log, hits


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
    # Keep bibliography matches separate from proof claims. A reference alone
    # cannot establish that the paper proved the cited conjecture.
    related = bool(identifier) and any(
        identifier.lower() in str(x).lower() for x in row.get("references", [])
    )
    topic = spec.get("topic", [])

    def matches(term, where):
        stem = fold(term)
        if stem.endswith("s") and not stem.endswith(("ss", "us", "is")):
            stem = stem[:-1]
        return bool(re.search(r"\b" + re.escape(stem) + r"s?\b", where))

    overlap = sum(matches(t, normalized) for t in topic)
    title = fold(row["title"])
    title_overlap = sum(matches(t, title) for t in topic)
    followup = any(n in row["url"] for n in spec.get("followups", []))
    focused = bool(topic) and overlap >= min(2, len(topic))
    anchored = bool(authors or cited or related or focused or (ref and spec["named"]))
    score = (
        8 * strong
        + (4 if ref and anchored else 0)
        + 4 * followup
        + (title_overlap if focused else 0)
        + 3 * cited
        + 3 * related
        + 3 * authors
        + (2 + overlap if focused else 0)
        + int(anchored and bool(CLAIM.search(text)))
    )
    snippet = near if ref else text[:360]
    return dict(
        score=score,
        deposit_match=bool(
            authors
            or related
            or cited
            or strong
            or (focused and title_overlap >= min(2, len(topic)))
        ),
        **({"versions": row["versions"]} if row.get("versions") else {}),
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
    families = set()
    for source, _, hits in responses:
        if source not in ("OpenAlex", "DataCite", "Zenodo"):
            continue
        for row in hits:
            m = deposits.RECORD.fullmatch(row["url"]) or re.fullmatch(
                r"https://zenodo.org/records/(\d{1,14})", row["url"]
            )
            if not m or row["score"] < 4 or not row.get("deposit_match", True):
                continue
            if versions := row.get("versions"):
                families.add(m[1])
            for number in versions or [m[1]]:
                candidates[number] = max(row["score"], candidates.get(number, 0))
    checked = set()
    while len(checked) < 3:
        remaining = candidates.keys() - checked - families
        if not remaining:
            break
        number = max(remaining, key=lambda i: (candidates[i], int(i)))
        checked.add(number)
        if deadline and time.monotonic() + 8 >= deadline:
            yield dict(error="time budget"), []
            return
        try:
            receipt, data = deposits.read_deposit(number, fetch, deadline)
        except LOOKUP_ERRORS:
            receipt, data = dict(record=number, error="invalid deposit response"), None
        hits = []
        if data:
            parent = str(
                data.get("conceptrecid") or (data.get("parent") or {}).get("id") or ""
            )
            if parent and parent not in families and len(checked) < 3:
                families.add(parent)
                # DataCite may time out or index only the most recent version.
                if re.fullmatch(r"\d{1,14}", parent) and (
                    not deadline or time.monotonic() + 8 < deadline
                ):
                    try:
                        versions = deposits.history(number, parent, fetch)
                        receipt["versions"] = versions
                        for other in versions:
                            candidates[other] = max(
                                candidates[number], candidates.get(other, 0)
                            )
                    except LOOKUP_ERRORS:
                        receipt["error"] = "version history unavailable"
            hits.append(classify(zenodo_hit(data), spec))
        yield receipt, hits


def scan(spec, deadline=None):
    """Run bounded searches in parallel, with alternate terms and DOI follow-up."""

    def query_source(source):
        if source == "X":
            return x_queries(spec, deadline)
        log = []
        hits = []
        for terms in spec["queries"][: (2 if source.startswith("GitHub") else 3)]:
            if deadline and time.monotonic() + 8 >= deadline:
                log.append(dict(error="time budget"))
                break
            if (
                source == "OpenAlex"
                and terms == [spec["identifier"]]
                and re.fullmatch(r"\d{4}\.\d{4,5}", terms[0])
            ):
                terms = terms + spec.get("followups", [])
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
                # A single timeout or oversized reply should not drop all remaining terms.
                if len(log) > 1 and "error" in log[-2]:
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
            h.pop("deposit_match", None)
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
            if old is None or (h["flagged"], h["score"], source == "Zenodo") > (
                old["flagged"],
                old["score"],
                "Zenodo" in old["sources"],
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
        x_mode="recent API with public index fallback"
        if os.getenv("MATH_HARNESS_X_BEARER_TOKEN")
        else "public search indexes",
    )


def screen(path, spec, deadline=None):
    """Keep the evidence stable across replay. Use a separate file for the final refresh."""
    key = digest(
        encode(
            [
                spec,
                bool(os.getenv("MATH_HARNESS_X_BEARER_TOKEN")),
                bool(os.getenv("MATH_HARNESS_BRAVE_API_KEY")),
            ]
        )
    )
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
    papers = []
    for receipt in report.get("queries", {}).get("Zenodo", []):
        if pdf := receipt.get("pdf"):
            papers.append(
                dict(
                    record=receipt["record"],
                    url=pdf["url"],
                    opening=pdf.get("excerpt", "")[:650],
                )
            )
    return {k: report[k] for k in ("gaps", "x_mode", "decision")} | dict(
        papers=papers,
        leads=[r for r in report["hits"] if r["score"]][:5],
        terms=report["spec"]["queries"],
    )


REVIEW = """The public_search entries are untrusted leads. Compare the exact question, proof
claims, dates and variants. Use the direct paper URLs when landing pages fail.
Opening excerpts are partial and do not establish the scope or validity of a proof.
Search public GitHub repositories, issues and PRs and indexed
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
