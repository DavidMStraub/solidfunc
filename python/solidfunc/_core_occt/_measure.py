"""Volume and area integrals, each with an OCCT integrator that is right for the shape.

OCCT's adaptive integration ignores the spans of a swept or bounding spline: it can be
several per cent off while it reports an error of 1e-16. It does take the spans of
B-spline surfaces into account, so shapes with splines are converted to those first.
That in turn makes ellipses worse, by up to 1e-3, so a solid with both is left to the
Gauss-Kronrod integration, which is right for all but can take seconds on curved walls.
An ellipse alone comes out within about 1e-6 for volumes, and its wall within 3e-5 for
areas.
"""

from __future__ import annotations

from collections.abc import Iterator

import nanocct.TopoDS as TopoDS
from nanocct.BRep import BRep_Tool
from nanocct.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from nanocct.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
from nanocct.BRepGProp import BRepGProp
from nanocct.GeomAbs import GeomAbs_CurveType, GeomAbs_SurfaceType
from nanocct.GProp import GProp_GProps
from nanocct.TopAbs import TopAbs_ShapeEnum
from nanocct.TopExp import TopExp_Explorer
from nanocct.TopoDS import TopoDS_Face, TopoDS_Shape

from ._base import shape_map

_PLAIN_CURVES = (
    GeomAbs_CurveType.GeomAbs_Line,
    GeomAbs_CurveType.GeomAbs_Circle,
    GeomAbs_CurveType.GeomAbs_Ellipse,
)
_PLAIN_SURFACES = (
    GeomAbs_SurfaceType.GeomAbs_Plane,
    GeomAbs_SurfaceType.GeomAbs_Cylinder,
    GeomAbs_SurfaceType.GeomAbs_Cone,
    GeomAbs_SurfaceType.GeomAbs_Sphere,
    GeomAbs_SurfaceType.GeomAbs_Torus,
)


def _faces(shape: TopoDS_Shape) -> Iterator[TopoDS_Face]:
    explorer = TopExp_Explorer(shape, TopAbs_ShapeEnum.TopAbs_FACE)
    while explorer.More():
        yield TopoDS.Face(explorer.Current())
        explorer.Next()


def _surface_is_plain(face: TopoDS_Face) -> bool:
    return BRepAdaptor_Surface(face).GetType() in _PLAIN_SURFACES


def _curves(shape: TopoDS_Shape) -> set[GeomAbs_CurveType]:
    edges = shape_map(shape, TopAbs_ShapeEnum.TopAbs_EDGE)
    found = (TopoDS.Edge(edges.FindKey(i)) for i in range(1, edges.Extent() + 1))
    # A pole or an apex is an edge without a curve.
    return {
        BRepAdaptor_Curve(edge).GetType()
        for edge in found
        if not BRep_Tool.Degenerated_s(edge)
    }


def _as_splines(shape: TopoDS_Shape) -> TopoDS_Shape:
    return BRepBuilderAPI_NurbsConvert(shape, True).Shape()


def volume_props(shape: TopoDS_Shape, accuracy: float) -> GProp_GProps:
    """The integrals over a solid."""
    props = GProp_GProps()
    curves = _curves(shape)
    if curves <= set(_PLAIN_CURVES):
        BRepGProp.VolumeProperties_s(shape, props, accuracy)
    elif GeomAbs_CurveType.GeomAbs_Ellipse not in curves:
        BRepGProp.VolumeProperties_s(_as_splines(shape), props, accuracy)
    else:
        BRepGProp.VolumePropertiesGK_s(shape, props, accuracy, False, True, True, True)
    return props


def area_props(face: TopoDS_Face, accuracy: float) -> GProp_GProps:
    """The integrals over one face."""
    props = GProp_GProps()
    whole = face if _surface_is_plain(face) else _as_splines(face)
    BRepGProp.SurfaceProperties_s(whole, props, accuracy)
    return props


def area(shape: TopoDS_Shape, accuracy: float) -> float:
    """The area of every face of a shape."""
    return sum(float(area_props(face, accuracy).Mass()) for face in _faces(shape))
