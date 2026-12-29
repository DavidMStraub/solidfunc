"""Inspect a shape and apply finishing operations to its topology."""

from collections.abc import Iterable
from typing import Any, Literal, cast, overload

from ._api import _positive
from ._backend import Kernel
from ._curves import Point2D, Profile, _fillet_profile
from ._shape import Edge, Face, Shape, Vertex, same_kernel


def edges(scope: Shape | Face, /) -> tuple[Edge, ...]:
    """Return read-only edges of a shape or of one face.

    A face query includes outer and hole boundaries and returns each
    edge once, including seams shared by two uses on the same face.

    ``kind`` names how the edge's curve is stored (an ``EdgeKind`` such as
    ``"line"`` or ``"circle"``). ``start`` and ``end`` are the edge's
    endpoints in world millimetres, in the edge's own direction; they are
    equal for a closed edge such as a full circle. Line edges provide
    ``line_direction``, the unit vector from ``start`` to ``end``; its sign
    follows the edge's direction, so test ``abs(d[2]) == 1`` for an edge
    parallel to Z. Axis-aligned directions are exact. Circular edges,
    including arcs, provide ``circle_center`` and ``circle_radius`` in world
    millimetres. Kind-specific attributes are ``None`` for other edges.
    ``length`` is the trimmed edge length in millimetres. References
    belong to this exact shape instance.
    """
    if isinstance(scope, Face):
        k = scope._kernel
        return tuple(Edge(k, e) for e in k._face_edges(scope._native))
    k = same_kernel("edges", (scope,))
    return tuple(Edge(k, e) for e in k._edges(scope._native))


def faces(scope: Shape | Edge, /) -> tuple[Face, ...]:
    """Return read-only faces of a shape or the unique faces incident to an edge.

    ``kind`` names how the face's surface is stored (a ``FaceKind`` such as
    ``"plane"`` or ``"cylinder"``). A round on a straight edge reports
    ``"cylinder"``, and the corner where three rounds meet reports
    ``"sphere"``. Surfaces built by ``revolve``, ``loft``, or ``sweep`` are
    often stored as ``"spline"`` even when their shape is a cone or sphere.
    ``area`` is in square millimetres and ``centroid`` is the area centroid
    in world millimetres. ``planar_normal`` is the outward unit vector for
    a planar face and ``None`` for a nonplanar face. References belong to
    this exact shape instance.
    """
    if isinstance(scope, Edge):
        k = scope._kernel
        return tuple(Face(k, f) for f in k._edge_faces(scope._native))
    k = same_kernel("faces", (scope,))
    return tuple(Face(k, f) for f in k._faces(scope._native))


def vertices(scope: Shape | Face | Edge, /) -> tuple[Vertex, ...]:
    """Return unique topological vertices in the given scope.

    A face includes vertices on hole boundaries. A closed edge whose
    endpoints share one vertex returns it once. Each vertex exposes its
    world XYZ coordinates in millimetres via ``point``.
    """
    if isinstance(scope, Face):
        k = scope._kernel
        return tuple(Vertex(k, v) for v in k._face_vertices(scope._native))
    if isinstance(scope, Edge):
        k = scope._kernel
        return tuple(Vertex(k, v) for v in k._edge_vertices(scope._native))
    k = same_kernel("vertices", (scope,))
    return tuple(Vertex(k, v) for v in k._vertices(scope._native))


def _some_edges(operation: str, kernel: Kernel, edges: Iterable[Edge]) -> list[Any]:
    selected = list(edges)
    if not selected:
        raise ValueError(f"{operation} needs at least one edge; none were given")
    return _natives(operation, kernel, selected, Edge)


def _natives(
    operation: str, kernel: Kernel, references: list[Any], kind: type[Face | Edge]
) -> list[Any]:
    """The native references, which must come from a shape on ``kernel``."""
    for reference in references:
        if not isinstance(reference, kind):
            raise TypeError(
                f"{operation} takes {kind.__name__.lower()}s, "
                f"not {type(reference).__name__}"
            )
        if reference._kernel is not kernel:
            raise ValueError(
                f"{operation} {kind.__name__.lower()}s must belong to this shape; "
                "this one comes from a shape on another kernel"
            )
    return [reference._native for reference in references]


# The kernel refuses offsets beyond this distance.
_MAX_THICKNESS = 1e6


@overload
def fillet(shape: Shape, edges: Iterable[Edge], /, *, radius: float) -> Shape: ...
@overload
def fillet(
    shape: Profile, corners: Iterable[Point2D], /, *, radius: float
) -> Profile: ...
def fillet(
    shape: Shape | Profile,
    edges: Iterable[Edge] | Iterable[Point2D],
    /,
    *,
    radius: float,
) -> Shape | Profile:
    """Round the selected edges of a shape, or corners of a profile, with a
    constant radius.

    For a shape, ``edges`` must contain distinct references obtained from
    this exact ``shape``. For a profile, give corner points from
    ``corners(profile)``; each becomes an arc tangent to both curves that
    meet there. ``radius`` is positive, finite, and in millimetres. The
    kernel may refuse a radius that does not fit the geometry. On a
    profile, SolidCore rounds corners between straight lines only and
    raises ``KernelError`` for others.
    """
    if isinstance(shape, Profile):
        return _fillet_profile(shape, cast("Iterable[Point2D]", edges), radius)
    _positive("radius", radius)
    k = same_kernel("fillet", (shape,))
    chosen = _some_edges("fillet", k, cast("Iterable[Edge]", edges))
    return Shape(k, k._fillet(shape._native, chosen, radius))


def shell(
    shape: Shape,
    open_faces: Iterable[Face],
    /,
    *,
    thickness: float,
    side: Literal["inward", "outward"] = "inward",
) -> Shape:
    """Hollow a copy of ``shape`` into a wall of constant thickness.

    ``open_faces`` are removed to open the shell, and must be references
    from this exact ``shape``; with none, the result is closed around an
    inner void. ``thickness`` is positive, finite, and in millimetres.
    ``side`` puts the wall inside the original surfaces (``"inward"``,
    keeping the outer size) or outside them (``"outward"``). The kernel may
    refuse a wall that does not fit the geometry.
    """
    _positive("thickness", thickness)
    if thickness > _MAX_THICKNESS:
        raise ValueError(f"thickness must be at most {_MAX_THICKNESS:g} mm")
    if side not in ("inward", "outward"):
        raise ValueError('side must be "inward" or "outward"')
    signed = -thickness if side == "inward" else thickness
    k = same_kernel("shell", (shape,))
    faces = _natives("shell", k, list(open_faces), Face)
    return Shape(k, k._shell(shape._native, faces, signed))


def chamfer(shape: Shape, edges: Iterable[Edge], /, *, setback: float) -> Shape:
    """Bevel the selected edges of a copy using equal setbacks.

    ``edges`` must contain distinct references from this exact ``shape``.
    ``setback`` is the setback along each adjacent face in millimetres.
    It must be positive and finite. The kernel may refuse a setback that
    does not fit the geometry.
    """
    _positive("setback", setback)
    k = same_kernel("chamfer", (shape,))
    chosen = _some_edges("chamfer", k, edges)
    return Shape(k, k._chamfer(shape._native, chosen, setback))
