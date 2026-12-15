"""Scout contracts, deterministic difficulty scoring and profile matching."""

import re

from math_harness import targets
from math_harness.roles import ROLES

LIMITS = {
    "economy": dict(workers=2, strategies=2, search=5, depth=2, repairs=1, cap=12),
    "balanced": dict(workers=3, strategies=3, search=8, depth=2, repairs=1, cap=18),
    "intensive": dict(workers=4, strategies=4, search=14, depth=3, repairs=2, cap=32),
}
# Fresh rounds, leads per round and discovery launches including initial reviews.
DISCOVERY = {"economy": (5, 3, 10), "balanced": (8, 4, 16), "intensive": (12, 5, 24)}
BANDS = {"economy": (0, 35), "balanced": (36, 65), "intensive": (66, 100)}
WEIGHTS = dict(
    proof_complexity=20,
    prerequisites=15,
    scarcity_of_strategies=15,
    gap_after_partial_results=15,
    computational_barriers=10,
    remaining_obstacles=10,
    counterexample_difficulty=10,
    formalization_difficulty=5,
)
FAMILIES = [
    "extremal",
    "existence",
    "classification",
    "inequality",
    "identity",
    "bounds",
    "other",
]

SCOUT = """Assess up to three distinct, substantial published questions in one call. For discovery,
seek several questions in the requested difficulty band. Follow any supplied shortlist.
For a specific request (including specific_request=true), set scope=exact and assess it alone regardless
of difficulty. Never replace or weaken it. For each candidate verify the versioned primary
URL, durable source-id#statement-number/subpart identity, precise definitions and quantifiers.
Use supplied abstracts for follow-ups. Omit unverified targets and known full solution claims.
Refer ambiguous follow-up claims to the reviewer. Explain impact and provide a self-contained
attack including what would refute the statement and what would be only partial.
Rate each difficulty factor independently from 0 (negligible barrier) to 100 (severe).
Give a short rationale citing the main obstacles, partial progress and available methods.
Use the most specific family. Do not adjust ratings to fit a band. Return select with
all viable candidates for local ranking or skip with an empty list. Explain exclusions
in comparison."""

PROGRESS = """
Report progress relative to the previous argument. In deduction state only a genuinely
new mathematical consequence with its exact scope, or 'none'. For a partial answer
use progress=advance only for a new deduction. Use reformulation for an equivalent
restatement and blocked for no progress. For a pending experiment or lemma request
use pending. Name the single main unresolved obstacle in concise mathematical terms
or 'none' if resolved. Reuse identical wording for an unchanged obstacle."""


def obj(fields):
    return dict(
        type="object",
        properties=fields,
        required=list(fields),
        additionalProperties=False,
    )


def contract(role, original):
    if role == "scout":
        fields = {k: dict(type="string") for k in (*ROLES["scout"][1][1:], "rationale")}
        fields["family"] = dict(type="string", enum=FAMILIES)
        fields["ratings"] = obj(
            {k: dict(type="integer", minimum=0, maximum=100) for k in WEIGHTS}
        )
        return obj(
            dict(
                decision=original["properties"]["decision"],
                comparison=dict(type="string"),
                scope=dict(type="string", enum=["exact", "discovery"]),
                candidates=dict(type="array", items=obj(fields), maxItems=3),
            )
        ), SCOUT
    if role == "worker":
        return obj(
            dict(
                **original["properties"],
                progress=dict(
                    type="string",
                    enum=["advance", "reformulation", "blocked", "pending"],
                ),
                deduction=dict(type="string"),
                obstacle=dict(type="string"),
            )
        ), ROLES[role][2] + PROGRESS
    return original, ROLES[role][2]


def band(score):
    if type(score) is not int or not 0 <= score <= 100:
        raise ValueError("Invalid difficulty score")
    return next(k for k, (low, high) in BANDS.items() if low <= score <= high)


def score(ratings):
    if (
        not isinstance(ratings, dict)
        or ratings.keys() != WEIGHTS.keys()
        or any(type(v) is not int or not 0 <= v <= 100 for v in ratings.values())
    ):
        raise ValueError("Invalid difficulty factors")
    return (sum(ratings[k] * w for k, w in WEIGHTS.items()) + 50) // 100


def validate_scout(data, limit=3):
    if (
        not isinstance(data, dict)
        or set(data) != {"decision", "scope", "comparison", "candidates"}
        or data["scope"] not in ("exact", "discovery")
        or not isinstance(data["comparison"], str)
        or not data["comparison"].strip()
    ):
        raise ValueError("Invalid scout report")
    items = data["candidates"]
    if (
        not isinstance(items, list)
        or len(items) > (1 if data["scope"] == "exact" else limit)
        or data["decision"] != ("select" if items else "skip")
    ):
        raise ValueError("Bad candidate count or decision")
    seen = set()
    fields = (*ROLES["scout"][1][1:], "rationale", "family")
    for c in items:
        if (
            not isinstance(c, dict)
            or set(c) != {*fields, "ratings"}
            or any(not isinstance(c[k], str) or not c[k].strip() for k in fields)
        ):
            raise ValueError("Incomplete candidate")
        key = targets.identity(c["identity"])
        if (
            key in seen
            or c["family"] not in FAMILIES
            or not re.match(r"https?://[^/\s]+/", c["primary"])
        ):
            raise ValueError("Duplicate candidate or invalid family or source")
        seen.add(key)
        score(c["ratings"])


def rank(candidates, profile, history, fixed):
    """Use the same selection rule for live candidates and offline replay."""
    ranked = []
    for c in candidates:
        raw = score(c["ratings"])
        adjusted = min(100, max(0, raw + history["offset"]))
        family = history["families"].get(c["family"], {})
        # A weak prior favors a productive family only for close scores.
        bonus = family.get("bonus", 0)
        ranked.append(
            dict(
                identity=c["identity"],
                family=c["family"],
                raw=raw,
                score=adjusted,
                band=band(adjusted),
                eligible=fixed or band(adjusted) == profile,
                rank_cost=adjusted - bonus,
                ratings=c["ratings"],
                rationale=c["rationale"],
            )
        )
    ranked.sort(key=lambda x: (not x["eligible"], x["rank_cost"], x["identity"]))
    winner = ranked[0] if ranked and ranked[0]["eligible"] else None
    return dict(
        profile=profile,
        exact=fixed,
        ranking=ranked,
        selected=winner,
        calibration=history,
    )


def choose(data, profile, history, exact=False):
    validate_scout(data, DISCOVERY[profile][1])
    fixed = exact or data["scope"] == "exact"
    if fixed and len(data["candidates"]) > 1:
        raise ValueError("A specific request must have only one candidate")
    selection = rank(data["candidates"], profile, history, fixed)
    winner = selection["selected"]
    if not winner:
        return selection, None
    c = next(c for c in data["candidates"] if c["identity"] == winner["identity"])
    target = {k: c[k] for k in ROLES["scout"][1][1:]}
    return selection, dict(target, comparison=data["comparison"], decision="select")


def validate_worker(data):
    if not isinstance(data, dict) or any(
        not isinstance(data.get(k), str) or not data[k].strip()
        for k in ("deduction", "obstacle", "progress")
    ):
        raise ValueError("Missing progress report")
    state = data["progress"]
    if (
        state not in ("advance", "reformulation", "blocked", "pending")
        or (
            state == "pending"
            and data.get("decision") not in ("experiment", "delegate")
        )
        or (state == "advance" and data["deduction"].strip().casefold() == "none")
    ):
        raise ValueError("Invalid progress assessment")
    return {
        k: v for k, v in data.items() if k not in ("progress", "deduction", "obstacle")
    }


def describe(selection):
    pick = selection["selected"]
    if not pick:
        return "No eligible candidate for " + selection["profile"]
    return f"{selection['profile'].title()} · estimated difficulty {pick['score']}/100 ({pick['band']}) · {pick['family']}\n\n{pick['rationale']}"
