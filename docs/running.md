# Running investigations

[Overview](../README.md) · [Budgets](../CREDITS.md) · [Verification](verification.md)

## Choose a target

Use a stable name for each campaign. The name identifies its checkpoints and spending ledger under the chosen `--root`, which defaults to `runs`.

| Input | Use |
|---|---|
| `--profile economy` alone | Let the scout search across mathematics, or narrow the field with `--area graphs` |
| `--topic "…"` | A research area or an exact question with its primary source |
| `--slice 0` through `--slice 12` | One of thirteen disjoint groups from the bundled Erdős screening snapshot |
| `--queue topics.json` | A JSON array of public topic strings |
| `--benchmark calibration.example.json` | A labeled exercise set for comparing strategy and prompt combinations |

Use [`--preflight --topic`](novelty.md) to check public sources without calling a model. Live runs send short terms from the public topic and candidate questions to external search services.

Choose one input and add `--plan` for a budget preview or `--live` to allow model calls. The problem lists are leads. Check the current literature before treating any question as open. The director uses a compact search checklist by default. Add `--full-venues` for the [full literature review protocol](../resources/prior-art-venues.md).

## How target selection works

Use a consistent `--area` label to group research and feedback. Choose a [profile](../CREDITS.md#choose-a-profile) independently of any spending guards.

```sh
python3 harness.py --plan --profile balanced --area graphs
python3 harness.py --live --profile balanced --area graphs --name graphs01 --model gpt-6.3-astra --cost-cap 5
```

A preview reports the configured range and limits without scouting or billing. For a broad request the web-enabled scout supplies up to three source identities, plain primary URLs and exact statements. The director validates each lead, removes previous attempts and runs [public checks](novelty.md). One web-disabled `assessor` supplies attack plans and ratings for all surviving leads by index. Complete responses from compatible adapters already include ratings and need no additional assessment. A lower rating means a smaller obstacle. The director calculates the weighted mean of the eight integer ratings from 0 to 100, then rounds to the nearest integer.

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

The director applies any [review-based adjustments](#record-independent-reviews), filters by profile and ranks eligible targets by estimated difficulty with a small preference for historically productive problem families. It uses a stable identity to break ties. If no candidate qualifies, discovery ends as `skipped`. The director sends only the selected question to the literature reviewer. Choosing an easier question never bypasses the novelty check.

A recognized specific question goes directly to a single-question scout after the public check. Any exact response is limited to one question. A conflicting source identifier or statement number can block selection. Always compare the statement and all quantifiers with the primary source. A score outside the profile range produces a notice. The requested search limits still apply. Inspect `selection.json` for the ranking, rationale and selected identity. Earlier investigations retain their original prompt format on resume.

## Inspect discovery

Use a consistent root. The local SQLite ledger holds identities, profile, score when available and the reason each lead advanced or stopped. Broad discovery also reads earlier target reservations, including partial attempts. The scout sees up to 24 short exclusions. The director enforces the full saved list locally. Repeat `--exclude-id` for questions tracked in other roots. A deliberate specific request can revisit a partial attempt. Explicit exclusions and the final duplicate check still apply.

```sh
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
| `screen.json` and `assess.json` | Accepted outputs only. A full skip needs no assessor. |
| `discovery.json` | Decisions, rejected items, validation codes, launch counts, measured costs and query reuse. |

The validator unwraps unambiguous Markdown links, requires plain HTTP(S) URLs with paths, collapses equivalent duplicates and quarantines conflicting claims. A valid sibling can continue. If no entry survives, one web-disabled `discovery_repair` may correct designated fields on one item. It cannot add a missing source or replace the identity or statement. A URL correction must match the only supplied literal link. The director revalidates the result. Missing evidence, unresolved conflicts or a failed repair pause the job. A valid skip, filtered batch or empty band ends it without another scout.

Previous attempts and prior determinations remain excluded from broad discovery. Temporary rejections cool down for four hours. An out-of-band result affects only the same profile. Exclusions do not establish a mathematical result. Keep the run directory private, including rejected outputs and public-source extracts.

## When proof search stops

Each profiled worker reports a deduction, remaining obstacle and progress relative to its preceding attempt. The director treats a repeated deduction as a reformulation. Two successive reports of blockage or reformulation close that branch. Two independent roots reporting the same unresolved obstacle without progress can stop together. Other branches remain eligible. Exact and near-text matches are heuristics and can miss equivalences or stop a promising route. Check the recorded arguments in `tree.json`.

A pending experiment or lemma request can lead to further work. Failed dependencies return control to the parent. Exhausted branches, redundant repairs and repeated experiments have their own stopping rules. The director avoids paying for synthesis when only stalled branches remain. A complete candidate still goes through review and a final literature check. Evidence of an earlier resolution blocks handoff.

The director records stop reasons and any `recommended_profile` in `status.json`. A harder initial estimate, repeated hard attempts or persistent obstacles can suggest escalation on an incomplete search. The director never increases the profile automatically. For a new profile, use a new investigation name and the exact statement. A continuation retains the existing profile.

## Continue a partial search

Use `--continue NAME` for one live investigation that finished proof search with status `partial` before candidate review. Use the same storage root. The saved scout, initial literature review and public search receipts must still be valid within their four-hour lifetime. Expired evidence requires a fresh investigation.

```sh
python3 harness.py --plan --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
python3 harness.py --live --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

The preview shows previous spending and remaining allowances without launching workers. The director inherits the question, model configuration, strategy assignments and verification settings. If the original run used an adapter routes file or a Mathlib project, supply the same `--routes` or `--project` again. Supply `--lean-bin` if needed.

The director validates the saved responses, replays each batch locally and resumes eligible branches with their previous arguments, obstacles and experiments. Repeated obstacles, exhausted branches and review reserves can end the search early. A candidate still needs independent checks and a fresh literature review before handoff.

Repeat the same continuation command after a transient interruption. A dollar guard remains cumulative and can be raised explicitly after a cost pause. It keeps the same meter baseline and skips completed work. Repeating a completed extension launches no workers. To extend a partial result again, increase `--search` and check the [cumulative budgets](../CREDITS.md#continuation-budgets).

## Configure workers

The default adapter starts a fresh Codex CLI process for each worker. It expects ephemeral execution, a JSON output schema, JSONL usage events and web search for source work. Only the scout, literature reviewer and referee receive web access through this adapter. The director schedules child tasks and runs approved experiments.

Workers use a temporary directory and skip user configuration, Codex memory injection, project instructions, plugin tools, image generation and the automatic skills instructions. The skills catalog has a one-token budget. Explicit task data, mathematical notes and the response schema still reach the worker. The harness retains its own shared research memory.

For a signed-in Codex CLI, add `--usage-cap 15` to limit additional five-hour account usage. See [meter behavior and weighted accounting](../CREDITS.md#monitor-the-five-hour-window). Use `--raw-tokens` to keep a one-for-one token allowance.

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

Broad scouts return `candidates` and `exclusions`. Exact scouts supply ratings directly. The assessor returns `assessments` indexed to its input. Respect `web=false` for assessment and repair. Profiled solvers include `progress`, `deduction` and `obstacle`. Read the schema on each request because legacy jobs and calibration use different contracts.

The adapter receives a JSON object on standard input with `prompt`, `schema`, `model` and `web`. Return one JSON object on standard output. Its `result` must satisfy the supplied schema. Its `usage` must contain positive integer `input_tokens` and `output_tokens`, with optional `cached_input_tokens`. Honor the web flag and send diagnostics to standard error.

For [API cost tracking](../CREDITS.md#api-cost-tracking), return the actual `model` in `usage` if it differs from the route. Send `web_search_calls` as a nonnegative integer for web-enabled launches, including zero when no searches ran. An omitted count leaves the search fee unknown. Include cache reads and writes in `input_tokens` and report them separately as `cached_input_tokens` and `cache_write_input_tokens`. For writes, include `cache_write_ttl` of `"30m"` or `"12h"`. Include reasoning in `output_tokens`. The harness applies its standard OpenAI price table only to recognized models and uses the standard web call rate for reported calls.

Adapters execute as your user. Review them before use and keep credentials out of route files. The harness stores prompts and results locally. Protect the run directory as you would other research data.

## Run experiments

List the recipes available to the current Python interpreter.

```sh
python3 harness.py --tools
```

The composite-value search works with the Python standard library. For the other Python recipes, install the [optional packages](../requirements-optional.txt) in a virtual environment. The pinned versions were tested on Apple Silicon with CPython 3.14.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-optional.txt
python harness.py --tools
```

| Recipe | Operation | Dependency |
|---|---|---|
| `composite` | Find a composite polynomial value and a divisor in an integer interval | Standard library |
| `poly_factor` | Factor an integer polynomial | SymPy |
| `graph` | Compute clique number, triangle count and connectivity | NetworkX |
| `sat` | Check a formula in conjunctive normal form | PySAT |
| `smt` | Solve a bounded integer polynomial equation | Z3 |
| `sage`, `pari`, `wolfram` | Factor an integer | Sage, PARI/GP or Wolfram Engine, installed separately |

The [experiment runner](../lab.py) validates inputs and uses fixed operations in a subprocess with a temporary working directory and resource limits. A worker supplies a recipe name and data. Arbitrary worker code is never passed to the interpreter. An unsuccessful finite search cannot prove a universal claim.

## Manage a queue

A queue file contains a JSON array. Exact duplicate entries are removed before dispatch.

```json
["Open questions about graph polynomials", "Extremal questions on bipartite graphs"]
```

```sh
python3 harness.py --live --queue topics.json --name batch01 --cap 20 --tokens 150000
```

The queue shares one campaign budget. Use `--cycles 2` for another pass or `--continuous` to request distinct targets until the budget, time limit or stop condition is reached. The process runs in the foreground. The default delay is ten seconds between active items. Use `--wait` to adjust it.

Three consecutive outcomes of `duplicate`, `skipped` or `uncertain` stop the loop. To request a stop, create `runs/live/batch01.stop` under the default root. Running calls can finish. Remove that marker before resuming. See [resumption rules](../CREDITS.md#resume-a-campaign).

## Reuse evidence and tune strategy order

Workers share a SQLite database for each mode under the run root. Full-text search retrieves complete notes about previous attempts, formal statements, experiments and obstacles. The controller omits low-priority notes when space is limited. If mandatory context alone exceeds the configured limit, the run pauses. Recheck retrieved material before relying on it. Local reservations coordinate processes sharing the same directory.

To compare strategies, supply representative questions with exact short answers. Keep evaluation material separate from research prompts. The example command launches six workers on a fresh campaign.

```sh
python3 harness.py --live --benchmark calibration.example.json --area graphs --name eval01
python3 harness.py --stats
```

For each area, [calibration](../learning.py) compares at least two strategy and prompt combinations on at least three shared questions. The answer key stays outside worker prompts. Higher exact-match accuracy wins, with lower token use breaking ties. A new investigation in the same area uses the resulting order. Existing plans remain fixed. Calibration selects from predefined approaches and leaves model weights unchanged.

## Record independent reviews

Automated review ends at `human_review`. A separate local command records an independent assessment without launching a worker. Use `verified` only when an independent reviewer has checked the full argument, its correspondence to the source and the novelty of the result. Supply a real review reference. A reviewed search with no verified result can be marked `unsuccessful`. Example commands for two different jobs follow.

```sh
python3 harness.py --record graphs01 --verdict verified --evidence "reviews/graphs01.md" --difficulty 52 --credit direct
python3 harness.py --record graphs02 --verdict unsuccessful --evidence "reviews/graphs02.md" --difficulty 68
python3 harness.py --stats
```

The reference is stored as supplied. The harness cannot authenticate a reviewer or verify the contents of that reference. Only a completed profiled handoff can receive verification credit. Optional `--credit` names one attempted strategy. Optional `--difficulty` is a human rating from 0 to 100. Repeating the command replaces that job's assessment. A change to the evidence fingerprint invalidates the previous label.

The `discovery` section in `--stats` groups staged investigations by scope and profile. Use `by_profile_and_scope` to compare like requests. Each job contributes one current record across retries. Costs count all discovery launches through the first literature decision, including skips, failed calls and repairs. `usd_per_clearance` divides total discovery spending by the number that cleared initial literature review. It is `null` when none cleared or any charge is incomplete. Candidate validity, duplicate and repair counts, retries per 100 scouts, observed query repetition and meter coverage help explain that ratio. Unknown telemetry and historical jobs without these records cannot establish savings.

The `research` section in `--stats` covers completed profiled proof searches. It groups outcomes by field, profile, difficulty band, status and review verdict. The success rate uses reviewed searches only. Cost means include only fully priced investigations. Verified results per dollar use all searches in the group and require complete, nonzero combined cost. The broader API ledger also includes scouting, skips, pauses and older jobs.

Strategy reports group attempts by problem family. Credit rates use reviewed unsuccessful searches and verified searches with an attributed strategy. The prediction report compares estimated and human-rated scores using mean absolute error and agreement on the difficulty band. Small or selectively reviewed samples can mislead.

After three distinct human-rated questions in a field, new estimates use the average difference between human ratings and raw scores, rounded and limited to ten points in either direction. Within a field, families with at least three reviewed targets receive a ranking adjustment of up to 2.5 points based on their success rate with one added success and one added failure. The family adjustment cannot move a candidate between bands. The director saves the adjustments before scouting so retries and continuations keep the original selection. Benchmark-based strategy ordering remains separate.
