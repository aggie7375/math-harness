"""Conservative local stopping rules. Similarity is a spending signal, never proof evidence."""

import re
from collections import Counter

from math_harness.profiles import BANDS


def similar(a, b):
    """Only harmless whitespace changes may suppress a mathematical step."""
    x = " ".join(a.split())
    return bool(x and x != "none" and x == " ".join(b.split()))


def overlap(a, b):
    """Soft planning hint only. Never use word overlap to reject a proof."""
    x, y = (set(re.findall(r"\w+|[^\w\s]", t)) for t in (a, b))
    return min(len(x), len(y)) >= 6 and len(x & y) / len(x | y) >= 0.85


def record(n, a, *, scoped=False):
    h = n["history"]
    item = h[-1]
    item.update({k: a[k] for k in ("progress", "obstacle", "deduction", "difficulty")})
    if a["decision"] != "partial":
        return None
    if a["progress"] == "advance" and any(
        (not scoped or a["boundary"] == p["boundary"])
        and similar(a["deduction"], p["deduction"])
        for p in h[:-1]
    ):
        item["progress"] = "reformulation"


def reject(tree, node):
    item = node["history"][-1]
    step = item["step"]
    flags = ["unaccepted_candidate"]
    tree.register.quarantine[step] = flags
    tree.register.entries[:] = [e for e in tree.register.entries if e["step"] != step]
    withhold(node, item, flags, rejected=True)
    tree.settle(node, "partial", "candidate did not clear review")


def supported(item):
    """One signal for branch allocation, independent of wording or test count."""
    return bool(
        item.get("score") and not any(item.get(k) for k in ("flags", "duplicate_of"))
    )


def productive(tree, node):
    last = node["history"][-1]
    return supported(last) if tree.r.adaptive else bool(last.get("score"))


def stop_reason(n):
    history = n["history"]
    if (
        history[-1]["decision"] == "partial"
        and len(history) >= 2
        and all(
            item["progress"] in ("blocked", "reformulation") for item in history[-2:]
        )
    ):
        return "two attempts without a new deduction"


def withhold(n, item, flags, *, rejected=False):
    item.update(
        score=0,
        progress="blocked",
        deduction="none",
        obstacle="Review failed"
        if rejected
        else "Recheck the argument from the target.",
        claim="Withheld",
        boundary="Withheld",
        flags=flags,
    )
    if not rejected:
        item["decision"] = "partial"
    if "signals" in item:
        item["signals"] = ["quarantined"]
    if item is n["history"][-1]:
        n.pop("answer", None)


def credit(item, answer, tested, duplicate):
    if duplicate:
        item.update(progress="reformulation", duplicate_of=duplicate)
        return 0
    item["score"] = 1 + int(bool(answer.get("method_check"))) + int(tested)
    return item["score"]


def usable(receipt):
    return "error" not in receipt and receipt.get("output") not in (None, "unknown")


def exclusion(receipt):
    """Only explicit, exhaustive negative results count, within their saved inputs."""
    if not usable(receipt):
        return False
    name, out = receipt["name"], receipt["output"]
    return (
        (name in ("sat", "smt") and out == "unsat")
        or (name == "modular_roots" and out == [])
        or (name == "composite" and out == "No composite in tested interval")
        or (
            name == "q_narayana"
            and isinstance(out, dict)
            and out.get("checked", 0) > 0
            and out.get("scope") == "finite box only"
            and "witness" in out
            and out["witness"] is None
        )
    )


def summarize(tree, n):
    """Audit each receipt once per branch, separately from provisional reasoning."""
    history = n["history"]
    item = history[-1]
    signals = []
    item["signals"] = signals
    previous = history[-2].get("experiment_count", 0) if len(history) > 1 else 0
    item["experiment_count"] = len(n["experiments"])
    if item.get("flags"):
        signals.append("quarantined")
        return
    if item.get("score"):
        signals.append("new_deduction")
    if item["progress"] == "reformulation":
        signals.append("reformulation")
    if item["progress"] == "blocked" or item["obstacle"].strip().lower() not in (
        "",
        "none",
        "n/a",
    ):
        signals.append("unresolved_obstruction")
    if (
        item.get("overlap")
        or item.get("duplicate_of")
        or n.get("reason")
        in ("no further progress", "repeated experiment", "shared obstacle")
        or any(
            similar(item["obstacle"], p["obstacle"])
            for p in history[:-1]
            if not p.get("flags")
        )
    ):
        signals.append("repeated_approach")
    finite = [k for k in n["experiments"][previous:] if exclusion(tree.experiments[k])]
    if finite:
        signals.append("finite_exclusion")
        item["finite_exclusions"] = finite


def shared(nodes, roots, prior):
    blocked = []
    for key in roots:
        n = nodes[key]
        if (
            len(n["history"]) > prior.get(key, 0)
            and n["history"][-1]["progress"] in ("blocked", "reformulation")
            and n["status"] in ("ready", "stalled", "partial")
        ):
            blocked.append(n)
    return [
        n
        for n in blocked
        if any(
            n is not m
            and similar(n["history"][-1]["obstacle"], m["history"][-1]["obstacle"])
            for m in blocked
        )
    ]


def signals(tree):
    counts = Counter()
    for node in tree.nodes.values():
        for attempt in node["history"]:
            counts.update(attempt.get("signals", ()))
    return dict(counts)


def shared_roots(tree):
    roots = [
        key for key in tree.roots if not tree.planner or not key.startswith("blind")
    ]
    if tree.current_policy:
        roots = [
            key
            for key in roots
            if not tree.nodes[key]["history"]
            or not tree.nodes[key]["history"][-1].get("flags")
        ]
    return shared(tree.nodes, roots, tree.prior_steps)


def wave_advances(tree, start):
    """Count surviving partial deductions and lemma candidates once per wave."""
    entries = tree.register.entries[start:]
    if tree.r.adaptive:
        valid = {
            a["step"] for n in tree.nodes.values() for a in n["history"] if supported(a)
        }
        entries = [e for e in entries if e["step"] in valid]
    return sum(
        1
        for entry in entries
        if entry["kind"] == "lemma"
        or tree.r.records[entry["step"]]["output"]["decision"] == "partial"
    )


def report(tree, selection, status):
    reasons = {k: n["reason"] for k, n in tree.nodes.items() if "reason" in n}
    progress = dict(attempts=tree.total, stops=reasons)
    if selection:
        selected = selection["selected"]
        levels = list(BANDS)
        i = levels.index(selection["profile"])
        j = levels.index(selected["band"])
        history = [item for key in tree.roots for item in tree.nodes[key]["history"]]
        hard = sum(item.get("difficulty") == "hard" for item in history)
        stuck = any(
            reason in ("two attempts without a new deduction", "shared obstacle")
            for reason in reasons.values()
        )
        blocked = (
            shared_roots(tree)
            if tree.current_policy
            else shared(tree.nodes, tree.roots, tree.prior_steps)
        )
        if len(blocked) >= 2:
            stuck = True
        if status in ("partial", "stalled", "blocked") and (stuck or hard >= 2):
            j = max(j, min(i + 1, len(levels) - 1))
        if status in ("partial", "stalled", "blocked") and j > i:
            progress.update(
                recommended_profile=levels[j],
                reason="Difficulty estimate, repeated hard attempts or stalled progress. Review before escalating.",
            )
    return progress
