"""Deterministic measurements on labeled challenges and reviewed investigations."""

import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean

from math_harness import novelty, outcomes, profiles
from math_harness.runtime import digest, encode

ROOT = Path(__file__).resolve().parents[1]


def ratio(n, d):
    return round(n / d, 6) if d else None


def groups(items, key):
    result = defaultdict(list)
    for item in items:
        result[key(item)].append(item)
    return result


def confusion(rows):
    c = Counter(r["result"] for r in rows)
    tp, tn, fp, fn = (c[k] for k in ("tp", "tn", "fp", "fn"))
    return dict(
        cases=len(rows),
        tp=tp,
        tn=tn,
        fp=fp,
        fn=fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        specificity=ratio(tn, tn + fp),
        accuracy=ratio(tp + tn, len(rows)),
    )


def challenge(path=None):
    if path:
        cases = json.loads(path.read_text(encoding="utf8"))
    else:
        cases = []
        for name in ("novelty.json", "novelty-stress.json", "novelty-assertions.json"):
            cases.extend(
                json.loads((ROOT / "benchmarks" / name).read_text(encoding="utf8"))
            )
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a nonempty novelty case list")
    results = []
    ids = set()
    inputs = set()
    for c in cases:
        if (
            not isinstance(c, dict)
            or type(c.get("flag")) is not bool
            or any(
                not isinstance(c.get(k), str) or not c[k].strip()
                for k in ("id", "group", "topic", "title")
            )
            or any(
                not isinstance(c.get(k, ""), str) for k in ("statement", "text", "url")
            )
            or c.keys()
            - {"id", "group", "topic", "title", "flag", "statement", "text", "url"}
        ):
            raise ValueError("Invalid novelty benchmark case")
        url = c.get("url", "https://example.org/fixture")
        key = (c["topic"], c.get("statement", ""), c["title"], c.get("text", ""), url)
        if c["id"] in ids or key in inputs:
            raise ValueError("Duplicate novelty benchmark case")
        ids.add(c["id"])
        inputs.add(key)
        spec = novelty.scoped(novelty.plan(c["topic"]), c.get("statement", c["topic"]))
        hit = novelty.classify(
            novelty.hit(c["title"], url, c.get("text", ""), ""), spec
        )
        result = ("t" if hit["flagged"] == c["flag"] else "f") + (
            "p" if hit["flagged"] else "n"
        )
        results.append(
            dict(id=c["id"], group=c["group"], result=result, hint=hit["scope_hint"])
        )
    return dict(
        suite_sha256=digest(encode(cases)),
        overall=confusion(results),
        by_group={
            k: confusion(v) for k, v in groups(results, lambda x: x["group"]).items()
        },
        cases=results,
    )


def calibration(rows):
    rated = [r for r in rows if r["difficulty"] is not None]
    errors = [r["difficulty"] - r["raw"] for r in rated]

    def metrics(predictions):
        pairs = list(zip(predictions, (r["difficulty"] for r in rated), strict=True))
        return dict(
            mae=ratio(sum(abs(a - b) for a, b in pairs), len(pairs)),
            bias=ratio(sum(a - b for a, b in pairs), len(pairs)),
            band_accuracy=ratio(
                sum(profiles.band(a) == profiles.band(b) for a, b in pairs), len(pairs)
            ),
        )

    # Every diagnostic prediction excludes its own target's rating.
    held = [
        min(100, max(0, r["raw"] + outcomes.offset(errors[:i] + errors[i + 1 :])))
        for i, r in enumerate(rated)
    ]
    return dict(
        rated=len(rated),
        raw=metrics(r["raw"] for r in rated),
        recorded=metrics(r["score"] for r in rated),
        leave_one_out=metrics(held),
        offset=outcomes.offset(errors),
    )


def activity(rows):
    """Descriptive utilization, including unreviewed and unsuccessful attempts."""
    totals = {}
    for r in rows:
        for name, stats in r["strategies"].items():
            item = totals.setdefault(
                name,
                dict(jobs=0, launches=0, candidates=0, direct=0, synthesis=0, usd=0),
            )
            item["jobs"] += 1
            for key in ("launches", "candidates", "direct", "synthesis"):
                item[key] += stats[key]
            item["usd"] = (
                None
                if None in (item["usd"], stats["usd"])
                else round(item["usd"] + stats["usd"], 9)
            )
    return totals


def reviewed(rows):
    """One unambiguous reviewed observation per mathematical target."""
    labeled = [r for r in rows if r["verdict"]]
    unique = [
        v[0] for v in groups(labeled, lambda r: r["identity"]).values() if len(v) == 1
    ]
    suggestions = []
    areas = {}
    for area, items in groups(unique, lambda r: r["area"]).items():
        cal = areas[area] = calibration(items)
        if (
            cal["rated"] >= 4
            and cal["offset"]
            and cal["leave_one_out"]["mae"] < cal["raw"]["mae"]
        ):
            suggestions.append(
                dict(
                    action="validate_difficulty_offset",
                    area=area,
                    offset=cal["offset"],
                    rated=cal["rated"],
                    held_out_mae=cal["leave_one_out"]["mae"],
                    raw_mae=cal["raw"]["mae"],
                )
            )
    strategies = []
    for (area, family, profile), items in groups(
        unique, lambda r: (r["area"], r["family"], r["profile"])
    ).items():
        scope = dict(area=area, family=family, profile=profile)
        names = sorted(
            {name for r in items for name in r["strategies"] if name != "unassigned"}
        )
        for name in names:
            attempted = [r for r in items if name in r["strategies"]]
            prices = [r["strategies"][name]["usd"] for r in attempted]
            wins = sum(r["verdict"] == "verified" for r in attempted)
            credited = sum(r["credit"] == name for r in attempted)
            measurable = sum(
                r["verdict"] == "unsuccessful" or bool(r["credit"]) for r in attempted
            )
            strategies.append(
                dict(
                    **scope,
                    strategy=name,
                    reviewed=len(attempted),
                    verified_jobs=wins,
                    credited=credited,
                    attributable=measurable,
                    credit_rate=ratio(credited, measurable),
                    launches=sum(r["strategies"][name]["launches"] for r in attempted),
                    usd=round(sum(prices), 9) if None not in prices else None,
                )
            )
        for a, b in combinations(names, 2):
            paired = [r for r in items if a in r["strategies"] and b in r["strategies"]]
            credits = Counter(r["credit"] for r in paired)
            if max(credits[a], credits[b]) >= 3 and abs(credits[a] - credits[b]) >= 2:
                suggestions.append(
                    dict(
                        **scope,
                        action="test_strategy_order",
                        first=a if credits[a] > credits[b] else b,
                        paired=len(paired),
                        credits={a: credits[a], b: credits[b]},
                    )
                )
    return dict(
        reviews=len(labeled),
        distinct_used=len(unique),
        excluded_repeated=len(labeled) - len(unique),
        calibration=areas,
        strategies=strategies,
        recommendations=suggestions,
    )


def changes(pairs, metric):
    values = [
        (a[metric], b[metric])
        for a, b in pairs
        if a[metric] is not None and b[metric] is not None
    ]
    diffs = [float(y) - float(x) for x, y in values]
    return dict(
        pairs=len(values),
        baseline=round(mean(x for x, _ in values), 9) if values else None,
        current=round(mean(y for _, y in values), 9) if values else None,
        mean_delta=round(mean(diffs), 9) if diffs else None,
        increased=sum(x > 0 for x in diffs),
        decreased=sum(x < 0 for x in diffs),
    )


def compare(old, new):
    """Separate replay of identical artifacts from outcomes of fresh matched jobs."""
    before = old["novelty"]
    after = new["novelty"]
    novelty_delta = None
    if before["suite_sha256"] == after["suite_sha256"]:
        original = {r["id"]: r["result"] for r in before["cases"]}
        novelty_delta = [
            dict(id=r["id"], before=original[r["id"]], after=r["result"])
            for r in after["cases"]
            if original[r["id"]] != r["result"]
        ]
    old_rows = old["history"]
    new_rows = new["history"]
    replays = {r["archive"]: r["replay"] for r in old_rows}
    common = [r for r in new_rows if r["archive"] in replays]
    replay_changes = {}
    for row in common:
        prior = replays[row["archive"]]
        changed = []
        for key, value in row["replay"].items():
            old_value = prior.get(key)
            if key == "selection" and old_value and value:
                # New diagnostic fields alone do not change an archived decision.
                value = {k: value.get(k) for k in old_value}
            if old_value != value:
                changed.append(key)
        if changed:
            replay_changes[row["job"]] = changed

    def suite_changes(key):
        before, after = old.get(key), new.get(key)
        if not before or not after or before["suite_sha256"] != after["suite_sha256"]:
            return None
        prior = {r["id"]: r for r in before["cases"]}
        return [r["id"] for r in after["cases"] if prior.get(r["id"]) != r]

    def index(rows):
        return groups([r for r in rows if r["match"]], lambda r: r["match"])

    left, right = index(old_rows), index(new_rows)
    pairs = []
    excluded = Counter()
    for key in sorted(left.keys() & right.keys()):
        if len(left[key]) != 1 or len(right[key]) != 1:
            excluded["ambiguous"] += 1
            continue
        a, b = left[key][0], right[key][0]
        if a["revision"] == b["revision"] or a["archive"] == b["archive"]:
            excluded["same_revision_or_archive"] += 1
            continue
        pairs.append((a, b))

    def summary(items):
        verdicts = [
            (
                dict(success=int(a["verdict"] == "verified")),
                dict(success=int(b["verdict"] == "verified")),
            )
            for a, b in items
            if a["verdict"] and b["verdict"]
        ]
        return dict(
            before=items[0][0]["revision"],
            after=items[0][1]["revision"],
            jobs=[[a["job"], b["job"]] for a, b in items],
            metrics={
                k: changes(items, k)
                for k in (
                    "launches",
                    "total_usd",
                    "seconds",
                    "attempts",
                    "candidate",
                    "formal",
                )
            },
            reviewed_success=changes(verdicts, "success"),
        )

    revisions = groups(pairs, lambda p: (p[0]["revision"], p[1]["revision"]))
    return dict(
        baseline_evaluator=old["evaluator"],
        novelty_changes=novelty_delta,
        retrieval_changes=suite_changes("retrieval"),
        domain_changes=suite_changes("domains"),
        same_archive_replays=len(common),
        replay_changes=replay_changes,
        matched=len(pairs),
        unmatched_baseline=len(old_rows) - len(pairs),
        unmatched_current=len(new_rows) - len(pairs),
        excluded_shared_keys=dict(excluded),
        by_revision=[summary(p) for p in revisions.values()],
    )
