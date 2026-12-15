"""Deterministic mathematical cues for new plans. No source metadata or learned claims."""

import json
import re
from dataclasses import dataclass

from math_harness import lab


@dataclass(frozen=True)
class Domain:
    pattern: str
    tools: tuple
    direct: str
    algebra: str
    counter: str


# More specific structures take precedence. Mixed problems keep every matching menu.
DOMAINS = {
    "linear": Domain(
        r"\b(?:matri(?:x|ces)|determinants?|eigen\w*|linear maps?|vector spaces?|rank.nullity)\b",
        ("determinant",),
        "Use invariant subspaces, checking the field and dimension.",
        "Reduce by rank or determinant, tracking singular cases.",
        "Try a singular or non-diagonalizable block and verify all hypotheses.",
    ),
    "geometry": Domain(
        r"\b(?:collinear\w*|orientation|signed (?:double )?area|euclidean|circles?|polygons?|coplanar|perpendicular|triangle abc)\b",
        ("orientation",),
        "Use a similarity invariant and separate degenerate configurations.",
        "Normalize coordinates and track orientation and zero denominators.",
        "Test reflected and nearly degenerate configurations in exact coordinates.",
    ),
    "sequence": Domain(
        r"\b(?:recurren\w*|sequences?|finite differences?|forward differences?|induction)\b|a_?\{?n\s*\+\s*1|^(?:compute |find )?differences\b",
        ("differences",),
        "Strengthen the induction hypothesis and verify all initial indices.",
        "Transform the recurrence to a generating function including boundary terms.",
        "Test the shortest admissible prefix and first recurrence transition.",
    ),
    "series": Domain(
        r"formal (?:power )?series|generating function|series reversion|compositional inverse|inverse series",
        ("series_inverse",),
        "Prove coefficient uniqueness by degree induction, checking the linear unit.",
        "Try coefficient extraction or Lagrange inversion, checking characteristic restrictions.",
        "Test low degrees where coefficients vanish or denominators lose invertibility.",
    ),
    "enumeration": Domain(
        r"unimodal|log[ -]?concav|gaussian (?:binomial|coefficient)|q[ -]?binomial|narayana|bijection|permutations?|partitions?",
        (),
        "Construct an injection between adjacent classes and check the endpoints.",
        "Seek a symmetric expansion and control first differences termwise.",
        "Check smallest asymmetric parameters and central coefficients.",
    ),
    "graph": Domain(
        r"\b(?:graphs?|trees?|cliques?|ramsey|vertices|chromatic|adjacency|bipartite)\b",
        ("graph",),
        "Use a minimal obstruction with vertex deletion and verify extension.",
        "Double count incidences or bound the adjacency spectrum, checking equality.",
        "Test disconnected, complete bipartite and extremal graphs against each constraint.",
    ),
    "logic": Domain(
        r"\b(?:sat|cnf|boolean|clauses?|satisfiability|k.colou?r(?:able|ing))\b",
        ("sat",),
        "Split on a variable and prove the cases exhaustive.",
        "Translate to constraints and prove both directions of the encoding.",
        "Seek a minimal unsatisfied core and verify by substitution.",
    ),
    "arithmetic": Domain(
        r"\b(?:primes?|primality|composite|divisib\w*|integer factori[sz]\w*|prime factors?|congru\w*|modulo|modular roots?|mod|diophantine|valuations?)\b|\\bmod|≡",
        (),
        "Use descent on a positive measure and check primitive cases.",
        "Try algebraic reduction by valuations. Check exceptional primes.",
        "Look for a local obstruction modulo prime powers and verify admissibility.",
    ),
    "polynomial": Domain(
        r"polynomial|diophantine|integer roots?",
        ("poly_factor", "smt"),
        "Use degree and root multiplicity, including the zero polynomial.",
        "Factor over the stated ring and justify cancellation.",
        "Specialize at repeated roots or a vanishing leading coefficient.",
    ),
    "inequality": Domain(
        r"\b(?:inequalit\w*|convex\w*|concave|jensen|cauchy.schwarz|am.gm)\b|[≤≥]\s*[^0-9\s]|[<>]=\s*[^0-9\s]",
        (),
        "Use convexity or smoothing after proving the domain is preserved.",
        "Normalize by homogeneity and seek a sum of squares with equality conditions.",
        "Probe boundary and equality cases, respecting strict hypotheses.",
    ),
    "analysis": Domain(
        r"\b(?:compact\w*|continu\w*|converge\w*|limits?|metric spaces?|integrals?)\b",
        (),
        "Extract a convergent subsequence after proving compactness and closure.",
        "Derive a uniform estimate before exchanging limits or integrals.",
        "Try concentrating sequences and test pointwise versus uniform bounds.",
    ),
    "probability": Domain(
        r"\b(?:probabilit\w*|random|expectation|variance|martingale\w*)\b",
        (),
        "Condition on the first event and verify the resulting partition.",
        "Expand indicator moments, justifying any independence assumptions.",
        "Compare perfectly correlated and independent variables with the same marginals.",
    ),
}


def literal(text, names):
    """Only consume an explicit recipe-shaped finite input, never evaluate prose."""
    for name in sorted(names & lab.EXACT.keys()):
        match = re.fullmatch(
            r"(?:compute |find )?"
            + name.replace("_", " ")
            + r"(?: of|:)?\s*(\[[\d,\s\[\]-]+\])[.?]?",
            text,
        )
        if match and len(match[1]) <= 2048 and match[1].count("[") <= 14:
            try:
                args = json.loads(match[1])
                lab.EXACT[name].validate(args)
            except ValueError:
                continue
            return [name, args]


def recognize(statement, tools):
    text = statement.casefold().strip()
    # Preserve case of bound variables. Treat multiplication only between factors
    # as optional, never inside an index expression.
    compact = (
        re.sub(r"\s+", "", statement).replace(")·G(", ")G(").replace(")*G(", ")G(")
    )
    excluded = re.search(r"\b(?:unrelated|exclude|excluding|ignore|instead of)\b", text)
    domains = [key for key, d in DOMAINS.items() if re.search(d.pattern, text)]
    names = {name for k in domains for name in DOMAINS[k].tools}
    probe = None
    if (
        re.search(r"digit[ -]?sum|sum of (?:the )?digits|thue.morse", text)
        and "series" in domains
    ):
        names.add("digit_inverse")
        if re.search(r"\bruns?\b|consecutive|density|frequency", text):
            names.add("digit_runs")
        # A fixed base or characteristic can make the p=7 sample irrelevant.
        fixed = re.search(
            r"\b(?:binary|ternary|decimal|thue.morse)\b|(?:base|mod(?:ulo)?|characteristic|p\s*=|f_)[\s{-]*(?!7\b)\d+",
            text,
        )
        if (
            not excluded
            and not fixed
            and re.search(
                r"compositional inverse|series reversion|inverse series", text
            )
        ):
            if re.search(r"\bruns?\b|consecutive", text):
                probe = ["digit_runs", [7, 128]]
            elif re.search(r"\bzeros?\b|vanish", text):
                probe = ["digit_inverse", [7, 96]]
    if re.search(
        r"\b(?:primes?|primality|composite|divisib\w*|integer factori[sz]\w*|prime factors?)\b",
        text,
    ):
        names.update(("composite", "pari", "sage", "wolfram"))
    if re.search(
        r"\b(?:congru\w*|modulo|modular roots?|diophantine|mod)\b|\\bmod|≡", text
    ):
        names.add("modular_roots")
    if re.search(r"gaussian (?:binomial|coefficient)|q[ -]?binomial|narayana", text):
        names.add("gaussian_ratio")
    if re.search(r"unimodal|log[ -]?concav|coefficient|narayana", text):
        names.add("unimodality")
    # Bind the three indices consistently even when the author renames them.
    ratio = re.search(
        r"G\(2([a-zA-Z]),\1\)G\(([a-zA-Z]),([a-zA-Z])\)G\(\2,\3\+\1\)/G\(\2,\1\)",
        compact,
    )
    if ratio and len(set(ratio.groups())) == 3 and "unimodal" in text and not excluded:
        names.add("q_narayana")
        probe = ["q_narayana", [[0, 8], [0, 8], [0, 8]]]
    names.intersection_update(tools)
    factors = [k for k in ("pari", "sage", "wolfram") if k in names]
    names.difference_update(factors[1:])
    if probe and probe[0] not in names:
        probe = None
    return dict(
        domains=domains, recipes=sorted(names), probe=probe or literal(text, names)
    )


def method(profile, strategy, attempt):
    domains = profile["domains"]
    if not domains or strategy == "experiment":
        return None
    key = domains[attempt % len(domains)]
    return dict(domain=key, guidance=getattr(DOMAINS[key], strategy))
