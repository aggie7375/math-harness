"""Check saved job receipts against the independent SQLite launch ledger, read-only."""

import sqlite3
from contextlib import closing

from math_harness import costs


def receipts(folder):
    path = folder.parent / "research.sqlite"
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = [
            dict(row)
            for row in db.execute(
                """
            SELECT calls.*,api_costs.snapshot FROM calls
            LEFT JOIN api_costs ON calls.id=api_costs.ticket
            WHERE calls.job=? ORDER BY calls.id""",
                (folder.name,),
            )
        ]
    if any(row["snapshot"] is None for row in rows):
        return None
    return costs.attach(rows)


def check(folder, archived):
    try:
        saved = receipts(folder)
        if saved is None:
            return dict(state="unavailable")
        price = costs.summary(saved)
        expected = {r["id"]: r for r in saved}
        actual = {r["id"]: r for r in archived}
        keys = (
            "campaign",
            "job",
            "step",
            "role",
            "model",
            "state",
            "input",
            "cached",
            "output",
            "api_cost",
        )
        changed = [
            i
            for i in actual.keys() & expected.keys()
            if any(actual[i].get(k) != expected[i].get(k) for k in keys)
        ]
        missing = expected.keys() - actual.keys()
        extra = actual.keys() - expected.keys()
        duplicates = len(archived) - len(actual)
        return dict(
            state="mismatch"
            if changed or missing or extra or duplicates
            else "matched",
            changed=sorted(changed),
            missing=sorted(missing),
            extra=sorted(extra),
            duplicates=duplicates,
            ledger_cost=price,
        )
    except (sqlite3.Error, OSError, TypeError, KeyError, ValueError):
        return dict(state="unavailable")


def reconcile(folder, report, rows):
    report["phase_reconciled"] = report["reconciled"]
    audit = report["ledger_check"] = check(folder, rows)
    state = audit["state"]
    report["reconciled"] = (
        False
        if not report["phase_reconciled"]
        else None
        if state == "unavailable"
        else report["phase_reconciled"] and state == "matched"
    )
    if state == "mismatch":
        # Retain the independent known subtotal but withhold all-in efficiency.
        report["job_api_cost"] = dict(audit["ledger_cost"], total_usd=None)
    report["cost_complete"] = report["job_api_cost"]["total_usd"] is not None
