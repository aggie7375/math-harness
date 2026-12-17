"""Persist terminal evidence, pauses and accounting for each execution."""

import subprocess
from contextlib import contextmanager

from math_harness import (
    budget,
    costs,
    deductions,
    discovery,
    integrity,
    meter,
    performance,
    profiles,
    progress,
    revisions,
    stops,
)
from math_harness.runtime import (
    BudgetExhausted,
    Pause,
    digest,
    encode,
    stamp,
    write,
)


def finish(run, status, note):
    if run.staged:
        run.discovery.update(status=status)
        if run.target and status != "duplicate":
            discovery.remember(run, run.target, status)
    summary = dict(
        mode=run.mode,
        status=status,
        note=note,
        utc=stamp(),
        published=False,
        lean=run.formal_receipt or "not verified",
        external_review="not established",
        evidence={k: p["output_hash"] for k, p in run.records.items()},
    )
    recovery = [
        dict(scope=e["recipient"], **e["body"])
        for e in run.events
        if e["event"] == "recovery"
    ]
    if recovery:
        summary["recoveries"] = recovery
    if run.formal_retry:
        summary["formal_retry"] = run.formal_retry
    if status not in stops.SUCCESS:
        summary["stage"] = run.stage
    if run.open_search:
        for node in run.tree.nodes.values():
            if node["status"] in ("ready", "waiting"):
                run.tree.settle(node, "pruned", "investigation ended: " + status)
        run.tree.checkpoint()
        summary["until_solved"] = run.open_search.summary()
        run.open_search.save(status)
    if run.tree and run.tree.planner:
        run.tree.planner.save()
        summary["obligations_sha256"] = digest(
            (run.dir / "obligations.json").read_text()
        )
    if run.intake:
        summary["initial_review"] = run.initial_review
    if run.cfg.automatic:
        summary["discovery"] = dict(
            rounds=run.discovery["fresh_rounds"],
            eligible=run.discovery["eligible"],
            cleared=run.discovery["cleared"],
            stop_reason=run.discovery.get("stop_reason"),
        )
    if run.cfg.automatic and run.discovery.get("cleared"):
        summary["initial_review"] = run.initial_review
        summary["pool_selection"] = run.discovery.get("pool_selection", False)
    if run.stages:
        summary["continuation"] = run.stages[-1]["search"]
    if run.selection:
        summary["selection"] = run.selection["selected"]
    if run.tree and run.tree.active:
        write(run.dir / "register.json", run.tree.register.export())
    if status == "human_review" and not (run.provider or run.cfg.demo):
        try:
            integrity.Archive.check_handoff(run, summary)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError("Incomplete handoff evidence") from exc
    dossier(run, status, note, summary)
    save_results(run, status, summary)
    write(run.dir / "status.json", summary)
    pause = run.dir / "pause.json"
    if pause.exists():
        pause.replace(run.dir / "previous-pause.json")
    return status


def dossier(run, status, note, summary):
    lines = [
        "# " + run.mode,
        "**" + status + "**",
        note,
        "No publication. Check sources and internal reviews independently.",
        "Lean evidence\n\n" + encode(summary["lean"]),
        "[API cost by worker](costs.md)",
        "[Performance and review history](performance.md) · [Proof provenance](proofs.json)",
    ]
    if run.selection:
        lines.extend(
            [
                "## Target selection",
                profiles.describe(run.selection),
                "[Selection record](selection.json)",
            ]
        )
    if run.tree:
        summary["progress"] = progress.report(run.tree, run.selection, status)
        report = summary["progress"]
        lines.extend(["## Search progress", f"{report['attempts']} solver attempts"])
        lines.extend(f"- {k} — {why}" for k, why in report["stops"].items())
        if run.tree.active:
            register = run.tree.register
            report.update(
                register=register.summary(), adaptive_extra_used=run.tree.bonus
            )
            lines.extend(
                [
                    "[Provisional deductions and quarantine](register.json)",
                    f"{len(register.entries)} distinct provisional deductions, {len(register.quarantine)} withheld reports, {run.tree.bonus} extra solver slots granted.",
                ]
            )
        if run.open_search:
            data = summary["until_solved"]
            lines.extend(
                [
                    "## Open-ended search",
                    f"{data['waves']} search waves and {data['review_attempts']} draft reviews. [Search history](until-solved.json)",
                ]
            )
        if recommended := summary["progress"].get("recommended_profile"):
            advice = f"Consider the {recommended} profile for further work."
            lines.append(advice)
            print(run.name, advice)
    if run.novelty:
        summary["novelty"] = {
            stage: report["decision"] for stage, report in run.novelty.items()
        }
        for stage, report in run.novelty.items():
            lines.extend(
                [
                    "## Literature search · " + stage,
                    "See `novelty-" + stage + ".json` for the dated queries and leads.",
                    "Coverage gaps — " + (", ".join(report["gaps"]) or "none reported"),
                ]
            )
    for step, record in sorted(run.records.items(), key=lambda x: x[1]["ticket"]):
        lines.extend(["## " + step, "SHA-256 " + record["output_hash"]])
        if run.tree and step in run.tree.register.quarantine:
            lines.append(
                "Withheld from reuse. See original packet for audit. "
                + ", ".join(run.tree.register.quarantine[step])
            )
            continue
        for k, v in record["output"].items():
            lines.extend(
                [
                    "### " + k.replace("_", " "),
                    v if isinstance(v, str) else encode(v),
                ]
            )
    write(run.dir / "dossier.md", "\n\n".join(lines) + "\n")


def save_results(run, status, summary):
    outcomes = {
        "review_objections": [
            p["output"]["decision"]
            for p in run.records.values()
            if p["role"] in ("referee", "check")
        ],
        "branches": {},
    }
    if run.selection and run.tree:
        outcomes.update(
            assessment=run.selection["selected"],
            profile=run.cfg.profile,
            fingerprint=digest(encode(summary["evidence"])),
            progress=summary["progress"],
        )
    if run.tree:
        notes = []
        for entry in reversed(run.tree.register.entries):
            if entry["branch"].startswith("blind"):
                continue
            notes.append(
                (
                    "unverified deduction",
                    encode(entry),
                    run.name + "/" + entry["step"] + ".json",
                )
            )
        for k, n in run.tree.nodes.items():
            outcomes["branches"][k] = dict(
                strategy=n["strategy"],
                state=n["status"],
                difficulty=n.get("difficulty"),
                steps=len(n["history"]),
                tokens=sum(x["expense"] for x in n["history"]),
                obstacles=n["obstacles"],
            )
            if (
                "answer" not in n
                or deductions.issues(n["answer"])
                or (run.tree.active and k.startswith("blind"))
            ):
                continue
            o = n["answer"]
            link = run.name + "/" + n["history"][-1]["step"] + ".json"
            notes.append(("unverified " + n["strategy"], encode(o), link))
            if n["status"] != "candidate":
                notes.append(
                    (
                        "obstacle",
                        encode([n["task"], o["boundary"], o["next_step"]]),
                        link,
                    )
                )
        notes.append(
            (
                "literature",
                encode(run.records[run.initial_review]["output"]),
                run.name + "/" + run.initial_review + ".json",
            )
        )
        if run.formal_receipt and run.cfg.lean_modules:
            notes.append(
                (
                    "Modular Lean (" + status + ")",
                    run.formal_receipt["readback"],
                    run.name + "/formal-project/manifest.json",
                )
            )
        elif run.formal_receipt:
            formal = [p for p in run.records.values() if p["role"] == "formal"][-1]
            notes.append(
                (
                    "Lean (" + status + ")",
                    encode(formal["output"]),
                    run.name + "/" + formal["step"] + ".json",
                )
            )
        if (run.dir / "draft.json").exists():
            notes.append(
                (
                    "final draft (" + status + ")",
                    (run.dir / "draft.json").read_text(),
                    run.name + "/draft.json",
                )
            )
        notes.extend(
            ("experiment", encode(rec), run.name + "/experiment-" + k + ".json")
            for k, rec in run.tree.experiments.items()
        )
        run.store.remember(run.name, run.target["statement"], notes)
    with run.store.db() as db:
        db.execute(
            "INSERT OR REPLACE INTO results VALUES(?,?,?,?,?,?)",
            (
                run.name,
                run.cfg.area,
                "shortlist" if isinstance(run.topic, dict) else "topic",
                encode(run.plan.get("routes", [])),
                status,
                encode(outcomes),
            ),
        )


@contextmanager
def session(run):
    provenance = dict(
        revision=revisions.revision(), settings=revisions.signature(run.cfg)
    )
    run.clock = performance.Clock(run.dir)
    try:
        yield
    except (
        Pause,
        ValueError,
        OSError,
        TimeoutError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as exc:
        state = "budget_exhausted" if isinstance(exc, BudgetExhausted) else "blocked"
        reason = str(exc) or type(exc).__name__
        if isinstance(exc, KeyboardInterrupt):
            state = "paused"
        run.discovery.update(status=state, stop_reason=reason)
        write(
            run.dir / "pause.json",
            dict(
                utc=stamp(),
                status=state,
                reason=reason,
                stage=run.stage,
                recoveries=[
                    dict(scope=e["recipient"], **e["body"])
                    for e in run.events
                    if e["event"] == "recovery"
                ],
                category="budget-related"
                if isinstance(exc, BudgetExhausted)
                else "structural"
                if isinstance(exc, ValueError)
                else "operational",
            ),
        )
        raise
    finally:
        report_usage(run, provenance)


def report_usage(run, session):
    report = run.store.report(run.budget.name)
    report.update(
        cache_hits=run.cache_hits,
        fresh_calls=run.calls,
        synthetic=bool(run.cfg.demo or run.provider),
        token_allowance=run.budget.tokens,
        cost_cap_usd=run.budget.cost_cap / costs.NANO if run.budget.cost_cap else None,
        call_limit=run.budget.cap,
    )
    if run.adaptive:
        report["controls"] = budget.controls(run.cfg)
    if run.cfg.automatic:
        report.update(
            discovery_limit=run.cfg.discovery_cap,
            campaign_call_limit=run.cfg.combined_limit,
        )
    if run.budget.cost_cap:
        total = report["api_cost"]["total_usd"]
        report["cost_guard"] = dict(
            limit_nano=run.budget.cost_cap,
            review_reserve_usd=run.cfg.review_usd(),
            remaining_usd=None
            if total is None
            else round(report["cost_cap_usd"] - total, 9),
        )
    report["accounting"] = "raw" if run.cfg.raw_tokens else "standard rates where known"
    if run.budget.window:
        report["five_hour"] = run.budget.window.data
    parts = performance.account(report, run.name, run.cfg.automatic)
    rows = parts["job"]
    provenance = revisions.provenance(
        run.clock.provenance, report["job_calls"], run.calls, session
    )
    if provenance:
        report["provenance"] = provenance
    run.clock.save(report)
    if run.open_search:
        report["until_solved"] = run.open_search.summary()
        if (run.dir / "pause.json").exists():
            run.open_search.save("paused")
    if run.tree and run.tree.active:
        total_usd = report["job_api_cost"]["total_usd"]
        metrics = run.tree.register.summary()
        if run.tree.current_policy:
            metrics["signals"] = progress.signals(run.tree)
        report["proof_search"] = dict(
            **metrics,
            adaptive_extra_used=run.tree.bonus,
            solver_prompt_bytes=sum(
                row["prompt_bytes"] for row in rows if row["role"] == "worker"
            ),
            denominator="job_api_cost",
            provisional_per_usd=round(metrics["provisional"] / total_usd, 4)
            if total_usd
            else None,
        )
    if run.budget.window:
        report["meter"] = meter.guarded(run.budget.window)
    elif run.baseline is not None:
        report["meter"] = meter.measurement(run.baseline, meter.sample())
    elif not run.calls and (run.dir / "usage.json").exists():
        previous = discovery.read(run.dir / "usage.json")
        if "meter" in previous:
            report["meter"] = previous["meter"]
    if "meter" in report:
        run.discovery["meter"] = report["meter"]
    if run.staged:
        report["discovery"] = discovery.summarize(run, rows)
    if "meter" in report:
        reading = report["meter"]
        print(
            run.name,
            "Five-hour usage",
            ("unknown (" + reading["reason"] + ")")
            if reading["reason"]
            else f"{reading['used_points']} points",
        )
    write(
        run.dir / "costs.md",
        costs.markdown(rows, "Investigation " + run.name),
    )
    if run.stages:
        stage = run.stages[-1]
        new = rows[stage["start_calls"] :]
        report["continuation"] = dict(
            **stage,
            api_cost=costs.summary(new),
            tokens_charged=report["tokens_charged"] - stage["start_charged"],
        )
        write(
            run.dir / "continuations" / str(stage["search"]) / "additional.md",
            costs.markdown(new, "Additional costs for " + run.name),
        )
    write(run.dir / "usage.json", report)
    print(
        run.name,
        "API equivalent",
        costs.display(report["job_api_cost"]),
        "· campaign",
        costs.display(report["api_cost"]),
        flush=True,
    )
    write(run.dir / "messages.json", run.events)
    try:
        performance.generate(run.dir, report, save=True, parts=parts)
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        IndexError,
        AttributeError,
    ) as exc:
        # Keep the original pause/error and accounting if offline evidence is damaged.
        reason = str(exc)
        try:
            status = (
                discovery.read(run.dir / "pause.json")
                if (run.dir / "pause.json").exists()
                else discovery.read(run.dir / "status.json")
            )
            reason = status.get("reason") or status.get("note") or reason
        except (ValueError, OSError, AttributeError):
            pass
        price = report["job_api_cost"]
        write(
            run.dir / "performance.md",
            f"# Performance unavailable\n\nCheck saved receipts before relying on this report. {exc}\n"
            f"\nStage {run.stage} · structural validation failure\n\n{reason}\n\n"
            f"{price['launches']} launches · {price['known_usd']:.4f} USD known API equivalent.\n"
            "Reusable evidence, local recovery and paid launch requirements are unknown until the receipts validate.\n",
        )
        print(run.name, "Performance report incomplete", exc)
