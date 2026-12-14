# Research playbook

[Overview](README.md) · [Literature review](resources/prior-art-venues.md) · [Verification](docs/verification.md)

Use this guide to prepare an investigation, decide when to change direction and review the resulting dossier.

## Define a target

A useful brief identifies a mathematical statement precisely enough that two independent reviewers can agree on what would settle it. Include the primary source and exact subpart whenever possible.

```text
Question       What must be proved or disproved?
Source         Which version, section and statement define the question?
Scope          Which objects, parameters, hypotheses and quantifiers apply?
Success        What would constitute a complete answer?
Prior work     What is already known? Which cases remain open?
First test     What calculation or example would challenge the proposed approach?
Profile        Which difficulty range and search structure fit this question?
Budget         Which spending guards and time limits should apply?
```

If the investigation starts from a broad area, compare candidate questions by significance, the evidence that they remain open and the specificity of the proposed first step. Use [automatic discovery](docs/running.md#persistent-discovery) to try further candidates when screening fails. Keep the chosen target fixed once proof search begins. Treat the saved candidate pool as unverified leads.

## Establish what is known

Read the primary statement before relying on summaries. Screen later work by abstract. An explicit claim to solve the exact question is enough to set the target aside. For a restricted result, identify the missing cases and check whether other papers cover them. Consult a theorem statement when the abstract leaves the scope unclear. Record any change in the hypotheses that could alter the conclusion. If a competing claim appears, preserve its date and a precise source locator.

A search can establish what the reviewer examined. It cannot establish that no earlier answer exists. Report unavailable sources, unresolved disagreements and the limits of the comparison.

## Choose independent approaches

| Approach | First question | Useful result |
|---|---|---|
| Direct proof | Which invariant survives the key operation? | A lemma with explicit hypotheses and equality cases |
| Counterexample | What is the smallest obstruction compatible with all assumptions? | A witness and an independent calculation |
| Algebraic reduction | Which implication requires additional conditions? | A derivation in both directions or a precise gap |
| Computation | Which finite test would distinguish two explanations? | Inputs, outputs, a negative control and a statement of scope |

Delegate a lemma only when its statement is sufficiently precise for another worker to use. Record the premises it needs and where its conclusion enters the larger proof. If a premise fails, return to the parent question and consider another route.

## Evaluate progress

For [open-ended work](docs/running.md#open-ended-proof-search), compare the starting and closing obligations in each wave of `until-solved.json`. Identify the specific case a new deduction resolves. Preserve failed checks when changing approach. If the director stops for stagnation, assess the unresolved obstruction before allocating more resources.

Start with [the performance report](docs/running.md#read-a-performance-report). Compare the discovery and post-clearance shares of total job cost. Trace any proof-bearing assessment brief through `proofs.json` before describing independent discoveries. If the checker found a shorter argument, compare its mathematical dependencies with the reviewed draft and review it separately.

Read `register.json` alongside the original argument. Check each quantifier, parity restriction and boundary case against the conclusion and the proposed next step. Withheld reports remain in their original packets for audit. Re-derive a shared lemma before relying on it. Preserve independence for blind attempts and reviewers.

For exact polynomial tests, verify the parameter mapping and quotient first. A fall followed by a later rise refutes unimodality for that polynomial. Check the coefficients independently and verify that the inputs satisfy the conjecture. Record a successful finite box with all bounds.

Inspect the latest deduction and obstacle on each branch. If the same conclusion appears with a different proof, check whether the new argument removes a hypothesis or resolves a gap. Compare a shared obstruction with the exact obligation before increasing the profile. A broader search is useful when there is a concrete alternative to test.

## Review the argument

1. Read the submitted claim against the primary source. Check the range of each variable, the direction of every implication and whether any constant depends on a hidden parameter.
2. Identify the step most likely to fail. Derive it independently or find a concrete counterexample.
3. Reproduce essential calculations from the definitions. A finite witness can disprove a universal statement. A finite list of successful cases usually cannot prove one.
4. Compare the version reviewed with the version submitted. Any substantive repair requires another review.
5. If Lean verification ran, compare the theorem type with the intended mathematical conclusion. Check the axiom list and both replay results.

## Hand off the result

For a complete candidate, provide the statement, source audit, argument, calculations, review findings and any remaining assumptions. Distinguish internal review from external acceptance.

For an incomplete result, identify the strongest established lemma, the first unsupported inference, approaches already ruled out and one test that could move the investigation forward. Record file paths and proof hashes so another researcher can verify the same version.
