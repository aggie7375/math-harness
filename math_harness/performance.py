"""Offline reporting from local receipts. Never launch agents or perform lookups."""

import re
import time
from datetime import datetime
from decimal import Decimal

from math_harness import costs, ledger, literature, persistence, prooftrace
from math_harness.prooftrace import read
from math_harness.runtime import digest, encode, write


def discovery(row):
    return row["role"] in ("scout", "assessor", "discovery_repair") or (
        row["role"] == "priority" and row["step"].startswith("before")
    )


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


def retrieval(folder, packets, rows):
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
    matches = costs.observed(rows)["matching_actions"]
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


def seconds(value):
    return "unknown" if value is None else f"{value:.2f}"


def render(folder, report, parts, trace, config):
    status = read(folder, "pause") or read(folder, "status")
    selection = (
        status.get("selection") or read(folder, "selection").get("selected") or {}
    )
    identity = selection.get("identity") if isinstance(selection, dict) else None
    timing = report.get("timing", {})
    meter = report.get("meter", {})
    info = report["retrieval"]
    lines = [
        f"# Performance of {folder.name}",
        "",
        f"Outcome **{status.get('status', 'unfinished')}** · {config.get('profile') or 'custom'} · {config.get('model') or 'default model'}",
        str(identity or config.get("topic") or "No selected identity"),
        str(status.get("reason") or status.get("note", "")),
        f"Lean {status.get('lean', 'not verified')}. Publication and independent acceptance are separate.",
        "",
        "## Usage",
        "",
        "API equivalents include known search fees. Unknown amounts stay incomplete. Synthetic runs supply no billing evidence.",
        "",
        "| Scope | Calls | Token USD known | Web calls known | Web USD known | Total USD | Wall s | Worker s |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    audit = report.get("ledger_check", {})
    if audit.get("state") == "mismatch":
        lines[7:7] = [
            "**Ledger mismatch.** The job subtotal comes from SQLite. Archived phases and launch details below are disputed. Overall cost is unknown.",
            "",
        ]
    elif audit.get("state") == "unavailable":
        lines[7:7] = [
            "SQLite launch receipts unavailable. Amounts are archive estimates only.",
            "",
        ]
    for k, rows in parts.items():
        a = report[k + "_api_cost"]
        wall = timing.get(k) if timing.get("complete") else None
        summed = (
            sum(r["duration"] for r in rows)
            if all(r.get("duration") is not None for r in rows)
            else None
        )
        lines.append(
            f"| {k.replace('_', ' ')} | {len(rows)} | {a['known_token_usd']} | {a['known_web_search_calls']} | {a['known_web_search_usd']} | {costs.display(a)} | {seconds(wall)} | {seconds(summed)} |"
        )
    job = parts["job"]
    obs = costs.observed(job)
    lines += [
        "",
        f"Job phases reconcile exactly — {report.get('phase_reconciled', report['reconciled'])}. Investigation counters use {report['investigation_scope'].replace('_', ' ')}. Wall time sums active runs and excludes time between resumes. Worker seconds include overlap.",
        f"Five-hour meter change in percentage points — {meter.get('used_points') if meter.get('used_points') is not None else meter.get('reason') or 'unknown'}. The reading can include concurrent account activity.",
        f"Launches with unknown web counts — {report['job_api_cost']['unknown_web_counts']}. Missing reasoning counters — {obs['unknown_reasoning_launches']}.",
        f"Known job tokens — {sum(r.get('input') or 0 for r in job)} input including {sum(r.get('cached') or 0 for r in job)} cached and {sum(r.get('output') or 0 for r in job)} output. {obs['known_reasoning_tokens']} observed reasoning tokens within output.",
        "",
        "## Time by phase",
        "",
        "Active seconds count overlapping worker intervals once per phase. Both columns exclude local work between launches.",
        "",
        "| Phase | Calls | Active s | Worker s | Total USD |",
        "|---|---:|---:|---:|---:|",
        *[
            f"| {k} | {v['cost']['launches']} | {seconds(v['active_seconds'])} | {seconds(v['worker_seconds'])} | {costs.display(v['cost'])} |"
            for k, v in report["phases"].items()
        ],
        "",
        "## Discovery and retrieval",
        "",
    ]
    d = dict(report.get("discovery", {}))
    if isinstance(d.get("rounds"), list):
        d["rounds"] = len(d["rounds"])
    lines.append(
        " · ".join(
            f"{key} {d[key]}"
            for key in (
                "rounds",
                "submitted",
                "valid",
                "eligible",
                "reviewed",
                "cleared",
                "repairs",
            )
            if key in d
        )
    )
    lines += [
        f"{info['registry_screens']} distinct registry screens with {info['registry_attempts']} recorded attempts and {info['format_errors']} format failures. Registry requests are separate from billed searches.",
        f"Matching web actions — {info['within_launch']} within launches and {info['across_launches']} across launches. Independent checks can repeat intentionally.",
        "Format or version signals from reviewer logs — "
        + (
            ", ".join(
                step + " (" + ", ".join(f.replace("_", " ") for f in flags) + ")"
                for step, flags in info["worker_signals"].items()
            )
            or "none recorded"
        ),
        "",
    ]
    if "capabilities" in config:
        for step, decision in info["clearance"].items():
            if blocker := decision.get("blocker"):
                lines.append(
                    f"- {step} · reviewer {decision['reviewer_decision']} · gate {decision['decision']} · blocker {blocker}"
                )
    if info.get("literature"):
        lines += ["## Literature evidence", ""]
        for step, item in info["literature"].items():
            lines.append(
                f"- {step} · {item['decision']} · result IDs {', '.join(item['ids']) or 'none'} · {item['omitted']} omitted · {item['changes']} new or changed hits since intake"
            )
            if audit := item.get("comparison_audit"):
                lines.append(
                    f"  - Required {audit['required']} · addressed {audit['addressed']} · missing {len(audit['missing'])} · duplicate {len(audit['duplicate'])} · additional {audit['additional']} · reclassified {len(audit['moves'])}"
                )
                if audit.get("error"):
                    lines.append("  - Validation blocked — " + audit["error"])
            if a := item["assessment"]:
                lines += [
                    f"  - Covered — {a['covered']}",
                    f"  - Remaining — {a['remaining']}",
                    f"  - Conflicts — {a['conflicts']}",
                ]
        lines.append("")
    if planning := trace.get("planning"):
        lines += [
            "## Proof allocation",
            "",
            f"Opening — {planning['opening']}. First attempts without the attack brief — {', '.join(planning['independent']) or 'none'}.",
            f"Potential overlaps — {len(planning['overlaps'])}. Decomposed tasks — {planning['lemma_tasks']}. See `obligations.json` for dependencies and source hashes.",
            "",
        ]
        for key, goal in planning["obligations"].items():
            lines.append(
                f"- {key} · {goal['statement']} · attempts {goal['attempts'] or 'none'}"
            )
        for link in planning["overlaps"]:
            lines.append(f"- {link['step']} shares a reduction with {link['earlier']}.")
        lines.append("")
    lines += ["## Proof history", ""]
    p = report.get("proof_search", {})
    if p:
        lines.append(
            f"{p.get('provisional', 0)} provisional deductions · {p.get('quarantined', 0)} quarantined reports. Saved draft source tickets — {trace['draft_sources'] or 'unknown'}."
        )
    if p.get("signals"):
        lines.append(
            "Attempt signals can overlap. Finite exclusions apply only to the tested inputs."
        )
        for signal, count in sorted(p["signals"].items()):
            lines.append(f"- {signal.replace('_', ' ')} · {count}")
    for b in trace["briefs"].values():
        if b["recipients"]:
            lines.append(
                f"- Brief from ticket {b['origin'] or 'unknown'} reached {b['recipients']}. Proof-like language detected — {b['proof_like']}."
            )
            if b.get("text"):
                lines.extend(["", b["text"], ""])
    for e in trace["lineage"]:
        if e.get("prior_results"):
            lines.append(
                f"- Prior results reported by ticket {e['ticket']} — {e['prior_results']}"
            )
        if e.get("source_inputs") or e.get("new_steps"):
            lines.append(
                f"- Ticket {e['ticket']} credited {e.get('source_inputs', 'unknown')}. Reported additions — {e.get('new_steps', 'unknown')}."
            )
    lines += [
        "",
        f"Saved draft SHA-256 `{trace['draft_hash'] or 'none'}`. Scores estimate simplicity only. Lower scores favor shorter proofs with fewer formalization risks.",
    ]
    for route in trace["ranking"]:
        lines.append(
            f"- {route['step']} scored {route['score']} with {', '.join(route['risk_hints']) or 'no detected risk terms'}."
        )
        if effort := route.get("formalization"):
            lines.append(
                f"  - Formalization hints — {effort['lemmas']} lemma headings, {effort['external_references']} cited results, machinery {effort['machinery'] or 'none detected'}, registered names {effort['available_names'] or 'none detected'}."
            )
    for a in trace["alternatives"]:
        if a.get("review_recommended"):
            lines.append(
                "Lower estimated formalization effort. Review this argument separately before using it."
            )
        lines += [
            "",
            f"### Unreviewed alternative from ticket {a['ticket']}",
            "",
            f"Score {a['score']}. Risk hints — {', '.join(a['risk_hints']) or 'none'}. Inferred from older checker text — {a['legacy_inference']}. The checker saw draft `{a['draft_seen']}`. This alternative requires separate review.",
            "",
            a["proof"],
        ]
    lines += ["", "## Review scheduling", ""]
    for r in report["review_timing"]:
        lines.append(
            f"- {r['step']} · {r['plan'].get('reason', 'legacy')} · measured overlap {seconds(r['overlap_seconds'])} s · maximum overlap at unchanged durations {seconds(r['maximum_overlap_seconds'])} s. "
            + (
                f"Checker cost after referee veto — USD {r['speculative_cost'] if r['speculative_cost'] is not None else 'unknown'}."
                if r["speculative"]
                else ""
            )
        )
    lines += [
        "",
        "## Worker ledger",
        "",
        "| Ticket | Step | Model | State | Seconds | Input | Cached | Output | Web calls | Web USD | Total USD |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in job:
        a = r["api_cost"]
        lines.append(
            "| "
            + " | ".join(
                "unknown" if v is None else str(v)
                for v in [
                    r["id"],
                    r["step"],
                    r["model"],
                    r["state"],
                    seconds(r.get("duration")),
                    r.get("input"),
                    r.get("cached"),
                    r.get("output"),
                    a["web_search_calls"],
                    a["web_search_usd"],
                    a["total_usd"],
                ]
            )
            + " |"
        )
    lines.extend(trace["warnings"])
    return "\n".join(lines) + "\n"


def analyze(folder, report=None, *, pending=None):
    config = read(folder, "run")
    persistence.load(folder, config)
    report = report or read(folder, "usage")
    if "records" not in report:
        raise ValueError("Missing job usage")
    parts = account(report, folder.name, config.get("automatic", False))
    rows = parts["job"]
    ledger.reconcile(folder, report, rows)
    trace, packets = prooftrace.build(folder, rows, pending=pending)
    report["phases"] = phases(rows)
    report["review_timing"] = decisions(folder, rows, packets)
    report["retrieval"] = retrieval(folder, packets, rows)
    return config, report, parts, trace, packets


def generate(folder, report=None, save=False):
    config, report, parts, trace, _ = analyze(folder, report)
    text = render(folder, report, parts, trace, config)
    if save:
        write(folder / "proofs.json", trace)
        write(folder / "usage.json", report)
        write(folder / "performance.md", text)
    return text
