# Screening for earlier solutions

[Overview](../README.md) · [Run guide](running.md) · [Budgets](../CREDITS.md)

## Check a public question before using a model

```sh
python3 harness.py --preflight \
  --topic "Brown and Cameron, Maximum Modulus of Independence Roots of Graphs and Trees, Conjecture 4.4, arXiv:1812.09775v1"
```

This command prints a JSON report without launching a model, reading the Codex account meter or creating a campaign. It uses network access. Supply public material only. The search sends short phrases, author names and source identifiers derived from the topic to external services. It never needs a proof draft. Optional X and Brave Search API requests can incur provider charges.

Give the authors, title, exact conjecture number and arXiv ID or DOI where possible. A short label such as “Conjecture 4.4” can refer to many different questions. The search also tries broader topic phrases because a solution can have a different title and may be absent from citation lists.

### How the harness chooses search terms

The planner separates the author list, statement number, mathematical topic and source ID. For example, “Huang, Zhang and Chen, A note on tree-cycle Ramsey numbers” yields all three surnames and the terms `ramsey`, `tree` and `cycle`. Separating the words also finds titles containing “tree–odd-cycle.” Common phrases such as “every odd integer” and “finite simple” carry little information on their own. The literature check retains the original title terms when the selected source ID, statement number and authors agree.

OpenAlex gets a direct DOI filter for the original arXiv identifier and up to three additional arXiv papers named in the topic. The ranking considers title overlap, authors and references to the target. A bibliography entry alone cannot trigger a prior-proof warning.

## Interpret the decision

| Decision | Meaning | Live behavior |
|---|---|---|
| `possible_prior` | A public claim appears to address this target. | Stop with `uncertain`. Compare the source, scope and proof by hand. |
| `insufficient` | Fewer than two scholarly services returned usable search responses, or there were no usable terms. | Stop with `uncertain`. Check connectivity and identifiers. |
| `review` | The automated search found no direct conflict that warrants an immediate stop. | Require the literature reviewer to check the target before any solver starts. |

A claim can be wrong, withdrawn, partial or about a different version. The automated screen cannot certify an open problem. It does not assign `prior` from a keyword match. Investigate the dated primary document, theorem statement and any subsequent corrections.

## When the checks run

1. For a recognized named or numbered question, DOI or arXiv ID in a live topic, the initial search runs before the scout. A likely resolution can therefore cost **zero model launches**. A broad research area first needs a scout to identify the question.
2. The harness checks the selected statement, identity and primary source before proof search. It reuses the initial report when the search terms and identifiers match. Otherwise it searches again. The existing literature reviewer receives a short list of relevant leads and coverage gaps.
3. For an unavailable service, the reviewer must log a domain-specific fallback query. Missing fallback records block solver dispatch. The reviewer must return `uncertain` for unresolved material gaps. A log entry alone cannot establish that a search was complete.
4. A candidate that passes mathematical review receives a fresh check before handoff. A new conflict stops the handoff.

The run folder contains `novelty-topic.json`, `novelty-before.json` and `novelty-refresh.json` for the stages that performed searches. Each includes dated queries, response counts or errors, the X access method, ranked leads and source links. Resuming the campaign checks the stored report digest and reuses the report for up to four hours. Start a new campaign to retry after a coverage failure or expiry. The standalone command always performs a new search.

## Sources and limits

| Source | Coverage per search phrase |
|---|---|
| [OpenAlex](https://openalex.org/) | Up to 20 works with titles, identifiers and available abstracts |
| [Zenodo](https://zenodo.org/) | Up to 15 recent records, plus direct checks of up to three related deposits per pass |
| [DataCite](https://commons.datacite.org/) | Up to 15 DOI registrations and descriptions |
| [GitHub](https://docs.github.com/en/rest/search/search) | Up to 10 public repository matches including README search and 10 issues or pull requests |
| [X](https://docs.x.com/x-api/posts/search/introduction) | Public post links from Bing and DuckDuckGo, with optional X recent search and Brave Search |

Scholarly services get up to three queries per pass. GitHub searches and X get up to two per endpoint. The harness retains the top 20 leads and passes up to five relevant leads and three direct paper links to the reviewer. It groups repeated scholarly titles across indexes. The searches are bounded and can miss results, especially recent, private, deleted or unindexed posts.

### Zenodo papers

The detector follows DataCite version links and uses Zenodo’s own version history when needed. It tries the record API, JSON export and DataCite DOI metadata in sequence. For a public PDF it tries the file API and then the public file URL, checks the file size, PDF markers and any listed checksum, and records a SHA-256 digest. The harness accepts one PDF per deposit up to 4 MB. It constructs download URLs on Zenodo and ignores arbitrary links in metadata.

Install the optional reader in the environment used for the harness to include short excerpts from the opening pages.

```sh
python3 -m pip install pypdf==7.3.1
```

The base installation still checks the file and supplies the direct URL. Inspect `queries.Zenodo` for retrieval attempts, metadata source and the `pdf` field. A missing reader or failed extraction sets `pdf.text_unavailable`. A metadata match alone leaves a paper-access gap when the PDF cannot be retrieved. An opening excerpt cannot establish the validity of a proof.

### X coverage and credentials

No credentials are required. By default the detector checks indexed posts using the mathematical terms and source ID when available. It tries Bing RSS, then DuckDuckGo HTML when the first index fails or supplies no usable post links. It validates X and legacy Twitter status URLs. Unrelated results, access challenges and empty public indexes leave an explicit gap. See `queries.X[].providers` for the outcome of each attempt.

Optional settings are read from the environment.

| Variable | Purpose |
|---|---|
| `MATH_HARNESS_X_BEARER_TOKEN` | Try the X recent-search API first. Its seven-day window limits historical coverage. An API failure triggers public index checks. |
| `MATH_HARNESS_BRAVE_API_KEY` | Try the [Brave Search API](https://api-dashboard.search.brave.com/api-reference/web/search/get) if the public indexes fail. |
| `OPENALEX_API_KEY` | Authenticate scholarly lookups with OpenAlex. |
| `MATH_HARNESS_GITHUB_TOKEN` | Authenticate GitHub searches for public material. |

Keep keys out of topics and the repository. The OpenAI cost ledger excludes third-party charges.

## Example and regression tests

For the example above, the public search found [a GitHub pull request](https://github.com/aliromman/math/pull/25) and [a Zenodo preprint](https://zenodo.org/records/25035834). The latter appeared through OpenAlex and DataCite, followed by a direct Zenodo lookup. A related result about Conjecture 4.2 did not trigger the stop. Results can change as indexes update.

Run `python3 -m unittest -v test_novelty` for the [offline tests](../test_novelty.py). They cover source parsing, a zero-launch stop, a broad topic, neighboring statement numbers, service failures, fallback queries, report integrity and a late claim that blocks handoff.
