# Literature review protocol

Use this checklist before committing to a target and again before handing off a draft. The first review asks whether the exact question is still open. The second asks whether the proposed conclusion or an equivalent result has appeared elsewhere.

## 1. Identify the statement

Record the source title, authors, version, DOI or preprint identifier, page, statement number and subpart. Write down the definitions and quantifiers. If a paper contains several questions, list which one the investigation addresses. Note any changes between the preprint and published versions.

Translate the claim into a search vocabulary. Include author names, alternate spellings, common abbreviations, related objects, equivalent formulations and the strongest known bounds. Search for counterexamples and negative answers as well as proofs.

## 2. Search for earlier work

| Source | What to check |
|---|---|
| Primary paper and author pages | Later versions, errata, personal repositories, talks, problem lists and follow-up work. |
| arXiv, OpenAlex and Semantic Scholar | Recent submissions, papers that cite the primary source and results using different terminology. Start with the abstract. Read a theorem statement if the scope is unclear. |
| DataCite, Zenodo, figshare and ResearchGate | Deposits, manuscripts and version histories. Run separate searches for distinctive phrases, author names and mathematical objects. |
| GitHub and formal libraries | Relevant issue threads, open and closed pull requests, releases and proof files. Check Mathlib and formal-conjectures for references and formal statements. Verify which subparts the code covers. |
| Public proof collections | Omega Institute, Principia Math, OpenAI mathematics manuscripts, open-math-agents, ai-math-results and subject-specific collections. Check the scope and date of close matches. |
| Registries and prize submissions | Palomar, Hexagon, Valency Hub, Justin Sun Prize submissions and related records. Follow links to dated artifacts. |
| Forums and problem databases | Discussion threads, MathOverflow answers and linked manuscripts. For Erdős problems, check the numbered page, forum, proof claims and Ulam records separately. |
| Subject references | OEIS histories for sequences, the Kourovka Notebook for group theory and the relevant field's maintained open-problem lists. |

A full public solution claim is sufficient to set the target aside. Distinguish that screening decision from mathematical verification. If access fails, record the inaccessible source and its potential effect on the decision. Do not bypass access controls.

## 3. Compare the mathematics

Use the supplied abstracts and local excerpts first. Check whether the combined scope of partial results covers the target. A missing proof file alone is immaterial when the claim is explicit. Address each of the following questions.

- Are the definitions, domains, parameter ranges and quantifiers the same?
- Does an earlier theorem imply the full statement? If so, write out the implication.
- Does a counterexample satisfy every hypothesis of the conjecture?
- Does a proof establish a special case, a conditional result or a different direction of the implication?
- If a formal proof uses an encoding, what connects it to the original objects?

For example, a result about all trees of diameter at most three leaves the diameter-four case unresolved. A single certified diameter-four counterexample can refute an assertion about every tree. That example alone cannot establish an infinite family.

## 4. Record dates and evidence

Use the first public version that contains the relevant argument. Check preprint submission histories, deposit creation times, release records and timestamped issues. A record's creation date may precede the version containing the proof. Distinguish dates of publication, revision and access.

For each source, retain its URL, version, precise locator, relevant claim, relationship to the target and any unresolved question. Include the search terms and material limitations in the report. Keep enough detail for another reviewer to repeat the comparison.

## 5. Decide whether to proceed

| Decision | Criterion |
|---|---|
| `prior` | A dated source claims the complete target, or the stated results together imply it. Cite the claim and record the scope. |
| `duplicate` | An existing investigation or active reservation covers the same task. |
| `uncertain` | A missing source, discrepancy in scope or unresolved competing claim could change the outcome. |
| `clear` | The bounded review found no material obstacle. Record its limits. |

Only `clear` permits the next stage. A clear decision cannot establish novelty. At the second review, repeat the search against the actual conclusion, record new work and give credit for all previously known ingredients.
