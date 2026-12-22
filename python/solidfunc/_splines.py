"""Interpolating B-splines, solved here so every kernel gets the same curve.

Points are 2D or 3D; the poles have the dimension of the points.
"""

from collections.abc import Sequence
from itertools import accumulate
from math import dist
from typing import NamedTuple, TypeAlias

Vector: TypeAlias = tuple[float, ...]


class BSpline(NamedTuple):
    """A clamped B-spline on [0, 1]: its degree, knots, and control points."""

    degree: int
    knots: list[float]
    poles: list[Vector]


def _parameters(points: Sequence[Vector]) -> list[float]:
    """Each point's share of the polygon's length (chord-length parameters)."""
    lengths = [dist(a, b) for a, b in zip(points, points[1:], strict=False)]
    total = sum(lengths)
    params = [0.0, *(length / total for length in accumulate(lengths))]
    params[-1] = 1.0
    return params


def _basis(knots: Sequence[float], degree: int, count: int, t: float) -> list[float]:
    """The values at ``t`` of all ``count`` basis functions (Cox-de Boor)."""
    span = degree
    while span < count - 1 and t >= knots[span + 1]:
        span += 1
    values = [0.0] * (count + 1)
    values[span] = 1.0
    for p in range(1, degree + 1):
        for i in range(span - p, span + 1):
            left = right = 0.0
            if values[i]:
                left = values[i] * (t - knots[i]) / (knots[i + p] - knots[i])
            if values[i + 1]:
                width = knots[i + p + 1] - knots[i + 1]
                right = values[i + 1] * (knots[i + p + 1] - t) / width
            values[i] = left + right
    return values[:count]


def _solve(matrix: list[list[float]], right: list[Vector]) -> list[Vector]:
    """Solve a small, mostly banded linear system by elimination with pivoting."""
    n, dim = len(matrix), len(right[0])
    rows = [[*row, *values] for row, values in zip(matrix, right, strict=True)]
    for k in range(n):
        pivot = max(range(k, n), key=lambda i: abs(rows[i][k]))
        rows[k], rows[pivot] = rows[pivot], rows[k]
        if rows[k][k] == 0:
            raise ValueError("spline points are too close together to interpolate")
        for i in range(k + 1, n):
            if rows[i][k]:
                factor = rows[i][k] / rows[k][k]
                for j in range(k, n + dim):
                    rows[i][j] -= factor * rows[k][j]
    solution: list[Vector] = [()] * n
    for k in reversed(range(n)):
        values = rows[k][n:]
        for j in range(k + 1, n):
            values = [
                v - rows[k][j] * s for v, s in zip(values, solution[j], strict=True)
            ]
        solution[k] = tuple(v / rows[k][k] for v in values)
    return solution


def through(points: Sequence[Vector]) -> BSpline:
    """The open cubic through ``points``, or the parabola through three.

    Interpolation with averaged knots (The NURBS Book, 9.2.1).
    """
    params = _parameters(points)
    count = len(points)
    degree = min(3, count - 1)
    inner = [sum(params[j : j + degree]) / degree for j in range(1, count - degree)]
    knots = [0.0] * (degree + 1) + inner + [1.0] * (degree + 1)
    poles = _solve([_basis(knots, degree, count, t) for t in params], list(points))
    poles[0], poles[-1] = points[0], points[-1]
    return BSpline(degree, knots, poles)


def closed_through(points: Sequence[Vector]) -> BSpline:
    """The closed cubic through ``points`` and back to the first.

    Its tangent and curvature are continuous everywhere, the closing point included:
    a knot at every point, and equal first and second derivatives at both ends.
    """
    ring = [*points, points[0]]
    params = _parameters(ring)
    knots = [0.0] * 3 + params + [1.0] * 3
    count = len(ring) + 2
    matrix = [_basis(knots, 3, count, t) for t in params]
    # The end derivatives in the control points, with h and g the two spans at each end.
    first, second = [0.0] * count, [0.0] * count
    h0, h1 = knots[4], knots[5]
    g0, g1 = 1 - knots[-5], 1 - knots[-6]
    first[0] -= 1 / h0
    first[1] += 1 / h0
    first[-1] -= 1 / g0
    first[-2] += 1 / g0
    for i, value in enumerate((1 / h0, -1 / h0 - 1 / h1, 1 / h1)):
        second[i] += value / h0
    for i, value in enumerate((1 / g0, -1 / g0 - 1 / g1, 1 / g1), 1):
        second[-i] -= value / g0
    zero = (0.0,) * len(points[0])
    poles = _solve([*matrix, first, second], [*ring, zero, zero])
    poles[0] = poles[-1] = points[0]
    return BSpline(3, knots, poles)
