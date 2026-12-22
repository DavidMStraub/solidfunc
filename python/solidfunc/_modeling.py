"""Build solids from profiles, and place shapes, curves, and profiles."""

from collections.abc import Iterable
from math import radians
from typing import overload

from ._api import Point3D
from ._backend import Kernel, NativeProfile, NativeShape
from ._curves import Curve, Path, Profile, _dot, _place, _sub
from ._frame import Plane, _plane_tuple
from ._kernel import current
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


def extrude(profile: Profile, *, distance: float) -> Shape:
    """Return a solid by sweeping a profile along its plane's normal.

    ``distance`` is a finite, nonzero signed distance in millimetres.
    Positive follows the normal of the profile's plane, negative goes the
    other way. The solid is built on the current kernel. Passing a curve or
    path instead of a ``Profile`` raises ``TypeError``.
    """
    p = _require_profile("extrude", profile)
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
    """Revolve a single-boundary profile into a capped solid.

    The axis passes through the world point ``axis_origin`` in the world
    direction ``axis_direction`` and must lie in the profile's plane.
    ``angle_deg`` is in (0, 360] degrees and follows the right-hand rule.
    The profile must lie on one side of the axis, and its boundary may
    touch the axis.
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
