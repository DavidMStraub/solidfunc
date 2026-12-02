"""The shape value, errors, booleans, and helpers the other modules share."""

from __future__ import annotations

from collections.abc import Callable, Container, Iterable, Sequence
from functools import cached_property
from math import isfinite
from typing import TYPE_CHECKING, Any, TypeVar, final

import nanocct.TopoDS as TopoDS
from nanocct.BRep import BRep_Tool
from nanocct.BRepAlgoAPI import (
    BRepAlgoAPI_BooleanOperation,
    BRepAlgoAPI_Common,
    BRepAlgoAPI_Cut,
    BRepAlgoAPI_Fuse,
)
from nanocct.gp import gp_Dir, gp_Pnt, gp_Vec
from nanocct.NCollection import NCollection_IndexedMap, NCollection_List
from nanocct.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from nanocct.TopAbs import TopAbs_ShapeEnum
from nanocct.TopExp import TopExp
from nanocct.TopoDS import TopoDS_Shape
from nanocct.TopTools import TopTools_ShapeMapHasher

if TYPE_CHECKING:
    from .._interface import ShapeDict

Point = tuple[float, float, float]
T = TypeVar("T")

# How far apart two path ends may be and still join, as on the other kernels.
JOIN_TOLERANCE = 1e-7


class KernelError(RuntimeError):
    """An operation OCCT could not carry out."""


class EmptyResultError(ValueError):
    """A boolean operator left no material."""


KernelError.__module__ = EmptyResultError.__module__ = "solidfunc"


def kernel_call(operation: str, build: Callable[[], T]) -> T:
    """Run an OCCT call and report its failure as solidfunc's ``KernelError``."""
    try:
        return build()
    except (KernelError, ValueError):
        raise
    except RuntimeError as error:
        raise KernelError(f"{operation}: {error}") from error


def finite(operation: str, what: str, values: Iterable[float]) -> None:
    if not all(isfinite(v) for v in values):
        raise ValueError(f"{operation}: {what} must be finite")


def pnt(p: Sequence[float]) -> gp_Pnt:
    return gp_Pnt(p[0], p[1], p[2])


def vec(v: Sequence[float]) -> gp_Vec:
    return gp_Vec(v[0], v[1], v[2])


def direction(v: Sequence[float]) -> gp_Dir:
    return gp_Dir(v[0], v[1], v[2])


def triple(p: gp_Pnt | gp_Vec | gp_Dir) -> Point:
    return (p.X(), p.Y(), p.Z())


def repr_number(value: float) -> str:
    """A coordinate for a ``__repr__``: at most four decimals, no -0."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def repr_point(coordinates: Iterable[float]) -> str:
    return "(" + ", ".join(repr_number(c) for c in coordinates) + ")"


def repr_count(count: int, noun: str) -> str:
    return f"1 {noun}" if count == 1 else f"{count} {noun}s"


ShapeMap = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]
ShapeList = NCollection_List[TopoDS_Shape]


def shape_map(shape: TopoDS_Shape, kind: TopAbs_ShapeEnum) -> Any:
    """The indexed map of ``shape``'s subshapes of one kind; indices start at 1."""
    found = ShapeMap()
    TopExp.MapShapes_s(shape, kind, found)
    return found


def shape_list(shapes: Iterable[TopoDS_Shape]) -> Any:
    listed = ShapeList()
    for shape in shapes:
        listed.Append(shape)
    return listed


@final
class Shape:
    """An opaque B-rep shape; construct with solidfunc's functions."""

    __slots__ = ("__dict__", "occt")

    def __init__(self, occt: TopoDS_Shape, /) -> None:
        if not isinstance(occt, TopoDS_Shape):
            raise TypeError("Shape is constructed by solidfunc's functions")
        self.occt = occt

    @cached_property
    def faces(self) -> Any:
        return shape_map(self.occt, TopAbs_ShapeEnum.TopAbs_FACE)

    @cached_property
    def edges(self) -> Any:
        return shape_map(self.occt, TopAbs_ShapeEnum.TopAbs_EDGE)

    @cached_property
    def vertices(self) -> Any:
        return shape_map(self.occt, TopAbs_ShapeEnum.TopAbs_VERTEX)

    @cached_property
    def real_edges(self) -> list[int]:
        """Edge-map indices of the edges that have length: poles and apexes left out."""
        return [
            i
            for i in range(1, self.edges.Size() + 1)
            if not BRep_Tool.Degenerated_s(TopoDS.Edge(self.edges.FindKey(i)))
        ]

    def __add__(self, other: object, /) -> Shape:
        if not isinstance(other, Shape):
            return NotImplemented
        return _union(self, other)

    def __sub__(self, other: object, /) -> Shape:
        if not isinstance(other, Shape):
            return NotImplemented
        result = _difference(self, other)
        if result is None:
            raise EmptyResultError(
                "subtraction removed all material; "
                "use difference() to receive None instead"
            )
        return result

    def __and__(self, other: object, /) -> Shape:
        if not isinstance(other, Shape):
            return NotImplemented
        result = _intersection(self, other)
        if result is None:
            raise EmptyResultError(
                "intersection found no shared material; "
                "use intersection() to receive None instead"
            )
        return result

    def __repr__(self) -> str:
        return (
            f"<Shape: {repr_count(self.faces.Size(), 'face')}, "
            f"{repr_count(len(self.real_edges), 'edge')}>"
        )

    def __cad_interface__(self, *, accept: Sequence[str] | None = None) -> ShapeDict:
        from .._interface import _cad_interface

        return _cad_interface(self, accept)  # type: ignore[arg-type]

    def _repr_mimebundle_(
        self,
        include: Container[str] | None = None,
        exclude: Container[str] | None = None,
    ) -> dict[str, str]:
        from .._display import mimebundle

        return mimebundle(self, include, exclude)  # type: ignore[arg-type]


Shape.__module__ = "solidfunc"


def solid_count(shape: TopoDS_Shape) -> int:
    return int(shape_map(shape, TopAbs_ShapeEnum.TopAbs_SOLID).Size())


def unified(shape: TopoDS_Shape) -> TopoDS_Shape:
    """Merge the faces and edges a boolean split on one surface or curve."""
    unify = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    unify.Build()
    return unify.Shape()


def boolean(
    operation: str, algorithm: BRepAlgoAPI_BooleanOperation
) -> TopoDS_Shape | None:
    def run() -> TopoDS_Shape | None:
        if not algorithm.IsDone():
            algorithm.Build()
        if not algorithm.IsDone() or algorithm.HasErrors():
            raise KernelError(f"{operation}: OCCT's boolean operation failed")
        result = algorithm.Shape()
        return unified(result) if solid_count(result) else None

    return kernel_call(operation, run)


def _union(left: Shape, right: Shape) -> Shape:
    result = boolean("union", BRepAlgoAPI_Fuse(left.occt, right.occt))
    if result is None:
        raise KernelError("union: OCCT returned no solid")
    return Shape(result)


def _union_all(shapes: list[Shape]) -> Shape:
    if len(shapes) == 1:
        return Shape(shapes[0].occt)
    fuse = BRepAlgoAPI_Fuse()
    fuse.SetArguments(shape_list([shapes[0].occt]))
    fuse.SetTools(shape_list(s.occt for s in shapes[1:]))
    result = boolean("union", fuse)
    if result is None:
        raise KernelError("union: OCCT returned no solid")
    return Shape(result)


def _intersection(left: Shape, right: Shape) -> Shape | None:
    result = boolean("intersection", BRepAlgoAPI_Common(left.occt, right.occt))
    return None if result is None else Shape(result)


def _difference(left: Shape, right: Shape) -> Shape | None:
    result = boolean("difference", BRepAlgoAPI_Cut(left.occt, right.occt))
    return None if result is None else Shape(result)
