"""Durable budget, reusable evidence, and isolated agent processes."""

import contextlib
import fcntl
import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from math_harness import costs, deductions


class Pause(RuntimeError):
    """Stop dispatch without losing work or resetting a campaign budget."""


class BudgetExhausted(Pause):
    """A resource guard stopped the run. Preserve checkpoints for resume."""


# Keep the accounting rule identical for admission, reports and resume.
DISCOVERY_SQL = "(role IN ('scout','assessor','discovery_repair') OR (role='priority' AND step LIKE 'before%'))"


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


# Published standard Codex rates in credits per million tokens.
# A unit is the cost of one Astra output token. Round up once per call.
RATES = {
    "gpt-6.3-astra": (200, 10, 1000),
    "gpt-6.2-astra": (200, 10, 1000),
    "gpt-6.2-sol": (50, 2.5, 250),
}


def charge(usage, model):
    inp, cached, out = (
        usage.get(k, 0)
        for k in ("input_tokens", "cached_input_tokens", "output_tokens")
    )
    if model not in RATES:
        return inp + out
    normal, discount, output = RATES[model]
    # Rates use half-credit increments. Keep the ceiling exact even for large totals.
    cost = (
        (inp - cached) * int(2 * normal)
        + cached * int(2 * discount)
        + out * int(2 * output)
    )
    return (cost + 1999) // 2000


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


class Budget:
    def __init__(
        self,
        store,
        name,
        cap,
        tokens,
        seconds,
        parallel,
        timeout,
        usage_cap=None,
        raw=False,
        window_path=None,
        cost_cap=None,
    ):
        self.store, self.name, self.cap, self.tokens, self.parallel, self.timeout = (
            store,
            name,
            cap,
            tokens,
            parallel,
            timeout,
        )
        path = window_path or store.path.parent / (name + ".window.json")
        if path.exists() and usage_cap is None:
            raise Pause("Resume with the original --usage-cap")
        self.window = None
        if usage_cap is not None:
            from math_harness.meter import Window

            self.window = Window(path, usage_cap)
        self.raw = raw
        self.cost_cap = cost_cap
        with self.store.db() as db:
            self.start_ticket = db.execute(
                "SELECT coalesce(max(id),0) FROM calls"
            ).fetchone()[0]
            prior = db.execute(
                "SELECT tokens,cost_cap FROM limits WHERE campaign=?", (name,)
            ).fetchone()
            if prior:
                if prior["tokens"] is not None and tokens is None:
                    raise Pause("Keep --tokens on a guarded campaign")
                if prior["cost_cap"] is not None and cost_cap is None:
                    raise Pause("Keep --cost-cap on a guarded campaign")
        self.discovery_limit = None
        self.campaign_cap = None
        self.downstream = None
        self.proof_reserve = 0
        self.token_reserve = 0
        self.deadline = time.monotonic() + seconds if seconds is not None else None

    def remaining(self):
        if self.deadline is None:
            return self.timeout
        left = int(self.deadline - time.monotonic())
        if left < 1:
            raise BudgetExhausted("Wall clock limit reached")
        return min(left, self.timeout)

    def counts(self, db):
        return db.execute(
            f"""SELECT count(*),coalesce(sum(charged),0),
            coalesce(sum(CASE WHEN {DISCOVERY_SQL} THEN 1 ELSE 0 END),0)
            FROM calls WHERE campaign=?""",
            (self.name,),
        ).fetchone()

    def available(self, counts, discovery=False):
        total, _, used = counts
        limit = float("inf") if self.cap is None else self.cap
        if self.discovery_limit is None:
            return limit - total
        slots = self.discovery_limit - used if discovery else limit - (total - used)
        if discovery and limit - (total - used) < self.proof_reserve:
            return 0
        return (
            min(
                slots,
                self.campaign_cap - total - (self.proof_reserve if discovery else 0),
            )
            if self.campaign_cap
            else slots
        )

    def capacity(self, reserve, *, discovery=False):
        with self.store.db() as db:
            counts = self.counts(db)
        slots = self.available(counts, discovery)
        return (
            min(
                slots,
                (self.tokens - counts[1] - (self.token_reserve if discovery else 0))
                // reserve,
            )
            if self.tokens is not None
            else slots
        )

    def free(self):
        return self.capacity(1)

    def begin(self, job, step, role, model, message, reserve):
        if self.window:
            self.window.start(step)
        try:
            return self._reserve(job, step, role, model, message, reserve)
        except BaseException:
            if self.window:
                self.window.finish(step)
            raise

    def _reserve(self, job, step, role, model, message, reserve):
        self.remaining()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            counts = self.counts(db)
            used = counts[1]
            discovery = role in ("scout", "assessor", "discovery_repair") or (
                role == "priority" and step.startswith("before")
            )
            if self.available(counts, discovery) <= 0:
                if (
                    self.discovery_limit
                    and discovery
                    and counts[2] >= self.discovery_limit
                ):
                    raise BudgetExhausted("Discovery launch cap reached")
                raise BudgetExhausted("Campaign call cap reached")
            prior = db.execute(
                "SELECT tokens,cost_cap FROM limits WHERE campaign=?", (self.name,)
            ).fetchone()
            if prior and (
                (prior[0] is not None and self.tokens is None)
                or (prior[1] is not None and self.cost_cap is None)
            ):
                raise Pause("Cannot remove a saved campaign guard")
            if (
                self.tokens is not None
                and used + reserve + (self.token_reserve if discovery else 0)
                > self.tokens
            ):
                raise BudgetExhausted(
                    "Insufficient token allowance for another reservation"
                )
            if self.cost_cap is not None:
                try:
                    if db.execute(
                        "SELECT 1 FROM calls WHERE campaign=? AND state='pending' AND id<=?",
                        (self.name, self.start_ticket),
                    ).fetchone():
                        raise Pause(
                            "Incomplete launch from an earlier invocation prevents cost accounting"
                        )
                    hold = costs.reserve(
                        db,
                        self.name,
                        self.cost_cap,
                        model,
                        role,
                        reserve,
                        self.raw or model not in RATES,
                        role in ("scout", "priority", "referee"),
                        self.downstream(role, step) if self.downstream else 0,
                    )
                except ValueError as e:
                    if str(e).startswith("Cost cap reached"):
                        raise BudgetExhausted(str(e)) from e
                    raise Pause(str(e)) from e
            db.execute(
                "INSERT OR REPLACE INTO limits VALUES(?,?,?)",
                (self.name, self.tokens, self.cost_cap),
            )
            ticket = db.execute(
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
            if self.cost_cap is not None:
                db.execute("INSERT INTO cost_holds VALUES(?,?)", (ticket, hold))
            return ticket

    def end(
        self,
        ticket,
        start,
        usage,
        external=False,
        *,
        web=False,
        synthetic=False,
        failure=None,
        purpose=None,
    ):
        with self.store.db() as db:
            reserve, model, step = db.execute(
                "SELECT reserve, model, step FROM calls WHERE id=?", (ticket,)
            ).fetchone()
            keys = ("input_tokens", "cached_input_tokens", "output_tokens")
            inp, cache, out = (usage.get(k, 0) for k in keys)
            measured = (
                all(type(n) is int and n >= 0 for n in (inp, cache, out))
                and inp > 0
                and out > 0
                and cache <= inp
            )
            api_cost = costs.estimate(model, usage, web=web, synthetic=synthetic)
            db.execute(
                "INSERT INTO telemetry VALUES(?,?)",
                (
                    ticket,
                    encode(dict(costs.telemetry(usage, web, failure), purpose=purpose)),
                ),
            )
            db.execute(
                "INSERT INTO api_costs(ticket,snapshot) VALUES(?,?)",
                (ticket, encode(api_cost)),
            )
            db.execute(
                "UPDATE calls SET duration=?,state=?,charged=?,input=?,cached=?,output=? WHERE id=?",
                (
                    round(time.monotonic() - start, 3),
                    "measured" if measured else "unknown",
                    charge(usage, None if self.raw or external else model)
                    if measured
                    else reserve,
                    inp if measured else None,
                    cache if measured else None,
                    out if measured else None,
                    ticket,
                ),
            )
        if self.window:
            self.window.finish(step)
        return measured


POLL_SECONDS = 5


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
