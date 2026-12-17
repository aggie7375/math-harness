# Allocating proof attempts

[Run guide](running.md) · [Spending limits](credits.md) · [Prior results](knowledge.md)

New profiled investigations select their opening after literature clearance. The director plans locally and launches no extra planning worker. The selected profile and explicit limits still control the search. The [run manifest](running.md#saved-investigation-state) records the proof planner and policy versions. For historical jobs, the previous `search-v2.json` marker controls planner use and the saved plan controls scheduling and experiment selection.

## Recover a stalled approach

Branch continuation, rotation and open-ended wave accounting share the supported deduction check. Quarantined and duplicate steps cannot extend a productive branch. Text overlap remains a priority hint. Bounded and open-ended reviews remove a rejected candidate from the provisional register through the same operation. Each replacement draft still needs independent approval.

The director can give a productive branch more than four turns within the shared allowance. When several approaches hit one obstacle, distinct reasoning or checks can justify one extra nonblind probe. Identical attempts do not qualify. A failed experiment stays in the record without deduction credit. An unusable decomposition can return to direct reasoning, and a failed lemma can return control to its parent. The scheduler can choose a cheaper eligible route while protecting blind work and required review capacity.

A rejected proof stays quarantined. Repeated objections become specific obligations for surviving approaches. Unverified repairs can supply leads. A materially different draft requires fresh referees and checking before handoff. No additional default reviewer is enabled.

Worker recovery preserves raw responses and normalizes unambiguous fields locally. To fit the context limit the director can drop optional notes and duplicate material. It stops if essential mathematical evidence still cannot fit.

## Read a scheduling decision

The [scheduler](../math_harness/scheduling.py) orders the calibrated strategies, checks dependencies, ranks eligible branches, admits each batch and rotates approaches in open-ended searches. The four families are direct proof, counterexample, algebraic reduction and computational experimentation. Domain recognition refines the worker's method within its assigned family. The planner supplies obligations and possible overlaps. The deduction register supplies screened provisional steps.

New coordinated plans record `search_policy=1`. Inspect `tree.json` under `allocations` to see the remaining attempt count, concurrency limit, review reserve, eligible branches and selected batch. Sum a branch's signed contributions for its priority. Ties preserve creation order. First attempts protect exploration and the blind assignment. Follow-ups favor supported progress, open obligations, useful tests and parents with solved children. Higher difficulty, repeated reductions, obstacles and prior spending can reduce priority. A failed test or unknown solver result earns no experiment credit.

A branch waits until its prerequisites have candidates. Failed prerequisites prune dependents. The scheduler checks capacity for mandatory reviews, optional formal verification and a return to the parent of an automatic lemma. A saved batch fixes membership on resume. Missing workers must still fit the remaining budget. The runtime reserves each fresh launch atomically.

### Interpret progress

Each new coordinated attempt records `signals` in its branch history. The performance report counts attempts with each signal. Signals can overlap.

| Signal | Meaning |
|---|---|
| `new_deduction` | The local checks credited a distinct provisional deduction in its recorded scope. Independent verification remains necessary. |
| `reformulation` | A restatement receives no new deduction credit. |
| `finite_exclusion` | An exhaustive computation excluded a witness within the recorded inputs. Follow `finite_exclusions` to the experiment receipts. This alone earns no deduction credit. |
| `unresolved_obstruction` | The worker is blocked or reports a remaining obstacle. |
| `repeated_approach` | A reduction, obstacle, deduction or experiment recurred. A different consequence can still earn credit. |
| `quarantined` | Screening or review withheld the claim. Its original worker packet remains available for inspection. |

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

In new profiled investigations, one or more opening solvers work from the frozen target, assigned approach and target-derived tools or experiments. Their prompts exclude the candidate lead, historical notes, proposed proofs, reviewer findings and other branches’ deductions. A guided solver can receive the attack brief when another solver opens independently. If only one worker fits, its opening is independent. Later attempts may use screened evidence. Inspect `obligations.json` for the assignments and `proofs.json` for brief recipients, including the initial reviewer.

Independence here concerns the first prompt. A shared model can still produce similar reasoning. The explicit `--blind` option retains its separate route requirement and isolation across attempts. The scheduler never adds a worker or changes the model to meet the opening rule.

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

## Recognize mathematical structure

New profiled plans record the recognized domains, eligible recipes and optional initial experiment in `plan.json` under `structure`. The [domain registry](../math_harness/structures.py) reads the frozen statement. Paper IDs still matter for citations, prior work and duplicate detection. They play no part in these new method and experiment choices.

The four calibrated routes keep their budgets and identities. Direct, algebra and counterexample workers receive a concrete tactic in the approach field. For a recurrence, one worker might strengthen the induction hypothesis while another tracks boundary terms in a generating function. For graphs they might use vertex deletion or double counting. The registry also covers linear algebra, plane geometry, formal series, enumeration, Boolean constraints, arithmetic, polynomials, inequalities, analysis and probability. Experiment workers retain their falsification instructions. Mixed targets rotate through matching domains on successive attempts. Children use their own task. Blind workers retain their original approach.

Recognition uses text and notation patterns. A cue suggests a method and confers no mathematical evidence. Check the actual field, hypotheses, quantifiers and allowed parameter ranges. Unknown wording can miss a useful method. An unmatched assignment keeps the general strategy.

## Try to falsify the target

Counterexample and experimentation workers must report concrete checks, a bounded exclusion or a specific obstruction. The director records strategy drift and missing test or falsification detail as advisories. Retractions, contradictions, unsupported assertions and empty required checks still withhold credit. Verify any witness against every hypothesis. A finite pass cannot establish an unbounded assertion.

The `digit_runs` recipe takes `[prime, degree]` for primes from 2 to 97 and degrees 1 to 256. It inverts the digit-sum series and measures zeros and constant nonzero runs from index zero through the supplied degree, inclusive. For primes above three it also reports the first run exceeding the bound (p+3)/2, if any. For a digit-sum compositional inverse with a run question, the initial sample uses `[7,128]`. A zero question uses `digit_inverse` with `[7,96]`. A unimodality question with the matching Gaussian quotient can trigger a 729-triple box, including when the three indices are consistently renamed. These are exploratory samples. Verify that the series, characteristic or quotient actually matches the question before using a receipt. A name alone never triggers these samples.

New coordinated plans use `recipe_policy=4`. The [experiment selector](../math_harness/experiments.py) intersects the recognized methods with available tools. When several apply, it suggests a preferred recipe using prior use, explicit inputs and relevance to the current subproblem. The worker may choose another offered recipe. Requests outside the menu stop the branch before execution. Each distinct recipe and argument list consumes at most one experiment slot across the tree. Errors stay in the receipt. Older plans preserve their menus, including [historical probes](../math_harness/legacy_experiments.py) for plans predating structural recognition. Custom unprofiled runs and demos retain their existing worker contract. The initial probe uses at most one experiment slot on an eligible nonblind counterexample or experiment branch. Replays reuse the receipt. The statement, branch task and proposed next step can contribute to the menu. Exhausting the experiment allowance removes it. Equivalent integer factoring adapters are offered one at a time, preferring PARI/GP, Sage and then Wolfram. Older plans retain their selection rules and cached prompts.

### Add a bounded experiment

Register a trusted Python function in [lab.py](../math_harness/lab.py) with `@recipe(name, description, validate)`. Use a unique name and a validator that rejects malformed inputs, booleans and oversized work before computation. The controller and isolated runner share the declaration. Jobs cannot load plugins or supply code. Associate the name with a domain in [structures.py](../math_harness/structures.py), add positive and near-miss examples, and test both validation and subprocess output.

| Recipe | Input | Result |
|---|---|---|
| `determinant` | Square integer matrix of order 1–12 | Exact signed determinant by fraction-free elimination |
| `orientation` | Three planar integer points in order | Signed double area, zero for collinearity |
| `differences` | 1–64 integer terms | First entry at each order of the forward difference table, starting at order zero |
| `modular_roots` | 1–18 polynomial coefficients in ascending order and modulus 2–256 | All zero residues, including for composite moduli |

Entries have absolute value at most one million. An explicit request such as `Compute determinant of [[0,2],[3,4]]` can seed a validated finite input. The literal parser accepts the recipe name with spaces in place of underscores and a single JSON array. It leaves ambiguous prose to the worker. A finite difference pattern alone gives no continuation theorem.

## Select a draft

The scheduler ranks complete candidates by proof length and detected risks. Each risk category adds 400 points. New jobs add 200 per detected machinery category, 100 per lemma or claim heading and 150 per distinct citation without a matching registered Lean name. Machinery hints cover analytic limits, formal series, choice and computation. A registered name is a possible reuse opportunity. Check the actual theorem, imports and assumptions separately.

Lower scores influence synthesis order and selection when there is no spare synthesis capacity. The checker may propose a lower-scoring argument. The report can recommend separate review, while the original reviewed draft keeps its hash. No alternative inherits a review or silently enters Lean. Only the usual independent reviews, fresh literature clearance, integration and requested formal checks can lead to `human_review`.

Run `python3 -B harness.py --audit-proof "$ROOT/live/$NAME"` for a completed job. The audit checks the recorded graph digest and worker output hashes. `--report "$NAME" --root "$ROOT"` shows the opening, attempts without a brief, overlapping reductions and formalization estimates.
