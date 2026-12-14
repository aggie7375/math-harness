"""Schedule two isolated opinions on one immutable draft."""

import json

from math_harness.runtime import Pause, write
from math_harness.search import parallel


def plan(run, n):
    cfg = run.cfg
    if cfg.review_schedule == "serial" or not run.enhanced:
        return False, "serial policy or legacy job"
    if min(run.tree.width, cfg.workers) < 2:
        return False, "worker limit"
    if cfg.usage_cap or cfg.cost_cap or cfg.tokens:
        return False, "usage, cost or token guard"
    if run.budget.capacity(cfg.reserve) < 5 + 2 * int(cfg.lean):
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
