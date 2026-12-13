"""Local candidate validation and offline replay. No network or model access."""

import re
from urllib.parse import urlsplit

import novelty
import profiles
from roles import schema

BASE = ("identity", "primary", "statement")
DETAIL = ("impact", "attack", "family", "rationale", "ratings")
URL = r"^https?://[^/\s]+/[^\s<>]*$"
LEADS = """Find up to three distinct published questions fitting the request and profile.
Use a short search and verify each statement at the primary source. Return a durable
source-id#statement/subpart, one plain versioned HTTP(S) URL and the exact statement with
all quantifiers. No Markdown in primary. Do not solve, rate or deeply review follow-ups.
Skip known solutions and excluded identities. Summarize exclusions with identity and
reason. For a specific question use scope=exact, consider it alone and never substitute.
Return select for viable leads or skip with [] when none survive. Local screening follows."""
ASSESS = """Assess only the indexed leads using supplied evidence. Return one assessment
per index. Do not change the question or claim novelty. Rate every factor independently
from 0 (negligible barrier) to 100 (severe). Justify the ratings, classify the family,
explain impact and give a concise attack including what would refute the full claim.
Ambiguous follow-ups belong to the literature reviewer."""
REPAIR = """Correct only the named fields for this one item using the supplied data.
No search, new citations, invented facts or changes to the mathematical statement.
For a URL extract the sole literal URL already in primary. Return unresolved if unsure."""


def identity(value):
    key = "".join(value.casefold().split())
    # Strip only a publication version. Preserve every mathematical subpart.
    key = re.sub(
        r"^(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|arxiv:)(?=\d{4}\.\d{4,5})",
        "",
        key,
    )
    return re.sub(r"^(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?=#|$)", r"\1", key)


def plain_url(text):
    text = text.strip()
    wrapper = re.fullmatch(
        r"\[[^\[\]]*\]\((https?://[^\s]+)\)|<(https?://[^\s]+)>", text
    )
    if wrapper:
        text = wrapper[1] or wrapper[2]
    if not re.fullmatch(URL, text) or "\\" in text or any(ord(k) < 32 for k in text):
        return None
    try:
        parts = urlsplit(text)
        if (
            not parts.hostname
            or parts.username is not None
            or parts.port == 0
            or not re.fullmatch(r"[\w.:-]+", parts.hostname)
            or text.count("://") != 1
            or any(ch in text for ch in '"\x60{}|')
            or parts.netloc.endswith(":")
        ):
            return None
    except ValueError:
        return None
    return text


def contract(role, inputs):
    full, prompt = profiles.contract("scout", schema("scout"))
    fields = full["properties"]["candidates"]["items"]["properties"]
    fields["primary"]["pattern"] = URL
    if role == "scout":
        if inputs.get("specific_request"):
            full["properties"]["candidates"]["maxItems"] = 1
            return full, prompt + " Use only a plain URL in primary, without Markdown."
        props = full["properties"]
        props["candidates"]["items"] = profiles.obj({k: fields[k] for k in BASE})
        props["exclusions"] = dict(
            type="array",
            maxItems=6,
            items=profiles.obj(
                dict(identity=dict(type="string"), reason=dict(type="string"))
            ),
        )
        return profiles.obj(props), LEADS
    if role == "assessor":
        item = profiles.obj(
            dict(index=dict(type="integer"), **{k: fields[k] for k in DETAIL})
        )
        return profiles.obj(
            dict(assessments=dict(type="array", maxItems=3, items=item))
        ), ASSESS
    return profiles.obj(
        dict(
            decision=dict(type="string", enum=["correct", "unresolved"]),
            patch=profiles.obj({k: fields[k] for k in inputs["fields"]}),
        )
    ), REPAIR


def issue(i, field, code):
    return dict(index=i, field=field, code=code)


def inspect(data, *, full=False, count=None, exact=False):
    """Return validated siblings and indexed diagnostics. Never turn an invalid batch into a skip."""
    assessment = count is not None
    key = "assessments" if assessment else "candidates"
    errors = []
    fixes = []
    accepted = []
    checks = []

    def reject(code):
        errors.append(issue(None, "report", code))
        return dict(accepted=None, errors=errors, fixes=fixes, checks=checks)

    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        return reject("bad_envelope")
    items = data[key]
    if assessment:
        if set(data) != {key} or not items or len(items) > count:
            return reject("bad_assessment_count")
    else:
        if (
            set(data) - {"decision", "scope", "comparison", key, "exclusions"}
            or data.get("scope") not in ("exact", "discovery")
            or not isinstance(data.get("comparison"), str)
            or not data["comparison"].strip()
        ):
            return reject("bad_envelope")
        if exact and data["scope"] != "exact":
            return reject("scope_mismatch")
        if len(items) > (1 if exact or data["scope"] == "exact" else 3):
            return reject("bad_count")
        if data.get("decision") != ("select" if items else "skip"):
            return reject("decision_mismatch")
        excluded = data.get("exclusions", [])
        if (
            not isinstance(excluded, list)
            or len(excluded) > 6
            or any(
                not isinstance(x, dict)
                or set(x) != {"identity", "reason"}
                or not all(isinstance(v, str) and v.strip() for v in x.values())
                for x in excluded
            )
        ):
            return reject("bad_exclusions")
    groups = {}
    claims = {}
    if not assessment:
        for item in items:
            if isinstance(item, dict) and all(
                isinstance(item.get(k), str) and item[k].strip()
                for k in ("identity", "statement")
            ):
                claims.setdefault(identity(item["identity"]), set()).add(
                    item["statement"]
                )
    for i, raw in enumerate(items):
        c = raw.copy() if isinstance(raw, dict) else {}
        checks.append(
            dict(
                index=i,
                identity=c.get("identity")
                if isinstance(c.get("identity"), str)
                else None,
            )
        )
        details = assessment or full or bool(set(c) & set(DETAIL))
        required = set(DETAIL) if details else set()
        required.update(("index",) if assessment else BASE)
        if set(c) - required:
            errors.append(issue(i, "candidate", "extra_fields"))
        for field in sorted(required):
            value = c.get(field)
            code = None
            if field == "index":
                if type(value) is not int or not 0 <= value < count:
                    code = "unknown_index"
            elif field == "ratings":
                try:
                    profiles.score(value)
                except ValueError:
                    code = "invalid_ratings"
            elif not isinstance(value, str) or not value.strip():
                code = "missing_text"
            elif field == "family":
                family = value.strip().casefold()
                if family not in profiles.FAMILIES:
                    code = "invalid_family"
                else:
                    c[field] = family
            elif field == "primary":
                if url := plain_url(value):
                    c[field] = url
                else:
                    code = "invalid_url"
            elif field == "identity":
                c[field] = value.strip()
                if len(claims.get(identity(value), ())) > 1:
                    code = "conflict"
            if code:
                errors.append(issue(i, field, code))
            elif c[field] != value:
                fixes.append(issue(i, field, "normalized"))
        if not any(e["index"] == i for e in errors):
            name = c["index"] if assessment else identity(c["identity"])
            groups.setdefault(name, []).append((i, c))
    for group in groups.values():
        first = group[0][1]
        if len(group) > 1:
            # A shared key does not establish equivalence of mathematical statements.
            if assessment or any(
                (c["statement"], c["primary"]) != (first["statement"], first["primary"])
                for _, c in group
            ):
                errors.extend(
                    issue(i, "index" if assessment else "identity", "conflict")
                    for i, _ in group
                )
                continue
            errors.extend(issue(i, "identity", "duplicate") for i, _ in group[1:])
        accepted.append(first)
    if assessment:
        for j in sorted(set(range(count)) - set(groups)):
            errors.append(issue(None, "index", f"missing_{j}"))
    for check in checks:
        check["valid"] = not any(e["index"] == check["index"] for e in errors)
    result = {**data, key: accepted} if accepted or not items else None
    return dict(accepted=result, errors=errors, fixes=fixes, checks=checks)


def repair_input(data, diagnostic, assessment, leads):
    """No model recovery for missing sources, ambiguous identity or conflicting statements."""
    key = "assessments" if assessment else "candidates"
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        return None
    for i, c in enumerate(data[key]):
        if not isinstance(c, dict):
            continue
        fields = sorted({e["field"] for e in diagnostic["errors"] if e["index"] == i})
        if (
            not fields
            or set(fields) - {"family", "ratings", "primary"}
            or any(not c.get(field) for field in fields)
        ):
            continue
        context = {}
        if "primary" in fields:
            if not isinstance(c.get("primary"), str):
                continue
            links = re.findall(r'https?://[^\s<>"\[\]]+', c["primary"])
            if len(links) != 1 or not plain_url(links[0]):
                continue
            context["literal"] = links[0]
        if assessment:
            context["lead"] = leads[c["index"]]
        return dict(fields=fields, item=c, position=i, **context)
    return None


def valid_ratings(value):
    try:
        profiles.score(value)
        return True
    except ValueError:
        return False


def diagnose(role, data, inputs):
    if role == "discovery_repair":
        valid = (
            isinstance(data, dict)
            and set(data) == {"decision", "patch"}
            and data["decision"] == "correct"
            and isinstance(data["patch"], dict)
            and set(data["patch"]) == set(inputs["fields"])
            and (
                "family" not in inputs["fields"]
                or data["patch"]["family"] in profiles.FAMILIES
            )
            and (
                "ratings" not in inputs["fields"]
                or valid_ratings(data["patch"]["ratings"])
            )
            and (
                "literal" not in inputs or data["patch"]["primary"] == inputs["literal"]
            )
        )
        return dict(
            accepted=data if valid else None,
            checks=[],
            fixes=[],
            errors=[] if valid else [issue(None, "patch", "unresolved")],
        )
    fixed = inputs.get("specific_request", False)
    report = inspect(
        data,
        full=fixed,
        exact=fixed,
        count=len(inputs["leads"]) if role == "assessor" else None,
    )
    if fixed and report["accepted"] and data["candidates"]:
        wanted = inputs.get("locator", {})
        c = data["candidates"][0]
        found = novelty.plan(c["identity"] + " " + c["primary"])
        expected = wanted.get("identifier", "").casefold()
        actual = found["identifier"].casefold()
        if (expected and actual and expected != actual) or (
            wanted.get("tag")
            and found["tag"]
            and wanted["tag"].split()[-1].casefold()
            != found["tag"].split()[-1].casefold()
        ):
            report["errors"].append(issue(0, "identity", "target_mismatch"))
            report["checks"][0]["valid"] = False
            report["accepted"] = None
    return report
