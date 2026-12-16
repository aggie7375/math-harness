"""Durable evidence storage, isolated agent processes and legacy runtime imports."""

import contextlib
import json
import os
import signal
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path

from math_harness import costs, deductions
from math_harness.accounting import RATES as RATES
from math_harness.accounting import charge as charge
from math_harness.budget import DISCOVERY_SQL as DISCOVERY_SQL
from math_harness.budget import Budget as Budget
from math_harness.common import (
    POLL_SECONDS,
    Pause,
    encode,
    stamp,
)
from math_harness.common import BudgetExhausted as BudgetExhausted
from math_harness.common import digest as digest
from math_harness.common import lock as lock
from math_harness.common import write as write


class Store:
    def __init__(self, home):
        home.mkdir(exist_ok=True, parents=True)
        self.path = home / "research.sqlite"
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS calls(
                id INTEGER PRIMARY KEY, campaign, job, step, role, model, started, duration,
                state, charged, input, cached, output, reserve, prompt_bytes);
            CREATE TABLE IF NOT EXISTS api_costs(
                ticket INTEGER PRIMARY KEY REFERENCES calls(id), snapshot TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS cost_holds(ticket INTEGER PRIMARY KEY REFERENCES calls(id),hold INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS leads(job,identity,display,source,reason,score,profile,epoch,PRIMARY KEY(job,identity));
            CREATE TABLE IF NOT EXISTS candidates(identity,job,area,epoch,body,checksum,PRIMARY KEY(identity,job));
            CREATE TABLE IF NOT EXISTS strategies(job,round,profile,area,policy,field,fresh,eligible,cleared,PRIMARY KEY(job,round));
            CREATE TABLE IF NOT EXISTS discoveries(job PRIMARY KEY,report);
            CREATE TABLE IF NOT EXISTS public_cache(key PRIMARY KEY,epoch,body,checksum);
            CREATE TABLE IF NOT EXISTS telemetry(ticket INTEGER PRIMARY KEY REFERENCES calls(id),details TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS limits(campaign PRIMARY KEY,tokens,cost_cap);
            CREATE INDEX IF NOT EXISTS by_campaign ON calls(campaign);
            CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5(job UNINDEXED,kind,title,body,source UNINDEXED);
            CREATE TABLE IF NOT EXISTS mail(job,sender,recipient,event,body,at);
            CREATE TABLE IF NOT EXISTS review_history(job,review TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS feedback(job PRIMARY KEY,review TEXT NOT NULL);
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
        words = (
            sorted(deductions.source_ids(query))
            + sorted(deductions.terms(query), key=lambda w: (-len(w), w))[:40]
        )
        if not words:
            return []
        q = " OR ".join('"' + w + '"' for w in words)
        found = []
        from math_harness import integrity

        checked = {}
        with self.db() as db:
            for r in db.execute(
                "SELECT job,kind,body,source,title FROM notes WHERE notes MATCH ? AND job!=? ORDER BY bm25(notes,0,1,0.25,2,0),rowid LIMIT 40",
                (q, omit),
            ):
                note = dict(r)
                if not deductions.relevant(query, note.pop("title")):
                    continue
                job = note["job"]
                if job not in checked:
                    checked[job] = integrity.reusable_notes(self.path.parent / job)
                if not checked[job]:
                    continue
                n = len(encode(note))
                if n <= limit and deductions.safe_note(self.path.parent, note):
                    found.append(note)
                    limit -= n
        return found

    def prior_launches(self, campaign, job, step):
        """Read only this assignment's ledger rows before a possible retry."""
        with self.db() as db:
            return [
                (state, json.loads(data or "{}").get("failure"))
                for state, data in db.execute(
                    "SELECT calls.state,telemetry.details FROM calls LEFT JOIN telemetry ON ticket=calls.id WHERE campaign=? AND job=? AND step=?",
                    (campaign, job, step),
                )
            ]

    def cost_rows(self, campaign=None):
        query = """SELECT calls.*, telemetry.details, api_costs.snapshot FROM calls
                   LEFT JOIN telemetry ON calls.id=telemetry.ticket
                   LEFT JOIN api_costs ON calls.id=api_costs.ticket"""
        params = ()
        if campaign is not None:
            query += " WHERE calls.campaign=?"
            params = (campaign,)
        with self.db() as db:
            return costs.attach(
                [dict(r) for r in db.execute(query + " ORDER BY calls.id", params)]
            )

    def report(self, campaign):
        rows = self.cost_rows(campaign)
        return dict(
            api_cost=costs.summary(rows),
            calls=len(rows),
            raw_tokens=sum((r["input"] or 0) + (r["output"] or 0) for r in rows),
            tokens_charged=sum(r["charged"] for r in rows),
            uncertain=sum(r["state"] != "measured" for r in rows),
            records=rows,
        )


def process(cmd, root, timeout, stdin="", env=None, monitor=None):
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
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired(cmd, timeout)
            try:
                stdout, stderr = p.communicate(
                    stdin, timeout=min(POLL_SECONDS, left) if monitor else left
                )
                break
            except subprocess.TimeoutExpired:
                if not monitor or time.monotonic() >= deadline:
                    raise
                stdin = None
                monitor()
    except BaseException as exc:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        partial, _ = p.communicate()
        if isinstance(exc, (Pause, subprocess.TimeoutExpired)):
            exc.partial_stdout = partial
        raise
    return p.returncode, stdout, stderr


def agent(prompt, schema, route, timeout, web, usage, monitor=None):
    """An external adapter speaks JSON on stdin/stdout. No model chooses an executable."""
    with tempfile.TemporaryDirectory(prefix="math-worker-") as tmp:
        root = Path(tmp)
        model = route.get("model")
        if "command" in route:
            req = encode(dict(prompt=prompt, schema=schema, model=model, web=web))
            rc, out, err = process(route["command"], root, timeout, req)
            try:
                data = json.loads(out)
                usage.update(costs.adapter_usage(data.get("usage", {})))
            finally:
                if rc:
                    raise Pause("Adapter failed: " + err[-350:])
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
        # Keep isolated workers focused on their assigned math and explicit evidence.
        for feature in ("memories", "plugins", "image_generation", "multi_agent_v2"):
            cmd += ["--disable", feature]
        for setting in (
            "skills.include_instructions=false",
            "skills.max_context_tokens=1",
            "memories.use_memories=false",
            "project_doc_max_bytes=0",
        ):
            cmd += ["-c", setting]
        if not web:
            cmd += ["-c", 'web_search="disabled"']
        if model:
            cmd += ["--model", model]
        if route.get("effort"):
            cmd += ["-c", "model_reasoning_effort=" + encode(route["effort"])]
        try:
            rc, out, err = process(cmd + ["-"], root, timeout, prompt, monitor=monitor)
        except (Pause, subprocess.TimeoutExpired) as exc:
            usage.update(costs.codex_usage(getattr(exc, "partial_stdout", ""), False))
            raise
        usage.update(costs.codex_usage(out, rc == 0))
        if not model and not usage.get("model") and usage.get("input_tokens"):
            from math_harness.meter import default_model

            if inferred := default_model():
                usage["model"] = inferred
                usage["inferred_model"] = True
        if rc:
            raise Pause("Codex failed: " + err[-350:])
        return json.loads((root / "reply.json").read_text())
