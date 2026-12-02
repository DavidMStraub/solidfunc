"""Shape-scoped topology references, edge blends, and shelling.

A reference is its shape and the subshape's index in that shape's indexed map. A
``TopoDS_Shape`` never changes inside a ``Shape``, so the indices stay valid for as long
as the shape lives.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cached_property
from typing import Any, final

import nanocct.TopoDS as TopoDS
from nanocct.BRep import BRep_Tool
from nanocct.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from nanocct.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
from nanocct.BRepCheck import BRepCheck_Analyzer
from nanocct.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from nanocct.BRepGProp import BRepGProp
from nanocct.BRepOffsetAPI import (
    BRepOffsetAPI_MakeOffsetShape,
    BRepOffsetAPI_MakeThickSolid,
)
from nanocct.GeomAbs import GeomAbs_CurveType, GeomAbs_JoinType, GeomAbs_SurfaceType
from nanocct.GProp import GProp_GProps
from nanocct.ShapeFix import ShapeFix_Solid
from nanocct.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from nanocct.TopExp import TopExp, TopExp_Explorer
from nanocct.TopoDS import TopoDS_Shape

from ._base import (
    KernelError,
    Point,
    Shape,
    kernel_call,
    repr_number,
    repr_point,
    shape_list,
    triple,
)

_EDGE_KINDS = {
    GeomAbs_CurveType.GeomAbs_Line: "line",
    GeomAbs_CurveType.GeomAbs_Circle: "circle",
    GeomAbs_CurveType.GeomAbs_Ellipse: "ellipse",
}

_FACE_KINDS = {
    GeomAbs_SurfaceType.GeomAbs_Plane: "plane",
    GeomAbs_SurfaceType.GeomAbs_Cylinder: "cylinder",
    GeomAbs_SurfaceType.GeomAbs_Cone: "cone",
    GeomAbs_SurfaceType.GeomAbs_Sphere: "sphere",
    GeomAbs_SurfaceType.GeomAbs_Torus: "torus",
    GeomAbs_SurfaceType.GeomAbs_SurfaceOfRevolution: "revolution",
}


class _Reference:
    __slots__ = ("__dict__", "index", "owner")

    def __init__(self, owner: Shape, index: int) -> None:
        self.owner = owner
        self.index = index

    def __eq__(self, other: object) -> bool:
        return (
            type(other) is type(self)
            and self.owner is other.owner
            and self.index == other.index
        )

    def __hash__(self) -> int:
        return hash((type(self), id(self.owner), self.index))


@final
class Edge(_Reference):
    """An edge of the shape from which it was queried."""

    @cached_property
    def occt(self) -> Any:
        return TopoDS.Edge(self.owner.edges.FindKey(self.index))

    @cached_property
    def _curve(self) -> BRepAdaptor_Curve:
        return BRepAdaptor_Curve(self.occt)

    @property
    def kind(self) -> str:
        return _EDGE_KINDS.get(self._curve.GetType(), "spline")

    # The ends are the edge's vertices in its own direction, so a closed edge's two ends
    # are one point, not two evaluations of its curve.
    @cached_property
    def start(self) -> Point:
        return triple(BRep_Tool.Pnt_s(TopExp.FirstVertex_s(self.occt)))

    @cached_property
    def end(self) -> Point:
        return triple(BRep_Tool.Pnt_s(TopExp.LastVertex_s(self.occt)))

    @property
    def line_direction(self) -> Point | None:
        if self.kind != "line":
            return None
        (a, b) = self.start, self.end
        d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        length = (d[0] ** 2 + d[1] ** 2 + d[2] ** 2) ** 0.5
        if length == 0:
            return None
        # Axis-aligned directions exact: snap the rounding left by the division.
        x, y, z = (c / length for c in d)
        return (_snap(x), _snap(y), _snap(z))

    @property
    def circle_center(self) -> Point | None:
        if self.kind != "circle":
            return None
        return triple(self._curve.Circle().Location())

    @property
    def circle_radius(self) -> float | None:
        if self.kind != "circle":
            return None
        return float(self._curve.Circle().Radius())

    @property
    def length(self) -> float:
        props = GProp_GProps()
        BRepGProp.LinearProperties_s(self.occt, props)
        return float(props.Mass())

    def __repr__(self) -> str:
        radius = self.circle_radius
        r = "" if radius is None else f" r={repr_number(radius)}"
        return (
            f"<Edge {self.kind}{r}, {repr_point(self.start)} to {repr_point(self.end)}>"
        )


def _snap(c: float) -> float:
    return float(round(c)) if abs(abs(c) - 1) < 1e-15 else c


@final
class Face(_Reference):
    """A face of the shape from which it was queried."""

    @cached_property
    def occt(self) -> Any:
        return TopoDS.Face(self.owner.faces.FindKey(self.index))

    @cached_property
    def kind(self) -> str:
        return _FACE_KINDS.get(BRepAdaptor_Surface(self.occt).GetType(), "spline")

    @cached_property
    def _props(self) -> GProp_GProps:
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(self.occt, props)
        return props

    @property
    def area(self) -> float:
        return float(self._props.Mass())

    @property
    def centroid(self) -> Point:
        return triple(self._props.CentreOfMass())

    @property
    def planar_normal(self) -> Point | None:
        """Outward unit normal for a planar face, or None for a curved face."""
        if self.kind != "plane":
            return None
        normal = BRepAdaptor_Surface(self.occt).Plane().Axis().Direction()
        if self.occt.Orientation() == TopAbs_Orientation.TopAbs_REVERSED:
            normal = normal.Reversed()
        return triple(normal)

    def __repr__(self) -> str:
        normal = self.planar_normal
        if normal is None:
            return f"<Face {self.kind}>"
        return f"<Face {self.kind}, normal {repr_point(normal)}>"


@final
class Vertex(_Reference):
    """A read-only vertex position in world millimetres."""

    @cached_property
    def point(self) -> Point:
        vertex = TopoDS.Vertex(self.owner.vertices.FindKey(self.index))
        return triple(BRep_Tool.Pnt_s(vertex))

    def __repr__(self) -> str:
        return f"<Vertex {repr_point(self.point)}>"


for _cls in (Edge, Face, Vertex):
    _cls.__module__ = "solidfunc"


def _indices(owner_map: Any, shape: TopoDS_Shape, kind: TopAbs_ShapeEnum) -> list[int]:
    found = {owner_map.FindIndex(sub) for sub in TopExp_Explorer(shape, kind)}
    return sorted(found - {0})


def _face_edge_indices(face: Face) -> list[int]:
    real = set(face.owner.real_edges)
    found = _indices(face.owner.edges, face.occt, TopAbs_ShapeEnum.TopAbs_EDGE)
    return [i for i in found if i in real]


def _edge_face_index(shape: Shape) -> dict[int, list[int]]:
    cached: dict[int, list[int]] | None = shape.__dict__.get("_edge_faces")
    if cached is None:
        cached = {}
        for f in range(1, shape.faces.Size() + 1):
            face = shape.faces.FindKey(f)
            for e in _indices(shape.edges, face, TopAbs_ShapeEnum.TopAbs_EDGE):
                cached.setdefault(e, []).append(f)
        shape.__dict__["_edge_faces"] = cached
    return cached


def _edge_vertex_indices(shape: Shape, edge_index: int) -> list[int]:
    return _indices(
        shape.vertices, shape.edges.FindKey(edge_index), TopAbs_ShapeEnum.TopAbs_VERTEX
    )


def _edges(shape: Shape) -> tuple[Edge, ...]:
    return tuple(Edge(shape, i) for i in shape.real_edges)


def _face_edges(face: Face) -> tuple[Edge, ...]:
    return tuple(Edge(face.owner, i) for i in _face_edge_indices(face))


def _faces(shape: Shape) -> tuple[Face, ...]:
    return tuple(Face(shape, i) for i in range(1, shape.faces.Size() + 1))


def _edge_faces(edge: Edge) -> tuple[Face, ...]:
    faces = _edge_face_index(edge.owner).get(edge.index, [])
    return tuple(Face(edge.owner, f) for f in sorted(set(faces)))


def _vertex_tuple(shape: Shape, edge_indices: Iterable[int]) -> tuple[Vertex, ...]:
    found = {v for e in edge_indices for v in _edge_vertex_indices(shape, e)}
    return tuple(Vertex(shape, v) for v in sorted(found))


def _vertices(shape: Shape) -> tuple[Vertex, ...]:
    return _vertex_tuple(shape, shape.real_edges)


def _face_vertices(face: Face) -> tuple[Vertex, ...]:
    return _vertex_tuple(face.owner, _face_edge_indices(face))


def _edge_vertices(edge: Edge) -> tuple[Vertex, ...]:
    return _vertex_tuple(edge.owner, [edge.index])


def _unique(operation: str, shape: Shape, refs: list[Any], what: str) -> list[Any]:
    if any(ref.owner is not shape for ref in refs):
        raise ValueError(f"{operation} {what} must belong to the supplied shape")
    seen: dict[int, Any] = {}
    for ref in refs:
        seen.setdefault(ref.index, ref)
    return list(seen.values())


def _valid(shape: TopoDS_Shape) -> bool:
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _fillet(shape: Shape, edges: list[Edge], radius: float) -> Shape:
    selected = _unique("fillet", shape, edges, "edges")

    def build() -> TopoDS_Shape:
        fillet = BRepFilletAPI_MakeFillet(shape.occt)
        for edge in selected:
            fillet.Add(radius, edge.occt)
        fillet.Build()
        if not fillet.IsDone() or not _valid(fillet.Shape()):
            raise KernelError(
                "fillet: OCCT could not round the edges with radius "
                f"{repr_number(radius)} mm"
            )
        return fillet.Shape()

    return Shape(kernel_call("fillet", build))


def _chamfer(shape: Shape, edges: list[Edge], distance: float) -> Shape:
    selected = _unique("chamfer", shape, edges, "edges")

    def build() -> TopoDS_Shape:
        chamfer = BRepFilletAPI_MakeChamfer(shape.occt)
        for edge in selected:
            chamfer.Add(distance, edge.occt)
        chamfer.Build()
        if not chamfer.IsDone() or not _valid(chamfer.Shape()):
            raise KernelError(
                f"chamfer: OCCT could not bevel the edges by {repr_number(distance)} mm"
            )
        return chamfer.Shape()

    return Shape(kernel_call("chamfer", build))


def _volume(shape: TopoDS_Shape) -> float:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return float(props.Mass())


def _closed_shell(shape: Shape, thickness: float) -> TopoDS_Shape:
    """The solid between the surface and its offset: a closed wall around a void."""
    offset = BRepOffsetAPI_MakeOffsetShape()
    offset.PerformByJoin(
        shape.occt, thickness, 1e-6, Join=GeomAbs_JoinType.GeomAbs_Intersection
    )
    shells = [
        TopoDS.Shell(s)
        for s in TopExp_Explorer(shape.occt, TopAbs_ShapeEnum.TopAbs_SHELL)
    ]
    inner = [
        TopoDS.Shell(s)
        for s in TopExp_Explorer(offset.Shape(), TopAbs_ShapeEnum.TopAbs_SHELL)
    ]
    outer, void = (inner, shells) if thickness > 0 else (shells, inner)
    make = BRepBuilderAPI_MakeSolid()
    for s in (*outer, *void):
        make.Add(s)
    fix = ShapeFix_Solid(make.Solid())
    fix.Perform()
    return fix.Solid()


def _shell(shape: Shape, open_faces: list[Face], thickness: float) -> Shape:
    """Hollow a copy of ``shape``: open the given faces and offset the rest into a wall
    of ``thickness`` (negative: inward)."""
    selected = _unique("shell", shape, open_faces, "faces")
    original = _volume(shape.occt)

    def build() -> TopoDS_Shape:
        if not selected:
            return _closed_shell(shape, thickness)
        thick = BRepOffsetAPI_MakeThickSolid()
        thick.MakeThickSolidByJoin(
            shape.occt,
            shape_list(face.occt for face in selected),
            thickness,
            1e-6,
            Join=GeomAbs_JoinType.GeomAbs_Intersection,
        )
        return thick.Shape()

    def fits(result: TopoDS_Shape) -> bool:
        return (
            _valid(result)
            and 0 < _volume(result)
            and (thickness > 0 or _volume(result) < original)
        )

    result: TopoDS_Shape | None
    try:
        result = build()
        if not fits(result):
            result = None
    except RuntimeError:
        result = None
    if result is None:
        if thickness < 0:
            raise KernelError(
                f"shell: a {repr_number(-thickness)} mm wall leaves no cavity inside "
                "the shape; use a thinner wall"
            )
        raise KernelError(
            f"shell: OCCT could not offset the shape by {repr_number(thickness)} mm"
        )
    return Shape(result)
