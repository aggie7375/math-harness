"""One offline evidence check for human reviews, archives and downstream reuse."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from math_harness import efficiency, evidence, persistence, stops
from math_harness.analysis import analyze
from math_harness.common import digest, encode
from math_harness.prooftrace import inputs, read


def simulated(config, usage, job):
    return bool(
        config.get("demo")
        or config.get("synthetic")
        or usage.get("synthetic")
        or any(
            row["job"] == job and row["api_cost"]["basis"] == "simulation"
            for row in usage.get("records", ())
        )
    )


def feedback(live, name=None):
    path = live / "research.sqlite"
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"results", "feedback"} <= tables:
            return {}
        return {
            job: (status, notes, review)
            for job, status, notes, review in db.execute(
                "SELECT job,status,notes,review FROM feedback LEFT JOIN results USING(job) WHERE ? IS NULL OR job=?",
                (name, name),
            )
        }


def label(record, status, assessment, strategies, config):
    if not record:
        return {}
    saved, notes, review = record
    n = json.loads(notes)
    f = json.loads(review)
    rating = f.get("difficulty")
    if (
        not assessment
        or not strategies
        or not n.get("branches")
        or {v["strategy"] for v in n["branches"].values() if v["steps"]}
        != set(strategies) - {"unassigned"}
        or n.get("profile") != config.get("profile")
        or n.get("assessment") != assessment
        or saved != status["status"]
        or not n.get("fingerprint")
        or n["fingerprint"] != digest(encode(status["evidence"]))
        or f.get("fingerprint") != n["fingerprint"]
        or not isinstance(f.get("evidence"), str)
        or not f["evidence"].strip()
        or f.get("verdict") not in ("verified", "unsuccessful")
        or (f["verdict"] == "verified" and saved != "human_review")
        or (
            f.get("issue") is not None
            and (
                f["verdict"] != "unsuccessful"
                or f["issue"] not in ("correctness", "novelty", "scope", "other")
            )
        )
        or (rating is not None and (type(rating) is not int or not 0 <= rating <= 100))
        or (
            f.get("credit")
            and (
                f["verdict"] != "verified"
                or f["credit"] not in strategies
                or f["credit"] == "unassigned"
            )
        )
    ):
        return {}
    return f


def check_selection(folder, selection, config):
    if selection:
        a = selection.get("selected")
        calibration = read(folder, "calibration")
        if (
            (folder / "calibration.json").exists()
            and selection["calibration"] != calibration
        ) or selection["profile"] != config.get("profile"):
            raise ValueError("Changed selection policy")
        if a and a not in selection["ranking"]:
            raise ValueError("Selection outside the recorded pool")


def validate_job(folder, config, report, trace, packets, pause, status, draft, graph):
    selected = None
    synthetic = simulated(config, report, folder.name)
    if (
        not pause
        and status.get("status") == "human_review"
        and not synthetic
        and status.get("published") is False
    ):
        selected = evidence.handoff(folder, status, packets, draft, trace=trace)
        if "capabilities" in config:
            persistence.verify_checkpoint(folder)
            if (
                not (folder / "plan.json").is_file()
                or not (folder / "tree.json").is_file()
            ):
                raise ValueError("Missing proof plan or checkpoint")
            if config["capabilities"]["features"]["enhanced"] and any(
                not packets[k].get("prompt_hash")
                or not (folder / (k + ".prompt.txt")).is_file()
                for k in status["evidence"]
            ):
                raise ValueError("Missing prompt binding for handoff")
        if config.get("lean") and (
            not isinstance(status.get("lean"), dict) or not status["lean"]
        ):
            raise ValueError("Missing Lean handoff receipt")
        for step in status["evidence"]:
            if (
                step.startswith("renew-")
                and report["retrieval"]["clearance"].get(step, {}).get("decision")
                != "clear"
            ):
                raise ValueError("Literature renewal did not clear")
        for name in ("before", "refresh"):
            review = report["retrieval"]["clearance"].get(
                selected["reviews"][name]["step"]
            )
            if not review or review["decision"] != "clear":
                raise ValueError("Literature clearance mismatch")
    verification, source = evidence.verification(folder, status, packets, selected)
    target = selected["target"] if selected else graph.get("target")
    if not target:
        for entry in reversed(trace["lineage"]):
            if entry["role"] in ("priority", "worker"):
                step = entry["step"]
                target = inputs(folder, step, packets[step].get("prompt_hash")).get(
                    "target"
                )
                if target:
                    break
    if "capabilities" in config and (folder / "plan.json").is_file():
        target = persistence.check_plan(read(folder, "plan"), target)
    return selected, verification, source, target


_CURRENT = object()


@dataclass(frozen=True)
class Admission:
    """A candidate can be inspected or recompiled without independent acceptance."""

    disposition: str
    review: dict
    candidate: dict | None

    @property
    def verified(self):
        return self.candidate if self.disposition == "verified" else None


class Archive:
    """Reconstruct the current handoff. Never trust a database verdict alone."""

    @classmethod
    def check_handoff(cls, run, summary):
        """Validate the proposed terminal state before recording a live candidate."""
        report = run.store.report(run.budget.name)
        analysis = analyze(run.dir, report, pending=summary)
        archive = cls(run.dir, analysis, pending=summary)
        if not archive.selected or archive.target != run.selected:
            raise ValueError("Missing or changed live handoff")
        if not analysis[1]["reconciled"]:
            raise ValueError("Cannot reconcile live handoff with launch ledger")
        packets = analysis[-1]
        for step, record in run.records.items():
            if encode(packets[step]) != encode(record):
                raise ValueError("Changed live receipt for " + step)

    def __init__(self, folder, analysis=None, *, pending=None):
        self.folder = folder
        self.analysis = analysis or analyze(folder)
        config, usage, parts, trace, packets = self.analysis
        self.synthetic = simulated(config, usage, folder.name)
        pause = read(folder, "pause") if pending is None else {}
        self.status = status = (
            pending if pending is not None else pause or read(folder, "status")
        )
        self.paused = pending is None and (folder / "pause.json").exists()
        if self.paused and not pause:
            raise ValueError("Invalid pause record")
        self.tree = read(folder, "tree")
        self.graph = read(folder, "obligations").get("data", {})
        self.selection = read(folder, "selection")
        check_selection(folder, self.selection, config)
        self.assessment = self.selection.get("selected") or {}
        self.draft = read(folder, "draft")
        rows = parts["job"]
        if len({r["id"] for r in rows}) != len(rows):
            raise ValueError("Duplicate launch")
        pins = status.get("evidence", {})
        if not pause:
            if any(
                k not in packets or packets[k]["output_hash"] != v
                for k, v in pins.items()
            ):
                raise ValueError("Incomplete evidence")
            if self.assessment != (status.get("selection") or {}):
                raise ValueError("Changed selection")
        self.selected, self.verification, self.source, self.target = validate_job(
            folder, config, usage, trace, packets, pause, status, self.draft, self.graph
        )
        if (
            self.assessment
            and self.target
            and self.assessment["identity"] != self.target["identity"]
        ):
            raise ValueError("Changed target")
        self.details = efficiency.diagnostics(
            rows, self.tree, trace, packets, observed=usage["observed"]
        )
        self.state = status.get("status", "paused" if self.paused else "unfinished")
        self.reason = str(status.get("reason") or status.get("note") or "")
        self.price = dict(usage["job_api_cost"])
        self.phases = {
            k: {key: v["cost"][key] for key in ("launches", "known_usd", "total_usd")}
            for k, v in usage["phases"].items()
        }
        if not usage["reconciled"]:
            self.price["total_usd"] = None
        self.failure = stops.diagnose(self)
        if self.failure:
            usage["failure"] = self.failure
        self.strategies = set(self.details["strategies"]) - {"unassigned"}
        self.issue = None
        self.binding = None
        if (
            pending is None
            and not self.synthetic
            and not self.paused
            and pins
            and self.target
            and (status.get("status") != "human_review" or self.selected)
        ):
            prompts = {}
            read_quarantine = read(folder, "register").get("quarantine", {})
            for step in pins:
                packet = packets[step]
                path = folder / (step + ".prompt.txt")
                expected = packet.get("prompt_hash")
                if not expected or not path.is_file():
                    break
                # prooftrace already checks every prompt outside quarantine.
                if step in read_quarantine and digest(path.read_text()) != expected:
                    raise ValueError("Changed prompt for " + step)
                prompts[step] = [packet["role"], packet["ticket"], expected]
            else:
                self.binding = digest(
                    encode(
                        [
                            "review-v1",
                            folder.name,
                            status,
                            self.target,
                            self.draft,
                            prompts,
                            sorted(self.strategies),
                            self.verification.get("receipt"),
                        ]
                    )
                )

    @property
    def strategy_metrics(self):
        """Project per-strategy measurements only for offline evaluation."""
        usage = self.analysis[1]
        return {
            name: dict(
                launches=v["cost"]["launches"],
                usd=v["cost"]["total_usd"] if usage["reconciled"] else None,
                candidates=v["decisions"].get("candidate", 0),
                direct=len(v["direct_sources"]),
                synthesis=len(v["supplied_to_synthesis"]),
            )
            for name, v in self.details["strategies"].items()
        }

    def review(self, record):
        if not record or not self.binding:
            return {}
        try:
            f = label(
                record, self.status, self.assessment, self.strategies, self.analysis[0]
            )
            if f.get("binding") == self.binding:
                return f
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        return {}

    def admission(self, record=_CURRENT):
        """Resolve the evidence and verdict together against one feedback snapshot."""
        if self.synthetic:
            return Admission("synthetic", {}, None)
        if record is _CURRENT:
            record = feedback(self.folder.parent, self.folder.name).get(
                self.folder.name
            )
        if record is None:
            return Admission("unreviewed", {}, self.selected)
        review = self.review(record)
        verdict = review.get("verdict", "unbound")
        return Admission(
            verdict, review, self.selected if verdict == "verified" else None
        )

    def disposition(self):
        result = self.admission()
        self.issue = result.review.get("issue")
        return result.disposition


def simulated_folder(folder):
    config = read(folder, "run")
    return simulated(config, read(folder, "usage"), folder.name)


def reusable_notes(folder):
    """Loose notes remain provisional. Exclude disputed and simulated sources."""
    try:
        if simulated_folder(folder):
            return False
        record = feedback(folder.parent, folder.name).get(folder.name)
        if record or (folder / "status.json").is_file():
            archive = Archive(folder)
            return not archive.paused and archive.admission(record).disposition in (
                "verified",
                "unreviewed",
            )
        return not (folder / "pause.json").exists()
    except (ValueError, KeyError, TypeError, OSError, AttributeError, IndexError):
        return False
