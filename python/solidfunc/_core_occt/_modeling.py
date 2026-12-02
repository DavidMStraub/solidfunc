"""Spatial paths, and solids from revolving, lofting, and sweeping sections."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import final

import numpy as np
from nanocct.BRepAlgoAPI import BRepAlgoAPI_Cut
from nanocct.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_TransitionMode,
)
from nanocct.BRepOffsetAPI import (
    BRepOffsetAPI_MakePipeShell,
    BRepOffsetAPI_ThruSections,
)
from nanocct.BRepPrimAPI import BRepPrimAPI_MakeRevol
from nanocct.Geom import Geom_BSplineCurve
from nanocct.gp import gp_Ax1, gp_Pnt
from nanocct.NCollection import NCollection_Array1
from nanocct.TopoDS import TopoDS_Edge, TopoDS_Shape, TopoDS_Wire

from ._base import (
    JOIN_TOLERANCE,
    KernelError,
    Shape,
    boolean,
    direction,
    kernel_call,
    pnt,
    repr_count,
)
from ._planar import PlaneTuple, Profile, placement

Point = tuple[float, float, float]


@dataclass(frozen=True)
class _Spline:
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

    def with_pole(self, index: int, p: Point) -> _Spline:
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


def _combine(weights: Sequence[float], points: Sequence[Point]) -> Point:
    return (
        sum(w * p[0] for w, p in zip(weights, points, strict=True)),
        sum(w * p[1] for w, p in zip(weights, points, strict=True)),
        sum(w * p[2] for w, p in zip(weights, points, strict=True)),
    )


def _interpolate(points: Sequence[Point], degree: int) -> _Spline:
    """The clamped B-spline of ``degree`` through ``points``, each at its share of the
    polygon's length (chord-length parameters), with averaged knots: global
    interpolation as in The NURBS Book, §9.2.1, as SolidCore fits it."""
    data = np.asarray(points, dtype=float)
    chords = np.linalg.norm(np.diff(data, axis=0), axis=1)
    params = np.concatenate(([0.0], np.cumsum(chords))) / chords.sum()
    n, p = len(points) - 1, degree
    interior = [float(params[j : j + p].mean()) for j in range(1, n - p + 1)]
    knots = (0.0,) * (p + 1) + tuple(interior) + (1.0,) * (p + 1)
    shape = _Spline(p, knots, tuple((0.0, 0.0, 0.0) for _ in points))
    matrix = np.zeros((n + 1, n + 1))
    for row, t in enumerate(params):
        span = shape._span(float(t))
        matrix[row, span - p : span + 1] = shape._basis(span, float(t), p)
    try:
        poles = np.linalg.solve(matrix, data)
    except np.linalg.LinAlgError as error:
        raise KernelError(f"spline: {error}") from error
    return replace(
        shape, poles=tuple((float(x), float(y), float(z)) for x, y, z in poles)
    )


@dataclass(frozen=True)
class _Line:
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


_Piece = _Line | _Spline


def _start(piece: _Piece) -> Point:
    return piece.point(0.0)


def _end(piece: _Piece) -> Point:
    return piece.point(1.0)


def _snapped(piece: _Piece, p: Point, *, at_end: bool) -> _Piece:
    if isinstance(piece, _Line):
        return _Line(piece.a, p) if at_end else _Line(p, piece.b)
    return piece.with_pole(len(piece.poles) - 1 if at_end else 0, p)


def _edge(piece: _Piece) -> TopoDS_Edge:
    if isinstance(piece, _Line):
        return BRepBuilderAPI_MakeEdge(pnt(piece.a), pnt(piece.b)).Edge()
    return BRepBuilderAPI_MakeEdge(piece.curve()).Edge()


@final
class Path3D:
    """A connected spatial path. Construct it with polyline3d, spline3d, or path3d."""

    __slots__ = ("_is_closed", "pieces")

    def __init__(self, pieces: tuple[_Piece, ...]) -> None:
        if not pieces:
            raise ValueError("path needs at least one curve")
        self.pieces = pieces
        self._is_closed = (
            math.dist(_start(pieces[0]), _end(pieces[-1])) <= JOIN_TOLERANCE
        )

    @property
    def is_closed(self) -> bool:
        return self._is_closed

    def __repr__(self) -> str:
        state = "closed" if self._is_closed else "open"
        return f"<Path3D {state}, {repr_count(len(self.pieces), 'curve')}>"

    def _locate(self, fraction: float) -> tuple[_Piece, float]:
        if not 0 <= fraction <= 1:
            raise ValueError("path parameter must be between 0 and 1")
        scaled = fraction * len(self.pieces)
        index = min(math.floor(scaled), len(self.pieces) - 1)
        return self.pieces[index], scaled - index

    def point_at(self, parameter: float) -> Point:
        piece, t = self._locate(parameter)
        return piece.point(t)

    def tangent_at(self, parameter: float) -> Point:
        piece, t = self._locate(parameter)
        d = piece.derivative(t)
        length = math.hypot(*d)
        if length == 0:
            raise KernelError("path tangent is undefined")
        return (d[0] / length, d[1] / length, d[2] / length)

    def samples(self, per_span: int) -> list[Point]:
        """Points along the path with its end: one per line, ``per_span`` per knot
        span of a spline."""
        points: list[Point] = []
        for piece in self.pieces:
            if isinstance(piece, _Line):
                count = 1
            else:
                spans = sum(
                    1
                    for a, b in zip(piece.knots, piece.knots[1:], strict=False)
                    if b > a
                )
                count = per_span * spans
            points.extend(piece.point(k / count) for k in range(count))
        points.append(_end(self.pieces[-1]))
        return points

    def wire(self) -> TopoDS_Wire:
        make = BRepBuilderAPI_MakeWire()
        for piece in self.pieces:
            make.Add(_edge(piece))
        return make.Wire()


Path3D.__module__ = "solidfunc"


def _polyline3d(points: list[Point]) -> Path3D:
    if len(points) < 2 or not all(math.isfinite(c) for p in points for c in p):
        raise ValueError("polyline3d needs at least two finite points")
    points = [(p[0], p[1], p[2]) for p in points]
    if any(a == b for a, b in zip(points, points[1:], strict=False)):
        raise ValueError("polyline3d has consecutive duplicate points")
    return Path3D(tuple(_Line(a, b) for a, b in zip(points, points[1:], strict=False)))


def _path3d(paths: list[Path3D]) -> Path3D:
    pieces: list[_Piece] = []
    end: Point | None = None
    for index, path in enumerate(paths):
        start = _start(path.pieces[0])
        first = len(pieces)
        pieces.extend(path.pieces)
        if end is not None:
            gap = math.dist(start, end)
            if gap > JOIN_TOLERANCE:
                raise ValueError(
                    f"path3d: piece {index} starts {gap:.3e} mm "
                    f"from the end of piece {index - 1}"
                )
            pieces[first] = _snapped(pieces[first], end, at_end=False)
        end = _end(pieces[-1])
    if not pieces:
        raise ValueError("path3d needs at least one path")
    if Path3D(tuple(pieces)).is_closed:
        pieces[-1] = _snapped(pieces[-1], _start(pieces[0]), at_end=True)
    return Path3D(tuple(pieces))


def _spline(points: list[Point], degree: int) -> Path3D:
    if (
        len(points) < 2
        or not 1 <= degree <= 3
        or degree >= len(points)
        or not all(math.isfinite(c) for p in points for c in p)
    ):
        raise ValueError(
            "spline3d needs a degree from 1 to 3 and more points than its degree"
        )
    points = [(p[0], p[1], p[2]) for p in points]
    if any(a == b for a, b in zip(points, points[1:], strict=False)):
        raise ValueError("spline3d has consecutive duplicate points")
    return Path3D((_interpolate(points, degree),))


def _revolve(
    profile: Profile, plane: PlaneTuple, origin: Point, axis: Point, angle: float
) -> Shape:
    place = placement(plane)
    return Shape(
        kernel_call(
            "revolve",
            lambda: BRepPrimAPI_MakeRevol(
                profile.face(place), gp_Ax1(pnt(origin), direction(axis)), angle
            ).Shape(),
        )
    )


def _check_degree(count: int, degree: int) -> None:
    if count < 2 or not 1 <= degree <= 3 or degree >= count:
        raise ValueError("loft needs more sections than its degree (1 to 3)")


def _lofted(wires: list[TopoDS_Wire], degree: int, *, match: bool) -> Shape:
    def build() -> TopoDS_Shape:
        loft = BRepOffsetAPI_ThruSections(True, degree == 1, 1e-6)
        loft.CheckCompatibility(match)
        for wire in wires:
            loft.AddWire(wire)
        loft.Build()
        if not loft.IsDone():
            raise KernelError("loft: OCCT could not loft through the sections")
        return loft.Shape()

    return Shape(kernel_call("loft", build))


def _loft(sections: list[tuple[Profile, PlaneTuple]], degree: int) -> Shape:
    _check_degree(len(sections), degree)
    wires = []
    for profile, plane in sections:
        if profile.holes:
            raise ValueError("loft sections must not have holes")
        wires.append(profile.wires(placement(plane))[0])
    return _lofted(wires, degree, match=True)


def _self_crossing(points: Sequence[Point], normal: Sequence[float]) -> Point | None:
    """Where a closed section crosses itself, from a dense polygon of it projected onto
    its best-fit plane. Segments that share an end are not compared."""
    n = len(points)
    axis = max(range(3), key=lambda i: abs(normal[i]))
    keep = [(1, 2), (2, 0), (0, 1)][axis]
    flat = [(p[keep[0]], p[keep[1]]) for p in points]
    for i in range(n):
        p, p2 = flat[i], flat[(i + 1) % n]
        r = (p2[0] - p[0], p2[1] - p[1])
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            q, q2 = flat[j], flat[(j + 1) % n]
            s = (q2[0] - q[0], q2[1] - q[1])
            d = r[0] * s[1] - r[1] * s[0]
            if d == 0:
                continue
            qp = (q[0] - p[0], q[1] - p[1])
            t = (qp[0] * s[1] - qp[1] * s[0]) / d
            w = (qp[0] * r[1] - qp[1] * r[0]) / d
            if 0 < t < 1 and 0 < w < 1:
                a, b = points[i], points[(i + 1) % n]
                return (
                    a[0] + (b[0] - a[0]) * t,
                    a[1] + (b[1] - a[1]) * t,
                    a[2] + (b[2] - a[2]) * t,
                )
    return None


def _check_section(index: int, path: Path3D) -> None:
    points = path.samples(32)[:-1]
    n = len(points)
    normal = [0.0, 0.0, 0.0]
    for i in range(n):
        p, q = points[i], points[(i + 1) % n]
        normal[0] += (p[1] - q[1]) * (p[2] + q[2])
        normal[1] += (p[2] - q[2]) * (p[0] + q[0])
        normal[2] += (p[0] - q[0]) * (p[1] + q[1])
    if math.hypot(*normal) == 0:
        raise ValueError(f"loft: section {index} encloses no area")
    crossing = _self_crossing(points, normal)
    if crossing is not None:
        x, y, z = crossing
        raise ValueError(
            f"loft: section {index} crosses itself near ({x:.3f}, {y:.3f}, {z:.3f}); "
            "interpolating splines overshoot at sharp corners, so join straight "
            "segments and splines with path3d instead"
        )


def _loft_paths(paths: list[Path3D], degree: int) -> Shape:
    _check_degree(len(paths), degree)
    count = len(paths[0].pieces)
    if any(not path.is_closed or len(path.pieces) != count for path in paths):
        raise ValueError(
            "spatial loft sections must be closed paths with corresponding curves"
        )
    for index, path in enumerate(paths):
        _check_section(index, path)
    return _lofted([path.wire() for path in paths], degree, match=False)


def _pipe(spine: TopoDS_Wire, section: TopoDS_Wire) -> TopoDS_Shape:
    pipe = BRepOffsetAPI_MakePipeShell(spine)
    pipe.SetMode(False)
    pipe.SetTransitionMode(BRepBuilderAPI_TransitionMode.BRepBuilderAPI_RightCorner)
    pipe.Add(section, False, False)
    pipe.Build()
    if not pipe.IsDone() or not pipe.MakeSolid():
        raise KernelError("sweep: OCCT could not sweep the profile along the path")
    return pipe.Shape()


def _sweep(profile: Profile, plane: PlaneTuple, path: Path3D) -> Shape:
    place = placement(plane)

    def build() -> TopoDS_Shape:
        spine = path.wire()
        outer, *holes = [
            _pipe(spine, wire)
            for wire in (
                profile.wires(place)[0],
                *(Profile(hole, ()).wires(place)[0] for hole in profile.holes),
            )
        ]
        for hole in holes:
            cut = boolean("sweep", BRepAlgoAPI_Cut(outer, hole))
            if cut is None:
                raise KernelError("sweep: the holes remove the whole profile")
            outer = cut
        return outer

    return Shape(kernel_call("sweep", build))
