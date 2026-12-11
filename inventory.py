"""Reproduce the inspection of a full clone without moving refs or executing its code."""

import csv
import hashlib
import io
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
M = "68cd93d755cb0263d3aaec2acce9d6334cb2c87e"
R = "5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62"
A = "ea2862253a9290434c0b79a16826df3a6c364749"
S = "research/erdos-open-problem-screening/"
BASE = "https://github.com/1337isnot1337/solved-conjectures"
FILES = {
    "LICENSE": (M, "LICENSE"),
    "policy-main.txt": (M, "AGENTS.md"),
    "policy-research.txt": (R, "AGENTS.md"),
    "prior-art-venues.md": (M, "docs/prior-art-venues.md"),
    "screening/screen_erdos.py": (R, S + "screen_erdos.py"),
    "screening/verdicts.tsv": (R, S + "verdicts.tsv"),
    "screening/candidates.tsv": (R, S + "candidates.tsv"),
    "screening/excluded.tsv": (R, S + "excluded.tsv"),
    "screening/formal_status.tsv": (R, S + "formal_status.tsv"),
    "brown-mol/check.py": (M, "results/brown-mol/check.py"),
    "brown-mol/check-output.json": (M, "results/brown-mol/check-output.json"),
    "strong-c6/check.py": (M, "results/erdos-584-strong-c6/check.py"),
}


def inspect(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args])

    def show(ref, path):
        return git("show", ref + ":" + path)

    def rows(name):
        return list(
            csv.DictReader(
                io.StringIO(show(R, S + name + ".tsv").decode()), delimiter="\t"
            )
        )

    data = {"refs": {"main": M, "research": R, "audit": A}}
    for name, ref in data["refs"].items():
        paths = git("ls-tree", "-r", "--name-only", ref).decode().splitlines()
        data[name] = {
            "files": len(paths),
            "commits": int(git("rev-list", "--count", ref)),
            "time": git("show", "-s", "--format=%cI", ref).decode().strip(),
            "workflows": sum(p.startswith(".github/workflows/") for p in paths),
            "lean_sources": sum(p.endswith(".lean") for p in paths),
            "python": sum(p.endswith(".py") for p in paths),
            "result_folders": len(
                {
                    p.split("/")[1]
                    for p in paths
                    if p.startswith("results/") and p.count("/") >= 2
                }
            ),
        }
    table = show(M, "README.md").decode().split("## Results\n")[1].split("\n## ")[0]
    statuses = Counter(
        re.findall(
            r"✅|🟡|🟢|⬜",
            "\n".join(line for line in table.splitlines() if line.startswith("| **")),
        )
    )
    data["ranked"] = {"entries": sum(statuses.values()), "status": statuses}
    v = rows("verdicts")
    data["screening"] = {
        "candidate_rows": len(rows("candidates")),
        "excluded_rows": len(rows("excluded")),
        "verdict_rows": len(v),
        "unique_numbers_with_verdicts": len({r["number"] for r in v}),
        "verdict_counts": Counter(r["verdict"] for r in v),
    }
    review = show(R, "research/bss-permanent-graph/REVIEW.md").decode()
    data["bss_sha256"] = {}
    for f in ("PROOF.md", "SOURCES.md"):
        digest = hashlib.sha256(
            show(R, "research/bss-permanent-graph/" + f)
        ).hexdigest()
        if digest not in review:
            raise RuntimeError("Review does not identify " + f)
        data["bss_sha256"][f] = digest
    data["bundled_files"] = {}
    for name, (ref, path) in FILES.items():
        content = show(ref, path)
        if content != (ROOT / "original" / name).read_bytes():
            raise RuntimeError("Bundled file differs from pinned source: " + name)
        data["bundled_files"][name] = {
            "sha256": hashlib.sha256(content).hexdigest(),
            "url": f"{BASE}/blob/{ref}/{path}",
        }
    return data


if __name__ == "__main__":
    print(json.dumps(inspect(sys.argv[1]), ensure_ascii=False, indent=2))
