"""Deterministic measurements on labeled challenges and reviewed investigations."""

import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean

from math_harness import matching, outcomes, profiles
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
        spec = matching.scoped(
            matching.plan(c["topic"]), c.get("statement", c["topic"])
        )
        hit = matching.classify(
            matching.hit(c["title"], url, c.get("text", ""), ""), spec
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


def strategy_test(rows, a, b):
    """Leave one target out. Predict which of two attempted methods gets credit."""
    comparable = [r for r in rows if r["verdict"] == "unsuccessful" or r["credit"]]
    credits = Counter(r["credit"] for r in comparable)
    scores = Counter()
    for r in comparable:
        # Select only on training credits. Abstain on ties and sparse folds.
        left = credits[a] - int(r["credit"] == a)
        right = credits[b] - int(r["credit"] == b)
        if left == right or max(left, right) < 2:
            continue
        first, other = (a, b) if left > right else (b, a)
        scores["tested"] += 1
        scores["first"] += int(first == r["credit"])
        scores["other"] += int(other == r["credit"])
    return dict(
        methods=[a, b],
        paired=len(rows),
        attributable=len(comparable),
        tested=scores["tested"],
        abstained=len(comparable) - scores["tested"],
        first_credits=scores["first"],
        other_credits=scores["other"],
        first_rate=ratio(scores["first"], scores["tested"]),
        other_rate=ratio(scores["other"], scores["tested"]),
    )


def budget_test(rows):
    """Estimate exposure above an observed worker threshold, never assume savings."""
    wins = [r["search_launches"] for r in rows if r["verdict"] == "verified"]
    tested = at_risk = excess = overruns = 0
    for r in rows:
        n = r["search_launches"]
        train = wins.copy()
        if r["verdict"] == "verified":
            train.remove(n)
        if len(train) < 3:
            continue
        tested += 1
        limit = max(train)
        if n > limit:
            if r["verdict"] == "verified":
                at_risk += 1
            else:
                overruns += 1
                excess += n - limit
    return dict(
        reviewed=len(rows),
        verified=len(wins),
        tested=tested,
        worker_threshold=max(wins) if len(wins) >= 3 else None,
        verified_above_threshold=at_risk,
        unsuccessful_above_threshold=overruns,
        excess_worker_launches=excess,
    )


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
            and cal["leave_one_out"]["band_accuracy"] >= cal["raw"]["band_accuracy"]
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
        cal["families"] = {}
        for family, subset in groups(items, lambda r: r["family"]).items():
            rated = [r for r in subset if r["difficulty"] is not None]
            if len(rated) < 4:
                continue
            local = calibration(rated)
            # Use identical test targets and exclude each from both training sets.
            area_errors = []
            bands = 0
            for r in rated:
                offset = outcomes.offset(
                    [
                        x["difficulty"] - x["raw"]
                        for x in items
                        if x is not r and x["difficulty"] is not None
                    ]
                )
                predicted = min(100, max(0, r["raw"] + offset))
                area_errors.append(abs(predicted - r["difficulty"]))
                bands += int(profiles.band(predicted) == profiles.band(r["difficulty"]))
            area_mae = ratio(sum(area_errors), len(rated))
            local.update(
                area_held_out_mae=area_mae, area_band_accuracy=ratio(bands, len(rated))
            )
            cal["families"][family] = local
            test = local["leave_one_out"]
            if (
                local["offset"] != cal["offset"]
                and test["mae"] < min(area_mae, local["raw"]["mae"])
                and test["band_accuracy"]
                >= max(local["area_band_accuracy"], local["raw"]["band_accuracy"])
            ):
                suggestions.append(
                    dict(
                        action="validate_family_offset",
                        area=area,
                        family=family,
                        offset=local["offset"],
                        rated=len(rated),
                        held_out_mae=test["mae"],
                        area_mae=area_mae,
                    )
                )
    strategies = []
    held_out = []
    budgets = []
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
                outcomes.attributable(r["verdict"], r["credit"]) for r in attempted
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
            test = strategy_test(paired, a, b)
            held_out.append(dict(**scope, **test))
            credits = Counter(r["credit"] for r in paired)
            if (
                max(credits[a], credits[b]) >= 3
                and abs(credits[a] - credits[b]) >= 2
                and test["tested"] >= 3
                and test["first_credits"] > test["other_credits"]
            ):
                suggestions.append(
                    dict(
                        **scope,
                        action="test_strategy_order",
                        first=a if credits[a] > credits[b] else b,
                        paired=len(paired),
                        credits={a: credits[a], b: credits[b]},
                    )
                )
        # Compare only searches with common producer settings and observed band.
        eligible = [
            r
            for r in items
            if r.get("request_match")
            and r.get("search_launches")
            and r.get("score") is not None
            and r.get("total_usd") is not None
            and r.get("budget_scope")
        ]
        for (settings, band), group in groups(
            eligible, lambda r: (r["budget_scope"], profiles.band(r["score"]))
        ).items():
            stats = budget_test(group)
            detail = dict(**scope, settings=settings, band=band, **stats)
            budgets.append(detail)
            if (
                stats["tested"] == len(group)
                and not stats["verified_above_threshold"]
                and stats["unsuccessful_above_threshold"] >= 2
            ):
                suggestions.append(dict(action="test_worker_checkpoint", **detail))
    return dict(
        strategy_holdouts=held_out,
        budget_holdouts=budgets,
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
            if key not in prior:
                continue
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

    def pair(field):
        left = groups([r for r in old_rows if r.get(field)], lambda r: r[field])
        # A cumulative snapshot may contain both the original and the fresh run.
        right = groups(
            [r for r in new_rows if r.get(field) and r["archive"] not in replays],
            lambda r: r[field],
        )
        pairs = []
        excluded = Counter()
        for key in sorted(left.keys() & right.keys()):
            if len(left[key]) != 1 or len(right[key]) != 1:
                excluded["ambiguous"] += 1
                continue
            a, b = left[key][0], right[key][0]
            if not a["revision"] or not b["revision"] or a["revision"] == b["revision"]:
                excluded["same_or_unknown_revision"] += 1
                continue
            pairs.append((a, b))
        return pairs, dict(excluded)

    pairs, excluded = pair("match")
    requests, request_excluded = pair("request_match")

    def summary(items, end_to_end=False):
        verdicts = [
            (
                dict(success=int(a["verdict"] == "verified")),
                dict(success=int(b["verdict"] == "verified")),
            )
            for a, b in items
            if a["verdict"] and b["verdict"]
        ]
        reviewed_pairs = [
            (a, b)
            for a, b in items
            if a["verdict"]
            and b["verdict"]
            and a["total_usd"] is not None
            and b["total_usd"] is not None
        ]

        def efficiency(side):
            rows = [p[side] for p in reviewed_pairs]
            cost = round(sum(r["total_usd"] for r in rows), 9)
            wins = sum(r["verdict"] == "verified" for r in rows)
            return dict(
                verified=wins,
                usd=cost if rows else None,
                usd_per_verified=ratio(cost, wins),
            )

        return dict(
            matched_costs=dict(
                pairs=len(reviewed_pairs), baseline=efficiency(0), current=efficiency(1)
            ),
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
                    *(
                        (
                            "searched",
                            "discovery_launches",
                            "search_launches",
                            "discovery_usd",
                            "post_clearance_usd",
                        )
                        if end_to_end
                        else ()
                    ),
                )
            },
            reviewed_success=changes(verdicts, "success"),
        )

    def by_revision(values):
        return groups(values, lambda p: (p[0]["revision"], p[1]["revision"])).values()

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
        by_revision=[summary(p) for p in by_revision(pairs)],
        end_to_end=dict(
            matched=len(requests),
            excluded_shared_keys=request_excluded,
            unmatched_baseline=len(old_rows) - len(requests),
            unmatched_current=len(new_rows) - len(requests),
            by_revision=[summary(p, True) for p in by_revision(requests)],
        ),
    )
