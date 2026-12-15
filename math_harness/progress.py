"""Conservative local stopping rules. Similarity is a spending signal, never proof evidence."""

import re

from math_harness.profiles import BANDS


def tokens(text):
    return re.findall(r"\w+|[^\w\s.,:;!?]", text.strip())


def similar(a, b):
    x, y = tokens(a), tokens(b)
    if not x or not y or x == ["none"] or y == ["none"]:
        return False
    if x == y:
        return True

    # Preserve constants, variables and relation signs when comparing paraphrases.
    def anchors(words):
        return [w for w in words if len(w) == 1 or not w.isalpha()]

    if min(len(x), len(y)) < 6 or anchors(x) != anchors(y):
        return False
    return len(set(x) & set(y)) / len(set(x) | set(y)) >= 0.85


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
    if len(h) >= 2 and all(
        p["progress"] in ("blocked", "reformulation") for p in h[-2:]
    ):
        return "two attempts without a new deduction"
    return None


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
        if len(shared(tree.nodes, tree.roots, tree.prior_steps)) >= 2:
            stuck = True
        if status in ("partial", "stalled", "blocked") and (stuck or hard >= 2):
            j = max(j, min(i + 1, len(levels) - 1))
        if status in ("partial", "stalled", "blocked") and j > i:
            progress.update(
                recommended_profile=levels[j],
                reason="Difficulty estimate, repeated hard attempts or stalled progress. Review before escalating.",
            )
    return progress
