"""An experimental OCCT backend for solidfunc's private ``_core`` interface.

It implements the same private functions and classes as the SolidCore extension on
Open CASCADE Technology through nanocct's Python bindings, so the package runs
unchanged on either kernel (``SOLIDFUNC_KERNEL=occt``). Install it with
``pip install 'solidfunc[occt]'``; nanocct needs Python 3.12 or later.
"""

import atexit
import sys

from ._base import (
    KernelError,
    Shape,
    _difference,
    _intersection,
    _union,
    _union_all,
)
from ._mesh import _tessellate
from ._modeling import (
    Path3D,
    _bspline3d,
    _loft,
    _loft_paths,
    _path3d,
    _place_path,
    _polyline3d,
    _revolve,
    _sweep,
    _sweep_helix,
)
from ._planar import (
    Curve2D,
    Path2D,
    Profile,
    _arc,
    _bspline,
    _ellipse,
    _extrude,
    _line,
    _path,
    _profile,
)
from ._regions import (
    _profile_boolean,
    _profile_corners,
    _profile_fillet,
    _profile_offset,
    _section,
)
from ._solid import (
    _area,
    _bounds,
    _box,
    _centroid,
    _cone,
    _cylinder,
    _distance,
    _import_step,
    _mirror,
    _place,
    _rotate,
    _sphere,
    _step_text,
    _torus,
    _translate,
    _volume,
)
from ._topology import (
    Edge,
    Face,
    Vertex,
    _chamfer,
    _edge_faces,
    _edge_vertices,
    _edges,
    _face_edges,
    _face_vertices,
    _faces,
    _fillet,
    _shell,
    _vertices,
)

KERNEL = "occt"


@atexit.register
def _release() -> None:
    """Drop this backend's module globals at exit. When solidfunc's modules import from
    the backend, OCCT objects reachable from these globals outlive nanocct's extension
    at shutdown, and nanobind then reports thousands of leaked types and functions."""
    for name, module in list(sys.modules.items()):
        if name == __name__ or name.startswith(f"{__name__}."):
            vars(module).clear()


__all__ = [
    "KERNEL",
    "Curve2D",
    "Edge",
    "Face",
    "KernelError",
    "Path2D",
    "Path3D",
    "Profile",
    "Shape",
    "Vertex",
    "_arc",
    "_area",
    "_bounds",
    "_box",
    "_bspline",
    "_centroid",
    "_chamfer",
    "_cone",
    "_cylinder",
    "_difference",
    "_distance",
    "_edge_faces",
    "_edge_vertices",
    "_edges",
    "_ellipse",
    "_extrude",
    "_face_edges",
    "_face_vertices",
    "_faces",
    "_fillet",
    "_import_step",
    "_intersection",
    "_line",
    "_loft",
    "_bspline3d",
    "_loft_paths",
    "_mirror",
    "_path",
    "_path3d",
    "_place",
    "_place_path",
    "_polyline3d",
    "_profile",
    "_profile_boolean",
    "_profile_corners",
    "_profile_fillet",
    "_profile_offset",
    "_section",
    "_revolve",
    "_rotate",
    "_shell",
    "_sphere",
    "_step_text",
    "_sweep",
    "_sweep_helix",
    "_tessellate",
    "_torus",
    "_translate",
    "_union",
    "_union_all",
    "_vertices",
    "_volume",
]
