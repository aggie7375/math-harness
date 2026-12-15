"""Allowlisted math recipes. Inputs are bounded integers and arrays, never source code."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from itertools import product
from math import comb
from pathlib import Path

if __name__ != "__main__":
    from math_harness.runtime import encode, process

RECIPES = {
    "digit_runs": "[prime 2..97, degree 1..256] digit sum inverse, longest zero and constant nonzero runs and sharp-bound witness for p>3",
    "digit_inverse": "[prime 5..97, degree 1..256] invert base-p digit sum series over F_p, test zeros at residues (p+1)/2..p-2",
    "series_inverse": "[prime 2..97,[0,unit,...]] compositional inverse mod p through last supplied degree (1..256)",
    "q_narayana": "[[m0,m1],[a0,a1],[b0,b1]] inclusive 0..30, <=1500 triples, m+a+b<=40. Check G(2m,m)G(n,a)G(n,b)/G(n,m) for n=m+a+b, G Gaussian. Exact symmetry and unimodality.",
    "gaussian_ratio": "[[[n,k],...],[[n,k],...]] numerator and denominator of Gaussian products, n<=60, <=8 factors each, total degree<=1600. Exact division, symmetry and first differences.",
    "unimodality": "[coefficients in ascending degree] exact adjacent comparisons, up to 2048 integers",
    "poly_factor": "[constant,linear,...] -> integer polynomial factorization (SymPy)",
    "composite": "[[constant,linear,...],first,last] -> first composite value with divisor or no witness in interval",
    "graph": "[n,[[u,v],...]] -> clique number, triangle count, connectivity (NetworkX), vertices 0..n-1",
    "sat": "[[1,-2],...] -> CNF satisfiability, signed nonzero literals (PySAT)",
    "smt": "[[coeff,...],lo,hi,target] -> solve univariate polynomial(x)=target over bounded integers (Z3)",
    "pari": "integer -> prime factors (PARI/GP)",
    "sage": "integer -> prime factors (Sage)",
    "wolfram": "integer -> prime factors (Wolfram Engine)",
}


# Descriptions and callables are registered together in both the parent and
# the isolated interpreter. No extension code is loaded from a job.
EXACT = {}


def recipe(name, description, validate):
    def register(fn):
        if name in RECIPES:
            raise ValueError("Duplicate recipe")
        RECIPES[name] = description

        def checked(args):
            validate(args)
            return fn(args)

        EXACT[name] = checked
        checked.validate = validate
        return checked

    return register


def square(rows):
    if (
        type(rows) is not list
        or not 1 <= len(rows) <= 12
        or any(type(row) is not list or len(row) != len(rows) for row in rows)
    ):
        raise ValueError("Expected square matrix of order 1..12")
    for row in rows:
        for x in row:
            number(x)


@recipe("determinant", "Square integer matrix, order 1..12. Exact determinant.", square)
def determinant(rows):
    a = [row[:] for row in rows]
    # Fraction-free elimination (Bareiss), including row swaps.
    sign = previous = 1
    for k in range(len(a) - 1):
        pivot = next((i for i in range(k, len(a)) if a[i][k]), None)
        if pivot is None:
            return 0
        if pivot != k:
            a[k], a[pivot] = a[pivot], a[k]
            sign = -sign
        for i in range(k + 1, len(a)):
            for j in range(k + 1, len(a)):
                a[i][j] = (a[k][k] * a[i][j] - a[i][k] * a[k][j]) // previous
        previous = a[k][k]
    return sign * a[-1][-1]


def triangle(points):
    if (
        type(points) is not list
        or len(points) != 3
        or any(type(p) is not list or len(p) != 2 for p in points)
    ):
        raise ValueError("Expected three points")
    for p in points:
        for x in p:
            number(x)


@recipe(
    "orientation",
    "Three integer plane points [[x,y],...]. Signed double area, zero iff collinear.",
    triangle,
)
def orientation(points):
    return determinant([p + [1] for p in points])


def sequence(terms):
    if type(terms) is not list or not 1 <= len(terms) <= 64:
        raise ValueError("Expected 1..64 terms")
    for x in terms:
        number(x)


@recipe(
    "differences",
    "1..64 integer terms. Initial forward differences of all orders, finite data only.",
    sequence,
)
def differences(terms):
    row = terms
    result = []
    while row:
        result.append(row[0])
        row = [b - a for a, b in zip(row, row[1:])]
    return result


def congruence(args):
    if type(args) is not list or len(args) != 2:
        raise ValueError("Expected polynomial and modulus")
    coeffs(args[0])
    number(args[1], 2, 256)


@recipe(
    "modular_roots",
    "[[constant,linear,...],modulus] up to 18 terms, modulus 2..256. All roots modulo m.",
    congruence,
)
def modular_roots(args):
    cs, m = args
    roots = []
    for x in range(m):
        y = 0
        for c in reversed(cs):
            y = (y * x + c) % m
        if not y:
            roots.append(x)
    return roots


def available():
    libs = {
        "poly_factor": "sympy",
        "graph": "networkx",
        "sat": "pysat.solvers",
        "smt": "z3",
    }
    tools = {"sage": "sage", "pari": "gp", "wolfram": "wolframscript"}
    result = {
        k: RECIPES[k]
        for k in (
            *EXACT,
            "digit_runs",
            "digit_inverse",
            "series_inverse",
            "composite",
            "q_narayana",
            "gaussian_ratio",
            "unimodality",
        )
    }
    for key, name in libs.items():
        try:
            if importlib.util.find_spec(name):
                result[key] = RECIPES[key]
        except ImportError:
            pass
    for key, name in tools.items():
        if shutil.which(name):
            result[key] = RECIPES[key]
    return result


def number(x, lo=-1000000, hi=1000000):
    if type(x) is not int or not lo <= x <= hi:
        raise ValueError("integer out of bounds")
    return x


def coeffs(xs):
    if type(xs) is not list or not 1 <= len(xs) <= 18:
        raise ValueError("expected 1 to 18 coefficients")
    return [number(x) for x in xs]


@lru_cache(1500)
def gaussian(n, k):
    if k == 0 or k == n:
        return (1,)
    if k > n - k:
        return gaussian(n, n - k)
    left, right = gaussian(n - 1, k), gaussian(n - 1, k - 1)
    out = list(left) + [0] * k
    for j, c in enumerate(right, n - k):
        out[j] += c
    return tuple(out)


def multiply(a, b):
    out = [0] * (len(a) + len(b) - 1)
    for i, c in enumerate(a):
        for j, d in enumerate(b):
            out[i + j] += c * d
    return out


def exact_division(numerator, denominator):
    if not denominator or denominator[0] != 1:
        raise ValueError("expected unit constant term")
    out = []
    for i in range(len(numerator) - len(denominator) + 1):
        c = numerator[i]
        out.append(c)
        for j, d in enumerate(denominator):
            numerator[i + j] -= c * d
    if any(numerator):
        raise ValueError("nonzero remainder")
    return out


def shape(p):
    # A fall followed by a strict rise is a complete, reproducible witness.
    fall = None
    for j in range(1, len(p)):
        if p[j] < p[j - 1] and fall is None:
            fall = j
        if fall is not None and p[j] > p[j - 1]:
            return dict(
                unimodal=False,
                fall=[fall, p[fall - 1], p[fall]],
                rise=[j, p[j - 1], p[j]],
            )
    return dict(unimodal=True)


def quotient(top, bottom):
    degree = 0
    products = []
    values = []
    for factors in (top, bottom):
        if not isinstance(factors, list) or len(factors) > 8:
            raise ValueError("expected up to eight factors")
        p = [1]
        value = 1
        for n, k in factors:
            number(n, 0, 60)
            number(k, 0, n)
            degree += k * (n - k)
            if degree > 1600:
                raise ValueError("degree limit")
            p = multiply(p, gaussian(n, k))
            value *= comb(n, k)
        products.append(p)
        values.append(value)
    coefficients = exact_division(*products)
    if not coefficients or sum(coefficients) * values[1] != values[0]:
        raise ValueError("q=1 mismatch")
    return dict(
        degree=len(coefficients) - 1,
        symmetric=coefficients == coefficients[::-1],
        minimum=min(coefficients),
        value_at_one=sum(coefficients),
        **shape(coefficients),
    )


def narayana(args):
    if type(args) is not list or len(args) != 3:
        raise ValueError("expected m,a,b ranges")
    count = 1
    ranges = []
    for lo, hi in args:
        number(lo, 0, 30)
        number(hi, lo, 30)
        ranges.append(range(lo, hi + 1))
        count *= hi - lo + 1
    if count > 1500 or sum(r.stop - 1 for r in ranges) > 40:
        raise ValueError("range limit")
    checked = 0
    for m, a, b in product(*ranges):
        n = m + a + b
        result = quotient([[2 * m, m], [n, a], [n, b]], [[n, m]])
        if (
            result["degree"] != m * m + 2 * a * b
            or not result["symmetric"]
            or result["minimum"] < 0
        ):
            raise ValueError("unexpected degree, symmetry or sign")
        checked += 1
        if not result["unimodal"]:
            return dict(
                checked=checked, witness=dict(m=m, a=a, b=b, n=n, k=a, **result)
            )
    return dict(checked=checked, witness=None, scope="finite box only")


def inverse(p, series):
    # Solve C(T)=X by triangular elimination, using truncated powers of T.
    if type(series) is not list or not 2 <= len(series) <= 257:
        raise ValueError("supply coefficients through degree 1..256")
    t = [number(x) % p for x in series]
    if t[0] or not t[1]:
        raise ValueError("need zero constant and invertible linear coefficient")
    size = len(t)
    residual = [0, 1] + [0] * (size - 2)
    result = [0] * size
    power = t
    for k in range(1, size):
        c = result[k] = residual[k] * pow(power[k], -1, p) % p
        following = [0] * size
        for i in range(k, size):
            a = power[i] % p
            residual[i] = (residual[i] - c * a) % p
            for j in range(1, size - i):
                following[i + j] += a * t[j]
        power = following
    if any(residual):
        raise ArithmeticError("composition failed")
    return result


def finite_inverse(name, args):
    p, value = args
    p = number(p, 5 if name == "digit_inverse" else 2, 97)
    if any(p % i == 0 for i in range(2, p)):
        raise ValueError("expected prime")
    if name == "series_inverse":
        return dict(p=p, coefficients=inverse(p, value), finite_only=True)
    degree = number(value, 1, 256)
    t = [0]
    for i in range(1, degree + 1):
        t.append((t[i // p] + i % p) % p)
    c = inverse(p, t)
    if name == "digit_runs":
        from itertools import groupby

        longest = [0, 0]
        start = 0
        witness = None
        for value, group in groupby(c):
            length = sum(1 for _ in group)
            kind = int(value != 0)
            longest[kind] = max(longest[kind], length)
            if p > 3 and value and length > (p + 3) // 2 and witness is None:
                witness = dict(start=start, value=value, length=length)
            start += length
        return dict(
            p=p,
            degree=degree,
            finite_only=True,
            zeros=c.count(0),
            longest_zero=longest[0],
            longest_constant_nonzero=longest[1],
            bound=(p + 3) // 2 if p > 3 else None,
            first_violation=witness,
        )
    indices = [j for j in range(degree + 1) if (p + 1) // 2 <= j % p <= p - 2]
    witness = next(
        (dict(n=j // p, i=j % p, coefficient=c[j]) for j in indices if c[j]), None
    )
    return dict(
        p=p,
        degree=degree,
        finite_only=True,
        checked=len(indices),
        first_violation=witness,
        neighbors=[[i, c[i]] for i in [(p - 1) // 2, p - 1] if i <= degree],
    )


def calculate(name, args):
    if name in EXACT:
        return EXACT[name](args)
    if name in ("digit_inverse", "series_inverse", "digit_runs"):
        return finite_inverse(name, args)
    if name == "unimodality":
        if type(args) is not list or not 1 <= len(args) <= 2048:
            raise ValueError("expected a nonempty coefficient list")
        return shape([number(c, -(10**80), 10**80) for c in args])
    if name == "q_narayana":
        return narayana(args)
    if name == "gaussian_ratio":
        return quotient(*args)
    if name == "poly_factor":
        import sympy

        x = sympy.Symbol("x")
        return str(sympy.factor(sum(c * x**i for i, c in enumerate(coeffs(args)))))
    if name in ("composite", "smt"):
        cs = coeffs(args[0])
        lo, hi = number(args[1], -50000, 50000), number(args[2], -50000, 50000)
        if hi < lo or hi - lo > 10000:
            raise ValueError("bad interval")

        def value(x):
            return sum(c * x**i for i, c in enumerate(cs))

        if name == "composite":
            import math

            for x in range(lo, hi + 1):
                y = number(value(x), -(10**10), 10**10)
                if y > 3:
                    for d in range(2, math.isqrt(y) + 1):
                        if y % d == 0:
                            return dict(x=x, value=y, divisor=d)
            return "No composite in tested interval"
        import z3

        x = z3.Int("x")
        q = z3.Solver()
        q.set(timeout=3000)
        q.add(x >= lo, x <= hi, value(x) == number(args[3]))
        state = q.check()
        return str(q.model()) if state == z3.sat else str(state)
    if name == "graph":
        import networkx as nx

        n = number(args[0], 1, 42)
        graph = nx.Graph()
        graph.add_nodes_from(range(n))
        for a, b in args[1]:
            if a == b:
                raise ValueError("simple graphs only")
            graph.add_edge(number(a, 0, n - 1), number(b, 0, n - 1))
        return dict(
            clique=max(map(len, nx.find_cliques(graph))),
            triangles=sum(nx.triangles(graph).values()) // 3,
            connected=nx.is_connected(graph),
        )
    if name == "sat":
        from pysat.solvers import Solver

        cnf = [[number(lit, -256, 256) for lit in clause] for clause in args]
        if any(0 in c for c in cnf):
            raise ValueError("zero literal")
        with Solver(bootstrap_with=cnf) as solver:
            return solver.get_model() if solver.solve() else "unsat"
    n = number(args, 2, 10**16)
    # Only a validated positive integer can appear in these fixed command templates.
    if name == "pari":
        cmd, stdin = ["gp", "-q", "-f"], f"print(factor({n}))\n"
    elif name == "sage":
        cmd, stdin = ["sage", "-c", f"print(factor({n}))"], ""
    elif name == "wolfram":
        cmd, stdin = ["wolframscript", "-code", f"FactorInteger[{n}]"], ""
    else:
        raise ValueError("unknown recipe")
    return subprocess.check_output(cmd, input=stdin, text=True).strip()


def experiment(name, args, timeout=12):
    if name not in RECIPES or len(encode(args)) > 8192:
        raise ValueError("invalid experiment")
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": tmp,
            "TMPDIR": tmp,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        }
        rc, out, err = process(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), name],
            tmp,
            timeout,
            encode(args),
            env,
        )
        if rc:
            raise ValueError(err[-400:])
        return json.loads(out)


if __name__ == "__main__":
    # Isolated mode suppresses local imports. The parent invokes this file via a trusted launcher.
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (9, 10))
    resource.setrlimit(resource.RLIMIT_FSIZE, (8000000, 8000000))
    print(json.dumps(calculate(sys.argv[1], json.load(sys.stdin))))
