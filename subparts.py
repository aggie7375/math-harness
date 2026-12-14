"""Local comparison of numbered subquestions. Public queries keep the parent citation."""

import re

# Keep letters, Roman and decimal labels distinct. A publisher may use both (a)
# and (i) at different levels. Unsupported aliases must go to scope review.
LABEL = r"(?:[ivx]{1,6}|[a-z]|\d{1,3})"
TOKEN = rf"(?:\(\s*{LABEL}\s*\)|{LABEL}(?![a-z0-9]))"
PART = rf"(?<![a-z0-9])(?:sub)?parts?(?!s)[\s._:/#–—-]*({TOKEN})"
MARKER = re.compile(PART, re.I)
SUFFIX = re.compile(
    rf"^(?:[\s,._:/#(–—-]*(?:sub)?parts?(?!s)[\s._:/#–—-]*({TOKEN})"
    rf"|[\s,:._/-]*(\(\s*{LABEL}\s*\))"
    rf"|[/#_-]({TOKEN})|((?:[ivx]{{1,6}}|[a-z]))(?![a-z0-9]))",
    re.I,
)
PREFIX = re.compile(
    PART + r"\s+(?:of|in)\s+(?:the\s+)?(?:erd[oőö]s(?:['’]s)?\s+)?$", re.I
)
WHOLE = re.compile(
    r"\b(?:all (?:the )?(?:\d+ )?parts|both parts|entire problem|entire conjecture|in its entirety)\b",
    re.I,
)
ERDOS = r"(?:\berd[oőö]s(?:problems)?[\s_:/-]*#?\s*|erdosproblems\.com[/#])"
# Require the complete numeric locator. Permit attached labels such as 4.2b.
END = r"(?=(?:[ivx]{1,6}|[a-z])?(?![a-z0-9]|\.\d))"


def label(value):
    return value.strip("() ").casefold()


def adjacent(text, ref):
    """Read only a label attached to the citation, never a later exclusion."""
    after = SUFFIX.match(text[ref.end() : ref.end() + 60])
    if after:
        return label(next(v for v in after.groups() if v))
    before = PREFIX.search(text[max(0, ref.start() - 80) : ref.start()])
    if before:
        return label(before[1])
    return None


def requested(text, ref):
    """A combined request must not be silently narrowed to the first part."""
    part = adjacent(text, ref)
    tail = text[ref.end() : ref.end() + 80]
    if part and re.search(r"\)\s*(?:and|&|/)\s*(?:part\s*)?\(", tail, re.I):
        return None
    return part


def locator(text):
    return re.search(r"(?:" + ERDOS + r"|#)(\d+(?:\.\d+)*)" + END, text, re.I)


def compare(wanted, text, ref, clause, url):
    """Disjoint and unresolved scopes remain visible to the literature reviewer."""
    if not ref:
        return {}
    attached = adjacent(text, ref)
    found = {label(m[1]) for m in MARKER.finditer(clause)}
    if attached:
        found.add(attached)
        # Catch bare sibling labels in contrasts such as "(i) open, (ii) proved".
        found.update(
            label(m[1])
            for m in re.finditer(rf"(?<!\w)\(\s*({LABEL})\s*\)", clause, re.I)
        )
    # A repository slug can disambiguate an otherwise unqualified title.
    # A URL alone is never sufficient evidence for a matching resolution.
    hints = {label(m[1]) for m in MARKER.finditer(url.split("?")[0])}
    if not (wanted or found or hints):
        return {}
    if (
        WHOLE.search(clause)
        and not re.search(
            r"\b(?:only|except|excluding|open|unresolved|not)\b", clause, re.I
        )
        and (not found or not wanted or wanted in found)
    ):
        status = "whole"
    elif len(found | hints) > 1 or re.search(
        r"\bparts\s+|\)\s*(?:,|and|or|&|/)?\s*\(|\.parts\.\w+\.\w+|\bis (?:still )?open\b",
        clause,
        re.I,
    ):
        status = "ambiguous"
    elif wanted and attached == wanted:
        status = "same"
    elif wanted and (found or hints) and wanted not in found | hints:
        status = "other"
    else:
        status = "ambiguous"
    return dict(target=wanted, observed=sorted(found | hints), status=status)
