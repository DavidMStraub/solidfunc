"""An experimental functional Python CAD API on interchangeable B-rep kernels.

Lengths are in millimetres; volumes are in cubic millimetres. Geometry is
opaque and operations leave their inputs unchanged. Every shape keeps the
kernel that built it; ``kernel()`` and ``set_kernel()`` choose the kernel for
new ones.
"""

from importlib.metadata import version

from ._api import (
    Bounds,
    Point3D,
    area,
    bounds,
    box,
    centroid,
    cone,
    cylinder,
    difference,
    distance,
    export_step,
    import_step,
    intersection,
    mirror,
    rotate,
    sphere,
    torus,
    translate,
    union,
    volume,
)
from ._curves import (
    Curve,
    Path,
    Point2D,
    Profile,
    arc,
    arc_through,
    bezier,
    circle,
    corners,
    ellipse,
    line,
    offset,
    path,
    polygon,
    polyline,
    profile,
    rectangle,
    regular_polygon,
    section,
    slot,
    spline,
)
from ._errors import EmptyResultError, KernelError
from ._frame import Plane
from ._interface import convert, import_shape
from ._kernel import KernelName, available_kernels, current_kernel, kernel, set_kernel
from ._kinds import EdgeKind, FaceKind
from ._mesh import Mesh, tessellate
from ._modeling import extrude, loft, place, revolve, split, sweep, sweep_helix
from ._shape import Edge, Face, Shape, Vertex
from ._svg import import_svg
from ._topology import chamfer, edges, faces, fillet, shell, vertices

__version__ = version("solidfunc")

__all__ = [
    "Bounds",
    "Curve",
    "Edge",
    "EdgeKind",
    "EmptyResultError",
    "Face",
    "FaceKind",
    "KernelError",
    "KernelName",
    "Mesh",
    "Path",
    "Plane",
    "Point2D",
    "Point3D",
    "Profile",
    "Shape",
    "Vertex",
    "__version__",
    "arc",
    "arc_through",
    "area",
    "available_kernels",
    "bezier",
    "bounds",
    "box",
    "centroid",
    "chamfer",
    "circle",
    "corners",
    "cone",
    "convert",
    "current_kernel",
    "cylinder",
    "difference",
    "distance",
    "edges",
    "ellipse",
    "export_step",
    "extrude",
    "faces",
    "fillet",
    "import_shape",
    "import_step",
    "import_svg",
    "intersection",
    "kernel",
    "line",
    "offset",
    "loft",
    "mirror",
    "path",
    "place",
    "polygon",
    "polyline",
    "profile",
    "rectangle",
    "regular_polygon",
    "revolve",
    "rotate",
    "section",
    "set_kernel",
    "shell",
    "slot",
    "sphere",
    "spline",
    "split",
    "sweep",
    "sweep_helix",
    "tessellate",
    "torus",
    "translate",
    "union",
    "vertices",
    "volume",
]
