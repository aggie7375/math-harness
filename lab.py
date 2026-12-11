"""Allowlisted math recipes. Inputs are bounded integers and arrays, never source code."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if __name__ != "__main__":
    from runtime import encode, process

RECIPES = {
    "poly_factor": "[constant,linear,...] -> integer polynomial factorization (SymPy)",
    "composite": "[[constant,linear,...],first,last] -> first composite value with divisor or no witness in interval",
    "graph": "[n,[[u,v],...]] -> clique number, triangle count, connectivity (NetworkX), vertices 0..n-1",
    "sat": "[[1,-2],...] -> CNF satisfiability, signed nonzero literals (PySAT)",
    "smt": "[[coeff,...],lo,hi,target] -> solve univariate polynomial(x)=target over bounded integers (Z3)",
    "pari": "integer -> prime factors (PARI/GP)",
    "sage": "integer -> prime factors (Sage)",
    "wolfram": "integer -> prime factors (Wolfram Engine)",
}


def available():
    libs = {
        "poly_factor": "sympy",
        "graph": "networkx",
        "sat": "pysat.solvers",
        "smt": "z3",
    }
    tools = {"sage": "sage", "pari": "gp", "wolfram": "wolframscript"}
    result = {"composite": RECIPES["composite"]}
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


def calculate(name, args):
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
