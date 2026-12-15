"""Read-only, bounded supervision of a single investigation."""

import fcntl
import json
import sqlite3
from collections import Counter
from contextlib import closing, nullcontext

from math_harness import costs, efficiency, evidence, performance
from math_harness.prooftrace import inputs, read
from math_harness.runtime import digest, encode


def snapshot(folder, sections, prior=None):
    job = folder.name
    scope = digest(str(folder.resolve()))
    hashes = {k: digest(encode(v))[:24] for k, v in sections.items()}
    cursor = dict(version=1, scope=scope, hashes=hashes)
    result = dict(job=job, cursor=cursor)
    if prior is not None:
        old = prior["cursor"]
        if (
            prior["job"] != job
            or old["scope"] != scope
            or old["version"] != 1
            or prior["checksum"] != digest(encode(old))
        ):
            raise ValueError("Changed or unrelated summary cursor")
        result["removed"] = sorted(old["hashes"].keys() - hashes.keys())
        sections = {
            k: v for k, v in sections.items() if old["hashes"].get(k) != hashes[k]
        }
    result["changes" if prior is not None else "sections"] = sections
    result["checksum"] = digest(encode(cursor))
    return result


def active_job(folder):
    uri = (folder.parent / "research.sqlite").resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = costs.attach(
                [
                    dict(row)
                    for row in db.execute(
                        """SELECT calls.*, telemetry.details, api_costs.snapshot FROM calls
                LEFT JOIN telemetry ON calls.id=telemetry.ticket
                LEFT JOIN api_costs ON calls.id=api_costs.ticket
                WHERE calls.job=? ORDER BY calls.id""",
                        (folder.name,),
                    )
                ]
            )
    except sqlite3.Error as exc:
        raise ValueError("Live job ledger unavailable") from exc
    tree = read(folder, "tree")
    graph = read(folder, "obligations")
    if graph and digest(encode(graph["data"])) != graph["sha256"]:
        raise ValueError("Changed obligation graph")
    obligations = graph.get("data", {}).get("obligations", {})
    return dict(
        obligations=dict(Counter(v["state"] for v in obligations.values())),
        state=dict(
            status="active",
            provisional=True,
            latest_step=rows[-1]["step"] if rows else None,
            pending=sum(r["state"] == "pending" for r in rows),
            attempts=tree.get("attempts"),
            branches=dict(Counter(n["status"] for n in tree.get("nodes", {}).values())),
        ),
        job_api_cost=costs.summary(rows),
    )


def clip(value):
    text = str(value)
    return text[:237] + "..." if len(text) > 240 else text


def findings(register, packets):
    result = []
    for item in register.get("entries", []):
        step = item["step"]
        if step in register.get("quarantine", {}):
            continue
        packet = packets.get(step, {})
        if packet.get("output_hash") == item.get("sha256") and packet:
            out = packet["output"]
            result.append(
                dict(
                    step=step,
                    sha256=packet["output_hash"],
                    scope=item.get("scope"),
                    deduction=out.get("deduction", out.get("claim")),
                    boundary=out.get("boundary"),
                    obstacle=out.get("obstacle"),
                )
            )
    return result


def validate_job(folder, config, report, trace, packets, pause, status, draft, graph):
    selected = None
    synthetic = config.get("demo") or report.get("synthetic", False)
    if (
        not pause
        and status.get("status") == "human_review"
        and not synthetic
        and status.get("published") is False
    ):
        if not trace["draft_sources"] or not any(
            e["ticket"] in trace["draft_sources"] and e["step"] in status["evidence"]
            for e in trace["lineage"]
        ):
            raise ValueError("Missing or quarantined draft source")
        selected = evidence.handoff(folder, status, packets, draft)
        if config.get("lean") and (
            not isinstance(status.get("lean"), dict) or not status["lean"]
        ):
            raise ValueError("Missing Lean handoff receipt")
        for name in ("before", "refresh"):
            review = report["retrieval"]["literature"].get(
                selected["reviews"][name]["step"]
            )
            if review and review["decision"] != "clear":
                raise ValueError("Literature clearance mismatch")
    verification, source = evidence.verification(folder, status, packets, selected)
    target = selected["target"] if selected else graph.get("target")
    if not target:
        for entry in reversed(trace["lineage"]):
            if entry["role"] in ("priority", "worker"):
                step = entry["step"]
                target = inputs(folder, step, packets[step].get("prompt_hash")).get(
                    "target"
                )
                if target:
                    break
    return selected, verification, source, target


def describe(folder, parent, export, prior):
    config, report, parts, trace, packets = performance.analyze(folder)
    pause = read(folder, "pause")
    status = dict({"status": "paused"}, **pause) if pause else read(folder, "status")
    tree = read(folder, "tree")
    register = read(folder, "register")
    draft = read(folder, "draft")
    graph = read(folder, "obligations").get("data", {})
    synthetic = config.get("demo") or report.get("synthetic", False)
    selected, verification, source, target = validate_job(
        folder, config, report, trace, packets, pause, status, draft, graph
    )
    details = efficiency.diagnostics(parts["job"], tree, trace, packets)
    provisional = findings(register, packets)
    obligations = graph.get("obligations", {})
    signals = Counter(item["signal"] for item in details["repeat_signals"])
    phases = {
        k: {key: v["cost"][key] for key in ("launches", "known_usd", "total_usd")}
        for k, v in report["phases"].items()
    }
    sections = dict(
        state=dict(
            status=status.get("status", "unfinished"),
            reason=clip(status.get("reason") or status.get("note", "")),
            identity=(target or {}).get("identity")
            or (status.get("selection") or {}).get("identity"),
            profile=config.get("profile"),
            model=config.get("model"),
            synthetic=synthetic,
            attempts=tree.get("attempts"),
            cache_hits=report.get("cache_hits"),
            warnings=len(trace["warnings"]),
            meter_points=(report.get("meter") or {}).get("used_points"),
            reconciled=report["reconciled"],
            legacy_review_prompts=len(selected["legacy_unhashed_prompts"])
            if selected
            else None,
            lean=verification["state"],
            candidate_sha256=selected["draft_sha256"] if selected else None,
        ),
        job_api_cost=report["job_api_cost"],
        phases=phases,
        search=dict(
            obligations=len(obligations),
            first_obligations=[
                dict(id=k, state=v["state"], statement=clip(v["statement"]))
                for k, v in sorted(obligations.items())[:4]
            ],
            provisional=len(provisional),
            latest=[
                dict(
                    step=f["step"],
                    deduction=clip(f["deduction"]),
                    boundary=clip(f["boundary"]),
                )
                for f in provisional[-2:]
            ],
            quarantined=len(register.get("quarantine", {})),
            draft_sources=trace["draft_sources"][:5],
            unresolved=[
                dict(branch=k, reason=clip(n.get("reason") or n.get("obstacles")))
                for k, n in sorted(tree.get("nodes", {}).items())
                if n.get("status") != "candidate"
                and (n.get("reason") or n.get("obstacles"))
            ][:3],
        ),
        possible_repetition=dict(
            signals=dict(signals),
            reduction_overlaps=len(details["reduction_overlaps"]),
            matching_web_actions=len(details["matching_web_actions"]),
            observed_queries=details["observed_queries"],
            repeated_queries=details["repeated_queries"],
            unknown_web_counts=report["job_api_cost"]["unknown_web_counts"],
        ),
    )
    if parent:
        sections["parent"] = efficiency.parent_costs(
            parent, folder.name, report["job_api_cost"]
        )
    result = snapshot(folder, sections, prior)
    if export is not None:
        details.update(
            phases=report["phases"],
            warnings=trace["warnings"],
            retrieval=report["retrieval"],
            parent=sections.get("parent"),
        )
        math = mathematics(target, selected, provisional, obligations, trace, packets)
        files = {
            "summary.json": snapshot(folder, sections),
            "analysis.json": details,
            "mathematics.json": math,
            "verification.json": verification,
            "performance.md": performance.render(folder, report, parts, trace, config),
        }
        if parent:
            files["performance.md"] += efficiency.parent_report(sections["parent"])
        if selected:
            files["publication/candidate.md"] = evidence.manuscript(
                selected, verification
            )
            if isinstance(source, dict):
                files.update({"publication/" + k: v for k, v in source.items()})
                manifest = verification["manifest"]
                receipt = verification["receipt"]
                files["publication/manifest.json"] = dict(
                    modules=manifest["modules"],
                    order=manifest["order"],
                    theorem="HarnessResult",
                    **{
                        key: receipt[key]
                        for key in (
                            "version",
                            "library",
                            "axioms",
                            "export_sha256",
                            "source_sha256",
                            "steps",
                        )
                    },
                )
            elif source:
                files["publication/Candidate.lean"] = source
        evidence.export(folder, export, files)
    return result


def mathematics(target, selected, provisional, obligations, trace, packets):
    return dict(
        target=target,
        selected=selected,
        provisional=provisional,
        obligations=obligations,
        lineage=trace["lineage"],
        reviews={
            e["step"]: {
                k: v
                for k, v in packets[e["step"]]["output"].items()
                if k != "alternative_proof"
            }
            for e in trace["lineage"]
            if e["role"] in ("priority", "referee", "check", "integrate", "equivalence")
        },
        decisions={
            e["step"]: packets[e["step"]]["output"].get("decision")
            for e in trace["lineage"]
        },
    )


def inspect_job(folder, since=None, parent=None, export=None):
    prior = json.loads(since.read_text()) if since else None
    lock = folder / ".lock"
    with lock.open("rb") if lock.exists() else nullcontext() as handle:
        if handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                if export or parent:
                    raise ValueError(
                        "Wait for a saved checkpoint before exporting or adding parent usage"
                    )
                return snapshot(folder, active_job(folder), prior)
        return describe(folder, parent, export, prior)
