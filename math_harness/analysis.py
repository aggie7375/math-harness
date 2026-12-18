"""Reconstruct telemetry from receipts and reconcile it with the launch ledger."""

import re
import time
from datetime import datetime
from decimal import Decimal

from math_harness import budget, costs, ledger, literature, persistence, prooftrace
from math_harness.prooftrace import read
from math_harness.runtime import digest, encode


def discovery(row):
    return budget.discovery_call(row["role"], row["step"])


def account(report, name, automatic):
    all_rows = report["records"]
    job = [r for r in all_rows if r["job"] == name]
    parts = dict(
        campaign=all_rows,
        job=job,
        discovery=[r for r in job if discovery(r)],
        post_clearance=[r for r in job if not discovery(r)],
    )
    for key, rows in parts.items():
        report[key + "_api_cost"] = costs.summary(rows)
        report[key + "_calls"] = len(rows)
    base = "post_clearance" if automatic else "job"
    report.update(
        investigation_scope=base,
        investigation_api_cost=report[base + "_api_cost"],
        investigation_calls=report[base + "_calls"],
    )
    report["reconciled"] = all(
        Decimal(str(report["job_api_cost"][key]))
        == sum(
            Decimal(str(report[part + "_api_cost"][key]))
            for part in ("discovery", "post_clearance")
        )
        for key in (
            "launches",
            "incomplete_launches",
            "known_usd",
            "known_web_search_calls",
            "known_web_search_usd",
            "known_token_usd",
        )
    )
    return parts


class Clock:
    def __init__(self, folder):
        usage = read(folder, "usage")
        self.previous = usage.get("timing", {})
        self.provenance = usage.get("provenance")
        self.start = time.monotonic()
        self.split = None

    def clear(self):
        if self.split is None:
            self.split = time.monotonic()

    def save(self, report):
        end = time.monotonic()
        split = self.split if self.split is not None else end
        old = self.previous
        first = report["job_calls"]
        complete = (
            old.get("complete", True)
            and first == old.get("calls", 0) + report["fresh_calls"]
        )
        report["timing"] = dict(
            complete=complete,
            calls=first,
            sessions=old.get("sessions", 0) + 1,
            discovery=old.get("discovery", 0) + split - self.start,
            post_clearance=old.get("post_clearance", 0) + end - split,
            job=old.get("job", 0) + end - self.start,
        )


def overlap(a, b):
    if not all(r.get("started") and r.get("duration") is not None for r in (a, b)):
        return None
    x, y = [datetime.fromisoformat(r["started"]).timestamp() for r in (a, b)]
    return round(max(0, min(x + a["duration"], y + b["duration"]) - max(x, y)), 3)


def phases(rows):
    """Count overlapping worker intervals once within a phase, excluding idle gaps."""
    groups = {}
    for r in rows:
        role = r["role"]
        phase = (
            "discovery"
            if discovery(r) and role != "priority"
            else "initial review"
            if discovery(r)
            else "literature recheck"
            if role == "priority"
            else "proof search"
            if role == "worker"
            else "draft review"
            if role in ("check", "referee")
            else role
        )
        groups.setdefault(phase, []).append(r)
    result = {}
    for key, group in groups.items():
        result[key] = dict(
            cost=costs.summary(group), worker_seconds=None, active_seconds=None
        )
        if any(not r.get("started") or r.get("duration") is None for r in group):
            continue
        intervals = sorted(
            (datetime.fromisoformat(r["started"]).timestamp(), r["duration"])
            for r in group
        )
        active = 0
        end = intervals[0][0]
        for start, duration in intervals:
            active += max(0, start + duration - max(end, start))
            end = max(end, start + duration)
        result[key].update(
            active_seconds=round(active, 3),
            worker_seconds=round(sum(d for _, d in intervals), 3),
        )
    return result


def decisions(folder, rows, packets):
    by_step = {r["step"]: r for r in rows}
    result = []
    for name, a in by_step.items():
        if not name.startswith("referee-"):
            continue
        suffix = name.split("-", 1)[1]
        plan = read(folder, "review-plan-" + suffix)
        b = by_step.get("check-" + suffix)
        veto = packets.get(name, {}).get("output", {}).get("decision")
        result.append(
            dict(
                step=name,
                plan=plan,
                overlap_seconds=overlap(a, b) if b else None,
                maximum_overlap_seconds=min(a["duration"], b["duration"])
                if b
                and veto == "pass"
                and a.get("duration") is not None
                and b.get("duration") is not None
                else None,
                speculative_cost=b["api_cost"]["total_usd"]
                if b and veto and veto != "pass"
                else None,
                speculative=bool(b and veto and veto != "pass"),
            )
        )
    return result


def retrieval(folder, packets, rows, *, observed=None):
    logs = {}
    for path in [*folder.glob("lead-*.json"), *folder.glob("novelty-*.json")]:
        receipt = read(folder, path.stem)
        result = receipt.get("result", {})
        if receipt.get("digest") and digest(encode(result)) != receipt["digest"]:
            raise ValueError("Changed registry evidence " + path.name)
        if result:
            logs[digest(encode(result))] = result
    attempts = [
        a
        for result in logs.values()
        for group in result.get("queries", {}).values()
        for a in group
    ]
    attempts = [
        child
        for a in attempts
        for child in (a.get("attempts") or [a])
        if not child.get("reuse")
    ]
    notes = {}
    for step, p in packets.items():
        log = p["output"].get("search_log", "")
        flags = [
            k
            for k, pat in (
                ("format_retry", r"format[_ -]retry|result.format|format error"),
                (
                    "version_fallback",
                    r"version[_ -]fallback|unversioned|version.specific|versioned (?:url|pdf)",
                ),
            )
            if re.search(pat, str(log), re.I)
        ]
        if flags:
            notes[step] = flags
    reviews = {}
    decisions = {}
    for step, packet in packets.items():
        if packet.get("role") != "priority":
            continue
        inputs = prooftrace.inputs(folder, step, packet.get("prompt_hash"))
        evidence = inputs.get("prior_evidence")
        audit = {}
        result = literature.replay(folder, step, packet, inputs, audit=audit)
        decisions[step] = literature.comparison_replay(
            packet["output"], evidence, inputs.get("public_search"), result
        )
        decisions[step]["reviewer_decision"] = packet["output"]["decision"]
        if review := audit.get("source_review"):
            decisions[step]["classification"] = review["classification"]
        if audit.get("blocker"):
            decisions[step]["blocker"] = audit["blocker"]
        elif result["decision"] == "uncertain":
            decisions[step]["blocker"] = "reviewer"
        if evidence is None:
            continue
        decision = result["decision"]
        reviews[step] = dict(
            ids=[row["id"] for row in evidence["results"]],
            omitted=evidence["omitted"],
            changes=len(evidence.get("changes", {}).get("new_or_changed", [])),
            decision=decision,
            assessment=result.get("assessment"),
        )
        if "required" in audit:
            reviews[step]["comparison_audit"] = audit
    matches = (observed if observed is not None else costs.observed(rows))[
        "matching_actions"
    ]
    return dict(
        literature=reviews,
        clearance=decisions,
        registry_screens=len(logs),
        registry_attempts=len(attempts),
        format_errors=sum(a.get("failure_kind") == "format" for a in attempts),
        worker_signals=notes,
        within_launch=sum(m["within_launch"] for m in matches),
        across_launches=sum(not m["within_launch"] for m in matches),
    )


def context_usage(rows):
    """Only compare launches with complete input and cache counters."""
    results = {}
    for row in rows:
        item = results.setdefault(
            row["role"], dict(launches=0, measured=0, uncached=0, cached=0)
        )
        item["launches"] += 1
        telemetry = row.get("telemetry") or {}
        uncached = telemetry.get("uncached_input_tokens")
        cached = row.get("cached")
        if (
            costs.valid(uncached)
            and costs.valid(cached)
            and not telemetry.get("partial_stream")
        ):
            item["measured"] += 1
            item["uncached"] += uncached
            item["cached"] += cached
    for item in results.values():
        count = item["measured"]
        item["uncached_per_launch"] = (
            round(item["uncached"] / count, 1) if count else None
        )
    return results


def throughput(parts, report):
    """Observed discovery yield. Unknown charges never become zero-cost samples."""
    rows = parts["discovery"]
    scouts = [r for r in rows if r["role"] == "scout" and r["state"] != "unknown"]
    batches = [
        (r.get("telemetry") or {}).get("batch_size")
        for r in rows
        if r["role"] == "assessor"
    ]
    info = report.get("discovery") or {}
    price = report["discovery_api_cost"]
    known = price["known_usd"]
    eligible = info.get("eligible", 0)

    def ratio(n, d):
        return round(n / d, 4) if n is not None and d else None

    assessment = sum(batches) if all(isinstance(x, int) for x in batches) else None
    actions = costs.summary(scouts)
    return dict(
        completed_scouts=len(scouts),
        eligible_fraction=ratio(
            sum(
                r["eligible"]
                for r in info.get("rounds", [])
                if r.get("round") and "outcome" in r
            ),
            sum(
                r["fresh"]
                for r in info.get("rounds", [])
                if r.get("round") and "outcome" in r
            ),
        ),
        reused_difficulty=sum(
            lead.get("reason") == "known_difficulty" for lead in info.get("leads", [])
        ),
        candidates_per_scout=ratio(info.get("submitted"), len(scouts)),
        web_per_scout=ratio(actions["known_web_search_calls"], len(scouts))
        if not actions["unknown_web_counts"]
        else None,
        candidates_per_assessment=ratio(assessment, len(batches)),
        known_usd_per_eligible=ratio(known, eligible),
        complete=price["total_usd"] is not None and report["reconciled"],
        known_usd_per_clearance=known if info.get("cleared") else None,
    )


def analyze(folder, report=None, *, pending=None, parts=None):
    config = read(folder, "run")
    persistence.load(folder, config)
    report = report or read(folder, "usage")
    if "records" not in report:
        raise ValueError("Missing job usage")
    if parts is None:
        parts = account(report, folder.name, config.get("automatic", False))
    rows = parts["job"]
    ledger.reconcile(folder, report, rows)
    trace, packets = prooftrace.build(folder, rows, pending=pending)
    report["phases"] = phases(rows)
    report["context_by_role"] = context_usage(rows)
    if not report["reconciled"]:
        for item in report["phases"].values():
            item["cost"]["total_usd"] = None
    if config.get("automatic"):
        report["yield_metrics"] = throughput(parts, report)
    report["review_timing"] = decisions(folder, rows, packets)
    report.pop("failure", None)
    report["observed"] = costs.observed(rows)
    report["retrieval"] = retrieval(folder, packets, rows, observed=report["observed"])
    return config, report, parts, trace, packets
