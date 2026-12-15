"""Select applicable finite tests and admit only bounded, nonduplicate work."""

import json
import subprocess

from math_harness import legacy_experiments, structures
from math_harness.common import Pause, digest, encode, write


def options(tree, n):
    """Prefer explicit inputs, then local subproblems, then the target structure."""
    profile = tree.plan.get("structure", {})
    follow = n.get("answer", {}).get("next_step", "")
    choices = set(profile.get("recipes", ()))
    local = set()
    if n["parent"] or follow:
        text = (n["task"] if n["parent"] else "") + " " + follow
        local = set(structures.recognize(text, tree.tools)["recipes"])
    probe = profile.get("probe")
    names = (choices | local) & tree.tools.keys()
    if tree.plan.get("recipe_policy") != 4:
        return sorted(names)
    used = {tree.experiments[k]["name"] for k in n["experiments"]}
    return sorted(
        names,
        key=lambda k: (k in used, not (probe and k == probe[0]), k not in local, k),
    )


def recipes(tree, n):
    if not tree.r.cfg.experiments or (
        tree.limit - tree.total <= 1 and not n["experiments"]
    ):
        return {}
    if tree.plan.get("recipe_policy", 1) in (1, 2):
        return legacy_experiments.recipes(tree, n)
    if len(tree.experiments) >= tree.r.cfg.experiments:
        return {}
    names = options(tree, n)
    return {k: tree.tools[k] for k in names}


def prime(tree):
    if tree.plan.get("recipe_policy", 1) in (1, 2):
        return legacy_experiments.prime(tree)
    probe = tree.plan.get("structure", {}).get("probe")
    if not probe or len(tree.experiments) >= tree.r.cfg.experiments:
        return
    for key in tree.roots:
        node = tree.nodes[key]
        if not key.startswith("blind") and node["strategy"] in (
            "counter",
            "experiment",
        ):
            if tree.plan.get("recipe_policy") == 4:
                if probe[0] not in options(tree, node):
                    return
                node["offered"] = [probe[0]]
            tree.test_recipe(node, *probe)
            break


def execute(tree, n, name, args, experiment):
    key = digest(encode([name, args]))
    if tree.plan.get("recipe_policy") == 4 and name not in n.get("offered", ()):
        tree.settle(n, "partial", "experiment outside offered methods")
        return
    if key in n["experiments"]:
        tree.settle(n, "stalled", "repeated experiment")
        return
    if key not in tree.experiments:
        if len(tree.experiments) >= tree.r.cfg.experiments:
            tree.settle(n, "partial", "experiment limit")
            return
        receipt = dict(name=name, arguments=args)
        cached = tree.r.dir / ("experiment-" + key + ".json")
        if cached.exists():
            saved = json.loads(cached.read_text())
            if saved["hash"] != digest(encode(saved["data"])) or any(
                saved["data"].get(k) != v for k, v in receipt.items()
            ):
                raise Pause("Experiment receipt changed")
            receipt = saved["data"]
        try:
            if not cached.exists():
                receipt["output"] = experiment(
                    name,
                    args,
                    min(12, tree.r.budget.remaining()),
                )
        except (ValueError, subprocess.TimeoutExpired, OSError) as exc:
            receipt["error"] = str(exc)[:400]
        if not cached.exists():
            write(cached, dict(data=receipt, hash=digest(encode(receipt))))
        tree.experiments[key] = receipt
    n["experiments"].append(key)
    tree.r.event("lab", n["id"], "experiment", tree.experiments[key])
