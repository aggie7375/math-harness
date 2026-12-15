"""Research lifecycle, cache and credit controls shared by all workers."""

import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from math_harness import (
    costs,
    deductions,
    discovery,
    endurance,
    fixture,
    lab,
    literature,
    meter,
    novelty,
    outcomes,
    performance,
    planning,
    profiles,
    progress,
    prooftrace,
    pursuit,
    reviews,
    revisions,
    scouting,
    structures,
    targets,
)
from math_harness.formal import Lean, formalize
from math_harness.learning import benchmark, policy
from math_harness.roles import BASE, ROLES, VENUES, schema, validate
from math_harness.runtime import (
    Budget,
    BudgetExhausted,
    Pause,
    Store,
    agent,
    charge,
    digest,
    encode,
    lock,
    stamp,
    write,
)
from math_harness.search import Search, compact


@dataclass
class Config:
    root: Path = Path("runs")
    demo: bool = False
    review_schedule: str = "serial"
    workers: int = 2
    depth: int = 2
    search: int = 5
    adaptive_extra: int = 0
    strategies: int = 2
    repairs: int = 1
    experiments: int = 3
    lean: bool = False
    lean_repairs: int = 1
    lean_bin: str | None = None
    project: str | None = None
    blind: bool = False
    area: str = "general"
    routes: dict = field(default_factory=dict)
    context: int = 30000
    reserve: int = 8000
    cap: int | None = None
    until_solved: bool = False
    new_usage_window: bool = False
    fixed_search_settings: list[str] = field(default_factory=list)
    automatic: bool = False
    until_selected: bool = False
    discovery_rounds: int | None = None
    discovery_cap: int | None = None
    candidates_per_round: int | None = None
    campaign_cap: int | None = None
    tokens: int | None = None
    cost_cap: int | None = None
    profile: str | None = None
    usage_cap: int | None = None
    measure_usage: bool = False
    exclude_ids: list[str] = field(default_factory=list)
    raw_tokens: bool = False
    seconds: int | None = None
    timeout: int = 480
    full_venues: bool = False
    model: str | None = None

    lean_modules: bool = False
    lean_use: list[str] = field(default_factory=list)

    @property
    def formal_calls(self):
        return 4 if self.lean_modules else 2 if self.lean else 0

    def __post_init__(self):
        if self.lean_modules:
            self.lean = True
        if self.lean_use and (
            not self.lean_modules
            or self.demo
            or len(set(self.lean_use)) != len(self.lean_use)
        ):
            raise ValueError("Use distinct prior jobs with live modular Lean")
        for name in self.lean_use:
            valid_name(name)
        if self.review_schedule not in ("serial", "parallel", "adaptive"):
            raise ValueError("Unknown review schedule")
        if self.new_usage_window and (not self.until_solved or self.usage_cap is None):
            raise ValueError(
                "Use --new-usage-window only with --until-solved and the original --usage-cap"
            )
        if self.until_solved:
            if self.demo or not self.profile or self.adaptive_extra:
                raise ValueError(
                    "--until-solved requires a live profile without --adaptive-extra"
                )
        else:
            if self.cap is None:
                self.cap = 12
            if self.seconds is None:
                self.seconds = 3600
        if not (
            1 <= self.workers <= 16
            and 0 <= self.depth <= 5
            and 1 <= self.strategies <= 4
            and self.strategies <= self.search <= 100
            and type(self.adaptive_extra) is int
            and 0 <= self.adaptive_extra <= 100 - self.search
            and (not self.adaptive_extra or self.profile and not self.demo)
            and 0 <= self.repairs <= 5
            and 0 <= self.lean_repairs <= 5
            and 0 <= self.experiments <= 30
            and min(
                self.cap if self.cap is not None else 1,
                self.reserve,
                self.context,
                self.tokens if self.tokens is not None else 1,
                self.seconds if self.seconds is not None else 1,
                self.timeout,
            )
            > 0
        ):
            raise ValueError("Invalid worker, search or budget limits")
        if any(not isinstance(k, str) or not k.strip() for k in self.exclude_ids):
            raise ValueError("Provide nonempty exclusions")
        if self.measure_usage and (
            self.demo
            or any(isinstance(r, dict) and "command" in r for r in self.routes.values())
        ):
            raise ValueError("--measure-usage requires Codex CLI workers")
        if self.usage_cap is not None and (
            type(self.usage_cap) is not int
            or not 2 <= self.usage_cap <= 100
            or self.demo
            or any(isinstance(r, dict) and "command" in r for r in self.routes.values())
        ):
            raise ValueError(
                "--usage-cap requires Codex CLI workers and 2 to 100 percentage points"
            )
        if self.cost_cap is not None and (
            type(self.cost_cap) is not int or self.cost_cap <= 0 or self.demo
        ):
            raise ValueError("Use a positive cost cap for live work")
        if self.profile is not None and self.profile not in profiles.LIMITS:
            raise ValueError("Unknown profile")
        if self.automatic:
            if self.demo or not self.profile:
                raise ValueError("Persistent discovery needs a live research profile")
            rounds, width, launches = profiles.DISCOVERY[self.profile]
            if self.until_selected and self.discovery_rounds is not None:
                raise ValueError("Use either --until-selected or --discovery-rounds")
            if not self.until_selected and self.discovery_rounds is None:
                self.discovery_rounds = rounds
            if self.discovery_cap is None:
                self.discovery_cap = launches
            if self.candidates_per_round is None:
                self.candidates_per_round = width
            if (
                not 1 <= self.candidates_per_round <= width
                or min(
                    self.discovery_cap,
                    self.discovery_rounds if self.discovery_rounds is not None else 1,
                    self.campaign_cap if self.campaign_cap is not None else 1,
                )
                < 1
            ):
                raise ValueError(
                    "Use positive discovery limits and a batch within the profile maximum"
                )
        elif self.until_selected or any(
            x is not None
            for x in (
                self.discovery_rounds,
                self.discovery_cap,
                self.candidates_per_round,
                self.campaign_cap,
            )
        ):
            raise ValueError("Discovery controls require automatic profile selection")
        if self.blind and self.strategies < 2:
            raise ValueError("Blind attempts require two strategies")
        for r in self.routes.values():
            if not isinstance(r, dict) or set(r) - {"model", "command", "effort"}:
                raise ValueError("Invalid route")
            if "command" in r and (
                not isinstance(r["command"], list)
                or not r["command"]
                or not all(isinstance(s, str) for s in r["command"])
                or not Path(r["command"][0]).is_absolute()
            ):
                raise ValueError("Adapter commands must start with an absolute path")

    def route(self, role, key=None):
        return {
            "model": self.model,
            **self.routes.get("default", {}),
            **self.routes.get(role, {}),
            **self.routes.get(key, {}),
        }

    def hold(self, role, key=None):
        from math_harness.runtime import RATES

        model = self.route(role, key).get("model")
        return costs.reservation(
            model,
            self.reserve,
            self.raw_tokens or model not in RATES,
            role in ("referee", "priority", "scout"),
        )

    def downstream(self, role="worker", step=""):
        formal = (
            ["specification", "equivalence", "development", "equivalence"]
            if self.lean_modules
            else ["formal", "equivalence"]
            if self.lean
            else []
        )
        written = ["referee", "check", "priority", "integrate"]
        if self.automatic and (
            role in ("scout", "assessor", "discovery_repair")
            or role == "priority"
            and step.startswith("before")
        ):
            # Discovery must leave at least a worker, clearance and a review path.
            workers = self.hold("worker") + (
                self.hold("worker", "blind") if self.blind else 0
            )
            clearance = self.hold("priority") if role != "priority" else 0
            return workers + clearance + self.downstream()
        if role in ("worker", "synthesis", "solve"):
            tail = written + formal
        elif role in ("referee", "check", "integrate") or (
            role == "priority" and step.startswith("refresh")
        ):
            tail = written[written.index(role) + 1 :] + formal
        elif role == "specification":
            tail = formal[1:]
        elif step == "lean-spec-check":
            tail = formal[2:]
        elif role in ("formal", "development", "lean_patch"):
            tail = ["equivalence"]
        else:
            tail = []
        return sum(self.hold(r) for r in tail)

    def review_usd(self):
        try:
            return self.downstream() / costs.NANO
        except ValueError:
            return None

    @property
    def combined_limit(self):
        if not self.automatic:
            return self.cap
        if self.cap is None:
            return self.campaign_cap
        total = self.cap + self.discovery_cap
        return min(total, self.campaign_cap or total)

    @property
    def home(self):
        return Path(self.root) / ("demo" if self.demo else "live")


def valid_name(s):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,80}", s):
        raise ValueError("Invalid name")
    return s


def new_budget(cfg, name, *, window_path=None):
    budget = Budget(
        Store(cfg.home),
        valid_name(name),
        cfg.cap,
        cfg.tokens,
        cfg.seconds,
        cfg.workers,
        cfg.timeout,
        cfg.usage_cap,
        cfg.raw_tokens,
        window_path=window_path,
        cost_cap=cfg.cost_cap,
    )
    if cfg.new_usage_window:
        budget.window.request_new_window()
    budget.discovery_limit = cfg.discovery_cap
    budget.campaign_cap = cfg.campaign_cap
    if cfg.automatic:
        budget.proof_reserve = 4 + cfg.formal_calls + (2 if cfg.blind else 1)
        budget.token_reserve = cfg.reserve * budget.proof_reserve
    return budget


class Run:
    def __init__(self, cfg, name, topic, budget=None, provider=None, *, stages=()):
        self.stages = stages
        self.cfg = cfg
        self.name = valid_name(name)
        if cfg.blind and not cfg.demo and not provider:
            routes = policy(Store(cfg.home), cfg.area, cfg.strategies)
            a, b = self.route("worker", routes[0][0]), self.route("worker", "blind")
            if all(a.get(k) == b.get(k) for k in ["model", "command"]):
                raise ValueError(
                    "Blind route must have a different model or executable"
                )
        self.dir = cfg.home / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.budget = budget or new_budget(cfg, name)
        self.budget.downstream = cfg.downstream
        self.store = self.budget.store
        self.provider = provider
        self.topic = topic
        self.mode = "SIMULATION ONLY" if cfg.demo or provider else "UNVERIFIED RESEARCH"
        self.records = {}
        self.cache_hits = 0
        self.calls = 0
        self.guard = threading.Lock()
        self.renewal_lock = threading.Lock()
        self.renewal_error = None
        self.open_search = None
        self.formal_receipt = {}
        self.tree = None
        self.target = None
        self.lean = None
        self.plan = {}
        self.unmetered = False
        self.events = []
        self.novelty = {}
        self.selection = None
        self.coordinated = bool(
            cfg.profile
            and not cfg.demo
            and (
                not (self.dir / "run.json").exists()
                or (self.dir / "proof-v2.json").is_file()
            )
        )
        self.enhanced = bool(
            self.coordinated
            and (
                not (self.dir / "run.json").exists()
                or (self.dir / "research-v3.json").exists()
            )
        )
        self.knowledge = self.enhanced and (
            not (self.dir / "run.json").exists()
            or (self.dir / "knowledge-v1.json").is_file()
        )
        self.intelligent = self.knowledge and (
            not (self.dir / "run.json").exists()
            or (self.dir / "search-v2.json").is_file()
        )
        self.staged = bool(
            cfg.profile
            and not cfg.demo
            and not provider
            and (
                not (self.dir / "run.json").exists()
                or (self.dir / "discovery-v2.json").exists()
            )
        )
        self.discovery = dict(
            scope="unknown", leads=[], profile=cfg.profile, status="paused"
        )
        self.lead_reports = {}
        self.partial_results = {}
        self.baseline = None
        self.initial_review = "before"
        self.lead_specs = {}
        self.search_phase = None

    def event(self, sender, recipient, kind, body):
        self.store.send(self.name, sender, recipient, kind, body)
        self.events.append(
            dict(sender=sender, recipient=recipient, event=kind, body=body)
        )

    def route(self, role, key):
        return self.cfg.route(role, key)

    def affordable(self, routes, role="worker"):
        """Size a fresh batch using the same campaign holds as the atomic guard."""
        if self.budget.cost_cap is None:
            return len(routes)
        try:
            with self.store.db() as db:
                free = (
                    self.budget.cost_cap
                    - costs.committed(db, self.budget.name)
                    - self.cfg.downstream()
                )
            for i, route in enumerate(routes):
                free -= self.cfg.hold(role, route)
                if free < 0:
                    return i
            return len(routes)
        except ValueError as exc:
            raise Pause(str(exc)) from exc

    def ask(self, step, role, route=None, **inputs):
        valid_name(step)
        cfg = self.cfg
        special = self.staged and role in discovery.ROLES
        if special:
            contract, instructions = scouting.contract(role, inputs)
        else:
            contract = schema(role)
            instructions = ROLES[role][2]
            if cfg.profile:
                contract, instructions = profiles.contract(role, contract)

        coordinated_worker = role == "worker" and "method" in inputs
        if coordinated_worker:
            contract = profiles.obj(
                dict(
                    **contract["properties"],
                    method_check=dict(type="string"),
                    suggested_lemma=dict(type="string"),
                )
            )
            instructions = deductions.GUIDE
        if self.coordinated and role == "scout" and not self.provider:
            instructions += "\nUse supplied evidence first. Avoid duplicate searches, opens and finds within this assignment. Verify the primary statement."

        extras = prooftrace.FIELDS.get(role, ()) if self.enhanced else ()
        if self.enhanced and role in prooftrace.GUIDANCE:
            instructions += "\n" + prooftrace.GUIDANCE[role]
            if extras:
                contract = profiles.obj(
                    {
                        **contract["properties"],
                        **{k: dict(type="string") for k in extras},
                    }
                )

        if self.intelligent and coordinated_worker:
            instructions = planning.GUIDE + "\n" + prooftrace.GUIDANCE["worker"]
            contract = profiles.obj(
                dict(contract["properties"], reduction=dict(type="string"))
            )
        if self.intelligent and role == "priority":
            instructions += " In remaining, put distinct obligations on separate numbered lines with hypotheses."
        focused = self.intelligent and coordinated_worker and "focus" in inputs
        if focused:
            instructions += " Mark focus_status addressed only for a supported derivation of the focus. Otherwise report open."
            contract = profiles.obj(
                dict(
                    contract["properties"],
                    focus_status=dict(type="string", enum=["open", "addressed"]),
                )
            )
        if self.intelligent and role == "synthesis":
            instructions += " Check the ranked arguments for missing dependencies and favor formalizable routes only among complete, correct arguments."
        structured = role == "priority" and "prior_evidence" in inputs
        revised = structured and inputs["prior_evidence"].get("comparison_policy") == 2
        if structured:
            instructions += "\n" + (
                literature.GUIDE_V2 if revised else literature.GUIDE
            )
            contract = profiles.obj(
                dict(
                    contract["properties"],
                    assessment=literature.SCHEMA_V2 if revised else literature.SCHEMA,
                )
            )
        if role in (
            "synthesis",
            "referee",
            "check",
            "solve",
            "integrate",
        ) and self.plan.get("prior_results"):
            inputs["prior_results"] = self.plan["prior_results"]

        def check(data):
            if focused and isinstance(data, dict) and "focus_status" in data:
                data = dict(data)
                if data.pop("focus_status") not in ("open", "addressed"):
                    raise ValueError("Invalid focus status")
            if (
                self.intelligent
                and coordinated_worker
                and isinstance(data, dict)
                and "reduction" in data
            ):
                data = dict(data)
                reduction = data.pop("reduction")
                if not isinstance(reduction, str) or not reduction.strip():
                    raise ValueError("Invalid reduction field")
            if structured and isinstance(data, dict) and "assessment" in data:
                data = dict(data)
                # New assessments must be retained before local validation, even
                # when malformed. The gate blocks unsafe data before search.
                assessment = data.pop("assessment")
                if not revised:
                    literature.validate(assessment)
            if extras and isinstance(data, dict):
                if any(
                    k in data and (not isinstance(data[k], str) or not data[k].strip())
                    for k in extras
                ):
                    raise ValueError("Invalid provenance field")
                data = {k: v for k, v in data.items() if k not in extras}
            if coordinated_worker:
                if not isinstance(data, dict) or any(
                    not isinstance(data.get(k), str) or not data[k].strip()
                    for k in ("method_check", "suggested_lemma")
                ):
                    raise ValueError("Missing method check or lemma field")
                data = {
                    k: v
                    for k, v in data.items()
                    if k not in ("method_check", "suggested_lemma")
                }
            if special:
                if (
                    scouting.diagnose(role, data, inputs)["accepted"] != data
                    or data is None
                ):
                    raise ValueError("Invalid cached discovery evidence")
            elif cfg.profile and role == "scout":
                profiles.validate_scout(data)
            else:
                validate(
                    role,
                    profiles.validate_worker(data)
                    if cfg.profile and role == "worker"
                    else data,
                )

        web = role in ("scout", "priority", "referee")
        access = "enabled and authorized" if web else "disabled"
        instr = (
            f"Your assigned role is {role}. Public web search is {access}.\n"
            + instructions
        )
        if role == "priority":
            from replay import RESOURCES

            if "public_search" in inputs:
                instr += "\n" + novelty.REVIEW
                if self.coordinated:
                    instr += "\n" + novelty.EFFICIENCY
            instr += "\n" + (
                (RESOURCES / "prior-art-venues.md").read_text()
                if cfg.full_venues
                else VENUES
            )
        model = self.route(role, route)
        if inputs.get("notes"):
            keep = (
                cfg.context
                - len(BASE)
                - len(instr)
                - len(encode({k: v for k, v in inputs.items() if k != "notes"}))
                - 240
            )
            inputs["notes"] = compact(inputs["notes"], min(2600, keep))
        message = (
            BASE
            + "\n"
            + instr
            + "\nUse 'none' for inapplicable text fields. Keep responses concise. Input data\n"
            + encode(inputs)
        )
        # No lossy clipping of necessary mathematical input.
        if len(message) > cfg.context:
            raise Pause(
                f"{step} exceeds context ceiling. Exact inputs preserved in preceding receipts."
            )
        key = digest(encode([self.mode, step, message, contract, model]))
        path = self.dir / (step + ".json")
        if path.exists():
            packet = json.loads(path.read_text())
            if packet["input_hash"] != key or packet["output_hash"] != digest(
                encode(packet["output"])
            ):
                raise ValueError(f"Changed evidence for {step}. Use a fresh name.")
            if (
                not cfg.demo
                and role in (*discovery.ROLES, "priority")
                and time.time() - packet["epoch"] > 14400
            ):
                raise Pause("Source audit expired. Use a new name to rescreen.")
            check(packet["output"])
            if special:
                record = discovery.load_attempt(self, step, key, role)
                if not record or discovery.resolve(self, record, inputs) != packet:
                    raise Pause("Discovery evidence mismatch")
            with self.guard:
                self.cache_hits += 1
        elif special and (record := discovery.load_attempt(self, step, key, role)):
            packet = discovery.resolve(self, record, inputs)
            write(path, packet)
            self.cache_hits += 1
        else:
            if special and any(
                r["job"] == self.name and r["step"] == step
                for r in self.store.cost_rows(self.budget.name)
            ):
                raise Pause(
                    "Discovery launch already recorded without a reusable response. Inspect costs before restarting."
                )
            if (self.cfg.home / (self.budget.name + ".stop")).exists():
                raise Pause("Campaign stopped")
            if self.open_search and role != "priority":
                with self.renewal_lock:
                    if self.renewal_error is not None:
                        raise self.renewal_error
                    try:
                        self.open_search.fresh()
                    except Exception as exc:
                        self.renewal_error = exc
                        raise
            if self.unmetered:
                raise Pause("Missing token telemetry")
            if cfg.measure_usage and not self.budget.window:
                with self.guard:
                    if self.baseline is None:
                        self.baseline = meter.sample()
            start = time.monotonic()
            usage = {}
            failure = None
            reserve = max(cfg.reserve, len(message.encode()) // 3 + 2000)
            ticket = self.budget.begin(
                self.name, step, role, model.get("model") or "default", message, reserve
            )
            with self.guard:
                self.calls += 1
            try:
                if cfg.automatic and role == "worker":
                    with self.guard:
                        if "phase" not in self.discovery:
                            write(
                                self.dir / "proof-search.json",
                                dict(
                                    status="proof_search_started",
                                    identity=self.target["identity"],
                                    review=self.initial_review,
                                    ticket=ticket,
                                ),
                            )
                            self.discovery["phase"] = "proof_search_started"
                print(self.name, step, flush=True)
                write(self.dir / (step + ".prompt.txt"), message)
                if self.provider or cfg.demo:
                    result = (self.provider or fixture.respond)(step, role)
                    usage.update(
                        input_tokens=max(1, len(message.encode()) // 3),
                        output_tokens=max(1, len(encode(result).encode()) // 3),
                    )
                else:
                    result = agent(
                        message,
                        contract,
                        model,
                        self.budget.remaining(),
                        web,
                        usage,
                        monitor=self.budget.window.poll if self.budget.window else None,
                    )
                if not special:
                    check(result)
            except BaseException as exc:
                failure = type(exc).__name__
                raise
            finally:
                measured = self.budget.end(
                    ticket,
                    start,
                    usage,
                    "command" in model,
                    failure=failure,
                    purpose=self.search_phase
                    or (
                        dict(purpose="final_refresh" if step == "refresh" else role)
                        if web
                        else None
                    ),
                    web=web,
                    synthetic=bool(self.provider or cfg.demo),
                )
                if not measured:
                    self.unmetered = True
            packet = dict(
                step=step,
                mode=self.mode,
                role=role,
                route=route,
                model=model.get("model"),
                utc=stamp(),
                epoch=time.time(),
                input_hash=key,
                output_hash=digest(encode(result)),
                output=result,
                usage=usage,
                api_cost=costs.estimate(
                    model.get("model") or "default",
                    usage,
                    web=web,
                    synthetic=bool(self.provider or cfg.demo),
                ),
                expense=charge(
                    usage,
                    None
                    if cfg.raw_tokens or "command" in model
                    else model.get("model"),
                )
                if measured
                else reserve,
                ticket=ticket,
            )
            if self.enhanced:
                packet["prompt_hash"] = digest(message)
            if special:
                packet.update(
                    prompt_hash=digest(message), schema_hash=digest(encode(contract))
                )
                record = discovery.capture(self, packet, inputs, measured)
            if not measured:
                raise Pause(
                    "Missing usage. Reservation retained. Check the adapter before resuming."
                )
            if special:
                if self.budget.window and self.budget.window.error:
                    raise Pause(self.budget.window.error)
                packet = discovery.resolve(self, record, inputs)
            write(path, packet)
            if self.budget.window and self.budget.window.error:
                raise Pause(self.budget.window.error)
        with self.guard:
            self.records[step] = packet
        return (
            {k: v for k, v in packet["output"].items() if k not in extras}
            if extras
            else packet["output"]
        )

    def finish(self, status, note):
        if self.staged:
            self.discovery.update(status=status)
            if self.target and status != "duplicate":
                discovery.remember(self, self.target, status)
        summary = dict(
            mode=self.mode,
            status=status,
            note=note,
            utc=stamp(),
            published=False,
            lean=self.formal_receipt or "not verified",
            external_review="not established",
            evidence={k: p["output_hash"] for k, p in self.records.items()},
        )
        if self.open_search:
            for node in self.tree.nodes.values():
                if node["status"] in ("ready", "waiting"):
                    self.tree.settle(node, "pruned", "investigation ended: " + status)
            self.tree.checkpoint()
            summary["until_solved"] = self.open_search.summary()
            self.open_search.save(status)
        if self.tree and self.tree.planner:
            self.tree.planner.save()
            summary["obligations_sha256"] = digest(
                (self.dir / "obligations.json").read_text()
            )
        if self.cfg.automatic:
            summary["discovery"] = dict(
                rounds=self.discovery["fresh_rounds"],
                eligible=self.discovery["eligible"],
                cleared=self.discovery["cleared"],
                stop_reason=self.discovery.get("stop_reason"),
            )
        if self.cfg.automatic and self.discovery.get("cleared"):
            summary["initial_review"] = self.initial_review
            summary["pool_selection"] = self.discovery.get("pool_selection", False)
        if self.stages:
            summary["continuation"] = self.stages[-1]["search"]
        lines = [
            "# " + self.mode,
            "**" + status + "**",
            note,
            "No publication. Check sources and internal reviews independently.",
            "Lean evidence\n\n" + encode(summary["lean"]),
            "[API cost by worker](costs.md)",
            "[Performance and review history](performance.md) · [Proof provenance](proofs.json)",
        ]
        if self.selection:
            summary["selection"] = self.selection["selected"]
            lines.extend(
                [
                    "## Target selection",
                    profiles.describe(self.selection),
                    "[Selection record](selection.json)",
                ]
            )
        if self.tree:
            summary["progress"] = progress.report(self.tree, self.selection, status)
            report = summary["progress"]
            lines.extend(
                ["## Search progress", f"{report['attempts']} solver attempts"]
            )
            lines.extend(f"- {k} — {why}" for k, why in report["stops"].items())
            if self.tree.active:
                register = self.tree.register
                write(self.dir / "register.json", register.export())
                report.update(
                    register=register.summary(), adaptive_extra_used=self.tree.bonus
                )
                lines.extend(
                    [
                        "[Provisional deductions and quarantine](register.json)",
                        f"{len(register.entries)} distinct provisional deductions, {len(register.quarantine)} withheld reports, {self.tree.bonus} extra solver slots granted.",
                    ]
                )
            if self.open_search:
                data = summary["until_solved"]
                lines.extend(
                    [
                        "## Open-ended search",
                        f"{data['waves']} search waves and {data['review_attempts']} draft reviews. [Search history](until-solved.json)",
                    ]
                )
            if recommended := summary["progress"].get("recommended_profile"):
                advice = f"Consider the {recommended} profile for further work."
                lines.append(advice)
                print(self.name, advice)
        if self.novelty:
            summary["novelty"] = {
                stage: report["decision"] for stage, report in self.novelty.items()
            }
            for stage, report in self.novelty.items():
                lines.extend(
                    [
                        "## Literature search · " + stage,
                        "See `novelty-"
                        + stage
                        + ".json` for the dated queries and leads.",
                        "Coverage gaps — "
                        + (", ".join(report["gaps"]) or "none reported"),
                    ]
                )
        for step, record in sorted(self.records.items(), key=lambda x: x[1]["ticket"]):
            lines.extend(["## " + step, "SHA-256 " + record["output_hash"]])
            if self.tree and step in self.tree.register.quarantine:
                lines.append(
                    "Withheld from reuse. See original packet for audit. "
                    + ", ".join(self.tree.register.quarantine[step])
                )
                continue
            for k, v in record["output"].items():
                lines.extend(
                    [
                        "### " + k.replace("_", " "),
                        v if isinstance(v, str) else encode(v),
                    ]
                )
        write(self.dir / "dossier.md", "\n\n".join(lines) + "\n")
        outcomes = {
            "review_objections": [
                p["output"]["decision"]
                for p in self.records.values()
                if p["role"] in ("referee", "check")
            ],
            "branches": {},
        }
        if self.selection and self.tree:
            outcomes.update(
                assessment=self.selection["selected"],
                profile=self.cfg.profile,
                fingerprint=digest(encode(summary["evidence"])),
                progress=summary["progress"],
            )
        if self.tree:
            notes = []
            for entry in reversed(self.tree.register.entries):
                if entry["branch"].startswith("blind"):
                    continue
                notes.append(
                    (
                        "unverified deduction",
                        encode(entry),
                        self.name + "/" + entry["step"] + ".json",
                    )
                )
            for k, n in self.tree.nodes.items():
                outcomes["branches"][k] = dict(
                    strategy=n["strategy"],
                    state=n["status"],
                    difficulty=n.get("difficulty"),
                    steps=len(n["history"]),
                    tokens=sum(x["expense"] for x in n["history"]),
                    obstacles=n["obstacles"],
                )
                if (
                    "answer" not in n
                    or deductions.issues(n["answer"])
                    or (self.tree.active and k.startswith("blind"))
                ):
                    continue
                o = n["answer"]
                link = self.name + "/" + n["history"][-1]["step"] + ".json"
                notes.append(("unverified " + n["strategy"], encode(o), link))
                if n["status"] != "candidate":
                    notes.append(
                        (
                            "obstacle",
                            encode([n["task"], o["boundary"], o["next_step"]]),
                            link,
                        )
                    )
            notes.append(
                (
                    "literature",
                    encode(self.records[self.initial_review]["output"]),
                    self.name + "/" + self.initial_review + ".json",
                )
            )
            if self.formal_receipt and self.cfg.lean_modules:
                notes.append(
                    (
                        "Modular Lean (" + status + ")",
                        self.formal_receipt["readback"],
                        self.name + "/formal-project/manifest.json",
                    )
                )
            elif self.formal_receipt:
                formal = [p for p in self.records.values() if p["role"] == "formal"][-1]
                notes.append(
                    (
                        "Lean (" + status + ")",
                        encode(formal["output"]),
                        self.name + "/" + formal["step"] + ".json",
                    )
                )
            if (self.dir / "draft.json").exists():
                notes.append(
                    (
                        "final draft (" + status + ")",
                        (self.dir / "draft.json").read_text(),
                        self.name + "/draft.json",
                    )
                )
            notes.extend(
                ("experiment", encode(rec), self.name + "/experiment-" + k + ".json")
                for k, rec in self.tree.experiments.items()
            )
            self.store.remember(self.name, self.target["statement"], notes)
        with self.store.db() as db:
            db.execute(
                "INSERT OR REPLACE INTO results VALUES(?,?,?,?,?,?)",
                (
                    self.name,
                    self.cfg.area,
                    "shortlist" if isinstance(self.topic, dict) else "topic",
                    encode(self.plan.get("routes", [])),
                    status,
                    encode(outcomes),
                ),
            )
        write(self.dir / "status.json", summary)
        pause = self.dir / "pause.json"
        if pause.exists():
            pause.replace(self.dir / "previous-pause.json")
        return status

    def run(self, suite=None):
        self.enhanced = self.enhanced and self.coordinated
        self.knowledge = self.knowledge and self.enhanced
        self.intelligent = self.intelligent and self.knowledge
        with lock(self.dir / ".lock"):
            if not self.stages and (self.dir / "continuations.json").exists():
                raise Pause("Use --continue with the saved continuation limits")
            conf = {
                k: v
                for k, v in vars(self.cfg).items()
                if k
                not in (
                    "root",
                    "cap",
                    "tokens",
                    "usage_cap",
                    "measure_usage",
                    "new_usage_window",
                    "cost_cap",
                    "seconds",
                    "timeout",
                    "context",
                    "reserve",
                    "lean_bin",
                )
            }
            if not self.cfg.lean_modules:
                conf.pop("lean_modules")
                conf.pop("lean_use")
            if self.cfg.review_schedule == "serial":
                conf.pop("review_schedule")
            if not self.cfg.automatic:
                for key in (
                    "automatic",
                    "until_selected",
                    "discovery_cap",
                    "discovery_rounds",
                    "candidates_per_round",
                    "campaign_cap",
                ):
                    conf.pop(key)
            if self.cfg.until_solved:
                conf.update(cap=self.cfg.cap, seconds=self.cfg.seconds)
            else:
                conf.pop("until_solved")
                conf.pop("fixed_search_settings")
            if not self.cfg.adaptive_extra:
                conf.pop("adaptive_extra")
            if not self.cfg.exclude_ids:
                conf.pop("exclude_ids")
            if self.cfg.profile is None:
                conf.pop("profile")
            conf.update(
                topic=self.topic, campaign=self.budget.name, suite=digest(encode(suite))
            )
            f = self.dir / "run.json"
            if self.provider and (not f.exists() or discovery.read(f).get("synthetic")):
                conf["synthetic"] = True
            if f.exists() and (self.dir / "usage.json").is_file():
                from math_harness.integrity import simulated

                if simulated(
                    discovery.read(f),
                    discovery.read(self.dir / "usage.json"),
                    self.name,
                ) != bool(self.provider or self.cfg.demo):
                    raise ValueError(
                        "Cannot mix simulated and live receipts in one job"
                    )
            if f.exists() and f.read_text() != encode(conf):
                previous = json.loads(f.read_text())
                previous.setdefault("raw_tokens", False)
                if previous.get("until_solved") and self.cfg.until_solved:
                    for limit in ("cap", "seconds"):
                        if previous[limit] is not None and conf[limit] is None:
                            raise ValueError(
                                "Retain saved " + limit + " guard on resume"
                            )
                        previous[limit] = conf[limit]
                if self.cfg.automatic and previous.get("automatic"):
                    for limit in ("discovery_cap", "campaign_cap"):
                        if conf[limit] is not None and conf[limit] >= (
                            previous[limit] or 0
                        ):
                            previous[limit] = conf[limit]
                adding_lean = not previous.get("lean") and self.cfg.lean
                if adding_lean:
                    if self.cfg.lean_modules:
                        previous.update(lean_modules=True, lean_use=self.cfg.lean_use)
                    previous.update(
                        lean=True,
                        lean_repairs=self.cfg.lean_repairs,
                        project=self.cfg.project,
                    )
                if encode(previous) != encode(conf):
                    raise ValueError("Changed configuration. Use a fresh name.")
            if (
                self.cfg.until_solved
                and (self.dir / "status.json").is_file()
                and not (self.dir / "pause.json").exists()
                and not (self.cfg.lean and not json.loads(f.read_text()).get("lean"))
            ):
                # Never renew expired literature or relaunch a finished job on a retry.
                done = json.loads((self.dir / "status.json").read_text())
                for step, sha in done["evidence"].items():
                    packet = json.loads(
                        (self.dir / (valid_name(step) + ".json")).read_text()
                    )
                    if (
                        packet["output_hash"] != sha
                        or digest(encode(packet["output"])) != sha
                    ):
                        raise Pause("Changed completed evidence: " + step)
                print(self.name, "Already completed", done["status"])
                return done["status"]
            if self.staged:
                write(self.dir / "discovery-v2.json", dict(version=2))
            if self.coordinated:
                write(self.dir / "proof-v2.json", dict(version=2))
            if self.enhanced and self.coordinated:
                write(self.dir / "research-v3.json", dict(version=3))
            if self.knowledge:
                write(self.dir / "knowledge-v1.json", dict(version=1))
            if self.intelligent:
                write(self.dir / "search-v2.json", dict(version=2))
            write(f, conf)
            session = dict(
                revision=revisions.revision(), settings=revisions.signature(self.cfg)
            )
            self.clock = performance.Clock(self.dir)
            try:
                if suite:
                    return benchmark(self, suite)
                if self.cfg.lean:
                    self.lean = Lean(self.cfg.lean_bin, self.cfg.project)
                    if self.cfg.lean_modules:
                        from math_harness import modular

                        self.lean_dependencies = modular.dependencies(self)
                if self.cfg.until_solved:
                    if (self.dir / "until-target.json").exists():
                        return endurance.resume(self)
                    if (self.dir / "until-solved.json").exists():
                        raise Pause("Missing fixed target checkpoint")
                return self.discover()
            except (
                Pause,
                ValueError,
                OSError,
                TimeoutError,
                subprocess.SubprocessError,
            ) as exc:
                state = (
                    "budget_exhausted"
                    if isinstance(exc, BudgetExhausted)
                    else "blocked"
                )
                self.discovery.update(status=state, stop_reason=str(exc))
                write(
                    self.dir / "pause.json",
                    dict(utc=stamp(), status=state, reason=str(exc)),
                )
                raise
            finally:
                report = self.store.report(self.budget.name)
                report.update(
                    cache_hits=self.cache_hits,
                    fresh_calls=self.calls,
                    synthetic=bool(self.cfg.demo or self.provider),
                    token_allowance=self.budget.tokens,
                    cost_cap_usd=self.budget.cost_cap / costs.NANO
                    if self.budget.cost_cap
                    else None,
                    call_limit=self.budget.cap,
                )
                if self.cfg.automatic:
                    report.update(
                        discovery_limit=self.cfg.discovery_cap,
                        campaign_call_limit=self.cfg.combined_limit,
                    )
                if self.budget.cost_cap:
                    total = report["api_cost"]["total_usd"]
                    report["cost_guard"] = dict(
                        limit_nano=self.budget.cost_cap,
                        review_reserve_usd=self.cfg.review_usd(),
                        remaining_usd=None
                        if total is None
                        else round(report["cost_cap_usd"] - total, 9),
                    )
                report["accounting"] = (
                    "raw" if self.cfg.raw_tokens else "standard rates where known"
                )
                if self.budget.window:
                    report["five_hour"] = self.budget.window.data
                rows = [r for r in report["records"] if r["job"] == self.name]
                performance.account(report, self.name, self.cfg.automatic)
                provenance = revisions.provenance(
                    self.clock.provenance, report["job_calls"], self.calls, session
                )
                if provenance:
                    report["provenance"] = provenance
                self.clock.save(report)
                report["observed"] = costs.observed(rows)
                if self.open_search:
                    report["until_solved"] = self.open_search.summary()
                    if (self.dir / "pause.json").exists():
                        self.open_search.save("paused")
                if self.tree and self.tree.active:
                    total_usd = report["job_api_cost"]["total_usd"]
                    metrics = self.tree.register.summary()
                    report["proof_search"] = dict(
                        **metrics,
                        adaptive_extra_used=self.tree.bonus,
                        solver_prompt_bytes=sum(
                            row["prompt_bytes"]
                            for row in rows
                            if row["role"] == "worker"
                        ),
                        denominator="job_api_cost",
                        provisional_per_usd=round(metrics["provisional"] / total_usd, 4)
                        if total_usd
                        else None,
                    )
                if self.budget.window:
                    report["meter"] = meter.guarded(self.budget.window)
                elif self.baseline is not None:
                    report["meter"] = meter.measurement(self.baseline, meter.sample())
                elif not self.calls and (self.dir / "usage.json").exists():
                    previous = discovery.read(self.dir / "usage.json")
                    if "meter" in previous:
                        report["meter"] = previous["meter"]
                if "meter" in report:
                    self.discovery["meter"] = report["meter"]
                if self.staged:
                    report["discovery"] = discovery.summarize(self, rows)
                if "meter" in report:
                    reading = report["meter"]
                    print(
                        self.name,
                        "Five-hour usage",
                        ("unknown (" + reading["reason"] + ")")
                        if reading["reason"]
                        else f"{reading['used_points']} points",
                    )
                write(
                    self.dir / "costs.md",
                    costs.markdown(rows, "Investigation " + self.name),
                )
                if self.stages:
                    stage = self.stages[-1]
                    new = rows[stage["start_calls"] :]
                    report["continuation"] = dict(
                        **stage,
                        api_cost=costs.summary(new),
                        tokens_charged=report["tokens_charged"]
                        - stage["start_charged"],
                    )
                    write(
                        self.dir
                        / "continuations"
                        / str(stage["search"])
                        / "additional.md",
                        costs.markdown(new, "Additional costs for " + self.name),
                    )
                write(self.dir / "usage.json", report)
                print(
                    self.name,
                    "API equivalent",
                    costs.display(report["job_api_cost"]),
                    "· campaign",
                    costs.display(report["api_cost"]),
                    flush=True,
                )
                write(self.dir / "messages.json", self.events)
                try:
                    performance.generate(self.dir, report, save=True)
                except (ValueError, KeyError, TypeError, OSError) as exc:
                    # Keep the original pause/error and accounting if offline evidence is damaged.
                    write(
                        self.dir / "performance.md",
                        f"# Performance unavailable\n\nCheck saved receipts before relying on this report. {exc}\n",
                    )
                    print(self.name, "Performance report incomplete", exc)

    def screen_sources(self, stage, spec):
        if (self.cfg.home / (self.budget.name + ".stop")).exists():
            raise Pause("Campaign stopped")
        path = self.dir / ("novelty-" + stage + ".json")
        if self.stages and stage != "refresh" and not path.exists():
            raise Pause("Missing initial literature receipt")
        if self.staged and not stage.startswith(("refresh", "renew-")):
            key = digest(encode(spec))
            if (
                stage.startswith("before")
                and key in self.lead_reports
                and not path.exists()
            ):
                write(path, discovery.read(self.dir / ("lead-" + key + ".json")))
            report = novelty.screen(path, spec, self.budget.deadline, store=self.store)
        else:
            report = novelty.screen(path, spec, self.budget.deadline)
        self.novelty[stage] = report
        self.event(
            "director",
            "priority",
            "novelty",
            dict(stage=stage, decision=report["decision"], gaps=report["gaps"]),
        )
        return report

    def literature_review(self, step, frozen, **context):
        report = None
        if not self.cfg.demo and not self.provider:
            previous = self.novelty.get("topic")
            spec = self.lead_specs.get(frozen["identity"]) or novelty.target_plan(
                frozen, previous
            )
            if self.enhanced:
                spec = novelty.scoped(spec, frozen["statement"], logical=self.knowledge)
            if step == "before" and previous and previous["spec"] == spec:
                report = previous
            else:
                report = self.screen_sources(step, spec)
            if report["decision"] != "review":
                return dict(decision="uncertain", closest=novelty.reason(report))
            context["public_search"] = novelty.summary(
                report, deduplicate=self.coordinated
            )
        if self.knowledge:
            context["prior_evidence"] = literature.prepare(
                self, step, frozen, report or {}
            )
        result = self.ask(step, "priority", target=frozen, **context)
        if self.knowledge:
            result = literature.gate(result, context["prior_evidence"])
        if report and result["decision"] == "clear":
            missing = novelty.missing_fallbacks(report, result["search_log"])
            if missing:
                return dict(
                    decision="uncertain",
                    closest="Missing fallback searches for " + ", ".join(missing),
                )
        return result

    def discover(self):
        if (
            not self.cfg.automatic
            and not self.cfg.demo
            and not self.provider
            and isinstance(self.topic, str)
        ):
            spec = novelty.plan(self.topic)
            if self.enhanced:
                spec = novelty.scoped(spec, self.topic, logical=self.knowledge)
            if spec["tag"] or spec["identifier"] or spec["named"]:
                self.discovery["scope"] = "exact"
                early = self.screen_sources("topic", spec)
                if early["decision"] != "review":
                    return self.finish("uncertain", novelty.reason(early))
        scout_input = {"request": self.topic}
        if "topic" in self.novelty:
            scout_input["public_search"] = novelty.summary(
                self.novelty["topic"], scout=True, deduplicate=self.coordinated
            )
        profile = self.cfg.profile
        if profile:
            calibration = self.dir / "calibration.json"
            if not calibration.exists():
                if (self.dir / "screen.json").exists():
                    raise Pause("Missing original calibration")
                write(calibration, outcomes.calibration(self.store, self.cfg.area))
            prior = json.loads(calibration.read_text())
            scout_input.update(
                profile=profile,
                area=self.cfg.area,
                difficulty_range=profiles.BANDS[profile],
                weights=profiles.WEIGHTS,
                specific_request="topic" in self.novelty,
            )
        if self.cfg.automatic:
            return pursuit.pursue(self, scout_input, prior)
        report = (
            discovery.shortlist(self, scout_input)
            if self.staged
            else self.ask("screen", "scout", **scout_input)
        )
        if profile:
            self.selection, target = profiles.choose(
                report, profile, prior, "topic" in self.novelty
            )
            if self.staged:
                discovery.ranked(self, report, target)
            path = self.dir / "selection.json"
            if path.exists() and json.loads(path.read_text()) != self.selection:
                raise ValueError("Selection changed. Inspect the original ranking.")
            write(path, self.selection)
            if not target:
                return self.finish(
                    "skipped",
                    profiles.describe(self.selection) + ". " + report["comparison"],
                )
            print(
                self.name, profiles.describe(self.selection).splitlines()[0], flush=True
            )
            tier = self.selection["selected"]["band"]
            if tier != profile:
                print(
                    f"Specific target retained. Estimated difficulty fits {tier}. Using requested {profile} limits."
                )
        else:
            target = report
            if target["decision"] != "select":
                return self.finish("skipped", target["comparison"])
        self.target = target
        frozen = {k: target[k] for k in ("identity", "statement", "primary")}
        identity = targets.identity(target["identity"])
        key = digest(identity)
        ledger = targets.ledger_path(self, identity)
        with lock(self.cfg.home / (key + ".lock")):
            for old in targets.reservations(self, identity):
                if old["job"] != self.name and old["status"] in (
                    "human_review",
                    "prior",
                    "duplicate",
                    "lean_blocked",
                    "lean_mismatch",
                ):
                    return self.finish("duplicate", "Inspect " + old["job"])
            self.event("director", "*", "reserved", frozen)
            try:
                first = self.literature_review(
                    "before", frozen, phase="before investigation"
                )
                if first["decision"] != "clear":
                    status = self.finish(first["decision"], first["closest"])
                else:
                    if self.staged:
                        self.discovery["cleared"] = True
                        discovery.remember(self, target, "attempted")
                    status = self.investigate(frozen, first)
                write(
                    ledger,
                    dict(job=self.name, status=status, target=frozen, utc=stamp()),
                )
                return status
            finally:
                self.event("director", "*", "released", key)

    def investigate(self, frozen, first):
        self.clock.clear()
        cfg = self.cfg
        f = self.dir / "plan.json"
        if not f.exists():
            routes = policy(self.store, cfg.area, cfg.strategies)
            memory = self.store.recall(frozen["statement"], self.name)
            tools = lab.available()
            plan = dict(routes=routes, memory=memory, tools=tools, recipe_policy=3)
            if cfg.lean_modules:
                plan["helper_redesign"] = True
            if self.coordinated:
                plan["structure"] = structures.recognize(frozen["statement"], tools)
            write(f, plan)
        self.plan = json.loads(f.read_text())
        if self.knowledge:
            evidence = literature.read(self.dir, self.initial_review)["evidence"]
            assessment = first.get("assessment")
            if self.intelligent and assessment:
                self.plan["remaining"] = assessment["remaining"]
            if evidence["results"] or (
                assessment and assessment["coverage"] == "partial"
            ):
                self.plan["prior_results"] = dict(
                    results=evidence["results"], assessment=assessment
                )
        if self.novelty and first["closest"].strip().lower() != "none":
            self.plan["literature"] = novelty.excerpt(first["closest"], 1000)
        if cfg.blind and not cfg.demo and not self.provider:
            primary = self.route("worker", self.plan["routes"][0][0])
            second = self.route("worker", "blind")
            if all(primary.get(k) == second.get(k) for k in ["model", "command"]):
                raise ValueError(
                    "Blind route must have a different model or executable"
                )
        if cfg.automatic and (self.dir / "proof-search.json").exists():
            self.discovery["phase"] = "proof_search_started"
        self.tree = Search(self, frozen, self.plan)
        if cfg.until_solved:
            endurance.pin(self, frozen)
            try:
                self.open_search = self.tree.campaign = endurance.Campaign(
                    self, self.tree
                )
                return self.solve(frozen, first)
            except endurance.PriorClaim as conflict:
                return self.finish(
                    conflict.review["decision"], conflict.review["closest"]
                )
        return self.solve(frozen, first)

    def solve(self, frozen, first):
        campaign = self.open_search
        while True:
            draft = self.tree.run()
            if self.cfg.blind and not self.tree.nodes["blind"]["history"]:
                raise Pause("Blind attempt not completed")
            if self.tree.active and draft and (flags := deductions.issues(draft)):
                self.tree.register.quarantine[self.tree.draft_step] = flags
                draft = None
            candidate = bool(draft and draft["decision"] == "candidate")
            if candidate:
                if campaign:
                    campaign.save("reviewing")
                result, feedback = self.review_draft(frozen, draft)
                if result == "pass":
                    if campaign:
                        campaign.waves[-1].update(
                            end=self.tree.total, outcome="passed written review"
                        )
                    return self.handoff(frozen, first, **feedback)
                if not campaign:
                    return self.finish(result, feedback)
            else:
                feedback = "No complete branch. See the proof tree for open obligations and failed routes."
                if not campaign:
                    return self.finish("partial", feedback)
            rejected = candidate or any(
                self.tree.nodes[k]["status"] == "candidate" for k in self.tree.current
            )
            if campaign.complete(feedback, rejected=rejected):
                return self.finish(
                    "partial",
                    "Search stagnated after repeated strategy changes or unsuccessful reviews. Inspect until-solved.json before further spending.",
                )

    def review_draft(self, frozen, draft):
        from itertools import count

        cfg = self.cfg
        campaign = self.open_search
        seen = campaign.seen if campaign else set()
        objections = []
        for n in count(campaign.review_index if campaign else 0):
            h = digest(encode(draft))
            # A corrected statement or boundary can change what the same argument proves.
            key = tuple(
                " ".join(draft[field].split())
                for field in ("claim", "boundary", "proof")
            )
            if key in seen:
                return "blocked", "Repair repeated the prior proof."
            if campaign:
                campaign.review_index = n + 1
            seen.add(key)
            context = dict(target=frozen, draft=draft, draft_sha256=h)
            ref, check = reviews.dispatch(self, n, context)
            if check and check["decision"] == "pass":
                break
            self.event(
                "review", "director", "objection", dict(referee=ref, checker=check)
            )
            if campaign:
                gap = check["limitations"] if check else ref["objections"]
                campaign.feedback.append(gap)
                objections.append(gap)
                if len(objections) >= 3 and all(
                    progress.similar(gap, old) or gap == old
                    for old in objections[-3:-1]
                ):
                    return "blocked", "Repeated review objection"
            elif n == cfg.repairs:
                return "blocked", "Repair allowance exhausted."
            minimum = 5 + cfg.formal_calls
            if (
                not (self.dir / f"repair-{n}.json").exists()
                and self.budget.capacity(cfg.reserve) < minimum
            ):
                raise BudgetExhausted(
                    "Preserving incomplete draft. Insufficient room for repair and independent checks."
                )
            alternates = compact(
                [
                    node["answer"]
                    for node in self.tree.nodes.values()
                    if node["status"] == "candidate"
                    and node["answer"]["proof"] != draft["proof"]
                ],
                2400,
            )
            draft = self.ask(
                f"repair-{n}",
                "solve",
                **context,
                referee=ref,
                checker=check,
                alternative_lemmas=alternates,
            )
            if self.tree.active and (flags := deductions.issues(draft)):
                self.tree.register.quarantine[f"repair-{n}"] = flags
                return "blocked", "Inconsistent repair withheld before review."
            if draft["decision"] != "candidate":
                return draft["decision"], draft["next_step"]
        return "pass", dict(context=context, ref=ref, check=check)

    def handoff(self, frozen, first, context, ref, check):
        cfg = self.cfg
        draft = context["draft"]
        h = context["draft_sha256"]
        write(self.dir / "draft.json", draft)
        refresh = "refresh"
        if self.open_search:
            refresh = self.open_search.final_review_step()
        last = self.literature_review(
            refresh,
            frozen,
            phase="fresh before handoff",
            claim=draft["claim"],
            scope=draft["boundary"],
            draft_sha256=h,
        )
        if last["decision"] != "clear":
            return self.finish(last["decision"], last["closest"])
        if self.open_search:
            self.open_search.clearance = self.records[refresh]["epoch"]
        root = self.ask(
            "root" + refresh[len("refresh") :],
            "integrate",
            before=first,
            refresh=last,
            referee=ref,
            check=check,
            **context,
        )
        if root["decision"] != "ready":
            return self.finish("hold", root["handoff"])
        if cfg.lean:
            if (
                not cfg.lean_modules
                and not (self.dir / "lean-0.json").exists()
                and self.budget.capacity(cfg.reserve) < 2
            ):
                raise BudgetExhausted(
                    "Written review complete. Reserve two calls for Lean and statement comparison."
                )
            if cfg.lean_modules:
                from math_harness import modular

                outcome, note = modular.formalize(self, frozen, draft)
            else:
                outcome, note = formalize(self, frozen, draft)
            if outcome != "human_review":
                return self.finish(outcome, note)
        return self.finish(
            "demo_complete" if cfg.demo else "human_review", root["handoff"]
        )
