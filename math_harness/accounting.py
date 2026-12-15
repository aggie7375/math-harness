"""Settle a pending launch from measured usage or retain its full allowance."""

import time

from math_harness import costs
from math_harness.common import encode

# Published standard Codex rates in credits per million tokens.
# A unit is the cost of one Astra output token. Round up once per call.
RATES = {
    "gpt-6.3-astra": (200, 10, 1000),
    "gpt-6.2-astra": (200, 10, 1000),
    "gpt-6.2-sol": (50, 2.5, 250),
}


def charge(usage, model):
    inp, cached, out = (
        usage.get(k, 0)
        for k in ("input_tokens", "cached_input_tokens", "output_tokens")
    )
    if model not in RATES:
        return inp + out
    normal, discount, output = RATES[model]
    # Rates use half-credit increments. Keep the ceiling exact even for large totals.
    cost = (
        (inp - cached) * int(2 * normal)
        + cached * int(2 * discount)
        + out * int(2 * output)
    )
    return (cost + 1999) // 2000


def settle(
    budget,
    ticket,
    start,
    usage,
    external=False,
    *,
    web=False,
    synthetic=False,
    failure=None,
    purpose=None,
):
    with budget.store.db() as db:
        reserve, model, step = db.execute(
            "SELECT reserve, model, step FROM calls WHERE id=?", (ticket,)
        ).fetchone()
        keys = ("input_tokens", "cached_input_tokens", "output_tokens")
        inp, cache, out = (usage.get(k, 0) for k in keys)
        measured = (
            all(type(n) is int and n >= 0 for n in (inp, cache, out))
            and inp > 0
            and out > 0
            and cache <= inp
        )
        api_cost = costs.estimate(model, usage, web=web, synthetic=synthetic)
        db.execute(
            "INSERT INTO telemetry VALUES(?,?)",
            (
                ticket,
                encode(dict(costs.telemetry(usage, web, failure), purpose=purpose)),
            ),
        )
        db.execute(
            "INSERT INTO api_costs(ticket,snapshot) VALUES(?,?)",
            (ticket, encode(api_cost)),
        )
        db.execute(
            "UPDATE calls SET duration=?,state=?,charged=?,input=?,cached=?,output=? WHERE id=?",
            (
                round(time.monotonic() - start, 3),
                "measured" if measured else "unknown",
                charge(usage, None if budget.raw or external else model)
                if measured
                else reserve,
                inp if measured else None,
                cache if measured else None,
                out if measured else None,
                ticket,
            ),
        )
    if budget.window:
        budget.window.finish(step)
    return measured
