# Budgets and usage

[Overview](README.md) · [Run guide](docs/running.md) · [Dispatch measurements](evidence/dispatch.json)

Start with the default `economy` profile. The following command previews limits without launching a worker.

```sh
python3 harness.py --plan --topic "Open questions in graph theory"
```

**A launch cap is a hard count of worker processes. A token allowance is an estimate.** One worker can make several inference or search requests. Usage arrives after execution, so active calls can exceed the remaining token allowance. Set provider spending limits separately if you need a fixed monetary ceiling.

## Choose a profile

| Profile | Concurrent workers | Strategies | Solver launches | Depth | Draft repairs | Campaign launches | Token allowance |
|---|---:|---:|---:|---:|---:|---:|---:|
| `economy` | 2 | 2 | 5 | 2 | 1 | 12 | 90,000 |
| `balanced` | 3 | 3 | 8 | 2 | 1 | 18 | 160,000 |
| `intensive` | 4 | 4 | 14 | 3 | 2 | 27 | 260,000 |

The solver limit covers the proof tree and all its descendants for one investigation. The campaign launch cap covers every stage across all queued targets, including source checks, reviewers, repairs, synthesis and formalization. A campaign may pause before exhausting the solver limit to preserve room for review.

For one approach with no proof repair, use `--workers 1 --strategies 1 --search 2 --repairs 0 --cap 8`. To inspect a target before investing in proof search, use `--cap 2`. If the target clears the initial review, the director pauses before starting solvers.

## Interpret usage

The run's `usage.json` includes a campaign ledger, durations, prompt sizes, reported token counts, cache hits and uncertain charges. Use `python3 harness.py --stats` for totals across live runs in the same root.

| Control | Default | Behavior |
|---|---:|---|
| `--cap` | 12 | Counts launches, including failed attempts. |
| `--tokens` | 90,000 | Limits new reservations based on remaining campaign tokens. |
| `--reserve` | 8,000 | Reserves at least this many tokens per worker. Large prompts increase the reservation. |
| `--seconds` | 3,600 | Limits elapsed time per invocation. |
| `--timeout` | 480 | Limits seconds per model process. |
| `--context` | 30,000 | Limits characters in one worker prompt. Optional notes are omitted before mandatory inputs. |
| `--experiments` | 3 | Limits distinct local experiments per investigation. |

The controller reserves capacity in SQLite before dispatch. It replaces the reservation with reported input plus output tokens after completion. Cached input is already included in input usage. Missing telemetry leaves the reservation in place and stops further dispatch in that invocation. Billing depends on model rates, cache discounts, reasoning and tools.

## Resume a campaign

Repeat the original command with the same name, topic, root and configuration. Raise `--cap` or `--tokens` to extend a budget. For example, use `--cap 14` to allow two additional launches after twelve. The elapsed timer restarts. Call and token counts persist.

The controller validates cached inputs and output hashes. Discovery and source reviews expire after four hours. Start a new campaign after expiry. To add formalization to a recent single investigation, repeat its command with `--lean` and a configured toolchain. Allow two additional launches for the formal proof and statement comparison, plus one per repair.

## Offline dispatch audit

Run `python3 audit_costs.py` to repeat these scenarios using scripted responses and the actual scheduler. The byte counts measure UTF-8 prompt text. They exclude schemas, tool calls, internal instructions and model output.

| Scenario | New launches | Prompt bytes |
|---|---:|---:|
| Existing resolution found at the first source check | 2 | 4,609 |
| Two branches, first draft accepted | 10 | 24,522 |
| First draft rejected and repaired | 12 | 29,017 |
| Same repair with the full literature checklist | 12 | 37,169 |
| Completed investigation resumed | 0 | 0 |
| Same target selected under another name | 1 | 1,878 |

The compact checklist saved 8,152 prompt bytes in the repair example. This measures input size only. Use `--full-venues` for the [detailed search protocol](resources/prior-art-venues.md) when coverage matters more than prompt length.
