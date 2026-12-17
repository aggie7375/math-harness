"""Validate responses and manage worker admission, accounting and receipts."""

import time

from math_harness import (
    costs,
    discovery,
    fixture,
    literature,
    meter,
    persistence,
    profiles,
    scouting,
    stops,
)
from math_harness.prompts import Request, prepare
from math_harness.roles import validate
from math_harness.runtime import (
    Pause,
    charge,
    digest,
    encode,
    stamp,
    write,
)


def validate_response(run, request: Request, data):
    role, inputs = request.role, request.inputs
    cfg = run.cfg
    if request.focused and isinstance(data, dict) and "focus_status" in data:
        data = dict(data)
        if data.pop("focus_status") not in ("open", "addressed"):
            raise ValueError("Invalid focus status")
    if (
        run.intelligent
        and request.coordinated_worker
        and isinstance(data, dict)
        and "reduction" in data
    ):
        data = dict(data)
        reduction = data.pop("reduction")
        if not isinstance(reduction, str) or not reduction.strip():
            raise ValueError("Invalid reduction field")
    if request.structured and isinstance(data, dict) and "assessment" in data:
        data = dict(data)
        # New assessments must be retained before local validation, even
        # when malformed. The gate blocks unsafe data before search.
        assessment = data.pop("assessment")
        if not request.revised:
            literature.validate(assessment)
    if (
        request.structured
        and inputs["prior_evidence"].get("source_review") == 1
        and isinstance(data, dict)
    ):
        data = dict(data)
        data.pop(
            "source_review", None
        )  # Validate in the gate and retain failed checks.
    if request.extras and isinstance(data, dict):
        if any(
            k in data and (not isinstance(data[k], str) or not data[k].strip())
            for k in request.extras
        ):
            raise ValueError("Invalid provenance field")
        data = {k: v for k, v in data.items() if k not in request.extras}
    if request.coordinated_worker:
        if not isinstance(data, dict) or any(
            not isinstance(data.get(k), str) or not data[k].strip()
            for k in ("method_check", "suggested_lemma")
        ):
            raise ValueError("Missing method check or lemma field")
        data = {
            k: v
            for k, v in data.items()
            if k not in ("method_check", "suggested_lemma")
        }
    if request.special:
        if scouting.diagnose(role, data, inputs)["accepted"] != data or data is None:
            raise ValueError("Invalid cached discovery evidence")
    elif cfg.profile and role == "scout":
        profiles.validate_scout(data)
    else:
        validate(
            role,
            profiles.validate_worker(data)
            if cfg.profile and role == "worker"
            else data,
        )


def normalize_worker(data):
    """Repair representation only. A malformed delegation confers no lemma credit."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    if out.get("decision") != "delegate" and out.get("lemmas") in (None, "[]"):
        out["lemmas"] = []
    if out.get("decision") != "experiment":
        for k, v in (("experiment", "none"), ("arguments", "[]")):
            if out.get(k) in (None, "", []):
                out[k] = v
    elif isinstance(out.get("arguments"), list):
        out["arguments"] = encode(out["arguments"])
    if out.get("decision") == "delegate":
        tasks = out.get("lemmas")
        if (
            not isinstance(tasks, list)
            or not 1 <= len(tasks) <= 3
            or any(
                not isinstance(t, dict)
                or set(t) != {"task", "needs"}
                or not isinstance(t["task"], str)
                or not t["task"].strip()
                or not isinstance(t["needs"], list)
                or any(type(j) is not int or not 0 <= j < i for j in t["needs"])
                for i, t in enumerate(tasks)
            )
        ):
            out.update(
                decision="partial",
                lemmas=[],
                next_step="Rebuild without the invalid delegation. Derive the missing step directly.",
            )
            if "progress" in out:
                out.update(progress="blocked", deduction="none")
    return out


def dispatch(run, step, role, route, inputs, agent):
    request = prepare(run, step, role, route, inputs)
    path = run.dir / (step + ".json")
    packet = reuse(run, request, path)
    if packet is None:
        packet = launch(run, request, agent)
        write(path, packet)
        if run.budget.window and run.budget.window.error:
            raise Pause(run.budget.window.error)
    if "original_worker" in packet:
        if normalize_worker(packet["original_worker"]) != packet["output"] or packet[
            "original_hash"
        ] != digest(encode(packet["original_worker"])):
            raise Pause("Changed original worker response")
        stops.record(run, step, "worker format", "normalize locally", "validated")
    extras = request.extras
    with run.guard:
        run.records[step] = packet
    return (
        {k: v for k, v in packet["output"].items() if k not in extras}
        if extras
        else packet["output"]
    )


def reuse(run, request, path):
    step, role, key = request.step, request.role, request.key
    special, inputs = request.special, request.inputs
    if path.exists():
        packet = persistence.receipt(run.dir, step, role=role, key=key)
        if (
            not run.cfg.demo
            and not discovery.historical_input(run, role)
            and not (run.archived_refresh and step.startswith("refresh"))
            and role in (*discovery.ROLES, "priority")
            and not 0 <= time.time() - packet["epoch"] <= discovery.TTL
        ):
            raise Pause("Source audit expired. Use a new name to rescreen.")
        validate_response(run, request, packet["output"])
        if special:
            record = discovery.load_attempt(run, step, key, role)
            if not record or discovery.resolve(run, record, inputs) != packet:
                raise Pause("Discovery evidence mismatch")
    elif special and (record := discovery.load_attempt(run, step, key, role)):
        packet = discovery.resolve(run, record, inputs)
        write(path, packet)
    else:
        return None
    with run.guard:
        run.cache_hits += 1
    return packet


def preflight(run, request):
    step, role = request.step, request.role
    cfg = run.cfg
    if (
        run.archived_round
        or run.replaying_selection
        or (run.archived_refresh and step.startswith(("refresh", "root")))
    ):
        raise Pause("Cannot repurchase selection or historical approval during renewal")
    strict = request.special or step.startswith("renew-bounded-")
    if strict or ((run.recovery or run.stages) and not (run.cfg.demo or run.provider)):
        prior = run.store.prior_launches(run.budget.name, run.name, step)
        if prior:
            # Keep the charge even for an explicitly interrupted empty call.
            if strict or any(
                state != "unknown" or failure not in ("Pause", "KeyboardInterrupt")
                for state, failure in prior
            ):
                raise Pause(
                    "Launch already recorded without reusable evidence: " + step
                )
            stops.record(
                run,
                step,
                "interrupted dispatch",
                "retained ledger reservation",
                "resume requested",
            )
    if (run.cfg.home / (run.budget.name + ".stop")).exists():
        raise Pause("Campaign stopped")
    if run.open_search and role != "priority":
        with run.renewal_lock:
            if run.renewal_error is not None:
                raise run.renewal_error
            try:
                run.open_search.fresh()
            except Exception as exc:
                run.renewal_error = exc
                raise
    if run.unmetered:
        raise Pause("Missing token telemetry")
    if cfg.measure_usage and not run.budget.window:
        with run.guard:
            if run.baseline is None:
                run.baseline = meter.sample()


def launch(run, request, agent):
    preflight(run, request)
    step, role = request.step, request.role
    model, message, web = request.model, request.message, request.web
    cfg = run.cfg
    start = time.monotonic()
    usage = {}
    failure = None
    reserve = run.budget.message_reserve(message)
    ticket = run.budget.begin(
        run.name, step, role, model.get("model") or "default", message, reserve
    )
    with run.guard:
        run.calls += 1
    try:
        if cfg.automatic and role == "worker":
            with run.guard:
                if "phase" not in run.discovery:
                    write(
                        run.dir / "proof-search.json",
                        dict(
                            status="proof_search_started",
                            identity=run.target["identity"],
                            review=run.initial_review,
                            ticket=ticket,
                        ),
                    )
                    run.discovery["phase"] = "proof_search_started"
        print(run.name, step, flush=True)
        write(run.dir / (step + ".prompt.txt"), message)
        if run.provider or cfg.demo:
            result = (run.provider or fixture.respond)(step, role)
            usage.update(
                input_tokens=max(1, len(message.encode()) // 3),
                output_tokens=max(1, len(encode(result).encode()) // 3),
            )
        else:
            result = agent(
                message,
                request.contract,
                model,
                run.budget.remaining(),
                web,
                usage,
                monitor=run.budget.window.poll if run.budget.window else None,
            )
        original = result
        if role == "worker" and run.recovery:
            result = normalize_worker(result)
        if not request.special:
            try:
                validate_response(run, request, result)
            except (TypeError, ValueError, KeyError):
                if run.recovery:
                    write(
                        run.dir / f"invalid-{ticket}.json",
                        dict(step=step, input_hash=request.key, output=original),
                    )
                raise
    except BaseException as exc:
        failure = type(exc).__name__
        raise
    finally:
        measured = run.budget.end(
            ticket,
            start,
            usage,
            "command" in model,
            failure=failure,
            purpose=run.search_phase
            or (
                dict(purpose="final_refresh" if step == "refresh" else role)
                if web
                else None
            ),
            web=web,
            synthetic=bool(run.provider or cfg.demo),
        )
        if not measured:
            run.unmetered = True
    packet = receipt(run, request, result, ticket, usage, measured, reserve)
    if original != result and role == "worker":
        packet.update(original_worker=original, original_hash=digest(encode(original)))
    return packet


def receipt(run, request, result, ticket, usage, measured, reserve):
    cfg = run.cfg
    step, role, model = request.step, request.role, request.model
    packet = dict(
        step=step,
        mode=run.mode,
        role=role,
        route=request.route,
        model=model.get("model"),
        utc=stamp(),
        epoch=time.time(),
        input_hash=request.key,
        output_hash=digest(encode(result)),
        output=result,
        usage=usage,
        api_cost=costs.estimate(
            model.get("model") or "default",
            usage,
            web=request.web,
            synthetic=bool(run.provider or cfg.demo),
        ),
        expense=charge(
            usage,
            None if cfg.raw_tokens or "command" in model else model.get("model"),
        )
        if measured
        else reserve,
        ticket=ticket,
    )
    if run.enhanced:
        packet["prompt_hash"] = digest(request.message)
    if request.special:
        packet.update(
            prompt_hash=digest(request.message),
            schema_hash=digest(encode(request.contract)),
        )
        record = discovery.capture(run, packet, request.inputs, measured)
    if not measured:
        raise Pause(
            "Missing usage. Reservation retained. Check the adapter before resuming."
        )
    if request.special:
        if run.budget.window and run.budget.window.error:
            raise Pause(run.budget.window.error)
        packet = discovery.resolve(run, record, request.inputs)
    return packet
