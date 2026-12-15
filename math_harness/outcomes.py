"""Reported results and human feedback. A generated draft is never a verification label."""

import json
from collections import defaultdict
from statistics import mean

from math_harness import costs
from math_harness.profiles import band
from math_harness.runtime import digest, encode, lock, stamp


def record(store, job, verdict, evidence, difficulty=None, credit=None):
    """Tie a reviewed result to a specific completed investigation and its evidence."""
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
        status = json.loads((folder / "status.json").read_text())
        if (
            status["status"] != row["status"]
            or digest(encode(status["evidence"])) != notes["fingerprint"]
        ):
            raise ValueError("Review evidence changed")
        for step, expected in status["evidence"].items():
            if (
                not step.isascii()
                or not step.replace("_", "").replace("-", "").isalnum()
            ):
                raise ValueError("Invalid evidence reference")
            packet = json.loads((folder / (step + ".json")).read_text())
            if digest(encode(packet["output"])) != expected:
                raise ValueError("Review evidence changed")
        if verdict == "verified" and row["status"] != "human_review":
            raise ValueError(
                "Only completed handoffs can receive independent verification credit"
            )
        if credit and (
            verdict != "verified"
            or credit not in {b["strategy"] for b in notes["branches"].values()}
        ):
            raise ValueError("Credit an attempted strategy on a verified result")
        entry = dict(
            verdict=verdict,
            evidence=evidence,
            difficulty=difficulty,
            credit=credit,
            fingerprint=notes["fingerprint"],
            utc=stamp(),
        )
        db.execute("INSERT OR REPLACE INTO feedback VALUES(?,?)", (job, encode(entry)))
    return entry


def samples(store):
    with store.db() as db:
        rows = db.execute("""SELECT job,subject,status,notes,review FROM results
            LEFT JOIN feedback USING(job) ORDER BY results.rowid DESC""").fetchall()
    for row in rows:
        n = json.loads(row["notes"])
        if not n.get("assessment") or not n["branches"]:
            continue
        review = json.loads(row["review"] or "{}")
        if review.get("fingerprint") != n.get("fingerprint"):
            review = {}
        yield dict(
            job=row["job"],
            area=row["subject"],
            status=row["status"],
            target=n["assessment"]["identity"],
            assessment=n["assessment"],
            profile=n["profile"],
            strategies=sorted({v["strategy"] for v in n["branches"].values()}),
            feedback=review,
        )


def offset(errors):
    return max(-10, min(10, round(mean(errors)))) if len(errors) >= 3 else 0


def calibration(store, area):
    """Freeze an area-specific estimate before scouting. Count distinct reviewed targets."""
    seen = set()
    errors = []
    families = defaultdict(list)
    for row in samples(store):
        f = row["feedback"]
        target = "".join(row["target"].casefold().split())
        if not f or row["area"] != area or target in seen:
            continue
        seen.add(target)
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
