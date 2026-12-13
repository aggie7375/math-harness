# Math Harness

Math Harness coordinates AI workers that investigate mathematical conjectures. It searches for earlier results, explores proofs and counterexamples in parallel, and records each argument, experiment and review in a local research dossier. An optional Lean 4 workflow checks a formal statement and its proof.

[Run guide](docs/running.md) · [Verification](docs/verification.md) · [Budgets](CREDITS.md) · [Research playbook](PLAYBOOK.md)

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

The [novelty check](docs/novelty.md) searches OpenAlex, Zenodo, DataCite, and public GitHub repositories, issues and pull requests. Live investigations automatically check recognized targets before the scout and screen the selected statement before proof search. A likely prior claim stops the run for inspection. An empty search cannot establish novelty.

Use public topics only. Short search terms go to external services. The reviewer compares follow-up abstracts first. A claim covering the full conjecture stops solver spending. A result restricted to some cases can guide further work. When the scope is unclear, the optional `pypdf` package can supply text from public Zenodo papers.

## Plan an investigation

Preview the limits before spending model credits.

```sh
python3 harness.py --plan --topic "Open problems on roots of graph polynomials"
```

Live investigations require a signed-in Codex CLI or a configured provider adapter. The following command uses GPT-6.3 Astra with the Economy profile. It monitors the signed-in Codex account and allows up to 15 additional percentage points of five-hour usage.

```sh
python3 harness.py --live --name graph01 --area graphs \
  --topic "Open problems on roots of graph polynomials" \
  --model gpt-6.3-astra --profile economy --usage-cap 15
```

The [usage guard](CREDITS.md#monitor-the-five-hour-window) checks before and after each launch and polls active workers. Other account activity counts too. Meter updates can lag, so the guard cannot guarantee a hard billing ceiling. Omit `--usage-cap` for external providers.

To investigate one specific conjecture, include a primary source, version, statement number and exact question in `--topic`. Use only material you are authorized to send to the selected model providers.

## Continue a partial search

If `graph01` finished with a partial proof search, [continue the investigation](docs/running.md#continue-a-partial-search) within four hours of the source checks. Preview the extension first.

```sh
python3 harness.py --plan --continue graph01 --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

Replace `--plan` with `--live` to run it. After five attempts, a search limit of 15 allows up to ten more. Launch and token limits also include previous spending. The 15-point usage guard applies to the extension alone. The director reuses the saved literature review and solver results, then sends unresolved work to the next workers.

## Research workflow

| Stage | What happens |
|---|---|
| Selection | A scout proposes a precise target. A separate worker checks prior work, competing claims and the scope of the question. |
| Search | Workers pursue direct proofs, counterexamples, algebraic reductions or computational experiments. A worker can delegate smaller lemmas and specify dependencies. |
| Scheduling | The director ranks open branches, prunes failed dependencies and returns control to parent tasks. All descendants share the campaign budget. |
| Review | A referee examines the argument. A separate checker receives the draft without the referee's opinion. Revisions require another review. |
| Formal verification | With `--lean`, the harness compiles a theorem, audits its axioms, replays it and checks the exported proof with Lean4Lean. A worker compares the formal statement with the intended claim. |
| Handoff | The director saves the argument, review history, limitations and remaining obligations. The strongest live outcome is `human_review`. Nothing is published automatically. |

Workers can retrieve relevant notes from earlier investigations. A separate calibration command uses labeled questions to reorder strategy and prompt combinations for a research area. The [verification guide](docs/verification.md) explains the scope and tests for all eight capabilities.

## Inspect a run

Each investigation writes to `runs/<mode>/<name>/`. Start with the dossier and use the other files to check how the result was obtained.

| File | Contents |
|---|---|
| `dossier.md` | Statements, proofs, source reports, objections and decisions |
| `tree.json` | Branches, dependencies, experiments and scheduling decisions |
| `messages.json` | Assignments, results and handoffs |
| `novelty-*.json` | Public queries, ranked leads, abstracts, available paper excerpts and coverage gaps |
| `costs.md` | Estimated API cost for this investigation, with token costs, web search fees and totals for each worker launch |
| `usage.json` | Itemized USD estimates, campaign launches, raw tokens, weighted charges, durations, cache hits and optional five-hour readings |
| `status.json` or `pause.json` | Final outcome or reason the run paused |

The harness tracks [API costs](CREDITS.md#api-cost-tracking) automatically. Review a saved campaign or investigation without starting any workers.

```sh
python3 harness.py --costs graph01
```

For totals across live runs, use `python3 harness.py --stats`. The reports apply standard API prices to observed usage. They flag missing data and keep dollar estimates separate from the five-hour subscription meter.

## Further reading

- [Running investigations](docs/running.md) covers model routing, local experiments, queues, memory and calibration.
- [Verification and testing](docs/verification.md) explains the Lean toolchain, regression suite and evidence limits.
- [Budgets and usage](CREDITS.md) describes spending controls, profiles and resumption.
- [Research playbook](PLAYBOOK.md) gives a practical process for defining a target and reviewing a candidate proof.
- [Resource license](resources/LICENSE) covers the bundled screening data and mathematical checkers.
