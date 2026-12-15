"""Read-only replay over saved jobs. Never invoke the director, a worker or retrieval."""

import fcntl
import json
from collections import Counter
from contextlib import nullcontext

from math_harness import (
    benchmarks,
    discovery,
    efficiency,
    integrity,
    performance,
    profiles,
    revisions,
    scouting,
)
from math_harness.prooftrace import read
from math_harness.runtime import Pause, digest, encode


def replay_scouts(folder, rows):
    result = []
    for row in rows:
        if row["role"] != "scout":
            continue
        path = folder / "attempts" / (str(int(row["id"])) + ".json")
        if not path.exists():
            continue
        saved = json.loads(path.read_text())
        packet = saved["packet"]
        if packet["ticket"] != row["id"] or packet["step"] != row["step"]:
            raise ValueError("Unbound scout")
        current = discovery.replay(path)
        result.append(
            dict(
                ticket=row["id"],
                original=saved["usable"],
                current=current["accepted"] is not None,
                errors=sorted({e["code"] for e in current["errors"]}),
            )
        )
    return result


def replay_selection(selection):
    """Re-score the saved pool using its original pre-search calibration."""
    if not selection:
        return None
    replay = profiles.rank(
        selection["ranking"],
        selection["profile"],
        selection["calibration"],
        selection["exact"],
    )

    def winner(record):
        return (record["selected"] or {}).get("identity")

    return dict(
        candidates=len(replay["ranking"]),
        changed=winner(replay) != winner(selection),
        scores={digest(r["identity"]): r["score"] for r in replay["ranking"]},
    )


def replay_job(folder, record):
    analysis = performance.analyze(folder)
    config, usage, parts, trace, packets = analysis
    rows = parts["job"]
    if integrity.simulated(config, usage, folder.name):
        return None
    if not config:
        raise ValueError("Missing run manifest")
    if read(folder, "status").get("status") == "evaluated":
        return None
    archive_data = integrity.Archive(folder, analysis)
    status, pause, tree = archive_data.status, archive_data.paused, archive_data.tree
    state = status.get("status", "paused" if pause else "unfinished")
    selected, verification, target = (
        archive_data.selected,
        archive_data.verification,
        archive_data.target,
    )
    selection, a, details = (
        archive_data.selection,
        archive_data.assessment,
        archive_data.details,
    )
    strategies = {
        name: dict(
            launches=v["cost"]["launches"],
            usd=v["cost"]["total_usd"],
            candidates=v["decisions"].get("candidate", 0),
            direct=len(v["direct_sources"]),
            synthesis=len(v["supplied_to_synthesis"]),
        )
        for name, v in details["strategies"].items()
    }
    review = archive_data.review(record)
    price = usage["job_api_cost"]
    timing = usage.get("timing", {})
    provenance = usage.get("provenance", {})
    identity = a.get("identity") or (target or {}).get("identity")
    models = sorted(
        {r["api_cost"].get("model") or r["model"] or "default" for r in rows}
    )
    match = None
    if (
        target
        and identity
        and not pause
        and status
        and provenance.get("revision")
        and models
        and "default" not in models
        and strategies
        and not trace["warnings"]
    ):
        match = digest(
            encode(
                [
                    target,
                    config.get("topic"),
                    config.get("profile"),
                    config.get("area"),
                    config.get("automatic", False),
                    config.get("lean"),
                    usage.get("call_limit"),
                    usage.get("token_allowance"),
                    usage.get("cost_cap_usd"),
                    read(folder, "lean-dependencies").get("receipts"),
                    provenance["settings"],
                    models,
                    sorted({r["api_cost"].get("rate_date") or "" for r in rows}),
                ]
            )
        )
    archive = digest(
        encode(
            [
                config,
                status,
                rows,
                selection,
                tree,
                archive_data.graph,
                read(folder, "register"),
                {step: p.get("prompt_hash") for step, p in packets.items()},
            ]
        )
    )
    return dict(
        job=folder.name,
        archive=archive,
        revision=provenance.get("revision"),
        match=match,
        identity=digest(scouting.identity(identity)) if identity else None,
        area=config.get("area"),
        profile=config.get("profile"),
        family=a.get("family"),
        status=state,
        paused=bool(pause),
        candidate=bool(selected),
        formal=bool(selected and verification.get("receipt")),
        launches=len(rows),
        known_usd=price["known_usd"],
        total_usd=price["total_usd"],
        seconds=timing.get("job") if timing.get("complete") else None,
        attempts=tree.get("attempts"),
        phases={
            k: dict(launches=v["cost"]["launches"], usd=v["cost"]["total_usd"])
            for k, v in usage["phases"].items()
        },
        strategies=strategies,
        raw=a.get("raw"),
        score=a.get("score"),
        verdict=review.get("verdict"),
        review_issue=review.get("issue"),
        credit=review.get("credit"),
        difficulty=review.get("difficulty"),
        ignored_feedback=bool(record and not review),
        replay=dict(
            scouts=replay_scouts(folder, rows),
            selection=replay_selection(selection),
            literature={
                k: v["decision"] for k, v in usage["retrieval"]["literature"].items()
            },
            ranked=[
                dict(draft=r["draft_hash"], score=r["score"]) for r in trace["ranking"]
            ],
            warnings=len(trace["warnings"]),
        ),
    )


def summarize(rows):
    prices = efficiency.subtotal(rows)
    won = sum(r["verdict"] == "verified" for r in rows)
    candidates = sum(r["candidate"] for r in rows)
    formal = sum(r["formal"] for r in rows)
    reviews = sum(bool(r["verdict"]) for r in rows)
    scouts = [s for r in rows for s in r["replay"]["scouts"]]
    return dict(
        jobs=len(rows),
        known_revisions=sum(r["revision"] is not None for r in rows),
        match_eligible=sum(r["match"] is not None for r in rows),
        ignored_feedback=sum(r["ignored_feedback"] for r in rows),
        statuses=dict(Counter(r["status"] for r in rows)),
        launches=sum(r["launches"] for r in rows),
        **prices,
        incomplete_costs=sum(r["total_usd"] is None for r in rows),
        handoffs=candidates,
        formal_handoffs=formal,
        reviewed=reviews,
        verified=won,
        reviewed_success_rate=benchmarks.ratio(won, reviews),
        usd_per_outcome={
            k: benchmarks.ratio(prices["total_usd"], v)
            if prices["total_usd"] is not None
            else None
            for k, v in dict(
                handoff=candidates, formal=formal, review=reviews, verified=won
            ).items()
        },
        unsuccessful_cost=efficiency.subtotal(
            [r for r in rows if r["verdict"] == "unsuccessful"]
        ),
        scouts_replayed=len(scouts),
        scout_changes=sum(s["original"] != s["current"] for s in scouts),
        selections_replayed=sum(r["replay"]["selection"] is not None for r in rows),
        selection_changes=sum(
            r["replay"]["selection"]["changed"]
            for r in rows
            if r["replay"]["selection"]
        ),
    )


def evaluate(root, cases=None, baseline=None):
    live = root / "live"
    if not live.is_dir():
        raise ValueError("No live history under this root")
    records = integrity.feedback(live)
    jobs = []
    excluded = {}
    for folder in sorted(live.iterdir()):
        if (
            not folder.is_dir()
            or folder.is_symlink()
            or not (folder / "run.json").exists()
        ):
            continue
        lock = folder / ".lock"
        try:
            with lock.open("rb") if lock.exists() else nullcontext() as handle:
                if handle:
                    fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                result = replay_job(folder, records.get(folder.name))
                if result is None:
                    excluded[folder.name] = "simulation_or_training"
                else:
                    jobs.append(result)
        except BlockingIOError:
            excluded[folder.name] = "active"
        except (
            Pause,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            OSError,
        ) as exc:
            excluded[folder.name] = "invalid_or_incomplete:" + type(exc).__name__
    data = dict(
        version=1,
        evaluator=revisions.revision(),
        novelty=benchmarks.challenge(cases),
        history=jobs,
        excluded=excluded,
        totals=summarize(jobs),
        reviewed=benchmarks.reviewed(jobs),
        strategy_activity=benchmarks.activity(jobs),
    )
    if baseline:
        old = json.loads(baseline.read_text())
        if old["data"]["version"] != 1 or old["sha256"] != digest(encode(old["data"])):
            raise ValueError("Changed or incompatible evaluation baseline")
        data["comparison"] = benchmarks.compare(old["data"], data)
    return dict(data=data, sha256=digest(encode(data)))
