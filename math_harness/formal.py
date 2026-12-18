"""Single-declaration Lean verification with separate axiom audit and kernel replay."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from math_harness.common import repeated
from math_harness.runtime import BudgetExhausted, Pause, digest, process, write

ALLOWED = {"propext", "Classical.choice", "Quot.sound"}
DENIED = re.compile(
    r"\b(sorry\w*|admit|axiom|unsafe|native_decide|ofReduceBool|ofReduceNat|run_tac|run_cmd|set_option|elab|syntax|macro|import|initialize|opaque|theorem|def|example|namespace|instance|attribute|where|command|implemented_by|partial|extern|IO|Lean|meta|open|section|end|deriving|inductive|class|structure|abbrev|notation|export|builtin_initialize)\b|#|\x60|/-|--|[\x00-\x09\x0b-\x1f]"
)


def diagnostic(text):
    """Shorten adjacent identical lines only. The compiler log stays intact."""
    packed = "".join(
        (f"[{count} identical lines] " if count > 1 else "") + line
        for count, line in repeated(text.splitlines(keepends=True))
    )
    return packed if len(packed) < len(text) else text


def source(prop, body, library="Std"):
    if (
        library not in ("Std", "Mathlib")
        or "\n" in prop
        or not prop.strip()
        or not body.strip()
        or DENIED.search(prop + "\n" + body)
    ):
        raise ValueError(
            "Use a single closed proposition and tactic body. No commands, comments, metaprogramming or placeholders."
        )
    return (
        f"import {library}\nset_option autoImplicit false\ntheorem HarnessResult : ({prop}) := by\n"
        + "".join("  " + s + "\n" for s in body.splitlines())
    )


def audit(text):
    if "'HarnessResult' does not depend on any axioms" in text:
        return []
    m = re.search(r"'HarnessResult' depends on axioms:\s*\[([^\]]*)\]", text)
    if not m:
        raise ValueError("Missing axiom record: " + text[-500:])
    names = {s.strip() for s in m.group(1).split(",")}
    if names - ALLOWED:
        raise ValueError(
            "Unexpected transitive axioms: " + str(sorted(names - ALLOWED))
        )
    return sorted(names)


class Lean:
    def __init__(self, bin_dir=None, project=None):
        folder = bin_dir or os.environ.get("LEAN_BIN")
        if not folder:
            exe = shutil.which("lean")
            if not exe:
                raise Pause("Set LEAN_BIN to a Lean 4 toolchain bin directory")
            folder = Path(exe).parent
        self.bin = Path(folder).resolve()
        self.roots = [self.bin.parent]
        self.project = Path(project).resolve() if project else None
        self.lib = "Mathlib" if self.project else "Std"
        self.paths = []
        for name in ("lean", "leanchecker", "leanexport", "lean4lean"):
            if not (self.bin / name).is_file():
                raise Pause("Missing Lean tool: " + name)
        if self.project:
            self.paths = [
                self.project / ".lake/build/lib/lean",
                *sorted(self.project.glob(".lake/packages/*/.lake/build/lib/lean")),
            ]
            if not any((p / "Mathlib.olean").is_file() for p in self.paths):
                raise Pause("Build the trusted Mathlib project first")
            self.roots += self.paths
        self.version = subprocess.check_output(
            [str(self.bin / "lean"), "--version"], text=True, timeout=10
        ).strip()

    def isolate(self, cmd, tmp):
        if sys.platform == "darwin" and shutil.which("sandbox-exec"):
            reads = [str(x) for x in [*self.roots, tmp]] + [
                "/usr/lib",
                "/System",
                "/private/etc",
                "/dev",
                "/usr/share",
                "/Library/Apple",
                "/private/preboot/Cryptexes",
                "/private/var/db/dyld",
                "/System/Volumes/Preboot/Cryptexes",
            ]
            profile = (
                """(version 1)(deny default)(import "system.sb")
            (allow process-exec process-fork signal sysctl-read)
            (allow file-read-metadata)
            (allow file-read* file-map-executable """
                + " ".join("(subpath " + json.dumps(p) + ")" for p in reads)
                + ")"
                + "(allow file-write* (subpath "
                + json.dumps(str(tmp))
                + ') (literal "/dev/null"))'
            )
            return ["/usr/bin/sandbox-exec", "-p", profile] + cmd
        if sys.platform.startswith("linux") and shutil.which("bwrap"):
            args = [
                "bwrap",
                "--die-with-parent",
                "--unshare-all",
                "--new-session",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
            ]
            for p in [
                Path("/usr"),
                Path("/lib"),
                Path("/lib64"),
                Path("/bin"),
                *self.roots,
            ]:
                if p.is_dir():
                    args += ["--ro-bind", str(p), str(p)]
            return args + [
                "--bind",
                str(tmp),
                str(tmp),
                "--chdir",
                str(tmp),
                "--",
                *cmd,
            ]
        raise Pause("Lean requires macOS sandbox-exec or Linux bubblewrap")

    def verify(self, folder, prop, body, remaining):
        folder.mkdir(parents=True, exist_ok=True)
        text = source(prop, body, self.lib)
        write(folder / "Candidate.lean", text)
        report = dict(
            version=self.version, source_sha256=digest(text), library=self.lib, steps={}
        )
        with tempfile.TemporaryDirectory(prefix="math-lean-") as raw:
            tmp = Path(raw).resolve()
            write(tmp / "Candidate.lean", text)
            write(
                tmp / "Audit.lean",
                "import Candidate\n#print axioms HarnessResult\n#check @HarnessResult\n",
            )
            env = {
                "PATH": str(self.bin) + ":/usr/bin:/bin",
                "HOME": str(tmp),
                "TMPDIR": str(tmp),
                "LEAN_PATH": os.pathsep.join(str(p) for p in [tmp, *self.paths]),
                "LEAN_NUM_THREADS": "1",
            }
            for phase, args in [
                (
                    "compile",
                    [
                        "lean",
                        "-j1",
                        "-M4096",
                        "-DwarningAsError=true",
                        "-o",
                        "Candidate.olean",
                        "Candidate.lean",
                    ],
                ),
                ("audit", ["lean", "-j1", "-M4096", "Audit.lean"]),
                ("replay", ["leanchecker", "-v", "Candidate"]),
                ("export", ["leanexport", "Candidate", "--", "HarnessResult"]),
                ("independent", ["lean4lean", "--import", "proof.ndjson"]),
            ]:
                cmd = [str(self.bin / args[0]), *args[1:]]
                code, out, err = process(
                    self.isolate(cmd, tmp), tmp, min(180, remaining()), env=env
                )
                if phase == "export" and not code:
                    if "HarnessResult" not in out:
                        raise Pause("Missing theorem in kernel export")
                    write(tmp / "proof.ndjson", out)
                    report["export_sha256"] = digest(out)
                    out = "Exported HarnessResult"
                log = (out + err).replace(str(tmp), ".")
                write(folder / (phase + ".log"), log)
                report["steps"][phase] = {"exit": code, "log_sha256": digest(log)}
                write(folder / "receipt.json", report)
                if code:
                    if (
                        code < 0
                        or phase != "compile"
                        or "sandbox" in log
                        or "bwrap:" in log
                        or "unknown module" in log
                    ):
                        raise Pause(phase + " infrastructure failure: " + log[-1000:])
                    raise ValueError(log[-2500:])
                if phase == "audit":
                    report["axioms"] = audit(log)
                    report["readback"] = log.strip()
                if phase == "independent" and not re.search(
                    r"checked [1-9][0-9]* declarations", log
                ):
                    raise Pause("No independent kernel receipt")
                if phase == "replay" and "replaying Candidate" not in log:
                    raise Pause("Missing module-specific replay receipt")
        write(folder / "receipt.json", report)
        return report


def formalize(run, target, draft):
    tool = run.lean
    old = None
    feedback = ""
    seen = set()
    from itertools import count

    failures = []
    for i in count() if run.cfg.until_solved else range(run.formal_limit + 1):
        if (
            i
            and not (run.dir / f"lean-{i}.json").exists()
            and not run.budget.authorize("formal")
        ):
            raise BudgetExhausted(
                "Reserve room for the Lean repair and statement comparison"
            )
        result = run.ask(
            f"lean-{i}",
            "formal",
            target=target,
            draft=draft,
            previous=old,
            diagnostics=diagnostic(feedback)
            if feedback and getattr(run, "plan", {}).get("focused_context")
            else feedback,
            environment=[tool.version, tool.lib],
        )
        if result["decision"] != "submit":
            return "lean_blocked", result["reason"]
        if old and old["proposition"] != result["proposition"]:
            return "lean_blocked", "Attempted change to frozen proposition"
        prop, body = result["proposition"], result["body"]
        if (prop, body) in seen:
            return "lean_blocked", "Repeated failed formalization"
        seen.add((prop, body))
        try:
            receipt = tool.verify(
                run.dir / f"formal-{i}", prop, body, run.budget.remaining
            )
        except ValueError as e:
            old = result
            feedback = str(e)
            write(run.dir / f"lean-error-{i}.txt", feedback)
            failures.append(feedback)
            if (
                run.cfg.until_solved
                and len(failures) >= 3
                and len(set(failures[-3:])) == 1
            ):
                return "lean_blocked", "Repeated Lean diagnostics. " + feedback
            continue
        run.formal_receipt = receipt
        decision = run.ask(
            "equivalence",
            "equivalence",
            target=target,
            claim=draft["claim"],
            proposition=prop,
            readback=receipt["readback"],
        )
        if decision["decision"] != "pass":
            return "lean_mismatch", decision["obligations"]
        run.formal_receipt["semantic_review"] = "internal pass"
        return (
            "human_review",
            "Lean compiled, axiom audit and kernel replay passed. Inspect the internal statement comparison.",
        )
    run.formal_retry = "proof"
    return "lean_blocked", feedback
