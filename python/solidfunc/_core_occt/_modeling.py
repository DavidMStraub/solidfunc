"""Spatial paths, and solids from revolving, lofting, and sweeping sections."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import islice
from typing import final

import nanocct.TopoDS as TopoDS
from nanocct.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from nanocct.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
    BRepBuilderAPI_TransitionMode,
)
from nanocct.BRepGProp import BRepGProp
from nanocct.BRepLib import BRepLib
from nanocct.BRepOffsetAPI import (
    BRepOffsetAPI_MakePipeShell,
    BRepOffsetAPI_ThruSections,
)
from nanocct.BRepPrimAPI import BRepPrimAPI_MakeRevol
from nanocct.Geom import Geom_CylindricalSurface
from nanocct.Geom2d import Geom2d_Line
from nanocct.gp import gp_Ax1, gp_Ax3, gp_Dir2d, gp_Pnt2d, gp_Trsf
from nanocct.GProp import GProp_GProps
from nanocct.TopoDS import TopoDS_Shape, TopoDS_Wire

from ._base import (
    JOIN_TOLERANCE,
    KernelError,
    Shape,
    boolean,
    direction,
    kernel_call,
    pnt,
    repr_count,
    vec,
)
from ._curves import Conic, Line, Piece, Point, Spline
from ._planar import Path2D, PlaneTuple, Profile, _Placement, placement
from ._solid import _bounds


def _start(piece: Piece) -> Point:
    return piece.point(0.0)


def _end(piece: Piece) -> Point:
    return piece.point(1.0)


def _snapped(piece: Piece, p: Point, *, at_end: bool) -> Piece:
    if isinstance(piece, Conic):
        return piece  # an arc keeps its shape
    if isinstance(piece, Line):
        return Line(piece.a, p) if at_end else Line(p, piece.b)
    return piece.with_pole(len(piece.poles) - 1 if at_end else 0, p)


@final
class Path3D:
    """A connected spatial path, built from solidfunc's curves."""

    __slots__ = ("_is_closed", "pieces")

    def __init__(self, pieces: tuple[Piece, ...]) -> None:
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

    def _locate(self, fraction: float) -> tuple[Piece, float]:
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
        """Points along the path with its end: one per line, ``per_span`` per arc
        or knot span of a spline."""
        points: list[Point] = []
        for piece in self.pieces:
            if isinstance(piece, Line):
                count = 1
            elif isinstance(piece, Conic):
                count = per_span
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
            make.Add(piece.edge())
        return make.Wire()


Path3D.__module__ = "solidfunc"


def _polyline3d(points: list[Point]) -> Path3D:
    if len(points) < 2 or not all(math.isfinite(c) for p in points for c in p):
        raise ValueError("polyline3d needs at least two finite points")
    points = [(p[0], p[1], p[2]) for p in points]
    if any(a == b for a, b in zip(points, points[1:], strict=False)):
        raise ValueError("polyline3d has consecutive duplicate points")
    return Path3D(tuple(Line(a, b) for a, b in zip(points, points[1:], strict=False)))


def _place_path(path: Path2D, plane: PlaneTuple) -> Path3D:
    place = placement(plane)
    return Path3D(tuple(curve.placed(place) for curve in path.curves))


def _path3d(paths: list[Path3D]) -> Path3D:
    pieces: list[Piece] = []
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


def _bspline3d(degree: int, knots: list[float], poles: list[Point]) -> Path3D:
    if len(poles) <= degree or len(knots) != len(poles) + degree + 1:
        raise ValueError(
            "a spline needs more control points than its degree, and matching knots"
        )
    points = tuple((float(x), float(y), float(z)) for x, y, z in poles)
    return Path3D((Spline(degree, tuple(knots), points),))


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
        if profile.hole_count:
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
    segments = [(flat[i], flat[(i + 1) % n]) for i in range(n)]
    low = [(min(p[0], q[0]), min(p[1], q[1])) for p, q in segments]
    high = [(max(p[0], q[0]), max(p[1], q[1])) for p, q in segments]
    # Only segments whose boxes overlap can cross. Sorted by where they start, those
    # that overlap one along x follow it directly.
    order = sorted(range(n), key=lambda i: low[i][0])
    first: tuple[int, int, float] | None = None
    for position, a in enumerate(order):
        for b in islice(order, position + 1, None):
            if low[b][0] > high[a][0]:
                break
            if low[b][1] > high[a][1] or low[a][1] > high[b][1]:
                continue
            i, j = min(a, b), max(a, b)
            if j - i < 2 or (i == 0 and j == n - 1):
                continue
            if first is not None and (i, j) > first[:2]:
                continue
            (p, p2), (q, q2) = segments[i], segments[j]
            r = (p2[0] - p[0], p2[1] - p[1])
            s = (q2[0] - q[0], q2[1] - q[1])
            d = r[0] * s[1] - r[1] * s[0]
            if d == 0:
                continue
            qp = (q[0] - p[0], q[1] - p[1])
            t = (qp[0] * s[1] - qp[1] * s[0]) / d
            w = (qp[0] * r[1] - qp[1] * r[0]) / d
            if 0 < t < 1 and 0 < w < 1:
                first = (i, j, t)
    if first is None:
        return None
    i, _, t = first
    start, end = points[i], points[(i + 1) % n]
    return (
        start[0] + (end[0] - start[0]) * t,
        start[1] + (end[1] - start[1]) * t,
        start[2] + (end[2] - start[2]) * t,
    )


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


def _check_corners(path: Path3D) -> None:
    """Refuse an arc that starts or ends at a sharp corner: OCCT mitres it into a valid
    solid with part of the arc's volume missing."""
    for a, b in zip(path.pieces, path.pieces[1:], strict=False):
        if isinstance(a, Conic) or isinstance(b, Conic):
            u, v = a.derivative(1.0), b.derivative(0.0)
            cosine = sum(p * q for p, q in zip(u, v, strict=True)) / (
                math.hypot(*u) * math.hypot(*v)
            )
            if cosine < 1 - 1e-9:
                raise KernelError("sweep: an arc must join its neighbours smoothly")


def _sweep(profile: Profile, plane: PlaneTuple, path: Path3D) -> Shape:
    place = placement(plane)
    _check_corners(path)

    def build() -> TopoDS_Shape:
        spine = path.wire()
        outer_wire, *hole_wires = profile.wires(place)
        outer, *holes = [
            _pipe(spine, wire)
            for wire in (
                outer_wire,
                *(TopoDS.Wire(hole.Reversed()) for hole in hole_wires),
            )
        ]
        for hole in holes:
            cut = boolean("sweep", BRepAlgoAPI_Cut(outer, hole))
            if cut is None:
                raise KernelError("sweep: the holes remove the whole profile")
            outer = cut
        return outer

    return Shape(kernel_call("sweep", build))


def _helix(
    origin: Point, axis: Point, radius: float, pitch: float, turns: float
) -> TopoDS_Wire:
    """A right-handed helix about an axis: a line on the cylinder's parameters."""
    cylinder = Geom_CylindricalSurface(gp_Ax3(pnt(origin), direction(axis)), radius)
    line = Geom2d_Line(gp_Pnt2d(0.0, 0.0), gp_Dir2d(2 * math.pi, pitch))
    edge = BRepBuilderAPI_MakeEdge(
        line, cylinder, 0.0, turns * math.hypot(2 * math.pi, pitch)
    ).Edge()
    BRepLib.BuildCurves3d_s(edge)
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _check_turns(
    profile: Profile,
    place: _Placement,
    origin: Point,
    axis: Point,
    pitch: float,
    turns: float,
) -> None:
    """Refuse a profile beside the axis that reaches it, or whose turns overlap: OCCT
    makes a solid that crosses itself."""
    along = direction(axis)
    if abs(place.normal.Dot(along)) > 0.5:
        return  # square to the axis: a twisted extrusion never meets itself
    face = profile.face(place)
    trsf = gp_Trsf()
    trsf.SetDisplacement(gp_Ax3(pnt(origin), along, place.normal), gp_Ax3())
    # The profile's normal is now X and the axis Z, so Y is the distance from the axis.
    lower, upper = _bounds(Shape(BRepBuilderAPI_Transform(face, trsf, True).Shape()))
    if lower[1] < 1e-6 and upper[1] > -1e-6:
        raise KernelError(
            "sweep_helix: the profile must stay clear of the axis on OCCT"
        )
    if turns > 1:
        rise = gp_Trsf()
        rise.SetTranslation(vec(axis).Multiplied(pitch))
        common = BRepAlgoAPI_Common(
            face, BRepBuilderAPI_Transform(face, rise, True).Shape()
        )
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(common.Shape(), props)
        if abs(props.Mass()) > 1e-6:
            raise KernelError(
                "sweep_helix: the turns overlap; the pitch is too short for the profile"
            )


def _sweep_helix(
    profile: Profile,
    plane: PlaneTuple,
    origin: Point,
    axis: Point,
    pitch: float,
    turns: float,
) -> Shape:
    place = placement(plane)
    _check_turns(profile, place, origin, axis, pitch, turns)
    height = pitch * turns
    end = tuple(o + a * height for o, a in zip(origin, axis, strict=True))
    spine = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(pnt(origin), pnt(end)).Edge()
    ).Wire()
    guide = _helix(origin, axis, 1.0, pitch, turns)

    def swept(section: TopoDS_Wire) -> TopoDS_Shape:
        pipe = BRepOffsetAPI_MakePipeShell(spine)
        pipe.SetMode(guide, False)
        pipe.SetTolerance(1e-6, 1e-6, 1e-4)
        pipe.SetMaxSegments(1000)
        pipe.Add(section, False, False)
        pipe.Build()
        if not pipe.IsDone() or not pipe.MakeSolid():
            raise KernelError(
                "sweep_helix: OCCT could not turn the profile about the axis"
            )
        return pipe.Shape()

    def build() -> TopoDS_Shape:
        outer, *holes = profile.wires(place)
        solid = swept(outer)
        for hole in holes:
            cut = boolean(
                "sweep_helix",
                BRepAlgoAPI_Cut(solid, swept(TopoDS.Wire(hole.Reversed()))),
            )
            if cut is None:
                raise KernelError("sweep_helix: the holes remove the whole profile")
            solid = cut
        return solid

    return Shape(kernel_call("sweep_helix", build))
