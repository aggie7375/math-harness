"""Root-local, explicitly attested results and evidence-bound independent verdicts."""

import hashlib
import json
import re

from math_harness import deductions, outcomes, sources
from math_harness.runtime import digest, encode, lock, write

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
    samples = list(outcomes.samples(run.store, reviewed_only=True))
    disputed = {
        sources.identity(s["target"])
        for s in samples
        if s["status"] == "human_review"
        and s["feedback"].get("verdict") == "unsuccessful"
    }
    for sample in samples:
        job, review = sample["job"], sample["feedback"]
        if (
            job == run.name
            or sources.identity(sample["target"]) in disputed
            or sample["status"] != "human_review"
            or review.get("verdict") != "verified"
            or not KEY.fullmatch(job)
        ):
            continue
        selected = sample["selected"]
        target, draft = selected["target"], selected["draft"]
        yield dict(
            id="job:" + job,
            identity=target["identity"],
            source=target["primary"],
            statement=target["statement"],
            status="independent",
            evidence=review["binding"],
            limitations="Only the reviewed answer to this question. Check direction and scope.",
            scope=draft["boundary"],
            conclusion=draft["claim"],
            proof=selected["draft_sha256"],
        )


def relevant(run, target, *, compact=False):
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
        exact = sources.identity(item["identity"]) == sources.identity(
            target["identity"]
        )
        same = (
            bool(deductions.source_ids(text) & deductions.source_ids(ref))
            or sources.publication(target["primary"])[0]
            == sources.publication(item["source"])[0]
        )
        if exact or same or len(shared) >= 2:
            ranked.append(
                ((exact, same, len(shared), item["status"] != "published_claim"), item)
            )
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    if compact and (
        len(ranked) > 6 or sum(len(encode(item)) for _, item in ranked) > 5400
    ):
        # Keep each immutable ID, assertion, scope and limitation. Omit ancillary
        # method notes first, never silently drop a claim to permit clearance.
        ranked = [
            (
                rank,
                {
                    k: v
                    for k, v in item.items()
                    if k
                    not in (
                        "methods",
                        "proof",
                        "evidence",
                        "verification_sha256",
                        "lean_theorem",
                    )
                },
            )
            for rank, item in ranked
        ]
    results = []
    used = 0
    for _, item in ranked:
        size = len(encode(item))
        if used + size <= 5400 and (compact or len(results) < 6):
            results.append(item)
            used += size
    return dict(
        results=results,
        omitted=len(ranked) - len(results),
        exact_matches=[
            r["id"]
            for r in results
            if sources.identity(r["identity"]) == sources.identity(target["identity"])
        ],
    )
