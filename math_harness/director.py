"""Sequence discovery, literature clearance, proof search, review and handoff."""

import json
import threading

from math_harness import (
    completion,
    costs,
    deductions,
    discovery,
    dispatch,
    endurance,
    lab,
    literature,
    novelty,
    outcomes,
    profiles,
    progress,
    pursuit,
    reviews,
    structures,
    targets,
)
from math_harness.common import compact
from math_harness.config import Config as Config
from math_harness.config import compatible_settings, new_budget, valid_name
from math_harness.formal import Lean, formalize
from math_harness.learning import benchmark, policy
from math_harness.runtime import (
    BudgetExhausted,
    Pause,
    Store,
    agent,
    digest,
    encode,
    lock,
    stamp,
    write,
)
from math_harness.search import Search


class Run:
    def __init__(self, cfg, name, topic, budget=None, provider=None, *, stages=()):
        self.stages = stages
        self.stage = "discovery"
        self.approved = None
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
        return dispatch.dispatch(self, step, role, route, inputs, agent)

    def finish(self, status, note):
        if status in ("human_review", "demo_complete") and self.stage != "human_review":
            raise Pause("Missing approved handoff")
        return completion.finish(self, status, note)

    def run(self, suite=None):
        self.enhanced = self.enhanced and self.coordinated
        self.knowledge = self.knowledge and self.enhanced
        self.intelligent = self.intelligent and self.knowledge
        with lock(self.dir / ".lock"):
            conf = compatible_settings(self, suite)
            f = self.dir / "run.json"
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
            with completion.session(self):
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
        frozen = self.select_candidate(target)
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
            return self.reserved(frozen, ledger, key)

    def select_candidate(self, target):
        self.stage = "selected"
        self.clearance = None
        self.selected = targets.freeze(target)
        return self.selected.copy()

    def screen_candidate(self, step, frozen, *, restored=False):
        """Bind a new review or a verified checkpoint to its precise question."""
        if self.stage != "selected" or frozen != self.selected:
            raise Pause("Fixed target does not match the original clearance")
        self.stage = "literature_screening"
        if restored:
            first = self.records[step]["output"]
            if self.knowledge:
                first = literature.gate(
                    first, literature.read(self.dir, step)["evidence"]
                )
        else:
            first = self.literature_review(step, frozen, phase="before investigation")
        if first["decision"] == "clear":
            packet = self.records.get(step)
            if (
                not packet
                or packet["role"] != "priority"
                or packet["output"]["decision"] != "clear"
                or packet["output_hash"] != digest(encode(packet["output"]))
            ):
                raise Pause("Missing or changed initial literature review")
            self.clearance = digest(encode([step, frozen, first]))
            self.stage = "cleared"
        elif restored:
            raise Pause("Fixed target does not match the original clearance")
        return first

    def reserved(self, frozen, ledger, key, first=None):
        """Record one outcome and always release the caller's locked reservation."""
        self.event("director", "*", "reserved", frozen)
        try:
            if first is None:
                first = self.screen_candidate(self.initial_review, frozen)
                if self.staged and first["decision"] == "clear":
                    self.discovery["cleared"] = True
                    discovery.remember(self, self.target, "attempted")
            if first["decision"] == "clear":
                status = self.investigate(frozen, first)
            else:
                status = self.finish(first["decision"], first["closest"])
            write(
                ledger, dict(job=self.name, status=status, target=frozen, utc=stamp())
            )
            return status
        finally:
            self.event("director", "*", "released", key)

    def investigate(self, frozen, first):
        if (
            self.stage != "cleared"
            or not self.target
            or targets.freeze(self.target) != frozen
            or self.clearance != digest(encode([self.initial_review, frozen, first]))
        ):
            raise Pause("Fixed target does not match the original clearance")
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
            self.stage = "proof_search"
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

        if self.stage != "proof_search" or draft["decision"] != "candidate":
            raise Pause("Review requires a candidate from proof search")
        self.approved = None
        self.stage = "candidate_review"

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
        self.approved = digest(encode([context, ref, check]))
        return "pass", dict(context=context, ref=ref, check=check)

    def handoff(self, frozen, first, context, ref, check):
        cfg = self.cfg
        draft = context["draft"]
        h = context["draft_sha256"]
        if (
            self.stage != "candidate_review"
            or self.approved != digest(encode([context, ref, check]))
            or self.clearance != digest(encode([self.initial_review, frozen, first]))
            or context["target"] != frozen
            or h != digest(encode(draft))
            or draft["decision"] != "candidate"
            or ref["decision"] != "pass"
            or not check
            or check["decision"] != "pass"
        ):
            raise Pause("Handoff requires two approvals on the unchanged candidate")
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
            self.stage = "formal_verification"
            if cfg.lean_modules:
                from math_harness import modular

                outcome, note = modular.formalize(self, frozen, draft)
            else:
                outcome, note = formalize(self, frozen, draft)
            if outcome != "human_review":
                return self.finish(outcome, note)
        self.stage = "human_review"
        return self.finish(
            "demo_complete" if cfg.demo else "human_review", root["handoff"]
        )
