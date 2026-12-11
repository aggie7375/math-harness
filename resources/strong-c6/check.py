"""Exact finite checks of selected steps in proof.md. No asymptotic claim is tested here."""

from collections import Counter
from itertools import product
from math import comb


def dimension_checks():
    # Coefficients in x = k - 32. Positivity suffices on the entire half-line.
    def shifted(poly):
        return [sum(c * comb(i, j) * 32 ** (i - j) for i, c in enumerate(poly) if i >= j)
                for j in range(len(poly))]

    # Multiply the slope-count identity by k and expand in the original k.
    lhs = Counter()
    for i, c in enumerate([1, -2, 1]):  # (k-1)^2 m
        lhs[i + 6] += c
    for i, c in enumerate([0, 1, 0, 0, -1, 2]):  # k^2 u
        lhs[i + 2] += c
    assert dict(+lhs) == {8: 1, 3: 1} and not -lhs  # k^2 r
    # m/(16k) - k s0 - 2, multiplied by 16.
    assert min(shifted([-32, 0, -64, -64, 0, 1])) > 0
    # m/4 - (k + u) - k s0 - 2, multiplied by 4. This also controls ranks j > 1.
    assert min(shifted([-8, -8, -16, -16, 4, -8, 1])) > 0


def row_compatibility():
    # F_2^2 encoded as two bits. XOR is vector addition.
    vectors = range(4)
    maps = list(product(range(2), repeat=4))
    pairs = list(product(vectors, repeat=2))
    linear = [[(v & mask).bit_count() % 2 for v in vectors] for mask in vectors]
    count = 0
    for omitted in [None, *pairs]:
        for first, second in product(maps, repeat=2):
            images = {}
            for x, y in pairs:
                if (x, y) == omitted:
                    continue
                output = first[x] ^ second[y]
                if images.setdefault(x ^ y, output) != output:
                    break
            else:
                assert any(all(first[x] ^ first[0] == second[x] ^ second[0] == a[x]
                               for x in vectors) for a in linear)
                count += 1
    assert count == 17 * 16


def exposing_directions():
    # Two parameters from {0,1,2,3}, two tail rows, one auxiliary column.
    # Enumerate all first-row pairs. The identity block on the tails is injective.
    p = 101

    def block(x, length, carries):
        carry = [0, *carries, 0]
        digits = tuple(((x >> j) & 1) + 2 * carry[j + 1] - carry[j] for j in range(length))
        assert sum(d * 2 ** j for j, d in enumerate(digits)) == x
        return digits

    def row(x):
        return block(x, 2, [int(x == 2)]) + block(x * x, 4, [1, x % 2, 0])

    def image(test, param):
        first, second = map(row, param)
        return tuple((a * u + b * v) % p for a, b in [test, (1, 1)]
                     for u, v in zip(first, second))

    params = list(product(range(4), repeat=2))
    for z in params:
        assert [y for y in params if image(z, y) == image(z, z)] == [z]
    # Negative control. Deleting the energy columns creates a real collision.
    x, y = image((1, 1), (1, 1)), image((1, 1), (0, 2))
    assert x != y and x[:2] + x[6:8] == y[:2] + y[6:8]


def character_sums():
    # Two rows, two input columns and one output column over F_2.
    # Each right index is omitted or assigned one of four labels.
    vectors = range(4)
    matrices = list(product(vectors, repeat=2))

    def sign(a, b):
        return (-1) ** (a & b).bit_count()

    def apply(x, s):
        return sum(((v & s).bit_count() % 2) << j for j, v in enumerate(x))

    for labels in product(range(-1, 4), repeat=4):
        active = [s for s in vectors if labels[s] >= 0]
        for h in [1, 2, 3]:
            sums = [sum(sign(h, apply(x, s) ^ labels[s]) for s in active) for x in matrices]
            # For h nonzero the four outer products h s^T are distinct.
            assert sum(t * t for t in sums) == len(matrices) * len(active)


if __name__ == "__main__":
    dimension_checks()
    row_compatibility()
    exposing_directions()
    character_sums()
    print("Dimension identities, row compatibility, separating directions and character sums passed.")
