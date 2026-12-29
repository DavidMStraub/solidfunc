"""Solid construction, transformations, measurements, and STEP export."""

from math import isfinite, radians
from os import PathLike
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, TypeAlias, overload

from ._kernel import current
from ._shape import Shape, same_kernel

if TYPE_CHECKING:
    from ._curves import Profile

Point3D: TypeAlias = tuple[float, float, float]


class Bounds(NamedTuple):
    """World-axis-aligned bounds in millimetres; unpacks as ``(min, max)``."""

    min: Point3D
    max: Point3D

    @property
    def size(self) -> Point3D:
        """Return the extent along X, Y, and Z."""
        (x0, y0, z0), (x1, y1, z1) = self
        return x1 - x0, y1 - y0, z1 - z0

    @property
    def center(self) -> Point3D:
        """Return the midpoint of the box."""
        (x0, y0, z0), (x1, y1, z1) = self
        return (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2


def _positive(name: str, value: float) -> None:
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and greater than zero")


def box(*, size_x: float, size_y: float, size_z: float) -> Shape:
    """Construct a box centred on the Z axis with its base at z = 0.

    ``size_x``, ``size_y``, and ``size_z`` are the positive, finite dimensions
    along X, Y, and Z in millimetres. The box spans ``±size_x / 2`` and
    ``±size_y / 2`` and rises from z = 0 to ``size_z``, matching ``cylinder``.
    Place it with ``translate`` or ``place``.
    """
    for name, value in (("size_x", size_x), ("size_y", size_y), ("size_z", size_z)):
        _positive(name, value)
    k = current()
    return Shape(k, k._box((-size_x / 2, -size_y / 2, 0.0), (size_x, size_y, size_z)))


def _radius(
    radius: float | None,
    diameter: float | None,
    *,
    prefix: str = "",
    allow_zero: bool = False,
) -> float:
    radius_name, diameter_name = f"{prefix}radius", f"{prefix}diameter"
    if (radius is None) == (diameter is None):
        raise ValueError(f"supply exactly one of {radius_name} and {diameter_name}")
    name, value = (
        (radius_name, radius) if radius is not None else (diameter_name, diameter)
    )
    assert value is not None
    if allow_zero:
        if not isfinite(value) or value < 0:
            raise ValueError(f"{name} must be finite and at least zero")
    else:
        _positive(name, value)
    return value if radius is not None else value / 2


@overload
def cylinder(*, radius: float, height: float) -> Shape: ...
@overload
def cylinder(*, diameter: float, height: float) -> Shape: ...
def cylinder(
    *, radius: float | None = None, diameter: float | None = None, height: float
) -> Shape:
    """Construct a cylinder on the Z axis with its base centre at the origin.

    Give exactly one of ``radius`` or ``diameter`` for the circular faces.
    ``height`` is the distance between them. All are positive and finite,
    in millimetres. The cylinder rises from z = 0 to ``height``. Place it
    with ``translate`` or ``place``.
    """
    size = _radius(radius, diameter)
    _positive("height", height)
    k = current()
    return Shape(k, k._cylinder((0.0, 0.0, 0.0), size, height))


@overload
def sphere(*, radius: float) -> Shape: ...
@overload
def sphere(*, diameter: float) -> Shape: ...
def sphere(*, radius: float | None = None, diameter: float | None = None) -> Shape:
    """Construct a sphere on the Z axis resting on z = 0.

    Give exactly one of ``radius`` or ``diameter``, positive and finite, in
    millimetres. Like the other primitives, the sphere is centred in X and Y
    with its base at z = 0, so its centre is at z = ``radius``. Place it with
    ``translate`` or ``place``.
    """
    size = _radius(radius, diameter)
    k = current()
    return Shape(k, k._sphere((0.0, 0.0, size), size))


@overload
def cone(*, base_radius: float, top_radius: float, height: float) -> Shape: ...
@overload
def cone(*, base_diameter: float, top_diameter: float, height: float) -> Shape: ...
def cone(
    *,
    base_radius: float | None = None,
    base_diameter: float | None = None,
    top_radius: float | None = None,
    top_diameter: float | None = None,
    height: float,
) -> Shape:
    """Construct a cone or frustum on the Z axis with its base centre at the origin.

    Give the base as exactly one of ``base_radius`` or ``base_diameter``, and
    the top as exactly one of ``top_radius`` or ``top_diameter``, in
    millimetres. The base is positive. The top is zero for a pointed cone and
    may be larger than the base, but not equal to it; use ``cylinder`` for
    that. The cone rises from z = 0 to ``height``.
    """
    base = _radius(base_radius, base_diameter, prefix="base_")
    top = _radius(top_radius, top_diameter, prefix="top_", allow_zero=True)
    _positive("height", height)
    if top == base:
        raise ValueError("top and base are equal; use cylinder() instead")
    k = current()
    return Shape(k, k._cone((0.0, 0.0, 0.0), base, top, height))


def torus(*, major_radius: float, minor_radius: float) -> Shape:
    """Construct a ring torus around the Z axis resting on z = 0.

    ``major_radius`` is the distance from the Z axis to the centre of the
    tube, and ``minor_radius`` the tube's radius, in millimetres. Both are
    positive and finite, and the minor radius is smaller than the major one.
    The torus is centred in X and Y and rises from z = 0 to
    ``2 * minor_radius``.
    """
    _positive("major_radius", major_radius)
    _positive("minor_radius", minor_radius)
    if minor_radius >= major_radius:
        raise ValueError("minor_radius must be smaller than major_radius")
    k = current()
    return Shape(k, k._torus((0.0, 0.0, minor_radius), major_radius, minor_radius))


@overload
def union(shape: Shape, /, *shapes: Shape) -> Shape: ...
@overload
def union(shape: "Profile", /, *shapes: "Profile") -> "Profile": ...
def union(shape: "Shape | Profile", /, *shapes: "Shape | Profile") -> "Shape | Profile":
    """Return the material in any operand, preserving all inputs.

    Takes one or more shapes, or one or more profiles on one plane. So
    ``union(*parts)`` combines a whole list of shapes in one kernel
    operation. Disconnected regions are kept together in one value.
    ``left + right`` unites two shapes or two profiles.
    """
    if not isinstance(shape, Shape):
        from ._curves import _combined, _require

        result = _require("union", shape)
        for other in shapes:
            united = _combined("union", result, other)
            assert united is not None  # a union of nonempty profiles is never empty
            result = united
        return result
    k = same_kernel("union", (shape, *shapes))
    natives = [_shape("union", s)._native for s in shapes]
    if len(natives) == 1:
        return Shape(k, k._union(shape._native, natives[0]))
    return Shape(k, k._union_all([shape._native, *natives]))


def _shape(operation: str, value: object) -> Shape:
    if not isinstance(value, Shape):
        raise TypeError(f"{operation} takes shapes, not {type(value).__name__}")
    return value


@overload
def intersection(left: Shape, right: Shape, /) -> Shape | None: ...
@overload
def intersection(left: "Profile", right: "Profile", /) -> "Profile | None": ...
def intersection(
    left: "Shape | Profile", right: "Shape | Profile", /
) -> "Shape | Profile | None":
    """Return the material shared by ``left`` and ``right``: two shapes, or two
    profiles on one plane.

    Return ``None`` when they share no material. Both inputs are
    preserved. The ``&`` operator does the same but raises
    ``EmptyResultError`` instead of returning ``None``.
    """
    if not isinstance(left, Shape):
        from ._curves import _combined

        return _combined("intersection", left, right)
    other = _shape("intersection", right)
    k = same_kernel("intersection", (left, other))
    result = k._intersection(left._native, other._native)
    return None if result is None else Shape(k, result)


@overload
def difference(left: Shape, right: Shape, /) -> Shape | None: ...
@overload
def difference(left: "Profile", right: "Profile", /) -> "Profile | None": ...
def difference(
    left: "Shape | Profile", right: "Shape | Profile", /
) -> "Shape | Profile | None":
    """Subtract ``right`` from ``left``: two shapes, or two profiles on one plane.

    Return ``None`` when no material remains. Both inputs are preserved, and
    disconnected remaining regions are kept together in one value. The
    ``-`` operator does the same but raises ``EmptyResultError`` instead of
    returning ``None``.
    """
    if not isinstance(left, Shape):
        from ._curves import _combined

        return _combined("difference", left, right)
    other = _shape("difference", right)
    k = same_kernel("difference", (left, other))
    result = k._difference(left._native, other._native)
    return None if result is None else Shape(k, result)


def volume(shape: Shape, *, relative_tolerance: float = 1e-9) -> float:
    """Return the volume of ``shape`` in cubic millimetres.

    ``relative_tolerance`` is a positive, finite, dimensionless tolerance
    requested for the kernel's volume integration.
    """
    _positive("relative_tolerance", relative_tolerance)
    return same_kernel("volume", (shape,))._volume(shape._native, relative_tolerance)


def area(shape: Shape, *, relative_tolerance: float = 1e-9) -> float:
    """Return the surface area of ``shape`` in square millimetres.

    The area of every face is counted once. ``relative_tolerance`` is a
    positive, finite, dimensionless tolerance requested for the kernel's
    integration.
    """
    _positive("relative_tolerance", relative_tolerance)
    return same_kernel("area", (shape,))._area(shape._native, relative_tolerance)


def centroid(shape: Shape, *, relative_tolerance: float = 1e-9) -> Point3D:
    """Return the centroid of the volume of ``shape`` in world millimetres.

    This is the centre of mass at uniform density. ``relative_tolerance``
    is a positive, finite, dimensionless tolerance requested for the
    kernel's integration.
    """
    _positive("relative_tolerance", relative_tolerance)
    k = same_kernel("centroid", (shape,))
    x, y, z = k._centroid(shape._native, relative_tolerance)
    return x, y, z


def distance(left: Shape, right: Shape, /) -> float:
    """Return the shortest distance between two shapes in millimetres.

    It is zero if they touch or share material, even if one lies entirely inside
    the other's material. For a part in a cavity or a hole it is the distance to the
    nearest wall. If a kernel can't find the closest points, it raises
    ``KernelError``.
    """
    k = same_kernel("distance", (left, right))
    return k._distance(left._native, right._native)


def translate(shape: Shape, *, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> Shape:
    """Return a translated copy of ``shape``.

    ``x``, ``y``, and ``z`` are signed offsets in millimetres along the
    world axes. Each defaults to zero and must be finite.
    """
    k = same_kernel("translate", (shape,))
    return Shape(k, k._translate(shape._native, (x, y, z)))


def rotate(
    shape: Shape,
    *,
    axis_direction: Point3D,
    angle_deg: float,
    axis_origin: Point3D = (0.0, 0.0, 0.0),
) -> Shape:
    """Return a rotated copy of ``shape``.

    ``axis_direction`` is a finite, nonzero (x, y, z) direction vector. It need not
    have unit length. ``axis_origin`` is a point on the rotation axis, in
    millimetres, and defaults to the world origin. ``angle_deg`` is a finite
    angle in degrees. Positive angles follow the right-hand rule.
    """
    k = same_kernel("rotate", (shape,))
    angle = radians(angle_deg)
    return Shape(k, k._rotate(shape._native, axis_origin, axis_direction, angle))


def mirror(
    shape: Shape,
    *,
    normal: Point3D,
    origin: Point3D = (0.0, 0.0, 0.0),
) -> Shape:
    """Reflect a shape across the plane through ``origin`` normal to ``normal``.

    ``origin`` is a point in world millimetres. ``normal`` is a finite,
    nonzero direction vector and need not have unit length.
    """
    k = same_kernel("mirror", (shape,))
    return Shape(k, k._mirror(shape._native, origin, normal))


def bounds(shape: Shape) -> Bounds:
    """Return the world-axis-aligned bounds of ``shape`` in millimetres.

    The result unpacks as ``(min, max)``, each corner an (x, y, z) tuple, and
    also provides ``size`` and ``center``.
    """
    # PyO3 converts Rust arrays to lists; expose tuples consistently in Python.
    lower, upper = same_kernel("bounds", (shape,))._bounds(shape._native)
    return Bounds((lower[0], lower[1], lower[2]), (upper[0], upper[1], upper[2]))


def export_step(shape: Shape, path: str | PathLike[str], *, name: str = "Part") -> None:
    """Write a shape as STEP AP242, preserving its geometry and placement.

    ``shape`` is the solid to export. ``path`` is a string or path object.
    An existing file is overwritten. ``name`` labels the solid in the file.
    Length units are millimetres.
    Geometry conversion completes before the output file is opened.
    """
    destination = Path(path)
    k = same_kernel("export_step", (shape,))
    text = k._step_text(shape._native, destination.name, name)
    destination.write_text(text, encoding="utf-8", newline="\n")


def import_step(path: str | PathLike[str], /) -> Shape:
    """Read a STEP file and merge all of its solids into one shape.

    Part identity is not kept: every solid occurrence is placed in world
    millimetres and united. ``path`` is a string or path object. Reader or
    conversion failures raise ``KernelError``. Filesystem errors propagate
    as ``OSError`` subclasses.
    """
    text = Path(path).read_bytes().decode("latin-1")
    k = current()
    return Shape(k, k._import_step(text))
