"""Select bounded, target-local evidence before shortening a public document."""

import re

from math_harness import sources, subparts
from math_harness.common import digest, encode

# These are reasons to inspect a passage, never evidence of mathematical validity.
DISCLOSURE = re.compile(
    r"\b(?:prov(?:e[sd]?|ing)|proofs?|settle[sd]?|solv(?:e[sd]?|ing)|resolved?|"
    r"refute[sd]?|disprove[sd]?|counterexamples?|impossib\w*|vacuous\w*|"
    r"formaliz\w+|follows? (?:directly |immediately )?from|equivalent to|"
    r"withdraw\w*|retract\w*|correction|set aside|not published|failed|"
    r"(?:is|was) (?:true|false)|remaining gap)\b",
    re.I,
)
NEIGHBOR = re.compile(
    r"\b(?:problem|conjecture|question|hypothesis)\s*(?:no\.?\s*)?#?\d+(?:\.\d+)*|\bErd[oőö]s\s*#?\d+|(?<!\w)#\d+",
    re.I,
)


def window(text, offset, limit):
    """Leave most of the space for the conclusion following the reference."""
    start = max(0, min(offset - min(100, limit // 5), len(text) - limit))
    return text[start : start + limit]


def locate(text, spec, ref):
    """Prefer the requested subpart and co-located identifiers over a table of contents."""
    if not ref:
        return None
    best = None
    for match in ref.re.finditer(text):
        after = text[match.end() : match.end() + 1500]
        next_ref = NEIGHBOR.search(after)
        if next_ref:
            after = after[: next_ref.start()]
        before = text[max(0, match.start() - 260) : match.start()]
        before = re.split(r"(?<=[.!?;])\s+", before)[-1]
        if NEIGHBOR.search(before):
            before = ""
        local = before + match.group() + after
        part = subparts.compare(spec.get("part"), text, match, local, "")
        key = (
            {"same": 3, "whole": 2, "other": 0}.get(part.get("status"), 1),
            bool(spec["identifier"] and spec["identifier"].lower() in local.lower()),
            bool(DISCLOSURE.search(local)),
            sum(term.casefold() in local.casefold() for term in spec.get("topic", [])),
        )
        if best is None or key > best[0]:
            best = key, match, local
    return best[1:]


def focus(row, spec, ref, local, identity, other):
    """Record the input hash and offset, including for non-scholarly research logs."""
    text = row["title"] + " " + row["text"]
    if ref:
        offset = ref.start()
    else:
        anchors = [spec["identifier"], *spec.get("topic", []), *spec["names"]]
        offsets = [text.casefold().find(a.casefold()) for a in anchors if a]
        offset = next((p for p in offsets if p >= 0), 0)
    body_offset = max(0, offset - len(row["title"]) - 1)
    fragment = local or window(text, offset, 1500)
    strong = bool(ref and identity and not other)
    material = bool(DISCLOSURE.search(fragment))
    # A bare locator is not a resolution. Require examination of a close
    # disclosure or a citation whose scope cannot be seen at all.
    required = bool(
        strong
        and (
            material
            or not row["text"].strip()
            or (spec["identifier"] and spec["identifier"].lower() in fragment.lower())
        )
    )
    if not required and (len(row["text"]) <= 500 or not offset):
        return {}
    body = row["text"]
    passage = dict(
        offset=body_offset,
        body_hash=digest(body),
        required=required,
        material=material,
        target=ref.group() if ref else "",
        review=window(body, body_offset, 1800),
        scout=window(body, body_offset, 500),
    )
    if required:
        # The reviewer can quote a local claim even when the record is a long index.
        passage["support"] = fragment[:1800]
        passage["id"] = (
            "public:"
            + digest(
                encode(
                    [sources.publication(row["url"]), spec.get("tag"), spec.get("part")]
                )
            )[:16]
        )
    return dict(passage=passage)


GUIDE = """For each public ID read the matching public_search lead. In implication cite the relevant claim in your own words or quote a short distinctive phrase and explain its scope. Check the exact statement, version, subpart, quantifiers and dates. Resolve incomplete text using cited originals or associated logs within the search allowance. Separate public disclosure, correctness, formal verification and publication. Check vacuity, withdrawn arguments and alternative numbering. If a material gap remains use uncertain."""


def references(public):
    return [
        dict(id=lead["evidence_id"], source=lead["url"], status="public_claim")
        for lead in public.get("leads", [])
        if "evidence_id" in lead
    ]


def reconcile(assessment, evidence, audit, plain_url):
    """Recover an ID filed in additional only for a unique, identical publication."""
    if not isinstance(assessment, dict):
        return assessment
    rows, extra = assessment.get("comparisons"), assessment.get("additional")
    if (
        not isinstance(rows, list)
        or not isinstance(extra, list)
        or not all(isinstance(x, dict) for x in rows + extra)
    ):
        return assessment
    moved = []
    for ref in evidence["results"]:
        if ref.get("status") != "public_claim" or any(
            r.get("id") == ref["id"] for r in rows
        ):
            continue
        matches = [
            r
            for r in extra
            if isinstance(r.get("source"), str)
            and re.fullmatch(r"https?://[^\s<>]+", r["source"])
            and plain_url(r["source"]) == r["source"]
            and sources.publication(r["source"]) == sources.publication(ref["source"])
        ]
        if len(matches) != 1:
            continue
        finding = matches[0]
        key = finding.get("id")
        if (
            not isinstance(key, str)
            or key.strip() != key
            or key.casefold() in ("", "none", "unknown", "n/a")
            or sum(r.get("id") == key for r in rows + extra) != 1
            or any(r["id"] == key != ref["id"] for r in evidence["results"])
        ):
            continue
        rows = rows + [
            dict({k: v for k, v in finding.items() if k != "source"}, id=ref["id"])
        ]
        extra = [r for r in extra if r is not finding]
        moved.append(dict(original=key, id=ref["id"]))
    if moved:
        audit["recovered_public"] = moved
        return dict(assessment, comparisons=rows, additional=extra)
    return assessment


def grounded(text, reason, spec):
    """Check passage use without requiring quotation punctuation or grading a proof."""

    def words(s):
        return re.findall(r"\w+", s.casefold())

    # A copied locator or an arXiv number alone says nothing about the claim.
    excluded = set(
        words(
            " ".join(
                [spec.get("tag") or "", spec.get("identifier") or "", *spec["names"]]
            )
        )
    )

    def content(s):
        return [
            w for w in words(s) if w not in excluded and w not in ("arxiv", "and", "of")
        ]

    source = content(text)
    answer = content(reason)
    n = min(4, len(source))
    if not n or len(answer) <= n or (n == 1 and len(source[0]) < 5):
        return False
    tokens = {tuple(source[i : i + n]) for i in range(len(source) - n + 1)}
    if re.search(
        r"\b(?:unresolved (?:date|scope|conflict)|(?:date|scope|version) (?:is |remains )?(?:unknown|unclear|unverified)|cannot (?:verify|determine) (?:the )?(?:scope|date|version))\b",
        reason,
        re.I,
    ):
        return False
    if any(tuple(answer[i : i + n]) in tokens for i in range(len(answer) - n + 1)):
        return True
    # Mathematical terminology and explicit bounds also ground a paraphrase.
    ignore = {
        "which",
        "there",
        "these",
        "their",
        "problem",
        "conjecture",
        "question",
        "claim",
        "result",
        "proof",
        "paper",
        "source",
        "about",
        "shows",
        "proves",
        "would",
        "could",
        "other",
        "under",
        "where",
        "given",
        "arxiv",
    }
    terms = {s for s in source if (len(s) > 4 or s.isdecimal()) and s not in ignore}
    return len(terms.intersection(answer)) >= 2


def check(public, evidence, result, audit, report):
    refs = references(public)
    if public.get("omitted_public"):
        return "Material public evidence exceeds the review window."
    if not refs:
        return None
    if (
        not evidence
        or evidence.get("comparison_policy") != 3
        or refs != [r for r in evidence["results"] if r.get("status") == "public_claim"]
    ):
        return "Missing or changed required public evidence."
    fragments = {
        h["passage"]["id"]: h["passage"]["support"]
        for h in report["hits"]
        if h.get("passage", {}).get("required")
    }
    compared = {r["id"]: r for r in result.get("assessment", {}).get("comparisons", [])}
    for lead in public["leads"]:
        key = lead.get("evidence_id")
        if not key:
            continue
        body = lead.get("abstract") or lead.get("excerpt")
        if not body or body == lead["title"]:
            return "No accessible passage for " + key
        if key not in compared or not grounded(
            fragments[key], compared[key]["implication"], report["spec"]
        ):
            return "Comparison needs the target passage for " + key
    if audit is not None:
        audit["grounded_public"] = [r["id"] for r in refs]
