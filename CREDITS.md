# Credit efficiency review

**Start with economy.** Run `python3 harness.py --plan --topic "your question"` to see the configured ceilings without starting workers. A live run must explicitly include `--live`. The bundled demo, tests, inspection, historical replay and cost audit require no model account.

| Profile | Concurrent workers | Opening approaches | Total solver calls allowed | Max depth | Proof repairs | Campaign launches | Token allowance |
|---|---:|---:|---:|---:|---:|---:|---:|
| economy | 2 | 2 | 5 | 2 | 1 | 12 | 90,000 |
| balanced | 3 | 3 | 8 | 2 | 1 | 18 | 160,000 |
| intensive | 4 | 4 | 14 | 3 | 2 | 27 | 260,000 |

The campaign launch cap includes discovery, source audits, every worker, repairs, review, synthesis and optional Lean calls. The smaller solver allowance covers the entire proof tree. It is shared among all descendants. The campaign cap can intentionally pause a costly path before it finishes.

For the cheapest single approach, use `--workers 1 --strategies 1 --search 2 --repairs 0 --cap 8`. This sacrifices parallel exploration. `--cap 2` can be used for an initial scout and source audit. The director pauses before attempting proof search. Resume by raising the cap under the same run name. If you plan to add Lean later, use the same topic and name and add `--lean` while the source audit remains fresh. Allow at least two more calls for formalization and semantic review, plus one per repair.

## Where calls are saved

* The scheduler handles routing, search scoring, reservations, memory, budget enforcement, experiment execution and checkpoint writing locally. These tasks do not require model launches.
* Profiles bound breadth, depth, proof attempts, experiments and revisions. A first complete candidate stops new speculative branches, subject to the requested independent attempt. Repeated experiments share a receipt. Repeated failed requests and unchanged proof repairs stop.
* A duplicate local target stops after the scout. A blocking source audit stops before solvers. A failing referee skips the checker on the rejected version. A single complete branch usually bypasses synthesis. The mandatory review path still applies.
* A new campaign item needs estimated room for a minimal successful investigation. The planner reserves room for review before more search. Individual attempts can still exceed estimates.
* Only discovery, literature checks and the referee request web access. The default adapter disables nested agent tools, apps and shell tools. Proof workers request bounded local arithmetic through the director. Keep `--blind` and broad parallel profiles for investigations that justify the extra work.
* Compact venue instructions replace two full copies of the historical guide by default. Use `--full-venues` when the detailed guide matters. A short checklist can miss sources. The two audit gates remain distinct.
* Reuse a campaign name to resume within four hours. Cached inputs include the prompt, schema and model route. Changed evidence fails closed. The four-hour freshness check applies to discovery and source audits. A new campaign has its own budget.

## Offline measurements

I ran `python3 audit_costs.py` with deterministic responses and the actual scheduler. These numbers count dispatches and the UTF-8 prompt bytes supplied by the harness. They exclude model-internal instructions, tool events, schemas, generated responses and billing rates. [Machine-readable results](evidence/dispatch.json)

| Scenario | New worker launches | New prompt bytes |
|---|---:|---:|
| Prior resolution found | 2 | 4,610 |
| Two branches, checks pass on first review | 10 | 24,534 |
| Rejected draft, repaired and checked | 12 | 29,029 |
| Same repair with full venue guide | 12 | 46,327 |
| Resume the completed repair | 0 | 0 |
| Same target under a different name | 1 | 1,878 |

The compact guide cut 17,298 prompt bytes (37.3%) on this fixture. This experiment does not establish a percentage reduction in provider credits or any improvement to open-problem performance.

## Limits and accounting

`--cap` is a persistent hard count of process launches under the campaign name and root. `--tokens` is a dispatch threshold. SQLite reserves the larger of `--reserve` (default 8,000) and a prompt-size estimate plus 2,000 before each call. The ledger replaces the reservation with reported input and output usage after the call. Cached input is already included in input usage. A timed-out call without telemetry retains its reservation. Missing usage stops further dispatch in that invocation. Failed attempts and interrupted reservations stay counted.

One Codex launch can contain multiple inference requests, searches and tool interactions. Telemetry arrives after execution. In-flight calls can overshoot a token threshold. Server-side pricing, cached input rates, reasoning, web costs and model multipliers can differ. **There is no exact conversion to credits or hard currency cap here.** Inspect provider usage separately. `usage.json` reports the whole campaign ledger, including duration, prompt bytes, measured usage, unknowns and cache hits.

Default elapsed-time controls are 3,600 seconds per invocation and 480 seconds per model process. Adjust `--seconds` and `--timeout` as necessary. The timer restarts on resume. Call and token totals persist. `--context` defaults to 30,000 characters of mandatory and optional prompt input per worker. `--experiments` defaults to three distinct local recipes per investigation. No perpetual background service or scheduled job is installed.
