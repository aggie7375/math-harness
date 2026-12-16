"""Bounded access to public Zenodo metadata and paper text. Never follow arbitrary links."""

import hashlib
import io
import json
import re
import subprocess
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote

from math_harness.sources import ZENODO as RECORD

ERRORS = (
    OSError,
    HTTPException,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
)


def description(attributes):
    entries = attributes.get("descriptions") or []
    abstracts = [d for d in entries if d.get("descriptionType") == "Abstract"]
    return " ".join(d["description"] for d in abstracts or entries)


def versions(attributes):
    numbers = set()
    for entry in attributes.get("relatedIdentifiers") or []:
        if entry.get("relationType") == "HasVersion":
            m = RECORD.fullmatch(entry.get("relatedIdentifier") or "")
            if m:
                numbers.add(m[1])
    return sorted(numbers, key=int, reverse=True)[:3]


def history(number, parent, fetch):
    """Only admit records that Zenodo identifies as siblings of this deposit."""
    raw = fetch("https://zenodo.org/api/records/" + number + "/versions", {"size": 3})
    records = json.loads(raw)["hits"]["hits"]
    ids = []
    for r in records[:3]:
        child = str(r["id"])
        if str(r.get("conceptrecid")) == parent and re.fullmatch(r"\d{1,14}", child):
            ids.append(child)
    if not ids:
        raise ValueError("unverified version history")
    return ids


def read_excerpt(raw):
    """Run the optional reader separately with bounded CPU, memory and output."""
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=6,
            env={},
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (
        proc.stdout.decode("utf-8", "replace").strip() if proc.returncode == 0 else ""
    )


def extract():
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(sys.stdin.buffer.read(4_000_001)))
    pages = []
    for i in range(min(3, len(reader.pages))):
        pages.append(" ".join(reader.pages[i].extract_text().split())[:3200])
    sys.stdout.buffer.write("\n".join(pages).encode("utf-8"))


def read_deposit(number, fetch, deadline=None, metadata_only=None):
    """Return metadata, verified PDF access and a compact, auditable retrieval trail."""
    if not re.fullmatch(r"\d{1,14}", number):
        raise ValueError("invalid record")
    base = "https://zenodo.org/records/" + number
    api = "https://zenodo.org/api/records/" + number
    log = dict(record=number, attempts=[])

    def request(label, url, parse):
        item = {"route": label}
        log["attempts"].append(item)
        if deadline and time.monotonic() + 8 >= deadline:
            item["error"] = "time budget"
            return None
        try:
            value = parse(fetch(url, {}))
            item["ok"] = True
            return value
        except HTTPError as e:
            item["error"] = f"HTTP {e.code}"
            e.close()
        except ERRORS as exc:
            item["failure_kind"] = (
                "format"
                if isinstance(
                    exc, (ValueError, KeyError, TypeError, AttributeError, IndexError)
                )
                else "transport"
            )
            item["error"] = "unavailable or invalid response"
        return None

    def record(raw):
        data = json.loads(raw)
        if str(data["id"]) != number or not data["metadata"]["title"]:
            raise ValueError("different deposit")
        return data

    def datacite(raw):
        data = json.loads(raw)["data"]
        if data["id"].lower() != "10.5281/zenodo." + number:
            raise ValueError("different DOI")
        a = data["attributes"]
        return dict(
            id=number,
            metadata=dict(
                title=a["titles"][0]["title"],
                description=description(a),
                publication_date=a.get("created"),
            ),
        )

    data = request("record API", api, record)
    if not data:
        data = request("JSON export", base + "/export/json", record)
    if not data:
        data = request(
            "DataCite DOI",
            "https://api.datacite.org/dois/10.5281/zenodo." + number,
            datacite,
        )
    if not data:
        log["error"] = "record unavailable"
        return log, None
    log["metadata"] = log["attempts"][-1]["route"]
    log["count"] = 1
    if metadata_only and metadata_only(data):
        log["pdf_skipped"] = "metadata sufficient for screening"
        return log, data
    files = data.get("files")
    if isinstance(files, dict):
        files = files.get("entries")
        if isinstance(files, dict):
            files = list(files.values())
    if not files:
        files = request(
            "file list", api + "/files", lambda raw: json.loads(raw)["entries"]
        )
    if not isinstance(files, list):
        log["error"] = "file list unavailable"
        return log, data
    # Only plain text attached to this exact deposit, never arbitrary outbound links.
    logs = {"attempts.md", "results.md", "research.md"}
    files.sort(
        key=lambda file: (
            str(file.get("key") or file.get("filename")).lower() not in logs
            if isinstance(file, dict)
            else True
        )
    )
    for file in files:
        if not isinstance(file, dict):
            continue
        name = file.get("key") or file.get("filename")
        if (
            not isinstance(name, str)
            or (not name.lower().endswith(".pdf") and name.lower() not in logs)
            or len(name) > 250
        ):
            continue
        access = file.get("access") or {}
        if (
            "/" in name
            or "\\" in name
            or not isinstance(access, dict)
            or access.get("hidden")
        ):
            continue
        if type(file.get("size")) is not int or not 0 < file["size"] <= 4_000_000:
            continue
        plain = name.lower() in logs
        if plain and file["size"] > 64000:
            continue
        key = quote(name, safe="")

        def verify(raw):
            if len(raw) != file["size"] or (
                not plain
                and (not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-2048:])
            ):
                raise ValueError("invalid PDF")
            if checksum := file.get("checksum"):
                alg, _, expected = checksum.partition(":")
                if (
                    alg not in ("md5", "sha256")
                    or hashlib.new(alg, raw, usedforsecurity=False).hexdigest()
                    != expected
                ):
                    raise ValueError("bad checksum")
            return raw

        for label, url in (
            ("file API", api + "/files/" + key + "/content"),
            ("public file", base + "/files/" + key),
        ):
            raw = request(label, url, verify)
            if raw is None:
                continue
            pdf = dict(url=url, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            if plain:
                log["document"] = dict(
                    pdf, name=name, excerpt=raw.decode("utf-8", "replace")
                )
                return log, data
            log["pdf"] = pdf
            excerpt = (
                read_excerpt(raw)
                if not deadline or time.monotonic() + 6 < deadline
                else ""
            )
            if excerpt:
                # Prefer the theorem statement over pages of proof details.
                match = re.search(
                    r"\b(?:main theorem|theorem|proposition|corollary)\s*[\dA-Z]",
                    excerpt,
                    re.I,
                )
                start = max(0, match.start() - 120) if match else 0
                pdf["excerpt"] = excerpt[start : start + 3200]
                pdf["offset"] = start
            else:
                pdf["text_unavailable"] = True
            return log, data
        break
    log["error"] = "no accessible PDF within the size limit"
    return log, data


if __name__ == "__main__":
    extract()
