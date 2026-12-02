"""XY curves, connected paths, and filled profiles, placed as OCCT faces."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal, final

import nanocct.TopoDS as TopoDS
from nanocct.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
)
from nanocct.BRepPrimAPI import BRepPrimAPI_MakePrism
from nanocct.gp import gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
from nanocct.TopoDS import TopoDS_Edge, TopoDS_Face, TopoDS_Wire

from ._base import (
    JOIN_TOLERANCE,
    Shape,
    kernel_call,
    repr_count,
    repr_number,
    repr_point,
)

Point2 = tuple[float, float]
PlaneTuple = tuple[
    tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]
]
TAU = 2 * math.pi


@final
class Curve2D:
    """A directed XY curve with endpoints in millimetres."""

    __slots__ = ("_arc", "_end", "_kind", "_start")

    def __init__(
        self,
        kind: Literal["line", "arc"],
        start: Point2,
        end: Point2,
        arc: tuple[Point2, float, float, float] | None = None,
    ) -> None:
        self._kind = kind
        self._start = start
        self._end = end
        self._arc = arc  # centre, radius, start angle, signed sweep

    @property
    def start(self) -> Point2:
        return self._start

    @property
    def end(self) -> Point2:
        return self._end

    def __repr__(self) -> str:
        kind = "line" if self._arc is None else f"arc r={repr_number(self._arc[1])}"
        return f"<Curve2D {kind}, {repr_point(self._start)} to {repr_point(self._end)}>"

    def samples(self) -> list[Point2]:
        """Points along the curve from its start, its end left out."""
        if self._arc is None:
            return [self._start]
        (x, y), radius, start, sweep = self._arc
        count = max(8, math.ceil(64 * abs(sweep) / TAU))
        return [
            (
                x + radius * math.cos(start + sweep * k / count),
                y + radius * math.sin(start + sweep * k / count),
            )
            for k in range(count)
        ]

    def edge(self, place: _Placement) -> TopoDS_Edge:
        if self._arc is None:
            return BRepBuilderAPI_MakeEdge(
                place.point(self._start), place.point(self._end)
            ).Edge()
        centre, radius, start, sweep = self._arc
        circle = gp_Circ(gp_Ax2(place.point(centre), place.normal, place.x), radius)
        if abs(sweep) == TAU:
            edge = BRepBuilderAPI_MakeEdge(circle, start, start + TAU).Edge()
        else:
            low, high = sorted((start, start + sweep))
            edge = BRepBuilderAPI_MakeEdge(circle, low, high).Edge()
        return TopoDS.Edge(edge.Reversed()) if sweep < 0 else edge


Curve2D.__module__ = "solidfunc.planar"


@final
class Path2D:
    """An ordered chain of connected XY curves."""

    __slots__ = ("_curves", "_is_closed")

    def __init__(self, curves: tuple[Curve2D, ...]) -> None:
        self._curves = curves
        self._is_closed = _same(curves[-1].end, curves[0].start)

    @property
    def curves(self) -> tuple[Curve2D, ...]:
        return self._curves

    @property
    def is_closed(self) -> bool:
        return self._is_closed

    def __repr__(self) -> str:
        state = "closed" if self._is_closed else "open"
        return f"<Path2D {state}, {repr_count(len(self._curves), 'curve')}>"

    def polygon(self) -> list[Point2]:
        return [p for curve in self._curves for p in curve.samples()]


Path2D.__module__ = "solidfunc.planar"


@final
class Profile:
    """An opaque planar region constructed by solidfunc."""

    __slots__ = ("holes", "outer")

    def __init__(self, outer: Path2D, holes: tuple[Path2D, ...]) -> None:
        self.outer = outer
        self.holes = holes

    def __repr__(self) -> str:
        if not self.holes:
            return "<Profile>"
        return f"<Profile with {repr_count(len(self.holes), 'hole')}>"

    def wires(self, place: _Placement) -> list[TopoDS_Wire]:
        """The outer wire counterclockwise about the plane's normal, then the holes
        clockwise."""
        return [
            _wire(path, place, outer=index == 0)
            for index, path in enumerate((self.outer, *self.holes))
        ]

    def face(self, place: _Placement) -> TopoDS_Face:
        outer, *holes = self.wires(place)
        plane = gp_Pln(gp_Ax3(place.origin, place.normal, place.x))
        make = BRepBuilderAPI_MakeFace(plane, outer, True)
        for hole in holes:
            make.Add(hole)
        return make.Face()


Profile.__module__ = "solidfunc"


class _Placement:
    """solidfunc's ``(origin, x, y)`` plane tuple as OCCT points and directions."""

    def __init__(self, plane: PlaneTuple) -> None:
        o, x, y = plane
        normal = (
            x[1] * y[2] - x[2] * y[1],
            x[2] * y[0] - x[0] * y[2],
            x[0] * y[1] - x[1] * y[0],
        )
        try:
            self.x = gp_Dir(*x)
            self.y = gp_Dir(*y)
            self.normal = gp_Dir(*normal)
        except RuntimeError as error:
            raise ValueError(f"plane: {error}") from error
        self.origin = gp_Pnt(*o)
        self._o, self._x, self._y = o, x, y

    def point(self, p: Point2) -> gp_Pnt:
        (u, v), o, x, y = p, self._o, self._x, self._y
        return gp_Pnt(
            o[0] + u * x[0] + v * y[0],
            o[1] + u * x[1] + v * y[1],
            o[2] + u * x[2] + v * y[2],
        )

    def offset(self, distance: float) -> gp_Vec:
        return gp_Vec(self.normal).Multiplied(distance)


def placement(plane: PlaneTuple) -> _Placement:
    return _Placement(plane)


def _wire(path: Path2D, place: _Placement, *, outer: bool) -> TopoDS_Wire:
    make = BRepBuilderAPI_MakeWire()
    for curve in path.curves:
        make.Add(curve.edge(place))
    wire = make.Wire()
    counterclockwise = _signed_area(path.polygon()) > 0
    return wire if counterclockwise == outer else TopoDS.Wire(wire.Reversed())


def _same(a: Point2, b: Point2) -> bool:
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= JOIN_TOLERANCE


def _signed_area(polygon: Sequence[Point2]) -> float:
    n = len(polygon)
    return 0.5 * sum(
        polygon[i][0] * polygon[(i + 1) % n][1]
        - polygon[(i + 1) % n][0] * polygon[i][1]
        for i in range(n)
    )


def _winding(polygon: Sequence[Point2], p: Point2) -> int:
    """Winding number of ``polygon`` about ``p``: nonzero inside."""
    w = 0
    n = len(polygon)
    for i in range(n):
        a, b = polygon[i], polygon[(i + 1) % n]
        side = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        if a[1] <= p[1]:
            if b[1] > p[1] and side > 0:
                w += 1
        elif b[1] <= p[1] and side < 0:
            w -= 1
    return w


def _crosses(a: Sequence[Point2], b: Sequence[Point2]) -> bool:
    def edges(p: Sequence[Point2]) -> list[tuple[Point2, Point2]]:
        return [(p[i], p[(i + 1) % len(p)]) for i in range(len(p))]

    for p, p2 in edges(a):
        for q, q2 in edges(b):
            r = (p2[0] - p[0], p2[1] - p[1])
            s = (q2[0] - q[0], q2[1] - q[1])
            d = r[0] * s[1] - r[1] * s[0]
            if d == 0:
                continue
            qp = (q[0] - p[0], q[1] - p[1])
            t = (qp[0] * s[1] - qp[1] * s[0]) / d
            u = (qp[0] * r[1] - qp[1] * r[0]) / d
            if 0 <= t <= 1 and 0 <= u <= 1:
                return True
    return False


def _inside(inner: Sequence[Point2], outer: Sequence[Point2]) -> bool:
    return all(_winding(outer, p) != 0 for p in inner) and not _crosses(inner, outer)


def _line(start: Point2, end: Point2) -> Curve2D:
    if not all(math.isfinite(c) for c in (*start, *end)) or start == end:
        raise ValueError("line needs distinct, finite endpoints")
    return Curve2D("line", (start[0], start[1]), (end[0], end[1]))


def _arc(center: Sequence[float], radius: float, start: float, sweep: float) -> Curve2D:
    if not (
        all(math.isfinite(c) for c in center)
        and math.isfinite(radius)
        and radius > 0
        and math.isfinite(start)
        and 0 < abs(sweep) <= TAU
    ):
        raise ValueError(
            "arc needs a finite center and angles, a positive finite radius, "
            "and a nonzero sweep of at most one turn"
        )
    start = start % TAU
    x, y = center[0], center[1]

    def point(angle: float) -> Point2:
        return (x + radius * math.cos(angle), y + radius * math.sin(angle))

    first = point(start)
    last = first if abs(sweep) == TAU else point(start + sweep)
    return Curve2D("arc", first, last, ((x, y), radius, start, sweep))


def _path(curves: list[Curve2D]) -> Path2D:
    if not curves:
        raise ValueError("path needs at least one curve")
    if any(not _same(a.end, b.start) for a, b in zip(curves, curves[1:], strict=False)):
        raise ValueError("path curves must connect end to start in order")
    return Path2D(tuple(curves))


def _profile(outer: Path2D, holes: list[Path2D]) -> Profile:
    for path in (outer, *holes):
        if not path.is_closed:
            raise ValueError("profile boundaries must be closed paths")
    outer_polygon = outer.polygon()
    polygons: list[list[Point2]] = []
    for hole in holes:
        polygon = hole.polygon()
        if not _inside(polygon, outer_polygon):
            raise ValueError(
                "profile holes must lie strictly inside the outer boundary"
            )
        for other in polygons:
            if (
                _crosses(polygon, other)
                or any(_winding(other, p) != 0 for p in polygon)
                or any(_winding(polygon, p) != 0 for p in other)
            ):
                raise ValueError("profile holes must be disjoint")
        polygons.append(polygon)
    for name, path in [("profile", outer), *(("profile hole", h) for h in holes)]:
        if _signed_area(path.polygon()) == 0:
            raise ValueError(f"{name} requires a nonzero signed area")
    return Profile(outer, tuple(holes))


def _extrude(profile: Profile, distance: float, plane: PlaneTuple) -> Shape:
    if not math.isfinite(distance) or distance == 0:
        raise ValueError("distance must be finite and nonzero")
    place = placement(plane)
    return Shape(
        kernel_call(
            "extrude",
            lambda: BRepPrimAPI_MakePrism(
                profile.face(place), place.offset(distance)
            ).Shape(),
        )
    )
