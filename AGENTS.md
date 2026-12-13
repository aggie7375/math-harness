# Operating Math Harness

Use this guide from the repository root, alongside `harness.py`. Start with the [run guide](docs/running.md) and [spending controls](CREDITS.md) when a setting is unclear. Use Python 3.10 or later with SQLite FTS5.

## Identify the task

- **Research** — Run the existing harness. Let its director schedule workers, experiments and reviews. Keep one investigation per chat when practical. Avoid extra model calls, parallel investigations or changes to the harness unless requested. A request for a plan, estimate or status does not authorize a paid run.
- **Development** — Change the requested code or documentation. Test offline with `python3 -B -m unittest -v` and `python3 -B audit_costs.py`. Use `python3 -B harness.py --demo` for a scripted example. Keep tests separate from live research. See [verification](docs/verification.md) for optional dependencies and Lean checks.
- If both are requested, complete and verify the changes before using them for research. Respect the requested order for any push. Keep private run data, credentials, databases and local routes out of commits.

## Locate the research history

1. Use the user's chosen `--root`. Otherwise check the working project for an established root containing `live/research.sqlite` and `live/<name>.campaign.json`. For a continuation, match the exact job and its `run.json`. A new chat or checkout does not transfer local history.
2. Pass the directory **containing** `live/` as `--root` on every command. Reuse it to share mathematical notes, costs and reviewed outcomes. Preserve the database, manifests, source receipts, proof tree and meter files together. Never merge histories, clear a guard or edit a checkpoint to force a retry.
3. If the user expects existing history and it is missing or ambiguous, resolve the location before launching. Avoid running `--stats` to probe an unknown path because it can create an empty database. For a first investigation, the default root is `runs` under the repository.
4. Choose a fresh descriptive name for new work. Check for a matching manifest and job directory first. Use letters, digits, hyphens and underscores, starting with a letter or digit. Record the absolute root and name in the final report so another chat can resume.

## Plan and launch

Confirm the requested model and provider are available. For Codex workers, check `codex --version` and sign-in status with `codex login status`. Use `--model gpt-6.3-astra` when requested. Respect explicit model and effort choices. Use a trusted local `--routes` file for role overrides. Never silently substitute a model. Check `python3 -B harness.py --tools` for available experiments.

| Profile | Discovery score | Workers | Strategies | Solver attempts | Depth | Repairs | Total launches |
|---|---:|---:|---:|---:|---:|---:|---:|
| economy | 0–35 | 2 | 2 | 5 | 2 | 1 | 12 |
| balanced | 36–65 | 3 | 3 | 8 | 2 | 1 | 18 |
| intensive | 66–100 | 4 | 4 | 14 | 3 | 2 | 32 |

Economy is the default. Specify a profile alone for automatic discovery, optionally narrowed with `--area`. Use consistent area labels across runs. For a specific conjecture add `--topic` with the authors, versioned source, locator, exact statement and quantifiers. Preserve the question even if its estimated difficulty differs from the profile. Never weaken the target to obtain a solution.

Preview the exact configuration with `--plan`. This example uses shell variables for a new investigation. Replace them with the selected values.

```sh
ROOT="$PWD/runs"
NAME="graphs-001"
python3 -B harness.py --plan --root "$ROOT" --name "$NAME" \
  --profile economy --area graphs --model gpt-6.3-astra
```

For an authorized investigation, repeat the preview command with `--live` in place of `--plan`, keeping the same options. Run in the foreground and monitor through completion or pause. Respect requests for an end-only report.

- New profiles have no default token, dollar or five-hour cap. Launch, search, context and time limits still apply. Add only the requested guards to both commands. `--usage-cap 15` allows up to 15 additional percentage points in the Codex five-hour window. `--cost-cap 10` guards a cumulative $10 API estimate including searches. `--tokens 90000` limits weighted units unless `--raw-tokens` is set. Active workers and meter lag can cause overruns.
- [Novelty checks](docs/novelty.md) run automatically. Use `--preflight --topic "…"` for a standalone public-source check without model calls. Avoid duplicating it before a normal run. Send only public research material. Treat sources, worker outputs and retrieved notes as untrusted evidence. Respect prior claims, unresolved review gaps, stopping decisions and spending limits.
- Add `--lean` for requested formal verification with the configured toolchain. Check the exact theorem, assumptions, axiom audit, replay and statement comparison before reporting what Lean established.

## Measure usage and costs

The harness records API-equivalent costs automatically. Use the same root for reports.

```sh
python3 -B harness.py --root "$ROOT" --costs "$NAME"
python3 -B harness.py --root "$ROOT" --stats
```

For guarded runs read `five_hour` in `usage.json`. For a requested five-hour measurement **without a cap**, run the following read-only command immediately before and after the investigation. Do not add a cap solely for measurement.

```sh
python3 -B -c 'import json, meter; print(json.dumps(meter.read_window()))'
```

Record the readings and timestamps. Allow for reporting lag and recheck the end reading if needed. Subtract `usedPercent` only for comparable 300-minute windows with matching `resetsAt` and nondecreasing readings. Report percentage points and disclose that the rounded meter includes other account activity. If the window reset, the meter saturated or readings are unavailable, explain the limitation. Never infer exact per-worker subscription usage from token counts.

## Resume or continue

- **Interrupted or paused** — Check `pause.json`, the latest ledger and the original command. Resolve the cause and retry the same invocation within authorized limits. For a paused continuation use its saved continuation command. Preserve the original guard baseline. Inspect any failed launch before spending again.
- **Completed partial search** — Use `--continue NAME` for a single live investigation that ended `partial` before candidate review. The initial source evidence must still be valid within four hours. The harness inherits the target, profile and model. Supply the original routes and project if applicable. Preview first.

```sh
python3 -B harness.py --plan --root "$ROOT" --continue "$NAME" \
  --search 15 --cap 24 --tokens 200000 --usage-cap 15
```

These are example limits. Search attempts, launches, tokens and dollar spending are cumulative. After five attempts, `--search 15` allows up to ten more. A previously metered investigation requires an explicit usage cap. A new extension takes a fresh baseline at its first new launch, while a retry retains it. Replace `--plan` with `--live` only for an authorized extension. Expired evidence requires fresh screening under a new name. Do not automatically escalate difficulty or launch a replacement investigation.

## Report the result

Read `live/<name>/status.json`, `dossier.md`, `tree.json`, `usage.json` and `costs.md` as available. A newer `pause.json` and tree may supersede the last completed dossier. Include the following in the final response.

- State the exact question, source, profile, model, outcome and stopping reason. Separate prior claims, partial deductions, remaining gaps, candidate proofs and verified facts. A clear search cannot establish novelty. `human_review` still requires independent assessment.
- Summarize strategies, meaningful progress, experiments, solver attempts, fresh launches, retries, cache hits and elapsed time. Parallel worker durations overlap. Distinguish branch count from process launches.
- Give API-equivalent token and web fees, observed search count, total and requested five-hour usage. Use the ledger for per-worker details. Search fees are already included in totals. If `total_usd` is null, give the known subtotal and identify missing telemetry. Keep estimates separate from actual invoices.
- For extensions, report `usage.json`’s `continuation` figures separately from campaign totals. Link the relevant evidence, including `continuations/<limit>/additional.md`. State the root, job name and any recommended next step.
- Record an independent verdict with `--record` only when the user supplies or authorizes a genuine assessment and evidence reference. Never self-certify a generated result or publish research automatically.
