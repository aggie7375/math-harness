"""Five-hour Codex account limits. No prompts or credentials are sent to the meter."""

import contextlib
import json
import math
import os
import select
import subprocess
import tempfile
import threading
import time
from functools import lru_cache

from math_harness.common import (
    POLL_SECONDS,
    BudgetExhausted,
    Pause,
    encode,
    stamp,
    write,
)

RESET_JITTER_SECONDS = 2


def _read(method, params):
    """Read metadata over the local app-server protocol, without starting a turn."""
    deadline = time.monotonic() + 12
    with (
        tempfile.TemporaryDirectory() as directory,
        subprocess.Popen(
            ["codex", "app-server", "--listen", "stdio://"],
            cwd=directory,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as server,
    ):
        pending = b""

        def rpc(method, params, number=None):
            nonlocal pending
            request = dict(jsonrpc="2.0", method=method, params=params)
            if number is not None:
                request["id"] = number
            server.stdin.write((encode(request) + "\n").encode())
            server.stdin.flush()
            if number is None:
                return
            while time.monotonic() < deadline:
                if b"\n" not in pending:
                    if not select.select(
                        [server.stdout], [], [], max(0, deadline - time.monotonic())
                    )[0]:
                        break
                    block = os.read(server.stdout.fileno(), 65536)
                    if not block or len(pending) > 2**20:
                        break
                    pending += block
                    continue
                line, pending = pending.split(b"\n", 1)
                packet = json.loads(line)
                if packet.get("id") == number:
                    return packet["result"]
            raise Pause("No timely response from Codex usage meter")

        try:
            rpc(
                "initialize",
                {"clientInfo": {"name": "math_harness", "version": "1.0"}},
                1,
            )
            rpc("initialized", {})
            return rpc(method, params, 2)
        finally:
            with contextlib.suppress(ProcessLookupError):
                server.kill()


def read_window():
    """Read just the Codex primary window."""
    result = _read("account/rateLimits/read", {})
    entry = (result.get("rateLimitsByLimitId") or {}).get("codex") or result[
        "rateLimits"
    ]
    if entry.get("limitId") not in (None, "codex"):
        raise Pause("Wrong Codex usage bucket")
    return entry["primary"]


@lru_cache(maxsize=1)
def default_model():
    """Best-effort pricing hint when exec does not identify its model."""
    try:
        models = _read("model/list", {"limit": 100})["data"]
        return next(
            (
                m["id"]
                for m in models
                if m.get("isDefault") and isinstance(m.get("id"), str)
            ),
            None,
        )
    except (
        Pause,
        OSError,
        KeyError,
        AttributeError,
        ValueError,
        TypeError,
        subprocess.SubprocessError,
    ):
        return None


def sample():
    """A measurement failure must never become an implicit spending guard."""
    try:
        r = read_window()
        if type(r["resetsAt"]) is not int or r["resetsAt"] <= time.time():
            return dict(utc=stamp())
        return dict(
            utc=stamp(),
            used=r["usedPercent"],
            reset=r["resetsAt"],
            minutes=r["windowDurationMins"],
        )
    except (
        Pause,
        OSError,
        KeyError,
        AttributeError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        return dict(utc=stamp())


def measurement(before, after):
    readings = [before, after]
    reason = None
    if any(
        r.get("minutes") != 300
        or type(r.get("reset")) is not int
        or type(r.get("used")) not in (int, float)
        or not 0 <= r["used"] <= 100
        for r in readings
    ):
        reason = "unavailable"
    elif before["reset"] != after["reset"] or after["used"] < before["used"]:
        reason = "window_changed"
    elif after["used"] == 100:
        reason = "saturated"
    return dict(
        before=before,
        after=after,
        reason=reason,
        used_points=None if reason else round(after["used"] - before["used"], 4),
    )


def guarded(window):
    data = window.data
    samples = data["samples"]

    def point(index):
        if not samples:
            return {}
        return dict(**samples[index], minutes=300, reset=data["resets_at"])

    result = measurement(point(0), point(-1))
    if window.error and result["reason"] != "saturated":
        result.update(reason="meter_error", used_points=None)
    return result


class Window:
    """Serialize samples across sibling workers. Persist the original baseline on resume."""

    def __init__(self, path, cap):
        self.path = path
        self.lock = threading.Lock()
        self.active = set()
        self.last = 0
        self.error = None
        self.data = (
            json.loads(path.read_text()) if path.exists() else dict(cap=cap, samples=[])
        )
        if self.data["cap"] != cap:
            raise Pause("Resume with the original --usage-cap or start a new campaign")

    def request_new_window(self):
        """An explicit restart can authorize one subsequent window, never roll over automatically."""
        previous = self.data
        if not previous.get("samples") or previous["resets_at"] > time.time():
            raise Pause("A prior expired five-hour baseline is required")
        history = previous.get("previous_windows", [])
        self.data = dict(
            cap=previous["cap"],
            samples=[],
            previous_windows=[
                *history,
                {k: v for k, v in previous.items() if k != "previous_windows"},
            ],
        )

    def _reading(self, event, required):
        """Confirm one inconsistent reading without moving the saved window."""
        d = self.data
        for attempt in range(2):
            r = read_window()
            used, reset, minutes = (
                r.get("usedPercent"),
                r.get("resetsAt"),
                r.get("windowDurationMins"),
            )
            now = time.time()
            retry = False
            if (
                minutes != 300
                or type(used) not in (int, float)
                or not 0 <= used <= 100
                or type(reset) is not int
            ):
                reason = "Invalid Codex five-hour meter reading"
            elif reset <= now or (d["samples"] and d["resets_at"] <= now):
                reason = "Expired Codex five-hour window"
            elif not d["samples"]:
                return used, reset
            elif abs(reset - d["resets_at"]) > RESET_JITTER_SECONDS:
                reason = "Codex five-hour reset timestamp changed"
                retry = True
            elif used < d["latest"]:
                reason = "Codex five-hour usage decreased"
                retry = True
            else:
                return used, reset

            # Never store the account response or mix rejected data into usage.
            rejection = dict(utc=stamp(), event=event, reason=reason)
            for key, value in (("used", used), ("reset", reset), ("minutes", minutes)):
                if type(value) is int or (
                    type(value) is float and math.isfinite(value)
                ):
                    rejection[key] = value
            d.setdefault("rejected", []).append(rejection)
            write(self.path, d)
            if (
                attempt
                or not retry
                or max(used, d["latest"]) >= d["ceiling"] - 1
                or (d["ceiling"] - max(used, d["latest"]) < required)
            ):
                raise Pause(
                    reason
                    + ". Preserve the saved baseline and check the campaign's resume instructions."
                )

    def _sample(self, event, required=0):
        if self.error:
            raise Pause(self.error)
        try:
            used, reset = self._reading(event, required)
            d = self.data
            if not d["samples"]:
                d.update(
                    baseline=used, resets_at=reset, ceiling=min(100, used + d["cap"])
                )
            d.update(
                latest=used,
                used_points=None if used == 100 else round(used - d["baseline"], 4),
            )
            d["samples"].append(
                dict(utc=stamp(), event=event, used=used, observed_reset=reset)
            )
            write(self.path, d)
            self.last = time.monotonic()
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OSError,
            Pause,
            subprocess.SubprocessError,
        ) as exc:
            self.error = (
                str(exc)
                if isinstance(exc, Pause)
                else "Cannot verify Codex five-hour usage"
            )
            raise Pause(self.error) from exc
        return d["ceiling"] - used

    def start(self, step):
        with self.lock:
            # Leave one point for reporting lag and a point for each concurrent call.
            required = 2 + len(self.active)
            if self._sample("before " + step, required) < required:
                raise BudgetExhausted("Five-hour usage cap has insufficient headroom")
            self.active.add(step)

    def poll(self):
        with self.lock:
            if self.error:
                raise Pause(self.error)
            if time.monotonic() - self.last >= POLL_SECONDS:
                self._sample("active")
            if self.data["latest"] >= self.data["ceiling"] - 1:
                raise BudgetExhausted(
                    "Stopping active worker near the five-hour usage cap"
                )

    def finish(self, step):
        with self.lock:
            self.active.discard(step)
            # Save completed work before propagating any telemetry failure.
            with contextlib.suppress(Pause):
                self._sample("after " + step)
