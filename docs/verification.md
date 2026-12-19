# Verification and testing

[Overview](../README.md) · [Run guide](running.md) · [Test results](../evidence/tests.txt)

## What the tests establish

The suite uses scripted model responses to exercise the director and scheduler without sending prompts to a paid provider. The computations and Lean checks use installed tools. The results establish how the software handles the test cases. They do not measure success on open conjectures.

| Capability | Verified behavior | Regression test |
|---|---|---|
| Context and historical reuse | Versioned URL aliases, sibling isolation, changed evidence, scout examples, counted repetitions, role coverage and frozen replay | [Context tests](../tests/test_context.py) |
| Candidate and source review | Erey Question 4.1, implicit versus explicit prior answers, missing evidence, replay, candidate isolation and single-worker openings | [Source review tests](../tests/test_implications.py) |
| Public passages | Late Problem 58 disclosure, duplicate aliases, version conflicts, missing comparisons, sibling subparts and unchanged review limits | [Passage tests](../tests/test_passages.py) and [bounded renewals](../tests/test_continuation.py) |
| Reporting | Shared costs and stop reasons, missing ledgers, stale diagnoses, damaged receipt fallback, evaluation redaction and live import boundaries | [Reporting tests](../tests/test_reporting.py) |
| Literature pipeline | Version and subpart identity, identical titles, equivalent queries, conflicting cache hits, historical policies, refresh titles for unranked citations, bounded excerpts, fallback enforcement and tamper detection | [Clearance tests](../tests/test_clearance.py) |
| Orchestration | Phase 10 prompt identity, zero-launch replay, invalid fresh and cached outputs, changed targets and approvals, pause accounting and direct import cycles | [Lifecycle tests](../tests/test_orchestration.py) |
| Mathematical routing | Renamed targets, mixed domains, finite answers, invalid inputs, experiment limits and cached receipts | [Domain tests](../tests/test_structures.py) and [benchmark](../evidence/domains.json) |
| Screening and spending | Query replay with outages, qualifiers, subpart filtering, review holds, cost discrepancies, reranking and experiment routing | [Reliability tests](../tests/test_reliability.py) and [retrieval results](../evidence/retrieval.json) |
| Mathematical integrity | Corrected inequalities reach referees, aliases share reservations, tampering removes verification credit, dissent blocks formal imports and synthetic handoffs stay isolated | [Integration tests](../tests/test_integrity.py) |
| Empirical optimization | Early round changes, missing receipts, atomic review imports, whole-request comparisons, held-out strategy tests and budget safeguards | [Optimization tests](../tests/test_optimization.py) |
| Empirical evaluation | Read-only replay, review integrity, held-out difficulty, explicit strategy credit, missing measurements and matched revisions | [Evaluation tests](../tests/test_evaluation.py) and [novelty results](../evidence/novelty.json) |
| Modular Lean | Graph validation, guarded dispatch, independent specification rejection, real definition and lemma repairs, source reuse and tamper detection | [Project tests](../tests/test_modular.py) |
| Offline supervision | Active and saved summaries, chained deltas, incomplete parent telemetry, repetition, draft integrity, reproducible bundles and altered Lean logs | [Supervision tests](../tests/test_supervision.py), `test_real_lean` |
| Branch scheduling | Reproducible priority scores, partial batch recovery, parent return capacity, quarantines, scoped exclusions and unavailable experiments | [Scheduling tests](../tests/test_scheduling.py) |
| Proof allocation | Scripted briefs, focused follow-ups, counterexample checks, graph integrity, lemma return capacity and ranking | [Planning tests](../tests/test_planning.py) |
| Literature validation | Sanitized #1082(i) rerun, sibling claims, missing references, nine supplementary findings, ambiguous sources, receipt replay and handoff integrity | [Comparison tests](../tests/test_literature.py) |
| Knowledge reuse | The Merta example reaches both priority reviews. Uncompared results, conflicting scope, changed evidence and invalid receipts fail closed. | [Knowledge tests](../tests/test_knowledge.py) |
| Numbered subparts | A sibling Lean claim reaches review, a matching claim blocks, and a scout cannot change or drop the requested part. | `test_exact_sibling_reaches_review_but_same_part_stops`, `test_exact_subpart_cannot_be_dropped_or_switched`, `test_subpart_scope_does_not_transfer` |
| Proof history | Shared briefs, credited inputs and unreviewed alternatives retain ticket links. Altered output fails offline replay. | `test_proof_history` |
| Review scheduling | A barrier verifies real overlap. A veto prevents integration. Resource guards select serial review. | `test_rank_and_parallel`, `test_veto_and_guards` |
| Public passages | Late Problem 58 disclosure, duplicate aliases, version conflicts, missing comparisons, sibling subparts and unchanged review limits | [Passage tests](../tests/test_passages.py) and [bounded renewals](../tests/test_continuation.py) |
| Reporting | Mixed jobs, unknown prices, overlapping intervals and pauses retain separate scopes. | `test_accounting_and_active_time`, `test_pause_report` |
| Literature | Two graph-power claims, restricted and ambiguous variants, metadata reuse and format errors exercise local screening. | `test_graph_deposit_scope`, `test_reuse_and_failures` |
| Series inversion | Exact small inverses, invalid primes and automatic digit-sum checks use finite coefficients. | `test_formal_series_and_recipe_selection` |
| Open-ended search | A scripted branch passes attempt 100. Each profile rotates stalled strategies without changing the selected target. | `test_breaks_past_100_and_caches`, `test_all_profiles_rotate_then_stop_without_rediscovery` |
| Search recovery | A capped investigation resumes without a second discovery pass. Missing proof packets block relaunch. | `test_explicit_guard_and_resume`, `test_lost_solver_packet_cannot_trigger_repurchase` |
| Renewals | An expired clearance is rechecked. A usage guard requires explicit authorization after a reset. | `test_renewal_conflict_stops_before_dispatch`, `test_new_meter_window_requires_expiry_and_explicit_opt_in` |
| Proof consistency | Withdrawn results stay out of downstream evidence. An inconsistent repair stops before review. | `test_withdrawn_never_reaches_notes_or_review`, `test_inconsistent_repair_ends_review` |
| Coordination | Provisional findings cross branches only after a batch. Blind workers remain isolated. | `test_cross_branch_link_and_resume`, `test_blind_isolation` |
| Automatic lemmas and budgets | A child returns to its parent. Adaptive attempts require useful progress and review capacity. | `test_automatic_lemma_returns_to_parent`, `test_adaptive_extra_reserves_reviews` |
| Exact coefficients | A 1,331-triple box passes finite checks. Inexact division is rejected. | `test_exact_polynomials` |
| Historical jobs | Old workers replay unchanged before new continuation prompts use screened evidence. | `test_legacy_continuation_screens_old_evidence` |
| Dynamic subagents | A worker delegates a lemma, its child delegates again, and dependent workers receive completed results. | `test_decomposition_recursive` |
| Parallel exploration | Four simultaneous workers enter a synchronization barrier with distinct direct, counterexample, algebra and experiment assignments. | `test_four_strategy_dispatch` |
| Lean verification | The compiler rejects an invalid proof. A scripted correction passes compilation, the axiom audit and both kernel checks. | `test_real_lean` |
| Persistent memory | A later investigation retrieves a related note written by a previous run and includes it in a worker prompt. | `test_memory_in_next_investigation` |
| Computational experiments | The standard library finds a composite witness. Optional tests cover factoring, graph properties, SAT and bounded integer equations. | `test_fixed_recipes` |
| Proof search and backtracking | A failed prerequisite prunes a dependent lemma. The parent receives the failure and tries another argument. | `test_return_to_parent_after_failure` |
| Adaptive allocation | When two partial branches compete for the final solver slot, the scheduler selects the higher-priority branch. | `test_priority_allocates_last_solver_slot` |
| Difficulty selection | The director ranks candidates for each profile, preserves an exact request and skips an empty band. | `test_ranking_and_boundaries`, `test_exact_question_preserved`, `test_no_match_stops_before_review` |
| Discovery recovery | A malformed sibling can be dropped. Conflicting identities are quarantined. A repair obeys the launch cap and cannot invent a new source. | `test_batch_assessment_salvages_good_sibling`, `test_no_fabricated_link_or_second_repair`, `test_repair_respects_cap` |
| Query reuse | Expired or altered entries are bypassed, failed searches can be retried and the final screen fetches independently. | `test_query_cache_expiry_integrity_and_independent_refresh`, `test_no_cache_for_unavailable_services` |
| Metering | Saturation is reported as unknown. Discovery cost per clearance includes skips. | `test_skip_included_in_clearance_cost_and_meter` |
| Progress monitoring | Branches with common obstacles stop while an independent productive branch continues. | `test_productive_sibling_survives` |
| Five-hour guard | Reset jitter across resumes, bounded confirmation, rejected samples, expired windows, concurrent reservations and active-worker stops | [Meter tests](../tests/test_budgets.py) |
| Spending controls | Parallel attempts share dollar reservations, count search charges and retain guard settings on resume. | `test_concurrent_cost_reservations_and_missing_charges`, `test_tight_cost_guard_then_explicit_increase` |
| Outcome learning | Independent labels calibrate new work in the same field. Replaying an old run preserves its ranking. | `test_only_human_labels_change_calibration` |
| Strategy calibration | A labeled benchmark changes the strategy and prompt used in the next investigation in the same area. | `test_calibration_changes_next_investigation` |

The [search scheduler](../math_harness/search.py) uses a bounded best-first heuristic. It considers progress on child tasks, experiment history, estimated difficulty, previous attempts, outstanding dependencies and token use. Backtracking operates on tasks and their dependency states. The scheduler does not enumerate every possible proof.

## Run the suite

```sh
python3 -m unittest -v
python3 audit_costs.py
python3 replay.py
python3 -B harness.py --novelty-benchmark
python3 -B harness.py --retrieval-benchmark
python3 -B harness.py --domain-benchmark
```

The [regression suite](../tests/test_harness.py) skips the real Lean tests unless `LEAN_BIN` is set. Optional Python recipes run when their dependencies are installed. The recorded run used all four optional computation libraries. It did not contact a live model provider or test Linux isolation, Mathlib, Sage, PARI/GP or Wolfram Engine.

The [automatic discovery tests](../tests/test_pursuit.py) exercise strategy rotation, out-of-band carryover, a fresh pool check, multiple initial literature decisions, continuation, cumulative launch limits, profile widths and stagnation. A scripted Economy run reaches a sixth fresh round with `--until-selected` and an increased discovery allowance. These cases demonstrate control flow. Real clearance rates and cost savings require live matched trials.

The [discovery tests](../tests/test_discovery.py) use simulated scout, assessor, repair and reviewer responses. They cover local replay, field diagnostics, duplicate conflicts, partial histories, explicit exclusions, query redaction and budgeted recovery. Compare matched live runs by profile and scope before estimating savings. Record invalid acceptances against independently checked cases, include all missed targets in costs and report the fraction of interpretable meter readings.

The [novelty tests](../tests/test_novelty.py) simulate scholarly and GitHub responses, including versioned Hexagon claims, bounded UTF-8 queries and incomplete supplemental coverage. They cover worker permissions, statement identifiers, abstract delivery, restricted results, version history, local document extraction and access failures. They check that a likely prior claim can stop a live investigation before any model launch, missing coverage receives explicit review and later discoveries block handoff. See [screening for earlier solutions](novelty.md).

The [profile tests](../tests/test_profiles.py) use local substitutes for models, account readings and public indexes. They verify the decision rules. Predictive accuracy and the savings from early stopping require independently reviewed research data.

The [credit policy tests](../tests/test_credit_policy.py) check shared review reserves, the exact message size at dispatch, automatic discovery boundaries, prompt contracts and repeated registry queries. See the [offline measurements](credits.md#offline-dispatch-audit).

The [budget tests](../tests/test_budgets.py) cover cache weighting, raw token accounting, concurrent launches, resumption, missing readings, resets and interruption of an active process. They use simulated account readings.

The [API cost tests](../tests/test_costs.py) use recorded token totals and simulated search events to verify pricing, duplicate detection, interrupted launches, queue totals, historical ledgers and resumption. They check the standard API estimate independently of any provider invoice.

The dispatch audit measures worker launches and prompt sizes. The offline replay checks the packaged resource hashes, verifies the Brown–Mol example against its saved output, runs the strong six-cycle calculations and reapplies the screening rules. The snapshot contains 181 candidates. Eight conflict with recorded claims, leaving 173 for further review. This count says nothing about their current status. Compare [replay results](../evidence/replay.json) and [resource hashes](../evidence/inventory.json).

## Stabilization comparison

[Scripted discovery results](../evidence/discovery.json) compare the same four primary statements and ratings against `4f990fd`. Run `python3 -B - < tests/discovery_benchmark.py` in each checkout using the new script as input. The [stabilization tests](../tests/test_stabilization.py) also cover conflicting leads, known difficulty, changed evidence, expiry, interruption, corruption and loss of routing credit after a prior verdict.

| Observation | Before | After |
|---|---:|---:|
| Scout launches | 4 | 4 |
| Assessment launches | 4 | 3 |
| Separate lead receipts before assessment | 4 | 0 |
| Independent intake reviews | 1 | 1 |
| Proof workers | 2 | 2 |

Both runs selected the fourth target and ended partial. The selected question still received a public screen. The number of lead receipts is not a billable search count. The comparison holds scout output fixed and cannot measure live discovery yield.

Read-only evaluation of 13 historical jobs matched 13 ledgers. The evaluator reconstructed 44 rounds compared with 13 previously. One interrupted round remained unavailable. Only the round histories of two jobs changed in replay. Five costs were incomplete, four raw attempts were unavailable and there were no independently reviewed matched outcomes. The standard dispatch and recovery probes retained their baseline results.

Production grew by 508 lines across the same 63 package modules with no new direct mutual imports. Shared decisions cover review rejection, progress, scope for continuation, profile routing and accounting. The historical contracts remain available for replay.

### Measuring live effectiveness

Keep the revision fixed across an initial sample of five to ten separately authorized investigations. Separate fresh automatic discovery, fixed topics and bounded versus open-ended searches. Match model, profile, scope, limits and pricing before comparing spend. Retain unsuccessful requests. Report discovery cost per clearance across the whole cohort, fraction reaching proof, subsequent prior verdicts, cost per supported deduction and independently verified results. Compare progress through five Economy attempts with subsequent work where available. A handoff alone is not a verification label.

For comparable Economy discovery, track the proposed targets of two leads per scout, 40% eligibility, two candidates per assessment when available, at most ten recorded web actions per completed scout and at most $2 per eligible lead. These are aggregate evaluation goals. They must never force padding, early termination or weaker verification. Review repeated failures together. Investigate integrity, authorization or evidence loss immediately.

## Phase 20 recovery comparison

Run `python3 -B - < tests/recovery_benchmark.py` in this checkout. For the baseline, run the same command from Phase 18 (`36c240a`) with the input path pointing to the current script. Compare the [scripted results](../evidence/recovery.json) and [recovery tests](../tests/test_recovery.py). The comparison includes Phase 19 passage selection.

| Scenario | Phase 18 | Phase 20 |
|---|---|---|
| Late Problem 58 passage | Missed | Surfaced for comparison |
| Unexpected method vocabulary | Partial after 3 launches | Human review after 9 |
| Rejected first draft | Blocked after 4 | Human review after 9 |
| Shared obstacle with distinct reasoning | Partial after 4 | Partial after 5 |
| Identical reasoning or withdrawal | Partial after 4 or 3 respectively | Unchanged |

No scripted case repeated a paid step. Human review indicates a candidate awaiting assessment. Recovery can use more of the authorized budget even without producing a candidate. The standard dispatch audit and the 18 domain, 64 novelty and 10 retrieval cases retained their baseline results. Read-only comparison of ten historical jobs found matching ledgers and no replay changes. Two costs were incomplete and there were no independently reviewed matched pairs. These checks cannot establish a live solve rate, novelty error rate or the target of at most 2% median discovery cost growth.

## Phase 9 comparison

Run `python3 -B -m tests.compare_phases` from a Git checkout containing [the frozen Phase 9 commit](https://github.com/aggie7375/math-harness/commit/34c5db0acbe7afe9913b7bacb1ca8d7fa34391f4). The [comparison](../tests/compare_phases.py) reads historical blobs as data and runs today's offline benchmarks and scripted dispatch audit. It exits with an error for any changed benchmark result, scenario, status, step set, launch or cache count, or an increase in any scenario's prompt bytes. For retrieval it checks the full current snapshot, then separates the added Hexagon query counts to check the original per-case counts and every outcome against Phase 9. Review any differences before updating a baseline. The regular suite works without Git history.

### Phase 18 results

The [recorded comparison](../evidence/simplification.json) shows fewer direct dependencies and smaller individual modules. Total source size grew by 1,707 lines. The proposed 13,000–14,500 line target remains unmet. The package has 61 modules, up from 45. These figures measure structure and size separately.

| Measure | Phase 9 | Phase 18 |
|---|---:|---:|
| Core Python lines | 16,159 | 17,866 |
| Largest core file | 1,641 | 878 |
| Director lines | 1,641 | 401 |
| Direct package dependencies of the director | 28 | 16 |
| Mutual import pairs | 4 | 0 |
| Regression tests | 301 | 359 |
| Scripted launches across eight cases | 54 | 54 |
| Cache hits | 12 | 12 |
| New prompt bytes | 165,921 | 153,965 |

Core counts cover the top-level Python modules in `math_harness/` plus `harness.py` and `replay.py`, including comments and blank lines. Import counts include local imports inside functions. Mutual pairs measure direct two-way imports only.

The eight cases cover prior work, clean review, repair, full venue context, cached replay, duplicate detection, wide search and guided search. The 7.2% reduction in prompt bytes does not measure token charges or live credits. All 64 labeled novelty decisions, 18 routing cases, eight exact answers and 10 offline retrieval cases retained their recorded results. These fixtures cannot establish live recall or solve rates.

For a private replay, use the [evaluation guide](evaluation.md#capture-a-baseline) to evaluate the same read-only history with both revisions. Check archive identities and exclusions before comparing decisions. Replaying a saved job cannot supply a fresh matched pair or independent verdict.

[Knowledge tests](../tests/test_knowledge.py) exercise the Merta follow-up using a sanitized prior result. [Series tests](../tests/test_research.py) cover exact inversion. [Literature tests](../tests/test_literature.py) and [subpart tests](../tests/test_novelty.py) distinguish a neighboring solution from a comparison error. [Pause and cache tests](../tests/test_harness.py) exercise recovery and rejection of changed receipts.

## Verify a Lean proof

Use a Lean 4 toolchain containing `lean`, `leanchecker`, `leanexport` and `lean4lean`. The recorded run used Lean 4.35.0 on macOS. The harness requires sandbox-exec on macOS or bubblewrap with working namespaces on Linux. Verification pauses if isolation is unavailable.

```sh
export LEAN_BIN="/absolute/path/to/lean-toolchain/bin"
python3 harness.py --demo --lean --name lean-demo
python3 -m unittest -v
```

The demo uses the Lean standard library. For Mathlib, pass `--project /path/to/project` and a matching toolchain. The project and its dependencies must already be built and trusted. No project setup or dependency installation runs during verification.

Choose [modular Lean](modular-lean.md) for a multi-file development with specification review and verified dependencies. The original [`--lean` workflow](../math_harness/formal.py) accepts one closed proposition and a tactic proof.

1. **Compile.** The controller creates a theorem named `HarnessResult` and treats warnings as errors. A failed compilation can trigger a repair. The proposition must remain unchanged.
2. **Inspect dependencies.** A separate Lean file prints the theorem's type and transitive axioms. Only `propext`, `Classical.choice` and `Quot.sound` are allowed.
3. **Replay.** The bundled Lean checker replays the compiled module. The exporter then serializes the declaration for a separate Lean4Lean check.
4. **Compare statements.** A fresh worker compares the compiled type with the intended answer, including domains, quantifiers, encodings and the direction of implication. A mismatch stops the handoff.

Inspect [the example declaration](../evidence/Candidate.lean) and [its verification record](../evidence/lean.json). The kernel checks concern the formal proposition. A human should still check whether it expresses the intended mathematics and whether the source and attribution are accurate.

## Investigation lifecycle

The [persistence tests](../tests/test_persistence.py) cover single-manifest replay, legacy markers and experiment versions, altered contracts and plans, missing solver receipts and rehashed replacements. They compare original files across replay and check that damaged checkpoints cause no worker launches. The [state guide](running.md#saved-investigation-state) identifies the owner of each saved fact.

[Configuration](../math_harness/config.py) validates settings, creates the campaign budget and checks the saved configuration before execution. The [director](../math_harness/director.py) sequences the investigation. Its in-memory `Run.stage` describes the current work. Use the saved outcome and pause records for supervision. Existing jobs require no migration.

| Stage | Required evidence and decision |
|---|---|
| `selected` | Freeze the identity, exact statement and primary source. Keep the identity lock through review and investigation. |
| `literature_screening` | Apply the source and comparison rules for the job version. A pinned resume verifies the original checkpoint and reapplies the applicable comparison rules. Automatic discovery may try another candidate after a veto. |
| `cleared` | Require a clear priority receipt with a valid output hash. Bind the review step and accepted assessment to the frozen question. Recheck that binding before opening the proof tree. |
| `proof_search` | Allocate work within the remaining search and campaign limits. Withhold inconsistent drafts. A continuing campaign can return here after a failed review. |
| `candidate_review` | Bind the draft and two passing opinions to the same review. Repairs require fresh approvals and room for downstream checks. Recheck the evidence, refresh the literature and require the integrator to return `ready`. |
| `formal_verification` | When requested, enforce the Lean budget and verification checks above. A failed proof or statement comparison stops the handoff. |
| `human_review` | Record the approved handoff for inspection. The demo retains the outcome `demo_complete`. |

[Target selection](../math_harness/pursuit.py) freezes calibration for fixed and automatic requests. [Routing](../math_harness/routing.py) builds new search plans and checks blind independence before launch and again against the loaded plan. [Review](../math_harness/reviews.py) checks original and repaired drafts for inconsistencies and coordinates both opinions. The director still checks the approved digest before handoff.

[Prompt construction](../math_harness/prompts.py) produces the message, schema, route and cache key without launching a worker. [Dispatch](../math_harness/dispatch.py) validates cached evidence before reuse. Fresh work passes the stop, renewal and telemetry checks and reserves a ticket through [Budget](../math_harness/budget.py). Accounting closes the ticket even if the worker fails validation. Discovery retains its repair path, and the literature gate still examines saved assessments before search.

[Completion](../math_harness/completion.py) writes the dossier, results and status for a terminal decision. An interrupted session records its reason in `pause.json` and preserves the original error. Both paths save usage and performance reports. A successful retry archives the previous pause. Incompatible settings fail before a session starts, preserving the saved job.

## Evidence and mathematical judgment

Before recording a live `human_review` status, the director asks [Archive](../math_harness/integrity.py) to reconstruct the proposed handoff from disk using the current launch ledger. This check runs locally. It compares saved receipts with the current run, checks the selection and frozen target, and requires a surviving draft source after initial clearance and before both reviews. It also verifies that each opinion was given separately on the same draft, the final literature refresh covers the claim and boundary, and integration used those exact opinions. A mismatch stops the handoff and preserves the charges. Simulation cannot earn independent acceptance.

| What the harness checks | What still requires mathematical judgment |
|---|---|
| Receipt hashes, selection, target and campaign accounting | Whether the argument proves the claim under all hypotheses |
| Required comparison IDs, supplied sources and fallback queries | Whether an earlier theorem implies the result or the search was adequate |
| Proof provenance, quarantine, reviewer roles, paired approvals and vetoes | Whether deductions are sound and a proposed counterexample satisfies every assumption |
| Lean source, frozen proposition, dependency graph, axiom audit and kernel replay logs | Whether the formal statement expresses the intended theorem |

The same archive supplies independent review ingestion, reviewed knowledge, proof export, historical evaluation and Lean dependency admission. It checks feedback against the evidence it originally covered. Unreviewed candidates remain available for private inspection and eligible formal recompilation. Only a current `verified` verdict can promote an investigation into reviewed knowledge. Unbound or unsuccessful verdicts withhold the candidate. Historical evaluation can still count the investigation and its spend.

Saved Lean checks establish what ran on the recorded source. Offline reconstruction checks receipts and logs without running a compiler. New formal imports rebuild the admitted source under the requested environment. The [verification regressions](../tests/test_verification.py) exercise damaged evidence, changed selections, independent opinions and the distinction between candidate and accepted result.

## Read the outcome

| Status | Interpretation |
|---|---|
| `skipped`, `prior`, `duplicate`, `uncertain` | Selection or source review stopped the investigation. Check the recorded reason. |
| `partial`, `stalled` | The investigation did not establish a complete answer. Inspect remaining obligations in the search tree. |
| `blocked`, `hold` | A review objection or integration concern remains. |
| `lean_blocked`, `lean_mismatch` | Formal verification could not finish or a reviewer found a statement mismatch. |
| `human_review` | An internal candidate is ready for inspection. Check the Lean field separately because formalization is optional. |
| `demo_complete`, `evaluated` | The offline exercise or calibration finished. |

An interrupted run may have a `pause.json` file instead of a final outcome. Resolve the recorded cause before resuming.
