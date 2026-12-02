"""Display tessellation with OCCT's incremental mesher."""

from __future__ import annotations

import math
from typing import cast

import nanocct.TopoDS as TopoDS
import numpy as np
from nanocct.AddOns import Tessellator
from nanocct.BRep import BRep_Tool
from nanocct.BRepMesh import BRepMesh_IncrementalMesh
from nanocct.BRepTools import BRepTools
from nanocct.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from nanocct.TopExp import TopExp_Explorer
from nanocct.TopLoc import TopLoc_Location
from nanocct.TopoDS import TopoDS_Shape

from ._base import Point, Shape, kernel_call
from ._solid import _bounds

MeshData = tuple[
    list[Point], list[Point], list[tuple[int, int, int]], list[list[Point]]
]

# OCCT's angular deflection between neighbouring facet normals, in radians.
_ANGLE = 0.5


def _placed(points: np.ndarray, location: TopLoc_Location) -> np.ndarray:
    if location.IsIdentity():
        return points
    trsf = location.Transformation()
    m = np.array([[trsf.Value(r, c) for c in range(1, 5)] for r in range(1, 4)])
    placed: np.ndarray = points @ m[:, :3].T + m[:, 3]
    return placed


def _tessellate(shape: Shape, chord_tolerance: float | None) -> MeshData:
    """One mesh of every face, each face keeping its own vertices and exact normals,
    and the edges between faces as polylines."""
    if chord_tolerance is None:
        lower, upper = _bounds(shape)
        chord_tolerance = max(math.dist(lower, upper) * 1e-3, 1e-3)
    linear = chord_tolerance

    def mesh(occt: TopoDS_Shape) -> MeshData:
        BRepMesh_IncrementalMesh(occt, linear, False, _ANGLE, True)
        positions: list[np.ndarray] = []
        normals: list[np.ndarray] = []
        triangles: list[np.ndarray] = []
        count = 0
        for found in TopExp_Explorer(occt, TopAbs_ShapeEnum.TopAbs_FACE):
            face = TopoDS.Face(found)
            location = TopLoc_Location()
            triangulation = BRep_Tool.Triangulation_s(face, location)
            if triangulation is None:
                continue
            reversed_ = face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
            nodes = _placed(np.asarray(triangulation.InternalNodes()), location)
            u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
            uv = np.asarray(triangulation.InternalUVNodes())
            uv = np.ascontiguousarray(
                np.column_stack((np.clip(uv[:, 0], u0, u1), np.clip(uv[:, 1], v0, v1)))
            )
            tris = np.asarray(triangulation.InternalTriangles()) - 1 + count
            if reversed_:
                tris = tris[:, ::-1]
            positions.append(nodes)
            normals.append(Tessellator.NormalsFromSurface(face, uv, reversed_))
            triangles.append(tris)
            count += len(nodes)
        # (endpoint pairs, segments per edge, curve types), in edge-map order.
        segments, per_edge, _ = cast(
            tuple[np.ndarray, np.ndarray, np.ndarray], Tessellator.EdgeSegments(occt)
        )
        edges: list[list[Point]] = []
        at = 0
        for n in per_edge:
            if n:
                chain = segments[2 * at : 2 * (at + n)]
                points = [*chain[0::2], chain[-1]]
                edges.append([(float(p[0]), float(p[1]), float(p[2])) for p in points])
            at += int(n)

        def rows(parts: list[np.ndarray], width: int) -> np.ndarray:
            return np.concatenate(parts) if parts else np.zeros((0, width))

        return (
            [(x, y, z) for x, y, z in rows(positions, 3).tolist()],
            [(x, y, z) for x, y, z in rows(normals, 3).tolist()],
            [(a, b, c) for a, b, c in rows(triangles, 3).astype(int).tolist()],
            edges,
        )

    return kernel_call("tessellate", lambda: mesh(shape.occt))
