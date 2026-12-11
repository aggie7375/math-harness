# Math Harness

A local research director for exploring conjectures with parallel AI agents, computational experiments and optional Lean verification. It preserves rejected approaches and produces a dossier for human review. It never publishes a proof.

[Architecture and evidence](RECONSTRUCTION.md) · [Credit audit](CREDITS.md) · [Sample dossier](evidence/demo.md) · [Standalone prompt](PLAYBOOK.md)

## Start offline

Use Python 3.10+ on macOS or Linux with SQLite FTS5. Run these commands in the repository root. The default Python dependency set is empty.

```sh
python3 harness.py --demo
python3 harness.py --tools
python3 harness.py --plan --topic "Subtree polynomials"
python3 audit_costs.py
python3 -m unittest -v
```

The demo uses scripted model replies and a real arithmetic search. Its two workers attempt a decomposition and a counterexample. A deliberately skeptical referee sends the draft back for a repair. Inspect `runs/demo/example/dossier.md`, `tree.json`, `messages.json` and `usage.json`. The exercise is already known. No model account is needed for the demo.

For additional fixed math operations, install [the optional packages](requirements-optional.txt) in a virtual environment. The pinned versions were tested with CPython 3.14 on Apple Silicon.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-optional.txt
python harness.py --tools
```

The [lab](lab.py) runs bounded, typed recipes in a short-lived Python subprocess with a temporary home, restricted environment and CPU, file-size and time limits. No worker-supplied source code runs here. Built-ins cover polynomial counterexamples, SymPy factorization, NetworkX graph invariants, Z3 integer polynomial equations and PySAT satisfiability. If installed separately, Sage, PARI/GP and Wolfram Engine can perform integer factorization. These fixed recipes provide limited access to each system. They are not general-purpose programming environments. Mathematica licensing and installation are external.

## Start a metered run

By default, live workers use a signed-in Codex CLI. The adapter expects ephemeral execution, JSONL usage reporting and structured output. The options were inspected against CLI 0.149.1. A paid end-to-end run has not been performed. Model providers receive prompts and research material. Use public inputs. Run a plan first.

```sh
python3 harness.py --plan --topic "Open problems on roots of graph polynomials" --cap 10
python3 harness.py --live --name graph01 --area graphs --topic "Open problems on roots of graph polynomials" --cap 10 --tokens 75000
```

Use an exact source URL and statement number in the topic to constrain selection. Alternatively `--slice 0` through `--slice 12` selects one historical Erdős shortlist assembled from the [public screener](original/screening/screen_erdos.py). Every candidate requires a current literature check. Search findings and semantic reviews are model reports. Read the primary sources yourself before relying on them.

**A cap counts worker launches. A single launch can consume multiple inference or search calls. Token reservations are estimates and cannot guarantee a hard credit ceiling.** Use provider spending controls where available. See [budget behavior](CREDITS.md).

## How the director works

1. A scout identifies the exact statement, source, significance and attack. The director checks matching local reservations and past decisions before paying for a separate source audit.
2. The scheduler launches different mathematical approaches in fresh processes. Workers can request typed experiments or smaller lemmas with ordered dependencies. The scheduler owns recursion, prioritizes branches with useful progress and prunes failed prerequisites, repeated requests and exhausted branches.
3. Each worker gets the frozen target and necessary dependencies. SQLite full-text search retrieves whole related notes on constructions, obstacles, proofs, literature, computations and Lean statements. These are untrusted leads. Optional notes drop first under context pressure. Oversized mandatory arguments pause the run intact.
4. The director passes genuinely different surviving branches to synthesis when affordable. Fresh referee and verification sessions examine each draft. A failed referee stops the checker for that revision. Repairs invalidate the prior review. Source checks refresh before final integration.
5. With `--lean`, an additional worker writes a closed theorem and tactic proof. A build failure can trigger repair. The audit, kernel replay and separate statement comparison must pass. The strongest live status is `human_review`.

The [director](director.py) handles ownership and handoffs. [Search](search.py) schedules subagents. [Runtime](runtime.py) tracks calls, message receipts and memory. [Roles](roles.py) defines editable prompts and output contracts. A worker cannot initiate further CLI agents directly. It asks the scheduler, which enforces the same campaign budget for children.

### Different models and independent attempts

Copy [routes.example.json](routes.example.json) to `routes.local.json` and replace the placeholders with model names available to your account. Pass `--routes routes.local.json --blind`. The blind route must differ from the primary model or executable. It receives the target without the scout's attack, prior drafts or memory. Model labels alone cannot establish independence.

Routes resolve from `default` to role to specialty. Role names are `scout`, `priority`, `worker`, `synthesis`, `solve` (repair), `referee`, `check`, `integrate`, `formal`, `equivalence` and `benchmark`. Specialties include `direct`, `counter`, `algebra`, `experiment`, `lemma` and `blind`. Each route accepts a model and optional Codex reasoning effort.

For another provider, a route may specify a trusted local adapter, for example `{"model":"model-name","command":["/absolute/path/to/adapter"]}`. The adapter receives a JSON object containing `prompt`, `schema`, `model` and `web` on stdin. It must return one JSON object with `result` matching the schema and `usage` containing integer `input_tokens`, `output_tokens` and optionally `cached_input_tokens`. Install and review adapters yourself. They execute as your user. Keep credentials in the provider's normal authentication system, never in the route file.

### Lean

Use a real toolchain directory containing `lean`, `leanchecker`, `leanexport` and `lean4lean`. Tested with Lean 4.35.0. Linux also needs working bubblewrap namespaces. macOS uses sandbox-exec. Missing isolation stops verification.

```sh
export LEAN_BIN="/absolute/path/to/lean-toolchain/bin"
python3 harness.py --demo --lean --name lean-demo
python3 -m unittest -v
```

The standard library is sufficient for the demo. Add `--project /path/to/trusted/prebuilt/project` for Mathlib. Use a matching toolchain and existing compiled dependencies. The harness does not download or build arbitrary project dependencies. It accepts a restricted single theorem with an explicit proposition and a tactic body. Large multi-module formalizations require further work outside this interface.

The [verification code](formal.py) rejects placeholders and disallowed commands, freezes the proposition during proof repair, checks transitive axioms against `propext`, `Classical.choice` and `Quot.sound`, replays the compiled module and passes the exported theorem to Lean4Lean. A different worker compares the formal type with the original mathematical question. Inspect [the demo theorem](evidence/Candidate.lean) and [actual verification receipt](evidence/lean.json). A compiled theorem can still formalize the wrong statement.

### Queues, memory and learning

* Supply a JSON list of topic strings with `--live --queue topics.json --name batch01`. The same call and token budget covers the whole queue. Add `--cycles 2` or `--continuous` to request new targets after a pass. Repeats run in the foreground with a delay of 10 seconds by default. Three consecutive duplicate, skipped or uncertain targets stop the loop. Set `--wait` to change the delay.
* Create `runs/live/batch01.stop` to stop new dispatches. Running calls can finish. Remove the marker to resume. Repeat the same invocation to reuse receipts. Name a different campaign for a different objective. `--root` selects the shared state directory.
* Run `python3 harness.py --stats` to inspect live role usage, branch outcomes, review decisions and calibration scores. Files and SQLite state stay under the run root. Matching target locks coordinate processes that use the same filesystem. They cannot identify every alias or lock a remote repository.
* `python3 harness.py --live --benchmark calibration.example.json --area graphs --name eval01` spends six model launches on the supplied toy set. Replace it with representative held-out short-answer tasks. [Calibration](learning.py) compares strategy and prompt pairs on at least three shared questions. It ranks by exact answer accuracy, then fewer tokens, and reorders future strategies in that area. No answer key is sent to the model. This is limited policy selection, not training or a benchmark of novel proofs.

## Provenance and tests

The design builds on [public evidence from solved-conjectures](https://github.com/1337isnot1337/solved-conjectures). Files under [original/](original/) are unchanged public materials under the [upstream MIT license](original/LICENSE). The private controller was unavailable. This project's implementation and prompts are a reconstruction. The historical report describes the first version. The current controls are documented above.

Run `python3 replay.py` for the offline historical screening and two upstream checkers. Run `python3 inventory.py /path/to/full/solved-conjectures` to compare the pinned sources and original file hashes. [Test results](evidence/tests.txt) include a real Lean build with scripted agent replies. Live providers, Linux isolation, prebuilt Mathlib, Sage, PARI/GP and Wolfram were not exercised in the recorded run.
