"""Report local screening counts and SHA-256 digests of packaged resources."""

import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESOURCES = ROOT / "resources"

# Optional consistency check for data maintainers with an archival Git checkout.
# Only compare files shipped byte for byte. The guide and CLI help are local.
DATA_REV = "5ac27accb6e5d4d62689c51a9cbe6b74c8f7ee62"
CHECK_REV = "68cd93d755cb0263d3aaec2acce9d6334cb2c87e"


def compare(repo, name, content):
    if name.endswith(".tsv"):
        path = DATA_REV + ":research/erdos-open-problem-screening/" + Path(name).name
    elif name.startswith(("brown-mol/", "strong-c6/")):
        path = (
            CHECK_REV + ":results/" + name.replace("strong-c6/", "erdos-584-strong-c6/")
        )
    elif name == "LICENSE":
        path = CHECK_REV + ":LICENSE"
    else:
        return
    if content != subprocess.check_output(["git", "-C", str(repo), "show", path]):
        raise ValueError(f"Archive mismatch for {name}")


def inspect(repo=None):
    def rows(stem):
        with (RESOURCES / "screening" / (stem + ".tsv")).open(encoding="utf8") as f:
            return list(csv.DictReader(f, delimiter="\t"))

    verdicts = rows("verdicts")
    files = {}
    for path in sorted(RESOURCES.rglob("*")):
        if (
            not path.is_file()
            or path.suffix not in {".tsv", ".md", ".json", ".py"}
            and path.name != "LICENSE"
        ):
            continue
        name = path.relative_to(RESOURCES).as_posix()
        content = path.read_bytes()
        if repo is not None:
            compare(repo, name, content)
        files[name] = {"sha256": hashlib.sha256(content).hexdigest()}
    return {
        "screening": {
            "candidate_rows": len(rows("candidates")),
            "excluded_rows": len(rows("excluded")),
            "verdict_rows": len(verdicts),
            "unique_numbers_with_verdicts": len({r["number"] for r in verdicts}),
            "verdict_counts": Counter(r["verdict"] for r in verdicts),
        },
        "bundled_files": files,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive",
        nargs="?",
        type=Path,
        help="Optional local Git archive of the versioned data and checkers",
    )
    print(
        json.dumps(inspect(parser.parse_args().archive), ensure_ascii=False, indent=2)
    )
