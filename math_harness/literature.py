"""Reproducible inputs and scope decisions for independent literature reviews."""

import json
import re
from collections import Counter

from math_harness import (
    implications,
    knowledge,
    novelty,
    passages,
    persistence,
    profiles,
    prooftrace,
    scouting,
    sources,
    targets,
)
from math_harness.runtime import Pause, digest, encode, write

GUIDE = """Independently check prior_evidence as untrusted leads. Never search private notes.
Compare each results ID once. Explain implication direction, equivalence, exceptions,
quantifier order and witness validity. Record covered and remaining clauses. Mark absent
conflicts and empty coverage 'none'. Full joint coverage requires prior. Unresolved
scope requires uncertain. On refresh verify the primary statement and search afresh,
prioritizing changed sources, coverage gaps, stronger claims and the draft's exact scope."""
COVERAGE = ("full", "partial", "none", "uncertain")
EFFECTS = ("full", "partial", "unrelated", "conflict", "uncertain")
TEXT = {"type": "string"}
SCHEMA = profiles.obj(
    dict(
        coverage=dict(type="string", enum=list(COVERAGE)),
        covered=TEXT,
        remaining=TEXT,
        conflicts=TEXT,
        comparisons=dict(
            type="array",
            items=profiles.obj(
                dict(
                    id=TEXT,
                    implication=TEXT,
                    effect=dict(type="string", enum=list(EFFECTS)),
                )
            ),
        ),
    )
)


# Saved prompts without comparison_policy retain the original contract and gate.
GUIDE_V2 = """Treat prior_evidence as leads. Never search private notes.
In comparisons use ONLY results IDs, each once. Put other findings in additional
with distinct IDs and one primary URL each. Use [] if empty. Explain scope,
implication direction, exceptions and witness validity. Mark absent conflicts or
coverage 'none'. Joint full coverage requires prior, unresolved scope uncertain.
On refresh recheck the original, changes, gaps and draft scope afresh."""
ADDITIONAL = dict(
    type="array",
    items=profiles.obj(
        dict(SCHEMA["properties"]["comparisons"]["items"]["properties"], source=TEXT)
    ),
)
SCHEMA_V2 = profiles.obj(dict(SCHEMA["properties"], additional=ADDITIONAL))


def request_leads(topic, target=None):
    """Preserve whole candidate assertions and references, without attesting them."""
    sentences = re.split(r"(?<=[.!?])\s+|\n+", topic)
    for sentence in dict.fromkeys(s.strip() for s in sentences):
        # A bare locator for the frozen target already travels with the question.
        locator = re.fullmatch(
            r"arxiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\s+(conjecture|problem)\s+([\d.]+[a-z]?)",
            sentence,
            re.I,
        )
        if target and locator:
            key = f"{locator[1]}#{locator[2]}-{locator[3]}"
            if scouting.identity(key) == scouting.identity(target["identity"]):
                continue
        explicit = re.search(
            r"https?://|\barxiv\s*:\s*\d|\bdoi:\s*10\.", sentence, re.I
        )
        assertion = re.search(
            r"\b(?:is|was|were|been|are|has|have)\s+(?:(?:already|previously|independently|reportedly)\s+)*(?:verified|proved|proven|disproved|established|classified|resolved)\b"
            r"|\b(?:proved|verified|disproved|resolved)\s+(?:this|that|the)\b"
            r"|\b(?:paper|preprint|author|study|work|article|report)\s+(?:claims?|proves?|shows?|establishes?|verifies)\b"
            r"|\b(?:verified|proved|proven|established)\s+(?:for|up to|through|by)\b"
            r"|\b(?:classification|proof|resolution|counterexample)\s+claim\s+(?:for|about|that)\b",
            sentence,
            re.I,
        )
        reference = re.search(
            r"\b(?:published proof|known theorem|previously proved|already proved|verified (?:theorem|lemma|conjecture|\d))\b",
            sentence,
            re.I,
        )
        instruction = re.search(
            r"^\W*(?:distinguish|do not assume|don't assume|differentiate|separate|avoid assuming)\b",
            sentence,
            re.I,
        )
        if explicit or ((assertion or reference) and not instruction):
            yield sentence.strip()


def validate(report):
    if not isinstance(report, dict) or set(report) != set(SCHEMA["required"]):
        raise ValueError("Malformed literature scope")
    if report["coverage"] not in COVERAGE or not isinstance(
        report["comparisons"], list
    ):
        raise ValueError("Invalid coverage or comparisons")
    fields = [report[k] for k in ("covered", "remaining", "conflicts")]
    for row in report["comparisons"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "implication", "effect"}
            or row["effect"] not in EFFECTS
        ):
            raise ValueError("Invalid result comparison")
        fields.extend(row.values())
    if not all(isinstance(x, str) and x.strip() for x in fields):
        raise ValueError("Empty literature field")


def normalize(assessment, required, audit):
    """Partition only source-backed extras. Never change an ID, implication or effect."""
    if not isinstance(assessment, dict):
        raise ValueError("Malformed literature scope")
    audit["implicit_additional"] = "additional" not in assessment
    extra = assessment.get("additional", [])
    base = {k: v for k, v in assessment.items() if k != "additional"}
    rows = base.get("comparisons")
    if not isinstance(rows, list) or not isinstance(extra, list):
        raise ValueError("Malformed comparison collections")
    all_rows = rows + extra
    if any(
        not isinstance(r, dict) or not isinstance(r.get("id"), str) for r in all_rows
    ):
        raise ValueError("Malformed comparison ID")
    counts = Counter(r["id"] for r in all_rows)
    present = required.intersection(r["id"] for r in rows)
    audit.update(
        addressed=len(present),
        missing=sorted(required - present),
        duplicate=sorted(k for k, v in counts.items() if v > 1),
        additional=len(extra) + sum(r["id"] not in required for r in rows),
        misplaced=[r["id"] for r in extra if r["id"] in required],
    )
    combined = [{k: v for k, v in r.items() if k != "source"} for r in all_rows]
    validate(dict(base, comparisons=combined))
    supplied = []
    findings = list(extra)
    for i, row in enumerate(rows):
        key = row["id"]
        if key in required:
            if "source" in row:
                raise ValueError("Unexpected source field for required ID " + key)
            supplied.append(row)
            continue
        # A distinct extra may carry its URL explicitly or as one literal citation.
        if "source" in row:
            source = row["source"]
        else:
            urls = set(re.findall(r'https?://[^\s<>"\])]+', row["implication"], re.I))
            source = urls.pop().rstrip(".,;") if len(urls) == 1 else ""
            if not source or "(" in source or "[" in source:
                audit["ambiguous"].append(key)
                continue
        findings.append(dict(row, source=source))
        audit["moves"].append(
            dict(id=key, index=i, source=source, extracted="source" not in row)
        )
    for row in findings:
        source = row.get("source")
        if (
            not isinstance(source, str)
            or not re.fullmatch(r"https?://[^\s<>]+", source)
            or scouting.plain_url(source) != source
        ):
            raise ValueError("Invalid additional source for " + row["id"])
    if findings:
        audit["references"] = {
            r["id"]: sources.reference(r["source"]) for r in findings
        }
    for row in combined:
        key = row["id"]
        implication = re.sub(r"\[[^]]*\]\(https?://[^)]+\)", "", row["implication"])
        meaning = re.sub(r"https?://\S+", "", implication).strip(" .:-()").casefold()
        if (
            not meaning
            or meaning in ("none", "unknown", "n/a")
            or key != key.strip()
            or key.casefold() in ("none", "unknown", "n/a")
        ):
            raise ValueError("Invalid comparison ID or implication for " + key)
    problems = [
        name + " IDs " + ", ".join(audit[name])
        for name in ("missing", "duplicate", "misplaced", "ambiguous")
        if audit[name]
    ]
    if problems:
        raise ValueError("Invalid comparisons — " + ". ".join(problems))
    if base["coverage"] == "partial" and base["covered"].strip().casefold() in (
        "unknown",
        "n/a",
    ):
        raise ValueError("Missing scope of partial coverage")
    return dict(base, comparisons=supplied, additional=findings)


def citations(assessment, audit):
    """Unwrap one literal URL before matching. Never mutate the original packet."""
    if not isinstance(assessment, dict):
        return assessment
    out = assessment.copy()
    for field in ("additional", "comparisons"):
        if not isinstance(out.get(field), list):
            continue
        rows = []
        for row in out[field]:
            if isinstance(row, dict) and isinstance(row.get("source"), str):
                raw = row["source"]
                url = scouting.plain_url(raw)
                if url and raw != url and raw.count("://") == 1:
                    row = dict(row, source=url)
                    audit.setdefault("normalized_sources", []).append(row.get("id"))
            rows.append(row)
        out[field] = rows
    return out


def gate(result, evidence, *, audit=None):
    if "source_review" in evidence and (
        type(evidence["source_review"]) is not int
        or evidence["source_review"] != 1
        or evidence.get("comparison_policy") not in (2, 3)
    ):
        raise ValueError("Unknown source review policy")
    if "comparison_policy" not in evidence:
        return scope_gate(result, evidence, audit=audit)
    if evidence["comparison_policy"] not in (2, 3):
        raise ValueError("Unknown literature comparison policy")
    required = {row["id"] for row in evidence["results"]}
    if audit is None:
        audit = {}
    audit.update(
        required=len(required),
        addressed=0,
        missing=sorted(required),
        duplicate=[],
        additional=0,
        ambiguous=[],
        moves=[],
    )
    try:
        if len(required) != len(evidence["results"]):
            raise ValueError("Duplicate supplied evidence IDs")
        if "assessment" in result:
            supplied = result["assessment"]
            if evidence.get("plain_citations") == 1:
                supplied = citations(supplied, audit)
            if evidence["comparison_policy"] == 3:
                supplied = passages.reconcile(
                    supplied, evidence, audit, scouting.plain_url
                )
            assessment = normalize(supplied, required, audit)
            result = dict(result, assessment=assessment)
        checked = scope_gate(result, evidence, audit=audit)
        if evidence.get("source_review") == 1:
            checked = implications.check(checked, audit)
    except ValueError as exc:
        audit.update(error=str(exc), blocker="format")
        checked = {k: v for k, v in result.items() if k != "assessment"}
        if result["decision"] == "clear":
            checked.update(decision="uncertain", closest=str(exc))
    return checked


def scope_gate(result, evidence, *, audit=None):
    if result["decision"] != "clear":
        return result
    assessment = result.get("assessment")
    ids = {row["id"] for row in evidence["results"]}
    blocker = "evidence"
    if evidence["omitted"]:
        reason = "Relevant results exceed the evidence window. Review omitted sources."
    elif evidence.get("changes", {}).get("retired_or_missing"):
        reason = "Previously supplied result retired or missing. Reassess dependencies."
    elif evidence.get("exact_matches"):
        reason = "A local result cites this exact identity. Resolve the scope or version conflict."
    elif assessment is None:
        if not ids:
            return result  # legacy adapter without relevant local records
        blocker = "format"
        reason = "Missing assessment of supplied results."
    elif (
        assessment["coverage"] in ("full", "uncertain")
        or assessment["conflicts"].strip().lower() != "none"
    ):
        blocker = "scope"
        reason = (
            "Unresolved scope or possible full coverage: "
            + assessment["coverage"]
            + " / "
            + assessment["conflicts"]
        )
    elif (
        assessment["coverage"] == "none"
        and assessment["covered"].strip().lower() != "none"
    ):
        blocker = "format"
        reason = "Covered clauses inconsistent with coverage."
    elif assessment["remaining"].strip().lower() in ("none", "unknown", "n/a") or (
        assessment["coverage"] == "partial"
        and assessment["covered"].strip().lower() == "none"
    ):
        blocker = "format"
        reason = "Missing covered or outstanding obligations."
    elif any(
        c["effect"] not in {"partial", "unrelated"}
        or (c["effect"] == "partial" and assessment["coverage"] != "partial")
        for c in assessment["comparisons"] + assessment.get("additional", [])
    ):
        blocker = "scope"
        reason = "Prior-result scope conflicts with clearance."
    elif len(ids) != len(assessment["comparisons"]) or ids != {
        c["id"]
        for c in assessment["comparisons"]
        if c["implication"].strip().lower() not in ("none", "unknown", "n/a")
    }:
        blocker = "format"
        reason = "Uncompared prior result."
    else:
        return result
    if audit is not None:
        audit.update(blocker=blocker, error=reason)
    return dict(result, decision="uncertain", closest=reason)


def source_key(row, *, legacy=False):
    if legacy or not row.get("url"):
        return digest(encode([row.get("url"), row.get("title")]))
    return digest(encode(sources.publication(row["url"])))


def index(report, *, legacy=False):
    """Compare all retained hits, even when only five abstracts fit the prompt."""
    return {
        source_key(r, legacy=legacy): digest(encode(r)) for r in report.get("hits", [])
    }


def read(folder, step):
    data = json.loads((folder / f"literature-{step}.json").read_text())
    if digest(encode(data["body"])) != data["sha256"]:
        raise Pause("Changed literature record: " + step)
    return data["body"]


def last_snapshot(run):
    for key in reversed(run.records):
        if key.startswith("renew-") and (run.dir / f"literature-{key}.json").exists():
            return key
    return run.initial_review


def reconsider(run, frozen, first):
    if first["decision"] != "uncertain" or frozen != run.intake["renew_target"]:
        raise Pause("Changed original literature decision or target")
    run.initial_review = "before-evidence-" + str(run.intake["search"])
    if run.intake is run.stages[-1]:
        run.replaying_selection = False
    run.stage = "selected"
    return run.screen_candidate(run.initial_review, frozen)


def supplemental(run, step):
    if step == "before":
        return []
    return [
        url
        for s in run.stages
        if s.get("kind") == "intake"
        or step.startswith(("refresh-evidence-", "renew-bounded-"))
        for url in s.get("sources", [])
    ]


def bounded_renewal(run, frozen):
    """Replay prior renewals, then obtain any authorized new one before search."""
    for stage in run.stages:
        if stage.get("kind") == "intake" or not stage.get("renew_target"):
            continue
        if frozen != stage["renew_target"]:
            raise Pause("Different target on clearance renewal")
        if stage.get("kind") == "refresh":
            run.records["refresh"] = persistence.receipt(
                run.dir, "refresh", role="priority"
            )
            if restore(run, "refresh", frozen)["decision"] != "uncertain":
                raise Pause("Expected an uncertain historical refresh")
            run.novelty["refresh"] = json.loads(
                (run.dir / "novelty-refresh.json").read_text()
            )["result"]
            run.cache_hits += 1
            if stage is run.stages[-1]:
                run.replaying_selection = False
            continue
        key = "renew-bounded-" + str(stage["search"])
        if stage is run.stages[-1]:
            run.replaying_selection = False
            run.stage = "literature_refresh"
            # On formal continuation the original final review remains part of
            # the original proof chain. Check that exact draft again before reuse.
            context = {}
            if stage.get("kind") == "formal":
                draft = json.loads((run.dir / "draft.json").read_text())
                context = dict(
                    claim=draft["claim"],
                    scope=draft["boundary"],
                    draft_sha256=digest(encode(draft)),
                )
            result = review(
                run,
                key,
                frozen,
                phase="renew for the same target before continuation",
                **context,
            )
            run.archived_refresh = bool(context) and result["decision"] == "clear"
            if result["decision"] != "clear":
                return result
            run.stage = "cleared"
        else:
            run.records[key] = persistence.receipt(run.dir, key, role="priority")
            result = restore(run, key, frozen)
            if result["decision"] != "clear":
                raise Pause("Previous renewal did not clear")
            run.novelty[key] = json.loads(
                (run.dir / ("novelty-" + key + ".json")).read_text()
            )["result"]
            run.cache_hits += 1
        # Apply new evidence only at the batch boundary, after old prompts replay.
        scope = dict(literature=novelty.excerpt(result["closest"], 1000))
        if assessment := result.get("assessment"):
            scope.update(
                remaining=assessment["remaining"],
                prior_results=dict(
                    results=read(run.dir, key)["evidence"]["results"],
                    assessment=assessment,
                ),
            )
        run.renewals[stage["search"]] = scope


def review_binding(step, target, report, lead):
    fields = [step, target, report]
    if lead is not None:
        fields.append(lead)
    return digest(encode(fields))


def refresh_citations(previous, report, public):
    """Identify earlier public links without importing the earlier assessment."""
    current = {source_key(r): r for r in report["hits"] if r.get("url")}
    inline = {source_key(r): r for r in public["leads"] if r.get("url")}
    titles = Counter(r.get("title") for r in current.values())
    citations = []
    for row in previous[:5]:
        if not row.get("url"):
            continue
        key = source_key(row)
        lead = inline.get(key, {})
        fresh = current.get(key, {})
        citation = dict(url=row["url"])
        title = row.get("title") or ""
        if title and title != lead.get("title"):
            citation["title"] = title
        latest = fresh.get("title")
        if latest and latest != title and latest != lead.get("title"):
            citation["current_title"] = latest
        # A short or shared title may not identify the subject. Use only
        # current public text for the same publication and version.
        name = latest or title
        if not lead and (len(name.split()) <= 4 or titles[name] > 1):
            body = fresh.get("passage", {}).get("review") or fresh.get("abstract")
            if body:
                citation["current_excerpt"] = novelty.excerpt(body, 240)
        citations.append(citation)
    return citations


def prepare(run, step, target, report):
    path = run.dir / f"literature-{step}.json"
    lead = None
    if getattr(run, "source_review", False) and step.startswith("before"):
        if target != run.selected:
            raise Pause("Mismatched source review target")
        lead = run.candidate_lead
    binding = review_binding(step, target, report, lead)
    if path.exists():
        body = read(run.dir, step)
        if (
            body["binding"] != binding
            or body["evidence"].get("candidate_lead") != lead
            or body["evidence"].get("source_review", 0)
            != int(getattr(run, "source_review", False))
        ):
            raise Pause("Changed literature inputs")
        return body["evidence"]
    if (run.dir / (step + ".json")).exists():
        raise Pause("Missing literature record")
    evidence = (
        knowledge.relevant(run, target, compact=report.get("inline_policy") == 4)
        if run.knowledge
        else dict(results=[], omitted=0, exact_matches=[])
    )
    modern = report.get("inline_policy") == 4
    if modern:
        public = novelty.summary(report, deduplicate=run.coordinated)
        evidence["results"].extend(passages.references(public))
        evidence["omitted"] += public.get("omitted_public", 0)
    if step.startswith("before") and target["identity"] in run.partial_results:
        evidence["scout_claims"] = run.partial_results[target["identity"]]
    evidence["comparison_policy"] = 3 if modern else 2
    if getattr(run, "source_review", False):
        evidence["source_review"] = 1
        if run.adaptive:
            evidence["plain_citations"] = 1
        if lead is not None:
            evidence["candidate_lead"] = lead
    for url in supplemental(run, step):
        evidence["results"].append(
            dict(
                id="source:" + digest(url)[:16], status="supplied_claim", statement=url
            )
        )
    if run.knowledge and isinstance(run.topic, str) and not run.cfg.automatic:
        used = 0
        for text in request_leads(run.topic, target):
            used += len(text)
            if used > 2000:
                evidence["omitted"] += 1
                continue
            evidence["results"].append(
                dict(
                    id="request:" + digest(text)[:16],
                    status="supplied_claim",
                    statement=text,
                )
            )
    if step.startswith(("before-evidence-", "refresh-evidence-")):
        prior = step.split("-")[0]
        earlier = run.records[prior]
        data = prooftrace.inputs(run.dir, prior, earlier.get("prompt_hash"))
        # A missing previously material source cannot disappear on a fresh search.
        old = data.get("prior_evidence", {}).get("results", [])
        supplied = {r["id"] for r in evidence["results"]}
        missing = [
            r["id"]
            for r in old
            if r["id"] not in supplied and r.get("status") == "public_claim"
        ]
        evidence["omitted"] += len(missing)
        evidence["recovery"] = dict(
            missing_public=missing,
            previous_limits=earlier["output"].get("limits", "")[:500],
            task="Check the additional sources against the original and resolve access, scope and date gaps. Leave material uncertainty unresolved only with an uncertain verdict.",
        )
    if not step.startswith("before"):
        # A disclosure first seen on renewal remains accountable at handoff.
        initial = last_snapshot(run) if modern else run.initial_review
        old = (
            read(run.dir, initial)
            if run.knowledge or (run.dir / f"literature-{initial}.json").exists()
            else dict(evidence=dict(results=[]), index={}, gaps=[], sources=[])
        )
        previous = run.records[initial]["output"]
        if "scout_claims" in old["evidence"]:
            evidence["scout_claims"] = old["evidence"]["scout_claims"]
        legacy = "reference" not in old
        now, then = index(report, legacy=legacy), old["index"]
        evidence["changes"] = dict(
            new_or_changed=[
                r.get("url")
                for r in report.get("hits", [])
                if then.get(source_key(r, legacy=legacy)) != digest(encode(r))
            ],
            missing_count=len(then.keys() - now.keys()),
            initial_gaps=old["gaps"],
            current_gaps=report.get("gaps", []),
            initial_limits=previous.get("limits", "")[:500],
            initial_sources=refresh_citations(old["sources"], report, public)
            if modern
            else [
                dict(url=s["url"], scope=s.get("scope_hint", "compare"))
                for s in old["sources"][:5]
                if s.get("url")
            ],
            earlier_comparison=(
                {
                    k: previous["assessment"][k]
                    for k in ("covered", "remaining", "conflicts")
                }
                if "assessment" in previous
                else previous["closest"][:700]
            ),
            retired_or_missing=sorted(
                {r["id"] for r in old["evidence"]["results"]}
                - {r["id"] for r in evidence["results"]}
            ),
        )
        if modern:
            changes = evidence["changes"]
            # Fresh reviewers see source identities and unresolved obligations,
            # never the previous reviewer's classification or conclusion.
            changes.pop("earlier_comparison")
            changes.pop("initial_limits")
            changes["persistent_gaps"] = sorted(set(old["gaps"]) & set(report["gaps"]))
        if report.get("inline_policy") == 3 and "reference" in old:
            changes = evidence["changes"]
            changes["persistent_gaps"] = sorted(set(old["gaps"]) & set(report["gaps"]))
            # Reuse citations, never an earlier verdict. Avoid sending private notes.
            checked = restore(run, initial, target)
            findings = checked.get("assessment", {}).get("additional", [])
            changes["earlier_findings"] = [
                dict(source=r["source"], effect=r["effect"])
                for r in findings[:5]
                if len(r["source"]) <= 300
            ]
    body = dict(
        binding=binding,
        reference=sources.reference(
            target["primary"],
            spec=report.get("spec") or novelty.plan(target["identity"]),
            statement=target["statement"],
        ),
        target=target,
        evidence=evidence,
        index=index(report),
        gaps=report.get("gaps", []),
        sources=[
            {
                "reference": sources.reference(r.get("url", "")),
                **{
                    k: r[k]
                    for k in (
                        "url",
                        "title",
                        "date",
                        "scope_hint",
                        "scope_comparison",
                        "part_comparison",
                    )
                    if k in r
                },
            }
            for r in report.get("hits", [])
        ],
    )
    write(path, dict(body=body, sha256=digest(encode(body))))
    return evidence


def review(run, step, frozen, **context):
    report = None
    if not run.cfg.demo and not run.provider:
        previous = run.novelty.get("topic")
        spec = novelty.target_spec(run, frozen)
        if step == "before" and previous and previous["spec"] == spec:
            # A version change requires a new screen, even with identical terms.
            requested = (
                sources.revision(run.topic) if isinstance(run.topic, str) else None
            )
            selected = sources.revision(frozen["primary"])
            if (
                requested
                and requested != selected
                and previous.get("inline_policy") in (3, 4)
            ):
                spec = dict(spec, revision=selected or "unversioned")
            else:
                report = previous
        if report is None:
            report = run.screen_sources(step, spec)
        if report["decision"] != "review":
            return decide(None, public=report)
        context["public_search"] = novelty.summary(report, deduplicate=run.coordinated)
    if (
        run.knowledge
        or supplemental(run, step)
        or passages.references(context.get("public_search", {}))
        or (run.dir / f"literature-{last_snapshot(run)}.json").exists()
        or (run.dir / f"literature-{step}.json").exists()
    ):
        context["prior_evidence"] = prepare(run, step, frozen, report or {})
    result = run.ask(step, "priority", target=frozen, **context)
    return decide(result, context.get("prior_evidence"), report)


def decide(result, evidence=None, public=None, *, audit=None):
    """The sole clearance gate. No I/O, current clock or mutable policy defaults."""
    if public is not None and public["decision"] != "review":
        if audit is not None:
            audit["blocker"] = "evidence"
        return dict(decision="uncertain", closest=novelty.reason(public))
    if result is None:
        raise ValueError("Missing independent literature review")
    checked = gate(result, evidence, audit=audit) if evidence is not None else result
    if public is not None and checked["decision"] == "clear":
        if public.get("inline_policy") == 4:
            problem = passages.check(
                novelty.summary(public, deduplicate=True),
                evidence,
                checked,
                audit,
                public,
            )
            if problem:
                if audit is not None:
                    audit.update(blocker="evidence", error=problem)
                return dict(checked, decision="uncertain", closest=problem)
        missing = novelty.missing_fallbacks(public, checked["search_log"])
        if missing:
            if audit is not None:
                audit["blocker"] = "evidence"
                audit["missing_fallbacks"] = missing
            return dict(
                checked,
                decision="uncertain",
                closest="Missing fallback searches for " + ", ".join(missing),
            )
    return checked


def replay(folder, step, packet, data, *, audit=None):
    """Verify the original inputs before applying the policy saved with the job."""
    persistence.validate(packet, step, role="priority")
    public = data.get("public_search")
    evidence = data.get("prior_evidence")
    report = {}
    if not data.get("target"):
        raise ValueError("Missing review target for " + step)
    if public is None and (folder / ("novelty-" + step + ".json")).exists():
        raise ValueError("Missing public evidence for " + step)
    if public is not None:
        path = folder / ("novelty-" + step + ".json")
        if step == "before" and not path.exists():
            path = folder / "novelty-topic.json"
        receipt = json.loads(path.read_text())
        report = receipt["result"]
        if (
            receipt["digest"] != digest(encode(report))
            or (
                report.get("inline_policy") in (3, 4)
                and public
                != novelty.summary(report, deduplicate="checked_sources" in public)
            )
            or public["gaps"] != report["gaps"]
            or public["decision"] != report["decision"]
        ):
            raise ValueError("Changed public evidence for " + step)
    policy = prooftrace.read(folder, "run").get("capabilities", {}).get("source_review")
    if policy != (evidence or {}).get("source_review"):
        raise ValueError("Changed source review policy for " + step)
    if policy and step.startswith("before") and not evidence.get("candidate_lead"):
        raise ValueError("Missing candidate lead for " + step)
    if evidence is not None or (folder / f"literature-{step}.json").exists():
        body = read(folder, step)
        if (
            body["evidence"] != evidence
            or body["target"] != data.get("target")
            or body["binding"]
            != review_binding(
                step, data["target"], report, body["evidence"].get("candidate_lead")
            )
        ):
            raise ValueError("Changed prior evidence for " + step)
    return decide(
        packet["output"], evidence, report if public is not None else None, audit=audit
    )


def clearance_epoch(run, step):
    """A reviewer cannot extend the freshness of the underlying registry results."""
    epoch = run.records[step]["epoch"]
    if not run.provider and not run.cfg.demo:
        path = run.dir / ("novelty-" + step + ".json")
        topic = run.dir / "novelty-topic.json"
        if step == run.initial_review and topic.exists():
            epoch = min(epoch, json.loads(topic.read_text())["epoch"])
        if path.exists() or step != "before" or not topic.exists():
            epoch = min(epoch, json.loads(path.read_text())["epoch"])
    return epoch


def restore(run, step, target):
    packet = run.records[step]
    data = prooftrace.inputs(run.dir, step, packet.get("prompt_hash"))
    if (
        data.get("target") != targets.freeze(target)
        or (run.knowledge and "prior_evidence" not in data)
        or (not run.provider and not run.cfg.demo and "public_search" not in data)
    ):
        raise Pause("Missing or mismatched literature inputs for " + step)
    return replay(run.dir, step, packet, data)


def comparison_replay(result, evidence, public, historical):
    """Counterfactual only. Never replace a historical decision or authorize work."""
    policy = evidence.get("comparison_policy", 1) if evidence is not None else 0
    record = dict(policy=policy, decision=historical["decision"])
    if policy == 1:
        current = decide(result, dict(evidence, comparison_policy=2), public)
        record["reevaluation"] = dict(policy=2, decision=current["decision"])
    return record
