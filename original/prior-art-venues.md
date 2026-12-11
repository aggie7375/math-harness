# Prior-art venues

Before claiming a target, and again before publishing, check every venue on this page for an earlier resolution of the exact statement. Earlier resolutions of this collection's targets have mostly turned up here, not in journals or arXiv title searches. When an audit finds a miss in a venue that is not listed, add the venue.

The audits behind this list are the [26 November audit](https://github.com/1337isnot1337/solved-conjectures/pull/891) and the [29 November audit](verification/prior-art-audit-20261129/README.md). The withdrawals are recorded in [HISTORY.md](../HISTORY.md).

## Venues where earlier resolutions were found

**Zenodo, figshare and ResearchGate, through DataCite.** This is where most misses were found.

- Search with `https://api.datacite.org/dois?query=<terms>&page%5Bsize%5D=50`. Use the conjecture authors' surnames and the object's name, and also quoted phrases. The Zenodo API may refuse automated requests, but DataCite answers.
- Date a record by `attributes.created`. Check `relatedIdentifiers` for later versions, and confirm that the dated version already contains the theorem.
- Earlier resolutions found here:
  - Kessler (Nuttall)
  - Koide on figshare (Ma–Tang)
  - Wu (Heim–Neuhauser)
  - River Zhang (Welton–Khudairi–Tuite)
  - Peng (Zhang's Question 8.4)
  - Ziegler (Higashitani–Kummer–Michałek)
  - Li–Yeroushalmi (Sokal)
  - Yao (Byrne–Tait)
  - Ye (Lambie-Hanson–Uhrik)
  - Ma (Dilcher–Kidwai–Tomkins)
- Partial overlaps found here: Li–Wang, Kumar, Yonezu.
- ResearchGate DOIs have the prefix 10.13140 and figshare DOIs 10.6084.

**The Omega Institute tracker** (`the-omega-institute/trureturing`).

- Check issues and pull requests, including open "preregistration" issues, which can already contain a complete proof. Also check the `Problems/*.md` records on branch `dev`, whose front matter gives the source DOI, and the research pages on trureturing.org.
- Search with `gh search issues --repo the-omega-institute/trureturing "<terms>"` and `gh search prs` with the same arguments.
- Date by issue or pull-request creation and merge times.
- Earlier resolutions found here:
  - issue 19829 (CUT Family B)
  - pull request 13635 (Zhang's Question 8.4)
  - issues 8611 and 23099 (Benfield–Lippard)
  - pull request 33676 (González D'León–Wachs)

**Principia Math** (`PrincipiaMathOrg/math-solutions`).

- Clone the repository and grep `mathdb/Principia/MathDB/Problem*.lean` and `site-backup/mathdb-*/*-solution.tex` for the source authors and arXiv numbers.
- Date by GitHub's push records, `gh api repos/PrincipiaMathOrg/math-solutions/activity`. Commit dates can be set by the author.
- Earlier resolutions found here: Juhnke (problem 405093), Wagner, Kovalev, Rowland–Sistos Barrón, and two Athanasiadis–Chapoton conjectures.

**Lee Marshall's `ai-math-results`.**

- Check the releases and the `results/` folders.
- Date by release publication time.
- Earlier resolutions found here: the tight six- and seven-speed Lonely Runner sets. Partial overlaps: the six-, seven- and eight-speed spectra.

**`google-deepmind/formal-conjectures`.** Check pull requests and statement docstrings, which often record "solved" with references. Earlier resolution found here: pull request 7250 (Erdős–Hajnal, problem 919).

**Personal Lean and proof repositories.** These are often linked from forum posts. Search with `gh search repos "<terms>"` and date by repository creation and push records. Examples:

- `mnn31/erdos-lean` (Erdős–Hajnal)
- `Andrewyzzz/erdos354` (Yu–Chen, Erdős 354)
- `WanfangChen/Erdos` (Erdős 279)
- `manman4/OEIS_04` (A401948)
- `Kyf-eng/diameter-six-chromatic-trees` (Stanley, diameter six, with Lean)
- `AnctyEnly453/tree-csf-research` (written diameter-six draft)
- `vatskishan03/Hadamard` (Kumar's order-2396 search notes)
- `NikolSavova/erdos-838-convex-subsets` (Erdős–Hammer coefficient one half)
- `rjwalters/lean-genius` (Erdős 85 Lean development)
- `rainwangphy/aftd-platform` (AFTD Lean results, with a blog of announcements)
- `munimtechnologies/shifted-lonely-runner` and `NOELOO6/wild-number` (later results that credit earlier ones)

**The conjecture authors' own sites and repositories.** Ryan Halper's proof of Alexandersson's Fuss–Catalan conjecture was first posted on Alexandersson's site, `PerAlexandersson/symmetricfunctions.com`. Problem lists maintained by the authors can also mark solutions.

**AI-proof registries with Lean checks.** `lefttosolve2/open-math-agents` merges sorry-free Lean proofs of `formal-conjectures` statements. A full answer to Komjáth's property B problem appeared there two days after our partial result. Search its pull requests with `gh search prs --repo lefttosolve2/open-math-agents "<terms>"`.

**Recent arXiv preprints on the same problem.** A full proof of Bourin's crossed-Heinz conjecture appeared on arXiv a day before our partial theorems. Search recent arXiv submissions by the conjecture's name and by the authors who published earlier partial results, not only forward citations.

**Later papers that imply the result without stating it.**

- Search the forward citations of the primary source: Semantic Scholar `https://api.semanticscholar.org/graph/v1/paper/arXiv:<id>/citations?fields=title,externalIds,publicationDate,abstract&limit=1000`, and OpenAlex `https://api.openalex.org/works?filter=cites:<W id>`.
- Read every citing title and abstract, and open anything on the same objects.
- Examples:
  - Garzón–Madrid (Steinerberger's one-sided delay conjecture)
  - Jin–Li–Hara–Chen (Han–Sabag–Kostina–Hassibi)
  - Salazar (Wang–Yang)

## Other venues to check

These have produced partial overlaps or later duplicates, or hold many AI-assisted results.

- **hexagonmath.org.** Search with `https://hexagonmath.org/api/v1/works?q=<terms>&per_page=100`, which returns `createdAt` and `publishedAt`; TeX sources are at `/api/v1/works/<id>/source`. It holds many Erdős-problem papers, including Justin Sun Prize submissions.
- **The Palomar registry.** Search with `https://data.palomar-registry.org/api/v1/results?q=<terms>`; it lists Lean-backed claims.
- **Justin Sun Prize submissions.** These are pull requests on `TheJustinSunPrize/awards`, with catalogue numbers `JSP-…`.
- **Erdős problems.**
  - The page and forum thread at erdosproblems.com. Forum comments can contain proofs.
  - `https://www.ulam.ai/research/erdos<N>.pdf`.
  - The `ErdosProblems` folder of `formal-conjectures`.
- **OpenAI's manuscript collection.** The index with abstracts is at `https://raw.githubusercontent.com/openai/math/main/CONTENTS.md`.
- **AI-result registries and catalogues.**
  - `lefttosolve2/open-math-agents`, keyed by arXiv number.
  - mathdiscoveries.org.
  - The `graph-theory-AI` repositories, including `graph-conjectures` and `Graph-Theory-LLM-Proofs`.
  - `10m-u/open-problems-catalog`.
  - `suvrit/count-ex-machina`.
  - Valency Hub deposits, DataCite prefix 10.83295.
- **Other forums and preprint servers.** erdosproblemaday.com reports and aixiv.online preprints.
- **The source itself.** Check later arXiv versions of the source paper, its journal version, and the conjecture authors' later papers. Also check OEIS entry histories for OEIS conjectures and the Kourovka notebook marks for group-theory problems.
- **Named conjectures.** Check the "problems solved since 2015" section of Wikipedia's list of unsolved problems.
- **Social media.** The Graffiti.pc 318 proof was first posted on X.

## Dating and what counts

- Use server-side times. These are DataCite creation, arXiv version 1, GitHub issue and pull-request creation and merge times, release publication times, GitHub push records, and hexagonmath creation and publication times. This repository's date is the first issue or commit with the result.
- An earlier source counts if it proves or disproves the exact statement. A different counterexample or a stronger theorem counts.
- A later source working on the same problem also counts when the statement follows from its results by a short argument, even if the source does not state it.
- A short derivation from an older theorem that never addressed the question does not count. Neither does a partial result. Credit those on the result page instead.
- Third-party work dated after this repository's result, by any margin, does not remove an entry.

## Practical notes

- GitHub's search API allows about 30 requests a minute, shared by all agents on the account.
- The arXiv export API throttles under parallel load. DataCite's arXiv records (prefix 10.48550) and OpenAlex search are substitutes.
- In DataCite queries, do not mix `OR` and `AND` in one query string, which can make one term mandatory and hide matches. Run separate queries instead, and also search by creator name (`creators.name:<surname>`).
- For a partial result, also check whether the full problem has since been resolved, before or after our date, and update any "remains open" wording.
- Do not work around publisher bot protection. Record an unreadable source as a limit.
- Links to third-party GitHub issues or pull requests in a pull-request description or issue comment create backlinks on their pages. Put such links in repository files.
