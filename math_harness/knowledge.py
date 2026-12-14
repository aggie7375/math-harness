"""Root-local, explicitly attested results and evidence-bound independent verdicts."""

import hashlib
import json
import re

from math_harness import deductions, outcomes, scouting
from math_harness.runtime import Pause, digest, encode, lock, write

REQUIRED = {
    "id",
    "identity",
    "statement",
    "scope",
    "limitations",
    "source",
    "proof",
    "evidence",
    "status",
}
OPTIONAL = {
    "definitions",
    "dependencies",
    "methods",
    "lean_theorem",
    "verification_sha256",
}
LEVELS = ("formal", "independent", "published_claim")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")


def validate(item):
    if not isinstance(item, dict) or not REQUIRED <= item.keys() <= REQUIRED | OPTIONAL:
        raise ValueError("Invalid result fields. See docs/knowledge.md")
    if any(not isinstance(v, str) or not v.strip() for v in item.values()):
        raise ValueError("Expected nonempty result strings")
    if not KEY.fullmatch(item["id"]) or item["status"] not in LEVELS:
        raise ValueError("Invalid result id or attestation")
    if item["status"] == "formal" and not (
        item.get("lean_theorem")
        and re.fullmatch("[a-f0-9]{64}", item.get("verification_sha256", ""))
    ):
        raise ValueError("Formal references require a theorem and verification SHA-256")
    if len(encode(item)) > 3200:
        raise ValueError("Use a compact entry with exact scope and evidence references")


def read(root):
    path = root / "knowledge.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if (
        not isinstance(data, dict)
        or data.get("version") != 1
        or not isinstance(data.get("results"), dict)
    ):
        raise ValueError("Invalid knowledge library")
    for key, row in data["results"].items():
        if not isinstance(row, dict) or not isinstance(row.get("retired"), bool):
            raise ValueError("Invalid result record")
        validate(row["result"])
        if (
            key != row["result"]["id"]
            or digest(encode([row["result"], row["retired"]])) != row["sha256"]
        ):
            raise ValueError("Changed result evidence: " + key)
    return data["results"]


def update(root, item=None, retire=None, verification=None):
    if retire is None:
        validate(item)
        if item["status"] == "formal":
            if verification is None:
                raise ValueError(
                    "Supply the verification receipt with --verification-file"
                )
            hasher = hashlib.sha256()
            with verification.open("rb") as receipt:
                for block in iter(lambda: receipt.read(65536), b""):
                    hasher.update(block)
            if (
                not verification.stat().st_size
                or hasher.hexdigest() != item["verification_sha256"]
            ):
                raise ValueError("Verification receipt digest mismatch")
        elif verification is not None:
            raise ValueError("Only formal results use a verification file")
    root.mkdir(parents=True, exist_ok=True)
    with lock(root / "knowledge.lock"):
        rows = read(root)
        if retire is not None:
            if retire not in rows:
                raise ValueError("Unknown result")
            rows[retire]["retired"] = True
            rows[retire]["sha256"] = digest(encode([rows[retire]["result"], True]))
        else:
            key = item["id"]
            entry = dict(
                result=item, sha256=digest(encode([item, False])), retired=False
            )
            if rows.setdefault(key, entry) != entry:
                raise ValueError("Result IDs are immutable. Retire and use a new ID")
        write(root / "knowledge.json", dict(version=1, results=rows))
    return rows[retire if retire is not None else key]


def reviewed(run):
    """Only use the target of a reviewed handoff, never a loose note or alternative."""
    for sample in outcomes.samples(run.store):
        job, review = sample["job"], sample["feedback"]
        if (
            job == run.name
            or sample["status"] != "human_review"
            or review.get("verdict") != "verified"
            or not KEY.fullmatch(job)
        ):
            continue
        folder = run.cfg.home / job
        if (folder / "pause.json").exists():
            continue
        status = json.loads((folder / "status.json").read_text())
        evidence = status["evidence"]
        if (
            status["status"] != "human_review"
            or digest(encode(evidence)) != review["fingerprint"]
        ):
            raise Pause("Changed independent review evidence for " + job)
        step = status.get("initial_review", "before")
        if not KEY.fullmatch(step) or step not in evidence:
            raise Pause("Invalid review step")
        packet = json.loads((folder / (step + ".json")).read_text())
        if not packet.get("prompt_hash"):
            continue  # Old reviews without a bound statement require manual registration.
        message = (folder / (step + ".prompt.txt")).read_text()
        target = json.loads(message.rsplit("Input data\n", 1)[1])["target"]
        if (
            packet["role"] != "priority"
            or packet["output"]["decision"] != "clear"
            or digest(message) != packet["prompt_hash"]
            or target["identity"] != sample["target"]
            or digest(encode(packet["output"])) != evidence[step]
        ):
            raise Pause("Changed reviewed statement for " + job)
        # The evidence locator may be a private local path. Keep it out of prompts.
        integration = next(
            (key for key in evidence if re.fullmatch("root(-[0-9]+)?", key)), None
        )
        if not integration:
            continue
        handoff = json.loads((folder / (integration + ".json")).read_text())
        prompt = (folder / (integration + ".prompt.txt")).read_text()
        if (
            handoff["role"] != "integrate"
            or digest(prompt) != handoff.get("prompt_hash")
            or digest(encode(handoff["output"])) != evidence[integration]
        ):
            raise Pause("Changed reviewed handoff for " + job)
        inputs = json.loads(prompt.rsplit("Input data\n", 1)[1])
        draft = inputs["draft"]
        if (
            inputs["target"] != target
            or digest(encode(draft)) != inputs["draft_sha256"]
            or handoff["output"]["decision"] != "ready"
        ):
            raise Pause("Changed reviewed draft for " + job)
        yield dict(
            id="job:" + job,
            identity=target["identity"],
            source=target["primary"],
            statement=target["statement"],
            status="independent",
            evidence=review["fingerprint"],
            limitations="Only the reviewed answer to this question. Check direction and scope.",
            scope=draft["boundary"],
            conclusion=draft["claim"],
            proof=inputs["draft_sha256"],
        )


def relevant(run, target):
    text = " ".join(target.values())
    records = [
        r["result"] for r in read(run.cfg.home.parent).values() if not r["retired"]
    ]
    records.extend(reviewed(run))
    ranked = []
    for item in records:
        ref = item["identity"] + " " + item["source"]
        shared = deductions.terms(text) & deductions.terms(
            item["statement"] + " " + ref
        )
        exact = scouting.identity(item["identity"]) == scouting.identity(
            target["identity"]
        )
        same = (
            bool(deductions.source_ids(text) & deductions.source_ids(ref))
            or target["primary"] == item["source"]
        )
        if exact or same or len(shared) >= 2:
            ranked.append(
                ((exact, same, len(shared), item["status"] != "published_claim"), item)
            )
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    results = []
    used = 0
    for _, item in ranked:
        size = len(encode(item))
        if used + size <= 5400 and len(results) < 6:
            results.append(item)
            used += size
    return dict(
        results=results,
        omitted=len(ranked) - len(results),
        exact_matches=[
            r["id"]
            for r in results
            if scouting.identity(r["identity"]) == scouting.identity(target["identity"])
        ],
    )
