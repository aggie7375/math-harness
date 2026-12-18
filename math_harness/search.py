"""Best-first bounded search. The scheduler, not a worker, owns every dispatch."""

import json
import re
import time

from math_harness import (
    deductions,
    experiments,
    lab,
    persistence,
    planning,
    progress,
    scheduling,
    stops,
    structures,
)
from math_harness.common import compact as compact
from math_harness.common import encode, repeated
from math_harness.common import parallel as parallel
from math_harness.common import proof as proof
from math_harness.lab import experiment
from math_harness.legacy_experiments import relevant_tools as relevant_tools
from math_harness.roles import STRATEGIES, VARIANTS
from math_harness.runtime import BudgetExhausted, Pause, digest, write


def focused_notes(notes, query):
    """Rank whole safe notes for this branch before packing the existing budget."""
    terms = deductions.terms(query)
    distinct = {encode(note): note for note in notes}
    return sorted(
        distinct.values(), key=lambda n: -len(terms & deductions.terms(n["body"]))
    )


def compact_output(value):
    if isinstance(value, dict):
        return {k: compact_output(v) for k, v in value.items()}
    if isinstance(value, list) and len(value) > 1:
        packed = {"ordered_runs_count_value": repeated(value)}
        if len(encode(packed)) < len(encode(value)):
            return packed
    return value


def identity(task):
    # Preserve case, internal whitespace and mathematical punctuation.
    return digest(task.strip())


class Search:
    def __init__(self, run, target, plan):
        self.r, self.target, self.plan = run, target, plan
        if persistence.policies(plan) != run.policies:
            raise Pause("Changed saved search or experiment policy")
        self.nodes = {}
        self.experiments = {}
        self.tools = dict(plan["tools"])
        self.active = run.coordinated
        self.register = deductions.Register(scoped=run.intelligent)
        self.bonus = 0
        self.eligible = None
        self.join = {}
        self.shared = {}
        self.draft_step = None
        self.pending = 0
        self.reserved = 0
        self.limit = run.cfg.search
        self.width = run.cfg.workers
        self.depth = run.cfg.depth
        self.current = []
        self.campaign = None
        self.total = 0
        self.roots = []
        self.schedule = []
        self.allocations = []
        self.recipe_policy = run.policies["recipe_policy"]
        self.current_policy = run.policies["search_policy"] == 1
        self.stages = {
            s["start"]: s["search"]
            for s in run.stages
            if s.get("kind", "search") in ("search", "rejected", "intake")
        }
        self.replay_until = max(self.stages, default=0)
        self.extension = False
        self.seen_drafts = set()
        self.objections = []
        self.review_index = 0
        self.repairs = 0
        self.repair_lead = None
        self.rejected = 0
        self.prior_steps = {}
        self.per_node = (
            max(4, self.limit) if self.active and run.cfg.adaptive_extra else 4
        )
        self.planner = None
        if run.intelligent:
            from math_harness.prooftrace import proof_like

            self.planner = planning.Planner(self, proof_like(run.target["attack"]))
        self.started = time.monotonic()

    def add(self, key, task, strategy, variant, parent=None, needs=()):
        depth = 0 if parent is None else self.nodes[parent]["depth"] + 1
        node = dict(
            id=key,
            task=task,
            strategy=strategy,
            variant=variant,
            parent=parent,
            needs=list(needs),
            depth=depth,
            children=[],
            history=[],
            status="ready",
            experiments=[],
            obstacles=[],
        )
        self.nodes[key] = node
        if parent is None:
            self.roots.append(key)
        else:
            self.nodes[parent]["children"].append(key)
        self.r.event(
            parent or "director", key, "assigned", dict(task=task, needs=needs)
        )
        return node

    def settle(self, n, status, why):
        n.update(status=status, reason=why)
        recipient = n["parent"] or "director"
        body = {"status": status, "why": why}
        if n["history"]:
            body["report"] = n["history"][-1]["step"]
        self.r.event(n["id"], recipient, "result", body)

    def refresh(self):
        scheduling.refresh(self)

    def priority(self, n):
        return sum(scheduling.factors(self, n).values())

    @staticmethod
    def worker_route(n):
        return (
            "blind"
            if n["id"].startswith("blind")
            else ("lemma" if n["parent"] else n["strategy"])
        )

    def work(self, n):
        key = n["id"]
        step = key + "-" + str(len(n["history"]) + 1)
        deps = {
            k: dict(
                task=self.nodes[k]["task"],
                status=self.nodes[k]["status"],
                evidence=self.nodes[k].get("answer"),
            )
            for k in n["needs"] + n["children"]
        }
        strategy = n["strategy"]
        approach = STRATEGIES[strategy]
        if self.active and "structure" in self.plan and not key.startswith("blind"):
            profile = self.plan["structure"]
            if n["parent"]:
                profile = structures.recognize(n["task"], self.tools)
            if method := structures.method(profile, strategy, len(n["history"])):
                approach = method["guidance"]
        instructions = approach + " " + VARIANTS[n["variant"]]
        context = dict(
            target=self.target,
            assignment=n["task"] if n["parent"] else "Entire target",
            approach=instructions,
            dependencies=deps,
            previous=n.get("answer"),
            experiments=[self.experiments[k] for k in n["experiments"]],
            remaining=dict(
                depth=self.depth - n["depth"], steps=self.limit - self.total
            ),
            recipes=self.tools,
            avoid=n["obstacles"],
        )
        if not key.startswith("blind") and not (
            self.planner and self.planner.independent(n)
        ):
            context["notes"] = self.plan["memory"]
            if self.plan.get("prior_results"):
                context["prior_results"] = self.plan["prior_results"]
                context["approach"] += (
                    " Verify cited inputs, cover the full statement and focus on remaining obligations."
                )
            if not n["parent"]:
                context["attack_brief"] = self.r.target["attack"]
                if scope := self.plan.get("literature"):
                    context["prior_claims_to_verify"] = scope
                    context["approach"] += (
                        " Focus on remaining cases. Verify any prior claims you use"
                        " and justify the full target."
                    )
        if self.r.cfg.profile and n["history"]:
            last = n["history"][-1]
            context["last_progress"] = {
                k: last[k] for k in ("deduction", "obstacle", "progress")
            }
        # If follow-ups differ from the initial question, retrieve related facts from other jobs.
        if n["parent"] and not key.startswith("blind"):
            local = self.r.dir / (key + ".notes.json")
            if not local.exists():
                write(local, self.r.store.recall(n["task"], self.r.name, 1200))
            context["notes"] = json.loads(local.read_text()) + context["notes"]
        if (
            self.total < self.replay_until
            and not (self.r.dir / (step + ".json")).is_file()
        ):
            raise Pause("Missing saved solver packet: " + step)
        if self.extension and context["previous"]:
            context["approach"] += (
                " Continue from the saved argument. Check its weakest step before using it."
                " Pursue the unresolved case or try a different construction."
                " Give a concrete new deduction or report stalled. Do not repeat prior work."
            )
        if self.plan.get("focused_context"):
            if "notes" in context:
                context["notes"] = focused_notes(
                    context["notes"], n["task"] + " " + " ".join(n["obstacles"])
                )
            context["experiments"] = [
                dict(test, output=compact_output(test["output"]))
                if "output" in test
                else test
                for test in context["experiments"]
            ]
        if self.active:
            context["method"] = deductions.METHODS[strategy]
            if not key.startswith("blind") and not n["parent"] and n["history"]:
                other_tests = {
                    k
                    for branch in self.roots
                    if not branch.startswith("blind") and branch != key
                    for k in self.nodes[branch]["experiments"]
                }
                optional = [
                    self.experiments[k]
                    for k in sorted(other_tests)
                    if k not in n["experiments"]
                    and (
                        progress.usable(self.experiments[k])
                        if self.current_policy
                        else "output" in self.experiments[k]
                    )
                ]
                if receipts := compact(optional, 550):
                    context["other_finite_tests"] = receipts
            context["recipes"] = self.recipes(n)
            if self.recipe_policy == 4:
                n["offered"] = list(context["recipes"])
                if len(n["offered"]) > 1:
                    context["preferred_recipe"] = n["offered"][0]
            if "notes" in context:
                context["notes"] = compact(
                    context["notes"], 900 if not n["history"] else 400
                )
            if not key.startswith("blind") and self.shared.get(key):
                context["provisional"] = self.shared[key]
            if key in self.join:
                context["synthesize"] = self.join[key]
            if n["history"] and n["history"][-1].get("flags"):
                context["recheck"] = n["history"][-1]["flags"]
                context["approach"] += (
                    " Rebuild independently. Previous report withheld for consistency review."
                )
        if self.campaign and self.campaign.pivot and not key.startswith("blind"):
            context["pivot"] = self.campaign.pivot
            context["prior_objections"] = compact(self.campaign.feedback[-2:], 1200)
            context["avoid"] = context["avoid"][-4:]
            context["closed_routes"] = compact(
                [
                    dict(method=m["strategy"], obstacle=m["history"][-1]["obstacle"])
                    for k in reversed(self.roots)
                    if k not in self.current
                    and not k.startswith("blind")
                    and (m := self.nodes[k])["history"]
                    and not m["history"][-1].get("flags")
                    and m["history"][-1]["step"] not in self.register.quarantine
                ][:4],
                800,
            )
        if n["history"] and n["history"][-1].get("advisories"):
            context["recovery"] = dict(
                reason="method changed",
                action="Justify the new approach and give concrete checks of its implications.",
            )
        if n.get("redirect"):
            context["recovery"] = n["redirect"]
            if self.repair_lead and not key.startswith("blind"):
                context["unverified_repair_lead"] = self.repair_lead
        if self.planner:
            self.planner.prompt(n, context)
        response = self.r.ask(
            step,
            "worker",
            route=self.worker_route(n),
            **context,
        )
        return step, response

    def test_recipe(self, n, name, args):
        return experiments.execute(self, n, name, args, experiment)

    def recipes(self, n):
        return experiments.recipes(self, n)

    def prime_experiment(self):
        experiments.prime(self)

    def prepare(self, batch):
        self.join = {}
        self.shared = {}
        for n in batch:
            key = n["id"]
            evidence = [
                {k: e[k] for k in ("step", "deduction", "boundary")}
                for e in self.register.visible(n)
            ]
            if self.planner and self.planner.independent(n):
                continue
            self.shared[key] = compact(evidence, 1200)[:2]
            if not self.join:
                step = key + "-" + str(len(n["history"]) + 1)
                if task := self.register.combine(n, self.shared[key], step):
                    self.join[key] = task

    def screen(self, n, a, step, index=-1):
        tested = any(
            (
                progress.usable(self.experiments[k])
                if self.current_policy
                else "output" in self.experiments[k]
            )
            for k in n["experiments"]
        )
        flags = deductions.inspect_packet(
            a, n["strategy"], tested, strict=bool(self.planner)
        )
        flags, hints = stops.classify(flags, self.r.recovery)
        if hints:
            n["history"][index]["advisories"] = hints
        detail = (
            self.planner.compare(n, a, step)
            if self.planner and not flags and index == -1
            else None
        )
        self.register.record(
            n,
            a,
            step,
            self.r.records[step]["output_hash"],
            flags,
            tested=tested,
            index=index,
            duplicate=detail.pop("duplicate_of", None) if detail else None,
        )
        if detail:
            self.planner.observe(n, a, step, detail)
            if self.current_policy and detail.get("overlap"):
                n["history"][index]["overlap"] = detail["overlap"]
        return flags

    def decompose(self, n, a):
        task = scheduling.lemma(self, n, a)
        if not task:
            return False
        n["status"] = "waiting"
        method = planning.specialist(task) if self.planner else "direct"
        child = self.add(n["id"] + "L0", task, method, n["variant"], n["id"])
        child["automatic_lemma"] = True
        return True

    def handle(self, n, step, a):
        self.total += 1
        if redirect := n.pop("redirect", None):
            stops.record(
                self.r,
                n["id"],
                redirect["reason"],
                redirect["action"],
                step + " " + a["decision"],
            )
        n["history"].append(
            dict(
                step=step,
                decision=a["decision"],
                expense=self.r.records[step]["expense"],
                claim=a["claim"],
                boundary=a["boundary"],
            )
        )
        if self.r.versioned:
            n["history"][-1]["output_hash"] = self.r.records[step]["output_hash"]
        n.update(answer=proof(a), difficulty=a["difficulty"])
        state = a["decision"]
        if self.r.cfg.profile:
            progress.record(n, a, scoped=bool(self.planner))
        if self.active:
            flags = self.screen(n, a, step)
            if flags:
                self.settle(n, "partial", "withheld: " + ", ".join(flags))
                return
        if self.r.cfg.profile and (reason := progress.stop_reason(n)):
            self.settle(n, "partial", reason)
            return
        if state in ("candidate", "stalled"):
            self.settle(n, state, a["boundary"])
            return
        if len(n["history"]) - self.prior_steps.get(
            n["id"], 0
        ) >= self.per_node and not (
            (self.campaign or self.r.recovery) and progress.productive(self, n)
        ):
            self.settle(n, "partial", "per-node iteration limit")
            return
        if self.active and state == "partial" and self.decompose(n, a):
            return
        if state == "experiment":
            try:
                args = json.loads(a["arguments"])
                self.test_recipe(n, a["experiment"], args)
            except (ValueError, RecursionError):
                self.redirect(n, "invalid experiment arguments")
            else:
                if (
                    self.r.recovery
                    and n["experiments"]
                    and "error" in self.experiments[n["experiments"][-1]]
                    and n["status"] == "ready"
                ):
                    self.redirect(n, "experiment failed")
        elif state == "delegate":
            if (
                n["depth"] >= self.depth
                or n["children"]
                or len(a["lemmas"]) + 1
                > self.limit - self.total - (self.pending if self.active else 0)
            ):
                self.redirect(n, "depth or redelegation limit", "partial")
                return
            seen = set()
            ancestor = n
            while ancestor:
                seen.add(identity(ancestor["task"]))
                ancestor = self.nodes.get(ancestor["parent"])
            for item in a["lemmas"]:
                key = identity(item["task"])
                if key in seen:
                    self.redirect(n, "cyclic or duplicate task", "stalled")
                    return
                seen.add(key)
            n["status"] = "waiting"
            for i, item in enumerate(a["lemmas"]):
                prefix = n["id"] + "L"
                self.add(
                    prefix + str(i),
                    item["task"],
                    n["strategy"],
                    n["variant"],
                    n["id"],
                    [prefix + str(j) for j in item["needs"]],
                )
        else:
            marker = re.sub(r"\s+", " ", a["next_step"].strip())
            if marker in n["obstacles"] or (
                not self.r.cfg.profile
                and not self.extension
                and len(n["obstacles"]) >= 2
            ):
                self.settle(n, "partial", "no further progress")
                return
            n["obstacles"].append(marker)

    def redirect(self, n, reason, status="partial"):
        """One distinct fallback per obstacle and branch, within existing limits."""
        if (
            not self.r.recovery
            or self.total + self.pending >= self.limit
            or reason in n.get("redirected", [])
            or n["id"].startswith("blind")
            or n["history"][-1].get("flags")
        ):
            self.settle(n, status, reason)
            return
        n.setdefault("redirected", []).append(reason)
        n["redirect"] = dict(
            reason=reason,
            action="Derive the missing implication directly, or refute it. Do not repeat this request. A failed test supplies no mathematical conclusion.",
        )
        n["status"] = "ready"

    def extend(self):
        # Keep old limits until the previous batches have replayed. They were
        # part of each worker prompt, and changing them invalidates its hash.
        self.limit = self.stages[self.total]
        # Only new batches may see renewed scope. Earlier prompts must replay exactly.
        self.plan.update(self.r.renewals.get(self.limit, {}))
        self.extension = True
        self.eligible = None
        if not self.active and any(
            stage["start"] == self.total and stage.get("coordinated")
            for stage in self.r.stages
        ):
            # Preserve old input hashes until the first new dispatch. Rebuild from immutable packets.
            self.active = True
            self.plan = dict(self.plan, memory=[])
            self.tools.update(
                {
                    name: lab.RECIPES[name]
                    for name in ("unimodality", "q_narayana", "gaussian_ratio")
                }
            )
            for n in self.nodes.values():
                n["obstacles"] = []
                for index, h in enumerate(n["history"]):
                    a = self.r.records[h["step"]]["output"]
                    if (
                        not self.screen(n, a, h["step"], index)
                        and a["decision"] == "partial"
                    ):
                        n["obstacles"].append(a["next_step"])
                if not n.get("answer") and n["history"]:
                    n["status"] = "partial"
            self.prime_experiment()
        self.prior_steps = {k: len(n["history"]) for k, n in self.nodes.items()}
        self.per_node = max(
            4, (self.limit - self.total + len(self.roots) - 1) // len(self.roots)
        )
        for key in self.roots:
            n = self.nodes[key]
            if n["status"] in ("partial", "pruned") and not (
                self.rejected
                and (
                    key.startswith("blind")
                    or (n["history"] and n["history"][-1].get("flags"))
                )
            ):
                if self.objections and not key.startswith("blind"):
                    n["redirect"] = dict(
                        reason="review objection",
                        action="Resolve the objection independently with a distinct argument.",
                        objection=self.objections[-1],
                    )
                n["status"] = "ready"
                n.pop("reason", None)
        self.r.event(
            "director", "*", "continuation", dict(start=self.total, limit=self.limit)
        )

    def checkpoint(self):
        if self.total < self.replay_until:
            return
        if self.planner:
            self.planner.save()
        if self.active:
            write(self.r.dir / "register.json", self.register.export())
        write(
            self.r.dir / "tree.json",
            dict(
                nodes=self.nodes,
                experiments=self.experiments,
                attempts=self.total,
                elapsed=round(time.monotonic() - self.started, 3),
                batches=self.schedule,
                **({"allocations": self.allocations} if self.current_policy else {}),
            ),
        )

    def run(self):
        routes = scheduling.routes(self, self.plan["routes"]) if not self.roots else []
        for i, (strategy, variant) in enumerate(routes):
            self.add(
                "blind" if self.r.cfg.blind and i == 1 else "branch" + str(i),
                self.target["statement"],
                strategy,
                variant,
            )
        if routes:
            self.current = self.roots[:]
            if self.active:
                self.prime_experiment()
        if self.campaign:
            self.campaign.start()
        self.checkpoint()
        while not (
            self.rejected
            and any(self.nodes[k]["status"] == "candidate" for k in self.current)
        ) and (
            self.total < self.limit
            or self.total in self.stages
            or scheduling.maybe_extra(self)
        ):
            if self.total in self.stages:
                self.extend()
            batch = scheduling.batch(self)
            if not batch:
                break
            if self.planner:
                self.planner.allocate(batch)
            if self.active:
                self.prepare(batch)
            responses = parallel([lambda n=n: self.work(n) for n in batch], self.width)
            self.pending = len(batch)
            self.reserved = 0
            for n, (step, ans) in zip(batch, responses):
                self.pending -= 1
                self.handle(n, step, ans)
            scheduling.after_batch(self, batch)
            self.checkpoint()
            if self.campaign:
                self.campaign.save("searching")
            if any(self.nodes[k]["status"] == "candidate" for k in self.current) and (
                not self.r.cfg.blind
                or (self.nodes["blind"]["history"] and self.nodes["branch0"]["history"])
            ):
                break
        for n in self.nodes.values():
            if not self.campaign and n["status"] in ("ready", "waiting"):
                self.settle(n, "pruned", "search bound or candidate found")
        self.checkpoint()
        roots = [
            self.nodes[k]
            for k in self.current
            if self.nodes[k]["history"]
            and (
                not self.campaign
                or len(self.nodes[k]["history"]) > self.prior_steps.get(k, 0)
            )
        ]
        candidates = [n for n in roots if n["status"] == "candidate"]
        if self.r.enhanced:
            from math_harness.prooftrace import simplicity

            candidates.sort(
                key=lambda n: simplicity(
                    n["answer"]["proof"], self.planner.known if self.planner else None
                )["score"]
            )
        partials = [
            n
            for n in roots
            if n["status"] == "partial"
            and "answer" in n
            and (not self.active or n["history"][-1].get("score", 0) > 0)
        ]
        if candidates:
            self.draft_step = candidates[0]["history"][-1]["step"]
        if self.r.cfg.profile:
            partials = [
                n
                for n in partials
                if n.get("reason")
                not in ("shared obstacle", "two attempts without a new deduction")
                and any(h["progress"] == "advance" for h in n["history"])
            ]
        if candidates and self.rejected:
            return candidates[0]["answer"]
        if not candidates and len(partials) < 2:
            return None
        if len(candidates) == 1 and not partials:
            return candidates[0]["answer"]
        evidence = [n["answer"] for n in candidates + partials]
        # A single complete branch is usable without a paid synthesis of identical answers.
        if candidates and len({digest(a["proof"]) for a in evidence}) == 1:
            return candidates[0]["answer"]
        suffix = f"-{self.limit}" if self.extension else ""
        if self.rejected:
            suffix += f"-alternative-{self.rejected}"
        if self.campaign:
            suffix = f"-wave-{len(self.campaign.waves)}"
        gate = self.r.dir / ("synthesis-plan" + suffix + ".json")
        if not gate.exists():
            room = bool(self.r.affordable([None], role="synthesis"))
            if not room and not candidates:
                raise BudgetExhausted("Need capacity for synthesis and review")
            write(gate, {"synthesize": room})
        if not json.loads(gate.read_text())["synthesize"]:
            return candidates[0]["answer"]
        self.draft_step = "synthesis" + suffix
        return self.r.ask(
            self.draft_step,
            "synthesis",
            target=self.target,
            branches=evidence,
            experiments=self.experiments,
        )
