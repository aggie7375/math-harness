# Screening for earlier solutions

[Overview](../README.md) · [Run guide](running.md) · [Budgets](../CREDITS.md)

## Check a public question before using a model

```sh
python3 harness.py --preflight \
  --topic "Brown and Cameron, Maximum Modulus of Independence Roots of Graphs and Trees, Conjecture 4.4, arXiv:1812.09775v1"
```

This command prints a JSON report without launching a model, reading the Codex account meter or creating a campaign. It uses network access. Supply public material only. The search sends short phrases, author names and source identifiers derived from the topic to external services. It never needs a proof draft. The optional direct X API may incur charges from X.

Give the authors, title, exact conjecture number and arXiv ID or DOI where possible. A short label such as “Conjecture 4.4” can refer to many different questions. The search also tries broader topic phrases because a solution can have a different title and may be absent from citation lists.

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
| [Zenodo](https://zenodo.org/) | Up to 15 recent records, plus direct checks of up to three relevant Zenodo identifiers found through other scholarly services per pass |
| [DataCite](https://commons.datacite.org/) | Up to 15 DOI registrations and descriptions |
| [GitHub](https://docs.github.com/en/rest/search/search) | Up to 10 public repository matches including README search and 10 issues or pull requests |
| [X](https://docs.x.com/x-api/posts/search/introduction) | Indexed public post links via Bing RSS by default, or up to 10 posts per query through X recent search when configured |

Scholarly services get up to three queries per pass. GitHub searches and X get up to two per endpoint. The harness retains the top 20 leads and passes up to five relevant leads to the reviewer. It groups repeated scholarly titles across indexes. The searches are bounded and can miss results, especially recent, private, deleted or unindexed posts.

No credentials are required for the default configuration. Set `OPENALEX_API_KEY` or `MATH_HARNESS_GITHUB_TOKEN` in the environment for authenticated searches. For direct recent-post search, opt in with `MATH_HARNESS_X_BEARER_TOKEN` and check the account’s API charges first. Recent search covers seven days. Indexed search is incomplete and can return unrelated pages. If only unrelated domains are returned, the harness records a gap. Keep secrets out of topics, routes and the repository.

## Example and regression tests

For the example above, the public search found [a GitHub pull request](https://github.com/aliromman/math/pull/25) and [a Zenodo preprint](https://zenodo.org/records/25035834). The latter appeared through OpenAlex and DataCite, followed by a direct Zenodo lookup. A related result about Conjecture 4.2 did not trigger the stop. Results can change as indexes update.

Run `python3 -m unittest -v test_novelty` for the [offline tests](../test_novelty.py). They cover source parsing, a zero-launch stop, a broad topic, neighboring statement numbers, service failures, fallback queries, report integrity and a late claim that blocks handoff.
