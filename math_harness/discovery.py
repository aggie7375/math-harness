"""Staged discovery, durable evidence and bounded, offline recovery."""

import json
import re
import time
from collections import Counter

from math_harness import costs, novelty, persistence, profiles, scouting
from math_harness.runtime import Pause, digest, encode, stamp, write
from math_harness.sources import TTL as TTL

ROLES = ("scout", "assessor", "discovery_repair")


def read(path):
    return json.loads(path.read_text())


def replay(path):
    document = read(path)
    p = document.get("packet", document) if isinstance(document, dict) else {}
    if "output" not in p:
        return scouting.inspect(document, limit=5)
    if p.get("role") != "scout" or p.get("output_hash") != digest(encode(p["output"])):
        raise ValueError("Expected an intact scout receipt")
    fixed = document.get("specific_request", False)
    return scouting.diagnose(
        "scout",
        p["output"],
        dict(
            specific_request=fixed,
            locator=document.get("locator", {}),
            **({"width": document["width"]} if document.get("width") else {}),
        ),
    )


def capture(run, packet, inputs, measured):
    """Persist returned data locally before any acceptance or repair."""
    folder = run.dir / "attempts"
    folder.mkdir(exist_ok=True)
    step = packet["step"]
    if packet["role"] == "discovery_repair":
        packet["repair_for"] = inputs["repair_for"]
    audit = scouting.diagnose(packet["role"], packet["output"], inputs)
    record = dict(
        packet=packet,
        measured=measured,
        locator=inputs.get("locator", {}),
        width=inputs.get("width"),
        specific_request=inputs.get("specific_request", False),
        diagnostic={k: v for k, v in audit.items() if k != "accepted"},
        usable=audit["accepted"] is not None,
    )
    path = folder / (str(packet["ticket"]) + ".json")
    write(path, record)
    with run.store.db() as db:
        ticket = packet["ticket"]
        details = json.loads(
            db.execute(
                "SELECT details FROM telemetry WHERE ticket=?", (ticket,)
            ).fetchone()[0]
        )
        if packet["role"] == "assessor":
            details["batch_size"] = len(inputs["leads"])
        details["validation"] = (
            "rejected"
            if not record["usable"]
            else "partial"
            if audit["errors"]
            else "valid"
        )
        db.execute(
            "UPDATE telemetry SET details=? WHERE ticket=?", (encode(details), ticket)
        )
    write(
        folder / (step + ".json"),
        dict(ticket=packet["ticket"], sha256=digest(encode(record))),
    )
    return record


def historical_input(run, role):
    # These roles supply leads only. A current registry screen and independent
    # review are required even when an assessor can reuse an older statement.
    return (
        run.archived_round
        or run.replaying_selection
        or (run.adaptive and run.cfg.automatic and role in ROLES)
    )


def load_attempt(run, step, key, role):
    folder = run.dir / "attempts"
    pointer = folder / (step + ".json")
    if not pointer.exists():
        return
    ref = read(pointer)
    record = read(folder / (str(int(ref["ticket"])) + ".json"))
    p = record["packet"]
    try:
        if ref["sha256"] != digest(encode(record)):
            raise ValueError("Unbound attempt")
        persistence.validate(p, step, role=role, key=key, ticket=ref["ticket"])
    except ValueError as exc:
        raise Pause("Changed discovery attempt. Inspect saved evidence.") from exc
    if not historical_input(run, role) and not 0 <= time.time() - p["epoch"] <= TTL:
        raise Pause("Discovery evidence expired. Start a new investigation.")
    if not record["measured"]:
        raise Pause("Attempt lacks usage telemetry. Inspect the adapter.")
    return record


def resolve(run, record, inputs):
    p = record["packet"]
    data = p["output"]
    role = p["role"]
    audit = scouting.diagnose(role, data, inputs)
    answer = audit["accepted"]
    if answer is None and role != "discovery_repair":
        assessment = role == "assessor"
        repair = scouting.repair_input(data, audit, assessment, inputs.get("leads"))
        if repair:
            previous = run.dir / "attempts/discovery-repair.json"
            if previous.exists():
                ticket = read(previous)["ticket"]
                earlier = read(previous.parent / (str(int(ticket)) + ".json"))["packet"]
                if earlier.get("repair_for") != p["ticket"]:
                    raise Pause("The single discovery repair has already been used.")
            patch = run.ask(
                "discovery-repair", "discovery_repair", repair_for=p["ticket"], **repair
            )
            key = "assessments" if assessment else "candidates"
            revised = list(data[key])
            revised[repair["position"]] = {**repair["item"], **patch["patch"]}
            answer = scouting.diagnose(role, {**data, key: revised}, inputs)["accepted"]
    if answer is None:
        raise Pause(
            f"Invalid {role} response. Inspect attempts/{p['ticket']}.json. No automatic rediscovery."
        )
    return dict(p, output=answer, output_hash=digest(encode(answer)))


def remember(run, lead, reason, score=None):
    if run.archived_round:
        return
    key = scouting.identity(lead["identity"])
    with run.store.db() as db:
        db.execute(
            """INSERT INTO leads(job,identity,display,source,reason,score,profile,epoch)
            VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(job,identity) DO UPDATE SET
            reason=excluded.reason,score=coalesce(excluded.score,leads.score),
            source=coalesce(excluded.source,leads.source)""",
            (
                run.name,
                key,
                lead["identity"],
                lead.get("primary"),
                reason,
                score,
                run.cfg.profile,
                time.time(),
            ),
        )


def ledger(store):
    with store.db() as db:
        leads = [dict(r) for r in db.execute("SELECT * FROM leads ORDER BY epoch DESC")]
        reports = {
            row["job"]: json.loads(row["report"])
            for row in db.execute("SELECT * FROM discoveries")
        }
    for lead in leads:
        for item in reports.get(lead["job"], {}).get("leads", []):
            if item["identity"] == lead["display"] and "detail" in item:
                lead["detail"] = item["detail"]
    return dict(
        leads=leads,
        rejections={k: v["rejected"] for k, v in reports.items() if v["rejected"]},
    )


def history(run):
    """Import legacy target reservations as well as current lead records."""
    from math_harness import stops, targets

    with run.store.db() as db:
        prior = db.execute(
            """SELECT identity,reason,profile,epoch FROM leads WHERE job!=?
              ORDER BY epoch DESC""",
            (run.name,),
        ).fetchall()
    blocked = {}
    for row in prior:
        reason = row["reason"]
        if (
            run.recovery
            and stops.revisit(run, reason)
            and time.time() - row["epoch"] >= TTL
        ):
            continue
        if reason in (
            "attempted",
            "human_review",
            "prior",
            "partial",
            "lean_blocked",
            "lean_mismatch",
            "blocked",
            "stalled",
            "hold",
        ):
            blocked.setdefault(scouting.identity(row["identity"]), reason)
        elif (
            time.time() - row["epoch"] < TTL
            and not (run.adaptive and run.cfg.automatic and reason == "out_of_band")
            and reason not in ("eligible", "selected", "history")
            and (reason != "out_of_band" or run.cfg.profile == row["profile"])
        ):
            blocked.setdefault(scouting.identity(row["identity"]), reason)
    for path in sorted(
        run.cfg.home.glob("?" * 64 + ".json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ):
        item = read(path)
        if (
            item.get("job") == run.name
            or not item.get("target")
            or not targets.live_reservation(run.cfg.home, item)
        ):
            continue
        key = scouting.identity(item["target"]["identity"])
        if (
            run.recovery
            and stops.revisit(run, item["status"])
            and time.time() - path.stat().st_mtime >= TTL
        ):
            continue
        if item["status"] not in ("uncertain", "skipped", "duplicate"):
            blocked.setdefault(key, item["status"])
    for entry in run.cfg.exclude_ids:
        blocked[scouting.identity(entry)] = "explicit"
    return blocked


def shortlist(run, scout_input):
    path = run.dir / "discovery-history.json"
    if not path.exists():
        if (run.dir / "screen.json").exists() or (
            run.dir / "attempts/screen.json"
        ).exists():
            raise Pause("Missing original discovery history")
        blocked = history(run)
        avoid = list(
            dict.fromkeys(
                [*(scouting.identity(k) for k in run.cfg.exclude_ids), *blocked]
            )
        )
        write(
            path, dict(blocked=blocked, avoid=[k for k in avoid if len(k) <= 140][:24])
        )
    snapshot = read(path)
    blocked = snapshot["blocked"]
    if not scout_input["specific_request"]:
        scout_input["avoid_ids"] = snapshot["avoid"]
    else:
        scout_input["locator"] = {
            k: v
            for k, v in run.novelty["topic"]["spec"].items()
            if k in ("identifier", "tag", "part")
        }
    run.discovery["scope"] = "exact" if scout_input["specific_request"] else "discovery"
    report = run.ask("screen", "scout", **scout_input)
    run.discovery["scope"] = (
        "exact" if scout_input["specific_request"] else report["scope"]
    )
    return assess_batch(run, report, blocked, specific=scout_input["specific_request"])


def fingerprint(lead):
    """Only reuse difficulty for the same statement, edition and mathematical information."""
    return digest(
        encode(
            [
                lead.get(k, "").strip()
                for k in ("primary", "statement", "partial_results", "tractability")
            ]
        )
    )


def source_location(url):
    """Unify arXiv navigation links. Keep editions and mathematical anchors distinct."""
    match = re.fullmatch(
        r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5}v\d+)"
        r"(?:\.pdf)?(?:#(?:page=\d+|S\d+(?:\.SS\d+)*))?",
        url.strip(),
    )
    return "arxiv:" + match[1] if match else url.strip()


def difficulty_evidence(lead):
    return (
        source_location(lead["primary"]),
        lead.get("partial_results", "").strip(),
        lead.get("tractability", "").strip(),
    )


def assessment_key(lead):
    return digest(encode([lead["statement"].strip(), *difficulty_evidence(lead)]))


def unchanged(run, lead):
    key = scouting.identity(lead["identity"])
    saved = getattr(run, "difficulty_memory", {}).get(key)
    if isinstance(saved, dict):
        return assessment_key(lead) in saved["matches"]
    return saved == fingerprint(lead)  # Frozen pre-update discovery histories.


def assess_batch(run, report, blocked, *, specific=False, suffix="", pooled=False):
    candidates = report["candidates"]
    run.discovery["valid"] = run.discovery.get("valid", 0) + (
        0 if pooled else len(candidates)
    )
    run.discovery["outcome"] = "valid_skip" if not candidates else "screening"
    for item in report.get("exclusions", []):
        remember(run, item, "excluded")
        run.discovery["leads"].append(
            dict(identity=item["identity"], reason="excluded", detail=item["reason"])
        )
    kept = []
    ready = []
    leads = []
    for c in candidates:
        key = scouting.identity(c["identity"])
        if key in blocked and (not specific or blocked[key] == "explicit"):
            run.discovery["leads"].append(
                dict(identity=c["identity"], reason="history", detail=blocked[key])
            )
            if not run.cfg.automatic:
                remember(run, c, "history")
            continue
        if run.cfg.automatic and scouting.no_route(c):
            remember(run, c, "no_tractable_route")
            run.discovery["leads"].append(
                dict(identity=c["identity"], reason="no_tractable_route")
            )
            continue
        if run.knowledge and c.get("partial_results"):
            run.partial_results[c["identity"]] = c["partial_results"]
        if specific:
            ready.append(c)
            continue
        # The public search is still mandatory before independent review.
        # Unrated leads can be assessed together from their primary statements.
        if run.adaptive and run.cfg.automatic and "ratings" not in c:
            if unchanged(run, c):
                run.discovery["leads"].append(
                    dict(identity=c["identity"], reason="known_difficulty")
                )
                continue
            history = getattr(run, "difficulty_memory", {}).get(key)
            item = dict(index=len(kept), **c, abstracts=[], gaps=[])
            if isinstance(history, dict):
                item["previous_obstacle_to_recheck"] = history["obstacle"]
            leads.append(item)
            kept.append(c)
            continue
        spec = novelty.target_spec(run, c, discovery=True)
        run.lead_specs[c["identity"]] = spec
        report_key = digest(encode(spec))
        if report_key not in run.lead_reports:
            path = run.dir / ("lead-" + report_key + ".json")
            if not path.exists() and (
                run.stages or (run.dir / "selection.json").exists()
            ):
                raise Pause("Missing original lead receipt")
            if (run.cfg.home / (run.budget.name + ".stop")).exists():
                raise Pause("Campaign stopped")
            run.lead_reports[report_key] = novelty.screen(
                path,
                spec,
                run.budget.deadline,
                store=None if pooled else run.store,
                historical=run.replaying_selection or run.archived_round,
            )
        evidence = run.lead_reports[report_key]
        if evidence["decision"] != "review":
            run.discovery["leads"].append(
                dict(
                    identity=c["identity"],
                    reason=evidence["decision"],
                    receipt=report_key,
                )
            )
            remember(run, c, evidence["decision"])
            continue
        if run.recovery and run.cfg.automatic and "ratings" in c and not pooled:
            # Reassess marginal pre-ratings only with fresh mathematical evidence.
            score = profiles.score(c["ratings"])
            lo, hi = profiles.BANDS[run.cfg.profile]
            if score in (lo - 1, hi + 1) and any(
                h.get("scope_hint") == "limited" for h in evidence["hits"]
            ):
                c = {k: v for k, v in c.items() if k not in scouting.DETAIL}
                run.event(
                    "director",
                    "assessor",
                    "recovery",
                    dict(
                        reason="borderline rating",
                        action="reassess with partial result",
                        outcome="queued",
                    ),
                )
        if "ratings" in c:  # A compatible adapter may already have assessed this lead.
            ready.append(c)
            continue
        summary = novelty.summary(evidence, scout=True)
        leads.append(
            dict(
                index=len(kept),
                **c,
                abstracts=summary["leads"][:2],
                gaps=summary["gaps"],
            )
        )
        kept.append(c)
    if leads:
        assessment = run.ask(
            "assess" + suffix,
            "assessor",
            leads=leads,
            weights=profiles.WEIGHTS,
            **({"width": run.cfg.candidates_per_round} if run.cfg.automatic else {}),
        )
        by_index = {a["index"]: a for a in assessment["assessments"]}
        for i, c in enumerate(kept):
            if i in by_index:
                ready.append(dict(c, **{k: by_index[i][k] for k in scouting.DETAIL}))
            else:
                remember(run, c, "invalid_assessment")
                run.discovery["leads"].append(
                    dict(identity=c["identity"], reason="invalid_assessment")
                )
    return dict(
        decision="select" if ready else "skip",
        scope=report["scope"],
        comparison=report["comparison"],
        candidates=ready,
    )


def ranked(run, report, target):
    choices = {c["identity"]: c for c in report["candidates"]}
    for item in run.selection["ranking"]:
        c = choices[item["identity"]]
        reason = (
            "selected"
            if target and target["identity"] == c["identity"]
            else ("eligible" if item["eligible"] else "out_of_band")
        )
        remember(run, c, reason, item["score"])
        run.discovery["leads"].append(
            dict(identity=c["identity"], score=item["score"], reason=reason)
        )
    if run.discovery.get("valid"):
        run.discovery["outcome"] = (
            "selected" if target else ("no_band_match" if choices else "filtered")
        )
    run.discovery.update(
        selected=bool(target),
        eligible=sum(r["eligible"] for r in run.selection["ranking"]),
    )


def summarize(run, rows):
    details = dict(run.discovery)
    counts = Counter()
    details["rejected"] = []
    details["submitted"] = 0
    for f in (run.dir / "attempts").glob("[0-9]*.json"):
        try:
            attempt = read(f)
        except (ValueError, OSError):
            counts["unreadable_receipt"] += 1
            continue
        if (
            not isinstance(attempt, dict)
            or not {"packet", "diagnostic", "usable"} <= attempt.keys()
        ):
            counts["unreadable_receipt"] += 1
            continue
        audit = attempt["diagnostic"]
        if attempt["packet"]["role"] == "scout":
            details["submitted"] += len(audit["checks"])
            for c in audit["checks"]:
                if not c["valid"]:
                    details["rejected"].append(
                        dict(
                            **c,
                            errors=[
                                e for e in audit["errors"] if e["index"] == c["index"]
                            ],
                        )
                    )
        if not attempt["usable"] and details.get("outcome") in (None, "screening"):
            details["outcome"] = "invalid_response"
        counts.update(e["code"] for e in audit["errors"])
        counts["normalized"] += len(audit["fixes"])
    details["validation"] = dict(counts)
    details["scouts"] = sum(r["role"] == "scout" for r in rows)
    details["repairs"] = sum(r["role"] == "discovery_repair" for r in rows)
    discovery_rows = [
        r for r in rows if r["role"] in ROLES or r["step"].startswith("before")
    ]
    details["api_cost"] = costs.summary(discovery_rows)
    details["reviewed"] = sum(r["role"] == "priority" for r in discovery_rows)
    details["assessment_batches"] = [
        dict(
            ticket=r["id"],
            size=(r.get("telemetry") or {}).get("batch_size"),
            usd=r["api_cost"]["total_usd"],
        )
        for r in discovery_rows
        if r["role"] == "assessor"
    ]
    details["seconds"] = round(sum(r["duration"] or 0 for r in discovery_rows), 3)
    details["observed"] = costs.observed(discovery_rows)
    details["uncached_input"] = (
        sum(r["telemetry"]["uncached_input_tokens"] for r in discovery_rows)
        if all(
            (r["telemetry"] or {}).get("uncached_input_tokens") is not None
            for r in discovery_rows
        )
        else None
    )
    details["cached_queries"] = sum(
        q.get("cached", False)
        for report in {
            digest(encode(v)): v
            for v in [
                *(v for k, v in run.novelty.items() if k != "refresh"),
                *run.lead_reports.values(),
            ]
        }.values()
        for group in report.get("queries", {}).values()
        for q in group
    )
    details["utc"] = stamp()
    with run.store.db() as db:
        db.execute(
            "INSERT OR REPLACE INTO discoveries VALUES(?,?)",
            (run.name, encode(details)),
        )
    write(run.dir / "discovery.json", details)
    return details


def analytics(store):
    with store.db() as db:
        details = [
            json.loads(r[0]) for r in db.execute("SELECT report FROM discoveries")
        ]

    def group(items):
        n = len(items)
        scouts = sum(x["scouts"] for x in items)
        cleared = sum(x.get("cleared", False) for x in items)
        valid = sum(x.get("valid", 0) for x in items)
        total = round(sum(x["api_cost"]["known_usd"] for x in items), 9)
        incomplete = sum(x["api_cost"]["incomplete_launches"] for x in items)
        eligible = sum(x.get("eligible", 0) for x in items)
        submitted = sum(x["submitted"] for x in items)
        meters = [x["meter"] for x in items if "meter" in x]
        known = sum(m["used_points"] is not None for m in meters)
        diagnostics = Counter()
        reasons = Counter()
        for x in items:
            diagnostics.update(x["validation"])
            reasons.update(c["reason"] for c in x["leads"])
        return dict(
            jobs=n,
            assessments_by_size={
                str(size): dict(
                    batches=len(batch),
                    known_usd=round(sum(t["usd"] or 0 for t in batch), 9),
                    incomplete=sum(t["usd"] is None for t in batch),
                )
                for size in range(1, 6)
                if (
                    batch := [
                        t
                        for x in items
                        for t in x.get("assessment_batches", [])
                        if t["size"] == size
                    ]
                )
            },
            fresh_rounds=sum(x.get("fresh_rounds", min(x["scouts"], 1)) for x in items),
            pool_clearances=sum(
                bool(x.get("pool_selection") and x.get("cleared")) for x in items
            ),
            stop_states=dict(Counter(x["status"] for x in items)),
            scouts=scouts,
            valid_candidates=valid,
            selected=sum(x.get("selected", False) for x in items),
            eligible=eligible,
            eligible_per_100_jobs=100 * eligible / n if n else None,
            submitted=submitted,
            valid_fraction=valid / submitted if submitted else None,
            duplicate_fraction=diagnostics["duplicate"] / submitted
            if submitted
            else None,
            outcomes=dict(Counter(x.get("outcome", x["status"]) for x in items)),
            metered=len(meters),
            interpretable=known,
            saturated=sum(m["reason"] == "saturated" for m in meters),
            interpretable_fraction=known / len(meters) if meters else None,
            observed_queries=sum(x["observed"]["observed_queries"] for x in items),
            repeated_queries=sum(x["observed"]["repeated_queries"] for x in items),
            uncached_input_per_valid_candidate=sum(x["uncached_input"] for x in items)
            / valid
            if valid and all(x["uncached_input"] is not None for x in items)
            else None,
            cleared=cleared,
            cleared_per_100_jobs=100 * cleared / n if n else None,
            repairs=sum(x["repairs"] for x in items),
            retries_per_100_scouts=100
            * sum(max(x["scouts"] - x.get("fresh_rounds", 1), 0) for x in items)
            / scouts
            if scouts
            else None,
            known_usd=total,
            incomplete_launches=incomplete,
            usd_per_clearance=total / cleared if cleared and not incomplete else None,
            usd_per_valid_candidate=total / valid if valid and not incomplete else None,
            cached_queries=sum(x["cached_queries"] for x in items),
            validation=dict(diagnostics),
            lead_decisions=dict(reasons),
        )

    return dict(
        total=group(details),
        by_profile_and_scope={
            p: {
                s: group([x for x in details if x["profile"] == p and x["scope"] == s])
                for s in ("exact", "discovery")
            }
            for p in profiles.LIMITS
        },
        by_profile={
            p: group([x for x in details if x["profile"] == p]) for p in profiles.LIMITS
        },
        by_scope={
            s: group([x for x in details if x["scope"] == s])
            for s in ("exact", "discovery", "unknown")
        },
    )
