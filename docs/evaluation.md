# Evaluate investigation performance

[Run guide](running.md) · [Review labels](running.md#record-independent-reviews) · [Cost estimates](credits.md)

Use the offline evaluator to check what changed on saved investigations and compare fresh results from different revisions. It reads the existing `live/` history and opens the feedback database read-only when present. It never launches workers, queries registries, compiles Lean, records feedback or changes scheduling.

## Shared investigation analysis

The report, summary and evaluator reconstruct receipts and reconcile the job ledger in [analysis.py](../math_harness/analysis.py). The [archive validator](../math_harness/integrity.py) checks the selection, proof evidence and handoff before exposing the job state, spend, strategy measurements and [stop diagnosis](supervision.md#stop-diagnosis). A missing or disputed ledger leaves the reconciled total and phase totals unknown. Statistics reuse each job's ledger price and require agreement with the reconstructed price for complete-cost metrics.

Each stopped job in `data.history` includes a compact `failure` with a reason hash and evidence count. Exact reasons and step names stay in the local diagnosis. `data.totals.failure_categories` counts stops, including budget pauses and selection decisions. A stop is separate from an independent verdict of `unsuccessful`. A handoff can still await review.

Live routing reads existing ratings and uses the same selector as offline holdouts. Benchmarking, historical comparisons and optimization recommendations run only on request. No diagnosis updates ratings, changes spending guards or starts a worker.

## Historical literature decisions

Each job in `data.history` has a `clearance` entry per saved priority review. The same decisions appear in regenerated usage data under `retrieval.clearance`. Policy 0 denotes a review without structured prior evidence. Policy 1 uses the original exact comparison list. Policy 2 separates supplementary findings from required comparisons. Policy 3 also requires comparison of designated public passages. The saved screen controls the applicable fallback checks.

For policy 1, `reevaluation` records what policy 2 would decide on the same evidence. It never replaces the historical decision, clears a stopped job or counts as a fresh investigation. Replaying the same sources cannot establish current novelty. A screen that stopped before a worker ran has no independent review entry.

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

An unfinished automatic investigation can have completed `round-N.json` receipts without a final selection. Replay checks saved round order, assessment inputs and outputs, frozen calibration, identities and review decisions. It can recover rounds omitted by an interrupted retry. Missing receipts and incomplete attempts stay visible. Replay never grants clearance.

`history[].discovery_yield` reports fresh eligibility, submitted candidates and recorded web actions per completed scout, mean assessor batch size, repeated assessments avoided and known discovery cost per eligible or cleared candidate. A null ratio has no usable denominator or missing inputs. `complete` distinguishes complete cost data from a known subtotal. Historical yield uses the original summary, which can cover fewer rounds than the reconstructed history. Use matched fresh requests to measure changes in actual spend.

| Section under `data` | Interpretation |
|---|---|
| `history` | One row per usable job, with original outcome, costs, strategy contributions, review and replay results |
| `excluded` | Active, synthetic, training or unreadable jobs and the reason for exclusion |
| `totals` | Job-only launches, known and total API-equivalent USD, reviewed success, cost per outcome, unsuccessful spending and decision changes |
| `exact_answer_holdouts` | Offline tests of the strategy selector on stored exact-answer ratings, separate from research outcomes |
| `strategy_activity` | Recorded worker launches, candidate decisions, direct draft matches and synthesis inputs across included jobs |
| `reviewed` | Distinct-target calibration, attributed strategy outcomes and proposed experiments |
| `novelty` | Labeled classification results, independently of the size of the history |
| `domains` | Statement routing and exact finite answers scored separately |
| `retrieval` | Offline registry lookup, ranking, inline lead coverage and screening decisions |
| `comparison` | Changes on identical archives, novelty case changes and matched fresh jobs when a baseline is supplied |

Replay validates saved evidence and uses the same handoff and Lean receipt checks as [offline summaries](supervision.md). It reruns scout validation on available original attempts, reranks the saved candidate pool using its frozen calibration, rechecks recorded literature assessments where available, and rebuilds the proof ranking. Missing historical stages stay unavailable. A replay cannot reconstruct unlogged retrievals, predict a different worker response or establish what another scheduler would have solved.

Check exclusions before comparing cost or yield. Each included job contributes its own launch records once. Skips, pauses, failed launches and unsuccessful investigations remain in the spending denominator. A pause supersedes the earlier outcome. An unknown charge leaves total cost and cost per outcome null. The known subtotal stays visible. Parent activity and account measurements have separate scopes. A formal handoff requires a checked Lean receipt and a successful internal handoff. An independent success requires a valid recorded verdict.

An internal handoff remains part of the historical handoff count after an unsuccessful assessment. Use `verdict` and `review_issue` for independent outcomes. A stale or legacy label without a matching review binding contributes to `ignored_feedback` when its archive is otherwise readable. Damaged archives can instead appear in `excluded`. Simulated jobs are excluded even when identified only by a per-launch receipt.

The evaluator checks raw scout, assessor and repair receipts against ticket pointers and original prompt hashes. It replays validation before repair and lists unavailable inputs under `replay.unavailable`. The saved pools remain fixed. A changed validation result cannot establish how another round would have unfolded. Round zero covers pooled candidates when present. The evaluator checks saved rankings against the assessed candidates, round summaries, review order and verdict checkpoints. Inspect `rounds_replayed`, `round_changes`, `missing_rounds` and `unavailable_attempts` alongside the final pool counters.

Selection replay compares the original eligible order with the recomputed eligible order. `eligibility_changed` reports membership changes and `screened_past_first` distinguishes a later selection after literature checks. A missing attempt, changed validation outcome, missing round or changed eligible order in any round leaves the final choice unknown because some reviews may never have run. Extra diagnostics alone do not count as changes against older baselines.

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

The [ten synthetic cases](../benchmarks/retrieval.json) provide responses keyed by source and ordered query terms. The harness applies its current query planner, alternate queries, source coverage checks, classification, ranking, deduplication and prompt selection. The replay bypasses network requests, live caches and deposit downloads. Unrecorded queries return no results. Each case reports `hexagon_queries` within the total `queries`. The original ten fixtures contain no Hexagon hits. Separate adapter regressions exercise versioned claims and outages. It cannot measure live indexing, network availability or PDF extraction.

Each case has a unique `id`, `topic`, `responses`, `expected` URL list and boolean `flag` for a possible prior resolution. Supply optional `statement`, `offline` source names and `insufficient` for missing coverage. Each response contains `source`, `terms` and `hits`. Each hit has a title and URL, with optional text and date. Label relevant URLs separately from whether the result should stop spending. Include failed proofs, missing abstracts, versioned claims, sibling results and outages. Use independently labeled held-out records for predictive estimates.

[Recorded results](../evidence/retrieval.json) measure expected URLs returned by the planned queries, retained among 20 ranked hits and selected for up to five inline leads. Inline precision divides relevant inline URLs by all inline URLs across cases. The current fixtures retain all nine expected links among eleven inline links. All ten screening decisions match their labels. A benchmark computes the candidate summary even for a stop where no reviewer would launch. Identical suite hashes enable per-case `retrieval_changes` in baseline comparisons.

## Interpret calibration and strategy evidence

Only use [`--record` or `--import-reviews`](running.md#record-independent-reviews) for a genuine independent assessment. The evaluator checks the review reference is present, the evidence fingerprint, recorded assessment, profile, outcome and attempted strategies. A stale review cannot count. Independent review quality still depends on the person recording it. For learning, exclude repeated reviewed identities, including arXiv version aliases, and preserve numbered subparts. Overall job counts retain repeated work.

- **Difficulty.** For each area compare raw predictions, scores recorded at selection and leave-one-target-out estimates against independent 0–100 ratings. Bias is predicted minus reviewed. Mean absolute error and band accuracy use only rated targets. Each held-out prediction uses the existing correction rule on the other ratings, requiring three and clipping the offset to ±10. A suggestion to validate an offset requires at least four distinct ratings, a nonzero offset and lower held-out error than the raw score without losing band accuracy. For a family with at least four ratings, compare the family and area offsets on the same held-out targets. A distinct family correction must outperform both area and raw predictions on absolute error and preserve both band accuracies. This retrospective diagnostic can include later reviews in training. Recorded scores show what was actually used at the time.
- **Strategies.** Group by area, family and profile. Each strategy counts once per attempted job. An unsuccessful verdict or a verified result with explicit strategy credit enters the attribution denominator. A verified job without attribution stays out of that denominator. Strategy USD covers the associated worker launches. A draft match or synthesis input establishes provenance only.
- **Strategy tests.** For each pair in `strategy_holdouts`, leave out one attributable target before choosing the leading method. Require at least two training credits for the winner and abstain on ties. Report the selected and alternative credit rates on the same tested folds. An unsuccessful review contributes zero for both.
- **Recommendations.** Testing a strategy earlier requires three explicit credits, a lead of at least two, at least three tested folds and more held-out credits for the selected method than its alternative. These thresholds are heuristics. They do not establish causality. An empty list is appropriate when evidence is sparse. The evaluator never changes the live calibration, profile limits, strategy order or spending permissions.

### Check exact-answer generalization

The read-only `exact_answer_holdouts` table uses stored calibration ratings. Within each area require at least two policies and four questions rated under every policy. Remove every rating for one question, run the production policy selector on the remaining questions, then score its first choice on the omitted question. Repeat for each paired question. Compare total correct answers and charged units with `direct/forward` on those same questions when available. The output includes task coverage and selection counts. Historical calibration ratings can span models and revisions. They never count as independent research reviews.

### Evaluate worker budgets

`reviewed.budget_holdouts` groups distinct reviewed jobs by area, family, profile, recorded difficulty band, producer revision, settings, models and limits. Require reconciled, fully priced jobs with documented worker launches. Each fold uses the largest worker count among at least three other verified jobs as a proposed checkpoint. Record successful runs above that threshold and excess worker launches in unsuccessful runs.

A `test_worker_checkpoint` proposal requires every fold to be testable, no verified job above its held-out threshold and at least two unsuccessful jobs above theirs. The proposed checkpoint uses the full group's verified maximum. It is a point to reassess progress. The observed excess cannot establish how many launches would be saved or whether a different schedule would still solve the problem. No budget or permission changes automatically.

## Compare revisions

The evaluator fingerprints the harness Python sources and venue instructions. New jobs retain their producing source and settings digests in `usage.json` under `provenance`. A cache-only retry preserves the previous attribution. Launches spanning different revisions or settings leave the job ineligible for pairing. Older histories keep unknown provenance. The evaluator digest identifies the code reading the history. It is separate from each producer digest and the Git commit ID.

`same_archive_replays` and `replay_changes` describe the same recorded work processed again. Fresh comparisons require a unique completed search on each side with distinct known producer revisions, different archives, the exact target and topic, matching configuration and guards, observed model set, pricing dates and Lean dependency pins. Ambiguous matches are withheld. Inspect unmatched counts and the job pairs in `by_revision`.

The top-level pairs require the same frozen target. `comparison.end_to_end` instead matches the original request, profile, settings, model set, pricing dates, limits and Lean dependencies before considering the target. It includes completed skips and exhausted discovery. A discovery run may choose a different question. Compare the share entering proof search, discovery and worker launches, discovery and post-clearance costs and full job outcomes. Jobs without complete replay inputs or reliable producer metadata stay unmatched. Historical baselines without request keys support only the original comparison. In cumulative snapshots, identical archives are removed from the fresh comparison side before checking for ambiguity.

`matched_costs` reports aggregate cost per independently verified outcome on the subset where both jobs have complete prices and reviews. Its pair count can be smaller than the number of matched requests. With no verified outcome the ratio is null. Unknown outcomes never become failures.

For each metric, read the pair count, baseline and current means, mean paired difference (current minus baseline), increases and decreases. Missing measurements are omitted only from that metric. Independent success requires reviews on both sides. A lower average cost with fewer successes is a tradeoff. Even paired results can reflect changing literature, research memory or sampling variation.
