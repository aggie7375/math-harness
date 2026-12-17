"""Reported results and human feedback. A generated draft is never a verification label."""

import json
from collections import defaultdict
from statistics import mean

from math_harness import costs, targets
from math_harness.profiles import band
from math_harness.runtime import encode, lock, stamp


def record(store, job, verdict, evidence, difficulty=None, credit=None, issue=None):
    from math_harness.config import valid_name

    folder = store.path.parent / valid_name(job)
    with lock(folder / ".lock"), store.db() as db:
        entry = prepare(db, folder, verdict, evidence, difficulty, credit, issue)
        save(db, job, entry)
    return entry


def prepare(db, folder, verdict, evidence, difficulty=None, credit=None, issue=None):
    """Tie a reviewed result to a specific completed investigation and its evidence."""
    job = folder.name
    from math_harness import integrity

    if credit is not None and (not isinstance(credit, str) or not credit.strip()):
        raise ValueError("Invalid strategy credit")
    if issue is not None and (
        verdict != "unsuccessful"
        or issue not in ("correctness", "novelty", "scope", "other")
    ):
        raise ValueError("Supply an issue only for an unsuccessful review")
    if (
        verdict not in ("verified", "unsuccessful")
        or not isinstance(evidence, str)
        or not evidence.strip()
    ):
        raise ValueError("Supply a verdict and a reference to the independent review")
    if difficulty is not None and (
        type(difficulty) is not int or not 0 <= difficulty <= 100
    ):
        raise ValueError("Use a difficulty rating from 0 to 100")
    row = db.execute("SELECT status,notes FROM results WHERE job=?", (job,)).fetchone()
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
    if not archive.admission((row["status"], row["notes"], encode(entry))).review:
        raise ValueError("Review evidence changed")
    return entry


def save(db, job, entry):
    previous = db.execute("SELECT review FROM feedback WHERE job=?", (job,)).fetchone()
    if previous:
        db.execute("INSERT INTO review_history VALUES(?,?)", (job, previous["review"]))
    db.execute("INSERT OR REPLACE INTO feedback VALUES(?,?)", (job, encode(entry)))


def ingest(store, items):
    """Commit a batch of externally reviewed outcomes only if every binding matches."""
    from contextlib import ExitStack

    from math_harness.config import valid_name

    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError("Supply 1..100 independent reviews")
    indexed = {}
    required = {"job", "binding", "verdict", "evidence"}
    for item in items:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("job"), str)
            or not required <= item.keys()
            or item.keys() - required - {"difficulty", "credit", "issue"}
        ):
            raise ValueError("Invalid review fields")
        name = valid_name(item["job"])
        folder = store.path.parent / name
        if name in indexed or folder.is_symlink() or not folder.is_dir():
            raise ValueError("Duplicate or unknown job")
        indexed[name] = item
    with ExitStack() as stack:
        for name in sorted(indexed):
            stack.enter_context(lock(store.path.parent / name / ".lock"))
        db = stack.enter_context(store.db())
        db.execute("BEGIN IMMEDIATE")
        count = 0
        for name, item in indexed.items():
            entry = prepare(
                db,
                store.path.parent / name,
                **{k: v for k, v in item.items() if k not in ("job", "binding")},
            )
            if entry["binding"] != item["binding"]:
                raise ValueError("Stale or incorrect review binding")
            row = db.execute(
                "SELECT review FROM feedback WHERE job=?", (name,)
            ).fetchone()
            if row:
                old = json.loads(row["review"])
                if any(old.get(k) != v for k, v in entry.items() if k != "utc"):
                    raise ValueError(
                        "Conflicting feedback. Use --record for a deliberate revision"
                    )
                continue
            save(db, name, entry)
            count += 1
    return dict(imported=count, unchanged=len(items) - count)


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
            archive = integrity.Archive(folder)
            if archive.synthetic:
                continue
            if row["review"]:
                admission = archive.admission(
                    (row["status"], row["notes"], row["review"])
                )
                review, selected = admission.review, admission.verified
        except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError):
            continue
        yield dict(
            job=row["job"],
            area=row["subject"],
            status=row["status"],
            target=n["assessment"]["identity"],
            assessment=n["assessment"],
            profile=n["profile"],
            strategies=sorted(archive.strategies),
            deductions=len(archive.analysis[3]["lineage"]),
            price=archive.price,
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


def attributable(verdict, credit):
    return verdict == "unsuccessful" or bool(credit)


def statistics(store, ledger, *, prices=None):
    if prices is None:
        prices = costs.group(ledger, lambda r: r["job"])
    rows = list(samples(store))

    def group(items):
        complete = []
        for item in items:
            price = prices.get(item["job"])
            if not price or price != item["price"]:
                continue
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
            if f and attributable(f["verdict"], f.get("credit")):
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
