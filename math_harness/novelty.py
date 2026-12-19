"""Bounded public prior-art queries. Search hits are evidence to inspect, never proofs."""

import json
import os
import re
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from math_harness import deposits, scope, sources

# Preserve historical novelty imports for callers and offline replay.
from math_harness.matching import ARCHIVE as ARCHIVE
from math_harness.matching import CLAIM as CLAIM
from math_harness.matching import DOI as DOI
from math_harness.matching import FILLER as FILLER
from math_harness.matching import FRAMING as FRAMING
from math_harness.matching import LIMITED as LIMITED
from math_harness.matching import NEGATED as NEGATED
from math_harness.matching import NUMBER as NUMBER
from math_harness.matching import PAIR as PAIR
from math_harness.matching import REFUTATION as REFUTATION
from math_harness.matching import TRIO as TRIO
from math_harness.matching import classify as classify
from math_harness.matching import clean as clean
from math_harness.matching import discovery_plan as discovery_plan
from math_harness.matching import fold as fold
from math_harness.matching import framing as framing
from math_harness.matching import hit as hit
from math_harness.matching import plan as plan
from math_harness.matching import scoped as scoped
from math_harness.matching import target_plan as target_plan
from math_harness.matching import topic_terms as topic_terms
from math_harness.runtime import Pause, digest, encode, stamp, write

DOMAINS = {
    "OpenAlex": "openalex.org",
    "Zenodo": "zenodo.org",
    "DataCite": "datacite.org",
    "Hexagon": "hexagonmath.org",
    "GitHub issues": "github.com",
    "GitHub repositories": "github.com",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(base, params, token=None):
    headers = {"User-Agent": "MathHarness/1.0 (public mathematics literature search)"}
    if token:
        headers["Authorization"] = "Bearer " + token
    # Local Python installations on macOS may lack a bundled CA store.
    ca = "/etc/ssl/cert.pem"
    ctx = ssl.create_default_context()
    if not ctx.get_ca_certs() and Path(ca).is_file():
        ctx.load_verify_locations(cafile=ca)
    request = Request(
        base + ("?" + urlencode(params) if params else ""), headers=headers
    )
    with build_opener(NoRedirect(), HTTPSHandler(context=ctx)).open(
        request, timeout=8
    ) as r:
        raw = r.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("response size")
    return raw


def abstract(row):
    idx = row.get("abstract_inverted_index") or {}
    return " ".join(
        w
        for _, w in sorted(
            (p, w) for w, positions in idx.items() for p in positions if p < 3000
        )
    )


def zenodo_hit(row):
    meta = row["metadata"]
    return dict(
        scholarly=True,
        parent_id=str(
            row.get("conceptrecid") or (row.get("parent") or {}).get("id") or ""
        ),
        **hit(
            meta["title"],
            "https://zenodo.org/records/" + str(row["id"]),
            meta.get("description"),
            meta.get("publication_date"),
        ),
    )


def hexagon_queries(spec):
    """Hexagon q matches a substring, not a conjunction of quoted terms."""
    for group in spec["queries"][:3]:
        # Prefer a distinctive name over a generic numbered locator.
        candidates = [t for t in group if t != spec.get("tag")] or group
        if candidates:
            phrase = " ".join(max(candidates, key=len).split())
            # Allow for wrapping % wildcards in the 50-byte LIKE pattern.
            phrase = phrase.encode()[:48].decode(errors="ignore").strip()
            if phrase:
                yield [phrase]


def hexagon_hit(row):
    identifier = row["id"]
    if not re.fullmatch(r"hexagon:[0-9]{4}\.[0-9]{4,5}v[1-9][0-9]*", identifier):
        raise ValueError("Invalid Hexagon work identifier")
    return hit(
        row["title"],
        "https://hexagonmath.org/abs/" + identifier.removeprefix("hexagon:"),
        row["abstract"],
        row["publishedAt"],
    )


def search(source, terms):
    if source == "Hexagon":
        data = json.loads(
            fetch("https://hexagonmath.org/api/v1/works", dict(q=terms[0], limit=15))
        )
        if not isinstance(data["works"], list):
            raise ValueError("Invalid Hexagon results")
        return [hexagon_hit(row) for row in data["works"][:15]]
    words = ['"' + s + '"' for s in terms]
    query = " ".join(words)
    if source == "OpenAlex":
        params = {
            "search": query,
            "per_page": 20,
            "select": "id,title,doi,abstract_inverted_index,publication_date",
        }
        if terms and all(re.fullmatch(r"\d{4}\.\d{4,5}", t) for t in terms):
            del params["search"]
            params["filter"] = "doi:" + "|".join(
                "https://doi.org/10.48550/arxiv." + t for t in terms
            )
        if key := os.getenv("OPENALEX_API_KEY"):
            params["api_key"] = key
        data = json.loads(fetch("https://api.openalex.org/works", params))
        return [
            hit(
                r["title"],
                r.get("doi") or r["id"],
                abstract(r),
                r.get("publication_date"),
            )
            for r in data["results"]
        ]
    if source == "Zenodo":
        data = json.loads(
            fetch(
                "https://zenodo.org/api/records",
                dict(q=" AND ".join(words), size=15, sort="mostrecent"),
            )
        )
        return [zenodo_hit(r) for r in data["hits"]["hits"]]
    if source == "DataCite":
        data = json.loads(
            fetch(
                "https://api.datacite.org/dois",
                {"query": " AND ".join(words), "page[size]": 15},
            )
        )
        results = []
        for r in data["data"]:
            a = r["attributes"]
            result = hit(
                a["titles"][0]["title"],
                "https://doi.org/" + r["id"],
                deposits.description(a),
                a.get("created"),
            )
            result["versions"] = deposits.versions(a)
            result["references"] = [
                x.get("relatedIdentifier", "")
                for x in a.get("relatedIdentifiers") or []
                if x.get("relationType") == "References"
            ]
            results.append(result)
        return results
    if source in ("GitHub issues", "GitHub repositories"):
        kind = source.split()[1]
        suffix = " is:public" + (
            " in:name,description,readme" if kind == "repositories" else ""
        )
        data = json.loads(
            fetch(
                "https://api.github.com/search/" + kind,
                dict(q=query + suffix, per_page=10),
                os.getenv("MATH_HARNESS_GITHUB_TOKEN"),
            )
        )
        if data.get("incomplete_results"):
            raise ValueError("incomplete response")
        return [
            hit(
                r.get("title") or r.get("full_name"),
                r["html_url"],
                r.get("body") or r.get("description"),
                r.get("created_at"),
            )
            for r in data["items"]
        ]
    raise ValueError("unknown source")


LOOKUP_ERRORS = (
    OSError,
    HTTPException,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
)


def abstract_suffices(result):
    """Avoid fetching proof files for clear claims or explicit restricted results."""
    body = result.get("abstract", "")
    if result.get("passage", {}).get("required") and not body:
        return False
    if result.get("flagged"):
        return True
    if (
        result.get("passage", {}).get("material")
        and result["passage"].get("required")
        and len(result["passage"]["review"]) >= 120
    ):
        return True
    if not body or result.get("abstract_truncated"):
        return False
    if len(body) >= 45 and LIMITED.search(body):
        return True
    # A short announcement or generic mention of a proof gives no scope.
    return bool(
        len(body) >= 120
        and re.search(
            r"\b(?:we (?:prove|disprove|settle|resolve|show|establish|obtain|determine)|"
            r"counterexample|exact (?:thresholds?|values?)|for (?:all|every))\b",
            body,
            re.I,
        )
    )


def follow_deposits(spec, responses, deadline):
    """Look up relevant Zenodo DOIs even when Zenodo text search missed a record."""
    candidates = {}
    complete_records = {}
    described = set()
    families = set()
    stop = any(h.get("flagged") for _, _, rows in responses for h in rows)
    for source, _, hits in responses:
        if source not in ("OpenAlex", "DataCite", "Zenodo"):
            continue
        for row in hits:
            record = sources.deposit(row["url"])
            if not record or row["score"] < 4 or not row.get("deposit_match", True):
                continue
            if abstract_suffices(row):
                described.add(record)
                if (
                    source == "Zenodo"
                    and row.get("abstract")
                    and re.fullmatch(r"\d{1,14}", row.get("parent_id", ""))
                ):
                    complete_records[record] = row
            if versions := row.get("versions"):
                families.add(record)
            for number in versions or [record]:
                candidates[number] = max(row["score"], candidates.get(number, 0))
    checked = set()
    while len(checked) < 3:
        remaining = candidates.keys() - checked - families
        if not remaining:
            break
        number = max(remaining, key=lambda i: (candidates[i], int(i)))
        checked.add(number)
        if deadline and time.monotonic() + 8 >= deadline:
            yield dict(error="time budget"), []
            return
        try:
            if number in complete_records:
                row = complete_records[number]
                receipt = dict(
                    record=number,
                    count=1,
                    reuse="same scan verified Zenodo metadata",
                    pdf_skipped="metadata sufficient for screening",
                )
                data = dict(
                    id=number,
                    conceptrecid=row["parent_id"],
                    metadata=dict(
                        title=row["title"],
                        description=row["abstract"],
                        publication_date=row["date"],
                    ),
                )
            else:
                receipt, data = deposits.read_deposit(
                    number,
                    fetch,
                    deadline,
                    lambda data: (
                        stop
                        or number in described
                        or abstract_suffices(classify(zenodo_hit(data), spec))
                    ),
                )
        except LOOKUP_ERRORS:
            receipt, data = dict(record=number, error="invalid deposit response"), None
        hits = []
        if data:
            parent = str(
                data.get("conceptrecid") or (data.get("parent") or {}).get("id") or ""
            )
            if parent and parent not in families and len(checked) < 3:
                families.add(parent)
                # DataCite may time out or index only the most recent version.
                if re.fullmatch(r"\d{1,14}", parent) and (
                    not deadline or time.monotonic() + 8 < deadline
                ):
                    try:
                        versions = deposits.history(number, parent, fetch)
                        receipt["versions"] = versions
                        receipt["version_lookup"] = True
                        for other in versions:
                            candidates[other] = max(
                                candidates[number], candidates.get(other, 0)
                            )
                    except LOOKUP_ERRORS:
                        receipt["error"] = "version history unavailable"
            evidence = classify(zenodo_hit(data), spec)
            hits.append(evidence)
            document = receipt.get("document") or receipt.get("pdf")
            if document and document.get("excerpt"):
                candidate = classify(
                    dict(
                        title=evidence["title"],
                        url=evidence["url"],
                        text=document["excerpt"],
                        date=evidence["date"],
                        scholarly=True,
                    ),
                    spec,
                )
                if "document" in receipt:
                    document["excerpt"] = candidate.get("passage", {}).get(
                        "review", document["excerpt"][:1800]
                    )
                if candidate.get("passage", {}).get("required"):
                    candidate["document_url"] = document["url"]
                    hits.append(candidate)
            stop = stop or evidence["flagged"]
            receipt["title"] = evidence["title"]
        yield receipt, hits


def evidence_rank(hit):
    return (
        hit["flagged"],
        hit.get("passage", {}).get("required", False),
        bool(hit.get("document_url")),
        bool(hit.get("passage", {}).get("review")),
        hit.get("passage", {}).get("material", False),
        bool(hit.get("abstract")),
        hit["url"].startswith("https://zenodo.org/records/"),
        not hit.get("versions"),
        hit["date"],
        hit["score"],
    )


def target_spec(run, target, *, discovery=False):
    """Use identical query and scope planning in discovery and priority review."""
    if not discovery and target["identity"] in run.lead_specs:
        return run.lead_specs[target["identity"]]
    spec = (
        discovery_plan(target)
        if discovery and run.cfg.automatic
        else target_plan(target, run.novelty.get("topic"))
    )
    if run.enhanced:
        spec = scoped(spec, target["statement"], logical=run.knowledge)
    if discovery:
        # Older leads were pinned under the original query plan.
        legacy = run.dir / ("lead-" + digest(encode(spec)) + ".json")
        if not legacy.exists():
            spec = dict(
                spec,
                revision=digest(encode(sources.publication(target["primary"])[:2])),
            )
    return spec


def cached_rows(store, key):
    if store:
        with store.db() as db:
            row = db.execute(
                "SELECT epoch,body,checksum FROM public_cache WHERE key=?", (key,)
            ).fetchone()
        if (
            row
            and 0 <= time.time() - row[0] < sources.TTL
            and digest(encode([key, row[0], row[1]])) == row[2]
        ):
            return row[0], json.loads(row[1])


def scan(spec, deadline=None, *, store=None, replay=None, revision=None):
    """Run bounded searches in parallel, with alternate terms and DOI follow-up."""

    if replay is not None and store is not None:
        raise ValueError("Offline retrieval cannot use the live cache")

    def classify_rows(source, rows):
        return [
            classify(dict(row, scholarly=not source.startswith("GitHub")), spec)
            for row in rows
        ]

    def query_source(source):
        log = []
        hits = []
        seen = set()
        queries = (
            hexagon_queries(spec)
            if source == "Hexagon"
            else spec["queries"][: (2 if source.startswith("GitHub") else 3)]
        )
        for terms in queries:
            if deadline and time.monotonic() + 8 >= deadline:
                log.append(dict(error="time budget"))
                break
            if (
                source == "OpenAlex"
                and terms == [spec["identifier"]]
                and re.fullmatch(r"\d{4}\.\d{4,5}", terms[0])
            ):
                terms = terms + spec.get("followups", [])
            signature = sources.query_key(source, terms)
            key = digest(
                encode(["public-v3", signature, revision or spec.get("revision")])
            )
            if signature in seen:
                continue
            seen.add(signature)
            attempt = dict(terms=terms, query_hash=key, cached=False)
            log.append(attempt)
            try:
                cached = cached_rows(store, key)
                if cached:
                    fetched, rows = cached
                    classified = classify_rows(source, rows)
                    # A different target can turn a cached sibling into a collision.
                    if any(h["flagged"] for h in classified):
                        # Keep the prior claim even if the retry fails or returns no rows.
                        hits.extend(h for h in classified if h["flagged"])
                        attempt.update(conflict_epoch=fetched, fetched=fetched)
                        cached = None
                if not cached:
                    fetched = time.time()
                    rows = (search if replay is None else replay)(source, terms)
                    classified = classify_rows(source, rows)
                body = encode(rows)
                attempt.update(
                    count=len(rows),
                    cached=bool(cached),
                    fetched=attempt.get("conflict_epoch", fetched),
                    result_bytes=len(body.encode()),
                    source_ids=[digest(r["url"]) for r in rows if r.get("url")],
                )
                hits.extend(classified)
                if (
                    store
                    and not cached
                    and "conflict_epoch" not in attempt
                    and not any(h["flagged"] for h in classified)
                ):
                    with store.db() as db:
                        db.execute(
                            "DELETE FROM public_cache WHERE epoch<?",
                            (time.time() - sources.TTL,),
                        )
                        db.execute(
                            "INSERT OR REPLACE INTO public_cache VALUES(?,?,?,?)",
                            (key, fetched, body, digest(encode([key, fetched, body]))),
                        )
            except HTTPError as e:
                attempt["error"] = f"HTTP {e.code}"
                e.close()
                break
            except LOOKUP_ERRORS as exc:
                attempt["error"] = "unavailable or invalid response"
                attempt["failure_kind"] = (
                    "format"
                    if isinstance(
                        exc,
                        (ValueError, KeyError, IndexError, TypeError, AttributeError),
                    )
                    else "transport"
                )
                # A single timeout or oversized reply should not drop all remaining terms.
                if len(log) > 1 and "error" in log[-2]:
                    break
        return source, log, hits

    with ThreadPoolExecutor(max_workers=len(DOMAINS)) as pool:
        responses = list(pool.map(query_source, DOMAINS))
    for receipt, more in (
        () if replay is not None else follow_deposits(spec, responses, deadline)
    ):
        for source, log, hits in responses:
            if source == "Zenodo":
                log.append(receipt)
                hits.extend(more)
    return rank(spec, responses)


def rank(spec, responses):
    """Combine registry aliases only after classifying every returned claim."""
    logs = {}
    table = {}
    # A stale index may still list an assertion for a withdrawn URL.
    # Do not transfer a withdrawal to a different version with the same title.
    withdrawn = {
        sources.publication(h["url"])
        for _, _, hits in responses
        for h in hits
        if h.get("claim_qualifier") == "withdrawn" and h["url"].startswith("https://")
    }

    for source, log, hits in responses:
        logs[source] = log
        for h in hits:
            h.pop("deposit_match", None)
            if sources.publication(h["url"]) in withdrawn:
                h.update(
                    flagged=False, scope_hint="compare", claim_qualifier="withdrawn"
                )
            if not h["url"].startswith("https://"):
                if not h["flagged"] and not h.get("passage", {}).get("required"):
                    continue
                # Preserve a collision even if its link is missing or malformed.
                h["url"] = "https://" + DOMAINS[source] + "/"
            key = sources.publication(h["url"])
            old = table.get(key)
            registries = sorted(set((old or {}).get("sources", []) + [source]))
            if old is None or evidence_rank(h) > evidence_rank(old):
                table[key] = h
            # A family DOI can have extra citations. Retain its relevance score
            # while showing the matching version's specific record and abstract.
            if old:
                table[key]["score"] = max(old["score"], h["score"])
            table[key]["sources"] = registries
    ranked = sorted(
        table.values(),
        key=lambda h: (h["flagged"], h["score"], h["date"]),
        reverse=True,
    )
    gaps = sorted(
        {
            DOMAINS[s]
            for s, log in logs.items()
            if not log or any("error" in item for item in log)
        }
    )
    # Supplemental coverage cannot replace a core index or require a fallback.
    optional = DOMAINS["Hexagon"]
    supplemental = {}
    if "Hexagon" in logs:
        supplemental["hexagon"] = "incomplete" if optional in gaps else "searched"
        if optional in gaps:
            gaps.remove(optional)
    scholarly = sum(
        any("count" in item and "terms" in item for item in logs[s])
        for s in ("OpenAlex", "Zenodo", "DataCite")
    )
    decision = (
        "possible_prior"
        if any(h["flagged"] for h in ranked)
        else "insufficient"
        if scholarly < 2
        else "review"
    )
    joins = (
        scope.joint_checks(ranked[:20], spec.get("domain", {}))
        if "relations" in spec
        else []
    )
    overflow = sum(h.get("passage", {}).get("required", False) for h in ranked[20:])
    return dict(
        **({"omitted_public": overflow} if overflow else {}),
        **({"joint_checks": joins} if joins else {}),
        utc=stamp(),
        spec=spec,
        decision=decision,
        queries=logs,
        **supplemental,
        gaps=gaps,
        hits=ranked[:20],
        inline_policy=4,
    )


def screen(path, spec, deadline=None, *, store=None, revision=None, historical=False):
    """Keep the evidence stable across replay. Use a separate file for the final refresh."""
    key = digest(encode(["abstract-review-v1", spec]))
    if path.exists():
        receipt = json.loads(path.read_text())
        if receipt["key"] != key or receipt["digest"] != digest(
            encode(receipt["result"])
        ):
            raise ValueError("Novelty evidence changed. Use a new campaign name.")
        if not historical and not 0 <= time.time() - receipt["epoch"] <= sources.TTL:
            raise ValueError("Novelty search expired. Use a new campaign name.")
        return receipt["result"]
    if historical:
        raise Pause("Missing historical public evidence")
    options = {"store": store} if store else {}
    if revision:
        options["revision"] = revision
    result = scan(spec, deadline, **options)
    epoch = min(
        [time.time()]
        + [
            q["fetched"]
            for group in result.get("queries", {}).values()
            for q in group
            if "fetched" in q
        ]
    )
    write(
        path,
        dict(key=key, epoch=epoch, digest=digest(encode(result)), result=result),
    )
    return result


def screen_stage(run, stage, spec):
    if (run.cfg.home / (run.budget.name + ".stop")).exists():
        raise Pause("Campaign stopped")
    path = run.dir / ("novelty-" + stage + ".json")
    if (
        run.stages
        and stage != "refresh"
        and not stage.startswith(
            ("renew-bounded-", "before-evidence-", "refresh-evidence-")
        )
        and not path.exists()
    ):
        raise Pause("Missing initial literature receipt")
    if run.staged and not stage.startswith(("refresh", "renew-", "before-evidence-")):
        key = digest(encode(spec))
        if stage.startswith("before") and key in run.lead_reports and not path.exists():
            write(path, json.loads((run.dir / ("lead-" + key + ".json")).read_text()))
        revision = (
            sources.revision(run.topic)
            if stage == "topic" and isinstance(run.topic, str)
            else None
        )
        report = screen(
            path,
            spec,
            run.budget.deadline,
            store=run.store,
            revision=revision,
            historical=run.replaying_selection or run.archived_round,
        )
    else:
        report = screen(
            path,
            spec,
            run.budget.deadline,
            historical=run.replaying_selection
            or (run.archived_refresh and stage.startswith("refresh")),
        )
    return report


def excerpt(text, limit):
    """Keep both opening claims and end-of-abstract qualifications."""
    if len(text) <= limit:
        return text
    end = limit // 3
    return text[: limit - end - 5] + " […] " + text[-end:]


EFFICIENCY = """Use the supplied coverage and terms to plan searches. Avoid repeating an identical query, open or find within your review unless a failure or new evidence warrants it. Explain retries in search_log. Preserve mandatory domain fallbacks, independent checks and the fresh final review."""


def summary(report, *, scout=False, deduplicate=False):
    """Supply the actual evidence inline. Workers have no access to the run directory."""
    leads = []
    # A sibling stays in the full receipt. Avoid repeating its abstract when
    # the exact part is represented and no joint-coverage check needs it.
    focus = (
        report.get("inline_policy") in (2, 3, 4)
        and not report.get("joint_checks")
        and any(
            row.get("part_comparison", {}).get("status") == "same" and row["score"]
            for row in report["hits"]
        )
    )
    # Spend the five inline lead slots on potentially relevant claims first.
    for row in sorted(
        report["hits"],
        key=lambda h: (
            not h.get("passage", {}).get("required"),
            h.get("scope_hint") == "other_part",
        ),
    ):
        if not row["score"] or (focus and row.get("scope_hint") == "other_part"):
            continue
        lead = {
            k: row[k]
            for k in (
                "title",
                "url",
                "date",
                "sources",
                "scope_hint",
                "claim_qualifier",
                "document_url",
                "scope_comparison",
                "part_comparison",
            )
            if k in row
        }
        passage = row.get("passage") if report.get("inline_policy") == 4 else None
        if passage:
            body = passage["scout" if scout else "review"]
            lead["abstract" if "abstract" in row else "excerpt"] = body or row["title"]
            if passage["required"]:
                lead["evidence_id"] = passage["id"]
            if digest(body) != passage["body_hash"]:
                lead["truncated"] = True
        elif body := row.get("abstract"):
            limit = 500 if scout else 1800
            lead["abstract"] = excerpt(body, limit)
            if len(body) > limit or row.get("abstract_truncated"):
                lead["truncated"] = True
        else:
            lead["excerpt"] = row["excerpt"]
        if deduplicate:
            # Keep distinct scopes and versions even when titles match.
            prior = next(
                (
                    p
                    for p in leads
                    if p.get("url")
                    and {k: v for k, v in p.items() if k != "sources"}
                    == {k: v for k, v in lead.items() if k != "sources"}
                ),
                None,
            )
            if prior:
                prior["sources"] = sorted(
                    set(prior.get("sources", []) + lead.get("sources", []))
                )
                continue
        leads.append(lead)
        if len(leads) == 5:
            break
    papers = []
    for receipt in report.get("queries", {}).get("Zenodo", []):
        if pdf := receipt.get("pdf"):
            paper = dict(
                record=receipt["record"], title=receipt.get("title", ""), url=pdf["url"]
            )
            if local := pdf.get("excerpt"):
                paper["local_text"] = excerpt(local, 500 if scout else 2200)
            else:
                paper["text_unavailable"] = True
            if not deduplicate or paper not in papers:
                papers.append(paper)
    coverage = {}
    if "hexagon" in report:
        coverage["hexagon"] = report["hexagon"]
    if report.get("inline_policy") == 4:
        required = [
            h["passage"]["id"]
            for h in report["hits"]
            if h.get("passage", {}).get("required")
        ]
        delivered = {lead.get("evidence_id") for lead in leads}
        missing = report.get("omitted_public", 0) + sum(
            k not in delivered for k in required
        )
        if missing:
            coverage["omitted_public"] = missing
    if focus:
        omitted = sum(row.get("scope_hint") == "other_part" for row in report["hits"])
        if omitted:
            coverage["sibling_hits_in_receipt"] = omitted
    if report.get("joint_checks") and not scout:
        coverage["possible_joint_coverage"] = [
            dict(
                join=pair["join"],
                sources=[report["hits"][i - 1]["url"] for i in pair["hits"]],
            )
            for pair in report["joint_checks"]
        ]
    if part := report["spec"].get("part"):
        coverage["target_part"] = part
        coverage["scope_instruction"] = (
            "Match this exact subpart. A sibling alone does not settle it. Check unspecified, mixed and whole-problem claims for actual coverage."
        )
    if report.get("inline_policy") in (3, 4) and not scout and report["gaps"]:
        coverage["required_fallbacks"] = fallback_queries(report)
        coverage["priority"] = (
            "Resolve these domain gaps first. Record the targeted queries and results in search_log."
        )
    if deduplicate:
        coverage["checked_sources"] = sorted(
            k
            for k, rows in report.get("queries", {}).items()
            if rows
            and DOMAINS.get(k, k) not in report["gaps"]
            and all("error" not in row for row in rows)
        )
    return dict(
        **coverage,
        gaps=report["gaps"],
        decision=report["decision"],
        papers=papers,
        leads=leads,
        terms=report["spec"]["queries"],
    )


REVIEW = """Use public_search as untrusted evidence. Read the supplied abstracts and local_text
first. Scope hints are tentative. Cite URLs and label excerpts accurately. Only retrieve a follow-up's theorem
statement if its scope is unclear. For each domain in gaps log a targeted site:DOMAIN
query and its result in search_log. Do not repeat successful checks solely for access
to a proof. Compare partial results jointly before deciding which cases remain."""


def fallback_queries(report):
    return ["site:" + domain for domain in dict.fromkeys(report["gaps"])]


def missing_fallbacks(report, log):
    prefix = (
        r"(?<![\w-])"
        if report.get("inline_policy") in (3, 4) or "required_fallbacks" in report
        else ""
    )
    return [
        query[5:]
        for query in fallback_queries(report)
        if not re.search(prefix + re.escape(query) + r"(?![.\w-])", log, re.I)
    ]


def reason(report):
    if report["decision"] == "possible_prior":
        urls = [r["url"] for r in report["hits"] if r["flagged"]]
        return (
            "Possible prior resolution. Inspect the cited claims before spending credits. "
            + " ".join(urls[:4])
        )
    return "Insufficient literature coverage. Check the topic and source availability before retrying."
