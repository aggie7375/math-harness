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

The local library uses a 5,400-character allowance. New public reviews compact entries when more than six match or the total exceeds the allowance. They drop auxiliary notes and verification metadata first, preserving IDs and scope. Older policies retain the six-entry limit. A matching record that cannot fit prevents clearance. Use concise records with precise scope. For a nonautomatic request, the harness also recognizes explicit source links, reported mathematical results and references such as a published proof to check. It keeps each distinct matched sentence intact as an unverified `supplied_claim` under a stable `request:<digest>` ID. A bare matching arXiv problem locator already identifies the target. Instructions such as “Distinguish claims from verified results” need no comparison. An explicit link to a claimed classification for 16 points does. The separate request allowance is 2,000 characters. Overflow counts as omitted evidence and blocks clearance. Extraction is heuristic. Inspect the frozen results list and use explicit registration for important dependencies. Scout claims remain separate. Only the public search plan goes to registry queries.

## Literature comparisons

New structured reviews of public screens use `comparison_policy=3`. Policy 2 retains separate findings without passage checks. Each priority assessment has two arrays. Use an empty array when there are no entries.

| Array | Required contents |
|---|---|
| `comparisons` | Each ID from `prior_evidence.results` exactly once, with its `effect` and an `implication` explaining scope, conditions and logical direction |
| `additional` | Other findings, each with a distinct ID, a plain primary HTTP(S) source URL in `source`, an `effect` and an `implication` |

Consider all results together. Full coverage calls for `prior`. Conflicts, uncertain scope or a missing obligation block clearance. A partial effect requires partial aggregate coverage with explicit covered and remaining clauses. The reviewer must check the mathematics and the sources. URL validation checks structure only. The controller still enforces exact identity, retirement, omissions and required fallback searches.

### Local recovery

Policy 3 also requires a comparison for each supplied public claim. Refer to the matching passage, quote a distinctive phrase or use its mathematical terms, and explain what follows. A locator alone is inadequate. A comparison filed in `additional` can map back to one missing public ID when exactly one valid source matches the publication, version and fragment, with no ID collision. The audit records the original and recovered IDs. No effect or implication is invented. Ambiguous matches stay unresolved.

An adapter that mixes new findings into `comparisons` can be handled locally. Each extra must carry its own valid source or have exactly one unambiguous HTTP(S) citation in its implication. The controller copies the source, preserves the ID, effect and explanation, checks the resulting partition and evaluates both collections. An absent supplementary array starts empty for older adapters. A missing, repeated, misplaced or ambiguous ID, invalid source or placeholder explanation blocks a proposed clearance. The harness never fills in missing reasoning, chooses between competing citations or promotes a non-clearing verdict.

The original response stays in the step receipt. The normalized assessment is derived for downstream use and reconstructed during handoff verification and replay. The recovery requires no model call. Old evidence without the policy marker retains its original prompt, exact-list validation and verdict. A historical stop stays stopped.

Inspect `usage.json` under `retrieval.literature.<step>.comparison_audit` for counts, missing and duplicate identifiers, ambiguous and misplaced entries, and any error. Each proposed move records the original index, ID, source and whether it was extracted from text. A rejected assessment never clears on the strength of individual moves. `performance.md` summarizes the check.

Relevant results and the initial partial assessment travel to non-blind solvers, synthesis, repair, proof reviewers and integration. Blind assignments remain isolated. The full frozen statement still controls the proof.

## Inspect and replay

- `literature-<step>.json` preserves the target, local inputs, source locators, scope hints, gaps and hit hashes. Pair it with `novelty-<step>.json` for public search evidence and `<step>.json` for the worker assessment.
- New literature records include the target reference and source references. The original statement, URLs and comparison IDs remain authoritative. Source aliases help retrieve related material. Independent implication checks still decide which hypotheses and conclusions apply.
- New public screens identify persistent coverage gaps and pass up to five short supplementary source URLs and their previously assessed effects to the next reviewer. These are leads to recheck.
- Renewals and final reviews receive changed or new source URLs, the missing-hit count, earlier comparison, gaps and retired results. A missing hit does not mean a claim was withdrawn. Independent fresh checks still run.
- `performance.md` and `usage.json` under `retrieval.literature` summarize the effective decisions. Read the exact prompt and comparisons before relying on a claimed implication.
- Each existing stage reuses its recorded inputs. A new stage reads the current library. New jobs record knowledge support in [the run manifest](running.md#saved-investigation-state). Preserve any historical `knowledge-v1.json` with the job. Older jobs retain their existing prompt format. Offline reporting never updates their evidence.
