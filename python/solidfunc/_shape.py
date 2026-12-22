"""Shapes, faces, edges, and vertices, each tied to the kernel that built it."""

from collections.abc import Container, Iterable, Sequence
from typing import TYPE_CHECKING, Any, cast, final

from ._backend import Kernel, NativeEdge, NativeFace, NativeShape, NativeVertex
from ._errors import EmptyResultError
from ._kernel import KernelName
from ._kinds import EdgeKind, FaceKind

if TYPE_CHECKING:
    from ._interface import ShapeDict

Point3D = tuple[float, float, float]


@final
class Shape:
    """An opaque solid B-rep; construct it with solidfunc's functions.

    It can hold disconnected regions. ``kernel`` names the kernel that built
    it, and every operation on it runs there.
    """

    __slots__ = ("_kernel", "_native")

    def __init__(self, kernel: Kernel, native: NativeShape) -> None:
        self._kernel = kernel
        self._native = native

    @property
    def kernel(self) -> KernelName:
        """The name of the kernel that built this shape."""
        return cast(KernelName, self._kernel.KERNEL)

    def __add__(self, other: object, /) -> "Shape":
        if not isinstance(other, Shape):
            return NotImplemented
        k = same_kernel("union", (self, other))
        return Shape(k, k._union(self._native, other._native))

    def __sub__(self, other: object, /) -> "Shape":
        """Subtract like ``difference``, but raise ``EmptyResultError`` when no
        material remains, so chained subtraction never yields ``None``."""
        if not isinstance(other, Shape):
            return NotImplemented
        k = same_kernel("difference", (self, other))
        result = k._difference(self._native, other._native)
        if result is None:
            raise EmptyResultError(
                "subtraction removed all material; use difference() to receive "
                "None instead"
            )
        return Shape(k, result)

    def __and__(self, other: object, /) -> "Shape":
        """Intersect like ``intersection``, but raise ``EmptyResultError`` when
        the operands share no material."""
        if not isinstance(other, Shape):
            return NotImplemented
        k = same_kernel("intersection", (self, other))
        result = k._intersection(self._native, other._native)
        if result is None:
            raise EmptyResultError(
                "intersection found no shared material; use intersection() to "
                "receive None instead"
            )
        return Shape(k, result)

    def __repr__(self) -> str:
        return repr(self._native)

    def __cad_interface__(self, *, accept: Sequence[str] | None = None) -> "ShapeDict":
        """The ``__cad_interface__`` protocol: this shape as STEP."""
        from ._interface import _cad_interface

        return _cad_interface(self, accept)

    def _repr_mimebundle_(
        self,
        include: Container[str] | None = None,
        exclude: Container[str] | None = None,
    ) -> dict[str, str]:
        from ._display import mimebundle

        return mimebundle(self, include, exclude)


def same_kernel(operation: str, shapes: Iterable[object]) -> Kernel:
    """The kernel of the given shapes, which must all have been built on it."""
    kernels: list[Kernel] = []
    for shape in shapes:
        if not isinstance(shape, Shape):
            raise TypeError(f"{operation} takes shapes, not {type(shape).__name__}")
        kernels.append(shape._kernel)
    if any(k is not kernels[0] for k in kernels):
        names = ", ".join(sorted({k.KERNEL for k in kernels}))
        raise ValueError(
            f"{operation}: the shapes come from different kernels ({names}); "
            "move one with convert(shape, kernel=...)"
        )
    return kernels[0]


class _Reference:
    """A face, edge, or vertex of one shape instance."""

    __slots__ = ("_kernel", "_native")
    _native: Any

    def __init__(self, kernel: Kernel, native: Any) -> None:
        self._kernel = kernel
        self._native = native

    def __eq__(self, other: object) -> bool:
        return (
            type(other) is type(self)
            and isinstance(other, _Reference)
            and other._kernel is self._kernel
            and bool(self._native == other._native)
        )

    def __hash__(self) -> int:
        return hash(self._native)

    def __repr__(self) -> str:
        return repr(self._native)


@final
class Face(_Reference):
    """A face of a shape. Get faces with ``faces()``."""

    __slots__ = ()
    _native: NativeFace

    @property
    def kind(self) -> FaceKind:
        """How the face's surface is stored, such as ``"plane"``."""
        return self._native.kind

    @property
    def area(self) -> float:
        """The face's area in square millimetres."""
        return self._native.area

    @property
    def centroid(self) -> Point3D:
        """The face's area centroid in world millimetres."""
        return self._native.centroid

    @property
    def planar_normal(self) -> Point3D | None:
        """The outward unit normal of a planar face, else ``None``."""
        return self._native.planar_normal


@final
class Edge(_Reference):
    """An edge of a shape. Get edges with ``edges()``."""

    __slots__ = ()
    _native: NativeEdge

    @property
    def kind(self) -> EdgeKind:
        """How the edge's curve is stored, such as ``"line"``."""
        return self._native.kind

    @property
    def start(self) -> Point3D:
        """The world point where the edge starts, in its own direction."""
        return self._native.start

    @property
    def end(self) -> Point3D:
        """The world point where the edge ends."""
        return self._native.end

    @property
    def line_direction(self) -> Point3D | None:
        """The unit direction from start to end of a line edge, else ``None``."""
        return self._native.line_direction

    @property
    def circle_center(self) -> Point3D | None:
        """The centre of a circular edge, else ``None``."""
        return self._native.circle_center

    @property
    def circle_radius(self) -> float | None:
        """The radius of a circular edge, else ``None``."""
        return self._native.circle_radius

    @property
    def length(self) -> float:
        """The trimmed edge length in millimetres."""
        return self._native.length


@final
class Vertex(_Reference):
    """A vertex of a shape. Get vertices with ``vertices()``."""

    __slots__ = ()
    _native: NativeVertex

    @property
    def point(self) -> Point3D:
        """The vertex's world point in millimetres."""
        return self._native.point


Shape.__module__ = Face.__module__ = Edge.__module__ = Vertex.__module__ = "solidfunc"
