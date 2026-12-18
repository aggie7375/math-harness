"""Offline reporting from local receipts. Never launch agents or perform lookups."""

from math_harness import costs, integrity, stops
from math_harness.analysis import Clock as Clock
from math_harness.analysis import account as account
from math_harness.analysis import analyze as analyze
from math_harness.analysis import decisions as decisions
from math_harness.analysis import discovery as discovery
from math_harness.analysis import overlap as overlap
from math_harness.analysis import phases as phases
from math_harness.analysis import retrieval as retrieval
from math_harness.prooftrace import read
from math_harness.runtime import write


def seconds(value):
    return "unknown" if value is None else f"{value:.2f}"


def render(folder, report, parts, trace, config, *, archive=None):
    status = (
        archive.status if archive else read(folder, "pause") or read(folder, "status")
    )
    selection = (
        archive.assessment
        if archive
        else (
            status.get("selection") or read(folder, "selection").get("selected") or {}
        )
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
    obs = report["observed"] if archive else costs.observed(job)
    lines += [
        "",
        f"Job phases reconcile exactly — {report.get('phase_reconciled', report['reconciled'])}. Investigation counters use {report['investigation_scope'].replace('_', ' ')}. Wall time sums active runs and excludes time between resumes. Worker seconds include overlap.",
        f"Five-hour meter change in percentage points — {meter.get('used_points') if meter.get('used_points') is not None else meter.get('reason') or 'unknown'}. The reading can include concurrent account activity.",
        f"Launches with unknown web counts — {report['job_api_cost']['unknown_web_counts']}. Missing reasoning counters — {obs['unknown_reasoning_launches']}.",
        f"Known job tokens — {sum(r.get('input') or 0 for r in job)} input including {sum(r.get('cached') or 0 for r in job)} cached and {sum(r.get('output') or 0 for r in job)} output. {obs['known_reasoning_tokens']} observed reasoning tokens within output.",
        "",
        "## Input tokens by role",
        "",
        "Only launches with measured counters contribute. Cache writes are separate. Token counts cannot establish subscription savings.",
        "",
        "| Role | Measured / launches | Uncached | Cached | Mean uncached per measured launch |",
        "|---|---:|---:|---:|---:|",
        *[
            f"| {role} | {data['measured']} / {data['launches']} | {data['uncached']} | {data['cached']} | {data['uncached_per_launch'] if data['measured'] else 'unknown'} |"
            for role, data in sorted(report.get("context_by_role", {}).items())
        ],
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
    if control := report.get("controls"):

        def left(limit, used):
            return "open" if limit is None else str(max(0, limit - used))

        remaining = left(report.get("call_limit"), report["investigation_calls"])
        account = control["account"]
        if control["usage_cap_points"]:
            account += f" at {control['usage_cap_points']} points"
        lines.extend(
            [
                f"Account usage {account} · API cost {control['pricing']} · solver ceiling {control['solver_limit'] or 'open'} · review reserve {control['review_calls']} calls.",
                f"Investigation launch headroom {remaining}. Other guards and mandatory checks still apply.",
            ]
        )
        if config.get("automatic"):
            limit = report["discovery_limit"]
            free = left(limit, report["discovery_calls"])
            price = report["discovery_api_cost"]
            forecast = ""
            if (
                price["total_usd"] is not None
                and report["discovery_calls"]
                and report["reconciled"]
            ):
                projected = price["total_usd"] * limit / report["discovery_calls"]
                forecast = f" At the observed mean, using all {limit} discovery calls would cost about ${projected:.2f} including spend so far."
            lines.append(f"Discovery launch headroom {free} of {limit}." + forecast)
    if metrics := report.get("yield_metrics"):
        lines.append(
            " · ".join(
                f"{k.replace('_', ' ')} {v if v is not None else 'unknown'}"
                for k, v in metrics.items()
            )
        )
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
                if review := audit.get("source_review"):
                    lines += [
                        f"  - Classification — {review['classification']}",
                        f"  - Primary source ({review['primary_status']}) — {review['primary_locator']} · {review['source_check']}",
                        f"  - Candidate check — {review['candidate_check']}",
                        f"  - Missing step — {review['missing_step']}",
                    ]
                if audit.get("grounded_public") or audit.get("recovered_public"):
                    lines.append(
                        f"  - Public passages addressed {len(audit.get('grounded_public', []))} · comparisons recovered locally {len(audit.get('recovered_public', []))}"
                    )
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
    return (
        "\n".join(lines) + "\n" + (stops.markdown(archive.failure) if archive else "")
    )


def render_archive(archive):
    config, report, parts, trace, _ = archive.analysis
    return render(archive.folder, report, parts, trace, config, archive=archive)


def generate(folder, report=None, save=False, *, parts=None):
    archive = integrity.Archive(folder, analyze(folder, report, parts=parts))
    _, report, _, trace, _ = archive.analysis
    text = render_archive(archive)
    if save:
        write(folder / "proofs.json", trace)
        write(folder / "usage.json", report)
        write(folder / "performance.md", text)
    return text
