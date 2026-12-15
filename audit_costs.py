"""Deterministic offline dispatch audit. A launch is not a billing credit."""

import contextlib
import io
import json
import tempfile
from pathlib import Path

from math_harness import fixture
from math_harness.director import Config, Run
from math_harness.profiles import WEIGHTS


def measure():
    with (
        tempfile.TemporaryDirectory() as folder,
        contextlib.redirect_stdout(io.StringIO()),
    ):
        out = {}
        for case in (
            "prior",
            "clean",
            "repair",
            "full_venues",
            "cached",
            "duplicate",
            "wide",
            "guided",
        ):
            comparison_case = case in ("wide", "guided")

            def reply(step, role):
                result = fixture.respond(step, role)
                if role == "scout":
                    result.pop("decision")
                    comparison = result.pop("comparison")
                    if case == "guided":
                        result["attack"] = (
                            "At n=40 the value equals 41²=1681. Thus 41 is a proper divisor."
                        )
                    item = dict(
                        result,
                        family="identity",
                        ratings=dict.fromkeys(WEIGHTS, 15),
                        rationale="Arithmetic",
                    )
                    return dict(
                        decision="select",
                        comparison=comparison,
                        scope="exact",
                        candidates=[item],
                    )
                if role == "worker":
                    if comparison_case:
                        result = fixture.worker(
                            "candidate",
                            "At n=40 the value is 41², with proper divisor 41.",
                        )
                    pending = result["decision"] in ("experiment", "delegate")
                    result.update(
                        progress="pending" if pending else "advance",
                        deduction="none" if pending else result["proof"],
                        obstacle="none",
                        method_check="Tested n=40 by checking divisibility by 41",
                        suggested_lemma="none",
                    )
                if role == "priority":
                    prior = case == "prior"
                    result["assessment"] = dict(
                        coverage="full" if prior else "none",
                        covered=fixture.TOPIC if prior else "none",
                        remaining="none" if prior else fixture.TOPIC,
                        conflicts="none",
                        comparisons=[],
                    )
                    if prior:
                        result["decision"] = "prior"
                if (case == "clean" or comparison_case) and step == "referee-0":
                    result["decision"] = "pass"
                return result

            home = "repair" if case in ("duplicate", "cached") else case
            cfg = Config(
                root=Path(folder) / home,
                profile="balanced" if comparison_case else "economy",
                workers=3 if comparison_case else 2,
                strategies=3 if comparison_case else 2,
                search=8 if comparison_case else 5,
                demo=False,
                full_venues=case == "full_venues",
            )
            r = Run(
                cfg,
                "other" if case == "duplicate" else "sample",
                fixture.TOPIC,
                provider=reply,
            )
            status = r.run()
            rows = r.store.report(r.name)["records"]
            out[case] = dict(
                status=status,
                launches=r.calls,
                cache_hits=r.cache_hits,
                new_prompt_bytes=sum(x["prompt_bytes"] for x in rows) if r.calls else 0,
                steps=sorted(x["step"] for x in rows) if r.calls else [],
            )
        assert out["prior"]["launches"] == 2 and out["cached"]["launches"] == 0
        assert (
            out["duplicate"]["launches"] == 1
            and "check-0" not in out["repair"]["steps"]
        )
        assert (
            out["full_venues"]["new_prompt_bytes"] > out["repair"]["new_prompt_bytes"]
        )
        assert out["wide"]["status"] == out["guided"]["status"] == "human_review"
        assert out["wide"]["launches"] == out["guided"]["launches"] + 1
        return out


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
