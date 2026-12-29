# Placing and combining

Primitives are created at the origin. You can move them by coordinates or place them on a
plane, such as a face of another part.

## Move by coordinates

`translate`, `rotate`, and `mirror` work in world coordinates and return a moved copy:

```python
import solidfunc as sf

post = sf.translate(sf.cylinder(radius=4, height=20), x=20, z=5)
leaning = sf.rotate(post, axis_direction=(0, 1, 0), angle_deg=15)
other = sf.mirror(post, normal=(1, 0, 0))
```

If the position depends on the size of another part, place the shape on a plane instead, so
that you don't have to calculate the position yourself.

## Place on a plane

A `Plane` has an origin, an X and a Y direction, and a normal. `place` moves
an object from world XY onto the plane. Its base then lies on the plane, and its height
follows the normal.

`Plane.from_face` makes a plane from a flat face:

```python
body = sf.box(size_x=50, size_y=30, size_z=12)
top = sf.Plane.from_face(
    max(sf.faces(body), key=lambda face: face.centroid[2]), x_dir=(1, 0, 0)
)

stud = sf.cylinder(radius=4, height=5)
brick = sf.union(body, *(sf.place(stud, top.offset(x=x)) for x in (-15, 0, 15)))
```

<!-- render: brick -->
![A block with three studs on top](../images/brick.png)

If you make the body taller, the studs move with it. `offset` moves the plane along its own
directions, so on a face `offset(z=-3)` is always 3 mm into the material.

A face defines only the normal. Pass `x_dir` if the direction of X on the face matters.

There are two other ways to make a plane:

- `sf.Plane(origin=..., x_dir=..., y_dir=...)` from two directions
- `sf.Plane.from_normal(normal=..., origin=...)` when only the normal matters

## Combine solids

| Operator | Function | Result |
| --- | --- | --- |
| `a + b` | `union(a, b, ...)` | material in any of them |
| `a - b` | `difference(a, b)` | material in `a` but not in `b` |
| `a & b` | `intersection(a, b)` | material in both |

To combine many shapes, call `union(*shapes)` once instead of adding them in a loop: the
kernel then does it in one operation.

The operators and the functions treat an empty result differently. `a - b` and `a & b`
raise `EmptyResultError`, and the functions return `None`. Use the functions to test whether
shapes overlap:

```python
far_away = sf.translate(stud, x=500)
assert sf.intersection(body, far_away) is None  # they don't touch
```

## Repeat a part

There are no functions for patterns, because a Python loop does the same. For a grid, offset
the plane in both directions:

```python
hole = sf.cylinder(diameter=4, height=20)
grid = [
    sf.place(hole, top.offset(x=x, y=y, z=-15)) for x in (-20, 0, 20) for y in (-10, 10)
]
drilled = body - sf.union(*grid)
```

For a circle, place the first one and rotate copies of it around the normal of the plane:

```python
first = sf.place(hole, top.offset(x=10, z=-15))
ring = [
    sf.rotate(
        first, axis_origin=top.origin, axis_direction=top.normal, angle_deg=60 * i
    )
    for i in range(6)
]
flange = body - sf.union(*ring)
```

## Cut along a plane

`split` cuts a solid in two and returns both parts. The first is the one on the side that
the plane's normal points to:

```python
middle = sf.Plane(origin=(0, 0, 6))
upper, lower = sf.split(brick, middle)
```

If the plane misses the solid, one of the two is `None`. To look inside a part, split it and
show one half.

`section` returns only the flat region where the plane cuts the solid, as a
[profile](profiles.md):

```python
outline = sf.section(brick, middle)
spacer = sf.extrude(outline, distance=2)  # a slice with the same outline
```

It is `None` if the plane misses the solid. A flat face that lies in the plane counts, so
the plane through the top of a box gives its top face.

## Avoid coinciding faces

Let cutters stick out a little past the material. When two faces coincide exactly,
rounding errors can leave a thin skin.

Reference: [Placing and combining](../reference/changing.md)
