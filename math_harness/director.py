"""Sequence discovery, literature clearance, proof search, review and handoff."""

import json
import threading

from math_harness import (
    completion,
    dispatch,
    endurance,
    literature,
    novelty,
    persistence,
    pursuit,
    reviews,
    routing,
    targets,
)
from math_harness.config import Config as Config
from math_harness.config import compatible_settings, new_budget, valid_name
from math_harness.formal import Lean, formalize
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
        self.replaying_selection = bool(stages and stages[-1].get("renew_target"))
        self.stage = "discovery"
        self.approved = None
        self.cfg = cfg
        self.name = valid_name(name)
        if cfg.blind and not cfg.demo and not provider:
            routes = routing.policy(Store(cfg.home), cfg.area, cfg.strategies)
            routing.check_blind(self, routes)
        self.dir = cfg.home / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.budget = budget or new_budget(cfg, name)
        self.budget.configure(cfg, investigation=True)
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
        self.formal_retry = None
        self.archived_refresh = False
        self.archived_round = False
        self.tree = None
        self.target = None
        self.lean = None
        self.plan = {}
        self.unmetered = False
        self.events = []
        self.novelty = {}
        self.selection = None
        persistence.initialize(self)
        self.discovery = dict(
            scope="unknown", leads=[], profile=cfg.profile, status="paused"
        )
        self.lead_reports = {}
        self.partial_results = {}
        self.baseline = None
        self.initial_review = "before"
        self.intake = next((s for s in stages if s.get("kind") == "intake"), None)
        self.formal_limit = max(
            [cfg.lean_repairs]
            + [s["lean_repairs"] for s in stages if "lean_repairs" in s]
        )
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
        return self.budget.authorize(role, routes)

    def ask(self, step, role, route=None, **inputs):
        return dispatch.dispatch(self, step, role, route, inputs, agent)

    def finish(self, status, note):
        if status in ("human_review", "demo_complete") and self.stage != "human_review":
            raise Pause("Missing approved handoff")
        return completion.finish(self, status, note)

    def run(self, suite=None):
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
                try:
                    persistence.verify(self.dir, done["evidence"])
                except ValueError as exc:
                    raise Pause(str(exc)) from exc
                print(self.name, "Already completed", done["status"])
                return done["status"]
            persistence.freeze(self, conf)
            with completion.session(self):
                if suite:
                    from math_harness.learning import benchmark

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
        report = novelty.screen_stage(self, stage, spec)
        self.novelty[stage] = report
        self.event(
            "director",
            "priority",
            "novelty",
            dict(stage=stage, decision=report["decision"], gaps=report["gaps"]),
        )
        return report

    def literature_review(self, step, frozen, **context):
        return literature.review(self, step, frozen, **context)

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
                    self.stage = "novelty_screening"
                    return self.finish("uncertain", novelty.reason(early))
        inputs, prior = pursuit.prepare(self)
        if self.cfg.automatic:
            return pursuit.pursue(self, inputs, prior)
        target, reason = pursuit.select(self, inputs, prior)
        if not target:
            return self.finish("skipped", reason)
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
        if self.source_review:
            self.candidate_lead = targets.candidate_lead(target, self.selection)
        return self.selected.copy()

    def screen_candidate(self, step, frozen, *, restored=False):
        """Bind a new review or a verified checkpoint to its precise question."""
        if self.stage != "selected" or frozen != self.selected:
            raise Pause("Fixed target does not match the original clearance")
        self.stage = "literature_screening"
        if restored:
            first = literature.restore(self, step, frozen)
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
                if self.intake:
                    first = literature.reconsider(self, frozen, first)
                if self.staged and first["decision"] == "clear":
                    pursuit.cleared(self)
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
            write(f, routing.build_plan(self, frozen))
        self.plan = json.loads(f.read_text())
        if self.versioned:
            persistence.check_plan(self.plan, frozen)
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
            routing.check_blind(self, self.plan["routes"])
        if cfg.automatic and (self.dir / "proof-search.json").exists():
            self.discovery["phase"] = "proof_search_started"
        self.renewals = {}
        if self.stages:
            stop = literature.bounded_renewal(self, frozen)
            if stop:
                return self.finish(stop["decision"], stop["closest"])
        self.tree = Search(self, frozen, self.plan)
        if cfg.until_solved:
            endurance.pin(self, frozen)
            try:
                self.open_search = self.tree.campaign = endurance.Campaign(
                    self, self.tree
                )
                return self.solve(frozen, first)
            except endurance.PriorClaim as conflict:
                self.stage = "literature_refresh"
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
            if draft and reviews.quarantine(self.tree, self.tree.draft_step, draft):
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
                    if reviews.alternative(self, feedback):
                        continue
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
        if self.stage != "proof_search" or draft["decision"] != "candidate":
            raise Pause("Review requires a candidate from proof search")
        self.approved = None
        self.stage = "candidate_review"

        result, feedback = reviews.evaluate(self, frozen, draft)
        if result == "pass":
            self.approved = digest(
                encode([feedback["context"], feedback["ref"], feedback["check"]])
            )
        return result, feedback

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
        for stage in self.stages:
            if stage.get("kind") == "refresh":
                refresh = "refresh-evidence-" + str(stage["search"])
        if self.open_search:
            refresh = self.open_search.final_review_step()
        self.stage = "literature_refresh"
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
            self.open_search.clearance = literature.clearance_epoch(self, refresh)
        self.stage = "candidate_review"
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
                and not self.budget.authorize("formal")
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
