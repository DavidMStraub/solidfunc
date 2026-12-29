"""Curves, paths, and flat profiles: drawn on a plane or through world points.

A 2-tuple is a point in the curve's plane, world XY unless ``plane`` is given.
A 3-tuple is a world point. Coordinates and radii are in millimetres, angles
in degrees. Curves and paths are boundaries: ``profile()`` fills closed ones
into a flat region, and only regions become solids.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from math import atan2, cos, degrees, dist, hypot, isfinite, pi, radians, sin
from typing import Literal, TypeAlias, cast, final, overload

from . import _splines
from ._api import Point3D, _positive, _radius
from ._backend import Kernel, NativeCurve2D, NativePath3D, NativeProfile
from ._errors import EmptyResultError
from ._frame import _XY, Plane, _cross, _plane_tuple
from ._kernel import KernelName, current
from ._shape import Shape, same_kernel

Point2D: TypeAlias = tuple[float, float]
_Vector: TypeAlias = tuple[float, ...]

#: Curve ends closer than this, in millimetres, join; it is also the flatness
#: tolerance of a profile.
JOIN_TOLERANCE = 1e-7

__all__ = [
    "Curve",
    "Path",
    "Point2D",
    "Profile",
    "arc",
    "arc_through",
    "bezier",
    "circle",
    "corners",
    "ellipse",
    "line",
    "offset",
    "path",
    "polygon",
    "polyline",
    "profile",
    "rectangle",
    "regular_polygon",
    "section",
    "slot",
    "spline",
]


# What a curve is, in its plane's coordinates or, for lines and splines through
# world points, in world coordinates. Angles are in radians.


@dataclass(frozen=True, slots=True)
class _Line:
    a: _Vector
    b: _Vector


@dataclass(frozen=True, slots=True)
class _Arc:
    center: Point2D
    radius: float
    start: float
    sweep: float


@dataclass(frozen=True, slots=True)
class _Ellipse:
    center: Point2D
    radius_x: float
    radius_y: float
    rotation: float


@dataclass(frozen=True, slots=True)
class _Spline:
    kind: str
    degree: int
    knots: tuple[float, ...]
    poles: tuple[_Vector, ...]


_Form: TypeAlias = _Line | _Arc | _Ellipse | _Spline


def _native(kernel: Kernel, form: _Form) -> NativeCurve2D:
    """The kernel's curve for a form in plane coordinates."""
    if isinstance(form, _Line):
        return kernel._line(_pair(form.a), _pair(form.b))
    if isinstance(form, _Arc):
        return kernel._arc(form.center, form.radius, form.start, form.sweep)
    if isinstance(form, _Ellipse):
        return kernel._ellipse(form.center, form.radius_x, form.radius_y, form.rotation)
    poles = [_pair(p) for p in form.poles]
    return kernel._bspline(form.degree, list(form.knots), poles)


def _pair(p: _Vector) -> Point2D:
    return p[0], p[1]


def _mapped(form: _Form, at: Callable[[_Vector], _Vector], turn: float) -> _Form:
    """A form carried by a rigid map; ``turn`` is -1 where the map reflects."""
    if isinstance(form, _Line):
        return _Line(at(form.a), at(form.b))
    if isinstance(form, _Spline):
        return replace(form, poles=tuple(map(at, form.poles)))
    c = form.center
    center = _pair(at(c))

    def angle(a: float) -> float:
        x, y = at((c[0] + cos(a), c[1] + sin(a)))
        return atan2(y - center[1], x - center[0])

    if isinstance(form, _Arc):
        return _Arc(center, form.radius, angle(form.start), form.sweep * turn)
    # An ellipse is symmetric, so a reflection only reverses its direction.
    return replace(form, center=center, rotation=angle(form.rotation))


def _controls(form: _Form) -> list[_Vector]:
    """Points whose hull contains the curve, to check that it lies on a plane."""
    if isinstance(form, _Line):
        return [form.a, form.b]
    if isinstance(form, _Spline):
        return list(form.poles)
    r = form.radius if isinstance(form, _Arc) else max(form.radius_x, form.radius_y)
    x, y = form.center
    return [(x + r, y), (x - r, y), (x, y + r), (x, y - r)]


def _number(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _point_text(point: Sequence[float]) -> str:
    return f"({', '.join(map(_number, point))})"


def _count(count: int, noun: str) -> str:
    return f"1 {noun}" if count == 1 else f"{count} {noun}s"


@final
class Curve:
    """A directed curve in space, such as a line, an arc, or a spline.

    Construct curves with ``line``, ``arc``, ``circle``, ``ellipse``,
    ``arc_through``, ``spline``, and ``bezier``. A curve drawn with 2D points
    knows its plane; one through world points has none. A curve belongs to
    no kernel: each kernel that uses it gets its own copy.
    """

    __slots__ = ("_form", "_natives", "_plane")

    def __init__(
        self,
        form: _Form,
        plane: Plane | None,
        natives: dict[str, NativeCurve2D] | None = None,
    ) -> None:
        self._form = form
        self._plane = plane
        self._natives = dict(natives or {})
        if plane is not None and not self._natives:
            self._native_in(current())  # the kernel checks the curve

    def _native_in(self, kernel: Kernel) -> NativeCurve2D:
        """This flat curve on ``kernel``, in its plane's coordinates."""
        native = self._natives.get(kernel.KERNEL)
        if native is None:
            native = self._natives[kernel.KERNEL] = _native(kernel, self._form)
        return native

    @property
    def plane(self) -> Plane | None:
        """The plane the curve was drawn on, or ``None`` for world points."""
        return self._plane

    @property
    def start(self) -> Point3D:
        """The world point where the curve starts."""
        return self._world(0)

    @property
    def end(self) -> Point3D:
        """The world point where the curve ends."""
        return self._world(1)

    @property
    def is_closed(self) -> bool:
        """Whether the curve ends within 1e-7 mm of where it starts."""
        return dist(self.start, self.end) <= JOIN_TOLERANCE

    def _world(self, end: int) -> Point3D:
        if self._plane is not None:
            native = next(iter(self._natives.values()))
            x, y = native.end if end else native.start
            return self._plane.point(x, y)
        form = self._form
        assert isinstance(form, _Line | _Spline)
        p = (form.a, form.b)[end] if isinstance(form, _Line) else form.poles[-end]
        return p[0], p[1], p[2]

    def __repr__(self) -> str:
        form = self._form
        if isinstance(form, _Arc):
            kind = f"arc r={_number(form.radius)}"
        elif isinstance(form, _Spline):
            kind = form.kind
        else:
            kind = type(form).__name__[1:].lower()
        return f"<Curve {kind}, {_point_text(self.start)} to {_point_text(self.end)}>"


@final
class Path:
    """Connected curves in traversal order, such as an outline or a sweep path."""

    __slots__ = ("_curves", "_is_closed", "_natives")

    def __init__(self, curves: tuple[Curve, ...]) -> None:
        if not curves:
            raise ValueError("path needs at least one curve")
        for index, (a, b) in enumerate(pairwise(curves), 1):
            gap = dist(a.end, b.start)
            if gap > JOIN_TOLERANCE:
                raise ValueError(
                    f"path: curve {index} starts {gap:.3e} mm from the end of "
                    f"curve {index - 1}; curves must connect end to start"
                )
        self._curves = curves
        self._is_closed = dist(curves[-1].end, curves[0].start) <= JOIN_TOLERANCE
        self._natives: dict[str, NativePath3D] = {}

    @property
    def curves(self) -> tuple[Curve, ...]:
        """The curves in traversal order."""
        return self._curves

    @property
    def is_closed(self) -> bool:
        """Whether the last curve ends within 1e-7 mm of where the first starts."""
        return self._is_closed

    def point_at(self, parameter: float) -> Point3D:
        """Return the world point at a parameter from 0 to 1.

        Each curve takes an equal share of the range, and within a curve the
        share follows the curve's own parameter. The parameter is
        dimensionless. On an ellipse, the kernels agree only at the quarter
        points.
        """
        return self._spatial(current()).point_at(parameter)

    def tangent_at(self, parameter: float) -> Point3D:
        """Return the unit tangent at a parameter from 0 to 1.

        At a joint between curves, use the outgoing curve, and at the final
        end the incoming one.
        """
        return self._spatial(current()).tangent_at(parameter)

    def __repr__(self) -> str:
        state = "closed" if self._is_closed else "open"
        return f"<Path {state}, {_count(len(self._curves), 'curve')}>"

    def _spatial(self, kernel: Kernel) -> NativePath3D:
        """The path on ``kernel``: runs of curves on one plane are placed together."""
        native = self._natives.get(kernel.KERNEL)
        if native is None:
            pieces: list[NativePath3D] = []
            run: list[Curve] = []

            def flush() -> None:
                if not run:
                    return
                first = run[0]
                if first._plane is not None:
                    flat = kernel._path([c._native_in(kernel) for c in run])
                    pieces.append(kernel._place_path(flat, _plane_tuple(first._plane)))
                elif isinstance(first._form, _Line):
                    points = [first.start, *(c.end for c in run)]
                    pieces.append(kernel._polyline3d(points))
                else:
                    form = first._form
                    assert isinstance(form, _Spline)
                    poles = [(p[0], p[1], p[2]) for p in form.poles]
                    pieces.append(
                        kernel._bspline3d(form.degree, list(form.knots), poles)
                    )
                run.clear()

            for curve in self._curves:
                if run and not _same_run(run[-1], curve):
                    flush()
                run.append(curve)
            flush()
            native = pieces[0] if len(pieces) == 1 else kernel._path3d(pieces)
            self._natives[kernel.KERNEL] = native
        return native


def _same_run(a: Curve, b: Curve) -> bool:
    if a._plane is not None or b._plane is not None:
        return a._plane == b._plane
    return isinstance(a._form, _Line) and isinstance(b._form, _Line)


# How a profile was made: drawn from boundaries, or by an operation on other profiles
# on its plane. Coordinates are in the plane's.


@dataclass(frozen=True, slots=True)
class _Drawn:
    loops: tuple[tuple[_Form, ...], ...]


@dataclass(frozen=True, slots=True)
class _Combined:
    op: Literal["union", "difference", "intersection"]
    a: "Profile"
    b: "Profile"


@dataclass(frozen=True, slots=True)
class _Offset:
    of: "Profile"
    distance: float


@dataclass(frozen=True, slots=True)
class _Filleted:
    of: "Profile"
    corners: tuple[Point2D, ...]
    radius: float


@dataclass(frozen=True, slots=True)
class _Section:
    shape: Shape
    frame: Plane  # the plane that cuts the shape; the coordinates are in it


_Step: TypeAlias = _Drawn | _Combined | _Offset | _Filleted | _Section

#: Corners closer than this, in millimetres, are the same corner.
CORNER_TOLERANCE = 1e-6


def _near(p: Sequence[float], q: Sequence[float]) -> bool:
    return hypot(p[0] - q[0], p[1] - q[1]) <= CORNER_TOLERANCE


def _made(kernel: Kernel, step: _Step) -> tuple[NativeProfile, ...]:
    """The regions ``step`` makes on ``kernel``: one-region native profiles."""
    if isinstance(step, _Drawn):
        loops = step.loops
        paths = [kernel._path([_native(kernel, f) for f in loop]) for loop in loops]
        return (kernel._profile(paths[0], paths[1:]),)
    if isinstance(step, _Combined):
        a, b = step.a._native_in(kernel), step.b._native_in(kernel)
        return tuple(kernel._profile_boolean(list(a), list(b), step.op))
    if isinstance(step, _Offset):
        made: list[NativeProfile] = []
        for region in step.of._native_in(kernel):
            grown = kernel._profile_offset(region, step.distance)
            # Disjoint regions can grow into each other.
            if made:
                grown = kernel._profile_boolean(made, grown, "union")
            made = grown
        return tuple(made)
    if isinstance(step, _Section):
        shape = step.shape
        if shape._kernel is not kernel:
            from ._interface import convert

            shape = convert(shape, kernel=cast(KernelName, kernel.KERNEL))
        return tuple(kernel._section(shape._native, _plane_tuple(step.frame)))
    regions = []
    for region in step.of._native_in(kernel):
        chosen = [
            c
            for c in kernel._profile_corners(region)
            if any(_near(c, corner) for corner in step.corners)
        ]
        if chosen:
            region = kernel._profile_fillet(region, chosen, step.radius)
        regions.append(region)
    return tuple(regions)


@final
class Profile:
    """A flat region on a plane: one or more areas, each less any holes.

    Construct it with ``profile()``, combine profiles with ``+``, ``-``, and
    ``&``, and change one with ``offset`` and ``fillet``. It can be
    extruded, revolved, swept, and lofted, and ``place`` carries it onto
    another plane. Like a curve, it belongs to no kernel.
    """

    __slots__ = ("_natives", "_plane", "_step")

    def __init__(
        self,
        plane: Plane,
        step: _Step,
        natives: dict[str, tuple[NativeProfile, ...]] | None = None,
    ) -> None:
        self._plane = plane
        self._step = step
        self._natives = dict(natives or {})
        if not self._natives:
            self._native_in(current())  # the kernel checks the region

    def _native_in(self, kernel: Kernel) -> tuple[NativeProfile, ...]:
        """The regions on ``kernel``, in the plane's coordinates."""
        native = self._natives.get(kernel.KERNEL)
        if native is None:
            native = _made(kernel, self._step)
            if not native:
                raise EmptyResultError(
                    f"the profile is empty on the {kernel.KERNEL} kernel"
                )
            self._natives[kernel.KERNEL] = native
        return native

    @property
    def plane(self) -> Plane:
        """The plane the region lies on; extrusion follows its normal."""
        return self._plane

    def __repr__(self) -> str:
        regions = next(iter(self._natives.values()))
        holes = sum(r.hole_count for r in regions)
        count = len(regions)
        text = "<Profile" if count == 1 else f"<Profile of {count} regions"
        return f"{text}>" if not holes else f"{text} with {_count(holes, 'hole')}>"

    def __add__(self, other: "Profile") -> "Profile":
        """Return the union; see ``union``."""
        result = _combined("union", self, other)
        assert result is not None  # a union of nonempty profiles is never empty
        return result

    def __sub__(self, other: "Profile") -> "Profile":
        """Return the difference, raising ``EmptyResultError`` if nothing remains."""
        result = _combined("difference", self, other)
        if result is None:
            raise EmptyResultError("difference: nothing remains")
        return result

    def __and__(self, other: "Profile") -> "Profile":
        """Return the intersection, raising ``EmptyResultError`` if it is empty."""
        result = _combined("intersection", self, other)
        if result is None:
            raise EmptyResultError("intersection: the profiles share no area")
        return result

    def _moved(self, origin: Point3D) -> "Profile":
        """The same region, described on its plane moved to ``origin``."""
        plane = self._plane
        if dist(origin, plane.origin) <= 1e-12:
            return self
        moved = replace(plane, origin=origin)
        dx, dy = _local(plane.origin, moved)

        def shift(p: _Vector) -> _Vector:
            return p[0] + dx, p[1] + dy

        return _remapped(self, moved, shift, 1.0)


def _remapped(
    profile: Profile, plane: Plane, at: Callable[[_Vector], _Vector], turn: float
) -> Profile:
    """The profile re-described on ``plane``: ``at`` maps its plane coordinates
    to the new plane's, rigidly, and ``turn`` is -1 where it reflects."""
    step = profile._step
    new: _Step
    if isinstance(step, _Drawn):
        new = _Drawn(
            tuple(tuple(_mapped(f, at, turn) for f in loop) for loop in step.loops)
        )
    elif isinstance(step, _Combined):
        a, b = (_remapped(p, plane, at, turn) for p in (step.a, step.b))
        new = _Combined(step.op, a, b)
    elif isinstance(step, _Offset):
        new = _Offset(_remapped(step.of, plane, at, turn), step.distance)
    elif isinstance(step, _Section):
        new = _Section(step.shape, _reframed(step.frame, at))
    else:
        corners = tuple(_pair(at(c)) for c in step.corners)
        new = _Filleted(_remapped(step.of, plane, at, turn), corners, step.radius)
    return Profile(plane, new)


def _reframed(frame: Plane, at: Callable[[_Vector], _Vector]) -> Plane:
    """The frame whose coordinates are ``at`` of the coordinates in ``frame``."""
    zero = at((0.0, 0.0))
    # The images of the axes, and how they give the new axes in the old coordinates.
    x, y = (_sub2(at(axis), zero) for axis in ((1.0, 0.0), (0.0, 1.0)))
    world = frame.origin
    return Plane(
        origin=frame.point(-_dot(x, zero), -_dot(y, zero)),
        x_dir=_sub(frame.point(x[0], y[0]), world),
        y_dir=_sub(frame.point(x[1], y[1]), world),
    )


def _sub2(a: Sequence[float], b: Sequence[float]) -> Point2D:
    return a[0] - b[0], a[1] - b[1]


def _require(operation: str, value: object) -> Profile:
    if not isinstance(value, Profile):
        raise TypeError(f"{operation} takes profiles, not {type(value).__name__}")
    return value


def _onto(operation: str, profile: Profile, plane: Plane) -> Profile:
    """The profile described on ``plane``, which it must lie on."""
    source = profile.plane
    if source == plane:
        return profile
    facing = _dot(source.normal, plane.normal)
    offset = _dot(_sub(source.origin, plane.origin), plane.normal)
    if abs(abs(facing) - 1) > 1e-9 or abs(offset) > JOIN_TOLERANCE:
        raise ValueError(f"{operation}: the profiles must lie on one plane")

    def at(p: _Vector) -> _Vector:
        return _local(source.point(p[0], p[1]), plane)

    return _remapped(profile, plane, at, 1.0 if facing > 0 else -1.0)


def _combined(
    op: Literal["union", "difference", "intersection"], a: object, b: object
) -> Profile | None:
    a, b = _require(op, a), _require(op, b)
    b = _onto(op, b, a.plane)
    k = current()
    made = k._profile_boolean(list(a._native_in(k)), list(b._native_in(k)), op)
    if not made:
        return None
    return Profile(a.plane, _Combined(op, a, b), {k.KERNEL: tuple(made)})


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _sub(a: Sequence[float], b: Sequence[float]) -> Point3D:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _local(point: Sequence[float], plane: Plane) -> Point2D:
    d = _sub(point, plane.origin)
    return _dot(d, plane.x_dir), _dot(d, plane.y_dir)


# Points: a 2-tuple lies on the curve's plane, a 3-tuple is a world point.


def _points(
    operation: str, points: Iterable[Sequence[float]], plane: Plane | None
) -> tuple[list[_Vector], Plane | None]:
    """The points as floats, and the plane they lie on: ``None`` for world points."""
    vertices = [tuple(map(float, p)) for p in points]
    sizes = {len(p) for p in vertices}
    if sizes - {2, 3} or len(sizes) > 1:
        raise ValueError(
            f"{operation} takes (x, y) points on a plane or (x, y, z) world points, "
            "not both"
        )
    if not all(isfinite(c) for p in vertices for c in p):
        raise ValueError(f"{operation} needs finite points")
    if sizes == {3}:
        if plane is not None:
            raise ValueError(
                f"{operation}: (x, y, z) points are world points; give (x, y) "
                "points with plane="
            )
        return vertices, None
    return vertices, plane or _XY


def _check_vertices(operation: str, vertices: Sequence[_Vector], minimum: int) -> None:
    if len(vertices) < minimum:
        raise ValueError(f"{operation} requires at least {minimum} finite vertices")
    if any(a == b for a, b in pairwise(vertices)):
        raise ValueError(f"{operation} has consecutive duplicate vertices")


def _facing(normal: Point3D) -> Point3D:
    """``normal`` turned so that its largest component is positive."""
    largest = max(normal, key=abs)
    return normal if largest > 0 else (-normal[0], -normal[1], -normal[2])


def _newell(points: Sequence[Sequence[float]]) -> Point3D:
    """The area vector of a closed polygon of world points (Newell's method)."""
    x = y = z = 0.0
    for p, q in zip(points, [*points[1:], points[0]], strict=True):
        x += (p[1] - q[1]) * (p[2] + q[2])
        y += (p[2] - q[2]) * (p[0] + q[0])
        z += (p[0] - q[0]) * (p[1] + q[1])
    return x / 2, y / 2, z / 2


# Constructors.


@overload
def line(start: Point2D, end: Point2D, /, *, plane: Plane | None = None) -> Curve: ...
@overload
def line(start: Point3D, end: Point3D, /) -> Curve: ...
def line(
    start: Sequence[float], end: Sequence[float], /, *, plane: Plane | None = None
) -> Curve:
    """Return the directed line segment from ``start`` to ``end``.

    Give two (x, y) points on ``plane`` (world XY by default) or two world
    (x, y, z) points. Coincident endpoints raise ``ValueError``.
    """
    (a, b), on = _points("line", (start, end), plane)
    if a == b:
        raise ValueError("line endpoints must be distinct")
    return Curve(_Line(a, b), on)


def arc(
    *,
    center: Point2D,
    radius: float,
    start_angle_deg: float,
    sweep_angle_deg: float,
    plane: Plane = _XY,
) -> Curve:
    """Return a directed circular arc on ``plane``, world XY by default.

    ``center`` is the circle's (x, y) center on the plane and ``radius`` its
    positive radius. ``start_angle_deg`` is measured counterclockwise from
    the plane's X direction. ``sweep_angle_deg`` is the signed travel from
    that starting point: positive sweeps go counterclockwise about the
    plane's normal, negative ones clockwise, and ±360 makes a full circle.

    All values must be finite. A zero sweep or one of more than a turn
    raises ``ValueError``.
    """
    form = _Arc(
        (float(center[0]), float(center[1])),
        float(radius),
        radians(start_angle_deg),
        radians(sweep_angle_deg),
    )
    return Curve(form, plane)


@overload
def circle(
    *, radius: float, center: Point2D = (0.0, 0.0), plane: Plane = _XY
) -> Curve: ...
@overload
def circle(
    *, diameter: float, center: Point2D = (0.0, 0.0), plane: Plane = _XY
) -> Curve: ...
def circle(
    *,
    radius: float | None = None,
    diameter: float | None = None,
    center: Point2D = (0.0, 0.0),
    plane: Plane = _XY,
) -> Curve:
    """Return a closed circle on ``plane``, once round counterclockwise from +X.

    Give exactly one of ``radius`` or ``diameter``, positive and finite.
    ``center`` is a finite (x, y) point on the plane, world XY by default.
    Use ``profile(circle(...))`` to fill the circle.
    """
    size = _radius(radius, diameter)
    return arc(
        center=center,
        radius=size,
        start_angle_deg=0.0,
        sweep_angle_deg=360.0,
        plane=plane,
    )


@overload
def arc_through(
    start: Point2D, through: Point2D, end: Point2D, /, *, plane: Plane | None = None
) -> Curve: ...
@overload
def arc_through(start: Point3D, through: Point3D, end: Point3D, /) -> Curve: ...
def arc_through(
    start: Sequence[float],
    through: Sequence[float],
    end: Sequence[float],
    /,
    *,
    plane: Plane | None = None,
) -> Curve:
    """Return the circular arc from ``start`` to ``end`` that passes ``through``.

    Give three (x, y) points on ``plane`` (world XY by default) or three
    world (x, y, z) points; world points make the arc's own plane. The
    points must be distinct and not on one line, otherwise ``ValueError``
    is raised. The point in the middle decides which way round the circle
    the arc goes.
    """
    points, on = _points("arc_through", (start, through, end), plane)
    if on is None:
        p0, p1, p2 = points
        normal = _cross(_sub(p1, p0), _sub(p2, p0))
        if hypot(*normal) <= 1e-9 * max(dist(p0, p1), dist(p0, p2), dist(p1, p2)) ** 2:
            raise ValueError("arc_through needs three distinct points not on one line")
        on = Plane.from_normal(
            origin=_xyz(p0), normal=_facing(normal), x_dir=_sub(p1, p0)
        )
        points = [_local(p, on) for p in points]
    (x0, y0), (x1, y1), (x2, y2) = (_pair(p) for p in points)
    ax, ay, bx, by = x1 - x0, y1 - y0, x2 - x0, y2 - y0
    a, b, c = hypot(ax, ay), hypot(bx, by), hypot(x2 - x1, y2 - y1)
    cross = ax * by - ay * bx
    if min(a, b, c) == 0 or abs(cross) <= 1e-9 * max(a * b, a * c, b * c):
        raise ValueError("arc_through needs three distinct points not on one line")
    # The centre, relative to the start.
    u = (by * a * a - ay * b * b) / (2 * cross)
    v = (ax * b * b - bx * a * a) / (2 * cross)
    first, last = atan2(-v, -u), atan2(by - v, bx - u)
    sweep = (last - first) % (2 * pi)
    if cross < 0:
        sweep -= 2 * pi
    return Curve(_Arc((x0 + u, y0 + v), hypot(u, v), first, sweep), on)


def _xyz(p: Sequence[float]) -> Point3D:
    return p[0], p[1], p[2]


def ellipse(
    *,
    radius_x: float,
    radius_y: float,
    center: Point2D = (0.0, 0.0),
    rotation_deg: float = 0.0,
    plane: Plane = _XY,
) -> Curve:
    """Return a closed ellipse on ``plane``, once round counterclockwise from +X.

    ``radius_x`` and ``radius_y`` are the positive, finite radii along the
    ellipse's own X and Y axes; either may be the larger. ``rotation_deg``
    turns the ellipse counterclockwise about ``center``, an (x, y) point on
    the plane, world XY by default. Use ``profile(ellipse(...))`` to fill it.
    """
    _positive("radius_x", radius_x)
    _positive("radius_y", radius_y)
    if not all(map(isfinite, (*center, rotation_deg))):
        raise ValueError("ellipse center and rotation must be finite")
    if radius_x == radius_y:
        return arc(
            center=center,
            radius=radius_x,
            start_angle_deg=rotation_deg,
            sweep_angle_deg=360.0,
            plane=plane,
        )
    form = _Ellipse(
        (float(center[0]), float(center[1])),
        float(radius_x),
        float(radius_y),
        radians(rotation_deg),
    )
    return Curve(form, plane)


@overload
def bezier(
    control_points: Iterable[Point2D], /, *, plane: Plane | None = None
) -> Curve: ...
@overload
def bezier(control_points: Iterable[Point3D], /) -> Curve: ...
def bezier(
    control_points: Iterable[Sequence[float]], /, *, plane: Plane | None = None
) -> Curve:
    """Return a curve shaped by the given control points: a Bézier curve.

    Supply 3 to 10 finite points: (x, y) on ``plane`` (world XY by default)
    or world (x, y, z). The curve starts at the first and ends at the last,
    leaving and arriving along the lines to their neighbours. It is pulled
    towards the points between but does not pass through them, and stays
    within their convex hull. Four points give the usual cubic. Use
    ``spline`` for a curve through given points.
    """
    poles, on = _points("bezier", control_points, plane)
    _check_vertices("bezier", poles, 3)
    if len(poles) > 10:
        raise ValueError("bezier takes at most 10 control points")
    knots = (0.0,) * len(poles) + (1.0,) * len(poles)
    return _spline_curve(_Spline("bezier", len(poles) - 1, knots, tuple(poles)), on)


def _spline_curve(form: _Spline, plane: Plane | None) -> Curve:
    if plane is None:
        # The kernel checks the knots and poles.
        poles = [_xyz(p) for p in form.poles]
        current()._bspline3d(form.degree, list(form.knots), poles)
    return Curve(form, plane)


@overload
def spline(
    points: Iterable[Point2D],
    /,
    *,
    closed: bool = False,
    start_tangent: Point2D | None = None,
    end_tangent: Point2D | None = None,
    plane: Plane | None = None,
) -> Curve: ...
@overload
def spline(
    points: Iterable[Point3D],
    /,
    *,
    closed: bool = False,
    start_tangent: Point3D | None = None,
    end_tangent: Point3D | None = None,
) -> Curve: ...
def spline(
    points: Iterable[Sequence[float]],
    /,
    *,
    closed: bool = False,
    start_tangent: Sequence[float] | None = None,
    end_tangent: Sequence[float] | None = None,
    plane: Plane | None = None,
) -> Curve:
    """Return a smooth curve through the given points, in order.

    Supply finite points: (x, y) on ``plane`` (world XY by default) or world
    (x, y, z). The curve passes through every one. It is an interpolating
    cubic B-spline, or a parabola through three points. Use ``bezier`` to
    shape a curve by control points instead.

    ``start_tangent`` and ``end_tangent`` are directions, given like the
    points, in which the curve leaves the first point and arrives at the
    last; only their direction counts. Use them to join a spline smoothly to
    a line or an arc. Without either, supply at least three points; with
    one, two are enough.

    With ``closed`` the curve returns to the first point and is smooth there
    too, so it makes a whole outline; repeating the first point at the end
    is then optional. Without ``closed``, repeating it gives a closed curve
    with a corner. Splines can overshoot at sharp turns: join straight
    segments and splines with ``path`` where an outline has corners.
    """
    vertices, on = _points("spline", points, plane)
    tangents = [_direction(vertices, t) for t in (start_tangent, end_tangent)]
    if closed:
        if any(tangents):
            raise ValueError(
                "a closed spline is smooth where it closes; give no tangents"
            )
        if len(vertices) > 1 and vertices[0] == vertices[-1]:
            vertices.pop()
        _check_vertices("spline", vertices, 3)
        degree, knots, poles = _splines.closed_through(vertices)
    else:
        _check_vertices("spline", vertices, 2 if any(tangents) else 3)
        # Leaving at the speed of the chord-length parameter: the polygon's length.
        length = sum(map(dist, vertices, vertices[1:]))
        start, end = (
            None if t is None else tuple(c * length for c in t) for t in tangents
        )
        degree, knots, poles = _splines.through(vertices, start, end)
    return _spline_curve(_Spline("spline", degree, tuple(knots), tuple(poles)), on)


def _direction(
    points: Sequence[_Vector], tangent: Sequence[float] | None
) -> _Vector | None:
    """A tangent as a unit vector with the points' dimension, or ``None``."""
    if tangent is None:
        return None
    vector = tuple(map(float, tangent))
    if points and len(vector) != len(points[0]):
        raise ValueError(
            "spline tangents are given like its points: (x, y) on the plane or "
            "(x, y, z) in the world"
        )
    size = hypot(*vector)
    if not isfinite(size) or size == 0:
        raise ValueError("spline tangents must be finite and nonzero")
    return tuple(c / size for c in vector)


def path(pieces: Iterable[Curve | Path], /) -> Path:
    """Join curves and paths end to end into one path, in traversal order.

    Use it to mix straight segments, arcs, and splines, in a plane or in
    space, for example an outline with rounded corners or a pipe with
    bends. Each piece must start within 1e-7 mm of where the previous one
    ends. The same tolerance determines whether the result is closed. An
    empty sequence or a gap raises ``ValueError``.
    """
    curves: list[Curve] = []
    for piece in pieces:
        if isinstance(piece, Curve):
            curves.append(piece)
        elif isinstance(piece, Path):
            curves.extend(piece.curves)
        else:
            raise TypeError(f"path joins curves and paths, not {type(piece).__name__}")
    return Path(tuple(curves))


@overload
def polyline(points: Iterable[Point2D], /, *, plane: Plane | None = None) -> Path: ...
@overload
def polyline(points: Iterable[Point3D], /) -> Path: ...
def polyline(
    points: Iterable[Sequence[float]], /, *, plane: Plane | None = None
) -> Path:
    """Join consecutive points with straight segments.

    Supply at least two finite points: (x, y) on ``plane`` (world XY by
    default) or world (x, y, z). The path is open unless the last point
    repeats the first. Consecutive duplicate points raise ``ValueError``.
    Use ``polygon`` for an outline that closes automatically.
    """
    vertices, on = _points("polyline", points, plane)
    _check_vertices("polyline", vertices, 2)
    return Path(tuple(Curve(_Line(a, b), on) for a, b in pairwise(vertices)))


@overload
def polygon(points: Iterable[Point2D], /, *, plane: Plane | None = None) -> Path: ...
@overload
def polygon(points: Iterable[Point3D], /) -> Path: ...
def polygon(
    points: Iterable[Sequence[float]], /, *, plane: Plane | None = None
) -> Path:
    """Return the closed straight-edged outline through the given vertices.

    Supply at least three finite vertices, (x, y) on ``plane`` (world XY by
    default) or world (x, y, z), in either direction round the outline.
    The last vertex joins the first automatically; repeating the first at
    the end is also accepted. Consecutive duplicate vertices and zero-area
    outlines raise ``ValueError``. Use ``profile(polygon(...))`` to fill it.
    """
    vertices, on = _points("polygon", points, plane)
    if len(vertices) > 1 and vertices[0] == vertices[-1]:
        vertices.pop()
    _check_vertices("polygon", vertices, 3)
    flat = [(*p, 0.0) if len(p) == 2 else p for p in vertices]
    if _newell(flat) == (0.0, 0.0, 0.0):
        raise ValueError("polygon outline has zero area")
    ring = [*vertices, vertices[0]]
    return Path(tuple(Curve(_Line(a, b), on) for a, b in pairwise(ring)))


def rectangle(
    *,
    size_x: float,
    size_y: float,
    corner_radius: float | None = None,
    center: Point2D = (0.0, 0.0),
    plane: Plane = _XY,
) -> Path:
    """Return the closed outline of a rectangle on ``plane``, world XY by default.

    ``size_x`` and ``size_y`` are positive, finite sizes along the plane's X
    and Y directions, and ``center`` is the (x, y) centre on the plane.
    ``corner_radius`` rounds all four corners with exact arcs. It is positive
    and at most half the smaller size, which makes the short sides round. The
    outline runs counterclockwise from the minimum corner. Use
    ``profile(rectangle(...))`` to fill it.
    """
    _positive("size_x", size_x)
    _positive("size_y", size_y)
    x, y = center
    dx, dy = size_x / 2, size_y / 2
    if corner_radius is None:
        return polygon(
            [(x - dx, y - dy), (x + dx, y - dy), (x + dx, y + dy), (x - dx, y + dy)],
            plane=plane,
        )
    _positive("corner_radius", corner_radius)
    if corner_radius > min(dx, dy):
        raise ValueError("corner_radius must be at most half the smaller size")
    dx, dy = dx - corner_radius, dy - corner_radius
    return _round_outline(
        [(x - dx, y - dy), (x + dx, y - dy), (x + dx, y + dy), (x - dx, y + dy)],
        corner_radius,
        -180.0,
        plane,
    )


def slot(start: Point2D, end: Point2D, /, *, width: float, plane: Plane = _XY) -> Path:
    """Return the closed outline of a straight slot with round ends.

    ``start`` and ``end`` are the distinct (x, y) centres of the end arcs on
    ``plane``, world XY by default, and ``width`` is the positive, finite
    width. The whole slot is longer than the distance between the centres by
    ``width``. The outline runs counterclockwise. Use ``profile(slot(...))``
    to fill it.
    """
    _positive("width", width)
    a = (float(start[0]), float(start[1]))
    b = (float(end[0]), float(end[1]))
    if not all(map(isfinite, (*a, *b))):
        raise ValueError("slot centres must be finite")
    if dist(a, b) <= JOIN_TOLERANCE:
        raise ValueError("slot centres must be distinct")
    angle = degrees(atan2(b[1] - a[1], b[0] - a[0]))
    return _round_outline([a, b], width / 2, angle - 270.0, plane)


def _round_outline(
    centers: Sequence[Point2D], radius: float, start_angle_deg: float, plane: Plane
) -> Path:
    """Equal arcs about ``centers``, in counterclockwise order, joined by lines."""
    turn = 360.0 / len(centers)
    arcs = [
        arc(
            center=center,
            radius=radius,
            start_angle_deg=start_angle_deg + i * turn,
            sweep_angle_deg=turn,
            plane=plane,
        )
        for i, center in enumerate(centers)
    ]
    curves: list[Curve] = []
    for i, piece in enumerate(arcs):
        curves.append(piece)
        # Where the radius takes up a whole side, the arcs meet without a line.
        if dist(centers[i], centers[(i + 1) % len(centers)]) > JOIN_TOLERANCE:
            following = arcs[(i + 1) % len(arcs)]
            a, b = _arc_point(piece, 1.0), _arc_point(following, 0.0)
            curves.append(Curve(_Line(a, b), plane))
    return Path(tuple(curves))


def _arc_point(curve: Curve, fraction: float) -> Point2D:
    form = curve._form
    assert isinstance(form, _Arc)
    angle = form.start + fraction * form.sweep
    x, y = form.center
    return x + form.radius * cos(angle), y + form.radius * sin(angle)


@overload
def regular_polygon(
    *,
    sides: int,
    circumradius: float,
    center: Point2D = (0.0, 0.0),
    rotation_deg: float = 0.0,
    plane: Plane = _XY,
) -> Path: ...
@overload
def regular_polygon(
    *,
    sides: int,
    inradius: float,
    center: Point2D = (0.0, 0.0),
    rotation_deg: float = 0.0,
    plane: Plane = _XY,
) -> Path: ...
def regular_polygon(
    *,
    sides: int,
    circumradius: float | None = None,
    inradius: float | None = None,
    center: Point2D = (0.0, 0.0),
    rotation_deg: float = 0.0,
    plane: Plane = _XY,
) -> Path:
    """Return the closed outline of a polygon with equal sides and angles.

    ``sides`` is at least 3. Give exactly one of ``circumradius``, from the
    centre to a corner, or ``inradius``, from the centre to the middle of a
    side; each is positive and finite. For a hexagon, ``inradius`` is half
    the width across flats. The first corner lies in the X direction of
    ``plane``, world XY by default, turned counterclockwise by
    ``rotation_deg`` about ``center``. The outline runs counterclockwise. Use
    ``profile(regular_polygon(...))`` to fill it.
    """
    if sides < 3:
        raise ValueError("a regular polygon needs at least 3 sides")
    if circumradius is not None and inradius is None:
        _positive("circumradius", circumradius)
        size = circumradius
    elif inradius is not None and circumradius is None:
        _positive("inradius", inradius)
        size = inradius / cos(pi / sides)
    else:
        raise TypeError("give exactly one of circumradius or inradius")
    x, y = center
    first = radians(rotation_deg)
    angles = [first + 2 * pi * i / sides for i in range(sides)]
    return polygon(
        [(x + size * cos(a), y + size * sin(a)) for a in angles], plane=plane
    )


def _loop(value: object) -> tuple[Curve, ...]:
    if isinstance(value, Curve):
        value = Path((value,))
    if not isinstance(value, Path):
        raise TypeError(
            f"profile boundaries are curves or paths, not {type(value).__name__}"
        )
    if not value.is_closed:
        raise ValueError("profile boundaries must be closed")
    return value.curves


def _profile_plane(loops: Sequence[Sequence[Curve]]) -> Plane:
    """The plane of the first curve that has one, else one fitted to the outer."""
    for loop in loops:
        for curve in loop:
            if curve._plane is not None:
                return curve._plane
    points: list[_Vector] = []
    for curve in loops[0]:
        form = curve._form
        if isinstance(form, _Spline):
            points.extend(form.poles[:-1])
        elif isinstance(form, _Line):
            points.append(form.a)
    normal = _newell(points)
    if hypot(*normal) == 0:
        raise ValueError("profile boundary encloses no area")
    return Plane.from_normal(origin=_xyz(points[0]), normal=_facing(normal))


def _on(curve: Curve, plane: Plane) -> _Form:
    """The curve's form in ``plane``'s coordinates, checking that it lies on it."""
    source = curve._plane
    if source == plane:
        return curve._form

    def world(p: _Vector) -> Point3D:
        return source.point(p[0], p[1]) if source is not None else _xyz(p)

    def at(p: _Vector) -> _Vector:
        w = world(p)
        offset = _dot(_sub(w, plane.origin), plane.normal)
        if abs(offset) > JOIN_TOLERANCE:
            raise ValueError(
                f"profile: a boundary curve lies {abs(offset):.3e} mm off the "
                "profile's plane; all boundaries must lie on one plane"
            )
        return _local(w, plane)

    for p in _controls(curve._form):
        at(p)
    turn = 1.0 if source is None or _dot(source.normal, plane.normal) > 0 else -1.0
    return _mapped(curve._form, at, turn)


def profile(outer: Curve | Path, /, *, holes: Iterable[Curve | Path] = ()) -> Profile:
    """Fill a closed, flat boundary and subtract any holes.

    ``outer`` and each hole is a closed ``Path`` or a single closed
    ``Curve`` such as a circle, each traversed in either direction. All lie
    on one plane, to 1e-7 mm: the plane of the first curve drawn on one,
    or else the plane through the outer boundary's world points, facing
    mostly along +X, +Y, or +Z. Each hole must lie strictly inside the
    outer boundary and apart from the others. Open, zero-area, or
    nonplanar boundaries and misplaced holes raise ``ValueError``.

    The result can be passed to ``extrude``, ``revolve``, ``sweep``, and
    ``loft``.
    """
    loops = [_loop(outer), *map(_loop, holes)]
    plane = _profile_plane(loops)
    forms = tuple(tuple(_on(curve, plane) for curve in loop) for loop in loops)
    return Profile(plane, _Drawn(forms))


def _placed_curve(curve: Curve, onto: Plane) -> Curve:
    if curve._plane is not None:
        return Curve(curve._form, _placed_plane(curve._plane, onto), curve._natives)
    form = curve._form

    def at(p: _Vector) -> _Vector:
        return onto.point(p[0], p[1], p[2])

    return Curve(_mapped(form, at, 1.0), None)


def _placed_plane(plane: Plane, onto: Plane) -> Plane:
    def turned(v: Point3D) -> Point3D:
        return _sub(onto.point(*v), onto.origin)

    return Plane(
        origin=onto.point(*plane.origin),
        x_dir=turned(plane.x_dir),
        y_dir=turned(plane.y_dir),
    )


def _place(item: "Curve | Path | Profile", onto: Plane) -> "Curve | Path | Profile":
    if isinstance(item, Curve):
        return _placed_curve(item, onto)
    if isinstance(item, Path):
        return Path(tuple(_placed_curve(c, onto) for c in item.curves))
    return Profile(_placed_plane(item.plane, onto), item._step, item._natives)


# Operations on profiles.


def offset(profile: Profile, /, *, distance: float) -> Profile:
    """Grow a profile by ``distance`` millimetres all round, or shrink it.

    A positive ``distance`` moves every boundary outward, away from the
    material, and rounds the corners it grows with arcs about them; holes
    get smaller. A negative ``distance`` moves the boundaries inward, and
    the profile's concave corners become arcs. Areas that grow into each
    other merge; a part narrower than twice a shrinking ``distance``
    disappears, and ``EmptyResultError`` is raised when nothing remains.
    SolidCore and springrep offset only boundaries of lines and arcs.
    """
    p = _require("offset", profile)
    if not isfinite(distance) or distance == 0:
        raise ValueError("offset: distance must be finite and nonzero")
    k = current()
    step = _Offset(p, float(distance))
    made = _made(k, step)
    if not made:
        raise EmptyResultError(f"offset: shrinking by {-distance:g} mm leaves nothing")
    return Profile(p.plane, step, {k.KERNEL: made})


def section(shape: Shape, plane: Plane, /) -> Profile | None:
    """Return the flat region where a plane cuts through a shape.

    The profile lies on ``plane``, in its coordinates, with a hole wherever
    the plane passes through a cavity. The plane is unlimited. A flat face
    that lies in the plane belongs to the section, so the plane through the
    top of a box gives the top face. ``None`` means that the plane misses
    the shape or only touches it at points or along lines.
    """
    k = same_kernel("section", (shape,))
    step = _Section(shape, plane)
    made = _made(k, step)
    return Profile(plane, step, {k.KERNEL: made}) if made else None


def corners(profile: Profile, /) -> tuple[Point2D, ...]:
    """Return the profile's sharp corners as points on its plane.

    A corner is where two boundary curves meet at an angle; where they
    meet smoothly there is none. The points are in the plane's
    coordinates, outer boundaries before their holes; pass any of them to
    ``fillet``.
    """
    p = _require("corners", profile)
    k = current()
    return tuple(
        (float(x), float(y)) for r in p._native_in(k) for x, y in k._profile_corners(r)
    )


def _fillet_profile(
    profile: Profile, chosen: Iterable[Sequence[float]], radius: float
) -> Profile:
    _positive("radius", radius)
    points = [tuple(map(float, c)) for c in chosen]
    if not points:
        raise ValueError("fillet needs at least one corner; none were given")
    if any(len(c) != 2 for c in points):
        raise ValueError("fillet corners are (x, y) points on the profile's plane")
    found = corners(profile)
    for c in points:
        if not any(_near(c, corner) for corner in found):
            raise ValueError(f"fillet: {_point_text(c)} is not a corner of the profile")
    k = current()
    step = _Filleted(profile, tuple(_pair(c) for c in points), float(radius))
    return Profile(profile.plane, step, {k.KERNEL: _made(k, step)})
