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
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from math_harness import deposits, scope, sources, subparts
from math_harness.runtime import Pause, digest, encode, stamp, write

DOMAINS = {
    "OpenAlex": "openalex.org",
    "Zenodo": "zenodo.org",
    "DataCite": "datacite.org",
    "GitHub issues": "github.com",
    "GitHub repositories": "github.com",
}
NUMBER = re.compile(
    r"\b(conjecture|problem|question|hypothesis)[\s_–—-]*(?:no\.?\s*)?#?\s*(\d+(?:\.\d+)*)"
    + subparts.END,
    re.I,
)
ARCHIVE = sources.ARCHIVE
DOI = sources.DOI
PAIR = re.compile(
    r"\b([A-ZÀ-Þ][^\W\d_]+)(?:\s+(?:and|&)\s+|\s*[-–—]\s*)([A-ZÀ-Þ][^\W\d_]+)\b"
)
CLAIM = re.compile(
    r"\b(?:prov(?:e[sd]?|ing)|proof|solution|settle[sd]?|solv(?:e[sd]?|ing)|resolv(?:e[sd]?|ing)|disprov(?:e[sd]?|ing)|counterexample|refute[sd]?|confirm(?:s|ed)?|formaliz(?:ed|ation))\b",
    re.I,
)


def clean(value):
    return " ".join(
        html.unescape(
            re.sub(
                r"</?(?:p|br|div|span|em|strong|i|b|a|li|ul|ol|sup|sub|h[1-6]|math)\b[^>]{0,300}>",
                " ",
                str(value or ""),
            )
        ).split()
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
    erdos = "erdos" in fold(text).split() or bool(
        re.search(subparts.ERDOS + r"\d", text, re.I)
    )
    if erdos and (not group or "erdosproblems.com/" in text.lower()):
        names = ["Erdős"]
    locator = subparts.locator(text)
    if (
        label
        and locator
        and locator.start() < label.start()
        and subparts.adjacent(text, locator)
    ):
        label = None
    locator = label or locator
    number = label[2] if label else locator[1] if locator else ""
    if not number and pair:
        locator = re.compile(r"\s+(\d+\.\d+)" + subparts.END, re.I).match(
            text, pair.end()
        )
        if locator:
            number = locator[1]
    part = subparts.requested(text, locator) if locator else None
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
        **({"part": part} if part else {}),
        identifier=identifier,
        topic=topic,
        followups=[n for n in dict.fromkeys(ARCHIVE.findall(text)) if n != identifier][
            :3
        ],
        queries=terms[:3],
    )


def scoped(spec, text, *, logical=True):
    # Integer bounds stay local. Only spec["queries"] reaches public services.
    result = dict(spec, domain=scope.domain(text))
    if logical:
        result["relations"] = scope.relations(text)
    return result


def discovery_plan(candidate):
    """Use bounded public citation data, independent of proof notes or prompt text."""
    spec = target_plan(candidate, None)

    def phrases(value):
        return [
            part.strip()[:65]
            for part in re.split(r"[,;]", value)
            if re.fullmatch(r"[\w .’'\-–]+", part)
            and fold(part) not in ("", "unknown", "none")
        ]

    authors = phrases(candidate.get("authors", ""))[:3] or spec["names"]
    terms = phrases(candidate.get("keywords", ""))[:2]
    if not terms and candidate.get("title"):
        terms = topic_terms(candidate["title"][:200], authors)
    fallback = [
        t
        for t in spec["topic"]
        if not re.search(
            r"\b(?:brackets?|denote[sd]?|notation|equation|definition|section|page)\b",
            t,
        )
    ]
    terms = terms or fallback
    title_terms = topic_terms(candidate.get("title", "")[:200], authors)
    if not terms:
        terms = topic_terms(
            re.sub(
                r"\b(?:brackets?|denote[sd]?|notation|equation|definition|section|page)\b",
                " ",
                candidate["statement"],
                flags=re.I,
            ),
            authors,
        )
    spec.update(names=authors, topic=terms)
    if not spec["identifier"]:
        match = re.match(
            r"^(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?#", candidate["identity"], re.I
        )
        if match:
            spec["identifier"] = match[1]
    spec["queries"] = []
    for query in (
        [spec["identifier"]] if spec["identifier"] else [],
        terms,
        authors + ([spec["tag"]] if spec["tag"] else terms[:1])
        if authors
        else title_terms,
    ):
        if query and query not in spec["queries"]:
            spec["queries"].append(query)
    return spec


def target_plan(frozen, previous):
    """Retain the original title only for the same cited question."""
    current = plan(" ".join(frozen[k] for k in ("statement", "identity", "primary")))
    # Check the durable locator separately to avoid reusing a neighboring statement.
    locator = plan(frozen["identity"])
    if locator.get("part"):
        current["part"] = locator["part"]
    if previous:
        old = previous["spec"]
        if (
            (not old.get("part") or old["part"] == current.get("part"))
            and (old["identifier"] or (old["names"] == ["Erdős"] and old.get("part")))
            and old["identifier"] == current["identifier"]
            and (
                not locator["identifier"] or locator["identifier"] == old["identifier"]
            )
            and old["tag"] == current["tag"]
            and (not locator["tag"] or locator["tag"] == old["tag"])
            and old.get("topic")
            and set(current["names"]) <= set(old["names"])
        ):
            # Retain the public query terms, but never reuse a parent verdict
            # as the verdict for a newly specified subquestion.
            if current.get("part") and not old.get("part"):
                return dict(old, part=current["part"])
            return old
    return current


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
    return dict(
        scholarly=True,
        parent_id=str(
            row.get("conceptrecid") or (row.get("parent") or {}).get("id") or ""
        ),
        **hit(
            meta["title"],
            "https://zenodo.org/records/" + str(row["id"]),
            meta.get("description"),
            meta.get("publication_date"),
        ),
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
                deposits.description(a),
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
    raise ValueError("unknown source")


# These cues prioritize scope comparisons. The reviewer must compare quantifiers.
LIMITED = re.compile(
    r"\b(?:partial(?:ly)?|special cases?|restricted|conditional(?:ly)?|assuming|"
    r"under (?:the )?(?:assumption|hypothesis)|sufficiently (?:large|small)|"
    r"asymptotic(?:ally)?|weaker|up to|at most|at least|bounded|only for|"
    r"for (?:the )?case|for (?:all )?(?:trees|graphs) (?:with|of)|"
    r"for (?:all )?(?:planar|bipartite|regular|cubic|sparse|triangle-free) graphs|"
    r"for (?:small|large|fixed|certain|some|specific)|in (?:the )?case of|"
    r"when(?:ever)?|except|finite range|through (?:length )?\d+)\b|"
    r"\b[a-z]\s*(?:[<>≤≥]|\\(?:ge|le|lt|gt))",
    re.I,
)
NEGATED = re.compile(
    r"\b(?:remains? open|still open|no (?:known )?(?:proof|solution|counterexample)|"
    r"unsolved|unresolved|proof attempt|attempt(?:s|ed)? to|"
    r"not (?:yet )?(?:solv|sett|prov|resolv|disprov)|whether|would imply|conjectural|open question)",
    re.I,
)
REFUTATION = re.compile(r"\b(?:counterexample|refute[sd]?|disprove[sd]?)\b", re.I)


# Status cues qualify an assertion. Keep the evidence available for comparison.
FRAMING = {
    "withdrawn": r"\b(?:retract(?:ed|ion)?|withdrawn|withdrawal|rescinded)\b",
    "failed": r"\b(?:failed|flawed|incorrect|invalid|erroneous|incomplete|unsuccessful|attempted|purported)\s+(?:\w+\s+){0,2}(?:proof|solution|refutation|disproof|counterexample)\b|\b(?:proof|solution|argument|counterexample)\b.{0,60}\b(?:fails?|failed|has a gap|is (?:wrong|invalid|incorrect|flawed))\b",
    "conditional": r"\b(?:if|unless|provided that|assuming|conditional(?:ly)?|hypothetical|under (?:an? |the )?(?:additional )?(?:assumption|hypothesis)|would|could|might|towards?)\b",
    "tentative": r"\b(?:we (?:conjecture|seek|propose|hope|aim)|search for|remains? unknown|not known|unknown whether|possible proof|is not (?:true|false)|no (?:valid |known )?(?:disproof|resolution))\b",
}
FRAMING = {name: re.compile(pattern, re.I) for name, pattern in FRAMING.items()}


def framing(row, ref, clause):
    if not ref:
        return None
    title = row["title"]
    in_title = ref.start() < len(title)
    # Inspect punctuation before the sentence split discards a trailing question mark.
    tail = (title + " " + row["text"])[ref.end() :]
    if re.match(r"[^.!?;]{0,100}\?", tail) or re.search(
        r"\b(?:can|could|will|shall)\s+(?:we|one|anyone|you)\b", clause, re.I
    ):
        return "question"
    context = clause + (" " + row["text"] if in_title else "")
    if in_title and re.search(
        r"\b(?:only under|remains? unknown|additional hypothesis)\b", row["text"], re.I
    ):
        return "conditional"
    for name, pattern in FRAMING.items():
        if pattern.search(context if name in ("withdrawn", "failed") else clause):
            return name
    if NEGATED.search(clause) or (in_title and NEGATED.search(row["text"])):
        return "negated"
    return None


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
            r"\b"
            + kind
            + r"[\s_–—-]*(?:no\.?\s*)?#?\s*"
            + re.escape(num)
            + subparts.END,
            text,
            re.I,
        )
        if not ref and any("erdos" in fold(name).split() for name in names):
            ref = re.search(subparts.ERDOS + re.escape(num) + subparts.END, text, re.I)
            cited = cited or bool(ref)
        if not ref and (authors or cited):
            ref = re.search(r"#" + re.escape(num) + subparts.END, text, re.I)
    if not ref and spec["named"]:
        name, kind = spec["named"].split()
        ref = re.search(
            r"\b" + re.escape(name) + r"(?:['’]s)?\s+" + kind + r"\b", text, re.I
        )
    # An exact surname adjacent to the numbered locator is stronger than a
    # topical occurrence elsewhere. Preserve existing query and cache keys.
    terms = spec.get("topic", [])
    if ref and tag and not names and not identifier and len(terms) == 1:
        prefix = text[max(0, ref.start() - 70) : ref.start()]
        name = re.search(r"\b([A-ZÀ-Þ][^\W\d_]{2,})(?:['’]s)?\s+$", prefix)
        authors = bool(
            name and fold(name[1]) == fold(terms[0]) and fold(name[1]) not in FILLER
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

    qualifier = framing(row, ref, clause)
    # An interrogative headline can introduce an explicit resolution. Require
    # the abstract itself to identify the target and pass all scope tests.
    if (
        qualifier == "question"
        and row["title"]
        and row["text"]
        and ref.start() < len(row["title"])
    ):
        body = classify(dict(row, title=""), spec)
        if body["flagged"] and not FRAMING["withdrawn"].search(text):
            return dict(body, title=row["title"])

    # Only accept a truth value attached to this locator, never a nearby lemma.
    truth = (
        re.match(
            r"\s*(?:\([a-z0-9]+\)\s*)?(?:is|was|has been shown to be)\s+(true|false)\b",
            right,
            re.I,
        )
        if ref
        else None
    )
    # A restricted positive theorem may leave cases open. A single explicit
    # counterexample can still refute a universal claim.
    comparison = scope.compare(spec["domain"], text, ref) if "domain" in spec else {}
    if "relations" in spec and ref:
        comparison = scope.logical(spec["relations"], clause, comparison)
        if "existential" in spec["relations"] and REFUTATION.search(clause):
            comparison.update(
                status="ambiguous",
                reason="Check refutation against existential scope",
                clause=clause,
            )
    limited = (
        comparison.get("status") in ("limited", "ambiguous")
        if comparison
        else bool(LIMITED.search(text))
    )
    claim = bool(
        CLAIM.search(clause)
        or truth
        or (
            ref
            and re.search(
                r"\bwe (?:establish|demonstrate) (?:the )?(?:[A-ZÀ-Þ][^\W\d_]+(?:[’']s)? )?$",
                left,
                re.I,
            )
        )
        or re.search(
            r"\b(?:has (?:an affirmative|a negative) answer|answered (?:affirmatively|negatively))\b",
            clause,
            re.I,
        )
        or (
            ref
            and re.search(
                r"(?:^|(?:we |this paper )(?:give|provide|obtain|present)\s+)(?:an? )?(?:affirmative|negative) answer to (?:the )?$",
                left,
                re.I,
            )
            and not LIMITED.search(text)
        )
    )
    # An explicit cross-reference can give two numbers for the same statement.
    if ref and cited and comparison.get("status") == "compatible":
        alias = re.search(
            r"\(\s*(?:arxiv:)?"
            + re.escape(identifier)
            + r"(?:v\d+)?\s*,\s*"
            + re.escape(ref.group())
            + r"\s*\)",
            text,
            re.I,
        )
        if (
            alias
            and re.search(
                r"\bproof of the conjecture\b",
                text[max(0, alias.start() - 300) : alias.start()],
                re.I,
            )
            and not NEGATED.search(text[: alias.end()])
        ):
            claim = True
    part = subparts.compare(spec.get("part"), text, ref, clause, row["url"])
    strong = bool(
        (not part or part["status"] in ("same", "whole"))
        and ref
        and (authors or cited or spec["named"])
        and claim
        and not qualifier
        and (
            not limited
            or (
                REFUTATION.search(clause)
                and "existential" not in spec.get("relations", [])
            )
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
        **({"parent_id": row["parent_id"]} if row.get("parent_id") else {}),
        flagged=strong,
        **({"claim_qualifier": qualifier} if qualifier else {}),
        scope_hint="possible_prior"
        if strong
        else "other_part"
        if part.get("status") == "other"
        else "compare"
        if comparison.get("status") == "ambiguous"
        else "limited"
        if limited
        else "compare",
        **({"scope_comparison": comparison} if comparison else {}),
        **({"part_comparison": part} if part else {}),
        **(
            {
                "abstract": row["text"][:6000],
                "abstract_truncated": len(row["text"]) > 6000,
            }
            if row.get("scholarly") and row["text"]
            else {}
        ),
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
)


def abstract_suffices(result):
    """Avoid fetching proof files for clear claims or explicit restricted results."""
    body = result.get("abstract", "")
    if result.get("flagged"):
        return True
    if not body or result.get("abstract_truncated"):
        return False
    if len(body) >= 45 and LIMITED.search(body):
        return True
    # A short announcement or generic mention of a proof gives no scope.
    return bool(
        len(body) >= 120
        and re.search(
            r"\b(?:we (?:prove|disprove|settle|resolve|show|establish|obtain|determine)|"
            r"counterexample|exact (?:thresholds?|values?)|for (?:all|every))\b",
            body,
            re.I,
        )
    )


def follow_deposits(spec, responses, deadline):
    """Look up relevant Zenodo DOIs even when Zenodo text search missed a record."""
    candidates = {}
    complete_records = {}
    described = set()
    families = set()
    stop = any(h.get("flagged") for _, _, rows in responses for h in rows)
    for source, _, hits in responses:
        if source not in ("OpenAlex", "DataCite", "Zenodo"):
            continue
        for row in hits:
            record = sources.deposit(row["url"])
            if not record or row["score"] < 4 or not row.get("deposit_match", True):
                continue
            if abstract_suffices(row):
                described.add(record)
                if (
                    source == "Zenodo"
                    and row.get("abstract")
                    and re.fullmatch(r"\d{1,14}", row.get("parent_id", ""))
                ):
                    complete_records[record] = row
            if versions := row.get("versions"):
                families.add(record)
            for number in versions or [record]:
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
            if number in complete_records:
                row = complete_records[number]
                receipt = dict(
                    record=number,
                    count=1,
                    reuse="same scan verified Zenodo metadata",
                    pdf_skipped="metadata sufficient for screening",
                )
                data = dict(
                    id=number,
                    conceptrecid=row["parent_id"],
                    metadata=dict(
                        title=row["title"],
                        description=row["abstract"],
                        publication_date=row["date"],
                    ),
                )
            else:
                receipt, data = deposits.read_deposit(
                    number,
                    fetch,
                    deadline,
                    lambda data: (
                        stop
                        or number in described
                        or abstract_suffices(classify(zenodo_hit(data), spec))
                    ),
                )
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
                        receipt["version_lookup"] = True
                        for other in versions:
                            candidates[other] = max(
                                candidates[number], candidates.get(other, 0)
                            )
                    except LOOKUP_ERRORS:
                        receipt["error"] = "version history unavailable"
            evidence = classify(zenodo_hit(data), spec)
            hits.append(evidence)
            stop = stop or evidence["flagged"]
            receipt["title"] = evidence["title"]
        yield receipt, hits


def evidence_rank(hit):
    return (
        hit["flagged"],
        bool(hit.get("abstract")),
        hit["url"].startswith("https://zenodo.org/records/"),
        not hit.get("versions"),
        hit["date"],
        hit["score"],
    )


def target_spec(run, target, *, discovery=False):
    """Use identical query and scope planning in discovery and priority review."""
    if not discovery and target["identity"] in run.lead_specs:
        return run.lead_specs[target["identity"]]
    spec = (
        discovery_plan(target)
        if discovery and run.cfg.automatic
        else target_plan(target, run.novelty.get("topic"))
    )
    if run.enhanced:
        spec = scoped(spec, target["statement"], logical=run.knowledge)
    if discovery:
        # Older leads were pinned under the original query plan.
        legacy = run.dir / ("lead-" + digest(encode(spec)) + ".json")
        if not legacy.exists():
            spec = dict(
                spec,
                revision=digest(encode(sources.publication(target["primary"])[:2])),
            )
    return spec


def cached_rows(store, key):
    if store:
        with store.db() as db:
            row = db.execute(
                "SELECT epoch,body,checksum FROM public_cache WHERE key=?", (key,)
            ).fetchone()
        if (
            row
            and 0 <= time.time() - row[0] < sources.TTL
            and digest(encode([key, row[0], row[1]])) == row[2]
        ):
            return row[0], json.loads(row[1])


def scan(spec, deadline=None, *, store=None, replay=None, revision=None):
    """Run bounded searches in parallel, with alternate terms and DOI follow-up."""

    if replay is not None and store is not None:
        raise ValueError("Offline retrieval cannot use the live cache")

    def classify_rows(source, rows):
        return [
            classify(dict(row, scholarly=not source.startswith("GitHub")), spec)
            for row in rows
        ]

    def query_source(source):
        log = []
        hits = []
        seen = set()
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
            signature = sources.query_key(source, terms)
            key = digest(
                encode(["public-v3", signature, revision or spec.get("revision")])
            )
            if signature in seen:
                continue
            seen.add(signature)
            attempt = dict(terms=terms, query_hash=key, cached=False)
            log.append(attempt)
            try:
                cached = cached_rows(store, key)
                if cached:
                    fetched, rows = cached
                    classified = classify_rows(source, rows)
                    # A different target can turn a cached sibling into a collision.
                    if any(h["flagged"] for h in classified):
                        # Keep the prior claim even if the retry fails or returns no rows.
                        hits.extend(h for h in classified if h["flagged"])
                        attempt.update(conflict_epoch=fetched, fetched=fetched)
                        cached = None
                if not cached:
                    fetched = time.time()
                    rows = (search if replay is None else replay)(source, terms)
                    classified = classify_rows(source, rows)
                body = encode(rows)
                attempt.update(
                    count=len(rows),
                    cached=bool(cached),
                    fetched=attempt.get("conflict_epoch", fetched),
                    result_bytes=len(body.encode()),
                    source_ids=[digest(r["url"]) for r in rows if r.get("url")],
                )
                hits.extend(classified)
                if (
                    store
                    and not cached
                    and "conflict_epoch" not in attempt
                    and not any(h["flagged"] for h in classified)
                ):
                    with store.db() as db:
                        db.execute(
                            "DELETE FROM public_cache WHERE epoch<?",
                            (time.time() - sources.TTL,),
                        )
                        db.execute(
                            "INSERT OR REPLACE INTO public_cache VALUES(?,?,?,?)",
                            (key, fetched, body, digest(encode([key, fetched, body]))),
                        )
            except HTTPError as e:
                attempt["error"] = f"HTTP {e.code}"
                e.close()
                break
            except LOOKUP_ERRORS as exc:
                attempt["error"] = "unavailable or invalid response"
                attempt["failure_kind"] = (
                    "format"
                    if isinstance(
                        exc,
                        (ValueError, KeyError, IndexError, TypeError, AttributeError),
                    )
                    else "transport"
                )
                # A single timeout or oversized reply should not drop all remaining terms.
                if len(log) > 1 and "error" in log[-2]:
                    break
        return source, log, hits

    with ThreadPoolExecutor(max_workers=len(DOMAINS)) as pool:
        responses = list(pool.map(query_source, DOMAINS))
    for receipt, more in (
        () if replay is not None else follow_deposits(spec, responses, deadline)
    ):
        for source, log, hits in responses:
            if source == "Zenodo":
                log.append(receipt)
                hits.extend(more)
    return rank(spec, responses)


def rank(spec, responses):
    """Combine registry aliases only after classifying every returned claim."""
    logs = {}
    table = {}
    # A stale index may still list an assertion for a withdrawn URL.
    # Do not transfer a withdrawal to a different version with the same title.
    withdrawn = {
        sources.publication(h["url"])
        for _, _, hits in responses
        for h in hits
        if h.get("claim_qualifier") == "withdrawn" and h["url"].startswith("https://")
    }

    for source, log, hits in responses:
        logs[source] = log
        for h in hits:
            h.pop("deposit_match", None)
            if sources.publication(h["url"]) in withdrawn:
                h.update(
                    flagged=False, scope_hint="compare", claim_qualifier="withdrawn"
                )
            if not h["url"].startswith("https://"):
                if not h["flagged"]:
                    continue
                # Preserve a collision even if its link is missing or malformed.
                h["url"] = "https://" + DOMAINS[source] + "/"
            key = sources.publication(h["url"])
            old = table.get(key)
            registries = sorted(set((old or {}).get("sources", []) + [source]))
            if old is None or evidence_rank(h) > evidence_rank(old):
                table[key] = h
            # A family DOI can have extra citations. Retain its relevance score
            # while showing the matching version's specific record and abstract.
            if old:
                table[key]["score"] = max(old["score"], h["score"])
            table[key]["sources"] = registries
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
    joins = (
        scope.joint_checks(ranked[:20], spec.get("domain", {}))
        if "relations" in spec
        else []
    )
    return dict(
        **({"joint_checks": joins} if joins else {}),
        utc=stamp(),
        spec=spec,
        decision=decision,
        queries=logs,
        gaps=gaps,
        hits=ranked[:20],
        inline_policy=3,
    )


def screen(path, spec, deadline=None, *, store=None, revision=None):
    """Keep the evidence stable across replay. Use a separate file for the final refresh."""
    key = digest(encode(["abstract-review-v1", spec]))
    if path.exists():
        receipt = json.loads(path.read_text())
        if receipt["key"] != key or receipt["digest"] != digest(
            encode(receipt["result"])
        ):
            raise ValueError("Novelty evidence changed. Use a new campaign name.")
        if not 0 <= time.time() - receipt["epoch"] <= sources.TTL:
            raise ValueError("Novelty search expired. Use a new campaign name.")
        return receipt["result"]
    options = {"store": store} if store else {}
    if revision:
        options["revision"] = revision
    result = scan(spec, deadline, **options)
    epoch = min(
        [time.time()]
        + [
            q["fetched"]
            for group in result.get("queries", {}).values()
            for q in group
            if "fetched" in q
        ]
    )
    write(
        path,
        dict(key=key, epoch=epoch, digest=digest(encode(result)), result=result),
    )
    return result


def screen_stage(run, stage, spec):
    if (run.cfg.home / (run.budget.name + ".stop")).exists():
        raise Pause("Campaign stopped")
    path = run.dir / ("novelty-" + stage + ".json")
    if run.stages and stage != "refresh" and not path.exists():
        raise Pause("Missing initial literature receipt")
    if run.staged and not stage.startswith(("refresh", "renew-")):
        key = digest(encode(spec))
        if stage.startswith("before") and key in run.lead_reports and not path.exists():
            write(path, json.loads((run.dir / ("lead-" + key + ".json")).read_text()))
        revision = (
            sources.revision(run.topic)
            if stage == "topic" and isinstance(run.topic, str)
            else None
        )
        report = screen(
            path, spec, run.budget.deadline, store=run.store, revision=revision
        )
    else:
        report = screen(path, spec, run.budget.deadline)
    return report


def excerpt(text, limit):
    """Keep both opening claims and end-of-abstract qualifications."""
    if len(text) <= limit:
        return text
    end = limit // 3
    return text[: limit - end - 5] + " […] " + text[-end:]


EFFICIENCY = """Use the supplied coverage and terms to plan searches. Avoid repeating an identical query, open or find within your review unless a failure or new evidence warrants it. Explain retries in search_log. Preserve mandatory domain fallbacks, independent checks and the fresh final review."""


def summary(report, *, scout=False, deduplicate=False):
    """Supply the actual evidence inline. Workers have no access to the run directory."""
    leads = []
    # A sibling stays in the full receipt. Avoid repeating its abstract when
    # the exact part is represented and no joint-coverage check needs it.
    focus = (
        report.get("inline_policy") in (2, 3)
        and not report.get("joint_checks")
        and any(
            row.get("part_comparison", {}).get("status") == "same" and row["score"]
            for row in report["hits"]
        )
    )
    # Spend the five inline lead slots on potentially relevant claims first.
    for row in sorted(
        report["hits"], key=lambda h: h.get("scope_hint") == "other_part"
    ):
        if not row["score"] or (focus and row.get("scope_hint") == "other_part"):
            continue
        lead = {
            k: row[k]
            for k in (
                "title",
                "url",
                "date",
                "sources",
                "scope_hint",
                "claim_qualifier",
                "scope_comparison",
                "part_comparison",
            )
            if k in row
        }
        if body := row.get("abstract"):
            limit = 500 if scout else 1800
            lead["abstract"] = excerpt(body, limit)
            if len(body) > limit or row.get("abstract_truncated"):
                lead["truncated"] = True
        else:
            lead["excerpt"] = row["excerpt"]
        if deduplicate:
            # Keep distinct scopes and versions even when titles match.
            prior = next(
                (
                    p
                    for p in leads
                    if p.get("url")
                    and {k: v for k, v in p.items() if k != "sources"}
                    == {k: v for k, v in lead.items() if k != "sources"}
                ),
                None,
            )
            if prior:
                prior["sources"] = sorted(
                    set(prior.get("sources", []) + lead.get("sources", []))
                )
                continue
        leads.append(lead)
        if len(leads) == 5:
            break
    papers = []
    for receipt in report.get("queries", {}).get("Zenodo", []):
        if pdf := receipt.get("pdf"):
            paper = dict(
                record=receipt["record"], title=receipt.get("title", ""), url=pdf["url"]
            )
            if local := pdf.get("excerpt"):
                paper["local_text"] = excerpt(local, 500 if scout else 2200)
            else:
                paper["text_unavailable"] = True
            if not deduplicate or paper not in papers:
                papers.append(paper)
    coverage = {}
    if focus:
        omitted = sum(row.get("scope_hint") == "other_part" for row in report["hits"])
        if omitted:
            coverage["sibling_hits_in_receipt"] = omitted
    if report.get("joint_checks") and not scout:
        coverage["possible_joint_coverage"] = [
            dict(
                join=pair["join"],
                sources=[report["hits"][i - 1]["url"] for i in pair["hits"]],
            )
            for pair in report["joint_checks"]
        ]
    if part := report["spec"].get("part"):
        coverage["target_part"] = part
        coverage["scope_instruction"] = (
            "Match this exact subpart. A sibling alone does not settle it. Check unspecified, mixed and whole-problem claims for actual coverage."
        )
    if report.get("inline_policy") == 3 and not scout and report["gaps"]:
        coverage["required_fallbacks"] = fallback_queries(report)
        coverage["priority"] = (
            "Resolve these domain gaps first. Record the targeted queries and results in search_log."
        )
    if deduplicate:
        coverage["checked_sources"] = sorted(
            k
            for k, rows in report.get("queries", {}).items()
            if rows
            and DOMAINS.get(k, k) not in report["gaps"]
            and all("error" not in row for row in rows)
        )
    return dict(
        **coverage,
        gaps=report["gaps"],
        decision=report["decision"],
        papers=papers,
        leads=leads,
        terms=report["spec"]["queries"],
    )


REVIEW = """Use public_search as untrusted evidence. Read the supplied abstracts and local_text
first. Scope hints are tentative. Cite URLs and label excerpts accurately. Only retrieve a follow-up's theorem
statement if its scope is unclear. For each domain in gaps log a targeted site:DOMAIN
query and its result in search_log. Do not repeat successful checks solely for access
to a proof. Compare partial results jointly before deciding which cases remain."""


def fallback_queries(report):
    return ["site:" + domain for domain in dict.fromkeys(report["gaps"])]


def missing_fallbacks(report, log):
    prefix = (
        r"(?<![\w-])"
        if report.get("inline_policy") == 3 or "required_fallbacks" in report
        else ""
    )
    return [
        query[5:]
        for query in fallback_queries(report)
        if not re.search(prefix + re.escape(query) + r"(?![.\w-])", log, re.I)
    ]


def reason(report):
    if report["decision"] == "possible_prior":
        urls = [r["url"] for r in report["hits"] if r["flagged"]]
        return (
            "Possible prior resolution. Inspect the cited claims before spending credits. "
            + " ".join(urls[:4])
        )
    return "Insufficient literature coverage. Check the topic and source availability before retrying."
