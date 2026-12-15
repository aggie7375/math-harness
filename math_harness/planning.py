"""Deterministic proof allocation. A routing hint never establishes a theorem."""

import re
from collections import Counter

from math_harness import deductions, progress
from math_harness.runtime import digest, encode, write

GUIDE = """Solve the full assignment by the assigned method. A focus is a priority only.
Re-derive shared facts and child claims. Check hypotheses, endpoints and failures.
Give a concrete method_check and your key scoped equation or invariant in reduction.
Align claim, proof, checks, boundary and next_step. Finite passes cannot prove generality.
Use advance for a candidate or new supported partial deduction with exact scope.
Otherwise give deduction='none' and reformulation, blocked or pending (delegate/experiment).
Reuse unchanged obstacle wording. Suggest a self-contained narrower suggested_lemma.
Delegate up to three smaller lemmas with needs referencing earlier indices from 0.
Use a named recipe and JSON argument string, no code. Defaults: lemmas=[], arguments='[]',
experiment='none'. Avoid repeats. Give the best result on the final attempt."""
FALSIFY = """Test a minimal witness first. Check every hypothesis, boundary and quantifier
exactly. In method_check give concrete inputs and the violation or excluded range, or
explain a specific obstruction. Request a suitable finite experiment if useful. A failed
search leaves larger cases open. Recompute a reported witness independently."""


# Restrict algebraic normalization to whole relations with the same symbols.
# In particular, do not rename variables, drop signs, or simplify denominators.
def signature(text):
    s = text.strip().strip("$").strip()
    s = re.sub(r"\\(?:leq?|geq?)\b", lambda m: "<=" if m[0][1] == "l" else ">=", s)
    s = s.replace("≤", "<=").replace("≥", ">=").replace("−", "-")
    s = re.sub(r"\s*([=<>+*/^(),-])\s*", r"\1", s)
    m = re.fullmatch(r"([^=<>!]+)(>=|<=|=|<|>)([^=<>!]+)", s)
    if m and not re.search(r"\s|⇒|→|:|;|\\(?:implies|neq)", s):
        left, op, right = m.groups()
        if op in (">", ">=") or (op == "=" and left > right):
            return right + op.replace(">", "<") + left
    return s


def same_deduction(left, right):
    # Only allow reversing a single atomic comparison. General algebraic
    # signatures are useful for routing but cannot certify equivalence.
    atomic = r"\s*(?:[a-zA-Z]|[0-9]+)\s*(?:<=|>=|[=<>≤≥])\s*(?:[a-zA-Z]|[0-9]+)\s*"
    return progress.similar(left, right) or (
        all(re.fullmatch(atomic, s) for s in (left, right))
        and signature(left) == signature(right)
    )


def lemma(answer, task):
    suggested = deductions.lemma(answer, task)
    if suggested:
        return suggested
    # Extract a verbatim proposition, never invent a premise from free prose.
    for field in ("obstacle", "next_step"):
        match = re.fullmatch(
            r"(?:it (?:remains|suffices) to (?:prove|show)(?: that)?|missing lemma:|prove that)\s+(.+)",
            answer[field].strip(),
            re.I,
        )
        if match:
            return deductions.lemma(dict(answer, suggested_lemma=match[1]), task)


def specialist(task):
    if re.search(
        r"denominator|coefficient|factorization|polynomial|identity|divisib|congruence",
        task,
        re.I,
    ):
        return "algebra"
    return "direct"


def complete_route(text):
    """Reserve a narrow opening for an apparent end-to-end argument."""
    if re.search(
        r"\b(?:seek|try|investigate|unresolved|missing step|it remains|open gap|alternatively|unclear|would suffice)\b",
        text,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"\b(?:proving the claim|this proves|works uniformly|completes the proof|establishes the (?:claim|result)|therefore|hence|thus)\b",
            text,
            re.I,
        )
    )


def goals(plan):
    assessment = plan.get("prior_results", {}).get("assessment") or {}
    remaining = plan.get("remaining", assessment.get("remaining", "")).strip()
    if not remaining or remaining.lower() in deductions.MISSING:
        return {}
    # Only split explicit list items. Keep hypotheses inside each item.
    items = re.split(r"\n\s*(?:[-*•]|\d+[.)])\s+", remaining)
    return {f"gap{i}": s for i, s in enumerate(dict.fromkeys(items), 1) if s.strip()}


class Planner:
    def __init__(self, tree, proof_like):
        self.tree = tree
        self.gaps = goals(tree.plan)
        self.focus = {}
        self.visits = Counter()
        self.actions = []
        self.steps = {}
        self.collisions = []
        self.guided = "branch0"
        self.strong = proof_like and complete_route(tree.r.target["attack"])
        ratings = (tree.r.selection or {}).get("selected", {}).get("ratings", {})
        self.falsifiable = ratings.get(
            "counterexample_difficulty", 100
        ) + 20 < ratings.get("proof_complexity", 0)
        self.opening = (
            "proof development and falsification"
            if self.strong
            else "falsification first"
            if self.falsifiable
            else ("targeted reduction" if self.gaps else "parallel exploration")
        )
        self.known = [
            x["lean_theorem"]
            for x in tree.plan.get("prior_results", {}).get("results", [])
            if x.get("status") == "formal" and x.get("lean_theorem")
        ]

    def routes(self, routes):
        routes = list(routes)
        if self.tree.r.cfg.blind or len(routes) < 2:
            return routes
        if self.falsifiable and not self.strong:
            preferred = ["counter", "experiment"]
        elif self.strong:
            preferred = ["direct", "counter"]
        elif len(self.gaps) == 1:
            preferred = [specialist(next(iter(self.gaps.values())))]
        else:
            preferred = []
        if preferred:
            # Keep calibrated variants and do not add a strategy outside the plan.
            for slot, method in enumerate(preferred):
                for i, (name, _) in enumerate(routes):
                    if name == method:
                        routes[i], routes[slot] = routes[slot], routes[i]
                        break
        self.guided = next(
            (
                "branch" + str(i)
                for i, (name, _) in enumerate(routes)
                if name in ("direct", "algebra")
            ),
            "branch0",
        )
        return routes

    def priority(self, n):
        if n["id"].startswith("blind"):
            return 0
        if (
            n["children"]
            and n["status"] == "ready"
            and any(self.tree.nodes[k]["status"] == "candidate" for k in n["children"])
        ):
            return 12
        if n.get("automatic_lemma") and not n["history"]:
            return 7
        if not n["history"]:
            return 0
        step = n["history"][-1]["step"]
        item = self.steps.get(step, {})
        if item.get("overlap"):
            return -4
        return 2 if item.get("focus") and n["history"][-1].get("score") else 0

    def independent(self, n):
        return (
            not n["parent"]
            and not n["history"]
            and n["id"] != self.guided
            and not n["id"].startswith("blind")
        )

    def supported(self):
        return {
            item["focus"]
            for step, item in self.steps.items()
            if item.get("proposed_resolution")
            and step not in self.tree.register.quarantine
        }

    def allocate(self, batch):
        supported = self.supported()
        for n in batch:
            key = n["id"]
            blind = key.startswith("blind")
            fresh = self.independent(n)
            mode = (
                "blind"
                if blind
                else "independent"
                if fresh
                else "lemma"
                if n["parent"]
                else "guided"
            )
            focus = None
            if not blind and not n["parent"] and not fresh and self.gaps:
                previous = self.focus.get(key)
                if (
                    previous
                    and previous not in supported
                    and n["history"]
                    and n["history"][-1].get("score")
                ):
                    focus = previous
                else:
                    focus = min(
                        self.gaps,
                        key=lambda k: (
                            k in supported,
                            self.visits[k],
                            k == previous,
                        ),
                    )
                self.visits[focus] += 1
            self.focus[key] = focus
            self.actions.append(
                dict(
                    step=key + "-" + str(len(n["history"]) + 1),
                    mode=mode,
                    strategy=n["strategy"],
                    focus=focus,
                    priority=n["priority"],
                )
            )

    def prompt(self, n, context):
        key = n["id"]
        if n["strategy"] in ("counter", "experiment"):
            context["method"] = FALSIFY
        if key.startswith("blind"):
            return
        if self.independent(n):
            for field in (
                "attack_brief",
                "notes",
                "prior_claims_to_verify",
                "provisional",
                "synthesize",
                "other_finite_tests",
                "prior_objections",
                "closed_routes",
                "pivot",
                "prior_results",
            ):
                context.pop(field, None)
            prerequisites = [
                {
                    k: item[k]
                    for k in (
                        "id",
                        "statement",
                        "scope",
                        "definitions",
                        "limitations",
                        "source",
                        "conclusion",
                    )
                    if k in item
                }
                for item in self.tree.plan.get("prior_results", {}).get("results", [])
                if item["status"] in ("formal", "independent")
            ]
            if prerequisites:
                context["prerequisites_to_verify"] = prerequisites
            context["approach"] += (
                " Derive a route independently from the target and checked prerequisites."
            )
        if focus := self.focus.get(key):
            context["focus"] = self.gaps[focus]
        if n["history"] and self.steps.get(n["history"][-1]["step"], {}).get("overlap"):
            context["approach"] += (
                " This reduction overlaps another attempt. Change representation, test its weakest implication or isolate a narrower lemma."
            )

    def observe(self, n, a, step):
        """Record screened contributions. Similar reductions alone never remove a proof."""
        if n["id"].startswith("blind"):
            return
        h = n["history"][-1]
        reduction = a.get("reduction", "").strip()
        if reduction.lower() in deductions.MISSING:
            reduction = h["deduction"]
        item = dict(
            node=n["id"],
            focus=self.focus.get(n["id"]),
            sha256=self.tree.r.records[step]["output_hash"],
            method=n["strategy"],
            reduction=reduction,
        )
        if reduction.lower() not in deductions.MISSING:
            for earlier, other in self.steps.items():
                if earlier in self.tree.register.quarantine:
                    continue
                if other["node"] == n["id"] or not (
                    signature(other["reduction"]) == signature(reduction)
                    or progress.overlap(other["reduction"], reduction)
                ):
                    continue
                item["overlap"] = earlier
                self.collisions.append(dict(step=step, earlier=earlier))
                previous = self.tree.r.records[earlier]["output"]
                if (
                    a["decision"] == "partial"
                    and h.get("score")
                    and previous["decision"] == "partial"
                    and a["boundary"] == previous["boundary"]
                    and same_deduction(a["deduction"], previous["deduction"])
                    and self.tree.nodes[other["node"]]["task"] == n["task"]
                ):
                    h.update(score=0, duplicate_of=earlier, progress="reformulation")
                    self.tree.register.entries[:] = [
                        e for e in self.tree.register.entries if e["step"] != step
                    ]
                break
        item["progress"] = h["progress"]
        item["boundary"] = h["boundary"]
        item["score"] = h["score"]
        item["obstacle"] = h["obstacle"]
        item["experiments"] = list(n["experiments"])
        if item["focus"] and h.get("score") and a.get("focus_status") == "addressed":
            item["proposed_resolution"] = True
        self.steps[step] = item

    def snapshot(self):
        t = self.tree
        safe = {s: v for s, v in self.steps.items() if s not in t.register.quarantine}
        tasks = {}
        for k, n in t.nodes.items():
            if k.startswith("blind"):
                continue
            tasks[k] = dict(
                statement=n["task"],
                requires=n["needs"],
                children=n["children"],
                state=n["status"],
                parent=n["parent"],
                automatic=n.get("automatic_lemma", False),
                focus=self.focus.get(k),
                steps=[h["step"] for h in n["history"] if h["step"] in safe],
            )
        return dict(
            version=1,
            guided_root=self.guided,
            opening=self.opening,
            formal_inputs=self.known,
            target=t.target,
            requires=list(self.gaps),
            attempts=t.total,
            alternatives=[k for k in t.roots if k in tasks],
            obligations={
                k: dict(
                    statement=s,
                    state="provisional"
                    if any(
                        v.get("proposed_resolution") and v["focus"] == k
                        for v in safe.values()
                    )
                    else "open",
                    attempts=[step for step, v in safe.items() if v["focus"] == k],
                )
                for k, s in self.gaps.items()
            },
            tasks=tasks,
            steps=safe,
            assignments=self.actions,
            overlaps=[
                x for x in self.collisions if x["step"] in safe and x["earlier"] in safe
            ],
        )

    def save(self):
        data = self.snapshot()
        write(
            self.tree.r.dir / "obligations.json",
            dict(data=data, sha256=digest(encode(data))),
        )
