"""Target selection and discovery checkpoints for fixed and automatic investigations."""

import json
import time
from collections import Counter
from contextlib import ExitStack

from math_harness import (
    candidate_pool,
    discovery,
    novelty,
    outcomes,
    profiles,
    scouting,
    stops,
    targets,
)
from math_harness.runtime import (
    BudgetExhausted,
    Pause,
    digest,
    encode,
    lock,
    write,
)

POLICIES = {
    "recent": "Look for explicit numbered questions in recent papers.",
    "diversify": "Switch authors, papers and subfields within the requested area.",
    "partial": "Look for near-complete partial results with a precise remaining gap.",
    "testable": "Look for efficient exact tests and feasible counterexample searches.",
    "catalogue": "Try curated open problem lists, surveys or workshop problem collections. Verify the primary paper.",
    "families": "Explore a different problem family and new primary sources.",
}


def strategy_order(run):
    # Historical round receipts keep intake clearance for audit. Route on
    # downstream outcomes, without treating a handoff as a verified solution.
    with run.store.db() as db:
        records = db.execute(
            """SELECT s.*, r.status AS final_status
            FROM strategies s
            LEFT JOIN results r USING(job)
            WHERE s.profile=? AND s.area=? AND s.policy!='pool' AND s.job!=?""",
            (run.cfg.profile, run.cfg.area, run.name),
        ).fetchall()
        reports = {
            job: json.loads(report)
            for job, report in db.execute(
                "SELECT job,report FROM discoveries WHERE job IN (SELECT job FROM strategies WHERE profile=? AND area=?)",
                (run.cfg.profile, run.cfg.area),
            )
        }
    evidence = (
        {r["job"]: r for r in outcomes.samples(run.store) if r["area"] == run.cfg.area}
        if records
        else {}
    )
    weights = []
    for row in records:
        report = reports.get(row["job"], {})
        final = row["final_status"] or report.get("status")
        result = evidence.get(row["job"], {})
        verdict = (result.get("feedback") or {}).get("verdict")
        denied = final in ("prior", "duplicate", "uncertain") or verdict in (
            "prior",
            "unsuccessful",
        )
        gain = min(1, row["eligible"] / max(1, row["fresh"]))
        if not row["cleared"] or denied:
            gain = 0
        elif final:
            gain += int(bool(result.get("deductions"))) + 2 * int(verdict == "verified")
        cost = report.get("api_cost", {}).get("total_usd")
        # Weight by mean campaign discovery expense when complete. Never
        # reward an unknown price as a free round.
        expense = (
            cost / max(1, report.get("fresh_rounds", 0)) if cost is not None else 1
        )
        weights.append(gain / (1 + expense))

    def best(key):
        attempts = Counter()
        successes = Counter()
        for row, weight in zip(records, weights):
            name = row[key]
            attempts[name] += 1
            successes[name] += weight
        return sorted(
            (k for k in attempts if k and attempts[k] >= 3 and successes[k]),
            key=lambda k: (-(successes[k] + 1) / (attempts[k] + 2), k),
        )

    preferred = best("policy")
    tried = Counter(row["policy"] for row in records)
    opening = min(POLICIES, key=lambda name: tried[name])
    return list(dict.fromkeys([opening, *preferred, *POLICIES])), best("field")[:3]


def checkpoint(path, data):
    if path.exists():
        if discovery.read(path) != data:
            raise Pause("Changed discovery checkpoint: " + path.name)
    else:
        write(path, data)


def snapshot(run, prior):
    path = run.dir / "discovery-history.json"
    if not path.exists():
        if (run.dir / "attempts").exists() or (run.dir / "selection.json").exists():
            raise Pause("Missing frozen discovery history")
        blocked = discovery.history(run)
        policies, fields = strategy_order(run)
        memory = {} if run.adaptive else None
        examples = []
        data = dict(
            blocked=blocked,
            policies=policies,
            fields=fields,
            avoid=list(
                dict.fromkeys(
                    [*(scouting.identity(x) for x in run.cfg.exclude_ids), *blocked]
                )
            ),
            pool=candidate_pool.shortlist(
                run, blocked, prior, memory=memory, examples=examples
            ),
        )
        if memory is not None:
            data["difficulty_examples"] = examples[:2]
            data["difficulty"] = memory
            data["past_scores"] = {
                k: memory[k]["scores"]
                for k in sorted(memory, key=lambda k: -len(memory[k]["scores"]))[:8]
                if len(k) <= 140
            }
        write(path, dict(data=data, checksum=digest(encode(data))))
    packet = discovery.read(path)
    if packet["checksum"] != digest(encode(packet["data"])):
        raise Pause("Invalid discovery history")
    return packet["data"]


def reserved(run, entry):
    status = entry["status"]
    if entry["job"] == run.name or status in ("skipped", "uncertain", "duplicate"):
        return False
    # The frozen history already enforces the cooldown. Do not overrule a new
    # reservation made after discovery began.
    if run.recovery and stops.revisit(run, status):
        path = targets.ledger_path(run, scouting.identity(entry["target"]["identity"]))
        if path.exists() and time.time() - path.stat().st_mtime >= discovery.TTL:
            return False
    return True


def review(run, chosen, target, step, complete):
    """Hold the identity lock continuously from review through the investigation."""
    frozen = run.select_candidate(target)
    key = scouting.identity(target["identity"])
    ledger = targets.ledger_path(run, key)
    path = run.dir / (step + ".json")
    decision_path = run.dir / ("verdict-" + step + ".json")
    if (
        not path.exists()
        and not decision_path.exists()
        and (run.stages or (run.dir / "selection.json").exists())
    ):
        raise Pause("Missing completed review")
    if decision_path.exists() and not path.exists():
        verdict = discovery.read(decision_path)
        if verdict == dict(identity=key, decision="duplicate", local=True):
            return "duplicate", None
        if (
            verdict == dict(identity=key, decision="uncertain", local=False)
            and (run.dir / f"novelty-{step}.json").is_file()
        ):
            public = run.screen_sources(step, run.lead_specs[target["identity"]])
            if public["decision"] != "review":
                return "uncertain", None
        raise Pause("Missing literature review packet")
    with ExitStack() as reservation:
        try:
            reservation.enter_context(lock(ledger.with_suffix(".lock")))
        except Pause:
            if path.exists():
                raise
            checkpoint(
                decision_path, dict(identity=key, decision="duplicate", local=True)
            )
            return "duplicate", None
        for earlier in targets.reservations(run, key):
            if not path.exists() and reserved(run, earlier):
                checkpoint(
                    decision_path, dict(identity=key, decision="duplicate", local=True)
                )
                return "duplicate", None
        run.search_phase = dict(
            purpose="literature_review",
            candidate=key,
            round=run.discovery["rounds"][-1]["round"],
        )
        try:
            first = run.screen_candidate(step, frozen)
        finally:
            run.search_phase = None
        decision = first["decision"]
        checkpoint(decision_path, dict(identity=key, decision=decision, local=False))
        if run.archived_round and decision == "clear":
            raise Pause("Historical discovery cannot authorize selection")
        if decision != "clear":
            discovery.remember(run, target, decision, chosen["score"])
            return decision, None
        if any(reserved(run, old) for old in targets.reservations(run, key)):
            raise Pause("Target reserved by another investigation")
        run.discovery["rounds"][-1]["reviews"][-1]["decision"] = "clear"
        run.target = target
        run.initial_review = step
        run.selection["selected"] = chosen
        checkpoint(run.dir / "selection.json", run.selection)
        cleared(run, complete, chosen["score"])
        return decision, run.reserved(frozen, ledger, key, first)


def cleared(run, complete=None, score=None):
    """Record the attempted lead only after its initial review clears."""
    run.discovery["cleared"] = True
    if complete is not None:
        run.discovery.update(selected=True, outcome="cleared")
        complete()
    discovery.remember(run, run.target, "attempted", score)


def prepare(run):
    """Freeze calibration before fixed or automatic selection."""
    scout_input = {"request": run.topic}
    if "topic" in run.novelty:
        scout_input["public_search"] = novelty.summary(
            run.novelty["topic"], scout=True, deduplicate=run.coordinated
        )
    profile = run.cfg.profile
    prior = None
    if profile:
        calibration = run.dir / "calibration.json"
        if not calibration.exists():
            if (run.dir / "screen.json").exists():
                raise Pause("Missing original calibration")
            write(calibration, outcomes.calibration(run.store, run.cfg.area))
        prior = discovery.read(calibration)
        scout_input.update(
            profile=profile,
            area=run.cfg.area,
            difficulty_range=profiles.BANDS[profile],
            weights=profiles.WEIGHTS,
            specific_request="topic" in run.novelty,
        )
    return scout_input, prior


def select(run, scout_input, prior):
    """Choose one target and retain the original ranking on replay."""
    profile = run.cfg.profile
    report = (
        discovery.shortlist(run, scout_input)
        if run.staged
        else run.ask("screen", "scout", **scout_input)
    )
    if profile:
        run.selection, target = profiles.choose(
            report, profile, prior, "topic" in run.novelty
        )
        if run.staged:
            discovery.ranked(run, report, target)
        path = run.dir / "selection.json"
        if path.exists() and discovery.read(path) != run.selection:
            raise ValueError("Selection changed. Inspect the original ranking.")
        write(path, run.selection)
        if not target:
            return (
                None,
                profiles.describe(run.selection) + ". " + report["comparison"],
            )
        print(run.name, profiles.describe(run.selection).splitlines()[0], flush=True)
        tier = run.selection["selected"]["band"]
        if tier != profile:
            print(
                f"Specific target retained. Estimated difficulty fits {tier}. Using requested {profile} limits."
            )
    else:
        target = report
        if target["decision"] != "select":
            return None, target["comparison"]
    return target, None


def reroute(frozen, rounds, steer):
    """Rotate toward less tried productive routes using only frozen and completed data."""
    counts = Counter(r["policy"] for r in rounds)
    failures = Counter(r["field"] for r in rounds if not r["eligible"] or r["reviews"])
    policies = frozen["policies"]

    def key(policy):
        rows = [r for r in rounds if r["policy"] == policy]
        # Try alternatives before revisiting a policy. Among equally tried
        # routes prefer close misses to repeated priors or empty batches.
        penalties = sum(
            r.get("distance", 0)
            if r.get("barrier")
            else 10
            if r.get("outcome") == "uncertain"
            else 50
            for r in rows
        )
        return counts[policy], penalties, policies.index(policy)

    policy = min(policies, key=key)
    steer.update(
        strategy=POLICIES[policy],
        productive_fields=[k for k in frozen["fields"] if not failures[k]],
        diversify_from=[k for k, n in failures.most_common(3) if n >= 2],
        obstacles=(
            frozen.get("examples", [])
            + [r["barrier"] for r in rounds if r.get("barrier")]
        )[-2:],
    )
    if frozen.get("difficulty_examples"):
        steer["difficulty_examples"] = frozen["difficulty_examples"]
    if frozen.get("past_scores"):
        steer["deprioritize_unless_new_route"] = frozen["past_scores"]
    if steer["diversify_from"]:
        steer["adjustment"] = (
            steer.get("adjustment", "")
            + " Explore an underrepresented field within the requested area."
        )
    return policy


def collect(run, batch, pending, previous, blocked, current, saved, suffix):
    """Combine one isolated lead with the next batch only after a difficulty miss."""
    leads = batch["candidates"]
    if pending:
        c = pending[0]
        same = [
            a
            for a in leads
            if scouting.identity(a["identity"]) == scouting.identity(c["identity"])
        ]
        if any(
            (a["statement"], a["primary"]) != (c["statement"], c["primary"])
            for a in same
        ):
            blocked[scouting.identity(c["identity"])] = "conflicting_source"
        return dict(
            batch,
            candidates=pending + [a for a in leads if a not in same],
            decision="select",
        ), []
    cfg = run.cfg
    if len(leads) != 1 or cfg.candidates_per_round == 1 or not previous.get("barrier"):
        return batch, []
    c = leads[0]
    if (
        "ratings" in c
        or not c.get("tractability")
        or scouting.no_route(c)
        or scouting.identity(c["identity"]) in blocked
        or discovery.unchanged(run, c)
    ):
        return batch, []
    if saved:
        defer = saved.get("deferred")
    else:
        defer = (
            (cfg.discovery_rounds is None or current["round"] < cfg.discovery_rounds)
            and not (run.dir / ("assess" + suffix + ".json")).exists()
            and not (run.dir / "attempts" / ("assess" + suffix + ".json")).exists()
            and run.budget.authorize("scout")
        )
    if not defer:
        return batch, []
    current["deferred"] = True
    return dict(batch, candidates=[]), leads


def exhausted(rounds):
    """Only terminate after genuine dry rounds. Declining yield changes routing."""
    recent = rounds[-3:]
    return len(recent) == 3 and all(
        r["round"] and not r["fresh"] and not r.get("deferred") for r in recent
    )


def pursue(run, inputs, prior):
    cfg = run.cfg
    info = run.discovery
    info.update(
        scope="discovery",
        rounds=[],
        fresh_rounds=0,
        valid=0,
        eligible=0,
        selected=False,
        cleared=False,
    )
    frozen = snapshot(run, prior)
    run.difficulty_memory = frozen.get("difficulty", {})
    blocked = frozen["blocked"].copy()
    seen = []
    reviews = 0
    stagnant = False
    pending = []
    i = 0 if frozen["pool"] else 1
    while cfg.discovery_rounds is None or i <= cfg.discovery_rounds:
        run.stage = "discovery"
        run.budget.remaining()
        if (cfg.home / (run.budget.name + ".stop")).exists():
            raise Pause("Campaign stopped")
        saved = run.dir / f"round-{i}.json"
        prior_round = discovery.read(saved).get("summary") if saved.exists() else None
        if saved.exists() and not isinstance(prior_round, dict):
            raise Pause("Changed discovery checkpoint: " + saved.name)
        run.archived_round = bool(
            prior_round and prior_round.get("outcome") != "cleared"
        )
        pooled = i == 0
        suffix = "" if i == 1 else "-" + str(i)
        previous = info["rounds"][-1] if info["rounds"] else {}
        policy = (
            "pool" if pooled else frozen["policies"][(i - 1) % len(frozen["policies"])]
        )
        current = dict(round=i, policy=policy, reviews=[], eligible=0, fresh=0)
        if pooled:
            info["rounds"].append(current)
            batch = dict(
                scope="discovery",
                decision="select",
                comparison="Saved candidates with fresh public screening.",
                candidates=frozen["pool"],
            )
        else:
            step = "screen" + suffix
            if (
                not (run.dir / (step + ".json")).exists()
                and not (run.dir / "attempts" / (step + ".json")).exists()
            ):
                # Avoid paying for leads when the remaining slots cannot assess and review one.
                if not run.budget.authorize("scout"):
                    raise BudgetExhausted(
                        "Insufficient discovery capacity for a scout, assessment and review"
                    )
            info["rounds"].append(current)
            info["fresh_rounds"] = i
            avoid = list(dict.fromkeys([*reversed(seen), *frozen["avoid"]]))
            steer = dict(
                round=i,
                strategy=POLICIES[policy],
                previous=previous.get("outcome"),
                previous_scores=previous.get("scores", []),
                productive_fields=frozen["fields"],
                avoid_sources=list(
                    dict.fromkeys(k.split("#")[0][:140] for k in reversed(seen))
                )[:8],
            )
            if (
                previous.get("scores")
                and min(previous["scores"]) > profiles.BANDS[cfg.profile][1]
            ):
                steer["adjustment"] = (
                    "Seek fewer prerequisites, fewer parameters and a shorter remaining gap."
                )
            elif (
                previous.get("scores")
                and max(previous["scores"]) < profiles.BANDS[cfg.profile][0]
            ):
                steer["adjustment"] = (
                    "Seek deeper structural obstacles in the requested band."
                )
            if run.recovery and previous:
                if previous.get("reviews"):
                    steer["adjustment"] = (
                        "Change source family. Prefer current primary statements with explicit unresolved scope."
                    )
                elif previous.get("outcome") == "filtered":
                    steer["adjustment"] = (
                        "Change source and locator. Avoid previous identities and require a concrete attack."
                    )
                elif not previous.get("submitted"):
                    steer["adjustment"] = (
                        "Switch venue and search explicit open questions with verifiable statements."
                    )
            if run.adaptive:
                current["policy"] = policy = reroute(frozen, info["rounds"][:-1], steer)
            run.search_phase = dict(
                purpose="candidate_discovery", round=i, strategy=policy
            )
            batch = run.ask(
                step,
                "scout",
                **inputs,
                width=cfg.candidates_per_round - len(pending),
                routing=steer,
                avoid_ids=[k for k in avoid if len(k) <= 140][:24],
            )
            run.search_phase = None
        submitted = len(batch["candidates"])
        field = (
            batch["candidates"][0].get("field", cfg.area)
            if run.adaptive and submitted
            else cfg.area
        )
        if run.adaptive and not pooled:
            batch, pending = collect(
                run, batch, pending, previous, blocked, current, prior_round, suffix
            )
            if pending:
                seen.append(scouting.identity(pending[0]["identity"]))
        report = discovery.assess_batch(
            run, batch, blocked, suffix=suffix, pooled=pooled
        )
        choices = {c["identity"]: c for c in report["candidates"]}
        stripped = [
            {k: c[k] for k in (*scouting.BASE, *scouting.DETAIL)}
            for c in choices.values()
        ]
        selection, _ = profiles.choose(
            dict(report, candidates=stripped), cfg.profile, prior
        )
        run.selection = selection
        ranking = selection["ranking"]
        eligible = [x for x in ranking if x["eligible"]]
        current.update(
            eligible=len(eligible),
            scores=[x["score"] for x in ranking],
            submitted=submitted,
            fresh=len(choices),
        )
        if run.adaptive and ranking and not eligible:
            nearest = min(
                ranking,
                key=lambda x: min(
                    abs(x["score"] - b) for b in profiles.BANDS[cfg.profile]
                ),
            )
            current["distance"] = min(
                abs(nearest["score"] - b) for b in profiles.BANDS[cfg.profile]
            )
            current["barrier"] = dict(
                score=nearest["score"],
                factor=max(profiles.WEIGHTS, key=nearest["ratings"].get),
                rationale=nearest["rationale"][:180],
            )
        info["eligible"] += len(eligible)
        for c in [*batch["candidates"], *batch.get("exclusions", [])]:
            key = scouting.identity(c["identity"])
            seen.append(key)
            blocked[key] = "previous_round"
        for item in ranking:
            c = choices[item["identity"]]
            reason = "eligible" if item["eligible"] else "out_of_band"
            discovery.remember(run, c, reason, item["score"])
            info["leads"].append(
                dict(
                    identity=c["identity"], reason=reason, score=item["score"], round=i
                )
            )
            if not pooled and not run.archived_round:
                spec = run.lead_specs.get(c["identity"])
                receipt = "lead-" + digest(encode(spec)) + ".json" if spec else None
                candidate_pool.save(
                    run.store,
                    run.name,
                    cfg.area,
                    c,
                    item["score"],
                    discovery.read(run.dir / receipt)["epoch"]
                    if receipt
                    else run.records["assess" + suffix]["epoch"],
                    receipt,
                )
        current["outcome"] = (
            "collecting"
            if pending
            else "no_band_match"
            if ranking
            else "filtered"
            if batch["candidates"]
            else "valid_skip"
        )

        def complete():
            current["outcome"] = "cleared" if info["cleared"] else current["outcome"]
            current["field"] = (
                choices.get(
                    (selection["selected"] or (ranking[0] if ranking else {})).get(
                        "identity"
                    ),
                    {},
                )
                .get("field", field)[:80]
                .casefold()
            )
            checkpoint(
                run.dir / ("round-" + str(i) + ".json"),
                dict(report=report, ranking=ranking, summary=current),
            )
            with run.store.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO strategies VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        run.name,
                        i,
                        cfg.profile,
                        cfg.area,
                        policy,
                        current["field"],
                        current["fresh"],
                        len(eligible),
                        int(info["cleared"]),
                    ),
                )

        for chosen in eligible:
            reviews += 1
            step = "before" if reviews == 1 else "before-" + str(reviews)
            c = choices[chosen["identity"]]
            if c["identity"] not in run.lead_specs:
                run.lead_specs[c["identity"]] = novelty.target_spec(
                    run, c, discovery=True
                )
            target = dict(
                {k: c[k] for k in (*scouting.BASE, "impact", "attack")},
                decision="select",
                comparison=report["comparison"],
            )
            entry = dict(identity=c["identity"], step=step, decision="pending")
            current["reviews"].append(entry)
            info["pool_selection"] = pooled
            decision, status = review(run, chosen, target, step, complete)
            if status is not None:
                return status
            entry["decision"] = decision
            info["leads"].append(dict(identity=c["identity"], reason=decision, round=i))
            current["outcome"] = decision
        selection["selected"] = None
        complete()
        run.archived_round = False
        stagnant = exhausted(info["rounds"])
        if stagnant:
            break
        i += 1
    info.update(
        outcome="discovery_exhausted",
        stop_reason="stagnation" if stagnant else "round_limit",
    )
    checkpoint(run.dir / "selection.json", run.selection)
    run.stage = "discovery"
    return run.finish(
        "discovery_exhausted",
        "No target cleared initial review. Stop reason "
        + info["stop_reason"]
        + ". See discovery.json.",
    )
