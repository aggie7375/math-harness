"""Conservative local checks and compact, provisional mathematical evidence.

Text agreement is a prerequisite for reuse. It does not establish truth.
"""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from math_harness.progress import similar

MISSING = {"", "none", "unknown", "n/a", "not applicable"}
RETRACTIONS = {
    "withdrawal": r"\b(?:i|we) (?:must |hereby )?(?:withdraw|retract)\b|\b(?:must|should|needs? to) be (?:withdrawn|retracted)\b|\b(?:claim|deduction|conclusion|assertion)s? (?:is|are|must be) (?:unproved|unproven|withdrawn|retracted|incorrect)\b",
    "unsupported_scope": r"\bfails? to (?:establish|justify|prove) (?:its|the|my|our|this) (?:proposed |stated |claimed )?(?:conclusion|claim|scope|deduction)\b|\bonly [^.!?\n]{1,160} (?:is|are) established by this proof\b",
    "field_correction": r"\b(?:correction|corrects?|reverses?|error|mistake|incorrect)\b[^.!?\n]{0,90}\b(?:claim field|next step|deduction field|stated parity|above claim|claim above)\b|\b(?:claim field|deduction field|next step)\b[^.!?\n]{0,60}\b(?:wrong|incorrect|reversed)\b",
}
GENERIC = set(
    """the for and are that with from this which there every integer integers positive nonnegative negative
define defined denotes denote where such that exists given equation definition section problem conjecture theorem
questions question proof numbers number page verified against primary source paper lemma holds result reference
satisfying writing explicitly statement must show prove case cases open abstract only every all any whether
arxiv org https http www pdf abs preprint follow original mathematical form using when then every each
finite possible family find first suppose assume implies iff over bound bounds without into whose check
connected simple odd even conjectures between least most both general distinct values value greater less
remaining condition conditions version statement article considers following corresponding existence
integers smallest largest arbitrary natural sufficient necessary satisfies reference nonzero exactly""".split()
)


def source_ids(text):
    return set(re.findall(r"(?<!\d)\d{4}\.\d{4,5}(?!\d)", text))


def terms(text):
    return (
        set(re.findall(r"[^\W\d_]{3,}", re.sub(r"https?://\S+", " ", text).casefold()))
        - GENERIC
    )


def relevant(query, title):
    if source_ids(query) & source_ids(title):
        return True
    words = terms(query)
    overlap = words & terms(title)
    return (
        len(overlap) >= 2
        or any(len(w) >= 7 for w in overlap)
        or (len(words) == 1 and bool(overlap))
    )


def parity(text):
    found = {}
    for var, sign in re.findall(r"\b([a-z])\s+(?:is\s+)?(even|odd)\b", text):
        found.setdefault(var, set()).add(sign)
    for sign, var in re.findall(r"\b(even|odd)\s+([a-z])\b", text):
        found.setdefault(var, set()).add(sign)
    return found


def incompatible(a, b):
    x, y = parity(a), parity(b)
    if any(len(x[k]) == len(y[k]) == 1 and x[k] != y[k] for k in x.keys() & y.keys()):
        return "parity_conflict"
    if re.search(r"\b(?:all|every|any)\b", a, re.I) and re.search(
        r"\b(?:only for|restricted to|limited to|only when)\b", b, re.I
    ):
        return "quantifier_conflict"
    return None


def issues(answer):
    if not isinstance(answer, dict):
        return ["malformed"]
    body = "\n".join(
        str(answer.get(k, ""))
        for k in (
            "proof",
            "checks",
            "boundary",
            "deduction",
            "claim",
            "next_step",
            "obstacle",
            "method_check",
            "suggested_lemma",
            "reduction",
        )
    )
    reasons = [
        key for key, pattern in RETRACTIONS.items() if re.search(pattern, body, re.I)
    ]
    proof = str(answer.get("proof", ""))
    conclusion = re.split(r"\n\s*\n|(?<=[.!?])\s+", proof.strip())[-1].strip("* ")
    if re.match(
        r"^(?:thus|hence|therefore|in conclusion|we (?:have )?proved?|conclusion|the proved scope)\b",
        conclusion,
        re.I,
    ):
        for key in ("claim", "deduction"):
            reason = incompatible(str(answer.get(key, "")), conclusion)
            if reason and reason not in reasons:
                reasons.append(reason)
    # A next step can address the complementary case. Only compare explicit
    # assertions of coverage, never a request to investigate a different case.
    for key in ("next_step", "boundary", "deduction"):
        scope = str(answer.get(key, ""))
        if re.search(
            r"\b(?:already (?:proved|covered)|proved (?:case|scope)|established for|holds only|only for|restricted to)\b",
            scope,
            re.I,
        ):
            reason = incompatible(str(answer.get("claim", "")), scope)
            if reason and reason not in reasons:
                reasons.append(reason)
    if answer.get("decision") == "candidate":
        if (
            proof.strip().lower() in MISSING
            or str(answer.get("claim", "")).strip().lower() in MISSING
        ):
            reasons.append("empty_candidate")
        if re.search(
            r"\b(?:the (?:full |general )?(?:claim|conjecture|problem)|a gap) remains (?:open|unresolved|unproved)\b",
            body,
            re.I,
        ):
            reasons.append("incomplete_candidate")
    return reasons


def safe_note(home, note):
    """Old obstacle rows can omit the retraction found in the source packet."""
    try:
        obj = json.loads(note["body"])
    except (ValueError, TypeError):
        obj = None
    if isinstance(obj, dict) and issues(obj):
        return False
    if note["kind"] == "obstacle" or note["kind"].startswith("unverified "):
        path = Path(note["source"])
        if (
            len(path.parts) != 2
            or path.parts[0] != note["job"]
            or not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\.json", str(path))
        ):
            return False
        try:
            packet = json.loads((home / path).read_text())
            canonical = json.dumps(
                packet["output"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            if hashlib.sha256(canonical.encode()).hexdigest() != packet[
                "output_hash"
            ] or issues(packet["output"]):
                return False
            if note["kind"] == "unverified deduction" and (
                not isinstance(obj, dict) or obj.get("sha256") != packet["output_hash"]
            ):
                return False
        except (OSError, ValueError, KeyError, TypeError):
            return False
    return True


METHODS = {
    "direct": "Give a structural implication with its hypotheses and boundary check.",
    "algebra": "Give the transformed claim and check divisibility or the reverse implication.",
    "counter": "Seek a refutation first. Report the witness tested, an exact exclusion range or an obstruction to a search. Use a suitable recipe before repeating algebra.",
    "experiment": "Design and use a discriminating bounded test. State inputs, expected falsifier and what the result permits.",
}
GUIDE = """Solve only this assignment by the assigned method. Align claim, proof, checks,
boundary and next_step. Report failed approaches. Give one concrete method_check using
the assigned terminology. Re-derive notes, provisional facts and child results. A child
candidate solves its lemma only. Finite tests cannot establish an unbounded claim.
For a candidate or new partial result use progress=advance with a new, precisely scoped
deduction. Otherwise use reformulation, blocked or pending (experiment/delegate), and
deduction='none'. Name one obstacle consistently or 'none' if resolved.
For a partial result suggest one narrower self-contained proposition in suggested_lemma
or use 'none'. Delegate up to three strictly smaller self-contained lemmas with needs
listing only earlier indices from 0. For experiments give a recipe and JSON arguments
as a string. No code. Default lemmas=[], experiment='none', arguments='[]'. Avoid repeat
requests. Use difficulty easy, medium or hard. Give your best result on the last turn."""
CHECKS = {
    "direct": r"hypothes\w*|assum\w*|impli\w*|boundar\w*|base|extrem\w*|induct\w*|structur\w*|invariant\w*|case\w*|equal\w*|substitut\w*|deduc\w*|divisib\w*",
    "algebra": r"revers\w*|equival\w*|divisib\w*|substitut\w*|transform\w*|identity|factor\w*|denominator\w*|cancel\w*|expan\w*|invert\w*",
    "counter": r"witness\w*|counterexample\w*|refut\w*|obstruction\w*|test\w*|evaluat\w*|search\w*|enumerat\w*|exclu\w*|comput\w*|falsif\w*|impossible|infeasible",
    "experiment": r"test\w*|evaluat\w*|enumerat\w*|comput\w*|experiment\w*|falsif\w*|infeasible",
}


def method_issues(strategy, a, has_test):
    if a["decision"] not in ("candidate", "partial") or (
        a["decision"] == "partial" and a["progress"] != "advance"
    ):
        return []
    if "method_check" not in a:  # Historical evidence
        return []
    check = a["method_check"].strip()
    if check.lower() in MISSING:
        return ["missing_method_check"]
    if not re.search(r"\b(?:" + CHECKS[strategy] + r")\b", check, re.I):
        return ["strategy_drift"]
    if (
        strategy == "experiment"
        and not has_test
        and not re.search(r"\d|infeasible", check, re.I)
    ):
        return ["missing_test"]
    return []


def inspect_packet(a, strategy, tested=False, *, strict=False):
    flags = issues(a) + method_issues(strategy, a, tested)
    if (
        strict
        and strategy in ("counter", "experiment")
        and not tested
        and a.get("progress") == "advance"
        and a["decision"] in ("candidate", "partial")
        and not re.search(
            r"\d|[=<>≤≥]|\b(?:infeasible|obstruction|impossible|unbounded|cannot|infinite|symbolic)\b",
            a.get("method_check", ""),
            re.I,
        )
    ):
        flags.append("missing_falsification_detail")
    if a.get("progress") == "advance" and any(
        str(a.get(k, "")).strip().lower() in MISSING
        for k in ("claim", "proof", "deduction", "checks")
    ):
        flags.append("missing_support")
    if a["decision"] == "candidate" and a.get("progress") != "advance":
        flags.append("candidate_without_advance")
    return flags


def lemma(a, task):
    suggestion = a.get("suggested_lemma", "").strip()
    if suggestion.lower() in MISSING:
        # Only extract a clearly marked, independently checkable obligation.
        match = re.match(
            r"^(?:lemma|subgoal|sufficient to prove)\s*[:—-]\s*(.+)$",
            a["next_step"].strip(),
            re.I,
        )
        if not match:
            return None
        suggestion = match[1]
    if (
        not 12 <= len(suggestion) <= 900
        or similar(suggestion, task)
        or task.strip() in suggestion
    ):
        return None
    return suggestion


class Register:
    def __init__(self, *, scoped=False):
        self.scoped = scoped
        self.entries = []
        self.quarantine = {}
        self.links = []

    def record(self, n, a, step, sha, flags, *, tested=False, index=-1):
        item = n["history"][index]
        item["score"] = 0
        if flags:
            self.quarantine[step] = flags
            item.update(
                progress="blocked",
                deduction="none",
                obstacle="Recheck the argument from the target.",
                claim="Withheld",
                boundary="Withheld",
                decision="partial",
                flags=flags,
            )
            if item is n["history"][-1]:
                n.pop("answer", None)
            return
        if item["progress"] != "advance" or a["decision"] not in (
            "partial",
            "candidate",
        ):
            return
        same = next(
            (
                e
                for e in self.entries
                if e["branch"].startswith("blind") == n["id"].startswith("blind")
                and (
                    not self.scoped
                    or (
                        e["boundary"] == item["boundary"]
                        and e["scope"] == (n["task"] if n["parent"] else "target")
                    )
                )
                and similar(e["deduction"], item["deduction"])
            ),
            None,
        )
        if same:
            item.update(progress="reformulation", duplicate_of=same["step"])
            return
        score = 1 + int(bool(a.get("method_check"))) + int(tested)
        item["score"] = score
        self.entries.append(
            dict(
                step=step,
                branch=n["id"],
                sha256=sha,
                score=score,
                kind="lemma" if n["parent"] else "deduction",
                scope=n["task"] if n["parent"] else "target",
                deduction=item["deduction"],
                boundary=item["boundary"],
                checks=a["checks"],
                obstacle=item["obstacle"],
            )
        )

    def visible(self, n):
        if n["id"].startswith("blind"):
            return []
        return [
            e
            for e in reversed(self.entries)
            if not e["branch"].startswith("blind")
            and e["branch"] != n["id"]
            and e["scope"] == "target"
        ]

    def combine(self, n, visible, step):
        own = next((e for e in reversed(self.entries) if e["branch"] == n["id"]), None)
        if (
            not own
            or n["parent"]
            or not visible
            or n["history"][-1].get("score", 0) == 0
        ):
            return None
        for other in visible:
            pair = sorted([own["step"], other["step"]])
            if not any(link["sources"] == pair for link in self.links):
                self.links.append(dict(step=step, sources=pair))
                return dict(
                    sources=pair,
                    task="Reconcile the two scopes. Re-derive any shared step, then combine them or identify the exact incompatibility.",
                )
        return None

    def summary(self):
        return dict(
            provisional=len(self.entries),
            quarantined=len(self.quarantine),
            flags=dict(
                Counter(f for reasons in self.quarantine.values() for f in reasons)
            ),
            cross_branch_links=len(self.links),
        )

    def export(self):
        return dict(
            status="Provisional, locally screened. Recheck all claims.",
            entries=self.entries,
            quarantine=self.quarantine,
            links=self.links,
            summary=self.summary(),
        )
