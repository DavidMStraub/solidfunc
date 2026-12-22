"""An experimental functional Python CAD API on interchangeable B-rep kernels.

Lengths are in millimetres; volumes are in cubic millimetres. Geometry is
opaque and operations leave their inputs unchanged.
"""

from importlib.metadata import version

from . import _kernel  # noqa: F401  (first: it selects the kernel extension)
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
from ._core import (
    Edge,
    EmptyResultError,
    Face,
    KernelError,
    Shape,
    Vertex,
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
    ellipse,
    line,
    path,
    polygon,
    polyline,
    profile,
    rectangle,
    spline,
)
from ._frame import Plane
from ._interface import import_shape
from ._kinds import EdgeKind, FaceKind
from ._mesh import Mesh, tessellate
from ._modeling import extrude, loft, place, revolve, sweep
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
    "bezier",
    "bounds",
    "box",
    "centroid",
    "chamfer",
    "circle",
    "cone",
    "cylinder",
    "difference",
    "edges",
    "ellipse",
    "export_step",
    "extrude",
    "faces",
    "fillet",
    "import_shape",
    "import_step",
    "intersection",
    "line",
    "loft",
    "mirror",
    "path",
    "place",
    "polygon",
    "polyline",
    "profile",
    "rectangle",
    "revolve",
    "rotate",
    "shell",
    "sphere",
    "spline",
    "sweep",
    "tessellate",
    "torus",
    "translate",
    "union",
    "vertices",
    "volume",
]
