"""Optional PyVista display for shapes and assemblies."""

from importlib import import_module
from os import PathLike
from typing import Any

from ._api import Point3D
from ._display import Color, Drawn, moved
from ._mesh import Mesh, tessellate
from ._shape import Shape
from .assembly import Node, drawn

__all__ = ["show"]


def show(
    item: Shape | Node,
    /,
    *,
    chord_tolerance: float | None = None,
    screenshot: str | PathLike[str] | None = None,
    jupyter_backend: str = "static",
) -> None:
    """Display a shaded part and its CAD edges with PyVista.

    ``item`` can also be an assembly, which is shown in
    its colours.

    Install PyVista separately. ``chord_tolerance`` is the target
    tessellation deviation in millimetres. With ``screenshot``, save
    a PNG to that path using off-screen rendering. Otherwise PyVista
    opens a desktop viewer or displays the part in the notebook.
    ``jupyter_backend`` defaults to a static image. Set it to
    ``"client"`` with ``pyvista[jupyter]`` installed for interaction.
    """
    try:
        pv = import_module("pyvista")
    except ModuleNotFoundError as exc:
        if exc.name != "pyvista":
            raise
        raise ImportError(
            "solidfunc.view.show requires PyVista. Install pyvista."
        ) from exc

    items = _items(item, chord_tolerance)
    np = import_module("numpy")
    plotter = pv.Plotter(
        off_screen=screenshot is not None,
        notebook=False if screenshot is not None else None,
        window_size=(900, 620),
    )
    try:
        plotter.set_background("#f4f6fa")
        for part in items:
            _add(plotter, pv, np, moved(part), part.color)
        plotter.view_isometric()
        if screenshot is not None:
            plotter.show(screenshot=str(screenshot), interactive=False)
        elif plotter.notebook:
            plotter.show(jupyter_backend=jupyter_backend)
        else:
            plotter.show()
    except BaseException:
        plotter.close()
        raise
    else:
        if plotter.notebook and jupyter_backend == "static":
            plotter.close()


def _items(item: object, chord_tolerance: float | None) -> list[Drawn]:
    if isinstance(item, Shape):
        return [Drawn(tessellate(item, chord_tolerance=chord_tolerance))]
    if isinstance(item, Node):
        return drawn(item, chord_tolerance=chord_tolerance)
    raise TypeError(f"show takes a shape or an assembly, not {type(item).__name__}")


def _add(plotter: Any, pv: Any, np: Any, mesh: Mesh, color: Color) -> None:
    surface = pv.PolyData(
        np.asarray(mesh.vertices),
        faces=np.asarray([(3, *tri) for tri in mesh.triangles]),
    )
    surface.point_data.active_normals = np.asarray(mesh.normals)
    # Shade with the kernel's vertex normals; flat shading shows every facet.
    plotter.add_mesh(
        surface,
        color=color[:3],
        opacity=color[3],
        specular=0.16,
        smooth_shading=True,
    )
    if mesh.edge_polylines:
        points: list[Point3D] = []
        lines: list[int] = []
        for polyline in mesh.edge_polylines:
            start = len(points)
            points.extend(polyline)
            lines.extend((len(polyline), *range(start, len(points))))
        outline = pv.PolyData(np.asarray(points), lines=np.asarray(lines))
        plotter.add_mesh(outline, color="#263e52", line_width=1.4)
