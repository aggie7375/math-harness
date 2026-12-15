# Reusing prior mathematical results

[Overview](../README.md) · [Novelty screening](novelty.md) · [Run guide](running.md)

A related theorem can settle one obligation and leave the rest open. For example, Merta 2.15 forces zeros in a periodic band. This bounds nonzero runs for primes above three. The band alone leaves a positive fraction of positions unconstrained, so a density argument is still needed for 2.16. Both literature reviewers need this distinction.

To rebuild a previous harness proof as a formal dependency, see [modular Lean imports](modular-lean.md#reuse-a-prior-proof). Public registration alone does not import executable code.

## Register public evidence offline

Use the same research root as the investigation. These commands make no model calls or network requests. Inspect the [example record](examples/merta-215.json) and use the exact bytes of the [pinned verification log](https://github.com/aggie7375/solved-conjectures/blob/cf615789b03d3a5efc600eb05a3e82f1b894fe44/solutions/merta-thue-morse-conjecture-2-15/archive/verification.txt).

```sh
python3 -B harness.py --root "$ROOT" --knowledge
python3 -B harness.py --root "$ROOT" --register-result docs/examples/merta-215.json \
  --verification-file "$RECEIPT"
```

Here `ROOT` contains `live/` and `RECEIPT` names the local verification log. The example stays inactive until registered. The command compares the file's SHA-256 with the supplied digest. A match checks the bytes only. Inspect the theorem, statement match, axiom list and replay evidence before assigning formal status. Registration does not compile Lean or establish priority.

Each JSON file holds one result. Use nonempty strings and at most 3,200 characters of compact JSON. Only supply public material suitable for sending to workers. Keep private paths, unpublished proofs and credentials out of the record.

| Fields | Meaning |
|---|---|
| `id`, `identity` | Stable local ID and versioned mathematical locator, including the subpart. IDs start with an ASCII letter or digit and allow letters, digits, periods, underscores and hyphens up to 80 characters. |
| `statement`, `scope`, `limitations` | Exact theorem with quantifiers, applicable cases and outstanding restrictions |
| `source`, `proof`, `evidence` | Primary source, proof locator and supporting record. Use immutable references where available. |
| `status` | `formal` for a checked formal development, `independent` for an independently assessed result, or `published_claim` for an unverified public claim |
| `lean_theorem`, `verification_sha256` | Required for formal results. Supply the theorem name and lowercase SHA-256 of the nonempty log passed to `--verification-file`. |
| `definitions`, `dependencies`, `methods` | Optional notation, prerequisites and techniques |

The operator supplies these attestations. References are never executed. The library under `$ROOT/knowledge.json` uses a lock, atomic replacement and per-entry checksums. Keep it with the research history. Re-registering identical evidence is safe. For a correction, retire the old ID and register a new one. Retirement retains the original entry and excludes it from new selections.

```sh
python3 -B harness.py --root "$ROOT" --retire-result merta-215
```

## What reaches a reviewer

The shared [archive validator](../math_harness/integrity.py) rechecks the handoff whenever a verified result is retrieved. Missing, changed, superseded or simulated evidence cannot supply a verified result. A reviewed handoff with an unsuccessful verdict also suppresses verified claims under the same normalized identity. Unrelated intact jobs remain usable. Loose notes from simulated or disputed jobs stay out of worker memory. Explicit public registration remains a separate source of evidence.

New profiled investigations look up relevant records before initial review, renewal and final review. Selection ranks normalized identities, matching arXiv identifiers or primary URLs, then overlap of at least two subject terms. Normalization preserves subparts. Inspect the version even when the identifier matches. Selection is heuristic and can miss an equivalent theorem under different terminology.

In addition to the manually registered records listed by `--knowledge`, retrieval checks [independent verdicts](running.md#record-independent-reviews) in the same live history. A completed handoff needs a matching verified verdict, evidence fingerprint and integrity-checked prompts and outputs. Reviewers receive the question, conclusion, scope and hashes. The independent review's private locator stays local. Older jobs lacking bound prompts require manual registration. A worker's claim, a provisional deduction or a `human_review` status alone never qualifies.

The library supplies up to six whole entries within 5,400 characters. A matching record that cannot fit prevents clearance. Use concise records with precise scope. Exact requests can also carry short sentences identifying previously verified results as `request:prior`. This is an unverified lead. Prefer explicit registration for reliable retrieval. Scouts' partial results remain separate. Only the public search plan goes to registry queries.

Each reviewer compares every supplied result ID once, explains the implication and records covered clauses, outstanding obligations and conflicts. Full coverage calls for `prior`. A proposed clearance with missing comparisons, unresolved conflicts, an exact local identity collision or a retired dependency becomes `uncertain`. Inspect source versions and the precise formulation before any retry. The original worker response remains available.

Relevant results and the initial partial assessment travel to non-blind solvers, synthesis, repair, proof reviewers and integration. Blind assignments remain isolated. The full frozen statement still controls the proof.

## Inspect and replay

- `literature-<step>.json` preserves the target, local inputs, source locators, scope hints, gaps and hit hashes. Pair it with `novelty-<step>.json` for public search evidence and `<step>.json` for the worker assessment.
- Renewals and final reviews receive changed or new source URLs, the missing-hit count, earlier comparison, gaps and retired results. A missing hit does not mean a claim was withdrawn. Independent fresh checks still run.
- `performance.md` and `usage.json` under `retrieval.literature` summarize the effective decisions. Read the exact prompt and comparisons before relying on a claimed implication.
- Each existing stage reuses its recorded inputs. A new stage reads the current library. Preserve `knowledge-v1.json` with the job. Older jobs retain their existing prompt format. Offline reporting never updates their evidence.
