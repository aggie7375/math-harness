"""Standard API-equivalent USD estimates, independent of the dispatch budget."""

import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from urllib.parse import urlsplit

# https://developers.openai.com/api/docs/pricing
# Integer billionths of a dollar per token. One USD per million = 1,000 here.
AS_OF = "2026-12-12"
NANO = 1_000_000_000
SEARCH = 10_000_000  # $10 / 1,000 standard web search calls
# input, cached input, output, 30-minute cache write, 12-hour cache write
PRICES = {
    "gpt-6.3-astra": (8000, 400, 40000, 10000, 20000),
    "gpt-6.2-astra": (8000, 400, 40000, 10000, 20000),
    "gpt-6.2-sol": (2000, 100, 10000, 2500, 5000),
    "gpt-6.1-terra": (1000, 50, 5000, 1250, 2500),
    "gpt-6-luna": (100, 10, 500, 125, 250),
}


def valid(n):
    return type(n) is int and n >= 0


def adapter_usage(data):
    # Only counters and billing metadata may cross the adapter boundary.
    if not isinstance(data, dict):
        return {}
    malformed = any(
        k in data and not valid(data[k])
        for k in (
            "input_tokens",
            "cached_input_tokens",
            "cache_write_input_tokens",
            "web_search_calls",
            "output_tokens",
        )
    )
    if malformed:
        data = dict(data, partial_stream=True)
    return {
        k: v
        for k, v in data.items()
        if (valid(v) and k.endswith(("_tokens", "_calls")))
        or (k in ("model", "cache_write_ttl") and isinstance(v, str))
        or (k in ("partial_stream", "inferred_model") and type(v) is bool)
    }


def hashed(text):
    return hashlib.sha256(text.encode()).hexdigest()


def receipt(item):
    action = item.get("action")
    if not isinstance(action, dict):
        action = {}
    queries = (
        action.get("queries")
        or item.get("queries")
        or [action.get("query") or item.get("query")]
    )
    if not isinstance(queries, list):
        queries = [queries]
    hashes = sorted(
        {
            hashed(" ".join(q.casefold().split()))
            for q in queries
            if isinstance(q, str) and q.strip()
        }
    )
    results = item.get("results", action.get("results"))
    sources = action.get("sources") or item.get("sources") or results
    urls = [action.get("url"), item.get("url")]
    if isinstance(sources, list):
        urls.extend(s.get("url") if isinstance(s, dict) else s for s in sources)
    ids = set()
    for url in urls:
        if isinstance(url, str):
            try:
                p = urlsplit(url)
                if p.scheme in ("http", "https") and p.hostname:
                    ids.add(p.hostname + "/" + hashed(p.path))
            except ValueError:
                continue
    size = item.get("result_bytes")
    if not valid(size):
        size = (
            len(json.dumps(results, ensure_ascii=False, separators=(",", ":")).encode())
            if results is not None
            else None
        )
    kind = action.get("type")
    return dict(
        action=kind
        if kind in ("search", "open_page", "find_in_page", "open", "find")
        else None,
        query_hashes=hashes or None,
        sources=sorted(ids) or None,
        result_bytes=size,
    )


def telemetry(usage, web, failure):
    inp, cached = usage.get("input_tokens"), usage.get("cached_input_tokens")
    writes = usage.get("cache_write_input_tokens", 0)
    return dict(
        web_enabled=web,
        failure=failure,
        partial_stream=bool(usage.get("partial_stream")),
        counters={k: v for k, v in usage.items() if valid(v)},
        uncached_input_tokens=inp - cached - writes
        if valid(inp) and valid(cached) and valid(writes) and cached + writes <= inp
        else None,
        reasoning_output_tokens=usage.get(
            "reasoning_output_tokens", usage.get("reasoning_tokens")
        ),
        searches=usage.get("search_receipts"),
    )


def repeated_actions(rows):
    """Conservative matches only. Separate launch purposes without retaining queries."""
    first = {}
    local = {}
    repeats = []
    for row in rows:
        t = row.get("telemetry") or {}
        purpose = t.get("purpose") or {}
        name = purpose.get("purpose") if isinstance(purpose, dict) else None
        for s in t.get("searches") or []:
            action = s.get("action")
            q = tuple(s.get("query_hashes") or ())
            sources = tuple(s.get("sources") or ())
            size = s.get("result_bytes")
            if (
                not s.get("completed")
                or not action
                or not sources
                or size is None
                or (not q and action not in ("open", "open_page"))
            ):
                continue
            key = (action, q, sources, size)
            current = dict(ticket=row.get("id"), purpose=name or row.get("role"))
            launch = (current["ticket"], key)
            if key in first:
                prior = local.get(launch, first[key])
                repeats.append(
                    dict(
                        action=action,
                        first=prior,
                        repeat=current,
                        within_launch=prior["ticket"] == current["ticket"],
                    )
                )
            else:
                first[key] = current
            local[launch] = current
    return repeats


def observed(rows):
    info = [row.get("telemetry") or {} for row in rows]
    queries = [
        h
        for t in info
        for s in t.get("searches") or []
        for h in s.get("query_hashes") or []
    ]
    reasoning = [
        t["reasoning_output_tokens"]
        for t in info
        if valid(t.get("reasoning_output_tokens"))
    ]
    completed = [s for t in info for s in t.get("searches") or [] if s["completed"]]
    known_searches = sum(
        (row.get("api_cost") or {}).get("web_search_calls") or 0 for row in rows
    )
    return dict(
        actions=dict(Counter(s.get("action") or "unknown" for s in completed)),
        matching_actions=repeated_actions(rows),
        repeat_candidates=sum(bool(s.get("possible_repeat")) for s in completed),
        web_calls_with_queries=sum(bool(s["query_hashes"]) for s in completed),
        known_web_calls=known_searches,
        known_reasoning_tokens=sum(reasoning),
        unknown_reasoning_launches=len(rows) - len(reasoning),
        known_uncached_input=sum(t.get("uncached_input_tokens") or 0 for t in info),
        observed_queries=len(queries),
        repeated_queries=len(queries) - len(set(queries)),
    )


def codex_usage(stdout, success):
    """Use the latest cumulative turn counters and distinct completed search IDs."""
    totals = {}
    started, completed = set(), set()
    receipts = {}
    incomplete = not success
    turn_done = False
    model = None
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            incomplete = True
            continue
        if not isinstance(event, dict):
            incomplete = True
            continue
        kind = event.get("type")
        if kind in ("thread.started", "turn.started", "turn.completed") and isinstance(
            event.get("model"), str
        ):
            model = event["model"]
        if kind == "turn.started":
            turn_done = False
        elif kind == "turn.completed":
            turn_done = True
            data = event.get("usage")
            if isinstance(data, dict):
                totals = {k: v for k, v in data.items() if valid(v)}
                nested = data.get("output_tokens_details")
                if isinstance(nested, dict) and valid(nested.get("reasoning_tokens")):
                    totals.setdefault(
                        "reasoning_output_tokens", nested["reasoning_tokens"]
                    )
                if isinstance(data.get("model"), str):
                    model = data["model"]
                if any(
                    k in data and not valid(data[k])
                    for k in (
                        "cached_input_tokens",
                        "cache_write_input_tokens",
                        "web_search_calls",
                    )
                ):
                    incomplete = True
                if isinstance(data.get("cache_write_ttl"), str):
                    totals["cache_write_ttl"] = data["cache_write_ttl"]
            else:
                incomplete = True
        elif kind == "turn.failed":
            incomplete = True
        elif kind in ("item.started", "item.completed", "item.updated"):
            item = event.get("item")
            if not isinstance(item, dict):
                incomplete = True
                continue
            if item.get("type") not in ("web_search", "web_search_call"):
                continue
            key = item.get("call_id") or item.get("id")
            if not isinstance(key, str) or not key:
                incomplete = True
                continue
            old = receipts.setdefault(key, {})
            old.update(
                {
                    k: v
                    for k, v in receipt(item).items()
                    if v is not None or k not in old
                }
            )
            if kind == "item.completed" and item.get("status") not in (
                "failed",
                "cancelled",
                "incomplete",
            ):
                completed.add(key)
            else:
                started.add(key)
    # No raw queries, private text or result contents enter the cost ledger.
    if model:
        totals["model"] = model
    if receipts:
        totals["search_receipts"] = [
            dict(call_hash=hashed(k), completed=k in completed, **v)
            for k, v in receipts.items()
        ]
        seen = set()
        for item in totals["search_receipts"]:
            if (
                item["completed"]
                and item["query_hashes"]
                and item["sources"]
                and item["result_bytes"] is not None
            ):
                fingerprint = (
                    item["action"],
                    tuple(item["query_hashes"]),
                    tuple(item["sources"]),
                    item["result_bytes"],
                )
                item["possible_repeat"] = fingerprint in seen
                seen.add(fingerprint)
    reported = totals.get("web_search_calls")
    if reported is not None and reported < len(completed):
        incomplete = True
    totals["web_search_calls"] = max(len(completed), reported or 0)
    if incomplete or not turn_done or started - completed:
        totals["partial_stream"] = True
    return totals


def estimate(model, usage, *, web, synthetic=False, legacy=False):
    """A missing component leaves total_usd null. Known charges remain visible."""
    reasons = []
    reported = usage.get("model")
    if isinstance(reported, str) and reported:
        model = reported
    price = PRICES.get(model)
    calls = usage.get("web_search_calls", None if web else 0)
    inp = usage.get("input_tokens")
    cached = usage.get("cached_input_tokens", 0)
    out = usage.get("output_tokens")
    writes = usage.get("cache_write_input_tokens", 0)
    parts = dict(
        input=None, cached_input=None, cache_write=None, output=None, web_search=None
    )
    if synthetic:
        parts = dict.fromkeys(parts, 0)
        calls = 0
    else:
        if usage.get("partial_stream"):
            reasons.append("incomplete event stream")
        if valid(calls):
            parts["web_search"] = calls * SEARCH
        else:
            calls = None
            reasons.append("missing search count")
        if price is None:
            reasons.append("unpriced model")
        elif not (
            all(valid(i) for i in (inp, cached, writes, out))
            and inp > 0
            and out > 0
            and cached + writes <= inp
        ):
            reasons.append("missing or invalid token usage")
        else:
            parts.update(
                input=(inp - cached - writes) * price[0],
                cached_input=cached * price[1],
                output=out * price[2],
            )
            ttl = usage.get("cache_write_ttl")
            if not writes:
                parts["cache_write"] = 0
            elif ttl in ("30m", "12h"):
                parts["cache_write"] = writes * price[3 if ttl == "30m" else 4]
            else:
                reasons.append("unknown cache write duration")
    total = sum(x for x in parts.values() if x is not None)
    tokens = [v for k, v in parts.items() if k != "web_search"]
    return dict(
        basis="simulation" if synthetic else "standard_api_estimate",
        model=model,
        rate_date=AS_OF,
        inferred_model=bool(usage.get("inferred_model")),
        cache_write_input_tokens=writes if valid(writes) else None,
        cache_write_ttl=usage.get("cache_write_ttl")
        if usage.get("cache_write_ttl") in ("30m", "12h")
        else None,
        legacy=legacy,
        web_search_calls=calls,
        **{k + "_usd": None if v is None else v / NANO for k, v in parts.items()},
        token_usd=None if None in tokens else sum(tokens) / NANO,
        known_usd=total / NANO,
        total_usd=None if reasons else total / NANO,
        incomplete=reasons,
    )


def attach(rows):
    """Load the price snapshot saved at completion. Old rows have no search log."""
    for row in rows:
        row["telemetry"] = json.loads(row.pop("details", None) or "null")
        saved = row.pop("snapshot")
        if saved is not None:
            row["api_cost"] = json.loads(saved)
        else:
            row["api_cost"] = estimate(
                row["model"],
                dict(
                    input_tokens=row["input"],
                    cached_input_tokens=row["cached"],
                    output_tokens=row["output"],
                ),
                web=True,
                legacy=True,
            )
    return rows


def summary(rows):
    costs = [r["api_cost"] for r in rows]

    def add(*keys):
        # Sum decimal USD values without float accumulation or per-call cent rounding.
        return float(
            sum(
                Decimal(str(c[key]))
                for c in costs
                for key in keys
                if c[key] is not None
            )
        )

    missing = sum(c["total_usd"] is None for c in costs)
    return dict(
        launches=len(rows),
        incomplete_launches=missing,
        known_web_search_calls=sum(c["web_search_calls"] or 0 for c in costs),
        known_web_search_usd=add("web_search_usd"),
        unknown_web_counts=sum(
            c["web_search_calls"] is None
            or "incomplete event stream" in c["incomplete"]
            for c in costs
        ),
        known_token_usd=add(
            "input_usd", "cached_input_usd", "cache_write_usd", "output_usd"
        ),
        known_usd=add("known_usd"),
        total_usd=None if missing else add("total_usd"),
    )


def group(rows, key):
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return {k: summary(v) for k, v in groups.items()}


def money(n):
    if n is None:
        return "unknown"
    return "$" + f"{n:.9f}".rstrip("0").rstrip(".") if n else "$0.00"


def display(s):
    if s["total_usd"] is None:
        return f"{money(s['known_usd'])} known, {s['incomplete_launches']} incomplete"
    return money(s["total_usd"])


def markdown(rows, title):
    s = summary(rows)
    web = f"{s['known_web_search_calls']} observed web calls cost {money(s['known_web_search_usd'])}."
    if s["unknown_web_counts"] and not s["known_web_search_calls"]:
        web = "Web search fees are unknown."
    elif s["unknown_web_counts"]:
        web += f" Web counts are incomplete for {s['unknown_web_counts']} launches."
    lines = [
        f"# {title}",
        "",
        "**Standard API equivalent** " + display(s),
        "",
        f"Known token costs total {money(s['known_token_usd'])}. " + web,
        "",
    ]
    jobs = group(rows, lambda r: r["job"])
    if len(jobs) > 1:
        lines += [f"- {name} · {display(job)}" for name, job in jobs.items()]
        lines.append("")
    lines += [
        "| Job | ID | Step | Role | Model | Tokens (USD) | Web calls | Web (USD) | Total (USD) |",
        "|---|---:|---|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        c = r["api_cost"]
        model = str(c["model"]).replace("|", "/").replace("\n", " ")
        calls = c["web_search_calls"]
        fields = [
            r["job"] or "unknown",
            str(r["id"]),
            r["step"] or "unknown",
            r["role"] or "unknown",
            model + (" (inferred)" if c["inferred_model"] else ""),
            money(c["token_usd"]),
            str(calls) if calls is not None else "unknown",
            money(c["web_search_usd"]),
            money(c["total_usd"]),
        ]
        lines.append("| " + " | ".join(fields) + " |")
    lines += [
        "",
        "These estimates use standard API prices. Subscription usage and provider invoices may differ.",
    ]
    if any(r.get("telemetry") for r in rows):
        lines.extend(
            [
                "",
                "## Reported tokens and search activity",
                "",
                "| ID | Uncached input | Cached input | Output | Reasoning in output | Queries observed |",
                "|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for row in rows:
            t = row.get("telemetry") or {}
            counts = t.get("counters", {})
            values = [
                row["id"],
                t.get("uncached_input_tokens"),
                counts.get("cached_input_tokens"),
                counts.get("output_tokens"),
                t.get("reasoning_output_tokens"),
                observed([row])["observed_queries"] or None,
            ]
            lines.append(
                "| "
                + " | ".join(str(v) if v is not None else "—" for v in values)
                + " |"
            )
        lines.extend(
            [
                "",
                "A dash means no observation. Reasoning is included in output. One search call may contain several queries.",
            ]
        )
    if repeats := repeated_actions(rows):
        lines.extend(
            [
                "",
                "## Possible repeated web actions",
                "Repeated actions may serve independent reviews. All observed fees remain included.",
            ]
        )
        for item in repeats:
            a, b = item["first"], item["repeat"]
            lines.append(
                f"- {item['action']} · {a['ticket']} ({a['purpose']}) → {b['ticket']} ({b['purpose']})"
            )
    issues = defaultdict(list)
    for r in rows:
        for reason in r["api_cost"]["incomplete"]:
            issues[reason].append(str(r["id"]))
    for issue, ids in issues.items():
        lines.append(f"\n- {issue.capitalize()} for launch IDs {', '.join(ids)}.")
    return "\n".join(lines) + "\n"


def parse_cap(value):
    """Parse decimal USD to integer billionths, with no rounding up."""
    import re

    if not re.fullmatch(r"(?:[0-9]{1,9}(?:\.[0-9]{1,9})?|\.[0-9]{1,9})", value):
        raise ValueError("Use positive USD with at most nine decimal places")
    n = int(Decimal(value) * NANO)
    if not n:
        raise ValueError("The cost cap must be positive")
    return n


def reservation(model, reserve_units, raw, web):
    if model not in PRICES:
        raise ValueError(
            "Cost guard requires a priced model. Set --model or configure the route."
        )
    rate = PRICES[model][2] if raw else PRICES["gpt-6.3-astra"][2]
    return reserve_units * rate + (SEARCH if web else 0)


def committed(db, campaign):
    total = 0
    for row in db.execute(
        """SELECT state,snapshot,hold FROM calls
        LEFT JOIN api_costs ON api_costs.ticket=calls.id
        LEFT JOIN cost_holds ON cost_holds.ticket=calls.id WHERE campaign=?""",
        (campaign,),
    ):
        state, snapshot, hold = row
        if state == "pending" and hold is not None:
            total += hold
            continue
        amount = json.loads(snapshot)["total_usd"] if snapshot else None
        if amount is None:
            raise ValueError("Cannot enforce cost cap with incomplete campaign costs")
        total += int(Decimal(str(amount)) * NANO)
    return total


def reserve(db, campaign, cap, model, role, reserve_units, raw, web, downstream=0):
    """Include the shared review allowance once, inside the launch transaction."""
    hold = reservation(model, reserve_units, raw, web)
    if committed(db, campaign) + hold + downstream > cap:
        raise ValueError(
            f"Cost cap reached or insufficient for another {role} reservation ({money(hold / NANO)})"
            + (
                f" while preserving {money(downstream / NANO)} for review"
                if downstream
                else ""
            )
        )
    return hold
