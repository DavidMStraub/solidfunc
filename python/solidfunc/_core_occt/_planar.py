"""XY curves, connected paths, and filled profiles, placed as OCCT faces."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import final

import nanocct.TopoDS as TopoDS
from nanocct.BRepBuilderAPI import (
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from nanocct.BRepPrimAPI import BRepPrimAPI_MakePrism
from nanocct.BRepTools import BRepTools
from nanocct.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec
from nanocct.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from nanocct.TopExp import TopExp_Explorer
from nanocct.TopoDS import TopoDS_Edge, TopoDS_Face, TopoDS_Wire

from ._base import (
    JOIN_TOLERANCE,
    Shape,
    kernel_call,
    repr_count,
    repr_number,
    repr_point,
)
from ._curves import Conic, Line, Piece, Point, Spline

Point2 = tuple[float, float]
PlaneTuple = tuple[
    tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]
]
TAU = 2 * math.pi
# World XY, the plane every profile is built on.
_XY = gp_Pln(gp_Ax3())


@final
class Curve2D:
    """A directed XY curve with endpoints in millimetres."""

    __slots__ = ("_end", "_kind", "_piece", "_start")

    def __init__(
        self,
        kind: str,
        piece: Piece,
        start: Point2,
        end: Point2,
    ) -> None:
        self._kind = kind
        self._piece = piece  # in world XY, z = 0; clockwise arcs turn about -Z
        self._start = start
        self._end = end

    @property
    def start(self) -> Point2:
        return self._start

    @property
    def end(self) -> Point2:
        return self._end

    def __repr__(self) -> str:
        ends = f"{repr_point(self._start)} to {repr_point(self._end)}"
        return f"<Curve2D {self._kind}, {ends}>"

    def samples(self) -> list[Point2]:
        """Points along the curve from its start, its end left out."""
        piece = self._piece
        if isinstance(piece, Line):
            return [self._start]
        if isinstance(piece, Conic):
            count = max(8, math.ceil(64 * piece.sweep / TAU))
        else:
            count = 16 * (len(piece.poles) - 1)
        points = (piece.point(k / count) for k in range(count))
        return [(x, y) for x, y, _ in points]

    def placed(self, place: _Placement) -> Piece:
        """The curve on a plane, in the same direction."""
        piece = self._piece
        if isinstance(piece, Line):
            return Line(place.xyz(piece.a), place.xyz(piece.b))
        if isinstance(piece, Conic):
            return replace(
                piece,
                center=place.xyz(piece.center),
                x=place.turned(piece.x),
                y=place.turned(piece.y),
            )
        return replace(piece, poles=tuple(place.xyz(p) for p in piece.poles))

    def edge(self, place: _Placement) -> TopoDS_Edge:
        return self.placed(place).edge()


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
    """An opaque planar region constructed by solidfunc: one face on world XY."""

    __slots__ = ("_face",)

    def __init__(self, face: TopoDS_Face) -> None:
        if face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED:
            face = TopoDS.Face(face.Reversed())
        self._face = face  # on world XY, facing +Z

    @property
    def hole_count(self) -> int:
        return len(_face_wires(self._face)) - 1

    def __repr__(self) -> str:
        holes = self.hole_count
        if not holes:
            return "<Profile>"
        return f"<Profile with {repr_count(holes, 'hole')}>"

    def face(self, place: _Placement) -> TopoDS_Face:
        """The region on a plane, facing along its normal."""
        trsf = gp_Trsf()
        trsf.SetDisplacement(gp_Ax3(), gp_Ax3(place.origin, place.normal, place.x))
        return TopoDS.Face(BRepBuilderAPI_Transform(self._face, trsf, True).Shape())

    def wires(self, place: _Placement) -> list[TopoDS_Wire]:
        """The outer wire counterclockwise about the plane's normal, then the holes
        clockwise."""
        face = self.face(place)
        outer = BRepTools.OuterWire_s(face)
        return [outer, *(w for w in _face_wires(face) if not w.IsSame(outer))]


Profile.__module__ = "solidfunc"


def _face_wires(face: TopoDS_Face) -> list[TopoDS_Wire]:
    found = []
    explorer = TopExp_Explorer(face, TopAbs_ShapeEnum.TopAbs_WIRE)
    while explorer.More():
        found.append(TopoDS.Wire(explorer.Current()))
        explorer.Next()
    return found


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

    def turned(self, d: Point) -> Point:
        """A planar direction as a world direction."""
        x, y = self._x, self._y
        return (
            d[0] * x[0] + d[1] * y[0],
            d[0] * x[1] + d[1] * y[1],
            d[0] * x[2] + d[1] * y[2],
        )

    def xyz(self, p: Point) -> Point:
        """A planar point as a world point."""
        o, d = self._o, self.turned(p)
        return (o[0] + d[0], o[1] + d[1], o[2] + d[2])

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
    piece = Line((start[0], start[1], 0.0), (end[0], end[1], 0.0))
    return Curve2D("line", piece, (start[0], start[1]), (end[0], end[1]))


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
    # A clockwise arc is counterclockwise about -Z, its angles measured the other way.
    turn = math.copysign(1.0, sweep)
    piece = Conic(
        (x, y, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, turn, 0.0),
        radius,
        radius,
        turn * start,
        abs(sweep),
    )
    return Curve2D(f"arc r={repr_number(radius)}", piece, first, last)


def _ellipse(
    center: Point2, radius_x: float, radius_y: float, rotation: float
) -> Curve2D:
    c, s = math.cos(rotation), math.sin(rotation)
    start = (center[0] + radius_x * c, center[1] + radius_x * s)
    x, y, first = (c, s, 0.0), (-s, c, 0.0), 0.0
    major, minor = radius_x, radius_y
    if minor > major:  # OCCT's x axis is the longer one: a quarter turn on
        x, y, first = y, (-c, -s, 0.0), -math.pi / 2
        major, minor = minor, major
    piece = Conic((center[0], center[1], 0.0), x, y, major, minor, first, TAU)
    return Curve2D("ellipse", piece, start, start)


def _bspline(degree: int, knots: list[float], poles: list[Point2]) -> Curve2D:
    piece = Spline(degree, tuple(knots), tuple((x, y, 0.0) for x, y in poles))
    return Curve2D("spline", piece, poles[0], poles[-1])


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
    place = placement(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
    boundaries = (outer, *holes)
    wires = [_wire(b, place, outer=index == 0) for index, b in enumerate(boundaries)]
    make = BRepBuilderAPI_MakeFace(_XY, wires[0], True)
    for wire in wires[1:]:
        make.Add(wire)
    return Profile(make.Face())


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
