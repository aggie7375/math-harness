"""Autonomous Lean specification, review, development and targeted repair."""

import json
import tempfile
from copy import deepcopy
from pathlib import Path

from math_harness import lean_project as project
from math_harness.prooftrace import inputs, read
from math_harness.runtime import BudgetExhausted, digest, encode, write


def dependencies(run):
    """Resolve authorized jobs before dispatch. Never import their binaries."""
    from math_harness import integrity

    programs = {}
    pins = {}
    for name in run.cfg.lean_use:
        folder = run.dir.parent / name
        if name == run.name or folder.is_symlink() or (folder / "pause.json").exists():
            raise ValueError("Unavailable Lean dependency " + name)
        archive = integrity.Archive(folder)
        if not archive.admission().candidate or not archive.verification.get("receipt"):
            raise ValueError("Require an undisputed internally reviewed formal result")
        verified = archive.verification
        packets = archive.analysis[-1]
        receipt = verified["receipt"]
        if receipt["version"] != run.lean.version or receipt["library"] != run.lean.lib:
            raise ValueError("Lean dependency environment mismatch")
        pins[name] = digest(encode(receipt))
        if receipt.get("format") == "modules-v1":
            imported = verified["manifest"]["programs"]
        else:
            out = packets[verified["step"]]["output"]
            imported = [
                dict(
                    job=name,
                    uses=[],
                    spec=dict(
                        decision="submit",
                        definitions=[],
                        proposition=out["proposition"],
                        reason="legacy",
                    ),
                    proof=dict(
                        decision="submit", lemmas=[], body=out["body"], reason="legacy"
                    ),
                )
            ]
        for program in imported:
            if (
                program["job"] == run.name
                or programs.setdefault(program["job"], program) != program
            ):
                raise ValueError("Conflicting or cyclic prior developments")
    state = dict(receipts=pins, programs=list(programs.values()))
    path = run.dir / "lean-dependencies.json"
    if path.exists() and json.loads(path.read_text()) != state:
        raise ValueError("Changed Lean dependencies")
    if not path.exists():
        write(path, state)
    return state


def interfaces(programs):
    return [
        dict(
            theorem=project.namespace(p["job"]) + ".Result",
            specification=project.definitions(p["spec"]),
        )
        for p in programs
    ]


def formalize(run, target, draft):
    with tempfile.TemporaryDirectory(prefix="math-project-") as raw:
        build = project.Build(run, Path(raw).resolve())
        return develop(run, build, target, draft)


def layout(dev):
    return [(item["proposition"], item["needs"]) for item in dev["lemmas"]]


def redesign_allowed(patches, failed, diagnostics):
    if any(p.get("redesign") for p in patches):
        return False
    return any(p["module"] == failed for p in patches) or any(
        token in diagnostics.casefold()
        for token in (
            "unknown identifier",
            "unknown constant",
            "unknown namespace",
            "function expected",
        )
    )


def develop(run, build, target, draft):
    ns = project.namespace(run.name)
    cfg = run.cfg
    prior = run.lean_dependencies
    env = [run.lean.version, run.lean.lib]
    steps = []

    def ask(step, role, **data):
        if not (run.dir / (step + ".json")).exists() and not run.budget.authorize(
            role, step=step
        ):
            raise BudgetExhausted(
                "Preserve capacity for modular Lean and statement review"
            )
        steps.append(step)
        return run.ask(step, role, **data)

    # Allow elaboration fixes only before the independent reviewer freezes the specification.
    errors = []
    fixes = {}
    while True:
        spec = ask(
            "lean-spec" if not errors else f"lean-spec-fix-{len(errors)}",
            "specification",
            target=target,
            claim=draft["claim"],
            environment=env,
            **fixes,
        )
        if spec["decision"] != "submit":
            return "lean_blocked", spec["reason"]
        program = dict(job=run.name, spec=spec, uses=cfg.lean_use)
        programs = [*prior["programs"], program]
        try:
            build.compile(project.graph(programs, run.lean.lib, run.name))
            break
        except project.CompileError as exc:
            if exc.module != ns + "Specification":
                return "lean_blocked", "Dependency compilation failed: " + str(exc)
            if not cfg.until_solved and len(errors) >= run.formal_limit:
                run.formal_retry = "specification"
                return "lean_blocked", str(exc)
            errors.append(digest(str(exc)))
            if len(errors) >= 3 and len(set(errors[-3:])) == 1:
                return "lean_blocked", "Repeated specification diagnostics"
            fixes = dict(previous=spec, diagnostics=str(exc))
        except ValueError as exc:
            return "lean_blocked", str(exc)
    count = len(spec["definitions"])
    statement = build.inspect(ns + "Specification", ns, count)
    common = dict(
        target=target,
        claim=draft["claim"],
        proposition=spec["proposition"],
        definitions=spec["definitions"],
    )
    review = ask("lean-spec-check", "equivalence", **common, readback=statement)
    if review["decision"] != "pass":
        return "lean_mismatch", review["obligations"]
    available = interfaces(prior["programs"])
    proof = ask(
        "lean-development",
        "development",
        target=target,
        draft=draft,
        specification=spec,
        prior=available,
        environment=env,
    )
    if proof["decision"] != "submit":
        return "lean_blocked", proof["reason"]
    program["proof"] = deepcopy(proof)
    seen = set()
    patches = []
    while True:
        try:
            nodes = project.graph(programs, run.lean.lib, run.name)
            build.compile(nodes)
            break
        except project.CompileError as exc:
            failed = exc.module
            diagnostics = str(exc)
        except ValueError as exc:
            return "lean_blocked", str(exc)
        dev = program["proof"]
        lemmas = dev["lemmas"]
        choices = {
            ns + "Main": dev,
            **{ns + f"L{i}": v for i, v in enumerate(lemmas, 1)},
        }
        if failed not in choices:
            return "lean_blocked", diagnostics
        if not cfg.until_solved and len(patches) + len(errors) >= run.formal_limit:
            run.formal_retry = failed
            return "lean_blocked", diagnostics
        item = choices[failed]
        key = (failed, digest(encode(layout(dev))), item["body"])
        if key in seen:
            return "lean_blocked", "Repeated failed declaration"
        seen.add(key)
        if (
            cfg.until_solved
            and len(patches) >= 2
            and all(p["diagnostics"] == digest(diagnostics) for p in patches[-2:])
        ):
            return "lean_blocked", "Repeated Lean diagnostics"
        step = f"lean-patch-{len(patches)}"
        if run.plan.get("helper_redesign") and redesign_allowed(
            patches, failed, diagnostics
        ):
            replacement = ask(
                step,
                "development",
                environment=env,
                prior=available,
                specification=spec,
                module=failed,
                previous=deepcopy(dev),
                diagnostics=diagnostics,
                task="Redesign the helper statements or dependencies and update all affected proofs. Preserve unrelated helpers and the exact frozen specification.",
            )
            if replacement["decision"] != "submit":
                return "lean_blocked", replacement["reason"]
            if layout(replacement) == layout(dev):
                return "lean_blocked", "Unchanged helper design"
            patches.append(
                dict(
                    step=step,
                    module=failed,
                    diagnostics=digest(diagnostics),
                    redesign=True,
                )
            )
            program["proof"] = deepcopy(replacement)
            continue
        patch = ask(
            step,
            "lean_patch",
            environment=env,
            prior=available,
            definitions=spec["definitions"],
            proposition=item.get("proposition", spec["proposition"]),
            module=failed,
            previous=item["body"],
            diagnostics=diagnostics,
            available={
                f"L{i}": lemmas[i - 1]["proposition"]
                for i in item.get("needs", range(1, len(lemmas) + 1))
            },
        )
        if patch["decision"] != "submit":
            return "lean_blocked", patch["reason"]
        patches.append(dict(step=step, module=failed, diagnostics=digest(diagnostics)))
        if (*key[:2], patch["body"]) in seen:
            return "lean_blocked", "Repeated failed declaration"
        item["body"] = patch["body"]
    receipt = build.verify(nodes, ns, count)
    manifest = dict(
        order=list(nodes),
        programs=programs,
        dependencies=prior["receipts"],
        modules=project.metadata(nodes),
        patches=patches,
        compiles=build.compiles,
        steps=steps.copy(),
        specification=statement,
        spec_errors=errors,
        target_sha256=digest(encode(target)),
        draft_sha256=digest(encode(draft)),
    )
    write(build.folder / "manifest.json", manifest)
    receipt["manifest_sha256"] = digest(encode(manifest))
    write(build.folder / "receipt.json", receipt)
    run.formal_receipt = receipt
    decision = ask(
        "equivalence",
        "equivalence",
        **common,
        readback=receipt["readback"],
        manifest_sha256=receipt["manifest_sha256"],
    )
    if decision["decision"] != "pass":
        return "lean_mismatch", decision["obligations"]
    receipt["semantic_review"] = "internal pass"
    return (
        "human_review",
        "Modular Lean checks passed. Inspect the specification and internal comparisons.",
    )


def extract(folder, saved, packets, selected, status):
    directory = folder / "formal-project"
    manifest = read(directory, "manifest")
    if digest(encode(manifest)) != saved["manifest_sha256"] or read(
        directory, "receipt"
    ) != {k: v for k, v in saved.items() if k != "semantic_review"}:
        raise ValueError("Changed Lean project receipt or manifest")
    nodes = project.graph(manifest["programs"], saved["library"], folder.name)
    if (
        project.metadata(nodes) != manifest["modules"]
        or list(nodes) != manifest["order"]
        or digest(nodes["Candidate"]["source"]) != saved["source_sha256"]
    ):
        raise ValueError("Changed Lean module graph")
    sources = {}
    for module, node in nodes.items():
        name = module + ".lean"
        if (directory / name).read_text() != node["source"]:
            raise ValueError("Changed Lean module " + module)
        sources[name] = node["source"]
    if read(folder, "lean-dependencies") != dict(
        receipts=manifest["dependencies"], programs=manifest["programs"][:-1]
    ):
        raise ValueError("Changed project dependencies")
    for phase in [
        "specification",
        "audit",
        "export",
        "independent",
        *["compile-" + k for k in nodes],
        *["replay-" + k for k in nodes],
    ]:
        log = (directory / (phase + ".log")).read_text()
        if saved["steps"][phase] != dict(exit=0, log_sha256=digest(log)):
            raise ValueError("Invalid project log " + phase)
        project.check_log(phase, log)
        if phase == "audit" and (
            log.strip() != saved["readback"] or project.audit(log) != saved["axioms"]
        ):
            raise ValueError("Changed project audit")
        if phase == "specification" and log.strip() != manifest["specification"]:
            raise ValueError("Changed specification readback")
    spec = manifest["programs"][-1]["spec"]
    if selected:
        if (
            saved.get("semantic_review") != "internal pass"
            or manifest["target_sha256"] != digest(encode(selected["target"]))
            or manifest["draft_sha256"] != selected["draft_sha256"]
        ):
            raise ValueError("Unbound Lean project")
        spec_steps = [
            "lean-spec",
            *[f"lean-spec-fix-{i + 1}" for i in range(len(manifest["spec_errors"]))],
        ]
        expected_steps = [
            *spec_steps,
            "lean-spec-check",
            "lean-development",
            *[f"lean-patch-{i}" for i in range(len(manifest["patches"]))],
        ]
        if (
            manifest["steps"] != expected_steps
            or packets[spec_steps[-1]]["output"] != spec
        ):
            raise ValueError("Changed specification or review sequence")
        dev = deepcopy(packets["lean-development"]["output"])
        ns = project.namespace(folder.name)
        choices = {
            ns + "Main": dev,
            **{ns + f"L{i}": v for i, v in enumerate(dev["lemmas"], 1)},
        }
        reconstructed = []
        previous_ticket = packets[selected["reviews"]["integration"]["step"]]["ticket"]
        for step in [*expected_steps, "equivalence"]:
            packet = packets[step]
            if (
                packet["ticket"] <= previous_ticket
                or step in spec_steps
                and packet["role"] != "specification"
                or step in ("lean-spec-check", "equivalence")
                and packet["role"] != "equivalence"
                or step == "lean-development"
                and packet["role"] != "development"
            ):
                raise ValueError("Changed Lean worker role or sequence")
            previous_ticket = packet["ticket"]
            if status["evidence"].get(step) != packet["output_hash"]:
                raise ValueError("Missing Lean project evidence")
            data = inputs(folder, step, packet.get("prompt_hash"))
            if step in spec_steps:
                if (
                    data["target"] != selected["target"]
                    or data["claim"] != selected["draft"]["claim"]
                ):
                    raise ValueError("Changed specification target")
                i = spec_steps.index(step)
                if i and (
                    data["previous"] != packets[spec_steps[i - 1]]["output"]
                    or digest(data["diagnostics"]) != manifest["spec_errors"][i - 1]
                ):
                    raise ValueError("Changed specification diagnostics")
            if step == "lean-development" and (
                data["specification"] != spec
                or data["draft"] != selected["draft"]
                or data["target"] != selected["target"]
            ):
                raise ValueError("Changed development target")
            if step.startswith("lean-patch-"):
                patch = manifest["patches"][int(step.split("-")[-1])]
                item = choices[patch["module"]]
                if (
                    patch["step"] != step
                    or data["module"] != patch["module"]
                    or digest(data["diagnostics"]) != patch["diagnostics"]
                    or packet["output"]["decision"] != "submit"
                ):
                    raise ValueError("Changed Lean repair")
                if patch.get("redesign"):
                    replacement = packet["output"]
                    if (
                        packet["role"] != "development"
                        or data["previous"] != dev
                        or data["specification"] != spec
                        or data["prior"] != interfaces(manifest["programs"][:-1])
                        or not redesign_allowed(
                            reconstructed, patch["module"], data["diagnostics"]
                        )
                        or layout(replacement) == layout(dev)
                    ):
                        raise ValueError("Changed helper redesign")
                    dev = deepcopy(replacement)
                    choices = {
                        ns + "Main": dev,
                        **{ns + f"L{i}": v for i, v in enumerate(dev["lemmas"], 1)},
                    }
                else:
                    if (
                        data["previous"] != item["body"]
                        or packet["role"] != "lean_patch"
                    ):
                        raise ValueError("Changed tactic patch")
                    item["body"] = packet["output"]["body"]
                reconstructed.append(patch)
            if step in ("lean-spec-check", "equivalence"):
                expected = (
                    manifest["specification"]
                    if step == "lean-spec-check"
                    else saved["readback"]
                )
                if (
                    packet["output"]["decision"] != "pass"
                    or data["readback"] != expected
                    or data["target"] != selected["target"]
                    or data["claim"] != selected["draft"]["claim"]
                    or data["definitions"] != spec["definitions"]
                    or data["proposition"] != spec["proposition"]
                    or (
                        step == "equivalence"
                        and data["manifest_sha256"] != saved["manifest_sha256"]
                    )
                ):
                    raise ValueError("Unbound Lean statement review")
        if dev != manifest["programs"][-1]["proof"]:
            raise ValueError("Changed final proof")
    return dict(
        state="saved modular checks only",
        theorem="HarnessResult",
        proposition=spec["proposition"],
        receipt=saved,
        manifest=manifest,
    ), sources
