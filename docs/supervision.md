# Inspect an investigation offline

[Run guide](running.md) · [Cost estimates](credits.md) · [Verification](verification.md)

Use a **job** name and the root containing `live/`. Save snapshots in a private directory outside the checkout and research history. These commands make no worker calls, network requests or changes to research records.

```sh
python3 -B harness.py --root "$ROOT" --summary "$NAME" > first.json
python3 -B harness.py --root "$ROOT" --summary "$NAME" --since first.json > second.json
python3 -B harness.py --root "$ROOT" --summary "$NAME" --since second.json
```

The first response has full `sections`. Apply each delta by replacing the sections in `changes` and deleting the keys in `removed`. An unchanged inspection returns empty changes and removals. Both formats carry a checksummed cursor scoped to the job and local path. Keep the latest response for the next inspection. Redirect to a different file each time. The cursor compares summary fields only. It cannot authenticate research artifacts or detect every change to detail omitted from a summary.

- During a run the director holds its lock. The summary reads the job ledger in read-only mode and shows pending work, branch and obligation counts and provisional cost. The ledger and tree can advance between reads. Wait until the job finishes or pauses for exports and parent accounting.
- Afterward the summary uses saved receipts. A pause takes precedence over an older outcome. Look for the stopping reason, attempts, job and phase costs, selected draft hash, repetition signals and warnings. Up to four obligations, two recent provisional findings and three branch obstacles appear. Excerpts can end mid-formula. Use exact evidence for mathematical work.
- `human_review` means the candidate still needs independent review. A finite check leaves untested cases open. Search counts only cover recorded activity. Missing events leave possible overlap unknown.

## Include parent usage

When the supervising session exposes reliable counters, provide a local JSON file. Use disjoint increments for this job only. Subtract the starting counters from the ending counters for each interval if the source is cumulative. Never add two cumulative readings or include worker usage already on the ledger. A parent session covering several jobs needs separate measured intervals or an explicit incomplete scope. Avoid estimated allocations.

```json
{
  "job": "graph01",
  "complete": false,
  "sessions": [
    {
      "id": "interval-1",
      "phase": "research",
      "model": "gpt-6.3-astra",
      "input_tokens": 1000,
      "cached_input_tokens": 500,
      "output_tokens": 100,
      "reasoning_output_tokens": 90,
      "web_search_calls": 1
    }
  ]
}
```

```sh
python3 -B harness.py --root "$ROOT" --summary graph01 --parent-usage parent.json
```

Give each interval a unique ID and one phase from `research`, `reporting`, `lean` or `publication`. The file declares whether all relevant parent intervals are present. Repeated IDs are rejected. The caller must establish that differently named intervals do not overlap. Session IDs stay out of the report. No private chat logs are scanned.

Input includes cached reads and cache writes. For separately priced writes supply `cache_write_input_tokens` and `cache_write_ttl` of `30m` or `12h`. Writes default to zero. Reasoning is a subset of output. Omit unavailable counters, including unknown web calls. Set `partial_stream` to true for interrupted telemetry. The sample contributes $0.0082 for tokens and $0.01 for search under the current price table. Its incomplete coverage leaves combined totals unknown.

`parent.phases` counts parent activity alone. `before_publication` adds the job once to research, reporting and Lean. `including_publication` includes publication too. Each amount separates known USD from a nullable total. Without a file, only harness costs are available. Estimates use saved worker prices and the local price table for parent counters. They do not alter guards, charge the account or measure subscription credits. Keep five-hour percentage points separate.

## Check spending evidence

For a saved job, inspect `sections.state.phase_reconciled`, `ledger_state` and `cost_complete` separately. A ledger mismatch replaces the job subtotal with the known SQLite estimate, leaves the total unknown and marks the archived phase and ticket details as disputed. Look in the exported `analysis.json` under `ledger_check` for the ticket differences. An unavailable ledger leaves only archival estimates. A matching ledger verifies internal consistency only. Provider invoices and subscription usage have different scopes.

## Interpret independent review

For literature checks, inspect `sections.literature` separately. Each entry gives the worker's `reviewer` recommendation, the effective `decision` and the [blocker category](novelty.md#interpret-the-decision), if any. A successful identifier check cannot establish that a published result covers the target.

The [archive check](verification.md#evidence-and-mathematical-judgment) reconstructs the candidate before applying the current independent verdict. A private export does not publish the result or grant acceptance.

`sections.state.independent_review` complements the original job status. An internal handoff can still say `human_review` after an independent assessment.

| Value | Effect |
|---|---|
| `unreviewed` | An intact candidate can be prepared for private review. |
| `verified` | An evidence-bound external verdict is on file. Publication still requires separate authorization. |
| `unsuccessful` | The private summary shows the optional `review_issue`. Candidate files and formal reuse are withheld pending reassessment. |
| `unbound` | A saved verdict lacks a current evidence match. Inspect the original record. |
| `synthetic` | Demo or scripted provider data. Keep it separate from research. |

A damaged archive can fail validation before a summary is produced. Synthetic, unsuccessful and unbound jobs omit the selected candidate and publication directory. Diagnostic files may still contain sensitive mathematics. Keep them private. The evidence locator stays in the local review record.

Python integrations using `Run(provider=...)` produce simulations. New provider jobs have separate target ledgers. Older jobs are recognized by their own simulation charges even when the top-level flag is absent. A job cannot switch between live and simulated receipts on resume. Use a disposable root for tests.

## Prepare evidence for review

```sh
python3 -B harness.py --root "$ROOT" --summary "$NAME" --export "$PRIVATE/new-bundle"
```

Choose a new directory outside `live/`. Combine with `--parent-usage` or `--since` as needed. The bundle always contains the full summary. Inspect all files locally as untrusted research material.

| File | Contents |
|---|---|
| `summary.json` | Full summary and cursor |
| `performance.md` | Existing job report plus optional parent estimates |
| `analysis.json` | Phase costs, strategy decisions, draft source tickets, synthesis inputs, retrieval and repetition signals |
| `mathematics.json` | Available target, provisional deductions, obligations, dependencies, review decisions and selected handoff |
| `verification.json` | Saved Lean theorem, axioms, source and export hashes, log hashes and outcomes when available |
| `manifest.json` | SHA-256 of every other file in the bundle |
| `publication/` | Eligible unpublished manuscript and optional Lean source for human inspection |

A strategy match indicates that an answer matched the draft or was supplied to its synthesis. It cannot establish which ideas were necessary. Retries, identical solver prompt hashes, identical proof text after trimming, overlapping reductions and repeated web actions can overlap. Independent checks may deliberately repeat work. Never count these signals as proven waste or subtract them from cost.

Publication preparation requires an unpublished, non-demo `human_review` candidate with a recorded source outside quarantine, paired passing reviews of the exact draft and target, initial and refreshed clearance and ready integration. Historical prompts without recorded hashes are flagged. Missing or inconsistent required receipts can block export. Quarantined deductions and checker alternatives cannot replace the selected proof. A local bundle confers no permission to publish.

[Modular Lean](modular-lean.md) exports the complete generated module graph and a build manifest for eligible drafts. Extraction checks the frozen specification, repair sequence, dependency pins and both statement reviews.

For Lean, extraction compares the recorded source with the submitted proposition and body, checks the saved logs against their hashes, reads the axiom audit and checks replay and independent kernel outcomes. A candidate also needs the matching internal statement comparison. This reads prior checks without running Lean again. Hashes help detect changes within local history. They cannot establish authorship, correctness, novelty or an independent verdict.

## Stop diagnosis

Read the last section of `performance.md` or `sections.state.failure` in a completed snapshot. Exports include the same diagnosis in `analysis.json`. New stopped jobs also record it in `usage.json`. Offline reads rebuild it from the current evidence, so a previous pause cannot override a later valid completion. Older jobs may show an inferred stage. The original files remain unchanged.

- Check the stage and recorded reason first. The category distinguishes a mathematical obstacle, operational interruption, structural validation failure or budget-related stop. A partial run that reached its configured solver limit can still have money left.
- Spend covers the job through the stop, including earlier sessions. Known search counts can be incomplete. An unknown total stays unknown, even when some charges are available.
- `offline_evidence` lists non-quarantined steps in the reconstructed proof history for inspection. Resume still checks the original receipts, freshness, permissions and guards. If validation itself fails, the live fallback reports the error and known spend and withholds reuse advice.
- `local_recovery` and `paid_launch_required` refer to moving past the stop. A null means the evidence cannot establish the answer. Reading a report or replaying archived decisions is always local. A recommendation never grants spending authorization.

For example, a reviewer can return `clear` while the literature gate returns `uncertain` with a `format` blocker. Inspect the comparison IDs and saved response. A local replay can explain a historical mismatch and show what a newer policy would decide. Only a fresh authorized review can supply new clearance. The recorded stop remains in force.
