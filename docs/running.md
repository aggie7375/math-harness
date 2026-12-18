# Running investigations

[Overview](../README.md) · [Budgets](credits.md) · [Verification](verification.md)

## Worker context and evidence

New proof plans rank whole retrieved notes by overlap with the branch assignment and recorded obstacles before applying the existing size limit. Identical notes appear once. Separate source references remain distinct. Independent openings retain their isolation. Saved plans keep the original prompt behavior on resume.

In worker prompts, long repeated lists in experiment outputs can appear as `ordered_runs_count_value` when shorter. Each pair gives the count and value in order. For example, `[[3,0],[1,-1]]` represents `[0,0,0,-1]`. Bounds, arguments and witness values remain available. Lean repair feedback can show a count for consecutive identical lines within the diagnostic excerpt. Original experiment JSON and compiler logs remain on disk. Reviewers and verification checks continue to use the original evidence.

## Read a performance report

Use [compact summaries and deltas](supervision.md) for routine monitoring. Export a private report with exact evidence when you need the mathematics or a phase and strategy breakdown.

The director writes `performance.md` and `proofs.json` at completion or a handled pause. Run `python3 -B harness.py --root "$ROOT" --report "$NAME"` for a read-only view of a saved live job. It reads the job directory without starting workers, contacting registries or updating the ledger. Preserve the folder name, prompts, packets, register, tree and usage snapshot. Missing receipts can leave gaps. A changed packet hash blocks replay. Treat local evidence as private and model text as untrusted.

- Use [matching launch and cost scopes](credits.md#how-to-read-the-estimates). The acquisition cost of a target includes all rejected leads in that job. Never add it twice.
- `timing` sums elapsed time in active invocations before and after clearance, including local work. It excludes idle time between resumes. `phases` reports the union of measured launch intervals by phase and their sum in worker seconds. Two concurrent ten-second workers can occupy ten seconds and consume twenty worker seconds. Older jobs lack the local clock. Five-hour readings measure account activity within the sampled window.
- `proofs.json` ties assessment briefs to exact prompt matches. Proof-like language is a heuristic. Use the source tickets to inspect the actual mathematics. Solver and checker reports distinguish credited inputs from proposed additions. Historical packets may omit those fields.
- The base score for complete root candidates uses proof length plus 400 points per detected risk category, including inversion, lifting, negative powers, external results, division and case splits. New searches add [formalization estimates](proof-search.md#select-a-draft) for machinery, auxiliary lemmas and citations. The score favors simpler arguments in synthesis and capacity-limited selection. Check the mathematics independently. Failed reviews, withheld work and checker alternatives stay outside the eligible ranking. Alternative proofs receive separate scores and keep the hash of the draft their author saw. Older checker prose may yield a labeled inferred alternative. Neither route inherits the other’s review.

## Schedule reviews

Use `--review-schedule serial` (default), `adaptive` or `parallel` on a new profiled plan and its live invocation. A continuation inherits the schedule. Serial review saves the checker launch when the referee objects. Adaptive allows overlap only on the first draft with at least two distinct complete candidate texts. Parallel requests overlap on any eligible draft. All three require a passing referee and checker on the same draft. The checker receives no referee opinion.

Concurrent reviews require two worker slots, capacity for five launches plus two for `--lean` or four for [`--lean-modules`](modular-lean.md), and no dollar, token or five-hour guard. The ordinary launch and time guards remain active. The director saves the plan before dispatch and reuses completed packets after a pause. Compare measured overlap with the shorter worker duration, the maximum overlap at unchanged durations. Neither predicts a guaranteed speedup. A speculative check on a vetoed draft still costs a launch. Its result cannot authorize integration or guide repair.

## Choose a target

Use a stable name for each campaign. The name identifies its checkpoints and spending ledger under the chosen `--root`, which defaults to `runs`.

| Input | Use |
|---|---|
| `--profile economy` alone | Use persistent discovery across mathematics, optionally narrowed with `--area graphs` |
| `--topic "…"` | A research area or an exact question with its primary source |
| `--slice 0` through `--slice 12` | One of thirteen disjoint groups from the bundled Erdős screening snapshot |
| `--queue topics.json` | A JSON array of public topic strings |
| `--benchmark calibration.example.json` | A labeled exercise set for comparing strategy and prompt combinations |

Use [`--preflight --topic`](novelty.md) to check public sources without calling a model. Live runs send short terms from the public topic and candidate questions to external search services.

Choose one input and add `--plan` for a budget preview or `--live` to allow model calls. The problem lists are leads. Check the current literature before treating any question as open. The director uses a compact search checklist by default. Add `--full-venues` for the [full literature review protocol](../resources/prior-art-venues.md).

## How target selection works

Explicit selection, automatic discovery, open-ended resumes, review calibration and knowledge lookup share one statement key. For example, `arXiv:1810.03533v1#conjecture-2.15` and `https://arxiv.org/pdf/1810.03533v2.pdf#conjecture-2.15` share a reservation. Subpart 2.16 remains distinct. The original locator and statement stay in the evidence. Verify the source version separately. Older ledgers are consulted under the shared lock without rewriting their records.

Use a consistent `--area` label to group research and feedback. Choose a [profile](credits.md#choose-a-profile) independently of any spending guards.

```sh
python3 harness.py --plan --profile balanced --area graphs
python3 harness.py --live --profile balanced --area graphs --name graphs01 --model gpt-6.3-astra --cost-cap 5
```

A preview reports the configured range and limits without scouting or billing. For a broad request the web-enabled scout supplies source identities, plain primary URLs and exact statements. Automatic discovery requests the title, author surnames, mathematical terms, field, known partial results and a concrete reason the question fits the profile. The director validates each lead, removes previous attempts and runs [public checks](novelty.md). One web-disabled `assessor` supplies attack plans and ratings for all surviving leads by index. Complete responses from compatible adapters already include ratings and need no additional assessment. A lower rating means a smaller obstacle. The director calculates the weighted mean of the eight integer ratings from 0 to 100, then rounds to the nearest integer.

| Difficulty factor | Weight |
|---|---:|
| Proof complexity | 20% |
| Prerequisites | 15% |
| Scarcity of plausible strategies | 15% |
| Gap left by partial results | 15% |
| Barriers to computational testing | 10% |
| Remaining mathematical obstacles | 10% |
| Difficulty of finding an elementary counterexample | 10% |
| Difficulty of formal verification | 5% |

The director applies any [review-based adjustments](#record-independent-reviews), filters by profile and ranks eligible targets by estimated difficulty with a small preference for historically productive problem families. It uses a stable identity to break ties. The director reviews eligible candidates one at a time. Automatic discovery can continue after a miss. An explicit input uses one selection pass and can end as `skipped`. Choosing an easier question never bypasses the novelty check.

A recognized specific question goes directly to a single-question scout after the public check. Any exact response is limited to one question. A conflicting source identifier or statement number can block selection. Always compare the statement and all quantifiers with the primary source. A score outside the profile range produces a notice. The requested search limits still apply. Inspect `selection.json` for the ranking, rationale and selected identity. Earlier investigations retain their original prompt format on resume.

## Persistent discovery

Use `--profile` without a topic, slice or queue. Add `--area` for a particular field. A single invocation handles multiple discovery rounds and one proof investigation. Existing campaigns retain their saved mode. An explicit `--topic` gets one selection pass so a requested conjecture cannot be silently replaced.

```sh
python3 harness.py --plan --profile economy --area graphs --name graphs03 --until-selected --measure-usage
```

Replace `--plan` with `--live` for an authorized investigation. Use `--discovery-rounds 2` instead of `--until-selected` to limit discovery to two fresh rounds. The [launch allowances](credits.md#automatic-discovery-spending) still apply. Use `--candidates-per-round` to lower the batch size and `--discovery-cap` or `--investigation-cap` to adjust individual stages. An explicit `--cap` limits the whole campaign.

1. **Check the pool.** Match the area and recalibrated score, filter history and explicit exclusions, and avoid conflicting versions. Round zero refreshes public evidence for a matching batch. A pool match saves a scout and assessment. Independent review remains mandatory.
2. **Seek independent leads.** Economy favors elementary statements, efficient falsification tests and small remaining gaps. Balanced favors concrete reductions with one or two substantial obstacles. Intensive favors deeper problems with multiple approaches. The scout should diversify papers and authors, preserve partial results for review, and avoid padding the batch. A lead marked as having no tractable route is filtered before public queries.
3. **Assess and review.** New automatic jobs assess fresh unrated leads together without web access. After a difficulty miss, the director may combine one isolated lead with the next batch if the launch and round limits allow it. It keeps the configured width, rejects conflicting duplicates and assesses a singleton immediately at the last affordable round. The selected rating must qualify. Detailed public screening and independent review follow in rank order. A prior result, duplicate or uncertain decision blocks that candidate. The next eligible sibling can proceed.
4. **Change strategy after a miss.** The next scout receives previous scores, the reason for the miss, recent sources to avoid and a different discovery strategy. The rotation includes recent publications, other authors and subfields, partial results, computational tests, curated problem lists and alternative problem families. Local filtering enforces explicit exclusions and blocked identities even if the prompt includes only a subset.
5. **Start proof search once.** A clearance fixes the target. No later proof failure triggers a new scout. Final handoff still requires the fresh source check, proof reviews and any requested formal verification.

Scouts can see one short example of an in-band route, one out-of-band obstacle and the last three recalibrated scores for up to eight previously unsuitable identities, favoring repeated sightings. These examples describe estimated difficulty only. They confer no evidence of correctness, novelty or successful solving. A new route can warrant another look. Historical hints yield to the statement when prompt space is tight.

The director freezes historical inputs before launching and reconstructs later choices from completed rounds. It starts with a less tried strategy, favors productive fields within the requested area and varies the next strategy using actual misses, distance from the requested band and the assessor's strongest obstacle. Repeated failures lower field priority. A fresh identity can still be unsuitable. Three dry rounds without fresh assessments or a pending candidate exhaust discovery.

Historical preferences use the same profile and area. After at least three rounds per field or strategy, the director weights eligibility on cleared rounds, downstream deductions and verified outcomes against mean discovery cost where available. A later `prior` or `uncertain` verdict cancels routing credit. Incomplete cost data receives a fallback weight. The raw `--stats` clearance counts remain intake observations. Only independently reviewed outcomes calibrate mathematical success.

| Outcome | Interpretation |
|---|---|
| `discovery_exhausted` | The round limit was reached or three consecutive fresh rounds produced no newly assessed candidate. |
| `budget_exhausted` | A resource guard paused dispatch. Inspect `pause.json` and `usage.json`. |
| `blocked` | A technical, evidence or verification issue prevented progress. Inspect the recorded reason. |
| `proof_search_started` | The first solver launch was admitted. This intermediate marker is saved in `proof-search.json`. |
| `partial` | The investigation ended with mathematical work remaining. |
| `human_review` | A candidate awaits independent assessment. |

A valid skip is a round outcome in automatic discovery. Invalid or changed evidence still pauses the job. `--until-selected` removes the round bound and retains launch, stagnation, time, token, API cost, account and stop-file checks. Use it for one automatic investigation. `--continuous` and `--cycles` schedule additional jobs and serve a different purpose.

## Inspect discovery

Use a consistent root. The local SQLite ledger holds identities, profile, score when available and the reason each lead advanced or stopped. Broad discovery also reads earlier target reservations, including partial attempts. The scout sees up to 24 short exclusions. The director enforces the full saved list locally. Repeat `--exclude-id` for questions tracked in other roots. A deliberate specific request can revisit a partial attempt. Explicit exclusions and the final duplicate check still apply.

```sh
python3 harness.py --root runs --candidate-pool
python3 harness.py --root runs --discovery-history
python3 harness.py --plan --root runs --name graphs02 --profile economy \
  --exclude-id 'arXiv:1234.56789#Conjecture-2' --measure-usage
python3 harness.py --replay-scout runs/live/graphs01/attempts/1.json
```

Use the actual scout ticket from `usage.json`. Replay also accepts `screen.json` or a bare scout response. It validates locally without contacting a model, reading the account meter, writing evidence or scheduling a repair. Receipt output hashes are checked. A raw response lacks the original request context.

The director saves these records for new profiled jobs.

| Record | Purpose |
|---|---|
| `discovery-history.json` | Frozen exclusions for reproducible resume. Normalization ignores case, spacing and arXiv version suffixes while retaining the statement locator. |
| `attempts/<ticket>.json` | Parsed discovery payload, model, usage, cost, prompt and schema hashes, and zero-based field diagnostics. Invalid envelopes have no candidate index. |
| `screen.json` and `assess.json` | Accepted outputs only. Later rounds use numbered suffixes. A full skip needs no assessor. |
| `round-*.json` | Per-round claims, scores, ranking, strategy and review decisions. Round zero denotes reuse. |
| `before*.json` and `verdict-before*.json` | Independent literature responses and effective decisions. Use `status.json` → `initial_review` for the winning step. |
| `discovery.json` | Decisions, rejected items, validation codes, launch counts, measured costs and query reuse. |

The validator unwraps unambiguous Markdown links, requires plain HTTP(S) URLs with paths, collapses equivalent duplicates and quarantines conflicting claims. A valid sibling can continue. If no entry survives, one web-disabled `discovery_repair` may correct designated fields on one item. It cannot add a missing source or replace the identity or statement. A URL correction must match the only supplied literal link. The director revalidates the result. Missing evidence, unresolved conflicts or a failed repair pause the job. A valid skip, filtered batch or empty band can trigger another automatic round within the saved limits.

The pool stores assessed statements, primary sources, field, ratings, recommended profile, partial results when supplied, proposed attacks, screening receipt references, expiry and history. `--candidate-pool` can also import intact eligible and out-of-band leads from earlier staged responses. An expired entry remains a suggestion. New jobs always repeat the public screen for pooled questions. Resumes reconstruct completed rejections from original evidence. Current approval still expires after four hours. Missing or inconsistent historical pairs cannot supply a reusable candidate.

Fresh automatic discovery respects explicit exclusions, prior results, attempted targets and existing reservations. A temporary uncertain review can return after four hours. The pool recalculates suitability for the current profile. An unchanged out-of-band statement, source, partial result and proposed route can skip another assessment even after literature evidence expires. For versioned arXiv links, PDF, abstract and HTML views and ordinary page or section navigation can match. Versions, unrecognized anchors and sibling subparts remain distinct. The original URL stays in the receipt.

When wording varies under the same identity, a fresh lead can reuse an exact previously assessed wording only if its source edition, partial results and proposed route also match the latest record and all ratings remain outside the requested band. Otherwise a fresh unrated variant goes to assessment, with the former strongest obstacle where available. Conflicting statement or URL variants remain withheld from automatic pool selection. Old frozen histories retain their original comparison rules. These preferences never override an explicit target or grant novelty clearance. Keep receipts and source extracts private.

## Open-ended proof search

Choose `--until-solved` to keep the selected difficulty and allow proof search to grow. It works with all three profiles and with a specific `--topic`. The following previews demonstrate independent choices of discovery and proof-search policy.

```sh
python3 -B harness.py --plan --profile economy --area graphs --until-solved --name graphs-open --model gpt-6.3-astra --usage-cap 15
python3 -B harness.py --plan --profile balanced --until-selected --until-solved --cost-cap 10
python3 -B harness.py --plan --profile intensive --until-solved --lean --cap 80
```

Replace `--plan` with `--live` for an authorized run. Without a guard, repeated advances and revisions can keep spending indefinitely. [Choose spending controls](credits.md#open-ended-spending) before launch. `--until-selected` removes the automatic discovery round limit only. A search can still end before any proof worker starts.

### How the search adapts

1. **Fix the question.** After clearance, `until-target.json` records the original statement, source, selection, initial review and evidence hashes. The director never moves to another question during proof search.
2. **Start at the chosen scale.** Economy begins with two workers and five solver attempts per first wave. Balanced starts with three and eight. Intensive starts with four and fourteen. A wave is a group of solver batches on the same proof tree. A candidate can end a wave early.
3. **Change approach.** The director carries forward productive branches and unfinished dependencies. It replaces exhausted branches with less-used methods, rotates proof instructions and shares compact objections. Later waves allow at least two attempts per active strategy and increase concurrency and strategy count up to four, with depth up to five. Explicit `--workers`, `--strategies` and `--depth` fix their respective settings. The context limit, per-call timeout and `--experiments` allowance remain in force.
4. **Review the candidate.** Every changed draft needs a fresh referee and independent checker. Repeated proofs, inconsistent repairs or persistent objections return the problem to search. The final literature check and integration decision still apply. With `--lean`, formal repairs must preserve the proposition. Repeated failures or a semantic mismatch prevent a successful handoff.
5. **Stop on evidence.** Three consecutive waves without a new screened partial deduction or lemma end as `partial`. Three unsuccessful candidate waves without an intervening productive noncandidate wave also stop the search. Local progress scores can be wrong. `human_review` is the strongest automated outcome. A new prior claim, unresolved literature gap, integration hold or failed verification can end work earlier.

Use a single profile or topic. Omit `--continuous`, additional cycles, queues, slices, benchmarks, `--continue`, `--search`, `--adaptive-extra`, `--repairs` and `--lean-repairs`. Ordinary bounded runs retain those options under their existing rules.

### Stop and resume

To request a stop for the first example, create `runs/live/graphs-open.stop`. Active calls may finish. After the stop is lifted, rerun the same command with the original root, name, profile, model, routes, verification settings and guards. Inspect `pause.json` first. Use a higher cumulative limit only when authorized. Completed attempts stay charged. Missing or changed checkpoint evidence blocks reuse. A completed stagnation result is terminal for this invocation history.

After four hours the director rechecks the same target before further model work. It can renew the clearance without repeating discovery. A five-hour usage guard never silently rolls over. After expiry, explicit authorization for the next window permits adding `--new-usage-window` to the original command with the same `--usage-cap`. Keep the old window file intact. For example, preview the restart with `python3 -B harness.py --plan --profile economy --area graphs --until-solved --name graphs-open --model gpt-6.3-astra --usage-cap 15 --new-usage-window`.

Inspect `until-solved.json` for the wave history, active methods by branch ID, budget changes and stop phase. Use `tree.json` to inspect branches, `register.json` to check provisional deductions and `usage.json` for actual costs. A retry of a completed job reuses its outcome.

## Saved investigation state

Keep the whole job directory and its campaign ledger together. New investigations store a version 1 `capabilities` object in `run.json` before dispatch. Its checksum covers the configuration, feature flags and policy versions. The [compatibility reader](../math_harness/persistence.py) rejects unsupported versions, inconsistent policies and changed checksums. Checksums detect inconsistent local files. They cannot authenticate a writer who replaces both the files and their hashes.

| Fact | Authoritative record |
|---|---|
| Configuration and worker contracts | `run.json` with the original topic, campaign, settings and capabilities. The existing rules for guard changes and adding Lean still apply. |
| Cleared target | New `plan.json` records the exact identity, statement and primary source under `target`, with a checksum over the plan. Historical jobs reconstruct the question from selection and review inputs. Open-ended jobs also pin the selection in `until-target.json`. |
| Worker response | The original step receipt and its output hash. Where recorded, the prompt hash binds the corresponding `.prompt.txt` file. Discovery retains original attempts and repair receipts separately. |
| Search progress | `tree.json` records attempts and branches. Saved batch decisions determine replay order. New history entries bind each worker output by hash. `until-solved.json` records open-ended progress. |
| Literature | Registry receipts, `literature-*.json` and the associated reviewer prompts and responses establish coverage and decisions. |
| Spending | The reconciled SQLite launch ledger, including pending calls. Replaying a checkpoint cannot reset spending. |
| Independent outcome | The evidence-bound feedback record in the research database. A handoff alone supplies no verdict. |
| Presentation | `performance.md` and the dossier are derived views. Editing either cannot authorize work or change a verdict. |

For historical jobs, keep any `proof-v2.json`, `research-v3.json`, `knowledge-v1.json`, `search-v2.json`, `discovery-v2.json` and `prompts-v2.json` markers. Missing features stay disabled. Saved experiment policies 1–4 and scheduler policies 0–1 remain readable. Loading a historical job neither installs a new manifest nor rewrites its receipts.

**Interrupted runs** reuse validated responses under the original settings. A missing or changed checkpointed solver response stops a new-format restart before dispatch. Preserve the directory for inspection.

**Bounded continuation** requires an eligible original investigation, intact history, current or explicitly renewed source clearance and explicit cumulative limits. **Open-ended renewal** retains the pinned target and existing campaign limits while refreshing expired clearance. **Offline replay** checks historical evidence without renewing it or authorizing new launches.

## Coordinate proof search

[Proof allocation](proof-search.md) describes the opening strategy, independence rules and obligation graph for jobs with the intelligent planner enabled. Model adapters should follow the supplied schema for `reduction` and, on focused attempts, `focus_status`. Older adapters can omit these fields. The director then compares deductions and leaves the focus open.

New profiled jobs pin the coordinated worker contract in `run.json`. Each branch gets a method and a concrete check to perform. A direct proof should check its hypotheses or boundary cases. An algebraic reduction should check reversibility or divisibility. A counterexample search should identify tested witnesses, exclusions or a search obstruction. An experiment should specify inputs and a falsifier.

The director screens the submitted fields for explicit withdrawals, corrections, conflicting parity, changes in quantified scope and missing support. It checks the method report for strategy-specific language. These are textual heuristics. They can miss errors or flag valid arguments. A flagged report closes its branch and leaves a reason in `register.json`. The original packet remains available for inspection. The director withholds the argument from follow-ups, synthesis and shared notes. It also screens synthesized drafts and repairs before review.

A distinct, supported advance earns one point, a method check adds one and a successful local experiment on that branch adds one. A duplicate deduction or a withheld report scores zero. Scores affect scheduling only. The register records the scope, checks, obstacle and source hash of each provisional deduction. Later nonblind batches can see up to two whole deductions from other roots and compact finite test receipts. At most one worker per batch receives an explicit request to reconcile two results. The director reuses that solver slot without a separate synthesis launch. Blind workers receive no shared register, prior notes or sibling tests.

A partial advance can propose a self-contained `suggested_lemma` or mark a next step with `Lemma:`. The director checks task overlap, depth and room for a child and parent follow-up. New searches select a structural or algebraic assignment for the child. The parent must rederive the result. Explicit dependency lists still support more complex decompositions. Optional `--adaptive-extra` grants are described in [Budgets](credits.md).

Inspect saved outputs without contacting a model or writing to the job.

```sh
python3 -B harness.py --audit-proof runs/live/graphs01
```

Use a completed profiled job directory. The audit checks worker output hashes against the saved status, then reports flags by ticket. Historical reports lacking `method_check` are marked separately. A new continuation of an older profiled job replays the original inputs before screening the historical deductions for reuse. The original source freshness requirements apply.

## When proof search stops

Each profiled worker reports a deduction, remaining obstacle and progress relative to its preceding attempt. The director treats a repeated deduction as a reformulation. Two successive reports of blockage or reformulation close that branch. Two independent roots reporting the same unresolved obstacle without progress can stop together. Other branches remain eligible. Near-text matches can suggest another route. A repair is rejected as a repeat only if its claim, boundary and proof all match after whitespace normalization. Check the recorded arguments in `tree.json`.

A pending experiment or lemma request can lead to further work. Failed dependencies return control to the parent. Exhausted branches, redundant repairs and repeated experiments have their own stopping rules. The director avoids paying for synthesis when only stalled branches remain. A complete candidate still goes through review and a final literature check. Evidence of an earlier resolution blocks handoff.

The director records stop reasons and any `recommended_profile` in `status.json`. A harder initial estimate, repeated hard attempts or persistent obstacles can suggest escalation on an incomplete search. The director never increases the profile automatically. For a new profile, use a new investigation name and the exact statement. A continuation retains the existing profile.

### Recovery options

For interrupted work, including final review, resolve the cause in `pause.json` and repeat the original invocation with unchanged limits. Inspect the launch ledger first. A recorded charge without a usable receipt requires reconciliation before repeating that step. Never delete a checkpoint to force a retry.

For a completed bounded job use the [continuation preview](#continue-a-partial-search) below. Even for review or formal work, specify a higher cumulative `--search` limit. Keep the original target, routes, project and spending restrictions. Use `--live` only with explicit authorization. Recovery may spend additional credits within those limits.

| Saved boundary | Eligible action |
|---|---|
| Partial search or rejected draft | Continue a surviving nonblind approach. A rejected draft can also qualify after `blocked` or `stalled`. A new candidate faces fresh independent review. |
| Expired clearance | Add `--renew-clearance`. A conflicting result stops work. |
| Uncertain intake or final independent review | For a selected fixed target with its original review receipt, add `--renew-clearance --review-source https://example.org/new-edition`. Substitute a new public source. Supply one to five distinct plain URLs, each at most 400 characters, repeating the flag for each. This is available once per review stage. A fresh screen and independent comparison must clear the evidence. Automatic discovery, screen-only stops and `prior` do not qualify. |
| Incomplete Lean repair | For an eligible `lean_blocked` job, raise cumulative `--lean-repairs` up to five. Renew expired clearance if needed. The harness checks the integrated draft and earlier compilation evidence before targeted repair. Statement mismatches remain blocking. |

Keep `continuations/<limit>/` and the old receipts. Evidence reviews use distinct `before-evidence-<limit>` or `refresh-evidence-<limit>` steps. Inspect `status.json` and `messages.json` for recovery decisions. Existing runs retain their saved policy. New runs record `capabilities.recovery` in `run.json`.

## Continue a partial search

This section applies to bounded campaigns. For `--until-solved`, follow [stop and resume](#stop-and-resume).

Use `--continue NAME` for one live investigation that finished proof search with status `partial` or meets the [recovery conditions](#recovery-options). Use the same storage root. By default the saved scout, initial literature review and public search receipts expire after four hours.

To renew clearance, append `--renew-clearance` to both commands below. This option requests a fresh check even if the previous review is still current. It requires the original selection and intact proof plan when one exists. Intake recovery can precede planning. The director verifies the archived selection and repeats the public search without the shared query cache. A clear screen leads to one independent literature review within the authorized cumulative limits and review reserves. The original receipts remain intact. Look for `novelty-renew-bounded-<limit>.json` and, if reviewed, `renew-bounded-<limit>.json`.

A conflicting or uncertain result stops before new solver work. Renewal cannot reopen a terminal investigation or change the question. New batches receive updated scope after the historical batches replay. Repeat the same limits and option on an interrupted continuation. Final handoff still requires a separate refresh.

```sh
python3 harness.py --plan --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
python3 harness.py --live --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

The preview shows previous spending and remaining allowances without launching workers. The director inherits the question, model configuration, strategy assignments and verification settings. If the original run used an adapter routes file or a Mathlib project, supply the same `--routes` or `--project` again. Supply `--lean-bin` if needed.

The director validates the saved responses, replays each batch locally and resumes eligible branches with their previous arguments, obstacles and experiments. Repeated obstacles, exhausted branches and review reserves can end the search early. A candidate still needs independent checks and a fresh literature review before handoff.

Repeat the same continuation command after a transient interruption. A dollar guard remains cumulative and can be raised explicitly after a cost pause. It keeps the same meter baseline and skips completed work. Repeating a completed extension launches no workers. To extend a partial result again, increase `--search` and check the [cumulative budgets](credits.md#continuation-budgets).

## Configure workers

The default adapter starts a fresh Codex CLI process for each worker. It expects ephemeral execution, a JSON output schema, JSONL usage events and web search for source work. Only the scout, literature reviewer and referee receive web access through this adapter. The director schedules child tasks and runs approved experiments.

Workers use a temporary directory and skip user configuration, Codex memory injection, project instructions, plugin tools, image generation and the automatic skills instructions. The skills catalog has a one-token budget. Explicit task data, mathematical notes and the response schema still reach the worker. The harness retains its own shared research memory.

For a signed-in Codex CLI, add `--usage-cap 15` to limit additional five-hour account usage. See [meter behavior and weighted accounting](credits.md#monitor-the-five-hour-window). Use `--raw-tokens` to keep a one-for-one token allowance.

Use `--model` to select a single available model. For separate models, copy [routes.example.json](../routes.example.json) to `routes.local.json` and replace the placeholders. The director applies the default route, then the role route, then the specialty route. More specific fields take precedence.

| Route type | Keys |
|---|---|
| Default | `default` |
| Research | `scout`, `assessor`, `discovery_repair`, `priority`, `worker`, `synthesis`, `solve` |
| Review | `referee`, `check`, `integrate` |
| Formalization and evaluation | `formal`, `equivalence`, `benchmark` |
| Specialties | `direct`, `counter`, `algebra`, `experiment`, `lemma`, `blind` |

Each route can specify `model` and optional Codex reasoning `effort`. The `solve` route handles draft repair. To request a separate attempt without the scout's suggested approach, stored research notes or a proposed proof, use a distinct `blind` model or adapter.

```sh
python3 harness.py --live --name independent01 --area graphs \
  --topic "Open problems in extremal graph theory" \
  --routes routes.local.json --blind --strategies 2 --workers 2
```

A different model or executable is required for the blind attempt. Distinct labels alone cannot establish independence of reasoning.

### External adapters

A trusted local program can handle requests for another provider. The first element of `command` must be an absolute executable path.

```json
{
  "referee": {
    "model": "review-model",
    "command": ["/absolute/path/to/adapter"]
  }
}
```

Broad scouts return `candidates` and `exclusions`. Exact scouts supply ratings directly. The assessor returns `assessments` indexed to its input. Respect `web=false` for assessment and repair. Profiled solvers include `progress`, `deduction` and `obstacle`. New workers also require nonempty strings for `method_check` and `suggested_lemma`. Use `none` for an inapplicable field. For an advance give a concrete method check using the terms in the assignment. Read the schema on each request because legacy jobs and calibration use different contracts.

For new profiled priority reviews, follow the supplied schema for `assessment`. Report `coverage` (full, partial, none or uncertain), `covered`, `remaining`, `conflicts` and one entry in `comparisons` per supplied result with its `id`, `effect` and `implication`. Use the literal string `none` for absent conflicts and empty covered clauses. A legacy response without an assessment cannot clear a supplied result.

The adapter receives a JSON object on standard input with `prompt`, `schema`, `model` and `web`. Return one JSON object on standard output. Its `result` must satisfy the supplied schema. Its `usage` must contain positive integer `input_tokens` and `output_tokens`, with optional `cached_input_tokens`. Honor the web flag and send diagnostics to standard error.

For [API cost tracking](credits.md#api-cost-tracking), return the actual `model` in `usage` if it differs from the route. Send `web_search_calls` as a nonnegative integer for web-enabled launches, including zero when no searches ran. An omitted count leaves the search fee unknown. Include cache reads and writes in `input_tokens` and report them separately as `cached_input_tokens` and `cache_write_input_tokens`. For writes, include `cache_write_ttl` of `"30m"` or `"12h"`. Include reasoning in `output_tokens`. The harness applies its standard OpenAI price table only to recognized models and uses the standard web call rate for reported calls.

Adapters execute as your user. Review them before use and keep credentials out of route files. The harness stores prompts and results locally. Protect the run directory as you would other research data.

## Run experiments

List the recipes available to the current Python interpreter.

```sh
python3 harness.py --tools
```

The composite-value search and exact coefficient checks use the Python standard library. For additional Python recipes, install the [optional packages](../requirements-optional.txt) in a virtual environment. The pinned versions were tested on Apple Silicon with CPython 3.14.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-optional.txt
python harness.py --tools
```

| Recipe | Operation | Dependency |
|---|---|---|
| `composite` | Find a composite polynomial value and a divisor in an integer interval | Standard library |
| `unimodality` | Test up to 2,048 integer coefficients in ascending degree order for a fall followed by a rise | Standard library |
| `gaussian_ratio` | Multiply Gaussian binomials and require exact division. Check degree, symmetry, sign, value at one and first differences. | Standard library |
| `q_narayana` | Check a box of up to 1,500 parameter triples with exact integer coefficients | Standard library |
| `poly_factor` | Factor an integer polynomial | SymPy |
| `graph` | Compute clique number, triangle count and connectivity | NetworkX |
| `sat` | Check a formula in conjunctive normal form | PySAT |
| `smt` | Solve a bounded integer polynomial equation | Z3 |
| `sage`, `pari`, `wolfram` | Factor an integer | Sage, PARI/GP or Wolfram Engine, installed separately |

For `gaussian_ratio` use `[[[4,2]],[[3,1]]]` to divide the Gaussian binomial G(4,2) by G(3,1). Each list holds up to eight factors with upper index at most 60. The combined degree limit is 1,600.

For `q_narayana` use `[[0,8],[0,8],[0,8]]` for inclusive ranges of m, a and b. Set n = m + a + b and k = a. The recipe checks G(2m,m)G(n,a)G(n,b)/G(n,m), using Gaussian symmetry. Each parameter is at most 30 and n is at most 40. For the recognized arXiv 2505.09821 formula and a nonblind counterexample or experiment route, the director automatically checks this 729-triple box within the experiment allowance. Set `--experiments 0` to disable computation. A violating result gives the parameter values and adjacent coefficients at a fall and a later rise.

The [experiment runner](../math_harness/lab.py) validates inputs and uses fixed operations in a subprocess with a temporary working directory and resource limits. A worker supplies a recipe name and data. Arbitrary worker code is never passed to the interpreter. An unsuccessful finite search cannot prove a universal claim.

## Manage a queue

A queue file contains a JSON array. Exact duplicate entries are removed before dispatch.

```json
["Open questions about graph polynomials", "Extremal questions on bipartite graphs"]
```

```sh
python3 harness.py --live --queue topics.json --name batch01 --cap 20 --tokens 150000
```

The queue shares one campaign budget. Use `--cycles 2` for another pass or `--continuous` to request distinct targets until the budget, time limit or stop condition is reached. The process runs in the foreground. The default delay is ten seconds between active items. Use `--wait` to adjust it.

Three consecutive outcomes of `duplicate`, `skipped` or `uncertain` stop the loop. To request a stop, create `runs/live/batch01.stop` under the default root. Running calls can finish. Remove that marker before resuming. See [resumption rules](credits.md#resume-a-campaign).

## Reuse evidence and tune strategy order

See [reusing prior results](knowledge.md) for offline registration, automatic retrieval and the review evidence trail. Keep the library and original job receipts with the same root.

Workers share a SQLite database for each mode under the run root. Full-text search retrieves complete notes about previous attempts, formal statements, experiments and obstacles. The director requires matching source identifiers or distinctive subject terms in the saved target. Generic quantifiers and conjecture numbers alone do not qualify. It checks source packets before reusing unverified deductions and obstacles. New worker prompts allow up to 900 characters of complete notes initially and 400 on later turns. The controller omits low-priority notes when space is limited. If mandatory context alone exceeds the configured limit, the run pauses. Recheck retrieved material before relying on it. Local reservations coordinate processes sharing the same directory.

To compare strategies, supply representative questions with exact short answers. Keep evaluation material separate from research prompts. The example command launches six workers on a fresh campaign.

```sh
python3 harness.py --live --benchmark calibration.example.json --area graphs --name eval01
python3 harness.py --stats
```

For each area, [calibration](../math_harness/learning.py) compares at least two strategy and prompt combinations on at least three shared questions. The answer key stays outside worker prompts. Higher exact-match accuracy wins, with lower token use breaking ties. A new investigation in the same area uses the resulting order. Existing plans remain fixed. Calibration selects from predefined approaches and leaves model weights unchanged.

See [offline evaluation](evaluation.md) for historical replay, matched comparisons and recommendations based on independent outcomes.

## Record independent reviews

Automated review ends at `human_review`. A separate local command records an independent assessment without launching a worker. Use `verified` only when an independent reviewer has checked the full argument, its correspondence to the source and the novelty of the result. Supply a real review reference. A reviewed search with no verified result can be marked `unsuccessful`. Example commands for two different jobs follow.

```sh
python3 harness.py --record graphs01 --verdict verified --evidence "reviews/graphs01.md" --difficulty 52 --credit direct
python3 harness.py --record graphs02 --verdict unsuccessful --evidence "reviews/graphs02.md" --difficulty 68
python3 harness.py --stats
```

The reference is stored as supplied. The harness cannot authenticate a reviewer or verify the contents of that reference. Only a completed profiled handoff can receive verification credit. Optional `--credit` names one attempted strategy. Optional `--difficulty` is a human rating from 0 to 100. Only strategies with recorded work are eligible. For an unsuccessful assessment, optionally supply `--review-issue correctness`, `novelty`, `scope` or `other`. A novelty objection alone says nothing about the mathematical validity of a proof.

The current verdict is bound to the job, status, target, draft, evidence outputs, prompt hashes, tickets, strategies and applicable Lean receipt. Repeating the command archives the previous assessment in the local `review_history` table before replacing it. Use this only for genuine reassessment. Keep the database and job files together.

A paused job or a damaged handoff cannot earn verification credit. Old labels without this binding remain on disk as historical evidence. They no longer count toward learning or reuse. If all required prompts and hashes exist, an authorized reviewer can reassess and record a fresh verdict. Never fabricate hashes or reconstruct missing evidence to restore credit.

### Import a batch of independent reviews

Run `python3 -B harness.py --root "$ROOT" --evaluate` and locate the job under `data.history`. Use the `review_binding` from the exact archive independently assessed. A null binding means that job lacks reviewable evidence. Keep identifiers and references private.

Prepare a JSON array with 1–100 distinct jobs. This example shows the format only. Replace the placeholder with the saved binding and use the actual review and verdict.

```json
[
  {
    "job": "graphs01",
    "binding": "<review_binding from the assessed archive>",
    "verdict": "unsuccessful",
    "evidence": "reviews/graphs01.md",
    "issue": "scope",
    "difficulty": 52
  }
]
```

```sh
python3 -B harness.py --root "$ROOT" --import-reviews "$PRIVATE/reviews.json"
python3 -B harness.py --root "$ROOT" --evaluate > "$PRIVATE/reviewed.json"
```

The four required fields are `job`, `binding`, `verdict` and `evidence`. Optional `difficulty`, `credit` and `issue` follow the single-review rules. The command locks the jobs, checks each assessment through the same evidence validator as `--record` and commits the entire batch in one transaction. Reimporting identical assessments leaves them unchanged. A stale binding, duplicate job, invalid entry or conflicting verdict cancels the batch. Use `--record` for an intentional reassessment. Successful imports enter the existing review, calibration and reuse paths. No worker is launched.

### Read discovery costs

For automatic jobs `usage.json` separates `discovery_calls` and `investigation_calls`. `call_limit` is the investigation allowance and `campaign_call_limit` is the effective combined limit. `assessments_by_size` groups actual batch costs by the number of leads supplied. Separate fresh rounds from retries and pool clearances from new candidates.

The `discovery` section in `--stats` groups staged investigations by scope and profile. Use `by_profile_and_scope` to compare like requests. Each job contributes one current record across retries. Costs count all discovery launches through the first literature decision, including skips, failed calls and repairs. `usd_per_clearance` divides total discovery spending by the number that cleared initial literature review. It is `null` when none cleared or any charge is incomplete. Candidate validity, duplicate and repair counts, retries per 100 scouts, observed query repetition and meter coverage help explain that ratio. Unknown telemetry and historical jobs without these records cannot establish savings.

The `research` section in `--stats` covers completed profiled proof searches. It groups outcomes by field, profile, difficulty band, status and review verdict. The success rate uses reviewed searches only. Cost means include only fully priced investigations. Verified results per dollar use all searches in the group and require complete, nonzero combined cost. The broader API ledger also includes scouting, skips, pauses and older jobs.

Strategy reports group attempts by problem family. Credit rates use reviewed unsuccessful searches and verified searches with an attributed strategy. The prediction report compares estimated and human-rated scores using mean absolute error and agreement on the difficulty band. Small or selectively reviewed samples can mislead.

Live calibration excludes targets with multiple current reviewed observations, including aliases and conflicting ratings. After three distinct human-rated questions in a field, new estimates use the average difference between human ratings and raw scores, rounded and limited to ten points in either direction. Within a field, families with at least three reviewed targets receive a ranking adjustment of up to 2.5 points based on their success rate with one added success and one added failure. The family adjustment cannot move a candidate between bands. The director saves the adjustments before scouting so retries and continuations keep the original selection. Benchmark-based strategy ordering remains separate.

## Finite series experiments

The director selects relevant tools using the target, branch task and proposed next step. `series_inverse` accepts a prime from 2 to 97 and coefficients in ascending degree through degree 1 to 256. The constant must vanish and the linear term must be a unit. The recipe solves `C(T(X)) = X` by triangular elimination through the supplied degree. `digit_inverse` takes a prime from 5 to 97 and a degree through 256. It builds the base-p digit sums directly, tests the indicated residue interval, and reports counts, adjacent coefficients where available and the first violation.

For a [digit-sum series reversion question about zeros](proof-search.md#recognize-mathematical-structure), an eligible experiment or counterexample branch can start with p = 7 through degree 96. The receipt consumes one experiment slot, is reused on replay and stays out of blind prompts. A finite interval cannot establish a universal claim.
