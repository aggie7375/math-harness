"""Live strategy selection from recorded ratings."""

from math_harness import lab, structures
from math_harness.common import digest, encode
from math_harness.roles import STRATEGIES


def policy(store, area, count):
    with store.db() as db:
        rows = db.execute(
            "SELECT task,policy,score,expense FROM ratings WHERE area=?", (area,)
        ).fetchall()
    return order(rows, count)


def order(rows, count):
    baseline = [(k, "forward") for k in STRATEGIES]
    groups = {}
    for task, route, score, expense in rows:
        groups.setdefault(route, {})[task] = (score, expense)
    if len(groups) < 2:
        return baseline[:count]
    shared = set.intersection(*(set(items) for items in groups.values()))
    if len(shared) < 3:
        return baseline[:count]

    def rank(entry):
        name, items = entry
        return (
            -sum(items[k][0] for k in shared),
            sum(items[k][1] for k in shared),
            name,
        )

    result = []
    for route, _ in sorted(groups.items(), key=rank):
        strat, variant = route.split("/")
        if strat not in [s for s, v in result]:
            result.append((strat, variant))
    return (result + [x for x in baseline if x[0] not in [s for s, v in result]])[
        :count
    ]


def check_blind(run, routes):
    """Check both proposed and restored routes before any blind work."""
    primary = run.route("worker", routes[0][0])
    blind = run.route("worker", "blind")
    if all(primary.get(k) == blind.get(k) for k in ("model", "command")):
        raise ValueError("Blind route must have a different model or executable")


def build_plan(run, frozen):
    cfg = run.cfg
    routes = policy(run.store, cfg.area, cfg.strategies)
    memory = run.store.recall(frozen["statement"], run.name)
    tools = lab.available()
    plan = dict(
        routes=routes,
        memory=memory,
        tools=tools,
        recipe_policy=run.policies["recipe_policy"],
    )
    if cfg.lean_modules:
        plan["helper_redesign"] = True
    if run.coordinated:
        plan["search_policy"] = run.policies["search_policy"]
        plan["structure"] = structures.recognize(frozen["statement"], tools)
    if run.versioned:
        plan["focused_context"] = True
        plan["target"] = frozen
        plan["sha256"] = digest(encode(plan))
    return plan
