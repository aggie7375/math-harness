# Running investigations

[Overview](../README.md) · [Budgets](../CREDITS.md) · [Verification](verification.md)

## Choose a target

Use a stable name for each campaign. The name identifies its checkpoints and spending ledger under the chosen `--root`, which defaults to `runs`.

| Input | Use |
|---|---|
| `--topic "…"` | A research area or an exact question with its primary source |
| `--slice 0` through `--slice 12` | One of thirteen disjoint groups from the bundled Erdős screening snapshot |
| `--queue topics.json` | A JSON array of public topic strings |
| `--benchmark calibration.example.json` | A labeled exercise set for comparing strategy and prompt combinations |

Use [`--preflight --topic`](novelty.md) to check public sources without calling a model. Live runs send short terms from the public topic and selected target to external search services.

Choose one input and add `--plan` for a budget preview or `--live` to allow model calls. The problem lists are leads. Check the current literature before treating any question as open. The director uses a compact search checklist by default. Add `--full-venues` for the [full literature review protocol](../resources/prior-art-venues.md).

## Continue a partial search

Use `--continue NAME` for one live investigation that finished proof search with status `partial` before candidate review. Use the same storage root. The saved scout, initial literature review and public search receipts must still be valid within their four-hour lifetime. Expired evidence requires a fresh investigation.

```sh
python3 harness.py --plan --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
python3 harness.py --live --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

The preview shows previous spending and remaining allowances without launching workers. The director inherits the question, model configuration, strategy assignments and verification settings. If the original run used an adapter routes file or a Mathlib project, supply the same `--routes` or `--project` again. Supply `--lean-bin` if needed.

The director validates the saved responses, replays each batch locally and resumes eligible branches with their previous arguments, obstacles and experiments. Repeated obstacles, exhausted branches and review reserves can end the search early. A candidate still needs independent checks and a fresh literature review before handoff.

Repeat the same continuation command after a transient interruption. It keeps the same meter baseline and skips completed work. Repeating a completed extension launches no workers. To extend a partial result again, increase `--search` and check the [cumulative budgets](../CREDITS.md#continuation-budgets).

## Configure workers

The default adapter starts a fresh Codex CLI process for each worker. It expects ephemeral execution, a JSON output schema, JSONL usage events and web search for source work. Only the scout, literature reviewer and referee receive web access through this adapter. The director schedules child tasks and runs approved experiments.

Workers use a temporary directory and skip user configuration, Codex memory injection, project instructions, plugin tools, image generation and the automatic skills instructions. The skills catalog has a one-token budget. Explicit task data, mathematical notes and the response schema still reach the worker. The harness retains its own shared research memory.

For a signed-in Codex CLI, add `--usage-cap 15` to limit additional five-hour account usage. See [meter behavior and weighted accounting](../CREDITS.md#monitor-the-five-hour-window). Use `--raw-tokens` to keep a one-for-one token allowance.

Use `--model` to select a single available model. For separate models, copy [routes.example.json](../routes.example.json) to `routes.local.json` and replace the placeholders. The director applies the default route, then the role route, then the specialty route. More specific fields take precedence.

| Route type | Keys |
|---|---|
| Default | `default` |
| Research | `scout`, `priority`, `worker`, `synthesis`, `solve` |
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
