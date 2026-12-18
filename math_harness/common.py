"""Shared serialization, locking, interruption and worker utilities."""

import contextlib
import fcntl
import hashlib
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import groupby

POLL_SECONDS = 5


class Pause(RuntimeError):
    """Stop dispatch without losing work or resetting a campaign budget."""


class BudgetExhausted(Pause):
    """A resource guard stopped the run. Preserve checkpoints for resume."""


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def write(path, value):
    tmp = path.with_name("." + uuid.uuid4().hex)
    tmp.write_text(value if isinstance(value, str) else encode(value), encoding="utf8")
    os.replace(tmp, path)


def stamp():
    return datetime.now(timezone.utc).isoformat()


@contextlib.contextmanager
def lock(path):
    with path.open("a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Pause("Active reservation: " + path.name) from None
        yield


def proof(answer):
    return {
        k: answer[k]
        for k in ("decision", "claim", "proof", "checks", "boundary", "next_step")
    }


def repeated(values):
    """Lossless adjacent runs, including multiplicity, order and JSON types."""
    return [
        [sum(1 for _ in group), json.loads(value)]
        for value, group in groupby(values, encode)
    ]


def compact(items, limit):
    """Pack only whole optional items. Mandatory facts never use this path."""
    packed = []
    for item in items:
        cost = len(encode(item))
        if cost <= limit:
            packed.append(item)
            limit -= cost
    return packed


def parallel(actions, width):
    with ThreadPoolExecutor(max_workers=width) as pool:
        jobs = [pool.submit(f) for f in actions]
        return [f.result() for f in jobs]
