"""Deterministic strategy ordering, dependency readiness and batch admission."""

import json

from math_harness import deductions, planning, progress
from math_harness.roles import STRATEGIES
from math_harness.runtime import BudgetExhausted, Pause, write


def routes(tree, routes):
    planner = tree.planner
    if not planner:
        return routes
    routes = list(routes)
    if tree.r.cfg.blind or len(routes) < 2:
        return routes
    if planner.falsifiable and not planner.strong:
        preferred = ["counter", "experiment"]
    elif planner.strong:
        preferred = ["direct", "counter"]
    elif len(planner.gaps) == 1:
        preferred = [planning.specialist(next(iter(planner.gaps.values())))]
    else:
        preferred = []
    if preferred:
        # Keep calibrated variants and do not add a strategy outside the plan.
        for slot, method in enumerate(preferred):
            for i, (name, _) in enumerate(routes):
                if name == method:
                    routes[i], routes[slot] = routes[slot], routes[i]
                    break
    planner.guided = next(
        (
            "branch" + str(i)
            for i, (name, _) in enumerate(routes)
            if name in ("direct", "algebra")
        ),
        "branch0",
    )
    return routes


def rotate(t, i, count):
    """Carry unfinished dependencies and vary strategies after exhausted attempts."""
    carry = []
    for key in t.current:
        n = t.nodes[key]
        if n["status"] in ("ready", "waiting") and (
            n["status"] == "waiting"
            or not n["history"]
            or n["history"][-1].get("score")
            or n["history"][-1]["decision"] in ("experiment", "delegate")
        ):
            carry.append(key)
        elif n["status"] == "ready":
            t.settle(n, "partial", "strategy rotation")
    methods = list(STRATEGIES)
    assigned = {t.nodes[key]["strategy"] for key in carry}
    order = methods[(2 * i) % len(methods) :] + methods[: (2 * i) % len(methods)]
    order.sort(key=lambda m: sum(t.nodes[k]["strategy"] == m for k in t.roots))
    for method in order:
        if len(carry) >= count:
            break
        if method in assigned:
            continue
        key = "branch" + str(len(t.roots))
        t.add(
            key,
            t.target["statement"],
            method,
            "reverse" if i % 2 else "forward",
        )
        carry.append(key)
    t.current = carry


def refresh(tree):
    # Propagate failed prerequisites and schedule parents after all child tasks terminate.
    while True:
        changed = False
        for n in reversed(list(tree.nodes.values())):
            if n["status"] not in ("ready", "waiting"):
                continue
            deps = [tree.nodes[k]["status"] for k in n["needs"]]
            if any(s in ("stalled", "partial", "pruned") for s in deps):
                tree.settle(n, "pruned", "failed prerequisite")
                changed = True
            elif n["status"] == "waiting" and all(
                tree.nodes[k]["status"] not in ("ready", "waiting")
                for k in n["children"]
            ):
                n["status"] = "ready"
                changed = True
        if not changed:
            return


def factors(tree, n):
    """Signed contributions to the priority of one eligible branch."""
    history = n["history"]
    if n["parent"] is None and not history:
        return {"opening": 20 if tree.r.cfg.blind and n["id"] == "blind" else 10}
    solved = sum(tree.nodes[k]["status"] == "candidate" for k in n["children"])
    last = history[-1] if history else {}
    planner = tree.planner
    automatic = n.get("automatic_lemma") and not history
    detail = {}
    if planner and not n["id"].startswith("blind"):
        info = planner.steps.get(last.get("step"), {})
        if solved:
            detail["parent_return"] = 12
        elif automatic:
            detail["automatic_lemma"] = 12
        elif info.get("overlap"):
            detail["repeated_reduction"] = -4
        elif (
            info.get("focus")
            and last.get("score")
            and (not tree.current_policy or info["focus"] not in planner.supported())
        ):
            detail["open_obligation"] = 2
    if automatic and "automatic_lemma" not in detail:
        detail["automatic_lemma"] = 5
    if tree.r.recovery:
        if (
            last.get("score")
            and not last.get("duplicate_of")
            and not last.get("overlap")
        ):
            detail["supported_progress"] = 2
        if last.get("advisories"):
            detail["method_uncertainty"] = -1
    tests = len(n["experiments"])
    if tree.current_policy:
        tests = sum(progress.usable(tree.experiments[k]) for k in n["experiments"])
    return dict(
        deduction=2 * last.get("score", 0),
        **detail,
        solved_children=4 * solved,
        experiments=2 * tests,
        difficulty={"easy": 1, "medium": 0, "hard": -1}[n.get("difficulty", "medium")],
        child=int(n["parent"] is not None),
        obstacles=-2 * len(n["obstacles"]),
        attempts=-len(history),
        prerequisites=-0.25 * len(n["needs"]),
        spend=-min(3, sum(h["expense"] for h in history) / tree.r.cfg.reserve),
    )


def lemma(tree, n, a):
    if (
        not n["history"][-1]["score"]
        or n["children"]
        or n["depth"] >= tree.depth
        or tree.limit - tree.total - tree.pending - tree.reserved < 2
        or n["id"].startswith("blind")
    ):
        return None
    task = (planning.lemma if tree.planner else deductions.lemma)(a, n["task"])
    if not task or any(progress.similar(task, m["task"]) for m in tree.nodes.values()):
        return None
    gate = tree.r.dir / ("lemma-plan-" + n["history"][-1]["step"] + ".json")
    if not gate.exists():
        if tree.total < tree.replay_until:
            raise Pause("Missing lemma allocation")
        room = tree.r.budget.slots() >= 2 + tree.reserved
        if room and tree.current_policy:
            routes = ["lemma", tree.worker_route(n)]
            room = tree.r.affordable(routes) == len(routes)
        write(gate, dict(granted=room))
    if not json.loads(gate.read_text())["granted"]:
        return None
    tree.reserved += 2
    return task


def maybe_extra(tree):
    if not tree.active or tree.extension or tree.bonus >= tree.r.cfg.adaptive_extra:
        return False
    eligible = [
        key
        for key in tree.schedule[-1]
        if tree.nodes[key]["status"] == "ready"
        and tree.nodes[key]["history"][-1].get("score", 0) >= 2
    ]
    if not eligible:
        return False
    path = tree.r.dir / f"allocation-{tree.total}.json"
    if not path.exists():
        if tree.total < tree.replay_until:
            raise Pause("Missing historical allocation")
        room = tree.r.budget.slots() > 0
        write(path, dict(granted=room, eligible=eligible))
    saved = json.loads(path.read_text())
    if saved["eligible"] != eligible or not saved["granted"]:
        return False
    tree.eligible = eligible
    tree.limit += 1
    tree.bonus += 1
    tree.per_node += 1
    return True


def after_batch(tree, batch):
    if tree.r.cfg.profile:
        shared = progress.shared_roots(tree)
        for n in shared:
            if n["status"] == "ready":
                tree.settle(n, "partial", "shared obstacle")
        if (
            tree.r.recovery
            and not tree.campaign
            and shared
            and tree.total < tree.limit
            and not any(
                n["status"] in ("ready", "waiting", "candidate")
                for n in tree.nodes.values()
            )
        ):
            candidates = [
                n
                for n in shared
                if n.get("reason") == "shared obstacle"
                and not n["id"].startswith("blind")
            ]
            # Identical reports do not justify buying the same analysis again.
            observations = {
                tuple(
                    tree.r.records[n["history"][-1]["step"]]["output"].get(k)
                    for k in ("proof", "method_check", "reduction", "checks")
                )
                for n in candidates
            }
            if len(observations) > 1 and not any(n.get("shared_probe") for n in shared):
                n = max(candidates, key=tree.priority)
                n["shared_probe"] = True
                n.pop("reason")
                n.update(
                    status="ready",
                    redirect=dict(
                        reason="shared obstacle",
                        action="Isolate the shared obstruction as a precise necessary lemma. Test its weakest hypothesis or construct a counterexample.",
                        obstacle=n["history"][-1]["obstacle"],
                    ),
                )
    if tree.current_policy:
        for n in batch:
            progress.summarize(tree, n)
    refresh(tree)


def admission(tree, nodes, slots):
    """Leave a return slot and route hold for each admitted automatic child."""
    if not tree.current_policy:
        if tree.planner:
            merges = {n["parent"] for n in nodes if n.get("automatic_lemma")}
            nodes = nodes[: max(1, min(slots, tree.limit - tree.total) - len(merges))]
        nodes = nodes[: min(len(nodes), slots)]
        return tree.r.affordable([tree.worker_route(n) for n in nodes])
    slots = min(slots, tree.limit - tree.total)
    for count in range(len(nodes), 0, -1):
        prefix = nodes[:count]
        parents = list(
            dict.fromkeys(n["parent"] for n in prefix if n.get("automatic_lemma"))
        )
        if count + len(parents) > slots:
            continue
        routes = [tree.worker_route(n) for n in prefix] + [
            tree.worker_route(tree.nodes[k]) for k in parents
        ]
        if tree.r.affordable(routes) == len(routes):
            return count
    return 0


def batch(tree):
    """Honor prior batch boundaries before admitting work against today's limits."""
    refresh(tree)
    ready = [
        n
        for n in tree.nodes.values()
        if n["status"] == "ready"
        and (tree.eligible is None or n["id"] in tree.eligible)
        and all(tree.nodes[k]["status"] == "candidate" for k in n["needs"])
    ]
    if not ready:
        if tree.total < tree.replay_until:
            raise Pause("Incomplete search replay")
        return []
    scores = {n["id"]: factors(tree, n) for n in ready}
    ready.sort(key=lambda n: -sum(scores[n["id"]].values()))
    # Explore remaining independent approaches while no complete proof is available.
    batch = ready[: min(tree.width, tree.limit - tree.total)]
    if tree.planner and tree.planner.strong and not tree.total:
        batch = batch[:2]
    # Persist batch membership so a restart never changes context or dispatches siblings twice.
    checkpoint = tree.r.dir / ("batch-" + str(tree.total) + ".json")
    replay = checkpoint.exists()
    if replay:
        saved = json.loads(checkpoint.read_text())
        if (
            not saved
            or len(saved) > len(batch)
            or len(set(saved)) != len(saved)
            or not set(saved) <= {n["id"] for n in ready}
        ):
            raise Pause("Invalid batch membership")
        batch = [tree.nodes[k] for k in saved]
    else:
        if tree.total < tree.replay_until:
            raise Pause("Missing historical batch")
        spare = tree.r.budget.slots()
        if spare < 1:
            raise BudgetExhausted(
                "Reserve capacity for a draft and its mandatory review steps"
            )
        width = admission(tree, batch, spare)
        if (
            not width
            and tree.r.recovery
            and not any(n["id"] == "blind" and not n["history"] for n in batch)
        ):
            # Choose another configured branch, never substitute a model or route.
            for alternative in ready[1:]:
                if admission(tree, [alternative], spare):
                    batch = [alternative]
                    width = 1
                    break
        if not width:
            if (
                tree.current_policy
                and batch[0].get("automatic_lemma")
                and min(spare, tree.limit - tree.total) < 2
            ):
                raise BudgetExhausted(
                    "Preserve a return attempt for the parent of a lemma"
                )
            raise BudgetExhausted(
                "Cost cap reached while preserving mandatory review capacity"
            )
        batch = batch[:width]
        write(checkpoint, [n["id"] for n in batch])
    if tree.campaign or (tree.current_policy and replay):
        # Renew before dispatch and recheck review headroom, even on a
        # partially completed batch whose original reservation has expired.
        missing = [
            n
            for n in batch
            if not (
                tree.r.dir / (n["id"] + "-" + str(len(n["history"]) + 1) + ".json")
            ).exists()
        ]
        if missing:
            if tree.campaign:
                tree.campaign.fresh()
            free = tree.r.budget.slots()
            if free < len(missing) or (
                tree.current_policy and admission(tree, missing, free) < len(missing)
            ):
                raise BudgetExhausted(
                    "Preserve room for the remaining batch and review"
                )
    tree.schedule.append([n["id"] for n in batch])
    for n in batch:
        n["priority"] = sum(scores[n["id"]].values())
    if tree.current_policy:
        tree.allocations.append(
            dict(
                start=tree.total,
                remaining=tree.limit - tree.total,
                width=tree.width,
                review_reserve=tree.r.budget.review_reserve,
                eligible=scores,
                selected=tree.schedule[-1],
            )
        )
    return batch
