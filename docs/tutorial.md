# Tutorial: a bracket

In this tutorial you build an L-shaped bracket with screw holes and rounded corners.
You draw a profile, extrude it, and then select faces and edges to drill and round.

Install solidfunc first. If you work in a notebook, a part at the end of a cell is shown in
3D.

## 1. Draw the outline

The bracket has the same L-shaped cross-section over its whole width, so draw that
once and extrude it.

```python
import solidfunc as sf

width = 40
depth = 50
height = 40
thickness = 5

side = sf.Plane(origin=(0, width / 2, 0), y_dir=(0, 0, 1))
outline = sf.polygon(
    [
        (0, 0),
        (depth, 0),
        (depth, thickness),
        (thickness, thickness),
        (thickness, height),
        (0, height),
    ],
    plane=side,
)
```

`plane` sets the plane to draw on. The default is world XY. Here `y_dir` points up, so the
second number of each point is a height, and the outline is a side view of the bracket.
`polygon` connects the last point to the first.

Lengths are always in millimetres and angles in degrees.

## 2. Make it solid

```python
bracket = sf.extrude(sf.profile(outline), distance=width)
```

<!-- render: bracket -->
![An L-shaped solid with sharp edges](images/bracket-1.png)

`outline` is a closed path. `sf.profile` makes a filled area from it, and `sf.extrude`
extrudes that area along the plane's normal. The plane sits at `width / 2`, so the bracket
ends up centred on the Y axis.

## 3. Round the inner corner

Rounding the inner corner reduces the stress there. First find the edge. It runs along Y,
where the two legs meet:

```python
def along(edge, axis):
    """Whether a straight edge is parallel to the X (0), Y (1), or Z (2) axis."""
    return edge.line_direction is not None and abs(edge.line_direction[axis]) > 0.999


def distance_to_corner(edge):
    x, _, z = edge.start
    return abs(x - thickness) + abs(z - thickness)


inner = min(
    (edge for edge in sf.edges(bracket) if along(edge, 1)),
    key=distance_to_corner,
)
bracket = sf.fillet(bracket, [inner], radius=6)
```

<!-- render: bracket -->
![The bracket with a round inner corner](images/bracket-2.png)

This selects the edge along Y that is closest to the corner. Avoid selecting by index, such
as `sf.edges(bracket)[7]`, because the order can change when the part does.

`fillet` returns a new shape. Edges and faces selected earlier belong to the old shape and
can't be used with the new one, so select them again after each change.

## 4. Drill the holes

The holes belong on the inner faces of the two legs. Find each face, and use it as a
plane:

```python
def facing(shape, direction):
    """The largest flat face whose outside points in a direction."""
    return max(
        (
            face
            for face in sf.faces(shape)
            if face.planar_normal is not None
            and sum(a * b for a, b in zip(face.planar_normal, direction)) > 0.999
        ),
        key=lambda face: face.area,
    )


floor = sf.Plane.from_face(facing(bracket, (0, 0, 1)), x_dir=(1, 0, 0))
wall = sf.Plane.from_face(facing(bracket, (1, 0, 0)), x_dir=(0, 1, 0))

drill = sf.cylinder(diameter=5, height=thickness + 2)
into = -(thickness + 1)
holes = [
    sf.place(drill, floor.offset(y=-10, z=into)),
    sf.place(drill, floor.offset(y=10, z=into)),
    sf.place(drill, wall.offset(z=into)),
]
bracket = bracket - sf.union(*holes)
```

<!-- render: bracket -->
![The bracket with two holes in the floor and one in the wall](images/bracket-3.png)

`Plane.from_face` puts its origin at the middle of the face, with the normal pointing
out of the material. `place` then carries the drill, a cylinder standing on the ground,
onto that plane.

The drill starts 1 mm below the far side and ends 1 mm above the face. If a cutter ends
exactly on a face, a rounding error can leave a thin skin.

## 5. Round the outer corners

```python
ends = [
    edge
    for edge in sf.edges(bracket)
    if (along(edge, 2) and edge.start[0] > depth - 0.01)
    or (along(edge, 0) and edge.start[2] > height - 0.01)
]
bracket = sf.fillet(bracket, ends, radius=8)
```

<!-- render: bracket -->
![The finished bracket with rounded outer corners](images/bracket-4.png)

These are the upright edges at the front of the floor and the edges at the top of the
wall that run through its thickness.

## 6. Measure and export

```python
print(f"{sf.volume(bracket) / 1000:.1f} cm³")
print(sf.bounds(bracket).size)

sf.export_step(bracket, "bracket.step", name="Bracket")
```

STEP keeps the exact geometry, so holes stay true cylinders in the program that opens
the file.

## Make it reusable

To build brackets of other sizes, put the steps into `def bracket(*, width=40, depth=50, height=40, thickness=5):` and
return the shape. Faces and edges are selected by position and direction, so the holes and
rounds are also placed correctly on a wider or thicker bracket.

## Next

- [Profiles](guide/profiles.md): arcs, splines, holes, and lofts
- [Selecting faces and edges](guide/selecting.md): more ways to select
- [Assemblies](guide/assemblies.md): combine several parts
