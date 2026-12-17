"""Read-only replay over saved jobs. Never invoke the director, a worker or retrieval."""

import fcntl
import json
from collections import Counter
from contextlib import nullcontext

from math_harness import analysis as telemetry
from math_harness import (
    benchmarks,
    domain_benchmark,
    efficiency,
    integrity,
    learning,
    ledger,
    persistence,
    profiles,
    retrieval,
    revisions,
    scouting,
    stops,
)
from math_harness.prooftrace import inputs, read
from math_harness.runtime import Pause, digest, encode


def replay_attempts(folder, rows):
    """Recheck raw returns against their original inputs, before any repair."""
    result = []
    for row in rows:
        role, step, ticket = row["role"], row["step"], row["id"]
        if role not in ("scout", "assessor", "discovery_repair"):
            continue
        path = folder / "attempts" / (str(int(ticket)) + ".json")
        item = dict(ticket=ticket, role=role)
        result.append(item)
        if not path.exists():
            item["missing"] = "raw_attempt"
            continue
        saved = json.loads(path.read_text())
        ref = read(path.parent, step)
        packet = saved["packet"]
        if (
            ref
            and ref.get("ticket") != ticket
            and not any(
                r["step"] == step and r["id"] == ref.get("ticket") for r in rows
            )
        ):
            raise ValueError("Unbound attempt pointer")
        if ref.get("ticket") != ticket:
            item["missing"] = "attempt_pointer"
            continue
        if ref["sha256"] != digest(encode(saved)):
            raise ValueError("Unbound discovery attempt")
        persistence.validate(packet, step, role=role, ticket=ticket)
        if (
            not packet.get("prompt_hash")
            or not (folder / (step + ".prompt.txt")).is_file()
        ):
            item["missing"] = "prompt"
            continue
        context = inputs(folder, step, packet["prompt_hash"])
        current = scouting.diagnose(role, packet["output"], context)
        item.update(
            original=saved["usable"],
            current=current["accepted"] is not None,
            errors=sorted({e["code"] for e in current["errors"]}),
        )
    return result


def replay_scouts(folder, rows, *, attempts=None):
    if attempts is None:
        attempts = replay_attempts(folder, [r for r in rows if r["role"] == "scout"])
    return [
        {k: v for k, v in x.items() if k != "role"}
        for x in attempts
        if x["role"] == "scout" and "missing" not in x
    ]


def bound_candidates(folder, i, candidates):
    """Bind incomplete campaigns back to the paid inputs and outputs."""
    if not i:
        snapshot = read(folder, "discovery-history")
        if snapshot.get("checksum") != digest(encode(snapshot.get("data"))):
            raise ValueError("Invalid pool snapshot")
        return all(c in snapshot["data"]["pool"] for c in candidates)
    suffix = "" if i == 1 else f"-{i}"
    step = "screen" + suffix
    if not (folder / (step + ".json")).is_file():
        return False
    available = persistence.receipt(folder, step, role="scout")["output"]["candidates"][
        :
    ]
    step = "assess" + suffix
    if (folder / (step + ".json")).is_file():
        packet = persistence.receipt(folder, step, role="assessor")
        leads = inputs(folder, step, packet.get("prompt_hash"))["leads"]
        for a in packet["output"]["assessments"]:
            lead = leads[a["index"]]
            available.append(
                {k: lead[k] for k in (*scouting.BASE, *scouting.METADATA) if k in lead}
                | {k: a[k] for k in scouting.DETAIL}
            )
    if not all(c in available for c in candidates):
        raise ValueError("Round differs from original assessment")
    return True


def replay_rounds(folder, selection, usage):
    """Hold the recorded pools fixed. Never presume clearance for an unseen lead."""
    result = []
    summaries = (usage.get("discovery") or {}).get("rounds", [])
    # A stopped retry may have reconstructed only the first round. Compare
    # completed summaries against receipts and retain unfinished attempts.
    known = {r["round"]: r for r in summaries}
    for path in folder.glob("round-*.json"):
        if not path.stem[6:].isdigit():
            continue
        i = int(path.stem[6:])
        saved = read(folder, path.stem)["summary"]
        if saved["round"] != i:
            raise ValueError("Changed round identity")
        if i not in known or ("outcome" not in known[i] and not selection):
            known[i] = saved
    rounds = [known[i] for i in sorted(known)]
    if rounds and not selection:
        config = read(folder, "run")
        prior = read(folder, "calibration")
        if config.get("automatic") and prior:
            template = dict(profile=config["profile"], calibration=prior, exact=False)
        else:
            template = None
    else:
        template = selection
    review_index = 0
    for summary in rounds:
        i = summary["round"]
        saved = read(folder, "round-" + str(int(i)))
        if (
            not saved
            or not template
            or (
                not selection
                and not bound_candidates(folder, i, saved["report"]["candidates"])
            )
        ):
            review_index += len(summary.get("reviews", []))
            result.append(dict(round=i, missing=True))
            continue
        ranking = saved["ranking"]
        candidates = saved["report"]["candidates"]
        original = {x["identity"]: x for x in candidates}
        if (
            summary != saved["summary"]
            or len(original) != len(candidates)
            or sorted(original) != sorted(x["identity"] for x in ranking)
            or any(
                original[x["identity"]][k] != x[k]
                for x in ranking
                for k in ("ratings", "family")
            )
            or (selection and summary == rounds[-1] and ranking != selection["ranking"])
        ):
            raise ValueError("Inconsistent discovery checkpoint")
        if not selection and (
            summary["scores"] != [r["score"] for r in ranking]
            or summary["eligible"] != sum(r["eligible"] for r in ranking)
        ):
            raise ValueError("Changed round scores")
        reviews = summary["reviews"]
        missing = False
        for review in reviews:
            review_index += 1
            step = "before" if review_index == 1 else "before-" + str(review_index)
            verdict = read(folder, "verdict-" + step)
            if not verdict:
                missing = True
                continue
            if (
                review["step"] != step
                or verdict["identity"] != scouting.identity(review["identity"])
                or verdict["decision"] != review["decision"]
                or (
                    not verdict.get("local")
                    and step in usage.get("retrieval", {}).get("clearance", {})
                    and usage["retrieval"]["clearance"][step]["decision"]
                    != review["decision"]
                )
            ):
                raise ValueError("Changed discovery verdict")
        if missing:
            result.append(dict(round=i, missing=True))
            continue
        eligible = [x["identity"] for x in ranking if x["eligible"]]
        cleared = next(
            (r["identity"] for r in reviews if r["decision"] == "clear"), None
        )
        if any(
            r["decision"] not in ("prior", "uncertain", "duplicate", "clear")
            for r in reviews
        ):
            raise ValueError("Invalid discovery decision")
        if [r["identity"] for r in reviews] != eligible[: len(reviews)] or (
            cleared
            and (
                reviews[-1]["identity"] != cleared
                or not selection
                or cleared != (selection.get("selected") or {}).get("identity")
            )
        ):
            raise ValueError("Inconsistent review order")
        replay = replay_selection(
            dict(
                template,
                ranking=ranking,
                selected=dict(identity=cleared) if cleared else None,
            )
        )
        replay["final_choice_known"] = not replay["changed"] and (
            bool(cleared) or len(reviews) == len(eligible)
        )
        result.append(dict(round=i, **replay))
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

    # Automatic pursuit updates selected after screening. The saved order
    # still represents the original ranking before any literature vetoes.
    def eligible(record):
        return [r["identity"] for r in record["ranking"] if r["eligible"]]

    before, after = eligible(selection), eligible(replay)
    cleared = (selection["selected"] or {}).get("identity")
    return dict(
        candidates=len(replay["ranking"]),
        changed=before != after,
        eligibility_changed=set(before) != set(after),
        screened_past_first=bool(before and cleared and before[0] != cleared),
        final_choice_known=before == after and (not after or bool(cleared)),
        scores={digest(r["identity"]): r["score"] for r in replay["ranking"]},
    )


def replay_job(folder, record):
    analysis = telemetry.analyze(folder)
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
    state = archive_data.state
    selected, verification, target = (
        archive_data.selected,
        archive_data.verification,
        archive_data.target,
    )
    selection, a = archive_data.selection, archive_data.assessment
    strategies = archive_data.strategy_metrics
    review = archive_data.admission(record).review
    price = archive_data.price
    timing = usage.get("timing", {})
    provenance = usage.get("provenance", {})
    identity = a.get("identity") or (target or {}).get("identity")
    models = sorted(
        {r["api_cost"].get("model") or r["model"] or "default" for r in rows}
    )
    attempts = replay_attempts(folder, rows)
    rounds = replay_rounds(folder, selection, usage)
    reranked = replay_selection(selection)
    if reranked and rounds:
        reranked["final_choice_known"] = all(
            r.get("final_choice_known", False) for r in rounds
        )
    if reranked and any(
        x.get("missing") or x["original"] != x["current"] for x in attempts
    ):
        reranked["final_choice_known"] = False
    match = None
    cohort = None
    if (
        not pause
        and state not in ("paused", "unfinished")
        and status.get("status")
        and provenance.get("revision")
        and provenance.get("settings")
        and models
        and "default" not in models
        and usage["reconciled"] is True
        and not trace["warnings"]
        and not any("missing" in x for x in attempts + rounds)
    ):
        # Match the original request independently of discovery or proof success.
        # Require matching observed model sets as well as configured routes.
        cohort = digest(
            encode(
                [
                    config.get("topic"),
                    config.get("profile"),
                    config.get("area"),
                    config.get("automatic", False),
                    models,
                    provenance["settings"],
                    usage.get("call_limit"),
                    usage.get("token_allowance"),
                    usage.get("cost_cap_usd"),
                    read(folder, "lean-dependencies").get("receipts"),
                    sorted({r["api_cost"].get("rate_date") or "" for r in rows}),
                ]
            )
        )
    if cohort and target and identity and strategies:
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
        clearance=usage["retrieval"]["clearance"],
        revision=provenance.get("revision"),
        match=match,
        request_match=cohort,
        searched=bool(strategies),
        discovery_launches=len(parts["discovery"]),
        discovery_usd=usage["discovery_api_cost"]["total_usd"]
        if usage["reconciled"]
        else None,
        post_clearance_usd=usage["post_clearance_api_cost"]["total_usd"]
        if usage["reconciled"]
        else None,
        search_launches=sum(s["launches"] for s in strategies.values()),
        budget_scope=digest(
            encode(
                [
                    provenance.get("revision"),
                    provenance.get("settings"),
                    models,
                    usage.get("call_limit"),
                    usage.get("token_allowance"),
                    usage.get("cost_cap_usd"),
                ]
            )
        )
        if cohort
        else None,
        review_binding=archive_data.binding if a and archive_data.strategies else None,
        identity=digest(scouting.identity(identity)) if identity else None,
        area=config.get("area"),
        profile=config.get("profile"),
        family=a.get("family"),
        status=state,
        paused=bool(pause),
        candidate=bool(selected),
        formal=bool(selected and verification.get("receipt")),
        launches=len(rows),
        ledger_state=usage["ledger_check"]["state"],
        known_usd=price["known_usd"],
        total_usd=price["total_usd"],
        seconds=timing.get("job") if timing.get("complete") else None,
        attempts=tree.get("attempts"),
        failure=stops.redacted(archive_data.failure),
        phases={
            k: dict(launches=v["launches"], usd=v["total_usd"])
            for k, v in archive_data.phases.items()
        },
        strategies=strategies,
        raw=a.get("raw"),
        score=a.get("score"),
        verdict=review.get("verdict"),
        review_issue=review.get("issue"),
        credit=review.get("credit"),
        difficulty=review.get("difficulty"),
        ignored_feedback=bool(record and not review),
        discovery_yield=usage.get("yield_metrics"),
        replay=dict(
            scouts=replay_scouts(folder, rows, attempts=attempts),
            other_attempts=[
                x for x in attempts if x["role"] != "scout" and "missing" not in x
            ],
            unavailable=[x for x in attempts if "missing" in x],
            rounds=rounds,
            selection=reranked,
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
    rounds = [x for r in rows for x in r["replay"]["rounds"]]
    other = [x for r in rows for x in r["replay"]["other_attempts"]]
    scouts = [s for r in rows for s in r["replay"]["scouts"]]
    return dict(
        jobs=len(rows),
        known_revisions=sum(r["revision"] is not None for r in rows),
        reviewable=sum(bool(r["review_binding"]) for r in rows),
        request_eligible=sum(bool(r["request_match"]) for r in rows),
        match_eligible=sum(r["match"] is not None for r in rows),
        ignored_feedback=sum(r["ignored_feedback"] for r in rows),
        failure_categories=dict(
            Counter(r["failure"]["category"] for r in rows if r.get("failure"))
        ),
        statuses=dict(Counter(r["status"] for r in rows)),
        launches=sum(r["launches"] for r in rows),
        **prices,
        ledger_states=dict(Counter(r["ledger_state"] for r in rows)),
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
        rounds_replayed=sum("missing" not in x for x in rounds),
        round_changes=sum(x.get("changed", False) for x in rounds),
        missing_rounds=sum("missing" in x for x in rounds),
        unavailable_attempts=sum(len(r["replay"]["unavailable"]) for r in rows),
        other_attempts_replayed=len(other),
        other_attempt_changes=sum(x["original"] != x["current"] for x in other),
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
    damaged = {}
    for name, reason in excluded.items():
        if reason.startswith("invalid_or_incomplete"):
            receipt = ledger.check(live / name, []).get("ledger_cost")
            damaged[name] = receipt["known_usd"] if receipt else None
    totals = summarize(jobs)
    if damaged:
        totals["total_usd"] = None
        totals["usd_per_outcome"] = dict.fromkeys(totals["usd_per_outcome"])
    data = dict(
        excluded_known_usd=damaged,
        version=1,
        evaluator=revisions.revision(),
        novelty=benchmarks.challenge(cases),
        retrieval=retrieval.benchmark(),
        domains=domain_benchmark.benchmark(),
        history=jobs,
        excluded=excluded,
        totals=totals,
        reviewed=benchmarks.reviewed(jobs),
        exact_answer_holdouts=learning.holdouts(live),
        strategy_activity=benchmarks.activity(jobs),
    )
    if baseline:
        old = json.loads(baseline.read_text())
        if old["data"]["version"] != 1 or old["sha256"] != digest(encode(old["data"])):
            raise ValueError("Changed or incompatible evaluation baseline")
        data["comparison"] = benchmarks.compare(old["data"], data)
    return dict(data=data, sha256=digest(encode(data)))
