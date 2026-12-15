"""Extract saved mathematical evidence without running Lean or publishing anything."""

import hashlib
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from math_harness import formal, literature, prooftrace
from math_harness.prooftrace import inputs, read
from math_harness.runtime import digest, encode, write


def handoff(folder, status, packets, draft, *, trace=None):
    """Follow the actual integration inputs, including paired review indices."""
    pins = status["evidence"]
    excluded = read(folder, "register").get("quarantine", {})
    if not pins or any(
        step not in packets or packets[step]["output_hash"] != sha
        for step, sha in pins.items()
    ):
        raise ValueError("Incomplete handoff evidence")
    sha = digest(encode(draft))
    if trace is not None and not trace["draft_sources"]:
        raise ValueError("Missing or quarantined draft source")
    if draft.get("decision") != "candidate":
        raise ValueError("Missing candidate draft")

    def context(step):
        return inputs(folder, step, packets[step].get("prompt_hash"))

    def matches(step, role, decision):
        return (
            step in pins
            and step not in excluded
            and packets[step]["role"] == role
            and packets[step]["output"]["decision"] == decision
        )

    for step in pins:
        if (
            packets[step]["role"] in ("referee", "check")
            and context(step).get("draft_sha256") == sha
            and packets[step]["output"]["decision"] != "pass"
        ):
            raise ValueError("Veto on selected draft")
    roots = [
        k for k in pins if matches(k, "integrate", "ready") and k.startswith("root")
    ]
    root = max(roots, key=lambda k: packets[k]["ticket"], default=None)
    if not root:
        raise ValueError("No ready integration")
    ctx = context(root)
    target = ctx["target"]
    if ctx["draft"] != draft or ctx["draft_sha256"] != sha:
        raise ValueError("Integration refers to another draft")
    refresh = "refresh" + root[4:]
    steps = {"integration": root}
    ordered = sorted(pins, key=lambda k: packets[k]["ticket"], reverse=True)
    for name in ("before", "refresh", "referee", "check"):
        role = "priority" if name in ("before", "refresh") else name
        for step in ordered:
            if not matches(step, role, "clear" if role == "priority" else "pass"):
                continue
            if (
                name == "refresh"
                and step != refresh
                or name == "before"
                and step != status.get("initial_review", "before")
            ):
                continue
            if name == "check" and step != "check-" + steps["referee"].removeprefix(
                "referee-"
            ):
                continue
            data = context(step)
            out = {
                k: v
                for k, v in packets[step]["output"].items()
                if k not in prooftrace.FIELDS.get(role, ())
            }
            # The raw response stays pinned. Reproduce the exact normalized input
            # seen by integration instead of accepting a second stored verdict.
            if role == "priority":
                out = literature.replay(folder, step, packets[step], data)
                if out["decision"] != "clear":
                    continue
            if data.get("target") != target or out != ctx[name]:
                continue
            if name != "before" and data.get("draft_sha256") != sha:
                continue
            if role != "priority" and {"referee", "check", "checker"}.intersection(
                data
            ):
                raise ValueError("Review contains another opinion")
            if role != "priority" and data.get("draft") != draft:
                continue
            if name == "refresh" and (
                data.get("claim") != draft["claim"]
                or data.get("scope") != draft["boundary"]
            ):
                continue
            steps[name] = step
            break
        else:
            raise ValueError("Unbound review evidence for " + name)
    tickets = {k: packets[v]["ticket"] for k, v in steps.items()}
    if not all(
        tickets[role] < tickets["refresh"] < tickets["integration"]
        for role in ("referee", "check")
    ):
        raise ValueError("Out-of-order final review")
    if trace is not None:
        earliest = min(tickets["referee"], tickets["check"])
        if not any(
            entry["step"] in pins
            and entry["role"] in ("worker", "solve", "synthesis")
            and entry["ticket"] in trace["draft_sources"]
            and tickets["before"] < entry["ticket"] < earliest
            and context(entry["step"]).get("target") == target
            for entry in trace["lineage"]
        ):
            raise ValueError(
                "Missing or quarantined draft source for the reviewed target"
            )
    return dict(
        target=target,
        draft=draft,
        draft_sha256=sha,
        reviews={
            key: dict(step=k, sha256=pins[k], decision=packets[k]["output"]["decision"])
            for key, k in steps.items()
        },
        legacy_unhashed_prompts=sorted(
            k for k in steps.values() if not packets[k].get("prompt_hash")
        ),
        dependency_audit=packets[root]["output"]["dependency_audit"],
        credit=packets[root]["output"]["credit"],
    )


def formal_chain(folder, status, packets, selected, final):
    """Each repair must keep the original proposition and follow its predecessor."""
    previous = None
    ticket = packets[selected["reviews"]["integration"]["step"]]["ticket"]
    proposition = packets[final]["output"]["proposition"]
    for i in range(int(final.split("-")[1]) + 1):
        step = f"lean-{i}"
        p = packets.get(step)
        if not p or status["evidence"].get(step) != p["output_hash"]:
            raise ValueError("Missing Lean attempt")
        context = inputs(folder, step, p.get("prompt_hash"))
        if (
            p["role"] != "formal"
            or p["ticket"] <= ticket
            or p["output"]["decision"] != "submit"
            or p["output"]["proposition"] != proposition
            or context.get("draft") != selected["draft"]
            or context.get("target") != selected["target"]
            or context.get("previous") != previous
        ):
            raise ValueError("Changed Lean proposition or attempt sequence")
        previous, ticket = p["output"], p["ticket"]
    return ticket


def verification(folder, status, packets, selected):
    saved = status.get("lean")
    if not isinstance(saved, dict) or not saved:
        return dict(state="no completed Lean receipt"), None
    if saved.get("format") == "modules-v1":
        from math_harness import modular

        return modular.extract(folder, saved, packets, selected, status)
    expected = {k: v for k, v in saved.items() if k != "semantic_review"}
    for step, packet in packets.items():
        if not re.fullmatch(r"lean-\d+", step):
            continue
        directory = folder / step.replace("lean", "formal")
        if read(directory, "receipt") != expected:
            continue
        source = (directory / "Candidate.lean").read_text()
        out = packet["output"]
        prop = out["proposition"]
        if digest(source) != saved["source_sha256"] or source != formal.source(
            prop, out["body"], saved["library"]
        ):
            raise ValueError("Changed Lean source")
        for phase in ("compile", "audit", "replay", "export", "independent"):
            log = (directory / (phase + ".log")).read_text()
            if saved["steps"][phase] != {"exit": 0, "log_sha256": digest(log)}:
                raise ValueError("Invalid Lean receipt for " + phase)
            if phase == "audit" and (
                formal.audit(log) != saved["axioms"] or log.strip() != saved["readback"]
            ):
                raise ValueError("Changed axiom audit")
            if phase == "replay" and "replaying Candidate" not in log:
                raise ValueError("Missing replay")
            if phase == "independent" and not re.search(
                r"checked [1-9][0-9]* declarations", log
            ):
                raise ValueError("Missing independent check")
        if selected:
            eq = packets["equivalence"]
            data = inputs(folder, "equivalence", eq.get("prompt_hash"))
            final_ticket = formal_chain(folder, status, packets, selected, step)
            if (
                eq["role"] != "equivalence"
                or final_ticket >= eq["ticket"]
                or saved.get("semantic_review") != "internal pass"
                or eq["output"]["decision"] != "pass"
                or status["evidence"].get("equivalence") != eq["output_hash"]
                or data.get("target") != selected["target"]
                or data.get("claim") != selected["draft"]["claim"]
                or data.get("proposition") != prop
                or data.get("readback") != saved["readback"]
            ):
                raise ValueError("Unbound semantic review")
        return dict(
            state="saved checks only",
            step=step,
            theorem="HarnessResult",
            proposition=prop,
            receipt=saved,
        ), source
    raise ValueError("Missing matching formal receipt")


def manuscript(selected, verification):
    target = selected["target"]
    draft = selected["draft"]
    sections = [
        ("Question", target["statement"]),
        ("Source", target["primary"]),
        ("Claim", draft["claim"]),
        ("Proof", draft["proof"]),
        ("Scope", draft["boundary"]),
        ("Dependencies", selected["dependency_audit"]),
        ("Credit", selected["credit"]),
        ("Verification", verification["state"]),
    ]
    if "receipt" in verification:
        receipt = verification["receipt"]
        sections.append(
            (
                "Saved Lean checks",
                f"HarnessResult · {receipt['version']} · axioms {encode(receipt['axioms'])}\n\nReplay and independent kernel check passed. Statement comparison was internal.\n\nSource SHA-256 `{receipt['source_sha256']}`",
            )
        )
    if selected["legacy_unhashed_prompts"]:
        sections.append(
            ("Historical limitation", "Some review prompts lack saved hashes.")
        )
    return (
        "# Unpublished candidate for human review\n\nCorrectness and novelty require independent assessment.\n\n"
        + target["identity"]
        + "\n\n"
        + "".join(f"## {name}\n\n{value}\n\n" for name, value in sections)
        + f"Draft SHA-256 `{selected['draft_sha256']}`\n"
    )


def export(folder, destination, files):
    dest = destination.resolve()
    if (
        destination.is_symlink()
        or dest.exists()
        or dest.is_relative_to(folder.parent.resolve())
    ):
        raise ValueError("Choose a new export directory outside live/")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        stage = Path(temp) / "bundle"
        stage.mkdir(mode=0o700)
        hashes = {}
        for key, value in sorted(files.items()):
            path = stage / key
            path.parent.mkdir(exist_ok=True)
            write(path, value)
            hashes[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        write(stage / "manifest.json", hashes)
        if dest.exists():
            raise FileExistsError(dest)
        os.rename(stage, dest)
