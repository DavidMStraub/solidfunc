# solidfunc API reference

Import the package as `import solidfunc as sf`. Everything listed here is
available at the package root.

Lengths and coordinates are in millimetres, volumes are in cubic millimetres,
and angles are in degrees. Geometry operations preserve their inputs.

Points: a 2-tuple `(x, y)` is a point on the curve's plane, world XY unless
`plane=` is given, and a 3-tuple `(x, y, z)` is a world point. A call that
mixes them, or gives 3-tuples together with `plane=`, raises `ValueError`.
A `_deg` suffix always names an angle in degrees; a polynomial degree is
spelled `degree`.

`Point2D` and `Point3D` are coordinate tuple aliases. `Bounds` is a named
tuple `(min, max)` of XYZ corners with `.size` and `.center` properties. Instantiate `Plane` directly or use one of its factories. `Mesh`
is a dataclass that can also be constructed directly. The native geometry
and topology types are created by the functions listed below.

## Kernels

solidfunc runs on SolidCore (`"solidcore"`), springrep (`"springrep"`), and
OCCT (`"occt"`), and can use several in one program. `KernelName` is the
literal type of these names. Every `Shape` keeps the kernel that built it,
`shape.kernel`, and every operation on a shape runs
there, as do its faces, edges, and vertices. Curves, paths, and profiles
belong to no kernel. Building from scratch, such as a primitive, an
extrusion, a loft, or an import, uses the current kernel: `SOLIDFUNC_KERNEL`
at start-up (default `solidcore`), then `set_kernel` or `kernel`.

| Signature | Behavior |
| --- | --- |
| `kernel(name: KernelName, /)` | Context manager: new shapes are built on the named kernel inside the `with` block. Blocks nest, and each thread and task has its own. |
| `set_kernel(name: KernelName, /) -> None` | Builds new shapes on the named kernel from now on; a `kernel` block still wins inside it. |
| `current_kernel() -> KernelName` | The kernel that builds new shapes. |
| `available_kernels() -> tuple[KernelName, ...]` | The installed kernels, loading each one to find out. |
| `convert(shape: Shape, /, *, kernel: KernelName) -> Shape` | Rebuilds a shape on another kernel: the target kernel reads it through `__cad_interface__`, in STEP, as `import_shape` reads a part from another library. Geometry carries over to the kernels' precision; references to faces, edges, and vertices do not, and faces may be split differently. A shape already on that kernel is returned as it is. |

Shapes from different kernels don't mix: a boolean of two, or a fillet with
edges from a shape on another kernel, raises `ValueError`. An unknown kernel
name raises `ValueError`, and one that is not installed raises `ImportError`.

## Placement frames

| Signature | Behavior |
| --- | --- |
| `Plane(*, origin: Point3D = (0.0, 0.0, 0.0), x_dir: Point3D = (1.0, 0.0, 0.0), y_dir: Point3D = (0.0, 1.0, 0.0))` | Keeps the supplied X direction and makes Y perpendicular to it. The default frame is world XY. |
| `Plane.from_normal(*, normal: Point3D, origin: Point3D = (0.0, 0.0, 0.0), x_dir: Point3D \| None = None) -> Plane` | Points local Z along `normal` and projects the optional X direction onto the plane. |
| `Plane.from_face(face: Face, /, *, x_dir: Point3D \| None = None) -> Plane` | Uses a planar face's centroid and outward normal. Projects the optional X direction onto the plane. |
| `Plane.point(x: float, y: float, z: float = 0.0) -> Point3D` | Converts local frame coordinates to world coordinates. |
| `Plane.offset(*, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> Plane` | Moves the frame by offsets along its own X, Y, and normal directions, keeping its orientation. |
| `place(item: Shape \| Curve \| Path \| Profile, onto: Plane, /)` | Carries a copy from world XY onto the plane: the origin to `onto.origin`, world X, Y, and Z onto the plane's X, Y, and normal. The result has the type of the input. A primitive lands centred on the plane with its base on it, and a curve or profile drawn on world XY lands on the plane; arcs stay exact. |

## Curves, paths, and profiles

A `Curve` is one directed line, arc, ellipse, or spline in space. A `Path`
is a chain of connected curves, exposed by `.curves`. Both are boundaries; a
`Profile` is a flat region on a plane, and only a `Profile` becomes a solid:
`extrude`, `revolve`, `sweep`, and `loft` raise `TypeError` for a curve or
path where they need a profile.

A curve drawn with `(x, y)` points knows its plane, `.plane`; one through
world points has `.plane` `None`. Both have world `.start` and `.end` points
and `.is_closed`. A `Path` has `.is_closed`, `.point_at(parameter)`, and
`.tangent_at(parameter)`.

| Signature | Behavior |
| --- | --- |
| `line(start, end, /, *, plane: Plane \| None = None) -> Curve` | Directed segment between distinct endpoints, `(x, y)` on the plane or `(x, y, z)` in the world. |
| `arc(*, center: Point2D, radius: float, start_angle_deg: float, sweep_angle_deg: float, plane: Plane = Plane()) -> Curve` | Circular arc. Start is measured counterclockwise from the plane's X direction. Sweep is positive counterclockwise about the plane's normal or negative clockwise, up to one full turn. |
| `circle(*, radius: float \| diameter: float, center: Point2D = (0.0, 0.0), plane: Plane = Plane()) -> Curve` | Full circle starting at its +X point and going counterclockwise. Give exactly one of `radius` or `diameter`. |
| `arc_through(start, through, end, /, *, plane: Plane \| None = None) -> Curve` | Circular arc between two points by way of a third. The points must be distinct and not on one line. Three world points make the arc's own plane, facing mostly along +X, +Y, or +Z. |
| `ellipse(*, radius_x: float, radius_y: float, center: Point2D = (0.0, 0.0), rotation_deg: float = 0.0, plane: Plane = Plane()) -> Curve` | Full ellipse starting at its own +X point and going counterclockwise. Either radius may be the larger. |
| `spline(points, /, *, closed: bool = False, start_tangent=None, end_tangent=None, plane: Plane \| None = None) -> Curve` | Curve through the given points: a smooth cubic through at least three points (a parabola through exactly three). `start_tangent` and `end_tangent` are directions, given like the points, in which the curve leaves the first point and arrives at the last; only their direction counts, and with one or both, two points are enough. `closed=True` returns to the first point and is smooth there too, so it makes a whole outline, and takes no tangents. Every kernel gets the same curve. |
| `bezier(control_points, /, *, plane: Plane \| None = None) -> Curve` | Curve shaped by 3 to 10 control points: a Bézier curve. It passes through the first and last only, and is pulled towards the others. |
| `polyline(points, /, *, plane: Plane \| None = None) -> Path` | Straight segments through at least two points. Open unless the last point repeats the first. |
| `polygon(points, /, *, plane: Plane \| None = None) -> Path` | Closed straight-edged outline through at least three vertices in boundary order. Closure is automatic. |
| `rectangle(*, size_x: float, size_y: float, center: Point2D = (0.0, 0.0), plane: Plane = Plane()) -> Path` | Closed rectangle around `center`, with sides along the plane's X and Y. |
| `path(pieces: Iterable[Curve \| Path], /) -> Path` | Joins curves and paths end to end, on a plane or in space, so straight segments, arcs, and splines can be mixed. Neighbouring ends must be within 1e-7 mm. The same tolerance determines closure. |
| `profile(outer: Curve \| Path, /, *, holes: Iterable[Curve \| Path] = ()) -> Profile` | Fills a simple closed boundary, either winding. All boundaries must lie on one plane to 1e-7 mm: the plane of the first curve drawn on one, else the plane through the outer boundary's world points, facing mostly along +X, +Y, or +Z. `.plane` returns it. Holes must be closed, strictly inside the outer boundary, and mutually disjoint. |

### Combining and changing profiles

A profile can hold several separate areas, each with its own holes, as when
a cut splits it in two. Its `repr` says how many. `extrude`, `revolve`, and
`sweep` build every area and unite the solids; `loft` needs sections of one
area each.

| Signature | Behavior |
| --- | --- |
| `a + b`, `a - b`, `a & b` | Union, difference, and intersection of two profiles on one plane (to 1e-7 mm; facing either way). `-` and `&` raise `EmptyResultError` when nothing remains; `union`, `difference`, and `intersection` take profiles too, the last two returning `None` instead. Arcs stay exact. |
| `offset(profile: Profile, /, *, distance: float) -> Profile` | Moves every boundary by `distance` mm: outward, away from the material, when positive, so corners grow round and holes shrink; inward when negative, so concave corners become arcs. Areas that grow into each other merge. |
| `corners(profile: Profile, /) -> tuple[Point2D, ...]` | The sharp corners, where boundary curves meet at an angle, as points in the profile's plane; outer boundaries before their holes. |
| `fillet(profile: Profile, corners: Iterable[Point2D], /, *, radius: float) -> Profile` | Rounds the given corners, points from `corners(profile)`, with arcs tangent to both curves. A point that is not a corner raises `ValueError`. |

Kernel differences: SolidCore has no 2D corner fillet, and `fillet` of a
profile raises `KernelError` there. SolidCore and springrep offset profiles
bounded by lines and arcs only, and springrep combines and fillets only
those; it also refuses an offset that would split an area or swallow an
edge, where the other kernels return the pieces, or raise
`EmptyResultError` when nothing remains.

Path evaluation uses a dimensionless parameter on [0, 1]. Each curve, a
straight segment or a whole spline, covers an equal share of the interval.
Within a spline the share follows its normalized knot parameter, and within an
arc its angle. An ellipse passes its quarter points at quarter shares; between
them the parameter depends on the kernel.

## Building solids

`Shape` holds a native solid B-rep, which can contain disconnected regions.

| Signature | Behavior |
| --- | --- |
| `box(*, size_x: float, size_y: float, size_z: float) -> Shape` | Box with positive sizes, centred in X and Y, rising from z = 0 to `size_z`. |
| `cylinder(*, radius: float \| diameter: float, height: float) -> Shape` | Cylinder on the Z axis, rising from z = 0 to `height`. Give exactly one of `radius` or `diameter`. |
| `sphere(*, radius: float \| diameter: float) -> Shape` | Sphere on the Z axis resting on z = 0, so its centre is at z = `radius`. Give exactly one of `radius` or `diameter`. |
| `cone(*, base_radius: float \| base_diameter: float, top_radius: float \| top_diameter: float, height: float) -> Shape` | Cone or frustum on the Z axis, rising from z = 0 to `height`. The base is positive; the top is zero for a pointed cone, may be larger than the base, and may not equal it. Give one of radius or diameter for each end. |
| `torus(*, major_radius: float, minor_radius: float) -> Shape` | Ring torus around the Z axis resting on z = 0. `major_radius` reaches the centre of the tube and is larger than the tube's `minor_radius`. |
| `extrude(profile: Profile, *, distance: float) -> Shape` | Extrudes by a finite, nonzero signed distance along the normal of the profile's plane. |
| `revolve(profile: Profile, *, axis_direction: Point3D, axis_origin: Point3D = (0.0, 0.0, 0.0), angle_deg: float = 360.0) -> Shape` | Revolves a profile around a world axis in its plane. SolidCore refuses holes. Angle is greater than zero and at most 360 degrees. |
| `loft(sections: Iterable[Profile \| Curve \| Path], /, *, degree: int = 1) -> Shape` | Caps a solid through profiles, matched automatically, or through closed flat curves and paths with corresponding curves; not both. Sections must be flat and without holes, and a path that crosses itself raises `ValueError`. `degree` is the polynomial degree in the direction through the sections. |
| `sweep(profile: Profile, path: Path \| Curve, /) -> Shape` | Sweeps a profile, including any holes, from the start of the path. The profile's plane must pass through the path's start, with its normal along the starting tangent. Sharp corners between straight segments are mitred; an arc must join its neighbours smoothly. |

Primitives share one convention: centred in local XY with the base at
z = 0. Position them with `place`, `translate`, `rotate`, or `mirror`.

## Transformations and booleans

| Signature | Behavior |
| --- | --- |
| `translate(shape: Shape, *, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> Shape` | Moves a copy by signed offsets along the world axes. |
| `rotate(shape: Shape, *, axis_direction: Point3D, angle_deg: float, axis_origin: Point3D = (0.0, 0.0, 0.0)) -> Shape` | Rotates a copy about the line through `axis_origin` in the nonzero direction `axis_direction`. Positive angles follow the right-hand rule. |
| `mirror(shape: Shape, *, normal: Point3D, origin: Point3D = (0.0, 0.0, 0.0)) -> Shape` | Reflects a copy across the plane through `origin` with the specified normal. |
| `union(shape: Shape, /, *shapes: Shape) -> Shape` | Material in any operand; also takes profiles, see above. `union(*parts)` combines many shapes in one kernel operation. `left + right` unites two. |
| `intersection(left: Shape, right: Shape, /) -> Shape \| None` | Material in both operands. Returns `None` if empty. `left & right` is the same operation but raises `EmptyResultError` instead. |
| `difference(left: Shape, right: Shape, /) -> Shape \| None` | Material in `left` after removing `right`. Returns `None` if empty. `left - right` is the same operation but raises `EmptyResultError` (a `ValueError` subclass) instead, so chained subtraction never yields `None`. |

## Topology and finishing

A `Face` or `Edge` retains a reference to the exact `Shape` object it came
from. Edges returned by `edges(face)` belong to that same shape and can be
used with `fillet()` or `chamfer()`. After an operation creates a new shape,
query that result for its own edge references. Faces, edges, and vertices
compare equal and hash alike when they name the same entity of the same
shape object, so sets and `in` work across queries. `fillet()` and
`chamfer()` treat repeated references to one edge as a single edge.

Topology references expose read-only data for filtering with ordinary
Python, for example
`[e for e in edges(plate) if e.line_direction and abs(e.line_direction[2]) == 1]`
for the edges parallel to Z.

| Attribute | Value |
| --- | --- |
| `Face.kind` | `FaceKind`: `"plane"`, `"cylinder"`, `"cone"`, `"sphere"`, `"torus"`, `"spline"`, `"revolution"`, `"blend"`, or `"sweep"`. A round on a straight edge is a `"cylinder"`; the corner of three rounds is a `"sphere"`. How a surface is stored depends on the kernel: on SolidCore, surfaces from `loft` and `sweep` are often `"spline"`, even where another kernel stores a cylinder. |
| `Face.area` | Area in square millimetres. |
| `Face.centroid` | Area centroid. |
| `Face.planar_normal` | Outward unit normal of a planar face, else `None`. |
| `Edge.kind` | `EdgeKind`: `"line"`, `"circle"`, `"ellipse"`, `"polyline"`, `"spline"`, or `"intersection"`. |
| `Edge.start`, `Edge.end` | Endpoints in the edge's direction; equal for a closed edge. |
| `Edge.line_direction` | Unit vector from `start` to `end` for a line edge, else `None`. Its sign follows the edge's direction; axis-aligned values are exact. |
| `Edge.circle_center`, `Edge.circle_radius` | For circles and arcs, else `None`. |
| `Edge.length` | Trimmed length in millimetres. |
| `Vertex.point` | XYZ position. |

`EdgeKind` and `FaceKind` are `Literal` string types: kinds are plain strings
at runtime, and a type checker rejects a misspelled comparison such as
`face.kind == "cylindre"`.

| Signature | Behavior |
| --- | --- |
| `faces(scope: Shape \| Edge, /) -> tuple[Face, ...]` | Returns read-only faces of a shape or unique faces incident to an edge. |
| `edges(scope: Shape \| Face, /) -> tuple[Edge, ...]` | Returns read-only edges of a shape or the unique boundary edges of a face, including hole rims. |
| `vertices(scope: Shape \| Face \| Edge, /) -> tuple[Vertex, ...]` | Returns unique topological vertices, including vertices on face holes. |
| `fillet(shape: Shape, edges: Iterable[Edge], /, *, radius: float) -> Shape` | Rounds selected edges on a copy. The references must come from this exact shape. |
| `chamfer(shape: Shape, edges: Iterable[Edge], /, *, setback: float) -> Shape` | Bevels selected edges on a copy with equal setbacks along the adjacent faces. The references must come from this exact shape. |
| `shell(shape: Shape, open_faces: Iterable[Face], /, *, thickness: float, side: Literal["inward", "outward"] = "inward") -> Shape` | Hollows a copy into a wall of constant positive `thickness`, removing `open_faces`. With no open faces the result is closed around an inner void. `"inward"` keeps the outer size; `"outward"` grows the shape, with sharp corners on a box. The references must come from this exact shape. |

## Measurement and STEP exchange

| Signature | Behavior |
| --- | --- |
| `bounds(shape: Shape) -> Bounds` | Returns the world-axis-aligned bounding box. |
| `volume(shape: Shape, *, relative_tolerance: float = 1e-9) -> float` | Returns enclosed volume. The requested relative integration tolerance is positive and dimensionless. |
| `area(shape: Shape, *, relative_tolerance: float = 1e-9) -> float` | Returns the surface area in square millimetres, every face counted once. |
| `centroid(shape: Shape, *, relative_tolerance: float = 1e-9) -> Point3D` | Returns the centroid of the volume, the centre of mass at uniform density. Unlike `bounds(shape).center`, it depends on where the material is. |
| `import_step(path: str \| PathLike[str], /) -> Shape` | Reads a STEP file and merges all closed solids into one shape, placed in world coordinates. Part identity is not kept. |
| `export_step(shape: Shape, path: str \| PathLike[str], *, name: str = "Part") -> None` | Writes STEP AP242, using `name` as the part label. Overwrites an existing file. |
| `import_shape(obj: object, /) -> Shape` | Imports a part or assembly from another CAD library that supports [`__cad_interface__`](https://github.com/DavidMStraub/cad-interface). For other libraries, such as CadQuery and build123d, export a STEP file and use `import_step`. An assembly becomes one shape with every part at its place, combined by a boolean union, so parts that touch or overlap merge; names and colours are not kept. To keep the parts apart, see [Assemblies](#assemblies). Each call converts the part, so import it once and reuse the result. |

## Exchange with other libraries

solidfunc exchanges shapes with other CAD libraries through the proposed
[`__cad_interface__`](https://github.com/DavidMStraub/cad-interface)
protocol, without either side importing the other. Users don't call the
protocol themselves:

- `import_shape` reads a part from any library that supports the protocol
  and can provide STEP, onto the current kernel. It raises `TypeError` for an object whose library
  doesn't support the protocol, and `ValueError` when the library can't
  provide STEP.
- Tools that support the protocol, such as viewers or meshers, accept a
  solidfunc `Shape` directly. Under the hood they receive the same STEP
  text that `export_step` writes. STEP is the only format solidfunc provides,
  on every kernel.

## Assemblies

Import the module with `from solidfunc import assembly`. An assembly is an immutable
tree of nodes, each with a part or with children. The first six names below are
[cad-assembly](https://github.com/DavidMStraub/cad-assembly)'s own, re-exported. That
library is independent of the CAD library the parts come from. Its README describes the
names in full, including how to find and change nodes.

| Signature | Behavior |
| --- | --- |
| `assembly.node(part=None, *, name=None, location=None, color=None, children=(), product=None) -> Node` | Places a part, or an assembly of `children`. The part is a `Shape`, another node, or an object of a library that supports `__cad_interface__`. |
| `assembly.Node` | The type of a node. `tree["front/left"]` finds one, and `with_changes`, `with_added`, and `without` return a changed tree. |
| `assembly.Location` | A rotation and a translation, relative to the parent node. Made with `translation`, `rotation`, or `frame`, and combined with `*`. |
| `assembly.Product` | Part number, revision, description, and other properties of a part or assembly. |
| `assembly.export_step(tree: Node, path) -> None` | Writes the tree as STEP AP242, with each shared part in the file once. `solidfunc.export_step` writes a single shape. |
| `assembly.import_step(path) -> Node` | Reads a STEP file as a tree. `solidfunc.import_step` merges it into one shape instead. |
| `assembly.location_on(plane: Plane, /) -> Location` | The location that places a part as `place(part, plane)` does. |
| `assembly.plane_of(location: Location, /) -> Plane` | The reverse: the plane onto which the location carries world XY. |
| `assembly.placed(tree: Node, /) -> tuple[PlacedShape, ...]` | Every part at its final place, as `(path, shape, color)`. Parts stay separate. A solidfunc shape stays on its kernel; a part from another library is imported once, onto the current kernel, and an assembly from another library is taken apart. |
| `assembly.interferences(tree: Node, /, *, min_volume: float = 1e-6) -> tuple[Interference, ...]` | The pairs of parts that share more than `min_volume` mm³, as `(first, second, volume, shape)`. Parts that only touch are not listed. Of two parts on different kernels, the second is converted to the kernel of the first. |
| `assembly.preview(tree: Node, /) -> Preview` | Shows the tree in 3D and in its colours at the end of a notebook cell. The tree itself shows as an outline. |

A path is a tuple such as `("front", "left")`, and `tree[path]` is its node, except
inside an assembly from another library.

## Errors

Invalid argument values can raise `ValueError`. The operators `-` and `&`
raise `EmptyResultError`, a `ValueError` subclass, when their result would be
empty; `difference()` and `intersection()` return `None` instead.
Kernel failures raise `KernelError` (a `RuntimeError` subclass), the same class on every kernel. Filesystem errors from STEP exchange
propagate as `OSError` subclasses.


## Visualization

| Signature | Behavior |
| --- | --- |
| `tessellate(shape: Shape, /, *, chord_tolerance: float \| None = None) -> Mesh` | Uses the kernel to approximate a shape with triangles and CAD outlines. Chord tolerance is a positive target deviation in millimetres and defaults to a value based on the shape's size. |
| `solidfunc.view.show(item: Shape \| assembly.Node, /, *, chord_tolerance: float \| None = None, screenshot: str \| PathLike[str] \| None = None, jupyter_backend: str = "static") -> None` | Uses optional PyVista to display a part, or an assembly in its colours, or save a PNG. In Jupyter the default is static. Install `pyvista[jupyter]` for the interactive `"client"` backend. |

A `Shape` that ends a notebook cell displays itself through
`_repr_mimebundle_`, with no extra Python packages. The bundle has the
shape's `repr`, a static isometric SVG, and HTML that replaces
the SVG with an interactive view once the browser has loaded
[vtk.js](https://github.com/Kitware/vtk-js) (a pinned version, from
cdn.jsdelivr.net). Frontends that don't run scripts, or have no internet
access, show the SVG.
