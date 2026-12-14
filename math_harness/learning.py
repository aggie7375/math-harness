"""Conservative offline selection of strategies using labeled hold-outs, never self-grading."""

import json

from math_harness import candidate_pool, discovery, outcomes
from math_harness import costs as pricing
from math_harness.roles import STRATEGIES, VARIANTS
from math_harness.runtime import digest, encode, write


def policy(store, area, count):
    baseline = [(k, "forward") for k in STRATEGIES]
    with store.db() as db:
        rows = db.execute(
            "SELECT task,policy,score,expense FROM ratings WHERE area=?", (area,)
        ).fetchall()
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


def benchmark(run, suite):
    # Full pairing is required. Keep the answer key out of prompts and research memory.
    tasks = suite["tasks"]
    candidates = suite["policies"]
    if (
        len(tasks) < 3
        or len({t["question"] for t in tasks}) != len(tasks)
        or len(set(candidates)) < 2
    ):
        raise ValueError("At least three distinct questions and two policies required")
    lines = []
    for key in candidates:
        s, v = key.split("/")
        if s not in STRATEGIES or v not in VARIANTS:
            raise ValueError("unknown policy")
    for t in tasks:
        for key in candidates:
            strategy, variant = key.split("/")
            step = "eval-" + digest(encode([key, t["question"]]))[:16]
            result = run.ask(
                step,
                "benchmark",
                route="benchmark",
                question=t["question"],
                approach=STRATEGIES[strategy] + " " + VARIANTS[variant],
            )
            passed = (
                result["decision"] == "answer"
                and result["answer"].strip() == str(t["answer"]).strip()
            )
            lines.append(
                (
                    digest(t["question"]),
                    run.cfg.area,
                    key,
                    int(passed),
                    run.records[step]["expense"],
                )
            )
    with run.store.db() as db:
        db.executemany("INSERT OR REPLACE INTO ratings VALUES(?,?,?,?,?)", lines)
    write(
        run.dir / "scores.json",
        dict(scores=lines, next_order=policy(run.store, run.cfg.area, 4)),
    )
    return run.finish(
        "evaluated", "Exact-answer calibration only. No discovery claims."
    )


def analytics(store):
    with store.db() as db:
        counts = [
            dict(r)
            for r in db.execute("""SELECT subject,selector,plan,status,count(*) AS runs
                  FROM results GROUP BY subject,selector,plan,status""")
        ]
        costs = [
            dict(r)
            for r in db.execute("""SELECT role,model,count(*) AS attempts,sum(charged) AS tokens,
                     sum(duration) AS seconds FROM calls GROUP BY role,model""")
        ]
        ratings = [
            dict(r)
            for r in db.execute("""SELECT area,policy,avg(score) AS accuracy,sum(expense) AS tokens,
                     count(*) AS tasks FROM ratings GROUP BY area,policy""")
        ]
        history = [
            dict(r)
            for r in db.execute(
                "SELECT job,notes FROM results ORDER BY rowid DESC LIMIT 100"
            )
        ]
    for row in history:
        row["notes"] = json.loads(row["notes"])
    rows = store.cost_rows()
    api_costs = dict(
        total=pricing.summary(rows),
        campaigns=pricing.group(rows, lambda r: r["campaign"]),
        investigations=pricing.group(rows, lambda r: r["job"]),
        roles=pricing.group(rows, lambda r: r["role"]),
        models=pricing.group(rows, lambda r: r["api_cost"]["model"]),
    )
    return dict(
        discovery=discovery.analytics(store),
        discovery_strategies=candidate_pool.performance(store),
        observed=pricing.observed(rows),
        research=outcomes.statistics(store, rows),
        status_by_area=counts,
        usage=costs,
        api_costs=api_costs,
        held_out=ratings,
        outcomes=history,
    )
