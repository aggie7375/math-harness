"""Local proof history. Neither a vote on correctness nor a priority decision."""

import json
import re

from math_harness import persistence
from math_harness.common import digest, encode, proof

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


MACHINERY = {
    "analytic limit": r"convergen|dominated|limsup|asymptotic",
    "formal series": r"formal (?:power |laurent )?series|coefficient extraction",
    "choice": r"zorn|axiom of choice|compactness",
    "computation": r"exhaustive|computer.assisted|brute.force",
}


def simplicity(proof, known=None):
    risks = [key for key, regex in RISKS.items() if re.search(regex, proof, re.I)]
    data = dict(
        score=len(proof) + 400 * len(risks), characters=len(proof), risk_hints=risks
    )
    if known is None:
        return data
    # A quoted declaration is a possible dependency, never proof of availability.
    reusable = sorted(
        {
            name
            for name in known
            if re.search(r"(?<![\w.])" + re.escape(name) + r"(?!\w)", proof)
        }
    )
    machinery = [
        name for name, pattern in MACHINERY.items() if re.search(pattern, proof, re.I)
    ]
    lemmas = len(re.findall(r"(?im)^\s*(?:[-*#]\s*)?(?:lemma|claim|sublemma)\b", proof))
    citations = set(
        re.findall(
            r"(?i)\b(?:theorem|proposition|corollary|lemma)\s+[\w.]+|https?://\S+",
            proof,
        )
    )
    external = len(citations)
    matched = sum(
        citation.split()[-1].rstrip(".") in reusable for citation in citations
    )
    burden = 200 * len(machinery) + 100 * lemmas + 150 * (external - matched)
    data.update(
        score=data["score"] + burden,
        formalization=dict(
            machinery=machinery,
            lemmas=lemmas,
            external_references=external,
            available_names=reusable,
            extra_cost=burden,
        ),
    )
    return data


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


def build(folder, rows, *, pending=None):
    graph = read(folder, "obligations")
    if graph and digest(encode(graph["data"])) != graph["sha256"]:
        raise ValueError("Changed obligation graph")
    known = graph["data"]["formal_inputs"] if graph else None
    status = pending if pending is not None else read(folder, "status")
    if (
        status.get("obligations_sha256")
        and (pending is not None or not (folder / "pause.json").exists())
        and (
            not graph
            or digest((folder / "obligations.json").read_text())
            != status["obligations_sha256"]
        )
    ):
        raise ValueError("Missing or changed obligation evidence")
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
        try:
            persistence.validate(
                packet,
                step,
                role=row["role"],
                expected=evidence.get(step, packet.get("output_hash")),
            )
        except ValueError as exc:
            raise ValueError("Changed output for " + step) from exc
        output, sha = packet["output"], packet["output_hash"]
        packets[step] = packet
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
        lead = context.get("prior_evidence", {}).get("candidate_lead", {})
        if brief := context.get("attack_brief") or lead.get("attack"):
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
                            **simplicity(text, known),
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
                **simplicity(answer["proof"], known),
            )
        )
    if (
        draft
        and pinned not in failures
        and any(e.get("draft_seen") == pinned for e in lineage)
    ):
        candidates.append(
            dict(step="draft", draft_hash=pinned, **simplicity(draft["proof"], known))
        )
    for alt in alternatives:
        alt["same_draft"] = alt["draft_seen"] == pinned
        alt["referee_veto_or_failed_check"] = alt["draft_seen"] in failures
    if pinned and not any(e.get("draft_seen") == pinned for e in lineage):
        warnings.append("Saved draft has no matching review input in this ledger.")
    planning = {}
    if graph:
        from math_harness.planning import signature

        for alt in alternatives:
            alt["review_recommended"] = bool(
                alt["same_draft"]
                and not alt["referee_veto_or_failed_check"]
                and alt["score"] < simplicity(draft["proof"], known)["score"]
            )
        data = graph["data"]
        for step, item in data["steps"].items():
            if step not in packets or packets[step]["output_hash"] != item["sha256"]:
                raise ValueError("Unbound obligation evidence: " + step)
        planning = dict(
            opening=data["opening"],
            guided_root=data["guided_root"],
            obligations=data["obligations"],
            independent=[
                a["step"]
                for a in data["assignments"]
                if a["mode"] == "independent" and a["step"] in packets
            ],
            overlaps=data["overlaps"],
            lemma_tasks=sum(bool(n["children"]) for n in data["tasks"].values()),
            reductions=len(
                {
                    signature(item["reduction"])
                    for item in data["steps"].values()
                    if item["reduction"].lower() != "none"
                }
            ),
        )
    return dict(
        **({"planning": planning} if graph else {}),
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
