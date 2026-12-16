"""Canonical statement IDs and backward-compatible reservation lookup."""

import json
import re

from math_harness.sources import identity as identity


def freeze(target):
    """Keep the exact mathematical statement separate from ranking metadata."""
    return {k: target[k] for k in ("identity", "statement", "primary")}


def candidate_lead(target, selection):
    """Only the candidate being screened, even before automatic selection commits."""
    rationale = next(
        (
            row["rationale"]
            for row in (selection or {}).get("ranking", [])
            if row["identity"] == target["identity"]
        ),
        "",
    )
    return dict(attack=target["attack"], rationale=rationale, impact=target["impact"])


def ledger_path(run, key):
    from math_harness.runtime import digest

    suffix = ".simulation.json" if run.provider else ".json"
    return run.cfg.home / (digest(key) + suffix)


def live_reservation(home, item):
    """Old provider ledgers used the same filenames as research."""
    from math_harness.integrity import simulated_folder

    job = item.get("job", "")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", job):
        return True
    return not simulated_folder(home / job)


def reservations(run, key):
    """Read under the canonical lock. Older explicit runs hashed the raw spelling."""
    from math_harness.runtime import digest

    home = run.cfg.home
    canonical = ledger_path(run, key)
    if run.provider:
        if canonical.exists():
            yield json.loads(canonical.read_text())
        return
    if canonical.exists():
        current = json.loads(canonical.read_text())
        if live_reservation(home, current):
            yield current
    if not re.match(r"^\d{4}\.\d{4,5}(?:#|$)", key):
        return
    for path in home.glob("*.json"):
        if path == canonical or not re.fullmatch("[a-f0-9]{64}", path.stem):
            continue
        entry = json.loads(path.read_text())
        original = entry.get("target", {}).get("identity", "")
        if (
            identity(original) == key
            and live_reservation(home, entry)
            and digest("".join(original.casefold().split())) == path.stem
        ):
            yield entry
