# Worked example · A polynomial counterexample

**Question.** Is $n^2+n+41$ prime for every nonnegative integer $n$?

The demonstration uses scripted worker responses. The arithmetic search and optional Lean checks run locally. This example is a test of the research workflow.

## Find a witness

The director starts two approaches. One worker splits the expression into smaller algebraic tasks. The other requests the `composite` recipe with coefficients in ascending degree order and the interval from 0 through 50.

```json
[[41, 1, 1], 0, 50]
```

The search returns $n=40$, a value of 1,681 and a divisor of 41. Once this worker supplies a complete candidate, the director stops scheduling unnecessary branches.

## Check the argument

The referee asks the author to justify why the divisor is proper. The revised proof gives the calculation explicitly.

$$
40^2 + 40 + 41 = 40(40+1) + 41 = 41^2 = 1681.
$$

Since $1 < 41 < 1681$, the value is composite. This single witness disproves the universal statement.

## Verify the formal statement

The [Lean declaration](Candidate.lean) negates the claim that every polynomial value exceeds one and has only trivial natural-number divisors. Applying the assumed claim at 40 with divisor 41 yields a contradiction.

In the recorded run, the compiler rejected the first tactic. A second scripted attempt supplied the corrected proof while keeping the proposition fixed. The [verification record](lean.json) shows successful compilation, an empty list of transitive axioms, module replay and independent checking of the exported declaration.

## Reproduce the example

```sh
python3 harness.py --demo
```

With [Lean configured](../docs/verification.md#verify-a-lean-proof), run the formalization exercise under a separate name.

```sh
python3 harness.py --demo --lean --name lean-demo
```

Open `runs/demo/lean-demo/dossier.md` to inspect the model responses, or `tree.json` in the same directory to see which tasks the director scheduled.
