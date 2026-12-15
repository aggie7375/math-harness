# Allocating proof attempts

[Run guide](running.md) · [Spending limits](credits.md) · [Prior results](knowledge.md)

New profiled investigations select their opening after literature clearance. The director plans locally and launches no extra planning worker. The selected profile and explicit limits still control the search. Existing jobs without `search-v2.json` retain the previous prompts, ranking and scheduling on resume.

## Choose an opening

| Signal | First assignment |
|---|---|
| A proof-like attack brief with a concluding argument and no detected open step | Prefer direct development and a counterexample attempt. Hold additional strategies for a later batch if needed. |
| The estimated counterexample difficulty is more than 20 points below proof complexity | Prioritize refutation and experiment routes when available. |
| One remaining obligation | Prefer an algebraic route for coefficient, polynomial, denominator, divisibility and related questions. Otherwise prefer structural proof. |
| Several obligations or inconclusive guidance | Start with the calibrated strategy order and distribute follow-ups by progress. |

The first rule limits the opening batch to at most two workers. It leaves the other roots eligible. The director only reorders strategies already in the plan and retains their prompt variants. One-worker limits and blind route selection take precedence. The director can stop on a complete candidate before deferred roots run. No opening guarantees a proof or an independent counterexample attempt.

The distinction between a proof and a plausible idea matters. A brief that derives a symmetry and then asks the next worker to find an injection still contains an open step. The planner uses language and mathematical notation as hints. It cannot check the proposed argument for correctness.

## Keep attempts independent

One initial root receives the attack brief. Other roots start from the frozen target and their own assignments. They may receive formal or independently assessed prerequisite statements and local test results. Their first prompts omit the proposed proof, historical notes, previous objections and other branches' deductions. Later attempts can use screened evidence. Inspect `proofs.json` for actual brief recipients. Workers using different prompts can still share assumptions or use the same model.

An explicit `--blind` route stays isolated through follow-ups. Its mathematical content is excluded from the shared obligation graph. The original packets remain available for audit. The referee and checker still evaluate the same draft independently.

## Track obligations and lemmas

The priority reviewer lists remaining obligations on numbered lines. The director preserves the full target and uses the list to focus guided attempts. A productive branch may continue its current obligation. Later assignments favor less visited open obligations before revisiting a provisionally addressed one. A worker can mark `focus_status` as `addressed` or `open` when given a focus. Only a screened, scored advance can supply provisional support. A worker who settles a single clause must still report a partial result unless the whole assignment is complete.

Open `obligations.json` alongside `tree.json`, `register.json` and the worker packets.

| Field | Interpretation |
|---|---|
| `target`, `requires`, `obligations` | Frozen question and remaining clauses. Attempt links and provisional support are scheduling evidence. |
| `alternatives`, `tasks` | Root approaches, child statements, parent links, sibling prerequisites and current task states |
| `assignments`, `steps` | Planned role, focus, priority, reduction, scope, obstacle, experiment references and output hash. A planned assignment can be interrupted before a result arrives. |
| `overlaps` | Pairs of similar reductions. Compare the conclusions and hypotheses before treating them as duplicates. |

The graph records separate alternatives for the target. A child candidate only addresses that child. A dependency failure returns control to the parent after remaining tasks terminate. The director checks depth, remaining solver slots and review capacity before creating an automatic lemma. It accepts explicit suggestions or extracts a proposition following wording such as “It suffices to show that…”. Algebraic tasks go to a specialist. A parent with a successful child receives higher priority to check and use it. Time, spending or review guards can still pause the work.

The `reduction` field records the central equation or invariant with its hypotheses. The planner recognizes simple reversed equalities, reversed inequalities, common operator spellings and close wording. For example, `x ≤ 4` and `4 >= x` can agree while `x < 4` is different. Overlap lowers repeat priority and suggests a pivot. Repeated deductions in the same task and scope receive no extra progress credit. Identical conclusions for even and odd parameters can both contribute. These rules cannot establish general mathematical equivalence.

Word overlap can suggest a pivot. It cannot veto a repair, close a branch or remove a deduction. Repetition checks retain mathematical punctuation, variable case and negation, and collapse runs of whitespace. Thus `n! = m` differs from `n = m`, and a change from `x = y` to `x != y` can reach the referee. Within a shared task and boundary the planner also recognizes reversed comparisons of single letters or unsigned integer literals. More complex algebraic signatures serve as hints only.

## Try to falsify the target

Counterexample and experimentation workers must report concrete checks, a bounded exclusion or a specific obstruction. The director can quarantine vague method reports. Verify any witness against every hypothesis. A finite pass cannot establish an unbounded assertion.

The `digit_runs` recipe takes `[prime, degree]` for primes from 2 to 97 and degrees 1 to 256. It inverts the digit-sum series and measures zeros and constant nonzero runs from index zero through the supplied degree, inclusive. For primes above three it also reports the first run exceeding the bound (p+3)/2, if any. A matching Merta 2.16 target can prime a counterexample or experiment branch with `[7,128]`. The existing 2.15 and q-Narayana checks remain separate. Receipts count toward the experiment limit and replay locally.

New coordinated plans record `recipe_policy=2`. Available recipes are selected from the statement, current task and proposed next step. Mixed problems can receive several relevant tools. For example, a graph polynomial with a Boolean encoding may need graph, algebra and SAT checks. Unmatched topics receive an empty menu. Equivalent integer factoring adapters are offered one at a time, preferring PARI/GP, Sage and then Wolfram. Exhausting the experiment allowance removes the menu. Existing plans retain the original selection rules so cached prompts remain reproducible. The allowed operations, finite bounds and validation rules are unchanged.

## Select a draft

The scheduler ranks complete candidates by proof length and detected risks. Each risk category adds 400 points. New jobs add 200 per detected machinery category, 100 per lemma or claim heading and 150 per distinct citation without a matching registered Lean name. Machinery hints cover analytic limits, formal series, choice and computation. A registered name is a possible reuse opportunity. Check the actual theorem, imports and assumptions separately.

Lower scores influence synthesis order and selection when there is no spare synthesis capacity. The checker may propose a lower-scoring argument. The report can recommend separate review, while the original reviewed draft keeps its hash. No alternative inherits a review or silently enters Lean. Only the usual independent reviews, fresh literature clearance, integration and requested formal checks can lead to `human_review`.

Run `python3 -B harness.py --audit-proof "$ROOT/live/$NAME"` for a completed job. The audit checks the recorded graph digest and worker output hashes. `--report "$NAME" --root "$ROOT"` shows the opening, attempts without a brief, overlapping reductions and formalization estimates.
