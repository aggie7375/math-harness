"""Local proof history. Neither a vote on correctness nor a priority decision."""

import json
import re

from math_harness.runtime import digest, encode
from math_harness.search import proof

FIELDS = {
    "worker": ("source_inputs", "new_steps"),
    "referee": ("source_inputs",),
    "check": ("alternative_proof", "source_inputs", "new_steps"),
}
GUIDANCE = {
    "worker": "In source_inputs credit supplied ideas and known equations by source/locator. In new_steps distinguish what you added. Do not claim priority.",
    "synthesis": "Branches with complete proofs come first, simpler estimates first. Prefer the simplest sound proof with few prerequisites. Credit known equations and distinguish supplied ideas from new deductions.",
    "referee": "In source_inputs identify borrowed equations and lemmas by source/locator and check attribution.",
    "check": "Credit known equations in source_inputs. Identify your additions in new_steps. If your check yields a genuinely different complete proof, write it separately in alternative_proof, else none. Judge the exact draft on its own.",
    "priority": "Compare parameters and endpoints with the target. Reuse successful retrievals within this review. On a format failure change representation once. If a version URL fails check the printed version on a stable copy or journal copy, never assume equivalence. Mark such events format_retry or version_fallback in search_log. Keep required coverage and fresh checks.",
}
RISKS = {
    "coefficient inversion": r"lagrange|bürmann",
    "characteristic lift": r"lift(?:ing|ed)?\b|characteristic zero|p.adic",
    "negative powers": r"laurent|negative (?:powers|exponents)|\^\{?[-−]",
    "external result": r"theorem|lemma|corollary|https?://",
    "division": r"denominator|divid(?:e|ing)|division by",
    "case split": r"case [1-9]|case analysis",
}


def simplicity(proof):
    risks = [key for key, regex in RISKS.items() if re.search(regex, proof, re.I)]
    return dict(
        score=len(proof) + 400 * len(risks), characters=len(proof), risk_hints=risks
    )


def read(folder, name):
    path = folder / (name + ".json")
    return json.loads(path.read_text()) if path.exists() else {}


def inputs(folder, step, expected=None):
    path = folder / (step + ".prompt.txt")
    if not path.exists():
        return {}
    message = path.read_text()
    if expected and digest(message) != expected:
        raise ValueError("Changed prompt for " + step)
    return json.loads(message.rsplit("Input data\n", 1)[-1])


def proof_like(text):
    return bool(
        re.search(
            r"\b(?:thus|hence|therefore|gives|yields|implies|follows|proves|forces|vanishes)\b",
            text,
            re.I,
        )
        and (text.count("=") >= 2 or len(text) > 320)
    )


def build(folder, rows):
    status = read(folder, "status")
    evidence = status.get("evidence", {})
    draft = read(folder, "draft")
    pinned = digest(encode(draft)) if draft else None
    briefs = {}
    lineage = []
    candidates = []
    failures = set()
    alternatives = []
    packets = {}
    warnings = []
    quarantine = read(folder, "register").get("quarantine", {})
    for row in rows:
        step = row["step"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", step):
            raise ValueError("Invalid receipt name")
        packet = read(folder, step)
        if not packet or packet.get("ticket") != row["id"]:
            warnings.append(f"Ticket {row['id']} has no matching output")
            continue
        output = packet["output"]
        sha = digest(encode(output))
        if sha != packet["output_hash"] or evidence.get(step, sha) != sha:
            raise ValueError("Changed output for " + step)
        packets[step] = packet
        if packet.get("step") != step or packet.get("role") != row["role"]:
            raise ValueError("Mismatched receipt for " + step)
        if step in quarantine:
            continue
        context = inputs(folder, step, packet.get("prompt_hash"))
        if not context and not (folder / (step + ".prompt.txt")).exists():
            warnings.append(f"Missing prompt for ticket {row['id']}")
        role = row["role"]
        entry = dict(step=step, ticket=row["id"], role=role, output_hash=sha)
        if role in ("assessor", "scout", "discovery_repair"):
            for item in output.get("assessments", []) + output.get("candidates", []):
                if text := item.get("attack"):
                    briefs.setdefault(
                        digest(text),
                        dict(
                            origin=row["id"],
                            step=step,
                            proof_like=proof_like(text),
                            recipients=[],
                        ),
                    )
        if brief := context.get("attack_brief"):
            key = digest(brief)
            entry["brief_hash"] = key
            if key in briefs:
                briefs[key]["text"] = brief
            briefs.setdefault(
                key, dict(origin=None, proof_like=proof_like(brief), recipients=[])
            )["recipients"].append(row["id"])
        for field in ("source_inputs", "new_steps"):
            if field in output:
                entry[field] = output[field]
        if role == "priority":
            entry["prior_results"] = output.get("closest")
        if role == "worker":
            entry["branch_hash"] = digest(encode(proof(output)))
            entry["dependencies"] = [
                dict(node=k, hash=digest(encode(v)))
                for k, v in context.get("dependencies", {}).items()
            ]
            entry["shared_steps"] = [
                v.get("step")
                for v in context.get("provisional", [])
                if isinstance(v, dict)
            ]
        if "branches" in context:
            entry["branch_hashes"] = [digest(encode(v)) for v in context["branches"]]
        if "draft_sha256" in context:
            h = entry["draft_seen"] = context["draft_sha256"]
            if "draft" in context and digest(encode(context["draft"])) != h:
                raise ValueError("Changed review input for " + step)
            if role in ("check", "referee") and output.get("decision") != "pass":
                failures.add(h)
            if role == "check" and output.get("decision") == "pass":
                text = output.get("alternative_proof", "").strip()
                legacy = "alternative_proof" not in output
                if legacy and re.search(
                    r"independently (?:derived|proved)|alternative proof|different proof|second proof",
                    output.get("method", ""),
                    re.I,
                ):
                    text = output.get("reproduction", "").strip()
                if (
                    len(text) > 12
                    and text.lower() not in ("not applicable", "no alternative proof")
                    and text != context.get("draft", {}).get("proof")
                ):
                    alternatives.append(
                        dict(
                            step=step,
                            ticket=row["id"],
                            draft_seen=h,
                            proof=text,
                            legacy_inference=legacy,
                            status="unreviewed",
                            **simplicity(text),
                        )
                    )
        lineage.append(entry)
    nodes = read(folder, "tree").get("nodes", {})
    for n in nodes.values():
        if n.get("parent") or n["status"] != "candidate" or not n.get("history"):
            continue
        step = n["history"][-1]["step"]
        if step in quarantine or step not in packets:
            continue
        answer = proof(packets[step]["output"])
        h = digest(encode(answer))
        if h in failures or answer != n["answer"]:
            continue
        candidates.append(
            dict(
                step=step,
                ticket=packets[step]["ticket"],
                draft_hash=h,
                **simplicity(answer["proof"]),
            )
        )
    if (
        draft
        and pinned not in failures
        and any(e.get("draft_seen") == pinned for e in lineage)
    ):
        candidates.append(
            dict(step="draft", draft_hash=pinned, **simplicity(draft["proof"]))
        )
    for alt in alternatives:
        alt["same_draft"] = alt["draft_seen"] == pinned
        alt["referee_veto_or_failed_check"] = alt["draft_seen"] in failures
    if pinned and not any(e.get("draft_seen") == pinned for e in lineage):
        warnings.append("Saved draft has no matching review input in this ledger.")
    return dict(
        draft_sources=[
            e["ticket"]
            for e in lineage
            if pinned and pinned in (e.get("branch_hash"), e["output_hash"])
        ],
        draft_hash=pinned,
        briefs=briefs,
        lineage=lineage,
        ranking=sorted(candidates, key=lambda c: c["score"]),
        alternatives=alternatives,
        warnings=warnings,
    ), packets
