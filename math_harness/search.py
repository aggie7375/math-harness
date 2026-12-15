"""Best-first bounded search. The scheduler, not a worker, owns every dispatch."""

import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from math_harness import deductions, lab, planning, progress, structures
from math_harness.lab import experiment
from math_harness.roles import STRATEGIES, VARIANTS
from math_harness.runtime import BudgetExhausted, Pause, digest, encode, write


def identity(task):
    # Preserve case, internal whitespace and mathematical punctuation.
    return digest(task.strip())


def proof(answer):
    return {
        k: answer[k]
        for k in ("decision", "claim", "proof", "checks", "boundary", "next_step")
    }


def compact(items, limit):
    """Pack only whole optional items. Mandatory facts never use this path."""
    packed = []
    for item in items:
        cost = len(encode(item))
        if cost <= limit:
            packed.append(item)
            limit -= cost
    return packed


def parallel(actions, width):
    with ThreadPoolExecutor(max_workers=width) as pool:
        jobs = [pool.submit(f) for f in actions]
        return [f.result() for f in jobs]


def relevant_tools(text, tools):
    """Select only available recipes with a matching mathematical input."""
    text = text.casefold()
    keys = set()

    def has(pattern):
        return re.search(pattern, text) is not None

    digit = has(r"digit[ -]?sum|sum of (?:the )?digits|thue.morse")
    if has(
        r"compositional inverse|formal (?:power )?series|series reversion|inverse series"
    ) or (digit and "inverse" in text):
        keys.add("series_inverse")
        if digit:
            keys.add("digit_inverse")
            if has(r"frequency|density|runs?|consecutive"):
                keys.add("digit_runs")
    if has(
        r"\b(?:graphs?|trees?|cliques?|ramsey|vertices|chromatic|adjacency|triangles? in a graph)\b"
    ):
        keys.add("graph")
    if has(r"\b(?:sat|cnf|boolean|clauses?|satisfiability|k.colou?r(?:able|ing))\b"):
        keys.add("sat")
    polynomial = has(r"polynomial|diophantine|integer roots?")
    if polynomial:
        keys.update(("poly_factor", "smt"))
    if has(r"gaussian (?:binomial|coefficient)|q[ -]?binomial|narayana"):
        keys.add("gaussian_ratio")
    if has(r"narayana|g\(2m,\s*m\).*g\(n,\s*k\)"):
        keys.add("q_narayana")
    if has(r"unimodal|log[ -]?concav|coefficient|narayana"):
        keys.add("unimodality")
    if has(
        r"\b(?:primes?|primality|composite|divisib\w*|integer factori[sz]\w*|prime factors?)\b"
    ):
        keys.add("composite")
        # These adapters all provide integer factorization. Advertise one.
        for name in ("pari", "sage", "wolfram"):
            if name in tools:
                keys.add(name)
                break
    return {key: tools[key] for key in sorted(keys & tools.keys())}


class Search:
    def __init__(self, run, target, plan):
        self.r, self.target, self.plan = run, target, plan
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
        self.stages = {s["start"]: s["search"] for s in run.stages}
        self.replay_until = max(self.stages, default=0)
        self.extension = False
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
        # Propagate failed prerequisites and schedule parents after all child tasks terminate.
        while True:
            changed = False
            for n in reversed(list(self.nodes.values())):
                if n["status"] not in ("ready", "waiting"):
                    continue
                deps = [self.nodes[k]["status"] for k in n["needs"]]
                if any(s in ("stalled", "partial", "pruned") for s in deps):
                    self.settle(n, "pruned", "failed prerequisite")
                    changed = True
                elif n["status"] == "waiting" and all(
                    self.nodes[k]["status"] not in ("ready", "waiting")
                    for k in n["children"]
                ):
                    n["status"] = "ready"
                    changed = True
            if not changed:
                return

    def priority(self, n):
        if self.r.cfg.blind and n["id"] == "blind" and not n["history"]:
            return 20
        if n["parent"] is None and not n["history"]:
            return 10
        solved = sum(self.nodes[k]["status"] == "candidate" for k in n["children"])
        diff = {"easy": 1, "medium": 0, "hard": -1}[n.get("difficulty", "medium")]
        return (
            (2 * n["history"][-1].get("score", 0) if n["history"] else 0)
            + (self.planner.priority(n) if self.planner else 0)
            + (5 if n.get("automatic_lemma") and not n["history"] else 0)
            + 4 * solved
            + 2 * len(n["experiments"])
            + diff
            + int(n["parent"] is not None)
            - 2 * len(n["obstacles"])
            - len(n["history"])
            - 0.25 * len(n["needs"])
            - min(3, sum(h["expense"] for h in n["history"]) / self.r.cfg.reserve)
        )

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
                    if k not in n["experiments"] and "output" in self.experiments[k]
                ]
                if receipts := compact(optional, 550):
                    context["other_finite_tests"] = receipts
            context["recipes"] = self.recipes(n)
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
        key = digest(encode([name, args]))
        if key in n["experiments"]:
            self.settle(n, "stalled", "repeated experiment")
            return
        if key not in self.experiments:
            if len(self.experiments) >= self.r.cfg.experiments:
                self.settle(n, "partial", "experiment limit")
                return
            receipt = dict(name=name, arguments=args)
            cached = self.r.dir / ("experiment-" + key + ".json")
            if cached.exists():
                saved = json.loads(cached.read_text())
                if saved["hash"] != digest(encode(saved["data"])) or any(
                    saved["data"].get(k) != v for k, v in receipt.items()
                ):
                    raise Pause("Experiment receipt changed")
                receipt = saved["data"]
            try:
                if not cached.exists():
                    receipt["output"] = experiment(
                        name,
                        args,
                        min(12, self.r.budget.remaining()),
                    )
            except (ValueError, subprocess.TimeoutExpired, OSError) as exc:
                receipt["error"] = str(exc)[:400]
            if not cached.exists():
                write(cached, dict(data=receipt, hash=digest(encode(receipt))))
            self.experiments[key] = receipt
        n["experiments"].append(key)
        self.r.event("lab", n["id"], "experiment", self.experiments[key])

    def recipes(self, n):
        if not self.r.cfg.experiments:
            return {}
        if self.limit - self.total <= 1 and not n["experiments"]:
            return {}
        text = (self.target["statement"] + " " + n["task"]).casefold()
        if self.plan.get("recipe_policy") == 3:
            if len(self.experiments) >= self.r.cfg.experiments:
                return {}
            names = set(self.plan.get("structure", {}).get("recipes", []))
            follow = n.get("answer", {}).get("next_step", "")
            if n["parent"] or follow:
                names.update(
                    structures.recognize(
                        (n["task"] if n["parent"] else "") + " " + follow, self.tools
                    )["recipes"]
                )
            return {k: self.tools[k] for k in sorted(names & self.tools.keys())}
        if self.plan.get("recipe_policy") == 2:
            if len(self.experiments) >= self.r.cfg.experiments:
                return {}
            return relevant_tools(
                text + " " + n.get("answer", {}).get("next_step", ""), self.tools
            )
        # Older saved plans must reconstruct the original worker prompt.
        if self.r.enhanced:
            text += " " + n.get("answer", {}).get("next_step", "").casefold()
            digit = bool(
                re.search(r"digit[ -]?sum|sum of (?:the )?digits|thue.morse", text)
            )
            if re.search(
                r"compositional inverse|formal (?:power )?series|series reversion|inverse series",
                text,
            ) or (digit and "inverse" in text):
                keys = ["series_inverse"]
                if digit:
                    keys.insert(0, "digit_inverse")
                    if self.planner and re.search(
                        r"frequency|density|runs?|consecutive", text
                    ):
                        keys.insert(0, "digit_runs")
                return {k: self.tools[k] for k in keys if k in self.tools}
        keys = {"smt", "sat"}
        if re.search("graph|tree|clique|ramsey|cycle", text):
            keys.add("graph")
        if re.search("polynom|gaussian|narayana|unimodal|coefficient|q-binomial", text):
            keys.update(("poly_factor", "unimodality", "gaussian_ratio"))
        if (
            "narayana" in text
            or "2505.09821" in text
            or "2505.09821" in self.target["identity"]
        ):
            keys.add("q_narayana")
        if re.search("prime|divisib|composite|factor|integer", text) or len(keys) == 2:
            keys.update(("composite", "pari", "sage", "wolfram", "poly_factor"))
        return {k: self.tools[k] for k in sorted(keys & self.tools.keys())}

    def prime_experiment(self):
        if self.plan.get("recipe_policy") == 3:
            probe = self.plan.get("structure", {}).get("probe")
            if probe and len(self.experiments) < self.r.cfg.experiments:
                for key in self.roots:
                    node = self.nodes[key]
                    if not key.startswith("blind") and node["strategy"] in (
                        "counter",
                        "experiment",
                    ):
                        self.test_recipe(node, *probe)
                        break
            return
        # Legacy plans must replay their historical source-specific probes.
        text = re.sub(r"\s+", "", self.target["statement"]).casefold()
        digit = (
            self.r.enhanced
            and self.target["identity"].casefold().removeprefix("arxiv:")
            == "1810.03533#conjecture-2.15"
            and "inverse" in text
            and ("digit" in text or "thue" in text)
        )
        runs = False
        if self.planner:
            from math_harness.scouting import identity as source_key

            source = source_key(self.target["identity"])
            if "inverse" in text and ("digit" in text or "thue" in text):
                digit = source == "1810.03533#conjecture-2.15"
                runs = source == "1810.03533#conjecture-2.16"
        if not self.r.cfg.experiments or not (
            runs
            or digit
            or (
                "2505.09821" in deductions.source_ids(self.target["identity"])
                and "g(2m,m)g(n,k)g(n,k+m)/g(n,m)" in text
                and "unimodal" in text
            )
        ):
            return
        for key in self.roots:
            n = self.nodes[key]
            if len(self.experiments) >= self.r.cfg.experiments:
                return
            if n["strategy"] in ("experiment", "counter") and not key.startswith(
                "blind"
            ):
                if runs:
                    self.test_recipe(n, "digit_runs", [7, 128])
                    break
                if digit:
                    self.test_recipe(n, "digit_inverse", [7, 96])
                    break
                self.test_recipe(n, "q_narayana", [[0, 8], [0, 8], [0, 8]])
                break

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
        tested = any("output" in self.experiments[k] for k in n["experiments"])
        flags = deductions.inspect_packet(
            a, n["strategy"], tested, strict=bool(self.planner)
        )
        self.register.record(
            n,
            a,
            step,
            self.r.records[step]["output_hash"],
            flags,
            tested=tested,
            index=index,
        )
        return flags

    def decompose(self, n, a):
        if (
            not n["history"][-1]["score"]
            or n["children"]
            or n["depth"] >= self.depth
            or self.limit - self.total - self.pending - self.reserved < 2
            or n["id"].startswith("blind")
        ):
            return False
        task = (planning.lemma if self.planner else deductions.lemma)(a, n["task"])
        if not task or any(
            progress.similar(task, m["task"]) for m in self.nodes.values()
        ):
            return False
        gate = self.r.dir / ("lemma-plan-" + n["history"][-1]["step"] + ".json")
        if not gate.exists():
            if self.total < self.replay_until:
                raise Pause("Missing lemma allocation")
            room = (
                self.r.budget.capacity(self.r.cfg.reserve)
                >= 6 + self.r.cfg.formal_calls + self.reserved
            )
            write(gate, dict(granted=room))
        if not json.loads(gate.read_text())["granted"]:
            return False
        self.reserved += 2
        n["status"] = "waiting"
        method = planning.specialist(task) if self.planner else "direct"
        child = self.add(n["id"] + "L0", task, method, n["variant"], n["id"])
        child["automatic_lemma"] = True
        return True

    def handle(self, n, step, a):
        self.total += 1
        n["history"].append(
            dict(
                step=step,
                decision=a["decision"],
                expense=self.r.records[step]["expense"],
                claim=a["claim"],
                boundary=a["boundary"],
            )
        )
        n.update(answer=proof(a), difficulty=a["difficulty"])
        state = a["decision"]
        reason = (
            progress.record(n, a, scoped=bool(self.planner))
            if self.r.cfg.profile
            else None
        )
        if self.active:
            flags = self.screen(n, a, step)
            if flags:
                self.settle(n, "partial", "withheld: " + ", ".join(flags))
                return
            if self.planner:
                self.planner.observe(n, a, step)
            if (
                state == "partial"
                and len(n["history"]) >= 2
                and all(
                    h["progress"] in ("blocked", "reformulation")
                    for h in n["history"][-2:]
                )
            ):
                reason = "two attempts without a new deduction"
        if reason:
            self.settle(n, "partial", reason)
            return
        if state in ("candidate", "stalled"):
            self.settle(n, state, a["boundary"])
            return
        if len(n["history"]) - self.prior_steps.get(
            n["id"], 0
        ) >= self.per_node and not (self.campaign and n["history"][-1].get("score")):
            self.settle(n, "partial", "per-node iteration limit")
            return
        if self.active and state == "partial" and self.decompose(n, a):
            return
        if state == "experiment":
            try:
                args = json.loads(a["arguments"])
                self.test_recipe(n, a["experiment"], args)
            except (ValueError, RecursionError):
                self.settle(n, "partial", "invalid experiment arguments")
        elif state == "delegate":
            if (
                n["depth"] >= self.depth
                or n["children"]
                or len(a["lemmas"]) + 1
                > self.limit - self.total - (self.pending if self.active else 0)
            ):
                self.settle(n, "partial", "depth or redelegation limit")
                return
            seen = set()
            ancestor = n
            while ancestor:
                seen.add(identity(ancestor["task"]))
                ancestor = self.nodes.get(ancestor["parent"])
            for item in a["lemmas"]:
                key = identity(item["task"])
                if key in seen:
                    self.settle(n, "stalled", "cyclic or duplicate task")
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

    def extend(self):
        # Keep old limits until the previous batches have replayed. They were
        # part of each worker prompt, and changing them invalidates its hash.
        self.limit = self.stages[self.total]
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
            if n["status"] == "partial":
                n["status"] = "ready"
                n.pop("reason", None)
        self.r.event(
            "director", "*", "continuation", dict(start=self.total, limit=self.limit)
        )

    def maybe_extra(self):
        if not self.active or self.extension or self.bonus >= self.r.cfg.adaptive_extra:
            return False
        eligible = [
            key
            for key in self.schedule[-1]
            if self.nodes[key]["status"] == "ready"
            and self.nodes[key]["history"][-1].get("score", 0) >= 2
        ]
        if not eligible:
            return False
        path = self.r.dir / f"allocation-{self.total}.json"
        if not path.exists():
            if self.total < self.replay_until:
                raise Pause("Missing historical allocation")
            room = (
                self.r.budget.capacity(self.r.cfg.reserve) > 4 + self.r.cfg.formal_calls
            )
            write(path, dict(granted=room, eligible=eligible))
        saved = json.loads(path.read_text())
        if saved["eligible"] != eligible or not saved["granted"]:
            return False
        self.eligible = eligible
        self.limit += 1
        self.bonus += 1
        self.per_node += 1
        return True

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
            ),
        )

    def run(self):
        routes = self.plan["routes"] if not self.roots else []
        if self.planner:
            routes = self.planner.routes(routes)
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
        while (
            self.total < self.limit or self.total in self.stages or self.maybe_extra()
        ):
            if self.total in self.stages:
                self.extend()
            self.refresh()
            ready = [
                n
                for n in self.nodes.values()
                if n["status"] == "ready"
                and (self.eligible is None or n["id"] in self.eligible)
                and all(self.nodes[k]["status"] == "candidate" for k in n["needs"])
            ]
            if not ready:
                if self.total < self.replay_until:
                    raise Pause("Incomplete search replay")
                break
            ready.sort(key=lambda n: -self.priority(n))
            # Explore remaining independent approaches while no complete proof is available.
            batch = ready[: min(self.width, self.limit - self.total)]
            if self.planner and self.planner.strong and not self.total:
                batch = batch[:2]
            # Persist batch membership so a restart never changes context or dispatches siblings twice.
            checkpoint = self.r.dir / ("batch-" + str(self.total) + ".json")
            if checkpoint.exists():
                saved = json.loads(checkpoint.read_text())
                if (
                    not saved
                    or len(saved) > len(batch)
                    or len(set(saved)) != len(saved)
                    or not set(saved) <= {n["id"] for n in ready}
                ):
                    raise Pause("Invalid batch membership")
                batch = [self.nodes[k] for k in saved]
            else:
                if self.total < self.replay_until:
                    raise Pause("Missing historical batch")
                spare = self.r.budget.capacity(self.r.cfg.reserve) - (
                    4 + self.r.cfg.formal_calls
                )
                if spare < 1:
                    raise BudgetExhausted(
                        "Reserve capacity for a draft and its mandatory review steps"
                    )
                if self.planner:
                    # A lemma is useful only if its parent can use the answer.
                    merges = {n["parent"] for n in batch if n.get("automatic_lemma")}
                    spare = max(1, min(spare, self.limit - self.total) - len(merges))
                batch = batch[: min(len(batch), spare)]
                width = self.r.affordable([self.worker_route(n) for n in batch])
                if not width:
                    raise BudgetExhausted(
                        "Cost cap reached while preserving mandatory review capacity"
                    )
                batch = batch[:width]
                write(checkpoint, [n["id"] for n in batch])
            if self.campaign:
                # Renew before dispatch and recheck review headroom, even on a
                # partially completed batch whose original reservation has expired.
                missing = [
                    n
                    for n in batch
                    if not (
                        self.r.dir
                        / (n["id"] + "-" + str(len(n["history"]) + 1) + ".json")
                    ).exists()
                ]
                if missing:
                    self.campaign.fresh()
                    if (
                        self.r.budget.capacity(self.r.cfg.reserve)
                        < len(missing) + 4 + self.r.cfg.formal_calls
                    ):
                        raise BudgetExhausted(
                            "Preserve room for the remaining batch and review"
                        )
            self.schedule.append([n["id"] for n in batch])
            for n in batch:
                n["priority"] = self.priority(n)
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
            if self.r.cfg.profile:
                shared_roots = [
                    k
                    for k in self.roots
                    if not self.planner or not k.startswith("blind")
                ]
                for n in progress.shared(self.nodes, shared_roots, self.prior_steps):
                    if n["status"] == "ready":
                        self.settle(n, "partial", "shared obstacle")
            self.refresh()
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
        if not candidates and len(partials) < 2:
            return None
        if len(candidates) == 1 and not partials:
            return candidates[0]["answer"]
        evidence = [n["answer"] for n in candidates + partials]
        # A single complete branch is usable without a paid synthesis of identical answers.
        if candidates and len({digest(a["proof"]) for a in evidence}) == 1:
            return candidates[0]["answer"]
        suffix = f"-{self.limit}" if self.extension else ""
        if self.campaign:
            suffix = f"-wave-{len(self.campaign.waves)}"
        gate = self.r.dir / ("synthesis-plan" + suffix + ".json")
        if not gate.exists():
            room = (
                self.r.budget.capacity(self.r.cfg.reserve) > 4 + self.r.cfg.formal_calls
            )
            room = room and bool(self.r.affordable([None], role="synthesis"))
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
