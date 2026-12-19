# Budgets and usage

[Overview](../README.md) · [Run guide](running.md) · [Dispatch measurements](../evidence/dispatch.json)

Start with the default `economy` profile. The following command previews limits without launching a worker.

```sh
python3 harness.py --plan --topic "Open questions in graph theory"
```

**A launch cap is a hard count of worker processes. A token allowance is an estimate.** One worker can make several inference or search requests. Usage arrives after execution, so active calls can exceed the remaining token allowance. Set provider spending limits separately if you need a fixed monetary ceiling.

## How a launch is authorized

[Budget](../math_harness/budget.py) owns the route prices, campaign limits and remaining review steps. The scheduler uses `slots` to size work and `authorize` to price a proposed route or batch in order. The result is a forecast. A saved batch cannot spend an earlier forecast.

Before dispatch, `begin` checks the optional account window and deadline, then checks the ledger inside a SQLite write transaction. It includes pending siblings, the actual message reservation and one shared allowance for the remaining reviews. A large prompt can therefore stop a launch even after a successful forecast. A fresh automatic scout must also leave room for assessment and initial clearance. A saved response bypasses fresh dispatch.

[Accounting](../math_harness/accounting.py) settles the ticket from telemetry or retains the reservation when measurements are missing. [Reconciliation](../math_harness/ledger.py) compares receipts with the ledger. [Performance reports](../math_harness/performance.py) summarize the evidence. Standalone budget clients can still reserve individual calls. Attaching a budget to a run activates the investigation review path.

## Choose a profile

| Profile | Target difficulty | Concurrent workers | Strategies | Solver launches | Depth | Draft repairs | Investigation launches |
|---|---:|---:|---:|---:|---:|---:|---:|
| `economy` | 0–35 | 2 | 2 | 5 | 2 | 1 | 12 |
| `balanced` | 36–65 | 3 | 3 | 8 | 2 | 1 | 18 |
| `intensive` | 66–100 | 4 | 4 | 14 | 3 | 2 | 32 |

Profiles control [target selection](running.md#how-target-selection-works) and search structure. New campaigns have no default token, API dollar or five-hour ceiling. The harness keeps accounting even with the spending guards disabled. The account meter is read only when requested. The wall clock, search limits and launch count remain in force.

### Automatic discovery spending

The `controls` section in a new preview and usage report distinguishes guarded account usage, measurement only and no meter. `--measure-usage` observes changes. `--usage-cap N` activates the account guard. Concurrent account use and reporting lag can affect readings. API estimates enforce a spending guard only with `--cost-cap`. A null solver ceiling means open-ended search within other guards.

The **Input tokens by role** table in `performance.md` and `context_by_role` in regenerated usage data show job-level measured launches, total launches, measured uncached and cached input and mean uncached tokens per measured launch. The mean excludes partial streams and missing counters. Zero measured launches means unknown usage. Cache writes are excluded from both columns. Compare like roles, models, batch sizes and tasks alongside `yield_metrics.reused_difficulty`, eligibility and clearance. A skipped lead in a batch may save input while the batch still needs an assessor. Neither token reductions nor replay decisions establish account savings.

The performance report lists remaining launch headroom and required review calls. When accounting is complete the discovery projection scales observed mean cost to the discovery ceiling. This estimate includes expenditure so far. It cannot predict clearance or reserve account points.

| Profile | Fresh rounds | Leads per round | Discovery launches | Investigation launches | Combined maximum |
|---|---:|---:|---:|---:|---:|
| Economy | 5 | 3 | 10 | 12 | 22 |
| Balanced | 8 | 4 | 16 | 18 | 34 |
| Intensive | 12 | 5 | 24 | 32 | 56 |

Automatic discovery starts with `--profile` and an optional `--area`. Scouts, batched assessments, one optional discovery repair and initial literature reviews draw from the discovery allowance. Proof workers, synthesis, referees, draft repairs, final refresh, integration and formalization share the investigation allowance. A failed launch counts. Replaying a saved response is free. The solver limit covers the proof tree and all descendants.

Round counts are ceilings. A new scout requires room for a scout, assessor and reviewer. The controller also reserves capacity for at least one solver and four review launches, with an extra solver for blind work and either two launches for `--lean` or four for [`--lean-modules`](modular-lean.md). This reservation applies to launch counts and the token reservation floor. It cannot guarantee the investigation fits the remaining dollar, account or time limits. Every initial review draws a launch. Some campaigns reach a spending limit before their last possible round.

An explicit `--cap` is a hard combined ceiling across both stages. The product of rounds and leads describes the largest fresh shortlist across rounds, regardless of how many actually pass screening. `--until-selected` removes only the round limit. Preview the effective limits before committing credits.

```sh
python3 harness.py --plan --profile economy --until-selected --discovery-cap 14 --investigation-cap 12 --cap 24
```

With an explicit `--topic`, `--slice` or `--queue`, the profile's investigation limit covers all stages together by default. A specific question uses a combined scout after its preliminary screen. Use `--cap 2` to limit a specific run to two launches. A discovery repair can take one of those slots. All modes share optional campaign spending guards across stages.

## Open-ended spending

`--until-solved` is opt-in. For automatic discovery the profile's discovery allowance stays in place. For a specific `--topic` the director performs one selection pass. The profile determines the starting scale of proof search. It imposes no total solver, draft repair, Lean repair, investigation launch or wall-time limit in this mode. A plan shows `null` for absent ceilings. An explicit combined launch limit can still constrain every stage.

```sh
python3 -B harness.py --plan --profile economy --until-solved --cost-cap 10
python3 -B harness.py --plan --profile balanced --until-solved --investigation-cap 40 --seconds 7200
python3 -B harness.py --plan --profile intensive --until-selected --until-solved --cap 80 --usage-cap 15
```

Use `--cap` for a cumulative combined launch ceiling and `--investigation-cap` for post-clearance launches in automatic discovery. `--tokens` and `--cost-cap` remain cumulative. `--seconds` limits one invocation. The controller reserves four launches for review, plus two for single-declaration Lean or four for modular Lean, before a solver batch. Repeated reviews, repairs, source renewals and web searches can increase costs. Stagnation checks are heuristics and cannot impose a spending ceiling.

Track `usage.json` → `until_solved` and `until-solved.json` alongside the standard cost breakdown. The [run guide](running.md#open-ended-proof-search) describes pauses, reviews and strategy rotation.

For end-to-end estimates, [include measured parent activity](supervision.md#include-parent-usage) separately from the worker ledger.

## Guard estimated API cost

```sh
python3 harness.py --plan --profile intensive --model gpt-6.3-astra --cost-cap 10
python3 harness.py --live --profile intensive --model gpt-6.3-astra --cost-cap 10 --name deep01
```

`--cost-cap` accepts a positive USD amount. The guard counts the campaign's existing API estimates, including completed web calls, and reserves funds for concurrent workers in one SQLite transaction. If the next reservation would exceed the target, dispatch pauses. Resume with a higher cumulative amount if appropriate. A saved guard cannot be silently dropped.

The reservation uses the token reservation floor or a larger prompt-based estimate. Weighted units use the Astra output rate. Raw units use the selected model's output rate. Web-enabled roles reserve one additional search fee. With the default 8,000-unit floor, an Astra worker reserves at least $0.32, or $0.33 with search. The final reported usage replaces the reservation and can include many searches. Running workers can overrun the estimate. Set a provider-side limit if you need an enforceable billing ceiling.

Use a [priced model](#rates-and-assumptions). With no routes or model specified, the guard tries to resolve the Codex default before starting. Unpriced routes, missing prior cost data and unfinished reservations from an earlier invocation block guarded dispatch. Check `cost_guard` in `usage.json` for the remaining estimate. A negative balance indicates an overrun. The dollar target is independent of subscription usage.

### Reserve the cost of review

The plan reports `review_reserve_usd` for the referee, independent checker, literature refresh and integration. It adds two calls for single-declaration Lean or four for modular Lean. With 8,000 weighted units per role at Astra rates, these floors are $1.30, $1.94 and $2.58 respectively. The written review includes two search fees. A missing price produces a null plan estimate. The reserve is a projection and is never charged as a launch.

Under `--cost-cap`, a fresh automatic scout also protects assessment, initial clearance and a first solver attempt, plus a blind worker when required. Before saving a fresh batch the scheduler narrows it to an affordable prefix in priority order. A complete candidate can bypass optional synthesis if the reserve would be consumed. Repairs must leave room for another review. The atomic launch check counts settled estimates, concurrent holds, the current prompt reservation and one shared allowance for remaining mandatory calls. The allowance shrinks as review steps complete. Cached responses need no new reservation.

Inspect `usage.json` → `cost_guard.review_reserve_usd` for the full review estimate. Future prompt lengths, extra searches, unsuccessful reviews, renewed clearance and repeated Lean repairs are unknown. A successful check cannot guarantee completion under a cap. Call, token and account guards remain independent.

## Monitor the five-hour window

Use a Codex CLI signed in through ChatGPT with a five-hour usage window. Previewing the plan does not contact the account.

```sh
python3 harness.py --live --name graph01 --area graphs \
  --topic "Open problems on roots of graph polynomials" \
  --profile economy --model gpt-6.3-astra --usage-cap 15
```

`--usage-cap` accepts **2–100 additional percentage points**. Starting at 30% used with a cap of 15 sets a ceiling of 45% used. The ceiling never exceeds 100%. The campaign shares one baseline across workers, queued targets and restarts.

The controller reads the Codex account meter through the local app server before and after each launch and polls roughly every five seconds during execution. It leaves one point for reporting delays and requires another point for each active or proposed worker. At one point below the ceiling it stops active worker processes. A delayed meter update or a request already in progress can still exceed the target. A stopped worker may have consumed usage even if its token report is missing.

With `--usage-cap`, reset times may vary by up to two seconds in either direction from the **original** reset time. Both timestamps must still be in the future. The accepted usage must stay level or rise. This tolerance never moves the baseline, reset deadline or ceiling, including after a restart.

For a larger reset discrepancy or a drop in usage, the guard makes at most one immediate local meter reread. It checks the same saved window and last accepted usage again. It skips the reread if either reading leaves too little headroom for the proposed launch or reaches the active stop threshold. A confirmed reading still goes through the normal spending checks. Expired, malformed or unavailable readings and persistent inconsistencies pause work. No worker is launched to confirm a reading.

For diagnosis, inspect the private campaign `*.window.json` file. New accepted samples include `observed_reset`. The optional `rejected` list records the event, time, reason and available finite numeric readings separately from accepted samples. Rejected readings never count as measured usage. A failed meter check can leave the last saved percentage stale. Keep the original file when resuming. A new window still requires expiry and explicit authorization.

For observation alone, use `--measure-usage`. It samples immediately before the first uncached launch attempt and at the end of that invocation. An unavailable reading leaves the measurement unknown and does not stop the investigation. The option adds no launch or spending limit. With `--usage-cap` the guard's own samples take precedence.

Read `meter.used_points` in `usage.json`. The value is `null` when the window changes, readings decrease, a sample is unavailable or usage reaches 100%. Check `meter.reason`. A change from 100% to 100% cannot establish zero consumption. Compare benchmarks only when there is headroom.

The meter includes other activity on the same account. For a clean measurement, avoid concurrent sessions. Compare `five_hour.baseline`, `latest` and `used_points` in `usage.json`. The log in `runs/live/<name>.window.json` preserves samples across the campaign. Rounded percentages cannot establish an exact per-worker bill.

The guard pauses when readings are unavailable, the window resets or a reading decreases. For a transient outage, resume with the same cap after access returns. For ordinary runs use a new campaign after a reset. A paused `--until-solved` job can accept one new five-hour allowance when explicitly restarted with `--new-usage-window` and its original `--usage-cap` after expiry. The next dispatch samples the new baseline. Prior readings remain in `five_hour.previous_windows`. The current `meter` describes the current window. The harness never grants another window automatically. The guard is optional and unavailable for demos and external adapters.

## Interpret usage

The run's `usage.json` includes a campaign ledger, durations, prompt sizes, reported token counts, cache hits and uncertain charges. Use `python3 harness.py --stats` for totals across live runs in the same root.

| Control | Default | Behavior |
|---|---:|---|
| `--cap` | Profile dependent | Hard combined launch limit, including failed attempts. |
| `--discovery-cap` | 10 | Automatic discovery launches through initial review. |
| `--investigation-cap` | 12 | Automatic investigation launches after clearance. |
| `--discovery-rounds` | 5 | Fresh automatic rounds. Mutually exclusive with `--until-selected`. |
| `--candidates-per-round` | 3 | Reduce automatic batch width within the chosen profile. |
| `--until-solved` | Off | Keep one cleared question and expand proof search across waves. No default investigation or wall-time limit. |
| `--new-usage-window` | Off | Authorize one subsequent expired-window restart for an open-ended job with the same cap. |
| `--until-selected` | Off | Remove the automatic round limit. Three consecutive fresh rounds without a newly assessed lead stop discovery. |
| `--cost-cap` | Off | Guard estimated API charges across all campaign launches, including web fees. |
| `--tokens` | Off | Limits reservations in the campaign’s accounting units. |
| `--raw-tokens` | Off | Count all input and output tokens equally. |
| `--measure-usage` | Off | Observe the five-hour account meter without a spending guard. |
| `--usage-cap` | Off | Guard the increase in the five-hour Codex meter. |
| `--reserve` | 8,000 | Reserves at least this many tokens per worker. Large prompts increase the reservation. |
| `--seconds` | 3,600 | Limits elapsed time per invocation. |
| `--timeout` | 480 | Limits seconds per model process. |
| `--context` | 30,000 | Limits characters in one worker prompt. Optional notes are omitted before mandatory inputs. |
| `--adaptive-extra` | 0 | Allow up to this many additional solver attempts on productive branches. Total solver ceiling is 100. |
| `--experiments` | 3 | Limits distinct local experiments per investigation. |

For example, `--plan --profile economy --adaptive-extra 2` shows five base solver launches and a maximum of seven. The director awards one extra slot at a time after a distinct, supported advance in the latest batch. It holds back four launch reservations for mandatory review and two more for single-declaration Lean or four for modular Lean. The option never increases discovery, investigation or campaign limits. On continuation the new cumulative `--search` takes precedence. Inspect `allocation-*.json` for the decision and `usage.json` for actual launches.

The controller reserves capacity in SQLite before dispatch. On completion, it replaces the reservation with a measured charge. Missing telemetry retains the reservation and stops further dispatch. `raw_tokens` counts reported input plus output, including cached input only once. `tokens_charged` counts budget units, including reservations.

For recognized, explicitly selected Codex models, one budget unit is the standard cost of one Astra output token. The scheduler applies [OpenAI’s standard credit rates](https://learn.chatgpt.com/docs/pricing) to each worker and rounds the result up once. Cached input is a subset of total input.

| Model | Uncached input | Cached input | Output |
|---|---:|---:|---:|
| `gpt-6.3-astra`, `gpt-6.2-astra` | 0.20 | 0.01 | 1 |
| `gpt-6.2-sol` | 0.05 | 0.0025 | 0.25 |

For example, 10,000 uncached input tokens, 50,000 cached input tokens and 2,000 output tokens cost 4,500 budget units. These estimates exclude speed multipliers and separate tool charges. Subscription percentages come directly from the meter.

Unspecified models, unknown models, external adapters and runs with `--raw-tokens` use one unit per reported token. **For an existing raw-token limit, specify `--raw-tokens` on a new campaign.** A weighted allowance can admit many more raw tokens. Keep the accounting mode fixed on resume. Historical charges stay in the ledger at their original values.

## API cost tracking

Every live investigation records estimated USD costs automatically. Open `runs/live/<name>/costs.md` for the worker breakdown, including individual branches, retries and failed launches. The console prints investigation and campaign totals when a run finishes or pauses. Reusing a saved result adds no charge.

```sh
python3 harness.py --costs graph01
python3 harness.py --stats
```

Use a campaign name for all its investigations or a queued job name such as `batch01-2` for that job alone. Pass the original `--root` if you changed the storage location. Both commands read the local ledger without launching workers. The `api_costs` section of `--stats` groups totals by campaign, investigation, role and model.

### How to read the estimates

Each launch's `telemetry` contains reported counters, uncached input, reasoning output when available, and observed web metadata. Reasoning tokens are already included in output. Search call IDs and normalized queries are hashed. Source IDs use a host and path hash. Result sizes reflect reported bytes or the size of serialized result data. Unknown fields remain unavailable. The ledger omits raw tool queries, returned text and private reasoning. Research evidence can contain public search terms, links and excerpts.

`observed` summarizes the job's counters and repeated query hashes. Each launch reports the assigned search purpose where known. Automatic initial reviews also identify the candidate and round. Observed provider actions distinguish search, open and find when the event includes that information. Matching actions with the same query hashes, source IDs and result size within a launch are flagged for inspection. The harness does not suppress or discount them. A scout can cover several leads, so a single search may have no reliable candidate attribution.

An observed query count can differ from the number of billable calls. A repeated hash alone cannot establish avoidable fees. For discovery costs through initial review, see [discovery statistics](running.md#inspect-discovery).

In `usage.json`, use matching counters and costs. All amounts include known web fees.

| Scope | Launches | Cost |
|---|---|---|
| Entire campaign through this snapshot | `campaign_calls` | `campaign_api_cost` or `api_cost` |
| Current job across resumes | `job_calls` | `job_api_cost` |
| Scouting, assessment, discovery repair and initial literature reviews for this job | `discovery_calls` | `discovery_api_cost` |
| Remaining job work including later priority checks, proof and verification | `post_clearance_calls` | `post_clearance_api_cost` |

`phase_reconciled` checks counts, incomplete launches and decimal known amounts across the two job phases. For saved jobs, `ledger_check` compares the job ticket set, role, model, step, state, token counts and price snapshots with SQLite in read-only mode. Missing, extra, repeated and changed tickets are reported separately. `reconciled` requires both checks. It is false on disagreement and null when phase arithmetic passes but ledger evidence is unavailable. `cost_complete` indicates whether a total is present. A matched receipt can still have missing telemetry. Missing prices remain missing even when the subtotals agree. `investigation_scope` determines both `investigation_calls` and `investigation_api_cost`. Automatic discovery uses post-clearance work. Directed jobs use the whole job. Older snapshots may mix these scopes. Use `--report NAME` to recompute them offline. `--costs NAME` still shows the full job or campaign.

Each entry in `records` has an `api_cost` breakdown with a model, rate date, token charges, web call count and fee. The ledger saves this breakdown when each launch ends, so later price changes leave recorded costs intact.

If usage is incomplete, `total_usd` is `null`. Check `known_usd` for the subtotal and the launch's `incomplete` list for the gaps. Examples include interrupted streams, unsupported models and missing cache write durations. For launches before cost tracking, the report estimates token costs from saved counts at the current table rates and marks search fees unknown. Simulated workers cost zero.

### Rates and assumptions

The [pricing table](../math_harness/costs.py) uses [OpenAI standard short-context API prices](https://developers.openai.com/api/docs/pricing) as of December 12, 2026. These are USD per million text tokens.

| Model | Uncached input | Cached input | Output | 30-minute write | 12-hour write |
|---|---:|---:|---:|---:|---:|
| `gpt-6.3-astra`, `gpt-6.2-astra` | $8 | $0.40 | $40 | $10 | $20 |
| `gpt-6.2-sol` | $2 | $0.10 | $10 | $2.50 | $5 |
| `gpt-6.1-terra` | $1 | $0.05 | $5 | $1.25 | $2.50 |
| `gpt-6-luna` | $0.10 | $0.01 | $0.50 | $0.125 | $0.25 |

The harness subtracts cache reads and writes from total input before pricing the remainder. It counts reasoning within reported output and uses reported input for search content. Each distinct completed Codex web search call adds **$0.01**. A single call can contain multiple queries. Starting, updating and completing the same call incurs one fee. The cost ledger stores counts without the queries. For example, 1,000 Astra input tokens including 400 cached tokens, 100 output tokens and three web calls cost $0.00896 in tokens plus $0.03 in fees, or $0.03896 total.

The tracker prefers a reported model, then the configured model. If neither is available, it tries the Codex default and labels that model as inferred. Set `--model` for reproducibility. The standard estimate excludes provider-specific discounts, speed and long-context adjustments, and third-party charges. Actual invoices can differ. Dollar tracking leaves the dispatch budget, `--raw-tokens` and `--usage-cap` unchanged.

## Resume a campaign

For a campaign that has never been extended with `--continue`, repeat the original command with the same name, topic, root and configuration. Raise `--cap` or `--tokens` to extend a budget. For example, use `--cap 14` to allow two additional launches after twelve. The elapsed timer restarts. Call and token counts persist.

The controller validates cached inputs and output hashes. Current source authorization expires after four hours. Checked historical discovery rounds remain usable for reconstruction. For an eligible bounded extension with expired clearance, use the [renewal preview](running.md#recovery-options). Open-ended jobs with a pinned target can renew the clearance in place. To add formalization to a recent single investigation, repeat its command with `--lean` and a configured toolchain. Allow two additional launches for the formal proof and statement comparison, plus one per repair. Modular mode reserves four launches plus one per repair.

## Continuation budgets

When a [partial search continues](running.md#continue-a-partial-search), the original launch ledger remains in force. For example, after five attempts, eight launches and 41,086 charged units, the following limits allow up to ten more attempts, sixteen more launches and 158,914 more units.

```sh
python3 harness.py --live --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

Choose a higher cumulative `--search` limit. Leave `--cap` and `--tokens` unchanged or raise them to accommodate the work and review reserves. Previously usage-capped investigations require an explicit `--usage-cap`. Each new extension starts its own five-hour guard at the first new launch. A retry keeps its five-hour baseline, search limit, launch limit and token allowance. An existing dollar guard carries over across extensions. You may explicitly raise the cumulative dollar target after a cost pause. The account window itself continues normally.

For an automatic continuation, `--cap` remains a combined cumulative limit. Completed discovery launches count against it. With no new cap, the existing limits apply. No new discovery round is scheduled.

The `continuation` entry in `usage.json` gives incremental costs and charged units. The top-level ledger includes the entire investigation. Under `continuations/<search-limit>/`, the director archives the previous reports, records the extension's meter samples in `window.json` when enabled and writes per-worker estimates to `additional.md`.

For new proof searches `usage.json` → `proof_search` reports solver prompt bytes, provisional deductions per whole-job dollar, quarantine counts, cross-branch assignments and extra slots. The rate is null for unknown or zero total cost. Compare like profiles and scopes, including unsuccessful runs. A provisional deduction may be false. Only independent review can establish proof quality.

## Offline dispatch audit

Run `python3 audit_costs.py` to repeat these scenarios using scripted Economy and Balanced responses and the actual scheduler. These scenarios supply a fully assessed exact question and bypass live web requests. They do not measure broad discovery costs. The current scripts include structured literature reviews with an empty local library. Matched results increase prompt sizes. No extra worker launch is required for local retrieval. The byte counts measure UTF-8 prompt text. They exclude schemas, tool calls, internal instructions and model output.

| Scenario | New launches | Prompt bytes |
|---|---:|---:|
| Existing resolution found at the first source check | 2 | 5,659 |
| Two branches, first draft accepted | 10 | 27,523 |
| First draft rejected and repaired | 12 | 31,749 |
| Same repair with the full literature checklist | 12 | 40,807 |
| Completed investigation resumed | 0 | 0 |
| Same target selected under another name | 1 | 2,274 |
| Balanced, three immediate candidates | 9 | 24,188 |
| Balanced, proof-bearing brief and two immediate candidates | 8 | 21,765 |

The last two scenarios use the same scripted candidate. The guided opening avoids one launch and retains both written reviews. This comparison tests scheduling on a known example. It cannot predict live credit savings or solve rates.

Across all eight scenarios, the same 54 launches used 153,965 UTF-8 prompt bytes, down from 165,575 at `fc97fa2` (7.0%). Steps, cache hits and outcomes were unchanged. The scripts exclude live searches and schema overhead.

The compact checklist saved 9,058 prompt bytes in the repair example. This measures input size only. Use `--full-venues` for the [detailed search protocol](../resources/prior-art-venues.md) when coverage matters more than prompt length.

### Literature replay

For the archived #1082(i) rerun, we reconstructed the two original messages byte for byte with the legacy settings, then changed only prompt wording. The scout went from 10,005 to 9,366 bytes and the reviewer from 12,089 to 11,098. Total input text shrank by 1,630 bytes (7.4%). Both JSON inputs and response contracts were unchanged. This comparison isolates wording and retains the historical evidence contract. New investigations still use current comparison rules.

All 13 automatic registry requests were distinct under the existing source-specific query rules. Separately, the workers reported 37 web actions, including seven unclassified actions. One page open matched an earlier open in the same launch. The receipt cannot establish whether it was a necessary retry. We found no defensible reduction in that run's web count. A [controlled duplicate-query test](../tests/test_credit_policy.py) reduces 13 potential lookups to five when every query is identical, preserving ranked hits, gaps and the screening decision. This tests the existing registry deduplication rule only.

Provider-side context, cached tokens, live search coverage, credit savings and solving performance require matched live measurements. The archived rerun stopped before proof search.
