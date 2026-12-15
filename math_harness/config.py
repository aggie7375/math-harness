"""Validate settings, construct budgets and protect saved job configuration."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from math_harness import (
    costs,
    profiles,
)
from math_harness.runtime import (
    Budget,
    Pause,
    Store,
    digest,
    encode,
)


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


def compatible_settings(run, suite):
    """Build the persisted settings and reject incompatible resumes before execution."""
    if not run.stages and (run.dir / "continuations.json").exists():
        raise Pause("Use --continue with the saved continuation limits")
    conf = {
        k: v
        for k, v in vars(run.cfg).items()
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
    if not run.cfg.lean_modules:
        conf.pop("lean_modules")
        conf.pop("lean_use")
    if run.cfg.review_schedule == "serial":
        conf.pop("review_schedule")
    if not run.cfg.automatic:
        for key in (
            "automatic",
            "until_selected",
            "discovery_cap",
            "discovery_rounds",
            "candidates_per_round",
            "campaign_cap",
        ):
            conf.pop(key)
    if run.cfg.until_solved:
        conf.update(cap=run.cfg.cap, seconds=run.cfg.seconds)
    else:
        conf.pop("until_solved")
        conf.pop("fixed_search_settings")
    if not run.cfg.adaptive_extra:
        conf.pop("adaptive_extra")
    if not run.cfg.exclude_ids:
        conf.pop("exclude_ids")
    if run.cfg.profile is None:
        conf.pop("profile")
    conf.update(topic=run.topic, campaign=run.budget.name, suite=digest(encode(suite)))
    f = run.dir / "run.json"
    if run.provider and (not f.exists() or json.loads(f.read_text()).get("synthetic")):
        conf["synthetic"] = True
    if f.exists() and (run.dir / "usage.json").is_file():
        from math_harness.integrity import simulated

        if simulated(
            json.loads(f.read_text()),
            json.loads((run.dir / "usage.json").read_text()),
            run.name,
        ) != bool(run.provider or run.cfg.demo):
            raise ValueError("Cannot mix simulated and live receipts in one job")
    if f.exists() and f.read_text() != encode(conf):
        previous = json.loads(f.read_text())
        previous.setdefault("raw_tokens", False)
        if previous.get("until_solved") and run.cfg.until_solved:
            for limit in ("cap", "seconds"):
                if previous[limit] is not None and conf[limit] is None:
                    raise ValueError("Retain saved " + limit + " guard on resume")
                previous[limit] = conf[limit]
        if run.cfg.automatic and previous.get("automatic"):
            for limit in ("discovery_cap", "campaign_cap"):
                if conf[limit] is not None and conf[limit] >= (previous[limit] or 0):
                    previous[limit] = conf[limit]
        adding_lean = not previous.get("lean") and run.cfg.lean
        if adding_lean:
            if run.cfg.lean_modules:
                previous.update(lean_modules=True, lean_use=run.cfg.lean_use)
            previous.update(
                lean=True,
                lean_repairs=run.cfg.lean_repairs,
                project=run.cfg.project,
            )
        if encode(previous) != encode(conf):
            raise ValueError("Changed configuration. Use a fresh name.")
    return conf
