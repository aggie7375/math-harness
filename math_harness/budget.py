"""Plan actions and reserve pending launches against the shared campaign ledger."""

import time

from math_harness import costs
from math_harness.accounting import RATES, settle
from math_harness.common import BudgetExhausted, Pause, stamp

# Keep the accounting rule identical for admission, reports and resume.
DISCOVERY_SQL = "(role IN ('scout','assessor','discovery_repair') OR (role='priority' AND step LIKE 'before%'))"


def hold(cfg, role, key=None):
    model = cfg.route(role, key).get("model")
    return costs.reservation(
        model,
        cfg.reserve,
        cfg.raw_tokens or model not in RATES,
        role in ("referee", "priority", "scout"),
    )


WRITTEN = ("referee", "check", "priority", "integrate")
DISCOVERY = ("scout", "assessor", "discovery_repair")


def discovery_call(role, step):
    return role in DISCOVERY or role == "priority" and step.startswith("before")


def controls(cfg):
    return dict(
        account="guarded"
        if cfg.usage_cap
        else "measured only"
        if cfg.measure_usage
        else "off",
        usage_cap_points=cfg.usage_cap,
        pricing="guarded" if cfg.cost_cap else "estimated only",
        proof_path_calls=len(proof_path(cfg)),
        review_calls=len(tail(cfg, "worker")),
        solver_limit=None if cfg.until_solved else cfg.search + cfg.adaptive_extra,
    )


def formal(cfg):
    if cfg.lean_modules:
        return ("specification", "equivalence", "development", "equivalence")
    return ("formal", "equivalence") if cfg.lean else ()


def proof_path(cfg):
    return (
        (("worker", None),)
        + ((("worker", "blind"),) if cfg.blind else ())
        + tail(cfg, "worker")
    )


def tail(cfg, role, step=""):
    """Remaining mandatory route holds, shared by slot and dollar calculations."""
    lean = formal(cfg)
    if role == "priority" and step.startswith("renew-bounded-"):
        return (("worker", None),) + tail(cfg, "worker")
    if cfg.automatic and discovery_call(role, step):
        return (() if role == "priority" else (("priority", None),)) + proof_path(cfg)
    if role in ("worker", "synthesis", "solve"):
        roles = WRITTEN + lean
    elif role in ("referee", "check", "integrate") or (
        role == "priority" and step.startswith("refresh")
    ):
        roles = WRITTEN[WRITTEN.index(role) + 1 :] + lean
    elif role == "specification":
        roles = lean[1:]
    elif step == "lean-spec-check":
        roles = lean[2:]
    elif role in ("formal", "development", "lean_patch"):
        roles = ("equivalence",)
    else:
        roles = ()
    return tuple((key, None) for key in roles)


def downstream(cfg, role, step):
    return sum(hold(cfg, r, key) for r, key in tail(cfg, role, step))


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
        self.cfg = None
        self.discovery_limit = None
        self.campaign_cap = None
        self.downstream = None
        self.proof_reserve = 0
        self.token_reserve = 0
        self.deadline = time.monotonic() + seconds if seconds is not None else None

    def configure(self, cfg, *, investigation=False):
        """Standalone ledger clients reserve individual calls until bound to a Run."""
        self.cfg = cfg
        self.discovery_limit = cfg.discovery_cap
        self.campaign_cap = cfg.campaign_cap
        self.downstream = cfg.downstream if investigation else None
        self.proof_reserve = len(proof_path(cfg)) if cfg.automatic else 0
        self.token_reserve = cfg.reserve * self.proof_reserve

    @property
    def review_reserve(self):
        return len(tail(self.cfg, "worker"))

    def _reserve_calls(self, role, step):
        if self.cfg.automatic and discovery_call(role, step):
            # The split discovery pool already protects the entire proof path.
            return 2 if role == "scout" else 0
        return len(tail(self.cfg, role, step))

    def _reserve_cost(self, role, step):
        price = (self.downstream or self.cfg.downstream)(role, step)
        if self.cfg.automatic and role == "scout":
            # Initial clearance is in the tail. A fresh round also needs assessment.
            price += hold(self.cfg, "assessor")
        return price

    def slots(self, role="worker", step=""):
        """Capacity before route prices."""
        discovery = self.cfg.automatic and discovery_call(role, step)
        return self.capacity(
            self.cfg.reserve, discovery=discovery
        ) - self._reserve_calls(role, step)

    def authorize(self, role, routes=(None,), *, step=""):
        """Return the admissible prefix. Only begin() can spend this capacity."""
        count = min(len(routes), self.slots(role, step))
        if count <= 0:
            return 0
        if self.cost_cap is None:
            return count
        try:
            with self.store.db() as db:
                free = (
                    self.cost_cap
                    - costs.committed(db, self.name)
                    - self._reserve_cost(role, step)
                )
            for i, route in enumerate(routes[:count]):
                free -= hold(self.cfg, role, route)
                if free < 0:
                    return i
            return count
        except ValueError as exc:
            raise Pause(str(exc)) from exc

    def next_target(self, resuming):
        if self.cfg.automatic and self.capacity(self.cfg.reserve, discovery=True) < 1:
            return False
        opening = 0 if self.cfg.automatic else 3 if self.cfg.profile else 2
        return resuming or self.capacity(self.cfg.reserve) >= opening + len(
            proof_path(self.cfg)
        )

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

    def _headroom(self, counts, discovery, remaining=0):
        """Launch and token balances after protecting one shared review path."""
        slots = self.available(counts, discovery) - remaining
        if self.tokens is None:
            return slots, None
        protected = self.token_reserve if discovery else 0
        if remaining:
            protected += remaining * self.cfg.reserve
        return slots, self.tokens - counts[1] - protected

    def capacity(self, reserve, *, discovery=False):
        with self.store.db() as db:
            slots, tokens = self._headroom(self.counts(db), discovery)
        return slots if tokens is None else min(slots, tokens // reserve)

    def free(self):
        return self.capacity(1)

    def message_reserve(self, message):
        return max(self.cfg.reserve, len(message.encode()) // 3 + 2000)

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
            discovery = discovery_call(role, step)
            # Pending siblings count as spent. Recheck one shared tail, including
            # any excess over the nominal reservation for this exact message.
            remaining = (
                self._reserve_calls(role, step) if self.downstream and self.cfg else 0
            )
            slots, tokens = self._headroom(counts, discovery, remaining)
            if slots <= 0:
                if (
                    self.discovery_limit
                    and discovery
                    and counts[2] >= self.discovery_limit
                ):
                    raise BudgetExhausted("Discovery launch cap reached")
                if remaining and self.available(counts, discovery) > 0:
                    raise BudgetExhausted("Preserve downstream review capacity")
                raise BudgetExhausted("Campaign call cap reached")
            prior = db.execute(
                "SELECT tokens,cost_cap FROM limits WHERE campaign=?", (self.name,)
            ).fetchone()
            if prior and (
                (prior[0] is not None and self.tokens is None)
                or (prior[1] is not None and self.cost_cap is None)
            ):
                raise Pause("Cannot remove a saved campaign guard")
            if tokens is not None and reserve > tokens:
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
                        self._reserve_cost(role, step) if self.downstream else 0,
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

    end = settle
