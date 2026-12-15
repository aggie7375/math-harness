"""Offline simulation. Execution of the arithmetic and optional Lean checks is real."""

from math_harness.roles import ROLES

TOPIC = "Training only. Is n²+n+41 prime for every integer n ≥ 0?"
PROP = "¬ (∀ n : Nat, let p := n*n+n+41; 1 < p ∧ ∀ d : Nat, d ∣ p → d = 1 ∨ d = p)"
GOOD = "intro h\nhave bad : 41 = 1 ∨ 41 = 40*40+40+41 := (h 40).2 41 ⟨41, by rfl⟩\nexact (by decide : ¬ (41 = 1 ∨ 41 = 40*40+40+41)) bad"


def worker(decision, proof="Investigating", lemmas=None, recipe="none", args="[]"):
    return dict(
        decision=decision,
        claim="Euler polynomial exercise",
        proof=proof,
        checks="Elementary arithmetic",
        boundary="No claim of novelty",
        next_step="Check the factors",
        experiment=recipe,
        arguments=args,
        difficulty="easy",
        lemmas=lemmas or [],
    )


def respond(step, role):
    def answer(decision, *fields):
        return dict(decision=decision, **dict(zip(ROLES[role][1], fields, strict=True)))

    if role == "scout":
        return answer(
            "select",
            "Fixed exercise.",
            "training#euler",
            "https://example.org/training",
            TOPIC,
            "Training only.",
            "Look at multiples of 41.",
        )
    if role == "priority":
        return answer(
            "clear",
            "Synthetic exception.",
            "https://example.org/training (placeholder)",
            "This is a known exercise.",
            "No live search.",
        )
    if role == "worker":
        if step == "branch0-1":
            return worker(
                "delegate",
                lemmas=[
                    dict(task="Factor n²+n", needs=[]),
                    dict(task="Evaluate the factored form at n=40", needs=[0]),
                ],
            )
        if "L0" in step:
            return worker("candidate", "n²+n = n(n+1).")
        if "L1" in step:
            return worker("candidate", "40(41)+41=41².")
        if step.endswith("-1"):
            return worker("experiment", recipe="composite", args="[[41,1,1],0,50]")
        return worker(
            "candidate", "At n=40 both factors are 41. So the statement is false."
        )
    if role in ("solve", "synthesis"):
        return answer(
            "candidate",
            "False.",
            "40²+40+41=41². Since 1 < 41 < 1681 the divisor is proper.",
            "Exact.",
            "One witness.",
            "Done.",
        )
    if role == "referee":
        if step == "referee-0":
            return answer(
                "gap",
                TOPIC,
                "Arithmetic holds.",
                "State why 41 is proper.",
                "Supply inequalities.",
            )
        return answer("pass", TOPIC, "1 < 41 < 1681.", "None.", "None.")
    if role == "check":
        return answer(
            "pass",
            "Congruence",
            "40 ≡ −1 mod 41.",
            "0 mod 41 at 40, unlike 39.",
            "One witness suffices.",
        )
    if role == "integrate":
        return answer(
            "ready",
            "Training only.",
            "Elementary arithmetic.",
            "Known polynomial.",
            "Exhibit divisor 41.",
            "Never publish this exercise.",
        )
    if role == "specification":
        return answer("submit", [], PROP, "Negate the universal assertion.")
    if role == "development":
        return answer(
            "submit",
            [dict(proposition=PROP, body=GOOD, needs=[])],
            "exact L1",
            "Use the witness.",
        )
    if role == "formal":
        return answer(
            "submit",
            PROP,
            "rfl" if step == "lean-0" else GOOD,
            "Exercise in negating primality.",
        )
    if role == "equivalence":
        return answer(
            "pass",
            "The universal prime condition fails.",
            "Inspect domain and divisor conditions.",
        )
    raise ValueError(role)
