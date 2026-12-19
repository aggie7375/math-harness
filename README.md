# Math Harness

Math Harness coordinates AI workers that investigate mathematical conjectures. It searches for earlier results, explores proofs and counterexamples in parallel, and records each argument, experiment and review in a local research dossier. An optional Lean 4 workflow checks a formal statement and its proof.

[Run guide](docs/running.md) · [Verification](docs/verification.md) · [Budgets](docs/credits.md) · [Research playbook](docs/playbook.md)

## Try the offline example

Use Python 3.10 or later on macOS or Linux with SQLite FTS5. Run these commands from the project root. The demo needs no account or additional Python packages.

```sh
python3 harness.py --demo
```

The example asks whether $n^2+n+41$ is prime for every nonnegative integer $n$. One worker decomposes the question into lemmas. A second requests a numerical search and finds $n=40$, where the polynomial equals $41^2$. The referee asks the author to show explicitly that 41 is a proper divisor.

The demo uses scripted worker responses and runs the arithmetic locally. Read [the worked example](evidence/demo.md) or open `runs/demo/example/dossier.md` for the full record.

## Check for an earlier solution

Search public sources without using model credits.

```sh
python3 harness.py --preflight --topic "Brown and Cameron, Conjecture 4.4, arXiv:1812.09775"
```

The [novelty check](docs/novelty.md) searches OpenAlex, Zenodo, DataCite, [Hexagon](https://hexagonmath.org/) and public GitHub repositories, issues and pull requests. Live investigations automatically check recognized targets before the scout and screen the selected statement before proof search. A likely prior claim blocks that question from proof search. An empty search cannot establish novelty. Initial reviews, renewals, final checks and offline replay use the [same clearance rules](docs/novelty.md#clearance-and-replay) with the policy saved for that review.

Use public topics only. Short search terms go to external services. The reviewer compares [targeted passages](docs/novelty.md#targeted-passages) from abstracts and research logs. Material public evidence gets a stable ID for scope comparison at intake and final review. A claim covering the full conjecture stops solver spending. A result restricted to some cases can guide further work. When the scope is unclear, the optional `pypdf` package can supply text from public Zenodo papers.

## Reuse verified results

For new profiled investigations, the initial reviewer checks the assessor’s proposed solution against earlier results in the original paper. The [source review](docs/novelty.md#checking-a-proposed-solution) distinguishes an explicit answer, an immediate consequence and an application requiring new work. At least one opening solver works without the proposal if proof search starts.

New profiled jobs bring relevant earlier results to both literature reviews and the proof team. Reviewers separate covered cases from the remaining obligations. The final check repeats the search and highlights changed sources. Reviewers receive available titles for earlier citations even when the fresh search ranks them below the inline results. [Register a result or inspect the evidence](docs/knowledge.md). The [Merta 2.15 example](docs/examples/merta-215.json) is optional.

Use [independent reviews](docs/running.md#record-independent-reviews) to record an external assessment. The harness checks the saved statement, proof, prompts, outputs and applicable Lean receipts before using a verdict. A disputed or unbound handoff stays available for investigation and is withheld from candidate export and formal reuse. Check `independent_review` in [the summary](docs/supervision.md).

## Choose a research profile

A profile sets the difficulty of questions the scout looks for and the size of the proof search. Economy is the default. Token, dollar and five-hour guards are **off by default** for new campaigns. You can combine them with any profile.

| Profile | Target score | Parallel workers | Strategies | Solver attempts | Discovery launches | Investigation launches |
|---|---:|---:|---:|---:|---:|---:|
| Economy | 0–35 | 2 | 2 | 5 | 10 | 12 |
| Balanced | 36–65 | 3 | 3 | 8 | 16 | 18 |
| Intensive | 66–100 | 4 | 4 | 14 | 24 | 32 |

**Automatic discovery** uses `--profile` and optionally `--area`. New runs reuse existing difficulty assessments, collect primary statements and assess plausible leads together before detailed retrieval. Eligible questions still require public screening and independent review. The director adapts its next search after unsuccessful rounds, starts proof work on the first cleared question and stays with it. See the [offline stabilization comparison](docs/verification.md#stabilization-comparison).

Economy allows up to five fresh rounds of three leads. Balanced allows eight of four, and Intensive allows twelve of five. Launch and spending limits can stop discovery earlier. Add `--until-selected` to remove the round limit for one automatic investigation. The launch limits, time limit, spending guards and stop after three consecutive fresh rounds without any new assessment or pending lead still apply. [See how discovery works](docs/running.md#persistent-discovery).

Automatic discovery uses [past difficulty estimates](docs/running.md#persistent-discovery) to guide scouts and avoid repeating unchanged assessments. Proof workers receive branch-relevant notes and compact repeated outputs. The [performance report](docs/credits.md) shows measured input tokens by worker role. These features use existing local records and add no worker calls or services.

**Explicit inputs** such as `--topic` retain single-pass selection and the original shared launch limit of 12, 18 or 32. Use `--area` to narrow automatic discovery.

For a recognized specific conjecture, the scout assesses that question alone. Put the subpart next to the number, as in `Erdős Problem #1082(i)`. [Subpart screening](docs/novelty.md#numbered-subparts) keeps sibling results available for comparison without treating them as solutions to the requested part. The [literature validator](docs/knowledge.md#literature-comparisons) checks supplied claims and new reviewer findings together and records local corrections. A difficulty mismatch is reported without changing the target. Difficulty scores are estimates of obstacles.

The solver limits in the table are the defaults. To let the director spend up to two more solver attempts on productive branches, add `--adaptive-extra 2` to the plan and run. The [budget policy](docs/credits.md#how-a-launch-is-authorized) checks campaign limits and reserves written and formal review capacity before dispatch. The [offline audit](docs/credits.md#offline-dispatch-audit) compares prompt sizes and launch counts.

## Keep working on one conjecture

Use `--until-solved` with `economy`, `balanced` or `intensive`. The profile still selects the difficulty band and starting resources. Once a question clears review, the director stays on that question, expands the search and retries incomplete arguments. For example, preview an Economy investigation with a 15-point usage guard.

```sh
python3 -B harness.py --plan --profile economy --until-solved --name graphs-open --area graphs --model gpt-6.3-astra --usage-cap 15
```

Replace `--plan` with `--live` to launch. **Without optional guards, this mode has no total proof-attempt, investigation-launch or wall-time ceiling.** Costs can continue to accumulate. Add `--cost-cap`, `--cap`, `--tokens` or `--seconds` to set limits. The usual discovery limits apply. Combine with `--until-selected` to remove the discovery round limit too.

A successful run ends at `human_review` after two independent opinions, a fresh literature review and [reconstruction of the handoff evidence](docs/verification.md#evidence-and-mathematical-judgment). An independent acceptance verdict is recorded separately. Add `--lean` for a single theorem or [`--lean-modules`](docs/modular-lean.md) for independent specification review, reusable dependencies and targeted lemma repairs. The harness can also stop for stagnation, prior work, unresolved checks, a guard or a manual stop. No mode guarantees a solution. See [open-ended proof search](docs/running.md#open-ended-proof-search) for recovery and spending controls.

## Plan an investigation

Preview the limits before spending model credits.

```sh
python3 harness.py --plan --profile economy --area graphs --until-selected --measure-usage
```

Live investigations require a signed-in Codex CLI or a configured provider adapter. To let the harness choose a question, supply a profile on its own. The first example runs until completion, a structural or time limit, or a pause. The second adds an optional five-hour guard.

```sh
python3 harness.py --live --profile economy --area graphs --name discovery01 --until-selected --measure-usage
```

```sh
python3 harness.py --live --name graph01 --area graphs \
  --topic "Open problems on roots of graph polynomials" \
  --model gpt-6.3-astra --profile economy --usage-cap 15
```

To guard estimated API spending, add `--cost-cap 10` for a cumulative $10 target including web searches. Add `--tokens 90000` for a weighted token allowance. The [cost guard](docs/credits.md#guard-estimated-api-cost) checks reservations before dispatch. Workers already running can exceed an estimate.

The [usage guard](docs/credits.md#monitor-the-five-hour-window) checks before and after each launch and polls active workers. Other account activity counts too. Meter updates can lag, so the guard cannot guarantee a hard billing ceiling. For a measurement without a cap, add `--measure-usage`. A saturated window produces an unknown delta. Both meter options require Codex CLI workers.

To investigate one specific conjecture, include a primary source, version, statement number and exact question in `--topic`. Use only material you are authorized to send to the selected model providers.

## Continue a partial search

For a standard bounded run, if `graph01` finished with a partial proof search, [continue the investigation](docs/running.md#continue-a-partial-search) with current or renewed source checks. Preview the extension first. [Recovery options](docs/running.md#recovery-options) also cover rejected drafts, new literature evidence and unfinished Lean repairs.

```sh
python3 harness.py --plan --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

Replace `--plan` with `--live` to run it. After five attempts, a search limit of 15 allows up to ten more. Launch and token limits also include previous spending. The 15-point usage guard applies to the extension alone. The director reuses the saved literature review and solver results, then sends unresolved work to the next workers.

## Research workflow

The [Phase 9 comparison](docs/verification.md#phase-9-comparison) measures the effect of simplifying the harness on scripted launches, prompt sizes, classification and routing. It includes an offline command for repeating the checks.

When a job stops, read the [stop diagnosis](docs/supervision.md#stop-diagnosis) in its performance report. It identifies the stage, reason, spend and evidence available for inspection. You can regenerate it offline for older jobs with `python3 -B harness.py --root "$ROOT" --report "$NAME"`.

The [investigation lifecycle](docs/verification.md#investigation-lifecycle) links each decision to the evidence required for the next stage. Fixed requests, automatic discovery and pinned resumes share the same proof search and handoff checks. See [saved investigation state](docs/running.md#saved-investigation-state) for the capability manifest, original evidence and restart rules.

| Stage | What happens |
|---|---|
| Selection | The director filters prior attempts and checks sources before ranking. A separate reviewer examines competing claims and the scope of the selected question. |
| Search | Workers pursue direct proofs, counterexamples, algebraic reductions or computational experiments. Profiled searches [choose methods and experiments](docs/proof-search.md#recognize-mathematical-structure) from the statement. A worker can delegate smaller lemmas and specify dependencies. |
| Scheduling | The director ranks open branches, prunes failed dependencies and returns control to parent tasks. All descendants share the campaign budget. |
| Review | A referee examines the argument. A separate checker receives the draft without the referee's opinion. Revisions require another review. |
| Formal verification | With `--lean`, the harness compiles a theorem, audits its axioms, replays it and checks the exported proof with Lean4Lean. A worker compares the formal statement with the intended claim. Modular mode adds a separate specification check and a build manifest. |
| Handoff | The director saves the argument, review history, limitations and remaining obligations. The strongest live outcome is `human_review`. Nothing is published automatically. |

The [scheduler](docs/proof-search.md#read-a-scheduling-decision) records which branches were eligible and how each scored. New profiled runs distinguish provisional deductions, finite exclusions, repeated approaches, obstacles, reformulations and quarantines in their performance reports.

[Proof allocation](docs/proof-search.md) adapts the first batch to the supplied argument. A promising proof can start with two attempts while other approaches wait. Secondary roots first work without the proposed route. Follow-ups target unresolved clauses and smaller lemmas. The scheduler flags overlapping reductions and estimates formalization effort when ranking complete drafts.

After each batch, the director screens deductions for withdrawals, conflicting scope and evidence of the assigned method. It can ask a worker to combine compatible results or assign a narrower lemma to a child. Blind workers stay isolated. The [proof search guide](docs/running.md#coordinate-proof-search) describes scoring, evidence sharing and offline inspection.

The director stops branches that repeat an obstacle or fail to produce new deductions. Other approaches can continue. A partial result can include a recommendation to try a higher profile. Escalation requires a separate decision.

Workers can retrieve relevant notes from earlier investigations. A separate calibration command uses labeled questions to reorder strategy and prompt combinations for a research area. The [verification guide](docs/verification.md) explains the scope and tests for all eight capabilities.

## Inspect a run

Each investigation writes to `runs/<mode>/<name>/`. Start with the dossier and use the other files to check how the result was obtained.

| File | Contents |
|---|---|
| `performance.md` | Discovery and proof costs, timing, search reuse, review overlap and a worker ledger, including on pauses |
| `proofs.json` | Brief recipients, credited inputs, candidate rankings, reviewed draft hashes and separate unreviewed alternatives |
| `dossier.md` | Statements, proofs, source reports, objections and decisions |
| `round-*.json` and `proof-search.json` | Each round’s ranking and review decisions, and the first solver launch |
| `discovery.json` | Candidate decisions, validation counts, query reuse and discovery costs through initial review |
| `attempts/<ticket>.json` | Local discovery responses, field errors, usage and hashes, including rejected responses |
| `selection.json` and `calibration.json` | Candidate ratings, selected question and the historical adjustments used for this run |
| `until-target.json` and `until-solved.json` | Fixed question and evidence hashes, search waves, strategy changes, review counts and stopping state for open-ended jobs |
| `register.json` | Provisional facts and lemmas with source hashes, scores, cross-branch assignments and withheld reports |
| `obligations.json` | Remaining clauses, attempt assignments, lemma dependencies, overlapping reductions and evidence hashes |
| `tree.json` | Branches, deductions, obstacles, experiments and scheduling decisions |
| `messages.json` | Assignments, results and handoffs |
| `literature-*.json` | Prior results, scope evidence and source changes for each review |
| `novelty-*.json` | Public queries, ranked leads, abstracts, available paper excerpts and coverage gaps |
| `costs.md` | Estimated API cost for this investigation, with token costs, web search fees and totals for each worker launch |
| `usage.json` | Itemized USD estimates, campaign launches, raw tokens, weighted charges, durations, cache hits and optional five-hour readings |
| `status.json` or `pause.json` | Final outcome or reason the run paused |

The harness tracks [API costs](docs/credits.md#api-cost-tracking) automatically. Review a saved campaign or investigation without starting any workers.

```sh
python3 harness.py --summary graph01
python3 harness.py --report graph01
python3 harness.py --costs graph01
```

Start with [compact supervision](docs/supervision.md). Use `--since` with a saved summary for incremental updates, `--parent-usage` for separately measured supervision costs and `--export` for a private evidence bundle. Eligible candidates include an unpublished manuscript for human review.

Use `--report` with a **job** name for an offline report from the saved receipts. See [how to read the report](docs/running.md#read-a-performance-report) for the distinction between campaign, job, discovery and post-clearance costs. Historical reports mark unavailable measurements as unknown.

New profiled jobs compare integer bounds in prior claims and select experiments based on the question, including formal series over finite fields. Solvers credit shared ideas. The director orders complete candidates by estimated simplicity before synthesis. A checker’s alternative needs its own review. [Review scheduling](docs/running.md#schedule-reviews) is serial by default. Choose `--review-schedule adaptive` or `parallel` to allow concurrent reviews when resources permit.

Use the same `--root` across investigations so discovery can recognize earlier attempts. Fresh automatic discovery avoids previously attempted targets. A temporary literature gap can be revisited after four hours. For a question tracked elsewhere, add `--exclude-id 'arXiv:1234.56789#Conjecture-2'` to a new plan and run. [Inspect a rejected scout](docs/running.md#inspect-discovery) before spending more credits.

```sh
python3 harness.py --candidate-pool
python3 harness.py --discovery-history
python3 harness.py --stats
```

The candidate pool retains unused leads for other profiles. Reuse always requires fresh screening and independent literature review. The discovery statistics include misses and report the cost per question that cleared literature review. An undefined ratio appears as `null`. [Record independent reviews](docs/running.md#record-independent-reviews) to track success rates, costs per outcome, strategy performance and prediction accuracy. The reports apply standard API prices to observed usage. They flag missing data and keep dollar estimates separate from the five-hour subscription meter.

## Evaluate improvements offline

```sh
python3 -B harness.py --novelty-benchmark
python3 -B harness.py --retrieval-benchmark
python3 -B harness.py --root "$ROOT" --evaluate > "$PRIVATE/before.json"
python3 -B harness.py --root "$ROOT" --evaluate --baseline "$PRIVATE/before.json" > "$PRIVATE/after.json"
```

The classifier benchmark checks 64 supplied examples. The [retrieval benchmark](docs/evaluation.md#replay-retrieval) tests whether the query planner finds labeled sources in offline responses and passes them to the reviewer. Both use synthetic cases. For guarded runs inspect the [review reserve](docs/credits.md#guard-estimated-api-cost) in `--plan` and the SQLite ledger comparison in `--summary`.

Run `python3 -B harness.py --domain-benchmark` to check cross-domain routing and exact finite answers offline. See the [recorded results](evidence/domains.json).

[Evaluation and matched comparisons](docs/evaluation.md) cover every recorded discovery round, compare whole requests and fixed targets separately, and test strategy choices on held-out questions. [Import independent reviews](docs/running.md#import-a-batch-of-independent-reviews) to evaluate difficulty adjustments and worker budgets. Keep reports private. Historical jobs without revision information remain available for replay.

## Repository layout

Run the CLI and offline checks from the repository root. No package installation is required for the standard workflow.

| Path | Contents |
|---|---|
| [harness.py](harness.py) | Command-line entry point |
| [math_harness/](math_harness/) | Research director, discovery, proof search, verification and reporting |
| [benchmarks/](benchmarks/) | Labeled novelty challenges for offline evaluation |
| [tests/](tests/) | Offline regression suite and scripted test cases |
| [docs/](docs/) | Run guide, research playbook, budgets, novelty checks and verification |
| [resources/](resources/) | Bundled screening data and mathematical checkers |
| [evidence/](evidence/) | Recorded examples, checksums and verification results |
| `runs/` | Default local research history, excluded from Git |

The offline tools [audit_costs.py](audit_costs.py), [replay.py](replay.py) and [inventory.py](inventory.py) run from the root. For Python integrations, import internal modules through the package, using `from math_harness.config import Config` and `from math_harness.director import Run`. Existing imports of `Config`, `new_budget` and `valid_name` from `director` still work.

## Further reading

- [Running investigations](docs/running.md) covers model routing, local experiments, queues, memory and calibration.
- [Verification and testing](docs/verification.md) explains the Lean toolchain, regression suite and evidence limits.
- [Budgets and usage](docs/credits.md) describes spending controls, profiles and resumption.
- [Research playbook](docs/playbook.md) gives a practical process for defining a target and reviewing a candidate proof.
- [Resource license](resources/LICENSE) covers the bundled screening data and mathematical checkers.
