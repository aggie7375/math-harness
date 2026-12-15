"""Open-ended search on one pinned target. All paid work uses the original budget."""

import json
import time

from math_harness import literature, scouting, targets
from math_harness.roles import STRATEGIES
from math_harness.runtime import Pause, digest, encode, lock, stamp, write

PIVOTS = (
    "Find a minimal obstruction. Derive a necessary condition and test its sharpness.",
    "Work backwards from the unresolved implication. Isolate a strictly weaker sufficient lemma.",
    "Change representation. Compare extremal cases and try a structural decomposition.",
    "Try a contrapositive or induction on a decreasing parameter. Audit the base and transition.",
)
STALE = 3


def read(path):
    return json.loads(path.read_text())


def pin(run, frozen):
    """Freeze selection once so retries never substitute a different question."""
    path = run.dir / "until-target.json"
    if path.exists():
        return
    if run.records[run.initial_review]["output"]["decision"] != "clear":
        raise Pause("Cannot pin an uncleared target")
    files = {step + ".json" for step in run.records}
    files.update(
        p.name
        for pattern in (
            "novelty-*.json",
            "literature-*.json",
            "lead-*.json",
            "selection.json",
            "plan.json",
        )
        for p in run.dir.glob(pattern)
    )
    data = dict(
        target=run.target,
        frozen=frozen,
        selection=run.selection,
        discovery=run.discovery,
        review=run.initial_review,
        records=list(run.records),
        spec=run.lead_specs.get(frozen["identity"]),
        hashes={file: digest((run.dir / file).read_text()) for file in sorted(files)},
    )
    write(path, dict(data=data, sha256=digest(encode(data))))


def resume(run):
    snapshot = read(run.dir / "until-target.json")
    data = snapshot["data"]
    if digest(encode(data)) != snapshot["sha256"]:
        raise Pause("Changed fixed target")
    for file, expected in data["hashes"].items():
        path = run.dir / file
        if (
            path.parent != run.dir
            or not path.is_file()
            or digest(path.read_text()) != expected
        ):
            raise Pause("Missing or changed selection evidence: " + file)
        if file.startswith("novelty-"):
            run.novelty[file[8:-5]] = read(path)["result"]
        if file.startswith("lead-"):
            run.lead_reports[file[5:-5]] = read(path)["result"]
    for step in data["records"]:
        packet = read(run.dir / (step + ".json"))
        if packet["step"] != step or packet["output_hash"] != digest(
            encode(packet["output"])
        ):
            raise Pause("Changed selection packet")
        run.records[step] = packet
        run.cache_hits += 1
    state = run.dir / "until-solved.json"
    if state.is_file():
        checkpoint = read(state)
        if checkpoint["identity"] != data["frozen"]["identity"]:
            raise Pause("Proof checkpoint belongs to another target")
        for step, sha in checkpoint["evidence"].items():
            path = run.dir / (step + ".json")
            if path.parent != run.dir or not path.is_file():
                raise Pause("Missing proof evidence: " + step)
            packet = read(path)
            if packet["output_hash"] != sha or digest(encode(packet["output"])) != sha:
                raise Pause("Changed proof evidence: " + step)
    run.initial_review = data["review"]
    first = run.records[run.initial_review]["output"]
    if run.knowledge:
        first = literature.gate(
            first, literature.read(run.dir, run.initial_review)["evidence"]
        )
    run.target = data["target"]
    run.selection = data["selection"]
    run.discovery = data["discovery"]
    frozen = data["frozen"]
    if first["decision"] != "clear" or frozen != {
        k: run.target[k] for k in scouting.BASE
    }:
        raise Pause("Fixed target does not match the original clearance")
    if data["spec"]:
        run.lead_specs[frozen["identity"]] = data["spec"]
    identity = frozen["identity"]
    key = targets.identity(identity)
    ledger = targets.ledger_path(run, key)
    with lock(ledger.with_suffix(".lock")):
        for old in targets.reservations(run, key):
            if old["job"] != run.name and old["status"] not in (
                "uncertain",
                "skipped",
                "duplicate",
            ):
                raise Pause("Target reserved by another investigation")
        run.event("director", "*", "reserved", frozen)
        try:
            status = run.investigate(frozen, first)
            write(ledger, dict(job=run.name, status=status, target=frozen, utc=stamp()))
            return status
        finally:
            run.event("director", "*", "released", key)


class PriorClaim(Pause):
    def __init__(self, review):
        super().__init__(review["closest"])
        self.review = review


class Campaign:
    def __init__(self, run, tree):
        self.run = run
        self.tree = tree
        self.waves = []
        state = run.dir / "until-solved.json"
        self.history = read(state)["evidence"] if state.exists() else {}
        self.stale = 0
        self.failures = 0
        self.review_index = 0
        self.seen = set()
        self.feedback = []
        self.pivot = ""
        self.renewals = 0
        self.clearance = run.records[run.initial_review]["epoch"]
        for path in run.dir.glob("novelty-*.json"):
            if path.name in (
                "novelty-" + run.initial_review + ".json",
                "novelty-topic.json",
            ):
                self.clearance = min(self.clearance, read(path)["epoch"])
        while (run.dir / f"renew-{self.renewals + 1}.json").exists():
            self.renewals += 1
            key = f"renew-{self.renewals}"
            packet = read(run.dir / (key + ".json"))
            if (
                packet["step"] != key
                or packet["role"] != "priority"
                or digest(encode(packet["output"])) != packet["output_hash"]
            ):
                raise Pause("Changed literature renewal")
            run.records[key] = packet
            run.cache_hits += 1
            result = packet["output"]
            if run.knowledge:
                result = literature.gate(
                    result, literature.read(run.dir, key)["evidence"]
                )
            receipt = run.dir / ("novelty-" + key + ".json")
            self.clearance = packet["epoch"]
            if not run.provider:
                from math_harness import novelty

                record = read(receipt)
                if digest(encode(record["result"])) != record["digest"]:
                    raise Pause("Changed renewal receipt")
                self.clearance = min(self.clearance, record["epoch"])
                run.novelty[key] = record["result"]
                if novelty.missing_fallbacks(record["result"], result["search_log"]):
                    raise Pause("Missing renewal fallback evidence")
            if result["decision"] != "clear":
                raise PriorClaim(result)

    def fresh(self):
        """Called under the run's renewal lock before a new paid dispatch."""
        if 0 <= time.time() - self.clearance <= 14400:
            return
        self.renewals += 1
        step = f"renew-{self.renewals}"
        result = self.run.literature_review(
            step, self.tree.target, phase="renew expired clearance for the same target"
        )
        if result["decision"] != "clear":
            raise PriorClaim(result)
        self.clearance = self.run.records[step]["epoch"]
        if not self.run.provider:
            self.clearance = min(
                self.clearance,
                read(self.run.dir / ("novelty-" + step + ".json"))["epoch"],
            )

    def final_review_step(self):
        """A resumed, unfinished handoff may need a new independent final screen."""
        key = "refresh"
        i = 0
        while True:
            packet = self.run.dir / (key + ".json")
            receipt = self.run.dir / ("novelty-" + key + ".json")
            if not packet.exists() and not receipt.exists():
                return key
            epoch = min(read(p)["epoch"] for p in (packet, receipt) if p.exists())
            if 0 <= time.time() - epoch <= 14400:
                return key
            if packet.exists():
                prior = read(packet)
                if (
                    prior["step"] != key
                    or digest(encode(prior["output"])) != prior["output_hash"]
                ):
                    raise Pause("Changed final review")
                decision = prior["output"]
                if self.run.knowledge:
                    decision = literature.gate(
                        decision, literature.read(self.run.dir, key)["evidence"]
                    )
                if decision["decision"] != "clear":
                    raise PriorClaim(decision)
                self.run.records[key] = prior
            i += 1
            key = f"refresh-{i}"

    def summary(self):
        return dict(
            waves=len(self.waves),
            stagnant_waves=self.stale,
            review_failures=self.failures,
            review_attempts=self.review_index,
            renewals=self.renewals,
            solver_attempts=self.tree.total,
        )

    def save(self, phase):
        self.history.update(
            {step: p["output_hash"] for step, p in self.run.records.items()}
        )
        write(
            self.run.dir / "until-solved.json",
            dict(
                phase=phase,
                identity=self.tree.target["identity"],
                summary=self.summary(),
                evidence=self.history,
                waves=self.waves,
            ),
        )

    def start(self):
        t = self.tree
        cfg = self.run.cfg
        i = len(self.waves)
        fixed = cfg.fixed_search_settings
        if i:
            # Continue productive branches and unfinished dependency chains.
            # Reallocate exhausted branches to different strategies and variants.
            if "workers" not in fixed:
                t.width = min(4, t.width + 1)
            if "depth" not in fixed:
                t.depth = min(5, t.depth + 1)
            count = (
                cfg.strategies if "strategies" in fixed else min(4, cfg.strategies + i)
            )
            t.prior_steps = {k: len(n["history"]) for k, n in t.nodes.items()}
            t.limit = t.total + max(cfg.search, 2 * count)
            carry = []
            for key in t.current:
                n = t.nodes[key]
                if n["status"] in ("ready", "waiting") and (
                    n["status"] == "waiting"
                    or not n["history"]
                    or n["history"][-1].get("score")
                    or n["history"][-1]["decision"] in ("experiment", "delegate")
                ):
                    carry.append(key)
                elif n["status"] == "ready":
                    t.settle(n, "partial", "strategy rotation")
            methods = list(STRATEGIES)
            assigned = {t.nodes[key]["strategy"] for key in carry}
            order = methods[(2 * i) % 4 :] + methods[: (2 * i) % 4]
            order.sort(key=lambda m: sum(t.nodes[k]["strategy"] == m for k in t.roots))
            for method in order:
                if len(carry) >= count:
                    break
                if method in assigned:
                    continue
                key = "branch" + str(len(t.roots))
                t.add(
                    key,
                    t.target["statement"],
                    method,
                    "reverse" if i % 2 else "forward",
                )
                carry.append(key)
            t.current = carry
            self.pivot = PIVOTS[(i - 1) % len(PIVOTS)]
        self.waves.append(
            dict(
                number=i + 1,
                start=t.total,
                limit=t.limit,
                workers=t.width,
                depth=t.depth,
                roots=t.current[:],
                pivot=self.pivot,
                entries=len(t.register.entries),
            )
        )
        self.save("searching")

    def complete(self, reason, *, rejected=False):
        t = self.tree
        wave = self.waves[-1]
        new_entries = t.register.entries[wave["entries"] :]
        useful = sum(
            1
            for e in new_entries
            if self.run.records[e["step"]]["output"]["decision"] == "partial"
            or e["kind"] == "lemma"
        )
        self.stale = 0 if useful else self.stale + 1
        if rejected:
            self.failures += 1
            for key in t.current:
                n = t.nodes[key]
                if n["status"] == "candidate":
                    step = n["history"][-1]["step"]
                    t.register.quarantine[step] = ["unaccepted_candidate"]
                    t.register.entries[:] = [
                        e for e in t.register.entries if e["step"] != step
                    ]
                    n.pop("answer", None)
                    n["history"][-1].update(
                        score=0,
                        progress="blocked",
                        claim="Withheld",
                        deduction="none",
                        obstacle="Review failed",
                        boundary="Withheld",
                        flags=["unaccepted_candidate"],
                    )
                    t.settle(n, "partial", "candidate did not clear review")
        elif useful:
            self.failures = 0
        wave.update(end=t.total, advances=useful, outcome=reason)
        t.checkpoint()
        stop = self.stale >= STALE or self.failures >= STALE
        self.save("stagnated" if stop else "rotating")
        return stop
