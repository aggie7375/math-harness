# Modular Lean verification

[Setup and evidence limits](verification.md#verify-a-lean-proof) · [Launch budgets](credits.md) · [Offline evidence export](supervision.md)

Use `--lean-modules` for a proof with several lemmas or a dependency on an earlier formal development. It enables Lean and reserves four worker calls after written review. The existing `--lean` path uses one declaration and reserves two calls. Both require the same installed Lean tools and sandbox.

## Try the workflow offline

```sh
export LEAN_BIN="/absolute/path/to/lean-toolchain/bin"
python3 -B harness.py --demo --lean-modules --root runs --name modular-example
```

The demo supplies scripted responses and runs the actual local checks. See `runs/demo/modular-example/formal-project/`. Use a fresh demo name when changing modes.

For a real investigation, preview the exact settings first. The second example assumes an eligible prior job in the same research root.

```sh
python3 -B harness.py --plan --profile balanced --topic "$TOPIC" --lean-modules
python3 -B harness.py --plan --root "$ROOT" --name "$NAME" --topic "$TOPIC" \
  --profile intensive --lean-modules --lean-use "$PRIOR" --lean-repairs 2
```

A plan lists the requested dependencies and call allowance. The investigation validates the actual receipts before worker dispatch. Use live mode only for authorized investigations. Keep the same job, flags, model routes, toolchain and project on resume. To upgrade a recent written job without Lean, repeat the original command with the modular flag and sufficient remaining limits. An existing single-declaration Lean job retains its original mode.

## What each worker receives

| Stage | Inputs and decision |
|---|---|
| `specification` | Exact question, claimed answer and environment. Translate the conclusion, including negation for a disproof. Supply up to eight typed definitions and a closed proposition. |
| First `equivalence` | Question, claim, definitions, proposition and Lean's printed specification. A mismatch stops before proof development. The proof and referee opinions stay out of this review. |
| `development` | Reviewed draft, frozen specification, environment and available prior theorem interfaces. Supply up to 16 ordered lemmas and the main proof body. |
| Final `equivalence` | Compare the printed definitions and final theorem with the original question and claim again. The review identifies the exact project manifest. |

Definitions use positional names `D1`, `D2` and so on. Each lemma `L1`, `L2` and so on has a closed proposition, tactic body and `needs` list of distinct earlier one-based indices. The controller generates every module name, declaration header and import. It rejects forward references, cycles, placeholders and restricted commands. The first specification can be corrected after an elaboration failure. After its review passes, the specification stays frozen.

The controller compiles in dependency order in a fresh isolated workspace. Each successful compilation is keyed by source and imported module keys. An ordinary tactic failure goes to `lean_patch` with its diagnostics, previous body, fixed proposition, definitions and available results. That role can change only the tactic body. New modular plans enable one helper redesign per development. A second failure in the same module or a diagnostic about an unknown identifier, constant, namespace or expected function can trigger another `development` request. It receives the previous proof, diagnostics, frozen specification and permitted prior interfaces. The response must change helper propositions, count or dependency lists and supply the updated proof bodies. Invalid graphs and forbidden source still stop the build. The controller retains the definitions, target and prior imports, rebuilds changed modules and their transitive dependents, and records the redesign in the repair history. Replay checks the previous development and reconstructs the final graph. Unchanged modules are reused within that build. A restart reuses matching worker receipts and recompiles from source. It never trusts saved object files.

Each repair, including a redesign, costs one extra launch. The bounded `--lean-repairs` allowance is shared by specification and proof repairs. The controller preserves capacity for the final comparison. Open-ended mode retains its own guards and stops repeated failed bodies or persistent identical diagnostics. No flag increases a spending limit automatically.

## Reuse a prior proof

Repeat `--lean-use JOB` for each direct dependency. Give job names under the same `live/` directory. Eligible jobs have an internally reviewed draft, a successful Lean receipt with a matching statement comparison, compatible Lean version and library, and no pause. Both single-declaration and modular jobs can supply proofs. Conflicting versions of the same transitive development block reuse.

An independent verdict is optional for an internally checked Lean dependency. A simulated, unsuccessfully reviewed or unbound job cannot be supplied through `--lean-use`. An unsuccessful assessment may concern the intended scope or priority even if the formal theorem compiles.

The controller checks the draft and review receipts, source, compiler logs, audit, replay and independent check. It pins the prior receipt hashes and structured declarations in `lean-dependencies.json`. It rebuilds those declarations in separate namespaces using the current trusted environment. Each prior theorem is available as a qualified `Result`. The new specification imports only Std or the trusted Mathlib environment. If an imported proof relies on definitions, inspect how the new proof relates them to its own definitions.

The [public results library](knowledge.md) supplies literature context. A registered name or a verification log alone cannot supply code. External repositories and arbitrary Lean files are outside this import path. Nothing is automatically added to public knowledge or published.

## Inspect and export

- The private `formal-project/manifest.json` records source hashes, import edges, build order, attempts, repairs, dependency pins, specification readback and target and draft hashes. Check `receipt.json` for the Lean version, library, axiom list, log hashes, manifest digest and kernel export digest. The final comparison is recorded separately in `equivalence.json` and `status.json`.
- Compilation treats warnings as errors. The controller checks the transitive axioms of `HarnessResult`, replays each module with `leanchecker`, and sends the final theorem and its transitive dependencies through `leanexport` and Lean4Lean. The independent check covers the exported closure. An unused helper can fall outside it.
- Run `python3 -B harness.py --root "$ROOT" --summary "$NAME" --export "$PRIVATE/new-bundle"` to validate saved evidence offline. An eligible candidate includes generated sources and a build manifest under `publication/`. The full private record stays in `verification.json`. Inspect the material before sharing.
- A formal check establishes a result about the encoded proposition. Both comparisons are internal. Check quantifiers, domains, encodings, hypotheses, source attribution and novelty independently before accepting the result.
