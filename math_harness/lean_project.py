"""Generate a closed module graph. Only controller-owned names enter commands."""

import os
import re

from math_harness import formal, roles
from math_harness.runtime import Pause, digest, encode, process, write


def namespace(job):
    return "H" + digest(job)[:16]


def definitions(spec):
    roles.validate("specification", spec)
    if spec["decision"] != "submit":
        raise ValueError("Missing specification")
    lines = []
    for i, item in enumerate(spec["definitions"], 1):
        typ, value = item["type"], item["value"]
        if "\n" in value:
            raise ValueError("Use one-line definitions")
        formal.source(typ, value)
        lines.append(f"def D{i} : ({typ}) := ({value})")
    formal.source(spec["proposition"], "skip")
    lines.append(f"def Statement : Prop := ({spec['proposition']})")
    return "\n".join(lines)


def theorem(name, prop, body):
    formal.source(prop, body)
    return f"theorem {name} : ({prop}) := by\n" + "\n".join(
        "  " + line for line in body.splitlines()
    )


def audit(log):
    # Inspect only Lean's axiom line, never a string literal printed in the specification.
    lines = re.findall(
        r"^'HarnessResult' (?:does not depend on any axioms|depends on axioms:\s*\[[^\]]*\])",
        log,
        re.M,
    )
    if len(lines) != 1:
        raise ValueError("Missing or ambiguous axiom audit")
    return formal.audit(lines[0])


def graph(programs, library, job):
    if library not in ("Std", "Mathlib"):
        raise ValueError("Unsupported Lean library")
    nodes = {}
    for program in programs:
        ns = namespace(program["job"])
        spec = program["spec"]
        first = ns + "Specification"
        if first in nodes:
            raise ValueError("Conflicting Lean dependency")

        def add(module, imports, code):
            if any(k not in nodes and k != library for k in imports):
                raise ValueError("Missing or cyclic Lean import")
            header = "".join(f"import {k}\n" for k in imports)
            nodes[module] = dict(
                imports=imports,
                source=header + "set_option autoImplicit false\n" + code + "\n",
            )

        add(first, [library], f"namespace {ns}\n{definitions(spec)}\nend {ns}")
        dev = program.get("proof")
        if dev is None:
            continue
        roles.validate("development", dev)
        if dev["decision"] != "submit":
            raise ValueError("Missing proof")
        base = [first] + [namespace(name) + "Main" for name in program["uses"]]
        helpers = []
        for i, item in enumerate(dev["lemmas"], 1):
            name = f"L{i}"
            body = theorem(name, item["proposition"], item["body"])
            add(
                ns + name,
                base + [helpers[k - 1] for k in item["needs"]],
                f"namespace {ns}\n{body}\nend {ns}",
            )
            helpers.append(ns + name)
        body = theorem("Result", spec["proposition"], dev["body"])
        add(ns + "Main", base + helpers, f"namespace {ns}\n{body}\nend {ns}")
    if programs[-1]["job"] != job:
        raise ValueError("Unexpected Lean project identity")
    if "proof" in programs[-1]:
        add(
            "Candidate",
            [ns + "Main"],
            f"theorem HarnessResult : {ns}.Statement := {ns}.Result",
        )
    return nodes


def metadata(nodes):
    return {
        k: dict(imports=v["imports"], sha256=digest(v["source"]))
        for k, v in nodes.items()
    }


def check_log(phase, log):
    if phase.startswith("replay-") and "replaying " + phase[7:] not in log.splitlines():
        raise ValueError("Missing replay for " + phase[7:])
    if phase == "independent" and not re.search(
        r"checked [1-9][0-9]* declarations", log
    ):
        raise ValueError("Missing independent replay")


class CompileError(ValueError):
    def __init__(self, module, log):
        self.module = module
        super().__init__(log[-2500:])


class Build:
    def __init__(self, run, tmp):
        self.focused = getattr(run, "plan", {}).get("focused_context")
        self.tool = run.lean
        self.remaining = run.budget.remaining
        self.tmp = tmp
        self.folder = run.dir / "formal-project"
        self.folder.mkdir(exist_ok=True)
        self.keys = {}
        self.steps = {}
        self.compiles = []
        self.env = dict(
            PATH=str(self.tool.bin) + ":/usr/bin:/bin",
            HOME=str(tmp),
            TMPDIR=str(tmp),
            LEAN_PATH=os.pathsep.join(str(p) for p in [tmp, *self.tool.paths]),
            LEAN_NUM_THREADS="1",
        )

    def command(self, phase, exe, *args):
        cmd = [str(self.tool.bin / exe), *args]
        code, out, err = process(
            self.tool.isolate(cmd, self.tmp),
            self.tmp,
            min(180, self.remaining()),
            env=self.env,
        )
        if phase == "export" and not code:
            if "HarnessResult" not in out:
                raise Pause("Missing HarnessResult export")
            write(self.tmp / "proof.ndjson", out)
            self.export_sha256 = digest(out)
            out = "Exported HarnessResult"
        log = (out + err).replace(str(self.tmp), ".")
        write(self.folder / (phase + ".log"), log)
        if code:
            if (
                phase.startswith("compile-")
                and code > 0
                and not any(x in log for x in ("sandbox", "bwrap:", "unknown module"))
            ):
                raise CompileError(
                    phase[8:], formal.diagnostic(log[-2500:]) if self.focused else log
                )
            raise Pause(phase + " infrastructure failure: " + log[-1000:])
        check_log(phase, log)
        self.steps[phase] = dict(exit=0, log_sha256=digest(log))
        return log

    def compile(self, nodes):
        for name, item in nodes.items():
            text = item["source"]
            key = digest(encode([text, [self.keys.get(k) for k in item["imports"]]]))
            if self.keys.get(name) == key:
                continue
            # A failed rebuild invalidates the old artifact too.
            self.keys.pop(name, None)
            self.compiles.append(name)
            write(self.tmp / (name + ".lean"), text)
            write(self.folder / (name + ".lean"), text)
            self.command(
                "compile-" + name,
                "lean",
                "-j1",
                "-M4096",
                "-DwarningAsError=true",
                "-o",
                name + ".olean",
                name + ".lean",
            )
            self.keys[name] = key

    def inspect(self, module, ns, count, final=False):
        code = f"import {module}\n"
        code += "".join(f"#print {ns}.D{i + 1}\n" for i in range(count))
        code += f"#print {ns}.Statement\n"
        if final:
            code += "#print axioms HarnessResult\n#check @HarnessResult\n"
        write(self.tmp / "Audit.lean", code)
        return self.command(
            "audit" if final else "specification", "lean", "-j1", "-M4096", "Audit.lean"
        ).strip()

    def verify(self, nodes, ns, count):
        readback = self.inspect("Candidate", ns, count, True)
        axioms = audit(readback)
        for name in nodes:
            self.command("replay-" + name, "leanchecker", "-v", name)
        self.command("export", "leanexport", "Candidate", "--", "HarnessResult")
        self.command("independent", "lean4lean", "--import", "proof.ndjson")
        return dict(
            format="modules-v1",
            version=self.tool.version,
            library=self.tool.lib,
            source_sha256=digest(nodes["Candidate"]["source"]),
            export_sha256=self.export_sha256,
            readback=readback,
            axioms=axioms,
            steps=self.steps,
        )
