"""Exercise normal receipt paths in disposable tests with all external calls mocked."""

from threading import local
from unittest.mock import patch


def dispatch(run):
    scripted = run.provider
    ticket = local()
    begin = run.budget.begin

    def track(job, step, role, *args):
        ticket.step, ticket.role = step, role
        return begin(job, step, role, *args)

    def agent(message, contract, model, timeout, web, usage, monitor=None):
        usage.update(input_tokens=1000, output_tokens=100, web_search_calls=0)
        return scripted(ticket.step, ticket.role)

    with (
        patch.object(run, "provider", None),
        patch.object(run.budget, "begin", track),
        patch("math_harness.director.agent", side_effect=agent),
        patch("math_harness.novelty.search", return_value=[]),
        patch(
            "math_harness.meter.read_window",
            side_effect=AssertionError("unexpected meter"),
        ),
    ):
        return run.run()
