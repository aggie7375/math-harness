"""Extend a single live proof search while retaining all prior charges and evidence."""

import json
import time

from math_harness import literature, persistence, prooftrace, scouting, sources, stops
from math_harness.config import Config, new_budget, valid_name
from math_harness.director import Run
from math_harness.runtime import Pause, digest, encode, lock, stamp, write


def read(path):
    return json.loads(path.read_text())


def verify_history(folder, status, attempts, *, renew=False, kind="search"):
    """Check the original packets before archiving or admitting any new work."""
    review = valid_name(status.get("initial_review", "before"))
    required = {review}
    if not status.get("pool_selection"):
        required.add("screen")
    evidence = status["evidence"]
    if not required.issubset(evidence):
        raise ValueError("Continuation needs the original scout and literature review")
    if kind == "search" and "referee-0" in evidence:
        raise ValueError("Continuation applies to partial proof searches before review")
    expired = False
    workers = 0
    for step, expected in evidence.items():
        packet = persistence.receipt(folder, step, expected=expected)
        workers += packet["role"] == "worker"
        if step in required and not 0 <= time.time() - packet["epoch"] <= sources.TTL:
            expired = True
        if step == review:
            data = prooftrace.inputs(folder, step, packet.get("prompt_hash"))
            if "public_search" not in data or literature.replay(
                folder, step, packet, data
            )["decision"] != ("uncertain" if kind == "intake" else "clear"):
                raise Pause("Literature review did not clear the target")
    if kind == "intake":
        if workers:
            raise Pause("Unexpected search history before clearance")
        return data["target"]
    if workers != attempts or not attempts or not (folder / "plan.json").is_file():
        raise ValueError("Incomplete proof history")
    for stage in status["novelty"]:
        receipt = read(folder / ("novelty-" + valid_name(stage) + ".json"))
        if (
            receipt["digest"] != digest(encode(receipt["result"]))
            or receipt["result"]["decision"] != "review"
        ):
            raise ValueError("Invalid novelty evidence")
        if not 0 <= time.time() - receipt["epoch"] <= sources.TTL:
            expired = True
    if kind == "formal":
        draft = read(folder / "draft.json")
        if not any(
            k.startswith("root")
            and prooftrace.inputs(
                folder,
                k,
                persistence.receipt(folder, k, role="integrate", expected=v).get(
                    "prompt_hash"
                ),
            ).get("draft")
            == draft
            for k, v in evidence.items()
        ):
            raise Pause("Formal extension requires the original integrated draft")
    if kind == "refresh":
        packet = persistence.receipt(folder, "refresh", expected=evidence["refresh"])
        inputs = prooftrace.inputs(folder, "refresh", packet.get("prompt_hash"))
        if (
            inputs["target"] != data["target"]
            or literature.replay(folder, "refresh", packet, inputs)["decision"]
            != "uncertain"
        ):
            raise Pause("Expected an uncertain review of this draft")
    if expired and not renew:
        raise Pause(
            "Source audit expired. Use --renew-clearance for a fresh review of the same target."
        )
    if renew:
        # Only a previously bound target may bypass expired discovery during replay.
        plan = read(folder / "plan.json")
        frozen = persistence.check_plan(plan)
        if data["target"] != frozen:
            raise Pause("Renewal target differs from the original review")
        return frozen


def extension_kind(status, args, cfg, folder, stages):
    """Choose one recovery boundary. Existing authorization and checks still apply."""
    state = status["status"]
    if stops.disposition(state) != "recoverable":
        raise ValueError("Extend a completed partial search or recoverable review only")
    if state == "uncertain":
        if args.lean_repairs is not None:
            raise ValueError("Keep the original formal limits during evidence recovery")
        if not args.review_source or not args.renew_clearance or cfg.automatic:
            raise ValueError(
                "A selected fixed target requires --renew-clearance and new --review-source evidence"
            )
        if len(args.review_source) > 5 or any(
            len(url) > 400 or scouting.plain_url(url) != url
            for url in args.review_source
        ):
            raise ValueError("Use up to five plain public source URLs")
        if len({sources.publication(u) for u in args.review_source}) != len(
            args.review_source
        ):
            raise ValueError("Repeated recovery source")
        step = "refresh" if status.get("stage") == "literature_refresh" else "before"
        if step not in status["evidence"] or any(
            s.get("kind") == ("intake" if step == "before" else "refresh")
            for s in stages
        ):
            raise Pause("No independent review available for another evidence recovery")
        packet = persistence.receipt(folder, step, expected=status["evidence"][step])
        old = encode(
            [
                packet["output"],
                prooftrace.inputs(folder, step, packet.get("prompt_hash")),
            ]
        )
        if any(url in old for url in args.review_source):
            raise ValueError("Supply additional evidence, not a repeated URL")
        return "refresh" if step == "refresh" else "intake"
    if args.review_source:
        raise ValueError(
            "Additional sources apply only to uncertain literature reviews"
        )
    if state == "lean_blocked":
        if (
            not cfg.lean
            or args.lean_repairs is None
            or not max(
                [cfg.lean_repairs]
                + [s["lean_repairs"] for s in stages if "lean_repairs" in s]
            )
            < args.lean_repairs
            <= 5
        ):
            raise ValueError("Raise the cumulative --lean-repairs allowance up to five")
        if not cfg.lean_modules:
            attempt = next(
                (
                    k
                    for k in reversed(status["evidence"])
                    if k.startswith("lean-") and k[5:].isdecimal()
                ),
                None,
            )
            if not attempt or not (folder / f"lean-error-{attempt[5:]}.txt").exists():
                raise Pause("No failed elaboration to repair")
        elif not status.get("formal_retry"):
            raise Pause("No pending Lean specification or helper repair")
        return "formal"
    if args.lean_repairs is not None:
        raise ValueError("Only an incomplete formalization can extend --lean-repairs")
    if state in ("blocked", "partial", "stalled") and "referee-0" in status["evidence"]:
        return "rejected"
    if state != "partial":
        raise ValueError(
            "Extend a completed partial search. Resume interruptions with their original command."
        )
    return "search"


def extend(args):
    name = valid_name(args.continue_name)
    home = args.root / "live"
    folder = home / name
    if not (home / "research.sqlite").is_file() or not folder.is_dir():
        raise ValueError("Missing investigation or campaign ledger")
    if args.search is None:
        raise ValueError("Set --search to the new cumulative attempt limit")
    with lock(home / (name + ".campaign.lock")):
        original = read(folder / "run.json")
        persistence.load(folder, original)
        if original.pop("capabilities", None) is not None:
            persistence.verify_checkpoint(folder)
        if original.get("synthetic"):
            raise ValueError("Cannot continue a simulation as live research")
        if original.get("until_solved"):
            raise ValueError("Resume with the original --until-solved command")
        manifest = read(home / (name + ".campaign.json"))
        topic = original.pop("topic")
        if (
            original.pop("campaign") != name
            or original.pop("suite") != digest(encode(None))
            or manifest != dict(topics=[topic], cycles=1, continuous=False)
            or original["demo"]
        ):
            raise ValueError("Select a single live investigation")
        if args.model and args.model != original["model"]:
            raise ValueError("Use the original model")
        # Saved metadata cannot authorize an external executable or project.
        if (
            original["routes"] != (read(args.routes) if args.routes else {})
            or original["project"] != args.project
        ):
            raise ValueError(
                "Supply the original --routes and --project when applicable"
            )
        history = folder / "continuations.json"
        stages = read(history) if history.exists() else []
        last = stages[-1] if stages else None
        resuming = bool(last and args.search == last["search"])
        usage = read(folder / "usage.json")
        cap = (
            args.cap
            if args.cap is not None
            else (last["cap"] if last else usage["call_limit"])
        )
        tokens = (
            args.tokens
            if args.tokens is not None
            else (last["tokens"] if last else usage["token_allowance"])
        )
        if original.get("automatic") and args.cap is not None:
            if args.cap < (original.get("campaign_cap") or 0):
                raise ValueError("Keep or raise the combined campaign cap")
            original["campaign_cap"] = args.cap
            cap = max(usage["call_limit"], args.cap - usage["discovery_calls"])
        cfg = Config(
            **original,
            root=args.root,
            cap=cap,
            tokens=tokens,
            usage_cap=args.usage_cap,
            measure_usage=args.measure_usage,
            cost_cap=args.cost_cap
            if args.cost_cap is not None
            else (
                last.get("cost_cap")
                if resuming
                else usage.get("cost_guard", {}).get("limit_nano")
            ),
            lean_bin=args.lean_bin,
        )
        if not 1 <= args.search <= 100:
            raise ValueError("Invalid --search limit")
        if (
            usage.get("five_hour") or (home / (name + ".window.json")).exists()
        ) and cfg.usage_cap is None:
            raise ValueError("Specify --usage-cap for a metered continuation")
        saved = folder / "continuations" / str(args.search)
        window = saved / "window.json"
        limits = dict(
            search=args.search, cap=cap, tokens=tokens, usage_cap=cfg.usage_cap
        )
        if cfg.automatic:
            limits["campaign_cap"] = cfg.campaign_cap
        if cfg.cost_cap is not None:
            limits["cost_cap"] = cfg.cost_cap
        status = read(folder / "status.json")
        if resuming:
            increased = cfg.cost_cap is not None and cfg.cost_cap > last.get(
                "cost_cap", 0
            )
            if any(last.get(k) != v for k, v in limits.items() if k != "cost_cap") or (
                cfg.cost_cap != last.get("cost_cap") and not increased
            ):
                raise ValueError("Resume with the same continuation limits")
            if status.get("continuation") == args.search:
                persistence.verify(folder, status["evidence"])
                print("Already completed", status["status"], folder / "dossier.md")
                return
            if (
                last.get("sources", []) != args.review_source
                or last.get("lean_repairs") != args.lean_repairs
            ):
                raise Pause("Resume with the saved evidence and repair limits")
            if bool(last.get("renew_target")) != args.renew_clearance:
                raise Pause("Resume with the original clearance renewal setting")
            if verify_history(
                folder,
                status,
                last["start"],
                renew=args.renew_clearance,
                kind=last.get("kind", "search"),
            ) != last.get("renew_target"):
                raise Pause("Changed renewal target")
            if increased:
                last["cost_cap"] = cfg.cost_cap
        else:
            if args.search <= (last["search"] if last else cfg.search):
                raise ValueError("Increase the cumulative --search limit")
            if (last and status.get("continuation") != last["search"]) or (
                folder / "pause.json"
            ).exists():
                raise ValueError(
                    "Extend a completed partial search. Resume paused work with its existing limits."
                )
            if cap < usage["call_limit"] or (
                usage["token_allowance"] is not None
                and tokens < usage["token_allowance"]
            ):
                raise ValueError("Continuation cannot reduce campaign limits")
            kind = extension_kind(status, args, cfg, folder, stages)
            limits["kind"] = kind
            if args.review_source:
                limits["sources"] = args.review_source
            if args.lean_repairs is not None:
                limits["lean_repairs"] = args.lean_repairs
            tree = (
                read(folder / "tree.json")
                if kind != "intake"
                else dict(attempts=0, nodes={})
            )
            if args.search <= tree["attempts"]:
                raise ValueError("Increase --search beyond all consumed attempts")
            frozen = verify_history(
                folder, status, tree["attempts"], renew=args.renew_clearance, kind=kind
            )
            if frozen:
                limits["renew_target"] = frozen
            if kind == "intake" and (folder / "plan.json").exists():
                raise Pause("Unexpected proof plan before clearance")
            if kind in ("search", "rejected") and not any(
                not n["parent"]
                and n["status"] in ("partial", "pruned")
                and not n["id"].startswith("blind")
                and not (n["history"] and n["history"][-1].get("flags"))
                for n in tree["nodes"].values()
            ):
                raise Pause("No resumable branch remains")
            if saved.exists() and window.exists():
                raise ValueError("Existing meter without a matching continuation")
            stages.append(
                dict(
                    **limits,
                    start=tree["attempts"],
                    coordinated=bool(cfg.profile),
                    start_calls=usage["calls"],
                    start_charged=usage["tokens_charged"],
                    utc=stamp(),
                )
            )
        if args.plan:
            print(
                json.dumps(
                    dict(
                        **stages[-1],
                        model=cfg.model,
                        cost_cap_usd=cfg.cost_cap / 1_000_000_000
                        if cfg.cost_cap
                        else None,
                        remaining_calls=min(
                            cap - usage.get("investigation_calls", usage["calls"]),
                            cfg.campaign_cap - usage["calls"]
                            if cfg.campaign_cap
                            else cap,
                        ),
                        remaining_tokens=None
                        if tokens is None
                        else tokens - usage["tokens_charged"],
                        resuming=resuming,
                    ),
                    indent=2,
                )
            )
            return
        if (home / (name + ".stop")).exists():
            raise Pause("Campaign stopped")
        budget = new_budget(cfg, name, window_path=window)
        report = budget.store.report(name)
        if resuming:
            if (
                report["calls"] < last["start_calls"]
                or report["tokens_charged"] < last["start_charged"]
            ):
                raise ValueError("Incomplete campaign ledger")
            if (
                cfg.usage_cap
                and report["calls"] > last["start_calls"]
                and not budget.window.data.get("samples")
            ):
                raise ValueError("Missing continuation meter history")
        else:
            if (
                report["calls"] != usage["calls"]
                or report["tokens_charged"] != usage["tokens_charged"]
            ):
                raise ValueError("Ledger and checkpoint disagree")
            reserve_role = {"formal": "formal", "refresh": "priority"}.get(
                kind, "worker"
            )
            if budget.slots(reserve_role, "refresh" if kind == "refresh" else "") < 1:
                raise Pause(
                    "Raise cumulative --cap or --tokens to reserve review capacity"
                )
            saved.mkdir(parents=True, exist_ok=True)
            for filename in (
                "run.json",
                "usage.json",
                "status.json",
                "dossier.md",
                "costs.md",
                "messages.json",
            ):
                write(saved / filename, (folder / filename).read_text())
            for filename in (
                "tree.json",
                "proofs.json",
                "performance.md",
                "register.json",
                "obligations.json",
                "draft.json",
                "progress.json",
            ):
                if (folder / filename).is_file():
                    write(saved / filename, (folder / filename).read_text())
        write(history, stages)
        run = Run(cfg, name, topic, budget, stages=stages)
        outcome = run.run()
        write(
            home / (name + ".summary.json"),
            [dict(job=name, identity=run.target["identity"], status=outcome)],
        )
        print(name, outcome, folder / "dossier.md")
