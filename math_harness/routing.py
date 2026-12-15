"""Live strategy selection from recorded ratings."""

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
