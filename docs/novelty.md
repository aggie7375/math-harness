# Screening for earlier solutions

[Overview](../README.md) · [Run guide](running.md) · [Budgets](credits.md)

Run [the labeled novelty benchmark](evaluation.md#check-novelty-classification) offline to inspect false positives and missed prior claims.

## Checking a proposed solution

New profiled investigations include the assessor’s attack, rationale and impact for the specific candidate in `prior_evidence.candidate_lead`. An automatic round can review several candidates. Each reviewer sees only the matching proposal, kept separate from the exact target and the list of public results. The lead is unverified and cannot establish priority. The registry query planner uses public question metadata. Reviewers must keep private drafts and leads out of search queries.

The initial reviewer checks earlier sections of the original source, including definitions, formulas, examples and cited results. The reviewer records a locator, the scope of the results and how the proposed construction fits or fails their hypotheses. A missing or incomplete check blocks clearance. Renewals and final review repeat the source check independently. The final reviewer receives the draft claim and scope without the assessment lead.

| Classification | Meaning and effect |
|---|---|
| `explicit_resolution` | A public source directly answers the question. Report `prior`. |
| `immediate_consequence` | A direct substitution or combination of existing results settles the whole question. Report `prior` even when nobody explicitly names the question. |
| `possible_new_application` | A substantive mathematical step remains. Describe that step before clearance can be considered. This label makes no priority claim. |
| `no_match` | The reviewer found no applicable resolution. The usual checks still apply. |
| `unresolved` | Material uncertainty blocks clearance. |

A conflicting recommendation of `clear` becomes `uncertain`. The extra check can veto clearance and cannot overturn a prior claim, conflict, missing comparison, failed fallback or duplicate. The reviewer supplies the mathematical judgment. The software validates required fields and consistency but cannot certify that the literature search was exhaustive.

### Erey Question 4.1

[Erey’s question on page 8](https://arxiv.org/pdf/2104.00600v1#page=8) asks about a strict increase in average domination order after deleting a non-pendant edge. The proposed witness is the four-vertex path. [Page 3](https://arxiv.org/pdf/2104.00600v1#page=3) gives a formula for graphs constructed by attaching leaves. Attach one leaf to each vertex of a single edge to get the path. Start instead from two isolated vertices to get the graph after deletion. Both averages are 8/3. The formula implies the counterexample even though it uses different terminology. The [scripted regression](../tests/test_implications.py) checks that this comparison can stop the candidate before any proof worker starts.

Check `--summary` under `sections.literature` for each classification and effective decision. Inspect `performance.md` and the reviewer’s `source_review` for the reasoning. The job manifest records `capabilities.source_review=1`. Older investigations keep their saved review contracts and decisions. The new check uses the existing reviewer call and can increase prompt and response length. All context and spending guards still apply.

## Check a public question before using a model

```sh
python3 harness.py --preflight \
  --topic "Brown and Cameron, Maximum Modulus of Independence Roots of Graphs and Trees, Conjecture 4.4, arXiv:1812.09775v1"
```

This command prints a JSON report without launching a model, reading the Codex account meter or creating a campaign. It uses network access. Supply public material only. The search sends short phrases, author names and source identifiers derived from the topic to external services. It never needs a proof draft.

Give the authors, title, exact conjecture number and arXiv ID or DOI where possible. A short label such as “Conjecture 4.4” can refer to many different questions. The search also tries broader topic phrases because a solution can have a different title and may be absent from citation lists.

### How the harness chooses search terms

The planner separates the author list, statement number, mathematical topic and source ID. For example, “Huang, Zhang and Chen, A note on tree-cycle Ramsey numbers” yields all three surnames and the terms `ramsey`, `tree` and `cycle`. Separating the words also finds titles containing “tree–odd-cycle.” Common phrases such as “every odd integer” and “finite simple” carry little information on their own. The literature check retains the original title terms when the selected source ID, statement number and authors agree.

Automatic scouts provide title, surnames and mathematical keywords separately. Public queries use a source ID, mathematical phrases and author names with a numbered locator where available. For example, `q-Narayana` and `unimodality` describe the subject better than the notation phrase `brackets denote`. The planner filters common notation terms from the fallback phrases. The candidate's statement and source still control the question under review.

OpenAlex gets a direct DOI filter for the original arXiv identifier and up to three additional arXiv papers named in the topic. The ranking considers title overlap, authors and references to the target. A bibliography entry alone cannot trigger a prior-proof warning. A declarative title giving an affirmative or negative answer directly to the requested locator can trigger a warning. Questions and conditional wording do not qualify through this rule. The normal citation, subpart, negation and scope checks still apply.

### Resolution claims and caveats

The classifier checks the locator and nearby assertion, including direct truth values, declarative answers and refutations. It preserves question marks before splitting clauses. A qualifying `claim_qualifier` can mark a question, failed attempt, withdrawal, tentative claim, conditional result or negation. These leads stay available for comparison. A question title can still accompany an abstract that independently identifies and resolves the target. Conflicting withdrawal metadata for the same URL sends the claim to review. A different version needs its own check.

New screens retain sibling results in the full receipt. When an exact part is already present and no joint coverage requires the other hits, the inline summary omits sibling-only abstracts and records their count. A sibling alone remains visible. Existing receipts retain their original prompt policy. See the [offline retrieval benchmark](evaluation.md#replay-retrieval).

### Numbered subparts

Write the requested part next to the problem number, for example `Erdős Problem #1082(i)`, `Conjecture 4.4(b)` or `Question 7, Part 2`. The planner also reads common repository forms such as `erdos_1082.parts.i` and `#Conjecture-4.4/b`. The parent citation stays in the public query so that a paper covering several parts can still be found. The local specification and screening receipt include the part. A cached public response can serve two parts, with scope evaluated separately for each.

- An explicit resolution claim for the requested part or the whole problem can trigger `possible_prior`. Existing citation, negation and mathematical restrictions still apply.
- A claim confined to a sibling receives `scope_hint=other_part`. It remains in the evidence and cannot by itself stop the requested investigation, even if it claims a counterexample.
- A parent-only citation, conflicting labels or a mixed discussion can require manual comparison by the literature reviewer. `part_comparison` records the target, observed labels and scope decision. Roman, alphabetic and numeric labels are compared literally after case normalization. The detector cannot determine whether two differently labeled formulations are equivalent.

The exact-target scout must preserve the requested part in the durable identity. Dropping it or substituting a sibling causes a target mismatch before proof search. Initial review and the final refresh compare the same subquestion. Old jobs keep their original screening receipts. An `uncertain` independent review of a selected fixed target can receive [new evidence](running.md#recovery-options) once at intake and once at final refresh. Each supplied source requires comparison. The original verdict remains in the archive.

```sh
python3 -B harness.py --preflight --topic "Erdős Problem #1082(i), distinct distances in the Euclidean plane with no three collinear"
```

## Clearance and replay

1. The [query planner and classifier](../math_harness/matching.py) identify the target, construct bounded queries and assess individual hits locally. The [retrieval code](../math_harness/novelty.py) runs the searches and ranks the evidence. [Source references](../math_harness/sources.py) keep publication, version, locator, question number, subpart and statement distinct. The exact statement stays local to the harness and its workers.
2. The registry screen classifies claims, groups aliases and ranks leads. A Zenodo record and its DOI can share a key. Different DOIs with identical titles stay separate. A matching citation can prompt a comparison but cannot establish mathematical equivalence.
3. A reviewer receives public evidence and applicable local knowledge. New screens list targeted fallback queries for unresolved domains. On a refresh the reviewer checks the primary source and the actual draft independently.
4. [The clearance decision](../math_harness/literature.py) combines the public screen, independent verdict, supplied evidence, scope comparisons and required domain searches. An automatic veto prevents a review launch. A missing fallback blocks a proposed clearance. A successful review allows the investigation to proceed without certifying novelty.

Initial review, final refresh and both forms of renewal use this decision. Continuation, restored checkpoints, handoff validation and reporting replay the saved evidence. Replay checks the original prompt and receipt bindings where available. It leaves the historical policy in force. See [historical comparisons](evaluation.md#historical-literature-decisions) for the separate newer-policy result.

## Interpret the decision

For each saved reviewer step, `--summary` reports the original recommendation, effective decision and any blocker under `sections.literature`. A blocked clearance stays blocked. The category explains which check stopped it.

| Blocker | Meaning |
|---|---|
| `format` | A comparison ID, source field or required part of the assessment is missing, ambiguous or inconsistent. |
| `evidence` | A required source, fallback query or dependency check remains unresolved. |
| `scope` | A possible implication, conflict or joint coverage prevents clearance. |
| `reviewer` | The reviewer returned uncertainty without a separate validation failure. |

For example, the historical #1082(i) reviewer recommended `clear`, but additional IDs in the required comparison list failed the saved contract. Replay reports `uncertain` with blocker `format`. This identifies the cause without establishing novelty or changing the original decision.

| Decision | Meaning | Live behavior |
|---|---|---|
| `possible_prior` | A public claim appears to address this target. | Block the candidate. A specific request stops with `uncertain`. |
| `insufficient` | Fewer than two of OpenAlex, Zenodo and DataCite returned usable search responses, or there were no usable terms. | Block the candidate. Inspect service coverage and identifiers. |
| `review` | The automated search found no direct conflict that warrants an immediate stop. | Require the literature reviewer to check the target before any solver starts. |

When the reviewer proposes clearance, inspect the [comparison audit](knowledge.md#local-recovery) for required IDs and supplementary sources. Treat an unresolved small-case classification as an outstanding obligation. A corrected response format alone cannot establish a new lower bound for proof search.

A claim can be wrong, withdrawn, partial or about a different version. The automated screen cannot certify an open problem. It does not assign `prior` from a keyword match. Verify the original question in its dated source. Check for later corrections.

## Targeted passages

New screens use `inline_policy=4`. The [passage selector](../math_harness/passages.py) looks for the requested locator and subpart in the returned text before shortening it. It favors nearby source identifiers and statements of results over index entries. Neighboring numbered questions bound the local context. A failed argument, withdrawal, correction or vacuous counterexample warrants careful comparison. Publication, public disclosure, proof correctness and formal verification are separate questions.

The receipt records a body hash, offset and excerpts for focused hits. A close public match with a disclosure, explicit source ID or missing body can require a `public:<digest>` comparison. The digest uses the publication including version and fragment, target locator and subpart. Registry aliases can share an ID. Inspect `public_search.leads[].evidence_id` and [the comparison audit](knowledge.md#literature-comparisons). Required passages take the first available lead slots. A material omission beyond the prompt or ranking limit blocks clearance.

A fresh review receives changes, source links and persistent gaps without the previous reviewer's scope conclusions. It must address the target passage again. The controller checks for overlapping phrases or terms after excluding bibliographic identifiers. This heuristic can reject a paraphrase or miss a misleading interpretation. The reviewer must check dates, retrieval gaps, mathematical scope, exceptions and joint coverage. Unresolved material evidence requires `uncertain`. No additional reviewer or search allowance is enabled by default.

## Review by abstract

The goal is to decide whether a target merits solver time. The scout checks the original problem statement. For later work, the reviewer compares abstracts and repository claims with that exact statement.

| Evidence | Action |
|---|---|
| An abstract claims a proof or disproof covering the entire question | Stop. The reviewer records `prior` with the source and labels it as a claim. This does not certify the proof. |
| A result covers a particular family, assumes an extra hypothesis or holds only beyond a cutoff | Identify the remaining cases. Check whether multiple results cover the whole target together. If a meaningful gap remains and no other blocker exists, `clear` allows the investigation to continue. |
| The scope is ambiguous or a potentially decisive reference is missing | Use available local text or look up the relevant theorem statement. If the ambiguity still matters, return `uncertain`. |

The automated `scope_hint` field helps prioritize comparisons. It cannot decide mathematical implication. A counterexample within a small range can refute a universal claim even though a proof for that same range leaves other cases open. After clearance, guided solvers can receive prior claims and remaining cases. [Independent opening attempts](proof-search.md) omit the reviewer’s findings. Solvers must justify any result they use and cover the full target.

## When the checks run

1. For a recognized named or numbered question, DOI or arXiv ID in a live topic, the initial search runs before the scout. A likely resolution can therefore cost **zero model launches**. For automatic discovery the director checks the pool, then requests up to three, four or five leads per fresh round according to the profile. The director filters prior attempts and checks public sources for each remaining lead. A possible resolution or insufficient coverage blocks that lead. A single web-disabled assessor rates the survivors and the director [ranks them by profile](running.md#how-target-selection-works).
2. The harness checks the selected statement, identity and primary source before proof search. It reuses the initial report when the search terms and identifiers match. Otherwise it searches again. A locator such as `#Conjecture-1` preserves the original title and authors when the scout restates the mathematics without them. The scout and reviewer receive source links and evidence directly in their prompts.
3. For an unavailable service, the reviewer must log a domain-specific fallback query. Missing fallback records block solver dispatch. The reviewer must return `uncertain` for unresolved material gaps. A log entry alone cannot establish that a search was complete.
4. If the initial reviewer finds prior work, insufficient evidence or a duplicate, automatic discovery tries the next eligible candidate. A specific request stays fixed.
5. A candidate that passes mathematical review receives a fresh check before handoff. A new conflict stops the handoff.

The run folder contains `novelty-topic.json`, `novelty-before.json` and `novelty-refresh.json` for the stages that performed searches. Each includes dated queries, response counts or errors, available abstracts, ranked leads and source links. Resuming the campaign checks the stored report digest and reuses the report for up to four hours. For an expired bounded partial search with a sealed plan, [renew clearance](running.md) with `--continue NAME --renew-clearance`. A screen failure without an independent review receipt requires a new authorized investigation. In `--until-solved` mode, a pinned target keeps its selection history. Before new proof work with expired clearance, the director repeats the public screen and literature review on that target. Numbered `renew-N.json` reports record reviewer decisions. Renewals bypass the shared public cache, consume investigation resources and retain fallback requirements. A conflict or unresolved gap stops the search. Final refresh remains independent. The standalone command always performs a new search.

## Query reuse and freshness

During staged initial screening, equivalent queries to the same service share a normalized hash. Explicit Zenodo and DataCite conjunctions and OpenAlex DOI filters can match across term orderings. Other searches preserve phrase order. Version changes split the cache. New searches use a separate cache namespace, leaving existing stage receipts readable. Successful public index responses can be reused within the same live root for four hours. The director verifies the checksum, classifies the records against the current question and preserves the oldest fetch time. A cache hit cannot extend the lifetime of the evidence. Failed lookups and results with a flagged claim do not enter this cache. If reclassification for another part reveals a collision, the service gets a fresh query. The earlier claim stays visible even if that retry fails or returns nothing. A saved stage receipt still records coverage gaps and requires any applicable fallback searches.

A new pooled selection bypasses the query cache and refreshes the public screen. Prior literature clearances never transfer between jobs. Later reviewers have numbered receipt files. The final refresh uses the selected question’s citation and keywords.

For fresh unrated automatic leads the assessor works from the verified primary statement and scout evidence. Detailed registry retrieval follows qualification. Pooled and historically screened leads can have `lead-<hash>.json` receipts. Initial review retains the full discovery query plan including authors and keywords. Standalone preflight and final refresh bypass the shared query cache.

New source reviews can unwrap a single literal HTTP(S) URL in Markdown or angle brackets before reconciling citations. Ambiguous sources remain invalid. Receipts retain the original output and `normalized_sources` in the comparison audit identifies corrected entries. Identify any unresolved source, unverified primary statement or specific mathematical overlap that could change the verdict. An inability to guarantee exhaustive coverage alone does not establish such a gap. Required comparisons, source checks and fallback searches remain mandatory.

New profiled reviews merge duplicate evidence with the same URL and matching content, retaining source attribution. Different abstracts remain separate. The reviewer sees successful source coverage and required gaps. Scouts and reviewers are asked to avoid repeated queries, opens and in-page searches within their own assignments. The independent review and final refresh still run.

Inspect `usage.json` → `observed.matching_actions` and `costs.md` for possible repeated provider actions by ticket and purpose. Matches use action, available query hashes, redacted source identifiers and result size. Matching page opens can lack query hashes. A match can reflect an independent check. Missing details limit detection. No estimated fee is subtracted.

Query receipts include the service, normalized query hash, result count, size of the serialized records and hashed source links when available. These public lookups are separate from billable model web calls. The harness cannot intercept or cache a provider's internal searches. [Usage telemetry](credits.md#api-cost-tracking) records only the details exposed by the provider.

## Sources and limits

| Source | Coverage per search phrase |
|---|---|
| [OpenAlex](https://openalex.org/) | Up to 20 works with titles, identifiers and available abstracts |
| [Zenodo](https://zenodo.org/) | Up to 15 recent records, plus direct checks of up to three related deposits per pass |
| [DataCite](https://commons.datacite.org/) | Up to 15 DOI registrations and descriptions |
| [Hexagon](https://hexagonmath.org/api/v1) | Up to 15 works per phrase with versioned links, titles, abstracts and publication dates |
| [GitHub](https://docs.github.com/en/rest/search/search) | Up to 10 public repository matches including README search and 10 issues or pull requests |

Scholarly services get up to three queries per pass. GitHub gets up to two per endpoint. The report retains the top 20 leads and groups publication aliases. Up to five relevant leads go to the scout or reviewer. The scout receives up to 500 characters per abstract and the reviewer receives up to 1,800, centering focused excerpts near the match and otherwise retaining both ends of longer abstracts. Truncated abstracts are marked. The searches can miss recent, private or unindexed results.

### Hexagon preprints

Preflight, initial screening, renewals and the independent final refresh include the [public works API](https://hexagonmath.org/api/v1/openapi.json). Its `q` filter searches for a substring. For each of up to three public query groups, the harness chooses the longest term, preferring names or topic phrases over a numbered locator. It limits the phrase to 48 UTF-8 bytes and skips repeated queries. Only the first page is searched. Reviewers should check relevant recent preprints and compare the precise claim. A deposit does not establish correctness.

Inspect `queries.Hexagon` for actual phrases, errors and counts. The summary marks coverage as `searched` or `incomplete`. Hexagon is supplemental. An outage alone requires no site fallback and cannot block clearance. A successful lookup cannot replace a required core index. Relevant claims still undergo the usual scope checks and can stop proof spending. Earlier receipts retain their original coverage. Versioned links share the existing ranking and deduplication rules. Separate deposits on other sites can remain distinct.

### Zenodo papers

The detector follows DataCite version links and uses Zenodo’s own version history when needed. It tries the record API, JSON export and DataCite DOI metadata in sequence. When an abstract gives enough information, the receipt records `pdf_skipped`. When the abstract is missing or vague, the detector can retrieve a public PDF. It tries the file API and then the public file URL, checks the file size, PDF markers and any listed checksum, and records a SHA-256 digest. The harness accepts one document per deposit. It prefers a public UTF-8 research log named `ATTEMPTS.md`, `RESULTS.md` or `RESEARCH.md` up to 64,000 bytes when available. Otherwise it can use a PDF up to 4 MB. It constructs download URLs on Zenodo and ignores arbitrary links in metadata.

Install the optional reader in the environment used for the harness to include short excerpts from the opening pages.

```sh
python3 -m pip install pypdf==7.3.1
```

The optional reader looks for theorem statements in the opening pages. The receipt retains up to 3,200 characters. The reviewer receives up to 2,200 characters of `local_text` per PDF along with the record ID and URL. The worker can use this evidence without opening the PDF through its own browser. When extraction fails, `pdf.text_unavailable` records the limitation. Inability to audit a competing proof alone does not block a decision about its claimed scope.

### Credentials

No credentials are required. The harness reads optional keys from the environment.

| Variable | Purpose |
|---|---|
| `OPENALEX_API_KEY` | Authenticate scholarly lookups with OpenAlex. |
| `MATH_HARNESS_GITHUB_TOKEN` | Authenticate GitHub searches for public material. |

Keep keys out of topics and the repository. The OpenAI cost ledger excludes third-party charges.

## Example and regression tests

For the example above, the public search found [a GitHub pull request](https://github.com/aliromman/math/pull/25) and [a Zenodo preprint](https://zenodo.org/records/25035834). The latter appeared through OpenAlex and DataCite, followed by a direct Zenodo lookup. A related result about Conjecture 4.2 did not trigger the stop. Results can change as indexes update.

Run `python3 -m unittest -v tests.test_novelty` for the [offline tests](../tests/test_novelty.py). They cover source parsing, a zero-launch stop, a broad topic, neighboring statement numbers, service failures, fallback queries, report integrity and a late claim that blocks handoff.

## Compare the quantified scope

New profiled jobs derive local integer bounds from the target. The public terms stay separate. `scope_comparison` records recognized bounds, a narrower clause or an ambiguity near the exact citation. For example, a claim for all n ≥ 0 can cover a target for n ≥ 1. A claim only for n ≥ 3 leaves a gap. The comparison handles simple reversed inequalities, strict endpoints, common TeX notation and the equivalent index ranges 1 ≤ k < n and 1 ≤ k ≤ n − 1. It cannot decide arbitrary logical equivalence. Inspect renamed variables, extra hypotheses, truncation and exceptional cases. A direct counterexample can settle a universal conjecture at one parameter value.

A matching full-scope resolution claim can stop discovery as `possible_prior`. This is a screening decision. A restricted or ambiguous result still requires scope review. The harness reuses equivalent service queries within a scan and sufficient Zenodo metadata while looking for other versions. It records format failures separately from transport errors. Reviewers should mark `format_retry` and `version_fallback`, verify the printed version on alternate copies and avoid repeated successful reads. The report separates reviewer signals from hashed action matches. These counts may overlap. Independent reviews and the final refresh retain their own evidence.

## Compare implications and refresh the evidence

For new reviews under inline policy 4, `prior_evidence.changes.initial_sources` identifies up to five sources from the previous screen. The reviewer sees each available title alongside its URL or in the current inline leads. When a title changes, the earlier title stays visible and the new title appears in the fresh leads or as `current_title`. A missing source can retain its old title. Earlier scope judgments, conclusions and reviewer comments stay out of this citation list.

If a current work has no inline lead and its title is missing, has at most four words or occurs on multiple current works, the harness includes up to 240 characters of available public text in `current_excerpt`. It prefers the focused passage over the abstract. Matching uses the same publication and version rules as the change report, including Zenodo DOI aliases. Titles alone never link different records. These details use existing search results and add no retrieval requests or required comparisons. Saved review packets replay unchanged.

New profiled reviews and standalone preflight add local hints for existential and universal wording, necessary and sufficient conditions, exceptional cases, restricted families, equivalence and stronger claims. A failed instance may refute a universal statement. It need not refute the existence of a witness. Check quantifier order, including mixed quantifiers. A proposed equivalence needs both directions.

The screen highlights potentially complementary integer ranges and even/odd cases among the retained hits. The `joint_checks` indices are one-based. Reviewers receive source URLs and must compare hypotheses, endpoints and conclusions before combining any claims. Matching ranges alone never establish coverage. Reordered variables, nested conditions and unrecognized wording can defeat these heuristics.

[Prior evidence and review records](knowledge.md) provide local theorem references and the initial coverage assessment. The final reviewer still performs a fresh public search, verifies the primary statement and checks the actual draft. A new or changed hit, a missing source or a previously uncovered case deserves particular attention. Independent review and required domain fallbacks remain mandatory.

## Prompt compatibility

New profiled research jobs pin `compact_prompts` in the [run manifest](running.md#saved-investigation-state). Historical jobs retain their `prompts-v2.json` marker when present. Older jobs keep the original message format and cache keys. The shorter instructions retain primary verification, exact scope, required domain queries, retry logging, independent review and the fresh final check. The reviewer still distinguishes supplied IDs from additional findings. No search is suppressed solely because another worker visited the same source.

Proof workers omit exact repetitions in optional notes, other branches’ finite tests, prior objections and closed routes. Different source IDs and versions remain distinct. Recipe selection stays tied to the available experiments and mathematical structure. Mandatory statements, definitions, experiment receipts and dependencies stay intact. Oversize mandatory inputs still pause dispatch. See the [literature replay](credits.md#literature-replay).
