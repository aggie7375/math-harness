"""Explain stops without authorizing recovery or changing a recorded verdict."""

from math_harness.common import digest

SUCCESS = {"human_review", "demo_complete", "evaluated"}


# A disposition never grants a launch. The existing admission path owns all holds.
ADVISORY = {"strategy_drift", "missing_falsification_detail", "missing_test"}
REVISIT = {"attempted", "partial", "stalled", "blocked", "hold", "uncertain"}


def revisit(run, reason):
    # Fresh automatic requests reserve previously attempted targets. A temporary
    # literature gap is distinct from a completed attempt on the same target.
    return reason in REVISIT and not (
        run.adaptive and run.cfg.automatic and reason != "uncertain"
    )


def disposition(state):
    if state in ADVISORY:
        return "advisory"
    if state in REVISIT or state in {
        "lean_blocked",
        "paused",
        "budget_exhausted",
        "unfinished",
    }:
        return "recoverable"
    return "terminal"


def continuation(status, automatic, open_search):
    """Describe the boundary only. Extension still verifies evidence and budgets."""
    if open_search:
        return None
    state = status.get("status")
    evidence = status.get("evidence") or {}
    if state == "uncertain" and not automatic:
        return "refresh" if status.get("stage") == "literature_refresh" else "intake"
    if state == "lean_blocked":
        return "formal"
    if state in ("blocked", "partial", "stalled") and "referee-0" in evidence:
        return "rejected"
    return "search" if state == "partial" else None


def classify(flags, recovery):
    hints = [f for f in flags if recovery and disposition(f) == "advisory"]
    return [f for f in flags if f not in hints], hints


def record(run, scope, reason, action, outcome):
    run.event(
        "director",
        scope,
        "recovery",
        dict(reason=reason, action=action, outcome=outcome),
    )


def diagnose(archive):
    if archive.state in SUCCESS:
        return None
    config, usage, parts, trace, _ = archive.analysis
    state = archive.state
    stage = archive.status.get("stage")
    reviews = usage["retrieval"]["clearance"]
    step = None
    if state in ("uncertain", "prior"):
        step = next(
            (r["step"] for r in reversed(parts["job"]) if r["role"] == "priority"), None
        )
    last = parts["job"][-1] if parts["job"] else {}
    interrupted = (last.get("telemetry") or {}).get(
        "failure"
    ) == "KeyboardInterrupt" and (archive.paused or state in ("paused", "unfinished"))
    if interrupted:
        step = last["step"]
        if last["role"] in ("scout", "assessor", "discovery_repair"):
            stage = "discovery"
        elif not stage:
            stage = (last.get("telemetry", {}).get("purpose") or {}).get(
                "purpose"
            ) or last["role"]
    gate = reviews.get(step, {})
    if not interrupted and gate.get("decision") != state:
        gate, step = {}, None
    blocker = gate.get("blocker")
    workers = sum(r["role"] == "worker" for r in parts["job"])
    if not stage:
        if step:
            stage = (
                "literature_refresh"
                if step.startswith(("refresh", "renew"))
                else "literature_screening"
            )
        elif state in ("prior", "uncertain"):
            stage = "novelty_screening"
        elif state.startswith("lean_"):
            stage = "formal_verification"
        elif state in ("duplicate", "skipped", "discovery_exhausted"):
            stage = "discovery"
        elif state == "hold":
            stage = "candidate_review"
        elif workers:
            stage = "proof_search"
        else:
            stage = "unknown"
    attempts = archive.tree.get("attempts")
    limit = (usage.get("continuation") or {}).get("search", config.get("search"))
    at_limit = (
        state == "partial"
        and not usage.get("until_solved")
        and isinstance(limit, int)
        and limit > 0
        and attempts == limit
    )
    category = archive.status.get("category", "mathematical")
    if (
        at_limit
        or (
            state == "discovery_exhausted"
            and (archive.status.get("discovery") or {}).get("stop_reason")
            == "round_limit"
        )
        or state == "budget_exhausted"
        or (archive.paused and "usage cap" in archive.reason.lower())
    ):
        category = "budget-related"
    elif blocker == "format":
        category = "structural"
    elif state == "lean_blocked" and archive.status.get("formal_retry"):
        category = "mathematical"
    elif blocker == "evidence" or state in ("lean_blocked", "duplicate", "unfinished"):
        category = "operational"
    elif archive.paused and "category" not in archive.status:
        category = "operational"

    local, paid = None, None
    action = "Inspect the last checkpoint and verify prerequisites before deciding whether to resume."
    if not usage["reconciled"]:
        action = "Reconcile the launch ledger before relying on totals or considering recovery."
    elif state in ("prior", "duplicate", "skipped", "discovery_exhausted"):
        local, paid = False, False
        action = "Respect the stop. Inspect the selection or prior evidence offline."
    elif category == "budget-related" and archive.paused:
        action = "Check the saved guard and remaining allowance before resuming. Cached steps are subject to validation."
    elif state == "uncertain":
        local, paid = False, True
        action = "Inspect the literature evidence offline. Clearance requires a fresh authorized review."
        if blocker == "format":
            action = "Replay can diagnose the comparison format locally. It cannot grant clearance. A fresh authorized review is required."
    elif state in ("partial", "stalled"):
        local, paid = False, True
        action = "Inspect open obligations locally. Further worker search requires authorization."
    elif state == "lean_blocked":
        action = "Check the local Lean environment and replay the saved verification inputs if available."
    boundary = continuation(
        archive.status, config.get("automatic"), config.get("until_solved")
    )
    if boundary in ("intake", "refresh") and step and usage["reconciled"]:
        action = "Inspect the unresolved evidence. For a fixed target with a new public source, preview --continue with --renew-clearance and --review-source."
    if boundary == "rejected" and usage["reconciled"]:
        action = "Inspect surviving independent branches before previewing a bounded continuation."
    if boundary == "formal" and usage["reconciled"]:
        action = "Inspect Lean diagnostics locally. A repair beyond the saved limit requires an explicit cumulative --lean-repairs extension."
    if interrupted:
        category = "operational"
        action = "Respect any manual stop. Reconcile the interrupted launch and inspect saved evidence before retrying the original command. Never repeat an unresolved charge."
    if archive.synthetic:
        paid = False
    # prooftrace excludes quarantined packets before constructing lineage.
    evidence = sorted({e["step"] for e in trace["lineage"]})
    return dict(
        stage=stage,
        inferred=not bool(archive.status.get("stage")),
        reason="KeyboardInterrupt during " + step
        if interrupted
        else archive.reason or "No reason recorded",
        category=category,
        disposition=disposition("paused" if archive.paused or interrupted else state),
        recoveries=archive.status.get("recoveries", []),
        solver_limit=limit if at_limit else None,
        step=step,
        blocker=blocker,
        reviewer_decision=gate.get("reviewer_decision"),
        decision=gate.get("decision"),
        worker_launches=workers,
        expenditure=archive.price,
        ledger=usage["ledger_check"]["state"],
        offline_evidence=evidence,
        local_recovery=local,
        paid_launch_required=paid,
        action=action,
    )


def redacted(failure):
    if not failure:
        return None
    return dict(
        {
            k: failure[k]
            for k in (
                "stage",
                "inferred",
                "category",
                "blocker",
                "solver_limit",
                "worker_launches",
                "local_recovery",
                "paid_launch_required",
            )
        },
        reason_hash=digest(failure["reason"]),
        evidence_count=len(failure["offline_evidence"]),
    )


def markdown(failure):
    if not failure:
        return ""
    f = failure
    price = f["expenditure"]
    choices = {True: "yes", False: "no", None: "unknown"}
    lines = [
        "",
        "## Stop diagnosis",
        "",
        f"Stage **{f['stage']}**{' (inferred)' if f['inferred'] else ''} · {f['category']}",
        "",
        f["reason"],
        "",
    ]
    if f.get("recoveries"):
        lines.append(f"Recovery events recorded · {len(f['recoveries'])}")
    if f["solver_limit"]:
        lines.append(
            f"Reached the configured limit of {f['solver_limit']} solver attempts."
        )
    if f["step"]:
        lines.append(
            f"Literature step {f['step']} · reviewer {f['reviewer_decision']} · gate {f['decision']} · blocker {f['blocker'] or 'unspecified'}"
        )
    total = price["total_usd"]
    spend = (
        f"${total:.4f}"
        if total is not None
        else f"unknown (${price['known_usd']:.4f} known)"
    )
    lines.extend(
        [
            f"Job through stop · {price['launches']} launches · {f['worker_launches']} solver launches · {price['known_web_search_calls']} known searches · {spend} API equivalent · ledger {f['ledger']}",
            "",
            "Saved steps for offline inspection only · "
            + (", ".join(f["offline_evidence"]) or "none established"),
            "",
            f"Local recovery · {choices[f['local_recovery']]} · Paid launch required · {choices[f['paid_launch_required']]}",
            "",
            f["action"],
        ]
    )
    return "\n".join(lines) + "\n"
