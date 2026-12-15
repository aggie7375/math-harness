"""Reported results and human feedback. A generated draft is never a verification label."""

import json
from collections import defaultdict
from statistics import mean

from math_harness import costs, targets
from math_harness.profiles import band
from math_harness.runtime import encode, lock, stamp


def record(store, job, verdict, evidence, difficulty=None, credit=None, issue=None):
    """Tie a reviewed result to a specific completed investigation and its evidence."""
    from math_harness import integrity

    if issue is not None and (
        verdict != "unsuccessful"
        or issue not in ("correctness", "novelty", "scope", "other")
    ):
        raise ValueError("Supply an issue only for an unsuccessful review")
    home = store.path.parent
    folder = home / job
    if (
        verdict not in ("verified", "unsuccessful")
        or not evidence
        or not evidence.strip()
    ):
        raise ValueError("Supply a verdict and a reference to the independent review")
    if difficulty is not None and not 0 <= difficulty <= 100:
        raise ValueError("Use a difficulty rating from 0 to 100")
    with lock(folder / ".lock"), store.db() as db:
        row = db.execute(
            "SELECT status,notes FROM results WHERE job=?", (job,)
        ).fetchone()
        if not row or (folder / "pause.json").exists():
            raise ValueError("Choose a completed investigation")
        notes = json.loads(row["notes"])
        if not notes.get("assessment") or not notes["branches"]:
            raise ValueError("Choose a completed profiled proof search")
        try:
            archive = integrity.Archive(folder)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
        ) as exc:
            raise ValueError("Review evidence changed") from exc
        if archive.synthetic or not archive.binding:
            raise ValueError(
                "Require a complete non-simulated evidence record with hashed prompts"
            )
        if verdict == "verified" and row["status"] != "human_review":
            raise ValueError(
                "Only completed handoffs can receive independent verification credit"
            )
        if credit and (verdict != "verified" or credit not in archive.strategies):
            raise ValueError("Credit an attempted strategy on a verified result")
        entry = dict(
            verdict=verdict,
            evidence=evidence,
            difficulty=difficulty,
            credit=credit,
            fingerprint=notes["fingerprint"],
            binding=archive.binding,
            issue=issue,
            utc=stamp(),
        )
        if not archive.review((row["status"], row["notes"], encode(entry))):
            raise ValueError("Review evidence changed")
        previous = db.execute(
            "SELECT review FROM feedback WHERE job=?", (job,)
        ).fetchone()
        if previous:
            db.execute(
                "INSERT INTO review_history VALUES(?,?)", (job, previous["review"])
            )
        db.execute("INSERT OR REPLACE INTO feedback VALUES(?,?)", (job, encode(entry)))
    return entry


def samples(store, *, reviewed_only=False):
    from math_harness import integrity

    with store.db() as db:
        rows = db.execute("""SELECT job,subject,status,notes,review FROM results
            LEFT JOIN feedback USING(job) ORDER BY results.rowid DESC""").fetchall()
    for row in rows:
        if reviewed_only and not row["review"]:
            continue
        n = json.loads(row["notes"])
        if not n.get("assessment") or not n["branches"]:
            continue
        review, selected = {}, None
        folder = store.path.parent / row["job"]
        try:
            if row["review"]:
                archive = integrity.Archive(folder)
                if archive.synthetic:
                    continue
                review = archive.review((row["status"], row["notes"], row["review"]))
                if review.get("verdict") == "verified":
                    selected = archive.selected
            elif integrity.simulated_folder(folder):
                continue
        except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError):
            continue
        yield dict(
            job=row["job"],
            area=row["subject"],
            status=row["status"],
            target=n["assessment"]["identity"],
            assessment=n["assessment"],
            profile=n["profile"],
            strategies=sorted(
                {v["strategy"] for v in n["branches"].values() if v["steps"]}
            ),
            feedback=review,
            selected=selected,
        )


def offset(errors):
    return max(-10, min(10, round(mean(errors)))) if len(errors) >= 3 else 0


def calibration(store, area):
    """Freeze an area-specific estimate before scouting. Count distinct reviewed targets."""
    errors = []
    families = defaultdict(list)
    grouped = defaultdict(list)
    for row in samples(store, reviewed_only=True):
        if row["feedback"]:
            grouped[targets.identity(row["target"])].append(row)
    for items in grouped.values():
        if len(items) != 1 or items[0]["area"] != area:
            continue
        row = items[0]
        f = row["feedback"]
        a = row["assessment"]
        if f["difficulty"] is not None:
            errors.append(f["difficulty"] - a["raw"])
        families[a["family"]].append(f["verdict"] == "verified")
    return dict(
        offset=offset(errors),
        ratings=len(errors),
        families={
            family: dict(
                reviewed=len(values),
                bonus=round(5 * (sum(values) + 1) / (len(values) + 2), 2) - 2.5,
            )
            for family, values in families.items()
            if len(values) >= 3
        },
    )


def statistics(store, ledger):
    by_job = defaultdict(list)
    for item in ledger:
        by_job[item["job"]].append(item)
    rows = list(samples(store))

    def group(items):
        complete = []
        for item in items:
            price = costs.summary(by_job[item["job"]])
            if price["launches"] and price["total_usd"] is not None:
                complete.append(price["total_usd"])
        labels = [r["feedback"]["verdict"] for r in items if r["feedback"]]
        won = labels.count("verified")
        return dict(
            searches=len(items),
            reviewed=len(labels),
            verified=won,
            success_rate=won / len(labels) if labels else None,
            complete_costs=len(complete),
            verified_per_usd=round(won / sum(complete), 6)
            if sum(complete) and len(complete) == len(items)
            else None,
            mean_usd=round(mean(complete), 9) if complete else None,
        )

    def split(key):
        d = defaultdict(list)
        for r in rows:
            d[key(r)].append(r)
        return {k: group(v) for k, v in d.items()}

    rated = [
        (r["assessment"]["score"], r["feedback"]["difficulty"])
        for r in rows
        if r["feedback"].get("difficulty") is not None
    ]
    strategies = {}
    for r in rows:
        key = r["assessment"]["family"]
        for name in r["strategies"]:
            v = strategies.setdefault(key, {}).setdefault(
                name, dict(attempted=0, reviewed=0, credited=0)
            )
            v["attempted"] += 1
            f = r["feedback"]
            if f and (f["verdict"] == "unsuccessful" or f.get("credit")):
                v["reviewed"] += 1
                v["credited"] += int(f.get("credit") == name)
    for family in strategies.values():
        for v in family.values():
            v["credit_rate"] = v["credited"] / v["reviewed"] if v["reviewed"] else None
    return dict(
        total=group(rows),
        by_field=split(lambda r: r["area"]),
        by_profile=split(lambda r: r["profile"]),
        by_difficulty=split(lambda r: r["assessment"]["band"]),
        by_verdict=split(lambda r: r["feedback"].get("verdict", "unreviewed")),
        by_status=split(lambda r: r["status"]),
        strategy_by_family=strategies,
        prediction=dict(
            rated=len(rated),
            mean_absolute_error=mean(abs(a - b) for a, b in rated) if rated else None,
            band_accuracy=mean(band(a) == band(b) for a, b in rated) if rated else None,
        ),
    )
