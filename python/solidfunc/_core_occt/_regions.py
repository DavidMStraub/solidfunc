"""Booleans, offsets, and corner fillets of flat regions, as OCCT faces on world XY."""

from __future__ import annotations

import math
from collections.abc import Sequence

import nanocct.TopoDS as TopoDS
from nanocct.BRep import BRep_Tool
from nanocct.BRepAdaptor import BRepAdaptor_Curve
from nanocct.BRepAlgoAPI import (
    BRepAlgoAPI_BooleanOperation,
    BRepAlgoAPI_Common,
    BRepAlgoAPI_Cut,
    BRepAlgoAPI_Fuse,
)
from nanocct.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform
from nanocct.BRepCheck import BRepCheck_Analyzer
from nanocct.BRepClass import BRepClass_FaceClassifier
from nanocct.BRepFilletAPI import BRepFilletAPI_MakeFillet2d
from nanocct.BRepGProp import BRepGProp
from nanocct.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
from nanocct.BRepTools import BRepTools_WireExplorer
from nanocct.ChFi2d import ChFi2d_ConstructionError
from nanocct.GeomAbs import GeomAbs_JoinType
from nanocct.gp import gp_Ax3, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
from nanocct.GProp import GProp_GProps
from nanocct.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum, TopAbs_State
from nanocct.TopExp import TopExp_Explorer
from nanocct.TopoDS import TopoDS_Face, TopoDS_Shape, TopoDS_Wire

from ._base import KernelError, Shape, kernel_call, shape_list, shape_map, unified
from ._planar import _XY, PlaneTuple, Point2, Profile, _face_wires, placement
from ._solid import _bounds

# Corners closer than this, in millimetres, are the same corner.
_CORNER_TOLERANCE = 1e-6
# Edges that meet at a smaller angle than this, in radians, meet smoothly.
_SMOOTH = 1e-7


def _faces(shape: TopoDS_Shape) -> list[TopoDS_Face]:
    found = []
    explorer = TopExp_Explorer(shape, TopAbs_ShapeEnum.TopAbs_FACE)
    while explorer.More():
        found.append(TopoDS.Face(explorer.Current()))
        explorer.Next()
    return found


def _run(operation: str, algorithm: BRepAlgoAPI_BooleanOperation) -> list[Profile]:
    def run() -> list[Profile]:
        algorithm.Build()
        if not algorithm.IsDone() or algorithm.HasErrors():
            raise KernelError(f"{operation}: OCCT's boolean operation failed")
        return [Profile(face) for face in _faces(unified(algorithm.Shape()))]

    return kernel_call(operation, run)


def _profile_boolean(a: list[Profile], b: list[Profile], op: str) -> list[Profile]:
    algorithm = {
        "union": BRepAlgoAPI_Fuse,
        "difference": BRepAlgoAPI_Cut,
        "intersection": BRepAlgoAPI_Common,
    }[op]()
    algorithm.SetArguments(shape_list(p._face for p in a))
    algorithm.SetTools(shape_list(p._face for p in b))
    return _run(op, algorithm)


def _area(face: TopoDS_Face) -> float:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    return abs(props.Mass())


def _on(wire: TopoDS_Wire) -> gp_Pnt2d:
    """A point on the wire, in XY."""
    explorer = TopExp_Explorer(wire, TopAbs_ShapeEnum.TopAbs_EDGE)
    curve = BRepAdaptor_Curve(TopoDS.Edge(explorer.Current()))
    p = curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter()))
    return gp_Pnt2d(p.X(), p.Y())


def _regions(wires: Sequence[TopoDS_Wire]) -> list[Profile]:
    """The regions closed wires bound: a wire inside an even number of others is an
    outer boundary, and the wires directly inside it are its holes."""
    faces = [BRepBuilderAPI_MakeFace(_XY, wire, True).Face() for wire in wires]
    order = sorted(range(len(faces)), key=lambda i: -_area(faces[i]))
    parents: dict[int, int | None] = {}
    depth: dict[int, int] = {}
    for rank, i in enumerate(order):
        point = _on(wires[i])
        parent = None
        for j in reversed(order[:rank]):  # the smallest larger face holding it
            state = BRepClass_FaceClassifier(faces[j], point, 1e-7).State()
            if state == TopAbs_State.TopAbs_IN:
                parent = j
                break
        parents[i] = parent
        depth[i] = 0 if parent is None else depth[parent] + 1
    regions = []
    for i in order:
        if depth[i] % 2:
            continue
        holes = [faces[h] for h in order if parents[h] == i]
        if not holes:
            regions.append(Profile(faces[i]))
            continue
        cut = BRepAlgoAPI_Cut()
        cut.SetArguments(shape_list([faces[i]]))
        cut.SetTools(shape_list(holes))
        regions.extend(_run("offset", cut))
    return regions


def _profile_offset(profile: Profile, distance: float) -> list[Profile]:
    def run() -> list[Profile]:
        offset = BRepOffsetAPI_MakeOffset(
            profile._face, GeomAbs_JoinType.GeomAbs_Arc, False
        )
        offset.Perform(distance, 0.0)
        if not offset.IsDone():
            raise KernelError("offset: OCCT could not offset the profile")
        result = offset.Shape()
        wires = []
        explorer = TopExp_Explorer(result, TopAbs_ShapeEnum.TopAbs_WIRE)
        while explorer.More():
            wires.append(TopoDS.Wire(explorer.Current()))
            explorer.Next()
        return _regions(wires)

    return kernel_call("offset", run)


def _section(shape: Shape, plane: PlaneTuple) -> list[Profile]:
    def run() -> list[Profile]:
        place = placement(plane)
        frame = gp_Ax3(place.origin, place.normal, place.x)
        lower, upper = _bounds(shape)
        # Farther from the origin of the plane than any point of the shape.
        reach = 1.0 + math.hypot(
            *(
                max(abs(a - o), abs(b - o))
                for a, b, o in zip(lower, upper, plane[0], strict=True)
            )
        )
        sheet = BRepBuilderAPI_MakeFace(gp_Pln(frame), -reach, reach, -reach, reach)
        cut = BRepAlgoAPI_Common()
        cut.SetArguments(shape_list([sheet.Face()]))
        cut.SetTools(shape_list([shape.occt]))
        cut.Build()
        if not cut.IsDone() or cut.HasErrors():
            raise KernelError("section: OCCT's boolean operation failed")
        trsf = gp_Trsf()
        trsf.SetDisplacement(frame, gp_Ax3())
        flat = BRepBuilderAPI_Transform(unified(cut.Shape()), trsf, True).Shape()
        made = [Profile(face) for face in _faces(flat)]
        # Neighbouring faces of the solid can face opposite ways, which keeps
        # `unified` from merging them; as profiles they all face up.
        return _profile_boolean(made[:1], made[1:], "union") if len(made) > 1 else made

    return kernel_call("section", run)


def _ends(curve: BRepAdaptor_Curve, reversed_: bool) -> tuple[Point2, Point2, Point2]:
    """The start of an edge as it runs in its wire, and its tangents there and at its
    end."""
    first, last = curve.FirstParameter(), curve.LastParameter()
    if reversed_:
        first, last = last, first
    sign = -1.0 if reversed_ else 1.0
    tangents = []
    for u in (first, last):
        p, v = gp_Pnt(), gp_Vec()
        curve.D1(u, p, v)
        tangents.append((sign * v.X(), sign * v.Y()))
    start = curve.Value(first)
    return (start.X(), start.Y()), tangents[0], tangents[1]


def _sharp(a: Point2, b: Point2) -> bool:
    cross = a[0] * b[1] - a[1] * b[0]
    dot = a[0] * b[0] + a[1] * b[1]
    return abs(math.atan2(cross, dot)) > _SMOOTH


def _profile_corners(profile: Profile) -> list[Point2]:
    corners = []
    for wire in _face_wires(profile._face):
        explorer = BRepTools_WireExplorer(wire, profile._face)
        edges = []
        while explorer.More():
            reversed_ = explorer.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
            edges.append(_ends(BRepAdaptor_Curve(explorer.Current()), reversed_))
            explorer.Next()
        for index, (start, out, _) in enumerate(edges):
            arriving = edges[index - 1][2]
            if _sharp(arriving, out):
                corners.append(start)
    return corners


def _profile_fillet(profile: Profile, corners: list[Point2], radius: float) -> Profile:
    refusal = "fillet: OCCT could not round the corners; the radius may not fit"

    def rounded(wire: TopoDS_Wire) -> TopoDS_Face:
        """The area inside one boundary, with its corners rounded."""
        face = BRepBuilderAPI_MakeFace(_XY, wire, True).Face()
        fillet = BRepFilletAPI_MakeFillet2d(face)
        vertices = shape_map(face, TopAbs_ShapeEnum.TopAbs_VERTEX)
        count = 0
        for index in range(1, vertices.Extent() + 1):
            vertex = TopoDS.Vertex(vertices.FindKey(index))
            p = BRep_Tool.Pnt_s(vertex)
            if any(
                math.hypot(p.X() - x, p.Y() - y) <= _CORNER_TOLERANCE
                for x, y in corners
            ):
                fillet.AddFillet(vertex, radius)
                if fillet.Status() != ChFi2d_ConstructionError.ChFi2d_IsDone:
                    raise KernelError(refusal)
                count += 1
        if not count:
            return face
        fillet.Build()
        # OCCT can report success for a corner it skipped or an arc that crosses a side.
        if (
            not fillet.IsDone()
            or fillet.NbFillet() != count
            or not BRepCheck_Analyzer(fillet.Shape()).IsValid()
        ):
            raise KernelError(refusal)
        return TopoDS.Face(fillet.Shape())

    def run() -> Profile:
        # With holes in the face, OCCT joins them and the outline into one broken wire.
        faces = [rounded(wire) for wire in _face_wires(profile._face)]
        faces.sort(key=_area, reverse=True)
        outer, *holes = faces
        if not holes:
            return Profile(outer)
        cut = BRepAlgoAPI_Cut()
        cut.SetArguments(shape_list([outer]))
        cut.SetTools(shape_list(holes))
        made = _run("fillet", cut)
        expected = _area(outer) - sum(_area(hole) for hole in holes)
        if len(made) != 1 or abs(_area(made[0]._face) - expected) > 1e-9 * _area(outer):
            raise KernelError("fillet: a rounded corner would cross a hole")
        return made[0]

    return kernel_call("fillet", run)
