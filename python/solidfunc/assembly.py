"""Assemblies: trees of placed parts, with names, colours, and product data.

``node`` makes a part's place in the tree, or an assembly of other nodes::

    from solidfunc import assembly

    lid = assembly.node(
        cover, name="lid", location=assembly.location_on(sf.Plane.from_face(top))
    )
    box = assembly.node(name="box", children=[assembly.node(case, name="case"), lid])
    assembly.interferences(box)
    assembly.export_step(box, "box.step")

The tree, its locations, and its STEP files come from `cad-assembly
<https://github.com/DavidMStraub/cad-assembly>`_, whose names are re-exported here as
they are, so a tree made with either is the same. It works with parts from any library
and computes no geometry. What does, such as ``interferences``, is solidfunc's.
"""

from collections.abc import Container
from itertools import combinations
from typing import Any, NamedTuple

from cad_assembly import (
    Location,
    Node,
    Product,
    export_step,
    from_cad_interface,
    import_step,
    node,
)

from ._api import Bounds, bounds, intersection, volume
from ._display import DEFAULT_COLOR, Color, Drawn, bundle
from ._errors import KernelError
from ._frame import Plane
from ._interface import convert, import_shape
from ._kernel import KernelName
from ._mesh import Mesh, tessellate
from ._modeling import place
from ._shape import Shape

__all__ = [
    "Interference",
    "Location",
    "Node",
    "PartPath",
    "PlacedShape",
    "Preview",
    "Product",
    "export_step",
    "import_step",
    "interferences",
    "location_on",
    "node",
    "placed",
    "plane_of",
    "preview",
]

PartPath = tuple[str | int, ...]
"""Where a part is in the tree, such as ``("front", "left")``. A part without a name
of its own among its siblings is given by its position."""

_CONTACT = 1e-6
"""Bounds that overlap by less, in millimetres, only touch."""


class PlacedShape(NamedTuple):
    """A part as a shape at its final place."""

    path: PartPath
    shape: Shape
    color: Color | None
    """sRGB and opacity from 0 to 1, its own or inherited; ``None`` without any."""


class Interference(NamedTuple):
    """Two parts that share material."""

    first: PartPath
    second: PartPath
    volume: float
    """The shared volume in cubic millimetres."""
    shape: Shape
    """The shared material, at its place."""


def location_on(plane: Plane, /) -> Location:
    """Return the location that places a part as ``place(part, plane)`` does."""
    return Location.frame(plane.origin, plane.normal, plane.x_dir)


def plane_of(location: Location, /) -> Plane:
    """Return the plane onto which ``location`` carries world XY."""
    return Plane(origin=location.origin, x_dir=location.x_dir, y_dir=location.y_dir)


def placed(tree: Node, /) -> tuple[PlacedShape, ...]:
    """Return every part as a shape at its final place, depth first.

    Parts stay separate, unlike with ``import_shape``, which unites them. A solidfunc
    shape stays on its kernel. A part from another library is imported once, onto the
    current kernel, however often it is placed; if it is an assembly itself, its parts
    are listed one by one, below its own path.
    """
    return tuple(
        PlacedShape(p.path, place(p.part, plane_of(p.location)), p.color)
        for p in _live(tree).walk()
    )


def interferences(
    tree: Node, /, *, min_volume: float = 1e-6
) -> tuple[Interference, ...]:
    """Return the pairs of parts that share material.

    Parts that only touch don't interfere, and neither do parts that share
    ``min_volume`` cubic millimetres or less. Of two parts on different kernels, the
    second is converted to the kernel of the first. If a kernel can't intersect a pair,
    ``KernelError`` names it.
    """
    if not min_volume >= 0:
        raise ValueError("min_volume must be at least zero")
    parts = placed(tree)
    boxes = [bounds(part.shape) for part in parts]
    converted: dict[tuple[int, KernelName], Shape] = {}
    found = []
    for i, j in combinations(range(len(parts)), 2):
        if not _overlap(boxes[i], boxes[j]):
            continue
        first, second = parts[i], parts[j]
        key = j, first.shape.kernel
        try:
            if key not in converted:
                converted[key] = convert(second.shape, kernel=first.shape.kernel)
            shared = intersection(first.shape, converted[key])
        except KernelError as error:
            raise KernelError(
                f"interferences: {_name(first.path)} with {_name(second.path)}: {error}"
            ) from error
        if shared is None:
            continue
        size = volume(shared)
        if size > min_volume:
            found.append(Interference(first.path, second.path, size, shared))
    return tuple(found)


class Preview:
    """An assembly that a notebook shows in 3D. Made by ``preview()``."""

    __slots__ = ("_tree",)

    def __init__(self, tree: Node) -> None:
        self._tree = tree

    def __repr__(self) -> str:
        return str(self._tree)

    def _repr_mimebundle_(
        self,
        include: Container[str] | None = None,
        exclude: Container[str] | None = None,
    ) -> dict[str, str]:
        return bundle(repr(self), lambda: drawn(self._tree), include, exclude)


def preview(tree: Node, /) -> Preview:
    """Show an assembly in a notebook, in 3D and in its colours.

    Put it at the end of a cell. The tree itself shows as an outline there. Outside
    notebooks, use ``solidfunc.view.show(tree)``.
    """
    return Preview(_checked(tree))


def drawn(tree: Node, /, *, chord_tolerance: float | None = None) -> list[Drawn]:
    """What to draw for a tree: each part object is tessellated once."""
    meshes: dict[int, Mesh] = {}
    items = []
    live = _live(tree)
    for p in live.walk():
        if id(p.part) not in meshes:
            meshes[id(p.part)] = tessellate(p.part, chord_tolerance=chord_tolerance)
        color = DEFAULT_COLOR if p.color is None else p.color
        items.append(Drawn(meshes[id(p.part)], color, plane_of(p.location)))
    return items


def _checked(tree: object) -> Node:
    if not isinstance(tree, Node):
        raise TypeError(
            f"expected an assembly made with node(), not {type(tree).__name__}"
        )
    return tree


def _live(tree: Node) -> Node:
    """The tree with a solidfunc shape for every part."""

    def load(part: Any) -> Any:
        if isinstance(part, Shape):
            return part
        # A node, because the part may be an assembly. solidfunc reads only STEP.
        return from_cad_interface(part, accept=["step"]).map_parts(import_shape)

    return _checked(tree).map_parts(load)


def _overlap(a: Bounds, b: Bounds) -> bool:
    return all(
        min(a.max[i], b.max[i]) - max(a.min[i], b.min[i]) > _CONTACT for i in range(3)
    )


def _name(path: PartPath) -> str:
    return repr("/".join(map(str, path)))
