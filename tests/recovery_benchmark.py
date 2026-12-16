"""Run the same offline probes from either checkout using Python on standard input."""

import json

from math_harness import fixture, novelty
from tests import test_coordination as cases
from tests.test_profiles import answer


def search(responses, **limits):
    c = cases.Coordination()
    c.setUp()
    try:
        c.responses = responses
        r = c.run_case(**limits)
        first = list(c.calls)
        reused = c.run_case(**limits)
        return dict(
            status=cases.load(c.folder / "status.json")["status"],
            launches=len(first),
            workers=r.tree.total,
            reviewer_pairs=sum(s.startswith("check-") for s in first),
            quarantined=sorted(r.tree.register.quarantine),
            repeat_launches=reused.calls,
        )
    finally:
        c.doCleanups()


def probe():
    target = "Larsson, Saha and Yokoo, Problem 58 arXiv:2307.12458"
    statement = "No strongly eventually periodic sequence exists. A counterexample was set aside."
    body = (
        ("Unrelated note. " * 500)[:6351]
        + target
        + ". "
        + statement
        + " Later notes." * 180
    )
    hit = novelty.hit("Log", "https://example.org/notes", body, "")
    report = novelty.scan(
        novelty.scoped(novelty.plan(target), target), replay=lambda *_: [hit]
    )
    candidate = cases.advance(
        "x=7", decision="candidate", method_check="A bijection pairs the terms."
    )
    return dict(
        late_passage=[
            statement in novelty.summary(report, scout=short)["leads"][0]["abstract"]
            for short in (True, False)
        ],
        vocabulary=search({"branch0-1": candidate}, strategies=1, search=2),
        shared=search(
            {
                "branch0-1": dict(answer(), proof="By symmetry."),
                "branch1-1": dict(answer(), proof="By substitution."),
            },
            search=5,
        ),
        identical=search({"branch0-1": answer(), "branch1-1": answer()}, search=5),
        rejection=search(
            {
                "branch0-1": cases.advance("x=7", decision="candidate"),
                "branch1-1": cases.advance("y=8", decision="candidate"),
                "referee-0": fixture.respond("referee-0", "referee"),
            },
            search=2,
            workers=1,
            repairs=0,
        ),
        withdrawn=search(
            {"branch0-1": dict(candidate, proof="I withdraw this deduction.")},
            strategies=1,
            search=2,
        ),
    )


if __name__ == "__main__":
    print(json.dumps(probe(), sort_keys=True, indent=2))
