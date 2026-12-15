"""Identify the code and execution settings that actually produced new launches."""

from pathlib import Path

from math_harness.runtime import digest, encode


def revision():
    package = Path(__file__).resolve().parent
    root = package.parent
    paths = [
        *package.glob("*.py"),
        root / "harness.py",
        root / "replay.py",
        root / "resources/prior-art-venues.md",
    ]
    if not all(p.is_file() for p in paths):
        return None
    return digest(
        encode(
            {
                str(p.relative_to(root)): digest(p.read_text(encoding="utf8"))
                for p in paths
            }
        )
    )


def signature(config):
    # Hash paths, routes and topics locally. Never include their contents in a report.
    return digest(
        encode(
            {
                k: str(v) if isinstance(v, Path) else v
                for k, v in vars(config).items()
                if k not in ("root", "new_usage_window")
            }
        )
    )


def provenance(existing, job_calls, fresh, session):
    if not fresh:
        return existing
    if job_calls == fresh:
        return session
    if not existing or existing != session:
        return {"mixed_or_unknown": True}
    return session
