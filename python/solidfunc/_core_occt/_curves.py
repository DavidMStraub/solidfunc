"""Spatial curve pieces, each evaluated over [0, 1] and built as an OCCT edge."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace

from nanocct.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from nanocct.Geom import Geom_BSplineCurve
from nanocct.gp import gp_Ax2, gp_Circ, gp_Elips, gp_Pnt
from nanocct.NCollection import NCollection_Array1
from nanocct.TopoDS import TopoDS_Edge

from ._base import direction, pnt

Point = tuple[float, float, float]


@dataclass(frozen=True)
class Spline:
    """A clamped, nonrational B-spline on [0, 1]."""

    degree: int
    knots: tuple[float, ...]
    poles: tuple[Point, ...]

    def _span(self, t: float) -> int:
        p, n = self.degree, len(self.poles) - 1
        if t >= self.knots[n + 1]:
            return n
        return max(p, bisect_right(self.knots, t) - 1)

    def _basis(self, span: int, t: float, degree: int) -> list[float]:
        """The nonzero basis functions of ``degree`` at ``t`` (The NURBS Book, A2.2)."""
        u = self.knots
        n = [1.0] + [0.0] * degree
        left = [0.0] * (degree + 1)
        right = [0.0] * (degree + 1)
        for j in range(1, degree + 1):
            left[j] = t - u[span + 1 - j]
            right[j] = u[span + j] - t
            saved = 0.0
            for r in range(j):
                temp = n[r] / (right[r + 1] + left[j - r])
                n[r] = saved + right[r + 1] * temp
                saved = left[j - r] * temp
            n[j] = saved
        return n

    def point(self, t: float) -> Point:
        span = self._span(t)
        basis = self._basis(span, t, self.degree)
        return _combine(basis, self.poles[span - self.degree : span + 1])

    def derivative(self, t: float) -> Point:
        """The first derivative: one degree lower, on the pole differences."""
        p, u, c = self.degree, self.knots, self.poles
        span = self._span(t)
        basis = self._basis(span, t, p - 1)
        total = [0.0, 0.0, 0.0]
        for i in range(p):
            k = span - p + 1 + i
            scale = p / (u[k + p] - u[k])
            for axis in range(3):
                total[axis] += basis[i] * scale * (c[k][axis] - c[k - 1][axis])
        return (total[0], total[1], total[2])

    def with_pole(self, index: int, p: Point) -> Spline:
        poles = list(self.poles)
        poles[index] = p
        return replace(self, poles=tuple(poles))

    def curve(self) -> Geom_BSplineCurve:
        distinct = sorted(set(self.knots))
        poles = NCollection_Array1[gp_Pnt](1, len(self.poles))
        for i, p in enumerate(self.poles, 1):
            poles.SetValue(i, pnt(p))
        knots = NCollection_Array1[float](1, len(distinct))
        mults = NCollection_Array1[int](1, len(distinct))
        for i, k in enumerate(distinct, 1):
            knots.SetValue(i, k)
            mults.SetValue(i, self.knots.count(k))
        return Geom_BSplineCurve(poles, knots, mults, self.degree)

    def edge(self) -> TopoDS_Edge:
        return BRepBuilderAPI_MakeEdge(self.curve()).Edge()


def _combine(weights: Sequence[float], points: Sequence[Point]) -> Point:
    return (
        sum(w * p[0] for w, p in zip(weights, points, strict=True)),
        sum(w * p[1] for w, p in zip(weights, points, strict=True)),
        sum(w * p[2] for w, p in zip(weights, points, strict=True)),
    )


@dataclass(frozen=True)
class Line:
    a: Point
    b: Point

    def point(self, t: float) -> Point:
        a, b = self.a, self.b
        return (
            a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t,
        )

    def derivative(self, t: float) -> Point:
        a, b = self.a, self.b
        return (b[0] - a[0], b[1] - a[1], b[2] - a[2])

    def edge(self) -> TopoDS_Edge:
        return BRepBuilderAPI_MakeEdge(pnt(self.a), pnt(self.b)).Edge()


@dataclass(frozen=True)
class Conic:
    """An arc of an ellipse, or of a circle when both radii are equal.

    ``center + major cos(u) x + minor sin(u) y``, u from ``start`` through the positive
    ``sweep``; ``major`` is not below ``minor``.
    """

    center: Point
    x: Point
    y: Point
    major: float
    minor: float
    start: float
    sweep: float

    def _at(self, along_x: float, along_y: float, origin: Point) -> Point:
        return (
            origin[0] + along_x * self.x[0] + along_y * self.y[0],
            origin[1] + along_x * self.x[1] + along_y * self.y[1],
            origin[2] + along_x * self.x[2] + along_y * self.y[2],
        )

    def point(self, t: float) -> Point:
        # A whole turn ends exactly where it starts.
        u = self.start + (0.0 if t == 1 and self.sweep == math.tau else self.sweep * t)
        return self._at(self.major * math.cos(u), self.minor * math.sin(u), self.center)

    def derivative(self, t: float) -> Point:
        u = self.start + self.sweep * t
        return self._at(
            -self.sweep * self.major * math.sin(u),
            self.sweep * self.minor * math.cos(u),
            (0.0, 0.0, 0.0),
        )

    def edge(self) -> TopoDS_Edge:
        x, y = self.x, self.y
        normal = (
            x[1] * y[2] - x[2] * y[1],
            x[2] * y[0] - x[0] * y[2],
            x[0] * y[1] - x[1] * y[0],
        )
        axes = gp_Ax2(pnt(self.center), direction(normal), direction(x))
        end = self.start + self.sweep
        if self.major == self.minor:
            circle = gp_Circ(axes, self.major)
            return BRepBuilderAPI_MakeEdge(circle, self.start, end).Edge()
        ellipse = gp_Elips(axes, self.major, self.minor)
        return BRepBuilderAPI_MakeEdge(ellipse, self.start, end).Edge()


Piece = Line | Spline | Conic
