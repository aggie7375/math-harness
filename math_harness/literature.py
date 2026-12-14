"""Reproducible inputs and scope decisions for independent literature reviews."""

import json
import re

from math_harness import knowledge, profiles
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


def gate(result, evidence):
    if result["decision"] != "clear":
        return result
    assessment = result.get("assessment")
    ids = {row["id"] for row in evidence["results"]}
    if evidence["omitted"]:
        reason = "Relevant results exceed the evidence window. Review omitted sources."
    elif evidence.get("changes", {}).get("retired_or_missing"):
        reason = "Previously supplied result retired or missing. Reassess dependencies."
    elif evidence.get("exact_matches"):
        reason = "A local result cites this exact identity. Resolve the scope or version conflict."
    elif assessment is None:
        if not ids:
            return result  # legacy adapter without relevant local records
        reason = "Missing assessment of supplied results."
    elif (
        assessment["coverage"] in ("full", "uncertain")
        or assessment["conflicts"].strip().lower() != "none"
    ):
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
        reason = "Covered clauses inconsistent with coverage."
    elif assessment["remaining"].strip().lower() in ("none", "unknown", "n/a") or (
        assessment["coverage"] == "partial"
        and assessment["covered"].strip().lower() == "none"
    ):
        reason = "Missing covered or outstanding obligations."
    elif any(
        c["effect"] not in {"partial", "unrelated"}
        or (c["effect"] == "partial" and assessment["coverage"] != "partial")
        for c in assessment["comparisons"]
    ):
        reason = "Prior-result scope conflicts with clearance."
    elif len(ids) != len(assessment["comparisons"]) or ids != {
        c["id"]
        for c in assessment["comparisons"]
        if c["implication"].strip().lower() not in ("none", "unknown", "n/a")
    }:
        reason = "Uncompared prior result."
    else:
        return result
    return dict(result, decision="uncertain", closest=reason)


def source_key(row):
    return digest(encode([row.get("url"), row.get("title")]))


def index(report):
    """Compare all retained hits, even when only five abstracts fit the prompt."""
    return {source_key(r): digest(encode(r)) for r in report.get("hits", [])}


def read(folder, step):
    data = json.loads((folder / f"literature-{step}.json").read_text())
    if digest(encode(data["body"])) != data["sha256"]:
        raise Pause("Changed literature record: " + step)
    return data["body"]


def prepare(run, step, target, report):
    path = run.dir / f"literature-{step}.json"
    binding = digest(encode([step, target, report]))
    if path.exists():
        body = read(run.dir, step)
        if body["binding"] != binding:
            raise Pause("Changed literature inputs")
        return body["evidence"]
    if (run.dir / (step + ".json")).exists():
        raise Pause("Missing literature record")
    evidence = knowledge.relevant(run, target)
    if step.startswith("before") and target["identity"] in run.partial_results:
        evidence["scout_claims"] = run.partial_results[target["identity"]]
    # Retain user-supplied references separately from the scout's attack brief.
    if isinstance(run.topic, str) and not run.cfg.automatic:
        references = [
            s
            for s in re.split(r"(?<=[.!?])\s+|\n", run.topic)
            if re.search(
                r"\b(?:verified|previously proved|already proved|known theorem|published proof)\b",
                s,
                re.I,
            )
        ]
        if references:
            text = " ".join(references)
            if len(text) <= 2000:
                evidence["results"].append(
                    dict(id="request:prior", status="supplied_claim", statement=text)
                )
            else:
                evidence["omitted"] += 1
    if not step.startswith("before"):
        initial = run.initial_review
        old = read(run.dir, initial)
        previous = run.records[initial]["output"]
        if "scout_claims" in old["evidence"]:
            evidence["scout_claims"] = old["evidence"]["scout_claims"]
        now, then = index(report), old["index"]
        evidence["changes"] = dict(
            new_or_changed=[
                r.get("url")
                for r in report.get("hits", [])
                if then.get(source_key(r)) != digest(encode(r))
            ],
            missing_count=len(then.keys() - now.keys()),
            initial_gaps=old["gaps"],
            current_gaps=report.get("gaps", []),
            initial_limits=previous["limits"][:500],
            initial_sources=[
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
    body = dict(
        binding=binding,
        target=target,
        evidence=evidence,
        index=index(report),
        gaps=report.get("gaps", []),
        sources=[
            {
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
            }
            for r in report.get("hits", [])
        ],
    )
    write(path, dict(body=body, sha256=digest(encode(body))))
    return evidence
