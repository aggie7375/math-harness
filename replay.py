"""Check two mathematical examples and replay candidate screening offline."""

import contextlib
import csv
import hashlib
import io
import json
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESOURCES = HERE / "resources"
SCREEN = RESOURCES / "screening"


def verify():
    for name, spec in json.loads((HERE / "evidence/inventory.json").read_text())[
        "bundled_files"
    ].items():
        if (
            hashlib.sha256((RESOURCES / name).read_bytes()).hexdigest()
            != spec["sha256"]
        ):
            raise ValueError("Resource checksum mismatch: " + name)


def table(path):
    with path.open(encoding="utf8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def rescreen():
    # Call tables() in a temporary directory, replacing its network and Git inputs.
    verify()
    env = runpy.run_path(str(SCREEN / "screen_erdos.py"))
    g = env["tables"].__globals__
    rows = table(SCREEN / "candidates.tsv")
    status = [
        dict(
            number=r["number"],
            status={"state": "open"},
            prize=r["prize"],
            tags=r["tags"].split(", "),
            forum=dict(posts=r["forum_posts"], proof_claims=r["proof_claims"]),
        )
        for r in rows
    ]
    # The input readers iterate over open files without explicit closes.
    with contextlib.ExitStack() as stack:
        g["open"] = lambda *a, **kw: stack.enter_context(open(*a, **kw))
        formal, verdicts = g["load_formal"](), g["load_verdicts"]()
        del g["open"]
    with tempfile.TemporaryDirectory() as tmp:
        g.update(
            HERE=tmp,
            load_status=lambda: status,
            repo_links=dict,
            issue_links=dict,
            load_formal=lambda: formal,
            load_verdicts=lambda: verdicts,
        )
        with contextlib.redirect_stdout(io.StringIO()):
            g["tables"](None)
        return table(Path(tmp) / "candidates.tsv"), table(Path(tmp) / "excluded.tsv")


def checks():
    verify()

    def run(name):
        return subprocess.check_output(
            [sys.executable, "-I", "-B", str(RESOURCES / name / "check.py")], timeout=60
        )

    output = run("brown-mol")
    if output != (RESOURCES / "brown-mol/check-output.json").read_bytes():
        raise ValueError("Brown–Mol checker output changed")
    strong = run("strong-c6").decode().strip()
    kept, removed = rescreen()
    return {
        "brown_mol": {"matches_byte_for_byte": True, "output": json.loads(output)},
        "strong_c6": strong,
        "screening": {
            "scope": "Frozen candidate rows plus bundled formal tags and verdicts only. No fresh issue, branch or literature lookup.",
            "remaining_for_triage": len(kept),
            "newly_excluded": {r["number"]: r["reason"] for r in removed},
        },
    }


if __name__ == "__main__":
    print(json.dumps(checks(), ensure_ascii=False, indent=2))


def audit_proof(folder):
    """Read only the supplied job. Re-evaluate saved outputs without dispatch."""
    from math_harness import deductions, persistence, stops
    from math_harness.director import valid_name
    from math_harness.runtime import digest

    config = json.loads((folder / "run.json").read_text())
    flags, _ = persistence.load(folder, config)
    recovery = config.get("capabilities", {}).get("recovery") == 1
    tree = json.loads((folder / "tree.json").read_text())
    status = json.loads((folder / "status.json").read_text())
    if status.get("obligations_sha256"):
        path = folder / "obligations.json"
        if (
            not path.is_file()
            or digest(path.read_text()) != status["obligations_sha256"]
        ):
            raise ValueError("Missing or changed obligation evidence")
    rows = []
    for key, n in tree["nodes"].items():
        for item in n["history"]:
            step = valid_name(item["step"])
            packet = persistence.receipt(
                folder, step, role="worker", expected=status["evidence"][step]
            )
            a, sha = packet["output"], packet["output_hash"]
            if "progress" not in a:
                raise ValueError("Use a completed profiled investigation")
            # Include automated receipts supplied on the first turn.
            prompt = (folder / (step + ".prompt.txt")).read_text()
            context = json.loads(prompt.rsplit("Input data\n", 1)[-1])
            tested = any("output" in x for x in context.get("experiments", []))
            issues, hints = stops.classify(
                deductions.inspect_packet(
                    a, n["strategy"], tested, strict=flags["intelligent"]
                ),
                recovery,
            )
            rows.append(
                dict(
                    ticket=packet["ticket"],
                    step=step,
                    branch=key,
                    flags=issues,
                    **({"advisories": hints} if hints else {}),
                    legacy_method="method_check" not in a,
                    output_hash=sha,
                )
            )
    expected = {
        k
        for k in status["evidence"]
        if re.fullmatch(r"(?:branch[0-9]+|blind)(?:L[0-9]+)*-[0-9]+", k)
    }
    if len(rows) != tree["attempts"] or {r["step"] for r in rows} != expected:
        raise ValueError("Incomplete solver history")
    return dict(
        attempts=len(rows),
        flagged=sum(bool(r["flags"]) for r in rows),
        reports=sorted(rows, key=lambda r: r["ticket"]),
    )
