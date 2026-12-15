"""Offline routing controls and exact answers from statement literals."""

import json

from math_harness import benchmarks, lab, structures
from math_harness.runtime import digest, encode


def benchmark():
    cases = json.loads((benchmarks.ROOT / "benchmarks/domains.json").read_text())
    rows = []
    for case in cases:
        profile = structures.recognize(case["statement"], lab.RECIPES)
        method = structures.method(profile, "direct", 0)
        domain = method["domain"] if method else None
        probe = profile["probe"]
        name = probe[0] if probe else None
        row = dict(
            id=case["id"],
            domain=domain,
            probe=name,
            routed=domain == case["domain"] and name == case["probe"],
        )
        if "answer" in case:
            # Never pass an answer or fixture-supplied arguments into the router.
            value = lab.calculate(*probe) if name in lab.EXACT else None
            row.update(answer=value, correct=encode(value) == encode(case["answer"]))
        rows.append(row)
    return dict(
        suite_sha256=digest(encode(cases)),
        cases=rows,
        routing=dict(passed=sum(r["routed"] for r in rows), total=len(rows)),
        exact=dict(
            passed=sum(r.get("correct", False) for r in rows),
            total=sum("correct" in r for r in rows),
        ),
    )
