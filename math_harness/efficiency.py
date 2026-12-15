"""Job-local diagnostics and optional, separately metered parent activity."""

import json
from collections import Counter, defaultdict
from decimal import Decimal

from math_harness import costs
from math_harness.runtime import digest


def subtotal(rows, complete=True):
    known = sum(Decimal(str(row["known_usd"])) for row in rows)
    complete = complete and all(row["total_usd"] is not None for row in rows)
    return dict(known_usd=float(known), total_usd=float(known) if complete else None)


def parent_costs(path, job, harness):
    data = json.loads(path.read_text())
    if (
        not isinstance(data, dict)
        or data.get("job") != job
        or type(data.get("complete")) is not bool
        or not isinstance(data.get("sessions"), list)
        or not data["sessions"]
    ):
        raise ValueError(
            "Expected parent-only sessions for this job and a completeness flag"
        )
    groups = defaultdict(list)
    ids = set()
    reasons = Counter()
    for session in data["sessions"]:
        sid = session["id"]
        phase = session["phase"]
        model = session["model"]
        if not isinstance(sid, str) or not sid.strip() or sid.strip() in ids:
            raise ValueError("Missing or repeated parent session ID")
        ids.add(sid.strip())
        if phase not in (
            "research",
            "reporting",
            "lean",
            "publication",
        ) or not isinstance(model, str):
            raise ValueError("Invalid parent phase or model")
        usage = {
            key: session.get(key)
            for key in (
                "input_tokens",
                "cached_input_tokens",
                "output_tokens",
                "web_search_calls",
                "reasoning_output_tokens",
            )
        }
        usage["cache_write_input_tokens"] = session.get("cache_write_input_tokens", 0)
        if any(
            v is not None and (not costs.valid(v) or v > 2**63 - 1)
            for v in usage.values()
        ):
            raise ValueError("Invalid parent counter")
        cached = (usage["cached_input_tokens"] or 0) + (
            usage["cache_write_input_tokens"] or 0
        )
        reasoning = usage["reasoning_output_tokens"] or 0
        if (usage["input_tokens"] is not None and cached > usage["input_tokens"]) or (
            usage["output_tokens"] is not None and reasoning > usage["output_tokens"]
        ):
            raise ValueError("Parent token subset exceeds total")
        price = costs.estimate(
            model,
            dict(
                usage,
                cache_write_ttl=session.get("cache_write_ttl"),
                partial_stream=session.get("partial_stream"),
            ),
            web=True,
        )
        reasons.update(price["incomplete"])
        groups[phase].append(dict(api_cost=price, usage=usage))
    phases = {}
    for phase, rows in groups.items():
        amount = costs.summary(rows)
        amount["sessions"] = amount.pop("launches")
        amount["incomplete_sessions"] = amount.pop("incomplete_launches")
        amount["tokens"] = {
            key: sum(row["usage"][key] for row in rows)
            if all(row["usage"][key] is not None for row in rows)
            else None
            for key in (
                "input_tokens",
                "cached_input_tokens",
                "cache_write_input_tokens",
                "output_tokens",
                "reasoning_output_tokens",
            )
        }
        phases[phase] = amount
    prior = [v for k, v in phases.items() if k != "publication"]
    return dict(
        rate_date=costs.AS_OF,
        coverage_declared_complete=data["complete"],
        missing=dict(reasons),
        phases=phases,
        before_publication=subtotal([harness, *prior], data["complete"]),
        including_publication=subtotal([harness, *phases.values()], data["complete"]),
    )


def diagnostics(rows, tree, trace, packets, *, observed=None):
    """Repeated work is a review lead. Deliberately independent checks can agree."""
    if observed is None:
        observed = costs.observed(rows)
    planning = trace.get("planning", {})
    repeats = []
    seen = {}
    by_step = {
        h["step"]: node
        for node in tree.get("nodes", {}).values()
        for h in node["history"]
    }
    groups = defaultdict(list)
    for row in rows:
        step = row["step"]
        ticket = row["id"]
        packet = packets.get(step, {})
        matched = packet.get("ticket") == ticket
        signals = {"retry": step}
        if row["role"] == "worker":
            groups[by_step.get(step, {}).get("strategy") or "unassigned"].append(row)
            if matched:
                signals["same_prompt"] = packet.get("prompt_hash")
                proof = packet["output"].get("proof", "").strip()
                if proof.lower() not in ("", "none"):
                    signals["same_proof"] = digest(proof)
        for reason, value in signals.items():
            if value and (first := seen.setdefault((reason, value), ticket)) != ticket:
                repeats.append(dict(signal=reason, first=first, repeat=ticket))
    strategies = {}
    sources = set(trace["draft_sources"])
    selected = set()
    for entry in trace["lineage"]:
        if entry["ticket"] in sources:
            selected.update(entry.get("branch_hashes", []))
    supplied = {
        e["ticket"] for e in trace["lineage"] if e.get("branch_hash") in selected
    }
    accepted = {e["ticket"] for e in trace["lineage"]}
    for name, group in groups.items():
        tickets = {row["id"] for row in group}
        strategies[name] = dict(
            cost=costs.summary(group),
            direct_sources=sorted(tickets & sources),
            supplied_to_synthesis=sorted(tickets & supplied),
            decisions=dict(
                Counter(
                    packets[r["step"]]["output"]["decision"]
                    for r in group
                    if r["id"] in accepted
                )
            ),
        )
    return dict(
        strategies=strategies,
        repeat_signals=repeats,
        reduction_overlaps=planning.get("overlaps", []),
        matching_web_actions=observed["matching_actions"],
        observed_queries=observed["observed_queries"],
        repeated_queries=observed["repeated_queries"],
    )


def parent_report(parent):
    lines = [
        "",
        "## Parent activity",
        "",
        "API-equivalent USD from supplied parent counters. Combined amounts include this job once. A missing total leaves only the known subtotal.",
        "",
        "| Scope | Known USD | Total USD |",
        "|---|---:|---:|",
    ]
    amounts = [
        *sorted(parent["phases"].items()),
        ("Combined before publication", parent["before_publication"]),
        ("Combined including publication", parent["including_publication"]),
    ]
    for name, amount in amounts:
        total = amount["total_usd"]
        lines.append(
            f"| {name} | {amount['known_usd']} | {total if total is not None else 'unknown'} |"
        )
    return "\n".join(lines) + "\n"
