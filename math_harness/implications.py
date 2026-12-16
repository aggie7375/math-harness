"""Classify the link between a public result and a proposed solution."""

from math_harness import profiles

KINDS = (
    "explicit_resolution",
    "immediate_consequence",
    "possible_new_application",
    "no_match",
    "unresolved",
)
TEXT = {"type": "string"}
SCHEMA = profiles.obj(
    dict(
        classification=dict(type="string", enum=list(KINDS)),
        primary_status=dict(type="string", enum=["checked", "incomplete"]),
        primary_locator=TEXT,
        source_check=TEXT,
        candidate_check=TEXT,
        missing_step=TEXT,
    )
)

GUIDE = """Review the exact question independently. Treat candidate_lead as unverified
mathematics, never as public evidence. Never submit private leads or drafts to search
engines. Use public source terms. Inspect earlier sections of the original paper,
including formulas, examples, definitions and cited results, even without a matching
title or keyword. Set primary_status to checked only after inspecting the relevant
original sections, otherwise incomplete. Give primary_locator (section/page/theorem) and
source_check (what was inspected and its scope). In candidate_check test the proposed
witness, formula or proof against those results with explicit substitutions, hypotheses,
exceptions and implication direction. On refresh test the draft afresh. If no concrete
proposal, explain the strongest relevant implication checked. Cite public sources in
assessment and search_log. Classify the strongest match across all sources:
explicit_resolution (direct public answer) or immediate_consequence (specialization
or combination settles the target without a new argument) require prior and full
coverage. Distinguish an implicit answer from an explicit claim. possible_new_application
requires a substantive new step beyond known results. Describe it in missing_step.
Use no_match for no applicable result. Use unresolved and uncertain for missing access
or material doubt. Otherwise use 'none' for missing_step. Never infer originality."""


def substantive(text):
    return isinstance(text, str) and text.strip().casefold() not in {
        "",
        "none",
        "unknown",
        "n/a",
        "unchecked",
        "unverified",
    }


def check(result, audit):
    """Additional veto only. Never convert a nonpassing decision to clearance."""
    review = result.get("source_review")
    if not isinstance(review, dict) or set(review) != set(SCHEMA["required"]):
        raise ValueError("Missing or malformed source review")
    kind = review["classification"]
    if (
        review["primary_status"] not in ("checked", "incomplete")
        or kind not in KINDS
        or not all(isinstance(v, str) and v.strip() for v in review.values())
    ):
        raise ValueError("Invalid source review")
    audit["source_review"] = review
    if result["decision"] != "clear":
        return result
    if review["primary_status"] != "checked":
        reason = "Primary source implication check incomplete"
    elif kind in ("explicit_resolution", "immediate_consequence", "unresolved"):
        reason = "Source classification conflicts with clearance: " + kind
    elif not all(
        substantive(review[k])
        for k in ("primary_locator", "source_check", "candidate_check")
    ):
        reason = "Incomplete primary source or candidate check"
    elif not result.get("assessment"):
        reason = "Missing literature assessment"
    elif kind == "possible_new_application" and not substantive(review["missing_step"]):
        reason = "Missing substantive step for proposed application"
    elif kind == "no_match" and review["missing_step"].strip().casefold() != "none":
        reason = "Unresolved step in no-match review"
    else:
        return result
    audit.update(blocker="scope", error=reason)
    return dict(result, decision="uncertain", closest=reason)
