"""Match a public result against a precise mathematical target without fetching data."""

import html
import re
import unicodedata

from math_harness import passages, scope, sources, subparts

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


def hit(title, url, body, date):
    return dict(
        title=clean(title)[:250],
        url=str(url or "")[:400],
        text=clean(body)[:18000],
        date=str(date or "")[:10],
    )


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


def framing(row, ref, clause, local):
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
    context = clause + " " + local
    if in_title and re.search(r"\b(?:only under|additional hypothesis)\b", local, re.I):
        return "conditional"
    for name, pattern in FRAMING.items():
        if pattern.search(context if name in ("withdrawn", "failed") else clause):
            return name
    if NEGATED.search(clause) or (in_title and NEGATED.search(local)):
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
    local = ""
    if ref:
        ref, local = passages.locate(text, spec, ref)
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

    # Keep the original clause for automatic vetoes. Broader context is a
    # review lead only. Unrelated entries must not qualify the target.
    scoped_text = (
        local if ref and (len(text) > 1800 or len(NUMBER.findall(text)) > 1) else text
    )
    qualifier = framing(row, ref, clause, local)
    if (
        local
        and not qualifier
        and re.search(
            r"\b(?:vacuous\w*|set aside|not published|superseded|erratum|correction)\b",
            local,
            re.I,
        )
    ):
        qualifier = "compare"
    if scoped_text != text and not spec["named"] and (names or identifier):
        anchor = fold(row["title"] + " " + local)
        if not (
            (identifier and identifier.lower() in local.lower())
            or (names and all(fold(name) in anchor.split() for name in names))
        ):
            qualifier = qualifier or "compare"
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
    comparison = (
        scope.compare(
            spec["domain"],
            scoped_text,
            re.search(re.escape(ref.group()), scoped_text)
            if ref and scoped_text != text
            else ref,
        )
        if "domain" in spec
        else {}
    )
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
        else bool(LIMITED.search(scoped_text))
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
            and not LIMITED.search(scoped_text)
        )
    )
    # An explicit cross-reference can give two numbers for the same statement.
    if ref and cited and identifier and "domain" in spec:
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
            alias_scope = scope.compare(spec["domain"], text, ref)
            if "relations" in spec:
                alias_scope = scope.logical(spec["relations"], clause, alias_scope)
            if alias_scope.get("status") == "compatible":
                claim = True
                comparison = alias_scope
                limited = False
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
    # Hexagon and arXiv assign independent identifiers of the same shape.
    followup = not row["url"].startswith("https://hexagonmath.org/") and any(
        n in row["url"] for n in spec.get("followups", [])
    )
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
        **passages.focus(
            row,
            spec,
            ref,
            local,
            authors or cited or spec["named"] or focused,
            part.get("status") == "other",
        ),
        excerpt=snippet[:380],
        **{k: row[k] for k in ("title", "url", "date")},
    )
