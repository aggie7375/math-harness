"""Extend a single live proof search while retaining all prior charges and evidence."""

import json
import time

from math_harness import literature, persistence, prooftrace, sources
from math_harness.config import Config, new_budget, valid_name
from math_harness.director import Run
from math_harness.runtime import Pause, digest, encode, lock, stamp, write


def read(path):
    return json.loads(path.read_text())


def verify_history(folder, status, attempts, *, renew=False):
    """Check the original packets before archiving or admitting any new work."""
    review = valid_name(status.get("initial_review", "before"))
    required = {review}
    if not status.get("pool_selection"):
        required.add("screen")
    evidence = status["evidence"]
    if not required.issubset(evidence):
        raise ValueError("Continuation needs the original scout and literature review")
    if "referee-0" in evidence:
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
            if (
                "public_search" not in data
                or literature.replay(folder, step, packet, data)["decision"] != "clear"
            ):
                raise Pause("Literature review did not clear the target")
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
            if bool(last.get("renew_target")) != args.renew_clearance:
                raise Pause("Resume with the original clearance renewal setting")
            if verify_history(
                folder, status, last["start"], renew=args.renew_clearance
            ) != last.get("renew_target"):
                raise Pause("Changed renewal target")
            if increased:
                last["cost_cap"] = cfg.cost_cap
        else:
            if args.search <= (last["search"] if last else cfg.search):
                raise ValueError("Increase the cumulative --search limit")
            if (
                status["status"] != "partial"
                or (last and status.get("continuation") != last["search"])
                or (folder / "pause.json").exists()
            ):
                raise ValueError(
                    "Extend a completed partial search. Resume paused work with its existing limits."
                )
            if cap < usage["call_limit"] or (
                usage["token_allowance"] is not None
                and tokens < usage["token_allowance"]
            ):
                raise ValueError("Continuation cannot reduce campaign limits")
            tree = read(folder / "tree.json")
            if args.search <= tree["attempts"]:
                raise ValueError("Increase --search beyond all consumed attempts")
            frozen = verify_history(
                folder, status, tree["attempts"], renew=args.renew_clearance
            )
            if frozen:
                limits["renew_target"] = frozen
            if not any(
                not n["parent"] and n["status"] in ("partial", "pruned")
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
            if budget.slots() < 1:
                raise Pause(
                    "Raise cumulative --cap or --tokens to reserve review capacity"
                )
            saved.mkdir(parents=True, exist_ok=True)
            for filename in (
                "tree.json",
                "usage.json",
                "status.json",
                "dossier.md",
                "costs.md",
                "messages.json",
            ):
                write(saved / filename, (folder / filename).read_text())
            for filename in ("proofs.json", "performance.md"):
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
