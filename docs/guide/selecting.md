# Selecting faces and edges

To round an edge or place something on a face, you first select it. solidfunc has no
selector syntax: you get all faces or edges and filter them in Python.

```python
import solidfunc as sf

block = sf.box(size_x=60, size_y=40, size_z=20)
pocket = sf.translate(sf.cylinder(radius=12, height=20), z=8)
part = block - pocket
```

`sf.faces(part)`, `sf.edges(part)`, and `sf.vertices(part)` return tuples. You can also
ask within a part: `sf.edges(face)` gives the edges around a face, including the rims of
its holes, and `sf.faces(edge)` the faces that meet at an edge.

## What you can filter by

| Face | |
| --- | --- |
| `kind` | `"plane"`, `"cylinder"`, `"cone"`, and others |
| `centroid` | centre of the face |
| `area` | in mm² |
| `planar_normal` | outward direction of a flat face, else `None` |

| Edge | |
| --- | --- |
| `kind` | `"line"`, `"circle"`, `"ellipse"`, and others |
| `start`, `end` | endpoints |
| `length` | in mm |
| `line_direction` | direction of a straight edge, else `None` |
| `circle_center`, `circle_radius` | for circles and arcs, else `None` |

In an editor with type checking, a misspelled kind such as `"cylindre"` is marked as an
error.

## Common patterns

**The top face** is the one with the highest middle:

```python
top = max(sf.faces(part), key=lambda face: face.centroid[2])
```

**The rim of a hole** is a circular edge of that face:

```python
rim = [edge for edge in sf.edges(top) if edge.kind == "circle"]
```

**The upright edges** run along Z and lie between two faces:

```python
upright = [
    edge
    for edge in sf.edges(part)
    if edge.line_direction
    and abs(edge.line_direction[2]) > 0.999
    and len(sf.faces(edge)) == 2
]
```

The last condition leaves out the seam of the pocket: a round wall is one face that meets
itself along a straight line. That line is also an edge, but it can't be rounded.

**The edges between two faces** are the ones both have:

```python
front = min(sf.faces(part), key=lambda face: face.centroid[1])
shared = set(sf.edges(top)) & set(sf.edges(front))
```

**Holes of one size** are found by radius. Compare with a tolerance, not with `==`:

```python
import math

bores = [
    edge
    for edge in sf.edges(part)
    if edge.circle_radius and math.isclose(edge.circle_radius, 12, abs_tol=1e-6)
]
```

## Use the selection

`fillet` rounds edges, and `chamfer` bevels them:

```python
rounded = sf.fillet(part, upright, radius=6)

top = max(sf.faces(rounded), key=lambda face: face.centroid[2])
rim = [
    edge
    for edge in sf.edges(top)
    if edge.circle_radius and math.isclose(edge.circle_radius, 12, abs_tol=1e-6)
]
finished = sf.chamfer(rounded, rim, setback=1.5)
```

<!-- render: finished -->
![A block with round corners and a chamfered pocket](../images/pocket.png)

## A selection belongs to one shape

The code above selects the top face again after the fillet, because `fillet` returned a new
shape. Using edges of the old shape raises `ValueError`:

```python
try:
    sf.chamfer(rounded, bores, setback=1.5)
except ValueError as error:
    print(error)
```

An edge that is listed twice counts once.

To avoid selecting twice, change edges in the order in which they are easiest to find.
If a round or bevel does not fit, the kernel raises `KernelError`; try a smaller one.

!!! note "Kinds can depend on the kernel"

    Flat faces, drilled holes, and straight edges are reported alike everywhere. The
    walls of swept and lofted solids are not: a swept pipe has `"spline"` walls on
    SolidCore and `"cylinder"` walls on the other kernels. The same goes for extruded
    arcs, such as the corners of a rounded rectangle and the ends of a slot, and for their
    edges. Select those by position or area instead.

Reference: [Selecting and finishing](../reference/selecting.md)
