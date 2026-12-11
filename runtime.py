"""Durable budget, reusable evidence, and isolated agent processes."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import signal
import sqlite3
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


class Pause(RuntimeError):
    """Stop dispatch without losing work or resetting a campaign budget."""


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


class Store:
    def __init__(self, home):
        home.mkdir(exist_ok=True, parents=True)
        self.path = home / "research.sqlite"
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS calls(
                id INTEGER PRIMARY KEY, campaign, job, step, role, model, started, duration,
                state, charged, input, cached, output, reserve, prompt_bytes);
            CREATE INDEX IF NOT EXISTS by_campaign ON calls(campaign);
            CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5(job UNINDEXED,kind,title,body,source UNINDEXED);
            CREATE TABLE IF NOT EXISTS mail(job,sender,recipient,event,body,at);
            CREATE TABLE IF NOT EXISTS results(job PRIMARY KEY,subject,selector,plan,status,notes);
            CREATE TABLE IF NOT EXISTS ratings(task,area,policy,score,expense,PRIMARY KEY(task,area,policy));
            """)

    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.path, timeout=20)) as con:
            con.row_factory = sqlite3.Row
            with con:
                yield con

    def send(self, job, sender, recipient, event, body):
        with self.db() as db:
            db.execute(
                "INSERT INTO mail VALUES(?,?,?,?,?,?)",
                (job, sender, recipient, event, encode(body), stamp()),
            )

    def inbox(self, job, recipient=None):
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM mail WHERE job=? AND (? IS NULL OR recipient IN (?, '*')) ORDER BY rowid",
                    (job, recipient, recipient),
                )
            ]

    def remember(self, job, title, items):
        with self.db() as db:
            db.execute("DELETE FROM notes WHERE job=?", (job,))
            db.executemany(
                "INSERT INTO notes VALUES(?,?,?,?,?)",
                [(job, k, title, v, src) for k, v, src in items if v],
            )

    def recall(self, query, omit="", limit=2600):
        # Retain complete facts only, never truncate a quantifier or equation.
        words = list(
            dict.fromkeys(
                w.lower()
                for w in re.findall(r"\w{3,}", query)
                if w.lower()
                not in {
                    "the",
                    "for",
                    "and",
                    "are",
                    "that",
                    "with",
                    "from",
                    "this",
                    "which",
                    "there",
                    "every",
                }
            )
        )[:40]
        if not words:
            return []
        q = " OR ".join('"' + w + '"' for w in words)
        found = []
        with self.db() as db:
            for r in db.execute(
                "SELECT job,kind,body,source FROM notes WHERE notes MATCH ? AND job!=? ORDER BY bm25(notes,0,1,0.25,2,0),rowid LIMIT 40",
                (q, omit),
            ):
                n = len(encode(dict(r)))
                if n <= limit:
                    found.append(dict(r))
                    limit -= n
        return found

    def report(self, campaign):
        with self.db() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM calls WHERE campaign=? ORDER BY id", (campaign,)
                )
            ]
        return dict(
            calls=len(rows),
            tokens_charged=sum(r["charged"] for r in rows),
            uncertain=sum(r["state"] != "measured" for r in rows),
            records=rows,
        )


class Budget:
    def __init__(self, store, name, cap, tokens, seconds, parallel, timeout):
        self.store, self.name, self.cap, self.tokens, self.parallel, self.timeout = (
            store,
            name,
            cap,
            tokens,
            parallel,
            timeout,
        )
        self.deadline = time.monotonic() + seconds

    def remaining(self):
        left = int(self.deadline - time.monotonic())
        if left < 1:
            raise Pause("Wall clock limit reached")
        return min(left, self.timeout)

    def free(self):
        stats = self.store.report(self.name)
        return self.cap - stats["calls"]

    def capacity(self, reserve):
        stats = self.store.report(self.name)
        return min(
            self.cap - stats["calls"],
            (self.tokens - stats["tokens_charged"]) // reserve,
        )

    def begin(self, job, step, role, model, message, reserve):
        self.remaining()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            count, used = db.execute(
                "SELECT count(*),coalesce(sum(charged),0) FROM calls WHERE campaign=?",
                (self.name,),
            ).fetchone()
            if count >= self.cap:
                raise Pause("Campaign call cap reached")
            if used + reserve > self.tokens:
                raise Pause("Insufficient token allowance for another reservation")
            return db.execute(
                """INSERT INTO calls(campaign,job,step,role,model,started,state,charged,reserve,prompt_bytes)
                VALUES (?,?,?,?,?,?,'pending',?,?,?)""",
                (
                    self.name,
                    job,
                    step,
                    role,
                    model,
                    stamp(),
                    reserve,
                    reserve,
                    len(message.encode()),
                ),
            ).lastrowid

    def end(self, ticket, start, usage):
        with self.store.db() as db:
            reserve = db.execute(
                "SELECT reserve FROM calls WHERE id=?", (ticket,)
            ).fetchone()[0]
            keys = ("input_tokens", "cached_input_tokens", "output_tokens")
            inp, cache, out = (usage.get(k, 0) for k in keys)
            measured = (
                all(type(n) is int and n >= 0 for n in (inp, cache, out))
                and inp > 0
                and out > 0
                and cache <= inp
            )
            db.execute(
                "UPDATE calls SET duration=?,state=?,charged=?,input=?,cached=?,output=? WHERE id=?",
                (
                    round(time.monotonic() - start, 3),
                    "measured" if measured else "unknown",
                    inp + out if measured else reserve,
                    inp if measured else None,
                    cache if measured else None,
                    out if measured else None,
                    ticket,
                ),
            )
        return measured


def process(cmd, root, timeout, stdin="", env=None):
    p = subprocess.Popen(
        cmd,
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        start_new_session=True,
        env=env,
    )
    try:
        stdout, stderr = p.communicate(stdin, timeout=timeout)
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        raise
    return p.returncode, stdout, stderr


def agent(prompt, schema, route, timeout, web, usage):
    """An external adapter speaks JSON on stdin/stdout. No model chooses an executable."""
    with tempfile.TemporaryDirectory(prefix="math-worker-") as tmp:
        root = Path(tmp)
        model = route.get("model")
        if "command" in route:
            req = encode(dict(prompt=prompt, schema=schema, model=model, web=web))
            rc, out, err = process(route["command"], root, timeout, req)
            if rc:
                raise Pause("Adapter failed: " + err[-350:])
            data = json.loads(out)
            usage.update(data.get("usage", {}))
            return data["result"]
        write(root / "contract.json", schema)
        cmd = (
            ["codex"]
            + (["--search"] if web else [])
            + [
                "exec",
                "--skip-git-repo-check",
                "--ephemeral",
                "--ignore-user-config",
                "--sandbox",
                "read-only",
                "--disable",
                "multi_agent",
                "--disable",
                "apps",
                "--disable",
                "shell_tool",
                "--disable",
                "unified_exec",
                "--json",
                "--output-schema",
                "contract.json",
                "-o",
                "reply.json",
            ]
        )
        if not web:
            cmd += ["-c", 'web_search="disabled"']
        if model:
            cmd += ["--model", model]
        if route.get("effort"):
            cmd += ["-c", "model_reasoning_effort=" + encode(route["effort"])]
        rc, out, err = process(cmd + ["-"], root, timeout, prompt)
        for line in out.splitlines():
            try:
                packet = json.loads(line)
            except ValueError:
                continue
            if packet.get("type") == "turn.completed":
                for k, v in (packet.get("usage") or {}).items():
                    if isinstance(v, int):
                        usage[k] = usage.get(k, 0) + v
        if rc:
            raise Pause("Codex failed: " + err[-350:])
        return json.loads((root / "reply.json").read_text())
