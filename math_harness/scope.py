"""Conservative comparisons of integer domains in a target and a claim.
Unsupported constraints stay with the literature reviewer.
"""

import re

VAR = r"(?<!\w)([a-zℓ])(?![a-z_])"
OP = r"(<=|>=|<|>)"
NUM = r"(-?\d{1,15})(?!\w|\.\d)"
FORWARD = re.compile(VAR + r"\s*" + OP + r"\s*" + NUM)
REVERSE = re.compile(NUM + r"\s*" + OP + r"\s*" + VAR)
LIMITS = re.compile(
    r"\b(?:partial(?:ly)?|special cases?|restricted|conditional(?:ly)?|assuming|under (?:the )?(?:assumption|hypothesis)|sufficiently (?:large|small)|asymptotic(?:ally)?|weaker|up to|at most|at least|bounded|only for|for (?:the )?case|for (?:all )?(?:trees|graphs) (?:with|of)|for (?:all )?(?:planar|bipartite|regular|cubic|sparse|triangle-free) graphs|for (?:small|large|fixed|certain|some|specific)|in (?:the )?case of|when(?:ever)?|except|finite range|through (?:length )?\d+)\b",
    re.I,
)


def normalize(text):
    value = re.sub(
        r"\\(?:geq?|leq?|lt|gt|ell)(?![a-z])",
        lambda m: {"ge": ">=", "le": "<=", "lt": "<", "gt": ">", "el": "ℓ"}[m[0][1:3]],
        text,
    )
    return (
        re.sub(r"\\[()\[\]]", "", value)
        .replace("≥", ">=")
        .replace("≤", "<=")
        .replace("−", "-")
        .replace("ℓ", "l")
    )


def bounds(text):
    found = {}
    for var, op, num in FORWARD.findall(text):
        value = int(num) + (op == ">") - (op == "<")
        found.setdefault(var + op[0], set()).add(value)
    for num, op, var in REVERSE.findall(text):
        value = int(num) + (op == "<") - (op == ">")
        found.setdefault(var + (">" if op[0] == "<" else "<"), set()).add(value)
    return {k: sorted(v) for k, v in found.items()}


def domain(text):
    text = normalize(text)
    result = bounds(text)
    # A common index domain, including its equivalent upper endpoint.
    if re.search(r"1\s*<=\s*k\s*(?:<\s*n\b|<=\s*n\s*-\s*1\b)", text):
        result["k<n"] = True
    return result


def compare(target, text, ref):
    """Match scope near the cited assertion, excluding unrelated methodological details."""
    if not ref:
        return {}
    # Keep exact excerpts for human review. Check explicit caveats even if late.
    statements = re.split(r"(?<!\b[A-Z]\.)(?<!Math\.)(?<=[.!?])\s+", text)
    position = next((i for i, s in enumerate(statements) if ref.group() in s), 0)
    relevant = [
        s
        for i, s in enumerate(statements)
        if ref.group() in s
        or (
            (
                i == position - 1
                or (i == position + 1 and not domain(statements[position]))
            )
            and re.search(r"\bfor (?:all|every|each)\b", s, re.I)
        )
        or re.search(
            r"\b(?:only for|in this (?:paper|work)|we require|we assume|valid for|the result holds|this holds|our result|we (?:prove|show)|remaining cases|in full|restricted to|limited to|under the assumption|remains open|partial result)\b",
            s,
            re.I,
        )
    ]
    section = " ".join(relevant) or text
    short = normalize(section)
    # 'at most' can define adjacency rather than restrict a theorem.
    short = re.sub(
        r"distance (?:is |was )?at most [a-z]\b", "distance", short, flags=re.I
    )
    short = re.sub(r"\bnot a bounded numerical verification\b", "", short, flags=re.I)
    limit = LIMITS.search(short) or re.search(
        r"\b[a-z]\s*(?<![<>])=\s*-?\d+(?!\w|\.\d)", short
    )
    if limit:
        return dict(
            status="limited",
            reason=limit.group(),
            clause=next(
                (s[:450] for s in relevant if limit.group() in s), section[:450]
            ),
        )
    actual = domain(short)
    if re.search(
        r"\b(?:only if|remaining cases|limited to|remains open|for (?:all |every )?(?:even|odd|prime|positive)\s+[a-z]\b)",
        short,
        re.I,
    ):
        return dict(
            status="ambiguous", reason="additional hypothesis", clause=section[:450]
        )
    if not target and not actual:
        return {}
    # Permit a renamed exponent only for the same two explicitly quantified powers.
    if (
        "l>" in target
        and "r>" in actual
        and "l>" not in actual
        and re.search(r"(?:power|P_n\^r)", section)
        and "n>" in actual
    ):
        actual["l>"] = actual.pop("r>")
    for name, values in actual.items():
        if name == "k<n":
            continue
        if name not in target and name[0] + (">" if name[1] == "<" else "<") in target:
            return dict(
                status="limited",
                reason="additional endpoint " + name,
                clause=section[:450],
            )
        if name not in target or len(values) != 1 or len(target[name]) != 1:
            return dict(
                status="ambiguous",
                reason="unmatched bound " + name,
                clause=section[:450],
            )
        if (values[0] - target[name][0]) * (1 if name.endswith(">") else -1) > 0:
            return dict(
                status="limited",
                reason=f"narrower {name}= {values[0]}",
                clause=section[:450],
            )
    remainder = REVERSE.sub(" ", FORWARD.sub(" ", short))
    remainder = re.sub(
        r"(?:<=?\s*n(?:\s*-\s*1)?\b)"
        if target.get("k<n") and actual.get("k<n")
        else r"(?!)",
        " ",
        remainder,
    )
    if re.search(
        r"\b[a-z]\s*[<>]|[<>]=?\s*[a-z]\b|\bfor (?:all |every )?(?:even|odd|prime|positive)\s+[a-z]\b",
        remainder,
    ):
        return dict(
            status="ambiguous",
            reason="unresolved parameter condition",
            clause=section[:450],
        )
    if actual:
        return dict(
            status="compatible",
            reason="recognized integer bounds cover the requested range",
            bounds=actual,
        )
    return {}


# These are routing hints. Even a stated equivalence needs a direction and hypotheses.
RELATIONS = {
    "existential": r"\b(?:there exists?|for some|at least one|exists? an?)\b|∃",
    "universal": r"\b(?:for (?:all|each|every)|every|all positive)\b|∀",
    "necessary": r"\b(?:necessary condition|only if|necessity|converse)\b",
    "sufficient": r"\b(?:sufficient condition|sufficiency|provided that)\b",
    "exceptions": r"\b(?:apart from|except(?:ing)?|with finitely many exceptions|all but (?:a )?finitely many|almost all)\b",
    "family": r"\b(?:subclass|subfamily|special family|special cases?|restricted to|for (?:all )?(?:planar|bipartite|regular|cubic|sparse|triangle-free) graphs)\b",
    "equivalence": r"\b(?:equivalent (?:formulation|to)|if and only if|iff|reformulation)\b|⇔",
    "stronger": r"\b(?:stronger (?:result|theorem|statement)|as a corollary|implies|generaliz(?:es|ation))\b",
}


def relations(text):
    return [
        name for name, pattern in RELATIONS.items() if re.search(pattern, text, re.I)
    ]


def logical(target, section, comparison):
    hints = relations(section)
    if not hints:
        return comparison
    result = dict(comparison, relations=hints)
    if not comparison and not set(hints) - {"universal", "stronger"}:
        # Preserve the original limitation check for unrelated numerical restrictions.
        if LIMITS.search(section):
            result.update(status="limited", reason="restriction", clause=section[:450])
    caveats = set(hints) & {
        "necessary",
        "sufficient",
        "exceptions",
        "family",
        "existential",
    }
    if "existential" in target and "universal" not in target:
        caveats.discard("existential")
    if "equivalence" in hints or ("universal" in hints and "existential" in target):
        caveats.add("check implication")
    if caveats and result.get("status") != "limited":
        result.update(
            status="ambiguous",
            reason="Check " + ", ".join(sorted(caveats)),
            clause=section[:450],
        )
    return result


def joint_checks(hits, target):
    """Suggest complementary ranges. Different hypotheses can invalidate every join."""
    parts = []
    for i, hit in enumerate(hits, 1):
        comparison = hit.get("scope_comparison", {})
        if hit.get("scope_hint") == "other_part" or comparison.get("status") not in {
            "limited",
            "ambiguous",
        }:
            continue
        clause = normalize(comparison.get("clause", ""))
        intervals = bounds(clause)
        for var, num in re.findall(
            r"(?<!\w)([a-z])\s*=\s*(-?\d{1,15})(?!\w|\.\d)", clause
        ):
            intervals[var + ">"] = intervals[var + "<"] = [int(num)]
        parts.append((i, intervals, clause))
    checks = []
    for i, a, left in parts:
        for j, b, right in parts:
            if i == j:
                continue
            for var in sorted({key[0] for key in a if key.endswith("<")}):
                if len(a[var + "<"]) != 1 or len(b.get(var + ">", [])) != 1:
                    continue
                end, start = a[var + "<"][0], b[var + ">"][0]
                if end + 1 >= start and (var + ">" in target or var + "<" in target):
                    checks.append(
                        dict(hits=[i, j], join=f"{var} <= {end} and {var} >= {start}")
                    )
            for var in re.findall(r"\beven ([a-z])\b", left, re.I):
                if re.search(r"\bodd " + var + r"\b", right, re.I):
                    checks.append(dict(hits=[i, j], join="even and odd " + var))
    return checks[:6]
