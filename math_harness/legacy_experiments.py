"""Historical worker menus and automatic probes for pre-structure plans."""

import re

from math_harness import deductions


def relevant_tools(text, tools):
    """Select only available recipes with a matching mathematical input."""
    text = text.casefold()
    keys = set()

    def has(pattern):
        return re.search(pattern, text) is not None

    digit = has(r"digit[ -]?sum|sum of (?:the )?digits|thue.morse")
    if has(
        r"compositional inverse|formal (?:power )?series|series reversion|inverse series"
    ) or (digit and "inverse" in text):
        keys.add("series_inverse")
        if digit:
            keys.add("digit_inverse")
            if has(r"frequency|density|runs?|consecutive"):
                keys.add("digit_runs")
    if has(
        r"\b(?:graphs?|trees?|cliques?|ramsey|vertices|chromatic|adjacency|triangles? in a graph)\b"
    ):
        keys.add("graph")
    if has(r"\b(?:sat|cnf|boolean|clauses?|satisfiability|k.colou?r(?:able|ing))\b"):
        keys.add("sat")
    polynomial = has(r"polynomial|diophantine|integer roots?")
    if polynomial:
        keys.update(("poly_factor", "smt"))
    if has(r"gaussian (?:binomial|coefficient)|q[ -]?binomial|narayana"):
        keys.add("gaussian_ratio")
    if has(r"narayana|g\(2m,\s*m\).*g\(n,\s*k\)"):
        keys.add("q_narayana")
    if has(r"unimodal|log[ -]?concav|coefficient|narayana"):
        keys.add("unimodality")
    if has(
        r"\b(?:primes?|primality|composite|divisib\w*|integer factori[sz]\w*|prime factors?)\b"
    ):
        keys.add("composite")
        # These adapters all provide integer factorization. Advertise one.
        for name in ("pari", "sage", "wolfram"):
            if name in tools:
                keys.add(name)
                break
    return {key: tools[key] for key in sorted(keys & tools.keys())}


def recipes(tree, n):
    text = (tree.target["statement"] + " " + n["task"]).casefold()
    if tree.plan.get("recipe_policy") == 2:
        if len(tree.experiments) >= tree.r.cfg.experiments:
            return {}
        return relevant_tools(
            text + " " + n.get("answer", {}).get("next_step", ""), tree.tools
        )
    # Older saved plans must reconstruct the original worker prompt.
    if tree.r.enhanced:
        text += " " + n.get("answer", {}).get("next_step", "").casefold()
        digit = bool(
            re.search(r"digit[ -]?sum|sum of (?:the )?digits|thue.morse", text)
        )
        if re.search(
            r"compositional inverse|formal (?:power )?series|series reversion|inverse series",
            text,
        ) or (digit and "inverse" in text):
            keys = ["series_inverse"]
            if digit:
                keys.insert(0, "digit_inverse")
                if tree.planner and re.search(
                    r"frequency|density|runs?|consecutive", text
                ):
                    keys.insert(0, "digit_runs")
            return {k: tree.tools[k] for k in keys if k in tree.tools}
    keys = {"smt", "sat"}
    if re.search("graph|tree|clique|ramsey|cycle", text):
        keys.add("graph")
    if re.search("polynom|gaussian|narayana|unimodal|coefficient|q-binomial", text):
        keys.update(("poly_factor", "unimodality", "gaussian_ratio"))
    if (
        "narayana" in text
        or "2505.09821" in text
        or "2505.09821" in tree.target["identity"]
    ):
        keys.add("q_narayana")
    if re.search("prime|divisib|composite|factor|integer", text) or len(keys) == 2:
        keys.update(("composite", "pari", "sage", "wolfram", "poly_factor"))
    return {k: tree.tools[k] for k in sorted(keys & tree.tools.keys())}


def prime(tree):
    # Legacy plans must replay their historical source-specific probes.
    text = re.sub(r"\s+", "", tree.target["statement"]).casefold()
    digit = (
        tree.r.enhanced
        and tree.target["identity"].casefold().removeprefix("arxiv:")
        == "1810.03533#conjecture-2.15"
        and "inverse" in text
        and ("digit" in text or "thue" in text)
    )
    runs = False
    if tree.planner:
        from math_harness.scouting import identity as source_key

        source = source_key(tree.target["identity"])
        if "inverse" in text and ("digit" in text or "thue" in text):
            digit = source == "1810.03533#conjecture-2.15"
            runs = source == "1810.03533#conjecture-2.16"
    if not tree.r.cfg.experiments or not (
        runs
        or digit
        or (
            "2505.09821" in deductions.source_ids(tree.target["identity"])
            and "g(2m,m)g(n,k)g(n,k+m)/g(n,m)" in text
            and "unimodal" in text
        )
    ):
        return
    for key in tree.roots:
        n = tree.nodes[key]
        if len(tree.experiments) >= tree.r.cfg.experiments:
            return
        if n["strategy"] in ("experiment", "counter") and not key.startswith("blind"):
            if runs:
                tree.test_recipe(n, "digit_runs", [7, 128])
                break
            if digit:
                tree.test_recipe(n, "digit_inverse", [7, 96])
                break
            tree.test_recipe(n, "q_narayana", [[0, 8], [0, 8], [0, 8]])
            break
