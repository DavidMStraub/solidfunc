"""Build solids from profiles, and place shapes, curves, and profiles."""

from collections.abc import Iterable
from itertools import product
from math import isfinite, radians
from typing import overload

from ._api import Point3D, bounds, box, difference, intersection
from ._backend import Kernel, NativeProfile, NativeShape
from ._curves import JOIN_TOLERANCE, Curve, Path, Profile, _dot, _place, _sub
from ._frame import Plane, _plane_tuple
from ._kernel import current, kernel
from ._shape import Shape, same_kernel


def _require_profile(operation: str, value: object) -> Profile:
    if not isinstance(value, Profile):
        hint = (
            " Fill a closed boundary with profile(...) first."
            if isinstance(value, Curve | Path)
            else ""
        )
        raise TypeError(
            f"{operation} requires a Profile, not {type(value).__name__}.{hint}"
        )
    return value


def _one_region(profile: Profile, k: Kernel) -> NativeProfile:
    regions = profile._native_in(k)
    if len(regions) > 1:
        raise ValueError(
            f"loft sections must each be one region; this one has {len(regions)}"
        )
    return regions[0]


def _path(operation: str, value: object) -> Path:
    if isinstance(value, Curve):
        return Path((value,))
    if isinstance(value, Path):
        return value
    raise TypeError(f"{operation} takes a curve or path, not {type(value).__name__}")


def extrude(profile: Profile, *, distance: float, twist_deg: float = 0.0) -> Shape:
    """Return a solid by sweeping a profile along its plane's normal.

    ``distance`` is a finite, nonzero signed distance in millimetres.
    Positive follows the normal of the profile's plane, negative goes the
    other way. ``twist_deg`` turns the profile on the way about the normal
    through the origin of its plane, by that many degrees over the whole
    distance, following the right-hand rule about the normal. The solid is
    built on the current kernel. Passing a curve or path instead of a
    ``Profile`` raises ``TypeError``.
    """
    p = _require_profile("extrude", profile)
    if not isfinite(twist_deg):
        raise ValueError("extrude: twist_deg must be finite")
    if twist_deg:
        if not isfinite(distance) or distance == 0:
            raise ValueError("distance must be finite and nonzero")
        turns = twist_deg / 360
        return _helical(p, p.plane.origin, p.plane.normal, distance / turns, turns)
    k = current()
    plane = _plane_tuple(p.plane)
    return _united(k, [k._extrude(r, distance, plane) for r in p._native_in(k)])


def _united(k: Kernel, solids: list[NativeShape]) -> Shape:
    """One shape of the solids built from a profile's regions."""
    return Shape(k, solids[0] if len(solids) == 1 else k._union_all(solids))


def revolve(
    profile: Profile,
    *,
    axis_direction: Point3D,
    axis_origin: Point3D = (0.0, 0.0, 0.0),
    angle_deg: float = 360.0,
) -> Shape:
    """Revolve a profile into a capped solid.

    The axis passes through the world point ``axis_origin`` in the world
    direction ``axis_direction`` and must lie in the profile's plane.
    ``angle_deg`` is in (0, 360] degrees and follows the right-hand rule.
    The profile must lie on one side of the axis, and its boundary may
    touch the axis. Holes in the profile become channels in the solid.
    """
    p = _require_profile("revolve", profile)
    k = current()
    plane, angle = _plane_tuple(p.plane), radians(angle_deg)
    return _united(
        k,
        [
            k._revolve(r, plane, axis_origin, axis_direction, angle)
            for r in p._native_in(k)
        ],
    )


def loft(sections: Iterable[Profile | Curve | Path], /, *, degree: int = 1) -> Shape:
    """Return a capped solid through successive sections.

    Supply profiles, whose boundaries are matched automatically, or closed
    flat curves and paths, not both. Paths must already correspond: the
    same number of curves, in the same traversal order, with corresponding
    starts. Each section must enclose one flat region without holes; a path
    that crosses itself raises ``ValueError``. ``degree`` is the polynomial
    degree in the direction through the sections (1 to 3). Supply at least
    two sections and more sections than the degree.
    """
    items = list(sections)
    profiles = [item for item in items if isinstance(item, Profile)]
    if profiles and len(profiles) < len(items):
        raise ValueError("loft sections must be all profiles, or all curves and paths")
    k = current()
    if profiles:
        pairs = [(_one_region(p, k), _plane_tuple(p.plane)) for p in profiles]
        return Shape(k, k._loft(pairs, degree))
    paths = [_path("loft", item)._spatial(k) for item in items]
    return Shape(k, k._loft_paths(paths, degree))


def sweep(profile: Profile, path: Path | Curve, /) -> Shape:
    """Carry a profile along a path to form a solid.

    The profile's plane must pass through the start of ``path`` (to 1e-6
    mm), with its normal along the path's starting tangent; draw the
    profile on ``Plane.from_normal(origin=path.point_at(0),
    normal=path.tangent_at(0))``. The section turns with the path, and holes
    in the profile stay open along it. Straight segments meet at mitres at
    sharp polyline corners; an arc must join its neighbours smoothly. The
    kernel can reject paths whose corners or curvature make the sweep
    intersect itself.
    """
    p = _require_profile("sweep", profile)
    route = _path("sweep", path)
    start = route.curves[0].start
    plane = p.plane
    offset = _dot(_sub(start, plane.origin), plane.normal)
    if abs(offset) > 1e-6:
        raise ValueError(
            f"sweep: the path starts {abs(offset):.3e} mm off the profile's plane; "
            "draw the profile on a plane through the start of the path"
        )
    (sx, sy, sz), (nx, ny, nz) = start, plane.normal
    moved = p._moved((sx - offset * nx, sy - offset * ny, sz - offset * nz))
    k = current()
    frame, spine = _plane_tuple(moved.plane), route._spatial(k)
    return _united(k, [k._sweep(r, frame, spine) for r in moved._native_in(k)])


def sweep_helix(
    profile: Profile,
    *,
    axis_direction: Point3D,
    axis_origin: Point3D = (0.0, 0.0, 0.0),
    pitch: float,
    turns: float,
    left_handed: bool = False,
) -> Shape:
    """Turn a profile about an axis while it moves along it, to form a solid.

    The axis passes through the world point ``axis_origin`` in the world
    direction ``axis_direction``, and the profile moves in that direction.
    ``pitch`` is the positive distance in millimetres that it covers in one
    turn, and ``turns`` the positive number of turns, which need not be
    whole. The helix is right-handed unless ``left_handed``.

    The profile's plane must contain the axis, for a spring or a thread, or
    be at right angles to it, for a twisted bar. A profile beside the axis
    must stay on one side of it, and must not be so tall that its turns
    overlap. The kernel can also refuse one that touches the axis or its own
    next turn.
    """
    p = _require_profile("sweep_helix", profile)
    if not (isfinite(pitch) and pitch > 0 and isfinite(turns) and turns > 0):
        raise ValueError("sweep_helix: pitch and turns must be positive and finite")
    axis = Plane.from_normal(origin=axis_origin, normal=axis_direction)
    normal = p.plane.normal
    leaning = abs(_dot(normal, axis.normal))
    offset = abs(_dot(_sub(axis.origin, p.plane.origin), normal))
    if leaning < 1 - 1e-9 and (leaning > 1e-9 or offset > 1e-6):
        raise ValueError(
            "sweep_helix: the profile's plane must contain the axis or be at right "
            "angles to it"
        )
    sense = -1.0 if left_handed else 1.0
    return _helical(p, axis.origin, axis.normal, sense * pitch, sense * turns)


def _helical(
    p: Profile, origin: Point3D, axis: Point3D, pitch: float, turns: float
) -> Shape:
    """Turn a profile about a unit axis, by the right-hand rule or, for negative
    ``turns``, against it, while it moves ``pitch * turns`` along the axis."""
    if turns < 0:
        x, y, z = axis
        # Seen along the reversed axis the turn and the way both change sign, so the
        # pitch does not.
        axis, turns = (-x, -y, -z), -turns
    k, plane = current(), _plane_tuple(p.plane)
    return _united(
        k,
        [k._sweep_helix(r, plane, origin, axis, pitch, turns) for r in p._native_in(k)],
    )


@overload
def place(item: Shape, onto: Plane, /) -> Shape: ...
@overload
def place(item: Curve, onto: Plane, /) -> Curve: ...
@overload
def place(item: Path, onto: Plane, /) -> Path: ...
@overload
def place(item: Profile, onto: Plane, /) -> Profile: ...
def place(
    item: Shape | Curve | Path | Profile, onto: Plane, /
) -> Shape | Curve | Path | Profile:
    """Carry a shape, curve, path, or profile from world XY onto ``onto``.

    The world origin moves to ``onto.origin`` and the world X, Y, and Z
    axes turn onto the plane's X direction, Y direction, and normal. A
    primitive built at the origin therefore lands centred on the plane with
    its base on it, for example ``place(stud, Plane.from_face(top))``, and a
    profile drawn on world XY lands on the plane. The result has the type of
    the input, and arcs stay exact. A shape stays on its kernel.
    """
    if isinstance(item, Curve | Path | Profile):
        return _place(item, onto)
    k = same_kernel("place", (item,))
    frame = onto.origin, onto.x_dir, onto.y_dir, onto.normal
    return Shape(k, k._place(item._native, *frame))


def split(shape: Shape, plane: Plane, /) -> tuple[Shape | None, Shape | None]:
    """Cut a shape in two along a plane, preserving the input.

    Return ``(above, below)``: the material on the side that the plane's normal
    points to, and the material on the other side. A side without material is
    ``None``, so a plane that misses the shape or only touches it gives the whole
    shape and ``None``. Disconnected regions on one side are kept together
    in one value. The plane is unlimited; its X and Y directions don't matter.
    """
    same_kernel("split", (shape,))
    lower, upper = bounds(shape)
    corners = [
        _sub(corner, plane.origin)
        for corner in product(*zip(lower, upper, strict=True))
    ]
    # How far the bounds reach along the plane's X, Y, and normal.
    (x0, x1), (y0, y1), (z0, z1) = (
        (min(reach), max(reach))
        for reach in (
            [_dot(corner, direction) for corner in corners]
            for direction in (plane.x_dir, plane.y_dir, plane.normal)
        )
    )
    if z1 <= JOIN_TOLERANCE:
        return None, shape
    if z0 >= -JOIN_TOLERANCE:
        return shape, None
    # A box on the plane that holds everything above it, with room to spare so that
    # only its base meets the shape.
    margin = max(x1 - x0, y1 - y0, z1 - z0)
    with kernel(shape.kernel):
        block = box(
            size_x=x1 - x0 + margin, size_y=y1 - y0 + margin, size_z=z1 + margin
        )
    above = place(block, plane.offset(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
    return intersection(shape, above), difference(shape, above)
