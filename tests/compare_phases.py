"""Offline Phase 9 comparison. Read Git blobs as data, never execute historical code."""

import ast
import json
import subprocess
from pathlib import Path

import audit_costs
from math_harness import benchmarks, domain_benchmark, retrieval

BASE = "34c5db0acbe7afe9913b7bacb1ca8d7fa34391f4"
ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True)


def architecture(files):
    edges = set()
    sizes = {}
    for filename, source in files.items():
        path = Path(filename)
        sizes[filename] = len(source.splitlines())
        if path.parent.name != "math_harness":
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom):
                if node.module == "math_harness" or (
                    node.level == 1 and not node.module
                ):
                    edges.update((path.stem, a.name) for a in node.names)
                elif node.level == 1 or (node.module or "").startswith("math_harness."):
                    edges.add((path.stem, node.module.split(".")[-1]))
            elif isinstance(node, ast.Import):
                edges.update(
                    (path.stem, a.name.split(".")[1])
                    for a in node.names
                    if a.name.startswith("math_harness.")
                )
    return dict(
        core_lines=sum(sizes.values()),
        package_modules=sum(name.startswith("math_harness/") for name in files),
        largest=max(sizes.values()),
        director_lines=sizes["math_harness/director.py"],
        director_dependencies=sum(a == "director" for a, b in edges),
        mutual_pairs=sorted((a, b) for a, b in edges if a <= b and (b, a) in edges),
    )


def current():
    paths = [
        *ROOT.joinpath("math_harness").glob("*.py"),
        ROOT / "harness.py",
        ROOT / "replay.py",
    ]
    return architecture({p.relative_to(ROOT).as_posix(): p.read_text() for p in paths})


def dispatch(before, after):
    if before.keys() != after.keys():
        raise ValueError("Changed scripted scenario set")
    for name, original in before.items():
        latest = after[name]
        for field in ("status", "steps", "launches", "cache_hits"):
            if original[field] != latest[field]:
                raise ValueError(f"Changed {name} {field}")
        if latest["new_prompt_bytes"] > original["new_prompt_bytes"]:
            raise ValueError(f"Larger prompt payload for {name}")

    def totals(rows):
        return {
            k: sum(r[k] for r in rows.values())
            for k in ("launches", "cache_hits", "new_prompt_bytes")
        }

    return dict(cases=len(before), before=totals(before), after=totals(after))


def compare():
    def blob(name):
        return git("show", BASE + ":" + name)

    paths = git(
        "ls-tree", "-r", "--name-only", BASE, "math_harness", "harness.py", "replay.py"
    ).splitlines()
    old = architecture({p: blob(p) for p in paths if p.endswith(".py")})
    for name, run in (
        ("domains", domain_benchmark.benchmark),
        ("novelty", benchmarks.challenge),
        ("retrieval", retrieval.benchmark),
    ):
        expected = json.loads(blob(f"evidence/{name}.json"))
        actual = json.loads(json.dumps(run()))
        if name == "retrieval":
            # Check today's full receipts before comparing the original endpoints.
            if actual != json.loads((ROOT / "evidence/retrieval.json").read_text()):
                raise ValueError("Changed current retrieval benchmark")
            extra = 0
            for case in actual["cases"]:
                added = case.pop("hexagon_queries")
                extra += added
                case["queries"] -= added
        if actual != expected:
            raise ValueError(f"Changed {name} benchmark. Inspect individual cases.")
    return dict(
        baseline=BASE,
        before=old,
        after=current(),
        identical_benchmarks=["domains", "novelty"],
        retrieval=dict(
            original_queries_and_outcomes_identical=True,
            additional_hexagon_queries=extra,
        ),
        dispatch=dispatch(
            json.loads(blob("evidence/dispatch.json")), audit_costs.measure()
        ),
    )


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
