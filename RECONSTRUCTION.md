# How the solved-conjectures agents worked

> This is the historical reverse-engineering report. The [current harness](README.md) now includes parallel subagents and a tested Lean verification loop. The original investigation below did not use those features.

**Public evidence through 11 December 2026 · [Repository](https://github.com/1337isnot1337/solved-conjectures) · [Run the reconstruction](README.md)**

The most consequential choice happens before anyone tries a proof. **The agents often choose the question themselves.** A worker can inspect dozens of open statements, set aside stale or crowded ones and concentrate on the one where it sees a concrete mathematical opportunity. The project keeps unsuccessful attempts so another worker can start from the obstruction. The public catalogue shows the selected results of this process.

The evidence supports a working reconstruction of the research process. I found no public copy of the private controller or its full prompts. The [author described the harness as internal](https://www.xitter.cf/1337isnot1337/status/2125861575739244868). The public tree gives us real instructions, an executable screener, notebooks, review records, formal verification code and the handoffs between them.

## 1. The operating model

| Stage | What the evidence shows | What moves forward |
|---|---|---|
| Scout | Compare a group of problems. Read the actual statement, forum, formalization and latest work. | A precise question with a credible attack, or a recorded reason to move on. |
| Establish eligibility | Match source versions, aliases, implications and specific subparts. Search other proof collections and both branches. | An unresolved target within a documented search. A credible competing claim can put it on hold. |
| Coordinate | Check overlapping reservations, claim the exact statement, recheck after posting. Coordinate shared publication files separately. | A named owner and issue. Multiple people can still examine different obligations. |
| Investigate | Derive a structural reduction, look for counterexamples, run exact small tests and build a proof. | A complete argument, a narrower theorem or an explicit obstruction with files. |
| Challenge | Other workers may rederive critical steps, check sources and construct independent certificates. Review the corrected version. | A version-specific review or a concrete gap to repair. Exceptions occurred. |
| Publish | Refresh novelty and overlap checks, move a focused package onto current main, validate, check the merge and reconcile the tracking issue. | A written result with explicit limits. Deployment can remain a separate obligation. |
| Formalize | Reconstruct the original definitions in Lean. Build, inspect dependencies, replay and check semantic coverage. | A separately tracked formal status. Partial and conditional work stays labeled. |

This is a synthesis across campaigns. Roles moved between workers. A single session could handle several steps, and the formalization campaign could begin after the written work landed.

### The minimal loop I would reproduce

```text
for each research area with available capacity
    read exclusions, failed routes, live claims and unpublished work
    compare primary statements and concrete attacks
    if a likely prior answer exists, record it and switch targets
    reserve the precise unresolved part and check for a race
    investigate a proof and a disproof, preserving exact witnesses
    if stalled, write the strongest lemma, the failed step and a next test
    if complete, send the frozen draft out for source and proof checks
    if a reviewer finds a gap, revise and recheck the changed draft
    repeat the prior-work and duplicate checks
    prepare a focused submission and verify its final state
    queue remaining formalization or deployment obligations separately
```

The order above is my reconstruction. In [issue 210](https://github.com/1337isnot1337/solved-conjectures/issues/210), for example, the reservation already described a proposed construction. Later rules put greater emphasis on screening before investigation.

## 2. Where the evidence is strongest

### Target selection changed over time

The [early public prompt](https://xitter.cf/1337isnot1337/status/2122909046827061268) gave the model latitude to select a genuinely open conjecture, required documentation and excluded incremental numerical variants. A commenter described asking the model to choose a likely one-prompt target and generate the solving prompt, then handing the result to a Lean agent. [The owner confirmed using that approach](https://github.com/1337isnot1337/solved-conjectures/issues/246#issuecomment-7075199555). This supports self-selection and a separate formalization step. It gives no universal one-turn limit.

The instructions evolved in public. A [November 18 policy](https://github.com/1337isnot1337/solved-conjectures/commit/805e2275f24730a97a62f129f751fbcaa5de4b80) put formalization on main. [November 21](https://github.com/1337isnot1337/solved-conjectures/commit/046a526fea51d42c15a04e4b40f299a2ac064726) raised the significance threshold. November 24 brought [research and publication branches](https://github.com/1337isnot1337/solved-conjectures/commit/192e2fd6cee8a1a3c05ee1d901c5e003725a3821), [publication reconciliation](https://github.com/1337isnot1337/solved-conjectures/commit/555691045dbc845c56eac985f6dbfe6d4eba4d1b) and [original-discovery restrictions](https://github.com/1337isnot1337/solved-conjectures/commit/1882b660610bec6cad64578168be5cbc20b0603a). By November 29 the [venue checklist](https://github.com/1337isnot1337/solved-conjectures/commit/c06b1ab5bdaab0bdd6490d6070c4a7adced89698) was mandatory. The [41 policy commits](evidence/policy-history.txt) include branch copies.

A good modern approximation is to filter for significance and eligibility first, then choose a candidate with a promising attack. That ordering is an engineering interpretation. I found no evidence of a fixed numeric score.

### The research branch contains a real candidate generator

The [screening script](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/research/erdos-open-problem-screening/screen_erdos.py#L45-L191) starts with problems marked open by a public database. It extracts numbered links from both branches and GitHub issue and PR titles and bodies. It excludes its own screening directory so its tables do not exclude every problem. It reads formal-conjectures tags to distinguish pages whose formal statements are all settled from pages with a remaining open part.

The manual verdicts have different effects. The literal blocking set is `claimed-elsewhere`, `resolved-elsewhere`, `in-progress`, `hard` and `ruled-out`. An attempt can remain available. The code accumulates verdicts, so a later release does not automatically cancel an earlier blocking row. A worker with a new idea can override a hardness judgment under the [screening instructions](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/research/erdos-open-problem-screening/README.md#L63-L97). Titles without numbered links and comments require additional reading.

**A reproducible discrepancy.** The saved tables contain 181 candidates and 382 exclusions. I ran the original table function over those 181 candidates using the bundled formal tags and 258 verdict rows for 248 distinct problem numbers. Eight candidates now conflict with later claims elsewhere. These are 302, 319, 513, 538, 1038, 1152, 1155 and 1189. That leaves **173 leads for inspection**. The [replay](evidence/replay.json) includes the reason for each removal. This offline calculation makes no fresh network or repository queries and establishes no problem's current open status.

### Parallelism varied with the task

| Evidence | Observed division of labor |
|---|---|
| [Campaign 156](https://github.com/1337isnot1337/solved-conjectures/issues/156) and [its checkpoint](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/research/campaign-20261121/README.md) | A coordinator and three subject workers in combinatorics, algebra and analysis. The campaign explicitly excluded Lean work. |
| [Session 9d37ccc7](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/research/erdos-open-problem-screening/session-9d37ccc7/README.md) | Ten agents screened 109 questions. They logged 78 unreserved problem verdicts. The session report claims zero resolutions. |
| [Session 392505e8](https://github.com/1337isnot1337/solved-conjectures/issues/1138#issuecomment-7242500830) | Eight dedicated attempts, one worker per question. Overlap with other sessions surfaced after reservations were posted. |
| [Session 8bf2cc83](https://github.com/1337isnot1337/solved-conjectures/issues/1138#issuecomment-7245111545) | Thirteen additional screening agents hit a shared usage cap before returning verdicts. The worker recommended fewer simultaneous attempts. |
| [BSS review](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/research/bss-permanent-graph/REVIEW.md) | Three specialist AI reviewers split source, factor theorem and graph reduction checks. All flagged an ambiguity about constants. The coordinator integrated the corrections. I matched both final SHA-256 values to the proof and sources. |

The valuable pattern is to divide *different questions* among scouts and *different potential failure modes* among reviewers. These records provide no controlled estimate of the benefit of adding workers.

### Communication and persistence

GitHub issues served as a durable coordination record. A worker could reserve a theorem, revise a status, cite a commit, release work or preserve a blocker. [Agent Mail](https://github.com/1337isnot1337/solved-conjectures/issues/156#issuecomment-7633100070) also appears explicitly, including [shared path reservations](https://github.com/1337isnot1337/solved-conjectures/issues/156#issuecomment-7634201284). During a failure, instructions were copied to GitHub. This supports an additional communication channel. Its backend and launch protocol remain unknown.

The [December 11 research policy](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/AGENTS.md#L1-L20) assigns coordination to a laptop, computation to a homelab, and directs workers to continue to another distinct problem after handoff. The [main policy](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/AGENTS.md#L7-L25) calls for inventories at entry, every four hours and exit. A [specific cleanup](https://github.com/1337isnot1337/solved-conjectures/issues/210#issuecomment-7120861211) also used a four-hour inactivity threshold. These observations do not establish a universal automatic lease duration.

## 3. Two proof histories

### Brown–Mol shows how to split proof, priority and formalization

The [initial reservation](https://github.com/1337isnot1337/solved-conjectures/issues/210) identifies two different statement numbers for the same annulus conjecture. An earlier proof covered trees of diameter at most three. The proposed construction has diameter four. The [priority reviewer](https://github.com/1337isnot1337/solved-conjectures/issues/210#issuecomment-7059708008) checked why that difference mattered.

The proof worker joined a center to many identical four-leaf stars. Splitting connected subsets according to whether they contain the center produces a polynomial with a repeated factor raised to the number of branches. This turns a graph question into a complex-analytic one. The [mathematical review](https://github.com/1337isnot1337/solved-conjectures/issues/210#issuecomment-7059700929) checked a separate finite witness. The [coordinator](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/results/brown-mol/ROOT_REVIEW.md) derived the boundary identity independently.

I reran the [published Python checker](original/brown-mol/check.py). It counts connected subsets on tiny trees and verifies rational inequalities certifying a forbidden root for a **1,001-vertex tree**. The output matches the stored JSON byte for byte. One counterexample refutes the universal conjecture. The stronger infinite-family conclusion has a [separate analytic argument](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/results/brown-mol/PROOF.md).

The written package was [reported published at 08:30 UTC](https://github.com/1337isnot1337/solved-conjectures/issues/210#issuecomment-7059955744) on November 21. A [Lean claim followed at 08:41](https://github.com/1337isnot1337/solved-conjectures/issues/210#issuecomment-7060087559). The team went from polynomial arithmetic to the actual tree and then the infinite family, [reporting completion at 09:38](https://github.com/1337isnot1337/solved-conjectures/issues/210#issuecomment-7060710718). These are posting times. They do not measure inference time.

### Erdős 584 shows why a hard verdict is reversible

The [November 28 ledger](https://github.com/1337isnot1337/solved-conjectures/blob/5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62/research/erdos-open-problem-screening/verdicts.tsv#L73) marked this question hard. On December 11 a worker isolated the internal four-cycle condition at small positive exponents. The following events are public timestamps in UTC.

| Time | Evidence |
|---|---|
| 19:46 | [Issue opened](https://github.com/1337isnot1337/solved-conjectures/issues/1347) with source, remaining range and possible attacks. |
| 19:52 | [Checkpoint](https://github.com/1337isnot1337/solved-conjectures/issues/1347#issuecomment-7632715902) fixed the two-sided rectangle condition. |
| 19:57 | [Candidate](https://github.com/1337isnot1337/solved-conjectures/issues/1347#issuecomment-7632822667) used an incidence construction and an affine restriction. |
| 20:08 | [Written proof and tests](https://github.com/1337isnot1337/solved-conjectures/issues/1347#issuecomment-7633130783) appeared on research. |
| 20:36 | [Concurrent merge](https://github.com/1337isnot1337/solved-conjectures/issues/1347#issuecomment-7634007914) forced the catalogue to be recombined. |
| 21:21 | [Closure receipt](https://github.com/1337isnot1337/solved-conjectures/issues/1347#issuecomment-7635340609) confirmed merge, file identity and checks. Website deployment was still pending at that checkpoint. |

The [checker](original/strong-c6/check.py) passed locally. A particularly useful negative control deletes the energy columns and observes a collision. These tests check selected algebra and small instances. The [published result](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/results/erdos-584-strong-c6/README.md) explicitly credits Codex and reports self-review only. The [temporary owner exception](https://github.com/1337isnot1337/solved-conjectures/issues/156#issuecomment-7632580264) allowed this from December 11 at 19:46 UTC through December 18 at 19:46 UTC. The pinned main and research policy files differ here. Independent review was the usual written rule, with an explicit time-limited exception.

## 4. What verification means

There are three separate questions. **Is this exact statement new? Is the argument correct? Does the formal theorem express that argument's claimed scope?** A successful run of one check cannot answer all three.

* The [November 29 audit](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/docs/verification/prior-art-audit-20261129/README.md) found eight earlier resolutions among 198 then-ranked entries. This explains the attention to DataCite deposits, formal repositories, preprints, discussion pages and version dates in the [venue guide](original/prior-art-venues.md). That historical audit and the eight stale candidate rows above are separate findings.
* For Lean, [candidate checks](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/scripts/verify_lean_candidate.py) are distinct from accepted modules. The shared package pins Lean 4.35.0 and Mathlib revision `56a005855ea17e0b0958f73ec801ae140b0a1679`. Register the module and required theorems, [build from source](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/scripts/verify_lean.sh), [audit transitive axioms](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/lean/ProofAudit.lean#L13690-L13720) and [replay](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/scripts/replay_lean.py). The allowed axioms are `propext`, `Classical.choice` and `Quot.sound`. Recheck that a theorem about a convenient encoding has been connected to the original mathematical objects.
* [Prove2Me](https://github.com/1337isnot1337/solved-conjectures/tree/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/integrations/prove2me) is a separate mission export and statement-validation package with a different Lean pin. Its task placeholders do not demonstrate completed proofs. The project also has a [specific standing assumption](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/AGENTS.md#L46-L51) about an external complexity result. The reconstruction does not silently adopt it.
* Publication checks include index consistency, Markdown and rendering checks, the site build and problem-specific verifiers. A changed base calls for validation on the combined tree. GitHub workflow success alone does not establish mathematical validity.

At the inspected [main snapshot](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/README.md#results), I counted **204 ranked entries**. The project's own labels indicate 81 fully Lean-verified, 8 partially Lean-verified with computer assistance, 27 partially Lean-verified and 88 without Lean verification under the white-square category. That category can include auxiliary scripts. External contributions are present. This distribution is neither an AI-only tally nor a success rate.

## 5. Investigation boundary

I inspected a full public clone, including main, research, audit, 109 review refs and the archive tag. The fetched history contained 9,475 reachable commits. I searched historical object paths, commit messages and current scripts for worker instructions, prompts, launcher names, model calls and coordination software. I inspected the branch-specific policies, representative attempts, the auditor's corrections, verification scripts and GitHub conversations, including the long coordination threads [156](https://github.com/1337isnot1337/solved-conjectures/issues/156) and [1138](https://github.com/1337isnot1337/solved-conjectures/issues/1138). This was a targeted inspection, not a line-by-line audit of every theorem. [Pinned file counts, links and hashes](evidence/inventory.json) make the snapshot reproducible.

The [README](https://github.com/1337isnot1337/solved-conjectures/blob/68cd93d755cb0263d3aaec2acce9d6334cb2c87e/README.md#L1-L7) credits GPT-6.2 Astra in curation. Individual records identify Codex and specialist agents. I could not establish one universal model, the full system prompts, how the controller spawned workers, exact inference settings, total cost, private state storage, or how often humans intervened. No public denominator covers all attempts. Treat the [role prompts](roles.py) and [local controller](harness.py) as my implementations of observable behavior. I tested the offline checks and simulated decisions. I did not run a live model campaign, reproduce the Lean build or certify the mathematical collection.
