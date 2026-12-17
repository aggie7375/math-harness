"""Bounded mathematical research with resumable, credit-aware subagents."""

import argparse
import json
import subprocess
import time
from pathlib import Path

from math_harness import budget as admission
from math_harness import (
    costs,
    discovery,
    fixture,
    knowledge,
    lab,
    novelty,
    outcomes,
    persistence,
    profiles,
)
from math_harness.config import Config, new_budget, valid_name
from math_harness.director import Run
from math_harness.runtime import Pause, Store, encode, lock, write
from replay import rescreen


def shortlist(index):
    pool, _ = rescreen()
    return {
        "task": "Select at most one question from this historical slice. Verify current status first.",
        "rows": pool[index::13],
    }


def campaign(
    cfg, name, topics, cycles=1, continuous=False, wait=10, suite=None, provider=None
):
    budget = new_budget(cfg, name)
    manifest = cfg.home / (name + ".campaign.json")
    unique = list({encode(v): v for v in topics}.values())
    if not unique:
        raise ValueError("Empty queue")
    data = dict(topics=unique, cycles=cycles, continuous=continuous)
    statuses = []
    with lock(cfg.home / (name + ".campaign.lock")):
        if manifest.exists() and json.loads(manifest.read_text()) != data:
            raise ValueError("Campaign queue changed. Use a new campaign name.")
        write(manifest, data)
        index = 0
        while continuous or index < len(unique) * cycles:
            budget.remaining()
            if (cfg.home / (name + ".stop")).exists():
                break
            job = name if index == 0 else name + "-" + str(index + 1)
            topic = unique[index % len(unique)]
            if index >= len(unique):
                topic = {
                    "request": topic,
                    "avoid": statuses[-16:],
                    "task": "Select a distinct unresolved question only.",
                }
            run = Run(cfg, job, topic, budget, provider)
            completed = run.dir / "status.json"
            if completed.exists() and (continuous or len(unique) * cycles > 1):
                # Validate completed jobs' fingerprints before skipping. No old literature is reused for a new job.
                existing = json.loads((run.dir / "run.json").read_text())
                if existing["campaign"] != name:
                    raise ValueError("Job name already used")
                done = json.loads(completed.read_text())
                persistence.verify(run.dir, done["evidence"])
                result = done["status"]
            else:
                result = run.run(suite)
            screen = run.dir / "screen.json"
            selection = run.dir / "selection.json"
            identity = (
                (json.loads(selection.read_text())["selected"] or {}).get(
                    "identity", "skipped"
                )
                if selection.exists()
                else json.loads(screen.read_text())["output"].get(
                    "identity", "unselected"
                )
                if screen.exists()
                else ("benchmark" if suite else "preflight")
            )
            statuses.append(dict(job=job, identity=identity, status=result))
            print(job, result, run.dir / "dossier.md")
            index += 1
            if continuous or index < len(unique) * cycles:
                if not budget.next_target(
                    (cfg.home / (name + "-" + str(index + 1)) / "run.json").exists()
                ):
                    print("Stopping before another target. Review capacity reserved.")
                    break
                if len(statuses) >= 3 and all(
                    s["status"]
                    in (
                        "duplicate",
                        "skipped",
                        "uncertain",
                        "discovery_exhausted",
                        "budget_exhausted",
                        "blocked",
                    )
                    for s in statuses[-3:]
                ):
                    break
                if run.calls:
                    time.sleep(min(wait, budget.remaining()))
        write(cfg.home / (name + ".summary.json"), statuses)
    return statuses


def main():
    p = argparse.ArgumentParser(description=__doc__)
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--demo", action="store_true")
    choice.add_argument("--topic")
    choice.add_argument(
        "--continue",
        dest="continue_name",
        metavar="NAME",
        help="Extend a saved partial investigation with a higher cumulative --search limit",
    )
    choice.add_argument("--slice", type=int, choices=range(13))
    choice.add_argument("--queue", type=Path, help="JSON list of public topics")
    choice.add_argument("--benchmark", type=Path)
    p.add_argument(
        "--verification-file",
        type=Path,
        help="Check the SHA-256 of a formal result receipt",
    )
    choice.add_argument(
        "--register-result",
        type=Path,
        metavar="JSON",
        help="Register public evidence in this research root",
    )
    choice.add_argument(
        "--retire-result", metavar="ID", help="Exclude an entry from future retrieval"
    )
    choice.add_argument(
        "--knowledge", action="store_true", help="Read the local result library"
    )
    choice.add_argument(
        "--evaluate",
        action="store_true",
        help="Replay saved investigations and report independently reviewed outcomes offline",
    )
    choice.add_argument(
        "--novelty-benchmark",
        action="store_true",
        help="Score labeled novelty cases offline",
    )
    choice.add_argument(
        "--retrieval-benchmark",
        action="store_true",
        help="Replay recorded registry responses offline",
    )
    choice.add_argument(
        "--domain-benchmark",
        action="store_true",
        help="Check mathematical routing and bounded exact answers offline",
    )
    p.add_argument("--retrieval-cases", type=Path, help="Custom retrieval fixtures")
    p.add_argument("--novelty-cases", type=Path, help="Custom labeled case list")
    p.add_argument(
        "--baseline", type=Path, help="Previous --evaluate JSON for matched comparisons"
    )
    choice.add_argument("--summary", metavar="NAME", help="Compact offline job summary")
    p.add_argument("--since", type=Path, help="Prior summary or delta JSON")
    p.add_argument("--parent-usage", type=Path, help="Disjoint parent usage JSON")
    p.add_argument(
        "--export", type=Path, help="New local evidence directory outside live/"
    )
    choice.add_argument("--stats", action="store_true")
    choice.add_argument(
        "--report",
        metavar="NAME",
        help="Print saved performance and proof history offline",
    )
    p.add_argument(
        "--review-schedule",
        choices=["serial", "adaptive", "parallel"],
        help="Profiled referee and checker schedule, default serial",
    )
    choice.add_argument(
        "--discovery-history", action="store_true", help="Show local lead outcomes"
    )
    choice.add_argument(
        "--replay-scout", type=Path, help="Validate a scout receipt offline"
    )
    p.add_argument(
        "--exclude-id",
        action="append",
        dest="exclude_ids",
        default=[],
        help="Exclude an additional source identity (repeatable)",
    )
    p.add_argument(
        "--measure-usage",
        action="store_true",
        help="Sample the Codex five-hour window without imposing a cap",
    )
    choice.add_argument(
        "--record",
        metavar="NAME",
        help="Record an independent human assessment for a completed search",
    )
    choice.add_argument(
        "--import-reviews",
        type=Path,
        help="Import an evidence-bound JSON array of independent assessments",
    )
    p.add_argument("--verdict", choices=["verified", "unsuccessful"])
    p.add_argument(
        "--review-issue",
        choices=["correctness", "novelty", "scope", "other"],
        help="Reason for an unsuccessful independent review",
    )
    p.add_argument("--evidence", help="Reference to the independent review")
    p.add_argument(
        "--difficulty", type=int, help="Human assessment of difficulty on a 0-100 scale"
    )
    p.add_argument("--credit", help="Strategy credited by independent review")
    p.add_argument(
        "--cost-cap",
        type=costs.parse_cap,
        metavar="USD",
        help="Optional cumulative estimated API cost guard, including search fees",
    )
    choice.add_argument(
        "--costs",
        metavar="NAME",
        help="Show saved campaign or investigation costs by worker without launching models",
    )
    choice.add_argument(
        "--audit-proof",
        type=Path,
        help="Check a completed profiled job directory offline",
    )
    choice.add_argument("--tools", action="store_true")
    p.add_argument(
        "--plan",
        action="store_true",
        help="Show maximum role calls and limits without running agents",
    )
    p.add_argument(
        "--preflight",
        action="store_true",
        help="Search public sources for --topic without launching a model",
    )
    p.add_argument("--live", action="store_true", help="Allow metered model calls")
    p.add_argument("--name", default="example")
    p.add_argument("--root", type=Path, default=Path("runs"))
    p.add_argument("--area", default="general")
    p.add_argument("--routes", type=Path)
    p.add_argument("--model")
    p.add_argument(
        "--usage-cap",
        type=int,
        help="Maximum additional five-hour Codex usage in percentage points (2-100)",
    )
    p.add_argument(
        "--raw-tokens",
        action="store_true",
        help="Count all tokens equally instead of applying known model rates",
    )
    p.add_argument("--blind", action="store_true")
    p.add_argument("--full-venues", action="store_true")
    p.add_argument("--lean", action="store_true")
    p.add_argument(
        "--lean-modules",
        action="store_true",
        help="Require a modular Lean proof and independent specification review",
    )
    p.add_argument(
        "--lean-use",
        action="append",
        default=[],
        metavar="JOB",
        help="Rebuild a prior verified job as a Lean dependency",
    )
    p.add_argument("--lean-bin")
    p.add_argument("--project", help="Trusted prebuilt Mathlib project")
    p.add_argument(
        "--profile",
        choices=list(profiles.LIMITS),
        help="Target difficulty and search structure (default economy)",
    )
    p.add_argument(
        "--continuous",
        action="store_true",
        help="Repeat until stop, stagnation or campaign budget",
    )
    p.add_argument(
        "--until-solved",
        action="store_true",
        help="Keep one cleared target and adapt proof search until review, stagnation or a guard. No default investigation or wall limit.",
    )
    p.add_argument(
        "--until-selected",
        action="store_true",
        help="Remove the automatic round limit. Launch, time, spending and stagnation guards still apply.",
    )
    p.add_argument(
        "--discovery-rounds", type=int, help="Maximum fresh automatic discovery rounds"
    )
    p.add_argument(
        "--candidates-per-round",
        type=int,
        help="Automatic shortlist width within the profile maximum",
    )
    p.add_argument(
        "--discovery-cap",
        type=int,
        help="Discovery launches, including initial reviews and repair",
    )
    p.add_argument(
        "--investigation-cap",
        type=int,
        help="Automatic investigation launches after clearance",
    )
    choice.add_argument(
        "--candidate-pool",
        action="store_true",
        help="Inspect saved research candidates without launching workers",
    )
    p.add_argument("--cycles", type=int, default=1)
    p.add_argument("--wait", type=int, default=10)
    for key in (
        "workers",
        "depth",
        "search",
        "adaptive_extra",
        "strategies",
        "repairs",
        "experiments",
        "lean_repairs",
        "cap",
        "reserve",
        "tokens",
        "timeout",
        "seconds",
        "context",
    ):
        p.add_argument("--" + key.replace("_", "-"), type=int)
    p.add_argument(
        "--new-usage-window",
        action="store_true",
        help="Authorize one new five-hour window after the previous one expired, retaining the same cap on a paused --until-solved job.",
    )
    p.add_argument(
        "--renew-clearance",
        action="store_true",
        help="Authorize a fresh literature review for an expired bounded continuation, within the same caps.",
    )
    p.add_argument(
        "--review-source",
        action="append",
        default=[],
        help="Additional public URL for an uncertain literature continuation. Repeat for separate sources.",
    )
    args = p.parse_args()
    if args.review_source and not args.continue_name:
        p.error("--review-source requires --continue")
    if args.renew_clearance and not args.continue_name:
        p.error("--renew-clearance requires --continue")
    if args.lean_use and not args.lean_modules:
        p.error("--lean-use requires --lean-modules")
    if args.lean_modules:
        args.lean = True
        if not (args.live or args.plan or args.demo):
            p.error("--lean-modules requires a plan, investigation or demo")
    if args.baseline and not args.evaluate:
        p.error("--baseline requires --evaluate")
    if args.novelty_cases and not (args.evaluate or args.novelty_benchmark):
        p.error("--novelty-cases requires --evaluate or --novelty-benchmark")
    if args.retrieval_cases and not args.retrieval_benchmark:
        p.error("--retrieval-cases requires --retrieval-benchmark")
    if (
        args.evaluate
        or args.novelty_benchmark
        or args.retrieval_benchmark
        or args.domain_benchmark
    ):
        import sqlite3

        from math_harness import benchmarks, domain_benchmark, evaluation, retrieval

        if (
            args.live
            or args.plan
            or args.preflight
            or args.until_solved
            or args.until_selected
            or args.new_usage_window
            or args.export
            or args.parent_usage
            or args.since
        ):
            p.error("Evaluation is a separate offline command")
        try:
            result = (
                evaluation.evaluate(args.root, args.novelty_cases, args.baseline)
                if args.evaluate
                else domain_benchmark.benchmark()
                if args.domain_benchmark
                else retrieval.benchmark(args.retrieval_cases)
                if args.retrieval_benchmark
                else benchmarks.challenge(args.novelty_cases)
            )
            print(encode(result))
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
            p.error(str(exc))
        return
    if args.summary is not None:
        from math_harness import supervision

        if (
            args.live
            or args.plan
            or args.preflight
            or args.until_solved
            or args.until_selected
            or args.new_usage_window
        ):
            p.error("--summary is offline only")
        try:
            result = supervision.inspect_job(
                args.root / "live" / valid_name(args.summary),
                args.since,
                args.parent_usage,
                args.export,
            )
        except (ValueError, OSError, KeyError, TypeError) as exc:
            p.error(str(exc))
        print(
            json.dumps(
                result, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
        )
        return
    if args.since or args.parent_usage or args.export:
        p.error("--since, --parent-usage and --export require --summary")
    if args.verification_file and not args.register_result:
        p.error("--verification-file requires --register-result")
    if args.register_result or args.retire_result is not None or args.knowledge:
        if (
            args.live
            or args.plan
            or args.preflight
            or args.until_solved
            or args.until_selected
            or args.new_usage_window
        ):
            p.error("Manage results separately from investigations")
        if args.knowledge:
            result = knowledge.read(args.root)
        elif args.register_result:
            result = knowledge.update(
                args.root,
                json.loads(args.register_result.read_text()),
                verification=args.verification_file,
            )
        else:
            result = knowledge.update(args.root, retire=args.retire_result)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.new_usage_window and (not args.until_solved or args.usage_cap is None):
        p.error(
            "Use --new-usage-window with --until-solved and the original --usage-cap"
        )
    if args.until_solved:
        if (
            args.live == args.plan
            or args.demo
            or args.benchmark
            or args.queue
            or args.slice is not None
            or args.continue_name
            or args.continuous
            or args.cycles != 1
            or args.preflight
            or not (args.profile or args.topic)
            or any(
                v is not None
                for v in (
                    args.search,
                    args.adaptive_extra,
                    args.repairs,
                    args.lean_repairs,
                )
            )
        ):
            p.error(
                "Use --until-solved for one --profile or --topic with --live or --plan. Omit fixed search and repair counts. Use --cap or --cost-cap for a guard."
            )
    automatic = bool(
        args.profile
        and not any(
            (
                args.topic,
                args.queue,
                args.slice is not None,
                args.demo,
                args.benchmark,
                args.continue_name,
            )
        )
    )
    controls = args.until_selected or any(
        v is not None
        for v in (
            args.discovery_rounds,
            args.discovery_cap,
            args.candidates_per_round,
            args.investigation_cap,
        )
    )
    if controls and (not automatic or args.cycles != 1 or args.continuous):
        p.error(
            "Use discovery controls with --profile and optional --area for one automatic investigation"
        )
    if args.candidate_pool:
        if args.live or args.preflight or args.plan:
            p.error("Inspect candidates separately from a run")
        from math_harness.candidate_pool import pool_records

        if not (args.root / "live/research.sqlite").is_file():
            p.error("No live research history under this root")
        print(json.dumps(pool_records(Store(args.root / "live")), indent=2))
        return
    if args.audit_proof:
        from replay import audit_proof

        if args.live or args.plan or args.preflight:
            p.error("Audit saved proofs separately from a run")
        print(json.dumps(audit_proof(args.audit_proof), indent=2))
        return
    if args.replay_scout or args.discovery_history:
        if args.live or args.plan or args.preflight:
            p.error("Inspect discovery separately from a run")
        if args.replay_scout:
            print(json.dumps(discovery.replay(args.replay_scout), indent=2))
        else:
            if not (args.root / "live/research.sqlite").is_file():
                p.error("No live research history under this root")
            print(json.dumps(discovery.ledger(Store(args.root / "live")), indent=2))
        return
    if args.import_reviews:
        live = args.root / "live"
        if (
            args.live
            or args.plan
            or args.preflight
            or args.until_selected
            or args.until_solved
            or args.new_usage_window
            or any(
                x is not None
                for x in (
                    args.evidence,
                    args.credit,
                    args.verdict,
                    args.review_issue,
                    args.difficulty,
                )
            )
            or not (live / "research.sqlite").is_file()
        ):
            p.error("Import reviews separately against an existing live history")
        try:
            items = json.loads(args.import_reviews.read_text())
            print(encode(outcomes.ingest(Store(live), items)))
        except (Pause, ValueError, TypeError, KeyError, OSError) as exc:
            p.error(str(exc))
        return
    if args.record:
        if args.live or args.plan or args.preflight:
            p.error("Record a review separately from research")
        print(
            json.dumps(
                outcomes.record(
                    Store(args.root / "live"),
                    valid_name(args.record),
                    args.verdict,
                    args.evidence,
                    args.difficulty,
                    args.credit,
                    args.review_issue,
                ),
                indent=2,
            )
        )
        return
    if any(
        v is not None
        for v in (
            args.verdict,
            args.evidence,
            args.difficulty,
            args.credit,
            args.review_issue,
        )
    ):
        p.error("Use --record NAME for review feedback")
    if args.preflight:
        if not args.topic or args.live or args.plan:
            p.error(
                "--preflight requires --topic and cannot be combined with --live or --plan"
            )
        print(
            json.dumps(
                novelty.scan(novelty.scoped(novelty.plan(args.topic), args.topic)),
                indent=2,
                ensure_ascii=False,
            )
        )
        return
    if args.tools:
        print(json.dumps(lab.available(), indent=2))
        return
    if args.report is not None:
        from math_harness import performance

        try:
            print(performance.generate(args.root / "live" / valid_name(args.report)))
        except (ValueError, OSError, KeyError) as exc:
            p.error(str(exc))
        return
    if args.costs is not None:
        name = valid_name(args.costs)
        folder = args.root / "live"
        campaign_file = folder / (name + ".campaign.json")
        run_file = folder / name / "run.json"
        if not campaign_file.exists() and not run_file.exists():
            p.error("No such campaign or investigation under this root")
        if not (folder / "research.sqlite").is_file():
            p.error("Campaign database unavailable")
        store = Store(folder)
        if campaign_file.exists():
            rows = store.cost_rows(name)
            title = "Campaign " + name
        else:
            parent = json.loads(run_file.read_text()).get("campaign", name)
            rows = [r for r in store.cost_rows(parent) if r["job"] == name]
            title = "Investigation " + name
        print(costs.markdown(rows, title))
        return
    if args.stats:
        from math_harness.learning import analytics

        print(json.dumps(analytics(Store(args.root / "live")), indent=2))
        return
    if (args.demo == args.live and not args.plan) or args.cycles < 1 or args.wait < 0:
        p.error("Use --demo alone or --live with research input and positive limits.")
    if (args.demo or args.benchmark) and (args.continuous or args.cycles != 1):
        p.error("Use one cycle for demo and calibration.")
    if args.continue_name:
        from math_harness.continuation import extend

        if (
            args.live == args.plan
            or args.continuous
            or args.cycles != 1
            or args.profile is not None
            or args.exclude_ids
            or args.name != "example"
            or args.area != "general"
            or args.raw_tokens
            or args.lean
            or args.blind
            or args.full_venues
            or args.review_schedule
            or any(
                getattr(args, k) is not None
                for k in (
                    "workers",
                    "adaptive_extra",
                    "strategies",
                    "depth",
                    "repairs",
                    "experiments",
                    "timeout",
                    "context",
                    "reserve",
                    "seconds",
                )
            )
        ):
            p.error(
                "Use --continue NAME with --live or --plan and the new limits. Research settings are inherited."
            )
        return extend(args)
    if not any(
        (args.topic, args.demo, args.queue, args.benchmark, args.slice is not None)
    ):
        if not args.profile:
            p.error(
                "Supply a topic, queue, slice, benchmark or explicit research profile"
            )
        args.topic = (
            "Open mathematical conjectures"
            if args.area == "general"
            else "Open questions in " + args.area
        )
    args.profile = args.profile or "economy"
    opts = profiles.LIMITS[args.profile].copy()
    if args.until_solved:
        opts.update(
            cap=None,
            fixed_search_settings=[
                k
                for k in ("workers", "strategies", "depth")
                if getattr(args, k) is not None
            ],
        )
    if args.demo:
        opts.update(cap=18)
    routes = json.loads(args.routes.read_text()) if args.routes else {}
    opts.update(
        {
            k: v
            for k, v in vars(args).items()
            if k in Config.__dataclass_fields__ and k != "routes" and v is not None
        }
    )
    if automatic:
        saved = args.root / "live" / valid_name(args.name) / "run.json"
        original = json.loads(saved.read_text()) if saved.exists() else {}
        if not saved.exists() or original.get("automatic"):
            if args.discovery_cap is None and original:
                opts["discovery_cap"] = original["discovery_cap"]
            if args.cap is None and original:
                args.cap = original["campaign_cap"]
            usage = saved.parent / "usage.json"
            if args.investigation_cap is None and original and usage.exists():
                args.investigation_cap = json.loads(usage.read_text())["call_limit"]
            opts.update(
                automatic=True,
                campaign_cap=args.cap,
                cap=args.investigation_cap
                if args.investigation_cap is not None
                else None
                if args.until_solved
                else profiles.LIMITS[args.profile]["cap"],
            )
        elif controls:
            p.error(
                "Use a fresh name for persistent discovery. This investigation used single-pass discovery."
            )
    if args.demo or args.benchmark:
        opts["profile"] = None
    elif args.live:
        # Preserve the prompt contract and original token guard for pre-profile jobs.
        folder = args.root / "live" / valid_name(args.name)
        if (folder / "run.json").exists() and "profile" not in json.loads(
            (folder / "run.json").read_text()
        ):
            opts["profile"] = None
            if args.tokens is None and (folder / "usage.json").exists():
                opts["tokens"] = json.loads((folder / "usage.json").read_text())[
                    "token_allowance"
                ]
    if args.cost_cap and not args.plan and not args.model and not routes:
        from math_harness.meter import default_model

        opts["model"] = default_model()
        if not opts["model"]:
            p.error("Could not identify the model for the cost guard. Specify --model.")
    cfg = Config(**opts, routes=routes)
    if args.plan:
        worst = (
            2
            + (2 if cfg.profile else 0)
            + cfg.search
            + cfg.adaptive_extra
            + 1
            + 2
            + cfg.repairs * 3
            + 2
            + (cfg.formal_calls + cfg.lean_repairs if cfg.lean else 0)
        )
        total = cfg.combined_limit
        if cfg.automatic:
            worst = worst - 4 + cfg.discovery_cap
        print(
            json.dumps(
                dict(
                    profile=cfg.profile,
                    automatic=cfg.automatic,
                    until_selected=cfg.until_selected,
                    until_solved=cfg.until_solved,
                    new_usage_window=cfg.new_usage_window,
                    initial_solver_batch_budget=cfg.search,
                    initial_workers=cfg.workers,
                    review_schedule=cfg.review_schedule,
                    fixed_search_settings=cfg.fixed_search_settings,
                    discovery_rounds=cfg.discovery_rounds,
                    discovery_launches=cfg.discovery_cap,
                    candidates_per_round=cfg.candidates_per_round,
                    investigation_launches=cfg.cap if cfg.automatic else None,
                    combined_launch_limit=total,
                    target_difficulty=profiles.BANDS.get(cfg.profile),
                    strategies=cfg.strategies,
                    solver_launches=None if cfg.until_solved else cfg.search,
                    adaptive_extra=cfg.adaptive_extra,
                    max_solver_launches=None
                    if cfg.until_solved
                    else cfg.search + cfg.adaptive_extra,
                    depth=cfg.depth,
                    **(
                        dict(
                            formal_calls=cfg.formal_calls,
                            lean_use=cfg.lean_use,
                            lean_repairs=None if cfg.until_solved else cfg.lean_repairs,
                        )
                        if cfg.lean_modules
                        else {}
                    ),
                    review_reserve_usd=cfg.review_usd(),
                    draft_repairs=None if cfg.until_solved else cfg.repairs,
                    cost_cap_usd=cfg.cost_cap / costs.NANO if cfg.cost_cap else None,
                    max_calls_per_target=total
                    if cfg.until_solved
                    else min(worst, total)
                    if cfg.automatic
                    else worst,
                    campaign_call_limit=total,
                    max_simultaneous_calls=4
                    if cfg.until_solved and "workers" not in cfg.fixed_search_settings
                    else cfg.workers,
                    token_allowance=cfg.tokens,
                    controls=admission.controls(cfg),
                    usage_cap_points=cfg.usage_cap,
                    measure_usage=bool(cfg.usage_cap or cfg.measure_usage),
                    exclude_ids=cfg.exclude_ids,
                    discovery_extra_roles=["assessor", "discovery_repair"]
                    if cfg.profile
                    else [],
                    accounting="raw"
                    if cfg.raw_tokens
                    else "standard rates where known",
                    reservation_floor=cfg.reserve,
                    wall_seconds=cfg.seconds,
                    warning="Open-ended proof search. Costs can accumulate until review, stagnation, a guard or manual stop. Discovery limits still apply."
                    if cfg.until_solved
                    else "Some paths pause before completion."
                    if total < worst
                    else "Wall time and any optional spending guards still apply.",
                ),
                indent=2,
            )
        )
        return
    if args.blind and not args.demo:

        def endpoint(k):
            r = {
                **routes.get("default", {}),
                **routes.get("worker", {}),
                **routes.get(k, {}),
            }
            return (r.get("model", args.model), r.get("command"))

        if endpoint("blind") == endpoint("direct"):
            p.error("Configure a different model or adapter for the blind route.")
    suite = json.loads(args.benchmark.read_text()) if args.benchmark else None
    if args.queue:
        topics = json.loads(args.queue.read_text())
        if type(topics) is not list or not all(
            type(v) is str and v.strip() for v in topics
        ):
            p.error("Supply a JSON list of topic strings.")
    elif args.benchmark:
        if not suite:
            p.error("Empty benchmark")
        topics = ["held-out calibration"]
    else:
        topics = [
            fixture.TOPIC
            if args.demo
            else (shortlist(args.slice) if args.slice is not None else args.topic)
        ]
    campaign(cfg, args.name, topics, args.cycles, args.continuous, args.wait, suite)


if __name__ == "__main__":
    try:
        main()
    except (Pause, ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
        raise SystemExit(str(exc))
