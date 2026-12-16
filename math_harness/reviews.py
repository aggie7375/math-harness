"""Schedule two isolated opinions on one immutable draft."""

import json
from itertools import count

from math_harness import deductions, progress, stops
from math_harness.common import (
    BudgetExhausted,
    Pause,
    compact,
    digest,
    encode,
    parallel,
    write,
)


def plan(run, n):
    cfg = run.cfg
    if cfg.review_schedule == "serial" or not run.enhanced:
        return False, "serial policy or legacy job"
    if min(run.tree.width, cfg.workers) < 2:
        return False, "worker limit"
    if cfg.usage_cap or cfg.cost_cap or cfg.tokens:
        return False, "usage, cost or token guard"
    if not run.budget.authorize("worker"):
        return False, "preserve downstream capacity"
    if cfg.review_schedule == "adaptive":
        routes = {
            run.tree.nodes[k]["answer"]["proof"].strip()
            for k in run.tree.current
            if run.tree.nodes[k]["status"] == "candidate"
        }
        if n or len(routes) < 2:
            return False, "repair or fewer than two distinct candidate texts"
    return True, "eligible for " + cfg.review_schedule


def dispatch(run, n, context):
    path = run.dir / f"review-plan-{n}.json"
    sha = context["draft_sha256"]
    concurrent, reason = plan(run, n)
    if path.exists():
        saved = json.loads(path.read_text())
        if saved["draft"] != sha:
            raise Pause("Review plan refers to another draft")
        concurrent = saved["parallel"] and concurrent
    elif run.enhanced:
        write(
            path,
            dict(
                draft=sha,
                parallel=concurrent,
                reason=reason,
                requested=run.cfg.review_schedule,
            ),
        )

    def referee():
        return run.ask(f"referee-{n}", "referee", **context)

    def checker():
        return run.ask(
            f"check-{n}", "check", **context, experiments=run.tree.experiments
        )

    if concurrent and not any(
        (run.dir / f"{role}-{n}.json").exists() for role in ("referee", "check")
    ):
        ref, check = parallel([referee, checker], 2)
    else:
        ref = referee()
        check = checker() if ref["decision"] == "pass" else None
    # A speculative check must never override a veto or seed the repair.
    return ref, check if ref["decision"] == "pass" else None


def quarantine(tree, step, draft):
    """Apply the same consistency check before first review and after repair."""
    if tree.active and (flags := deductions.issues(draft)):
        tree.register.quarantine[step] = flags
        return True
    return False


def identity(draft):
    return tuple(
        " ".join(draft[field].split()) for field in ("claim", "boundary", "proof")
    )


def alternative(run, reason):
    """A rejected draft closes its sources, not independent surviving branches."""
    t = run.tree
    if (
        (not run.recovery and not any(s.get("kind") == "rejected" for s in run.stages))
        or run.open_search
        or not t.objections
    ):
        return False
    options = []
    for key in t.current:
        n = t.nodes[key]
        if n["status"] == "candidate":
            if identity(n["answer"]) not in t.seen_drafts:
                options.append(n)
                continue
            step = n["history"][-1]["step"]
            t.register.quarantine[step] = ["unaccepted_candidate"]
            t.register.entries[:] = [e for e in t.register.entries if e["step"] != step]
            progress.withhold(
                n, n["history"][-1], ["unaccepted_candidate"], rejected=True
            )
            n.pop("answer", None)
            t.settle(n, "partial", "candidate did not clear review")
        elif (
            n["status"] == "pruned"
            and n.get("reason") == "search bound or candidate found"
            and not key.startswith("blind")
            and not n["children"]
            and t.total < t.limit
        ):
            options.append(n)
    t.checkpoint()
    if (
        not options
        and t.total in t.stages
        and any(
            s.get("kind") == "rejected" and s["start"] == t.total for s in run.stages
        )
    ):
        t.rejected += 1
        return True
    if not options:
        return False
    complete = any(n["status"] == "candidate" for n in options)
    path = run.dir / f"alternative-{t.review_index}.json"
    if not path.exists():
        room = bool(
            run.budget.authorize("referee")
            if complete
            else any(run.affordable([t.worker_route(n)]) for n in options)
        )
        write(path, dict(available=room))
    if not json.loads(path.read_text())["available"]:
        if t.total in t.stages:
            t.rejected += 1
            return True
        return False
    t.rejected += 1
    for n in options:
        if n["status"] == "pruned" and not complete:
            n.pop("reason")
            n.update(
                status="ready",
                redirect=dict(
                    reason="review objection",
                    action="Address this obligation independently with a different argument.",
                    objection=t.objections[-1],
                ),
            )
    stops.record(run, "proof_search", reason, "independent alternative", "selected")
    return True


def evaluate(run, frozen, draft):
    """Review and repair until the same draft passes both checks or a guard stops it."""
    cfg = run.cfg
    campaign = run.open_search
    tree = run.tree
    seen = campaign.seen if campaign else tree.seen_drafts
    objections = []
    for n in count(campaign.review_index if campaign else tree.review_index):
        h = digest(encode(draft))
        # A corrected statement or boundary can change what the same argument proves.
        key = identity(draft)
        if key in seen:
            return "blocked", "Repair repeated the prior proof."
        if campaign:
            campaign.review_index = n + 1
        else:
            tree.review_index = n + 1
        seen.add(key)
        context = dict(target=frozen, draft=draft, draft_sha256=h)
        ref, check = dispatch(run, n, context)
        if check and check["decision"] == "pass":
            break
        run.event("review", "director", "objection", dict(referee=ref, checker=check))
        gap = check["limitations"] if check else ref["objections"]
        if not campaign and (
            run.recovery or any(s.get("kind") == "rejected" for s in run.stages)
        ):
            tree.objections.append(gap)
            stops.record(
                run,
                f"referee-{n}",
                "draft rejected",
                "isolate objection",
                "open obligation",
            )
            if tree.planner:
                tree.planner.gaps[f"review{n}"] = gap
            if len(tree.objections) > 1 and progress.similar(gap, tree.objections[-2]):
                return "blocked", "Repeated review objection"
        if campaign:
            campaign.feedback.append(gap)
            objections.append(gap)
            if len(objections) >= 3 and all(
                progress.similar(gap, old) or gap == old for old in objections[-3:-1]
            ):
                return "blocked", "Repeated review objection"
        elif tree.repairs >= cfg.repairs:
            return "blocked", "Repair allowance exhausted."
        receipt = run.dir / f"repair-{n}.json"
        if not receipt.exists() and not run.budget.authorize("solve"):
            raise BudgetExhausted(
                "Preserving incomplete draft. Insufficient room for repair and independent checks."
            )
        alternates = compact(
            [
                node["answer"]
                for node in run.tree.nodes.values()
                if node["status"] == "candidate"
                and node["answer"]["proof"] != draft["proof"]
            ],
            2400,
        )
        draft = run.ask(
            f"repair-{n}",
            "solve",
            **context,
            referee=ref,
            checker=check,
            alternative_lemmas=alternates,
        )
        tree.repairs += 1
        if quarantine(run.tree, f"repair-{n}", draft):
            return "blocked", "Inconsistent repair withheld before review."
        if draft["decision"] != "candidate":
            if run.recovery and not campaign and not deductions.issues(draft):
                tree.repair_lead = dict(
                    boundary=draft["boundary"],
                    next_step=draft["next_step"],
                    checks=draft["checks"],
                )
            return draft["decision"], draft["next_step"]
    return "pass", dict(context=context, ref=ref, check=check)
