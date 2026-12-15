# Evaluate investigation performance

[Run guide](running.md) · [Review labels](running.md#record-independent-reviews) · [Cost estimates](credits.md)

Use the offline evaluator to check what changed on saved investigations and compare fresh results from different revisions. It reads the existing `live/` history and opens the feedback database read-only when present. It never launches workers, queries registries, compiles Lean, records feedback or changes scheduling.

## Capture a baseline

Choose a private output directory outside the research history and checkout. Keep each report intact.

```sh
python3 -B harness.py --root "$ROOT" --evaluate > "$PRIVATE/before.json"
python3 -B harness.py --root "$ROOT" --evaluate \
  --baseline "$PRIVATE/before.json" > "$PRIVATE/after.json"
```

Use the same history to check replay stability. To compare actual investigation results, supply the root containing the second set of independently run jobs on the second command. Preserve both histories. Never rerun a paid investigation just to fill a missing pair.

Each report contains `data` and a SHA-256 of its canonical JSON. This catches accidental changes. It cannot authenticate authorship. Reports include local job names, research areas and metrics. Keep them private. They omit review references, prompts, proofs, raw model responses and route settings.

## Read the historical replay

| Section under `data` | Interpretation |
|---|---|
| `history` | One row per usable job, with original outcome, costs, strategy contributions, review and replay results |
| `excluded` | Active, synthetic, training or unreadable jobs and the reason for exclusion |
| `totals` | Job-only launches, known and total API-equivalent USD, reviewed success, cost per outcome, unsuccessful spending and decision changes |
| `strategy_activity` | Recorded worker launches, candidate decisions, direct draft matches and synthesis inputs across included jobs |
| `reviewed` | Distinct-target calibration, attributed strategy outcomes and proposed experiments |
| `novelty` | Labeled classification results, independently of the size of the history |
| `domains` | Statement routing and exact finite answers scored separately |
| `retrieval` | Offline registry lookup, ranking, inline lead coverage and screening decisions |
| `comparison` | Changes on identical archives, novelty case changes and matched fresh jobs when a baseline is supplied |

Replay validates saved evidence and uses the same handoff and Lean receipt checks as [offline summaries](supervision.md). It reruns scout validation on available original attempts, reranks the saved candidate pool using its frozen calibration, rechecks recorded literature assessments where available, and rebuilds the proof ranking. Missing historical stages stay unavailable. A replay cannot reconstruct unlogged retrievals, predict a different worker response or establish what another scheduler would have solved.

Check exclusions before comparing cost or yield. Each included job contributes its own launch records once. Skips, pauses, failed launches and unsuccessful investigations remain in the spending denominator. A pause supersedes the earlier outcome. An unknown charge leaves total cost and cost per outcome null. The known subtotal stays visible. Parent activity and account measurements have separate scopes. A formal handoff requires a checked Lean receipt and a successful internal handoff. An independent success requires a valid recorded verdict.

An internal handoff remains part of the historical handoff count after an unsuccessful assessment. Use `verdict` and `review_issue` for independent outcomes. A stale or legacy label without a matching review binding contributes to `ignored_feedback` when its archive is otherwise readable. Damaged archives can instead appear in `excluded`. Simulated jobs are excluded even when identified only by a per-launch receipt.

Selection replay compares the original eligible order with the recomputed eligible order. `eligibility_changed` reports membership changes and `screened_past_first` distinguishes a later selection after literature checks. A change to the order leaves the final choice unknown because some reviews may never have run. Extra diagnostics alone do not count as changes against older baselines.

Read `totals.ledger_states` alongside completeness. Disputed or unavailable receipts prevent matched cost comparisons and leave all-in evaluation cost unknown. A mismatched job uses the known ledger subtotal. For unreadable jobs, `excluded_known_usd` shows the recoverable amount separately from included totals. A damaged archive suppresses total cost and cost per outcome so excluding a failed run cannot silently improve yield.

## Check cross-domain solving

Run `python3 -B harness.py --domain-benchmark`. The [18 cases](../benchmarks/domains.json) test the first direct method’s domain and initial recipe choice, including unrelated wording and a renamed quotient. Eight also require exact answers across four domains. The router receives the statement and built-in catalog. It extracts the inputs itself and the local calculator computes the answer. Each answer is compared with a fixed reference. The [snapshot](../evidence/domains.json) separates both scores.

The evaluator includes these controls. `comparison.domain_changes` lists changed cases for matching suite hashes and is null for older or incompatible baselines. These checks measure deterministic routing and finite computation. Estimating proof success or live credit savings requires matched investigations and independent reviews.

## Check novelty classification

```sh
python3 -B harness.py --novelty-benchmark
python3 -B harness.py --novelty-benchmark --novelty-cases "$PRIVATE/held-out.json"
```

The default suite combines [20 regression cases](../benchmarks/novelty.json), [16 stress cases](../benchmarks/novelty-stress.json) and [28 adversarial assertion cases](../benchmarks/novelty-assertions.json). All 64 are synthetic. [Recorded results](../evidence/novelty.json) give the confusion matrix, precision, recall, specificity and accuracy overall and by group. Each case exercises the production query planner, scope analysis and hit classifier. A false positive can suppress a promising question. A false negative can send an existing solution claim to ordinary review. Undefined rates are null.

The stress cases initially caught two misses on declarative titles giving affirmative or negative answers. The classifier now recognizes both with citation, subpart and scope checks. It passed [all 16 after the fix](../evidence/novelty-stress.json). These cases informed development and cannot serve as an independent estimate of future accuracy.

Use separately adjudicated examples for an estimate of generalization. Supply the same `--novelty-cases` file to both evaluations. A case list can look like this.

```json
[
  {
    "id": "sibling",
    "group": "subpart",
    "topic": "Erdős Problem #1082(i)",
    "title": "Proof of Erdős #1082(ii)",
    "flag": false
  }
]
```

Use distinct IDs and inputs. Optional fields are `statement` for the target scope, `text` for the hit body and `url` for the hit link. A true label means an explicit possible prior resolution should be flagged. A false label leaves the item available for review. Neither label establishes proof validity or novelty. This benchmark measures classification given a hit. It cannot measure live retrieval coverage. When the suite hash differs, `novelty_changes` is null.

## Replay retrieval

```sh
python3 -B harness.py --retrieval-benchmark
python3 -B harness.py --retrieval-benchmark --retrieval-cases "$PRIVATE/retrieval.json"
```

The [ten synthetic cases](../benchmarks/retrieval.json) provide responses keyed by source and ordered query terms. The harness applies its current query planner, alternate queries, source coverage checks, classification, ranking, deduplication and prompt selection. The replay bypasses network requests, live caches and deposit downloads. Unrecorded queries return no results. It cannot measure live indexing, network availability or PDF extraction.

Each case has a unique `id`, `topic`, `responses`, `expected` URL list and boolean `flag` for a possible prior resolution. Supply optional `statement`, `offline` source names and `insufficient` for missing coverage. Each response contains `source`, `terms` and `hits`. Each hit has a title and URL, with optional text and date. Label relevant URLs separately from whether the result should stop spending. Include failed proofs, missing abstracts, versioned claims, sibling results and outages. Use independently labeled held-out records for predictive estimates.

[Recorded results](../evidence/retrieval.json) measure expected URLs returned by the planned queries, retained among 20 ranked hits and selected for up to five inline leads. Inline precision divides relevant inline URLs by all inline URLs across cases. The current fixtures retain all nine expected links among eleven inline links. All ten screening decisions match their labels. A benchmark computes the candidate summary even for a stop where no reviewer would launch. Identical suite hashes enable per-case `retrieval_changes` in baseline comparisons.

## Interpret calibration and strategy evidence

Only use [`--record`](running.md#record-independent-reviews) for a genuine independent assessment. The evaluator checks the review reference is present, the evidence fingerprint, recorded assessment, profile, outcome and attempted strategies. A stale review cannot count. Independent review quality still depends on the person recording it. For learning, exclude repeated reviewed identities, including arXiv version aliases, and preserve numbered subparts. Overall job counts retain repeated work.

- **Difficulty.** For each area compare raw predictions, scores recorded at selection and leave-one-target-out estimates against independent 0–100 ratings. Bias is predicted minus reviewed. Mean absolute error and band accuracy use only rated targets. Each held-out prediction uses the existing correction rule on the other ratings, requiring three and clipping the offset to ±10. A suggestion to validate an offset requires at least four distinct ratings, a nonzero offset and lower held-out error than the raw score. This retrospective diagnostic can include later reviews in training. Recorded scores show what was actually used at the time.
- **Strategies.** Group by area, family and profile. Each strategy counts once per attempted job. An unsuccessful verdict or a verified result with explicit strategy credit enters the attribution denominator. A verified job without attribution stays out of that denominator. Strategy USD covers the associated worker launches. A draft match or synthesis input establishes provenance only.
- **Recommendations.** Test a strategy earlier only as a proposed experiment when both strategies ran on the same distinct reviewed targets, one received at least three explicit credits and led by at least two. These thresholds are heuristics. They do not establish causality. An empty list is appropriate when evidence is sparse. The evaluator never changes the live calibration, profile limits, strategy order or spending permissions.

## Compare revisions

The evaluator fingerprints the harness Python sources and venue instructions. New jobs retain their producing source and settings digests in `usage.json` under `provenance`. A cache-only retry preserves the previous attribution. Launches spanning different revisions or settings leave the job ineligible for pairing. Older histories keep unknown provenance. The evaluator digest identifies the code reading the history. It is separate from each producer digest and the Git commit ID.

`same_archive_replays` and `replay_changes` describe the same recorded work processed again. Fresh comparisons require a unique completed search on each side with distinct known producer revisions, different archives, the exact target and topic, matching configuration and guards, observed model set, pricing dates and Lean dependency pins. Ambiguous matches are withheld. Inspect unmatched counts and the job pairs in `by_revision`.

For each metric, read the pair count, baseline and current means, mean paired difference (current minus baseline), increases and decreases. Missing measurements are omitted only from that metric. Independent success requires reviews on both sides. A lower average cost with fewer successes is a tradeoff. Even paired results can reflect changing literature, research memory or sampling variation.
