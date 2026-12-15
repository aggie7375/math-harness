"""Schedule two isolated opinions on one immutable draft."""

import json
from itertools import count

from math_harness import deductions, progress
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


def evaluate(run, frozen, draft):
    """Review and repair until the same draft passes both checks or a guard stops it."""
    cfg = run.cfg
    campaign = run.open_search
    seen = campaign.seen if campaign else set()
    objections = []
    for n in count(campaign.review_index if campaign else 0):
        h = digest(encode(draft))
        # A corrected statement or boundary can change what the same argument proves.
        key = tuple(
            " ".join(draft[field].split()) for field in ("claim", "boundary", "proof")
        )
        if key in seen:
            return "blocked", "Repair repeated the prior proof."
        if campaign:
            campaign.review_index = n + 1
        seen.add(key)
        context = dict(target=frozen, draft=draft, draft_sha256=h)
        ref, check = dispatch(run, n, context)
        if check and check["decision"] == "pass":
            break
        run.event("review", "director", "objection", dict(referee=ref, checker=check))
        if campaign:
            gap = check["limitations"] if check else ref["objections"]
            campaign.feedback.append(gap)
            objections.append(gap)
            if len(objections) >= 3 and all(
                progress.similar(gap, old) or gap == old for old in objections[-3:-1]
            ):
                return "blocked", "Repeated review objection"
        elif n == cfg.repairs:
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
        if quarantine(run.tree, f"repair-{n}", draft):
            return "blocked", "Inconsistent repair withheld before review."
        if draft["decision"] != "candidate":
            return draft["decision"], draft["next_step"]
    return "pass", dict(context=context, ref=ref, check=check)
