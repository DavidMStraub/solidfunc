# Assemblies

A union merges parts into one solid. In an assembly, each part keeps its own name, colour,
and place, and the parts stay separate in the STEP file.

## Put parts together

An assembly is a tree of nodes. A node is either a part at a place, or a group of other
nodes:

```python
import solidfunc as sf
from solidfunc import assembly


def top(part):
    return max(sf.faces(part), key=lambda face: face.centroid[2])


block = sf.box(size_x=80, size_y=50, size_z=30)
case = sf.shell(block, [top(block)], thickness=4)
lid = sf.box(size_x=80, size_y=50, size_z=5)

on_top = assembly.location_on(sf.Plane.from_face(top(case), x_dir=(1, 0, 0)))
box = assembly.node(
    name="box",
    children=[
        assembly.node(case, name="case", color="#6fa0bc"),
        assembly.node(lid, name="lid", color="#e0a03080", location=on_top),
    ],
)
```

<!-- render: box -->
![A case with a see-through lid](../images/box.png)

`location_on` turns a plane into a location, so you can place a part on a face of another
one, as `place` does for shapes. The last two digits of a colour are its opacity.

Locations are worked out once. There are no joints or constraints: if you change the
case, run the script again and the lid moves along.

## Check that the parts fit

`interferences` lists the pairs of parts that occupy the same space. Parts that only
touch don't count:

```python
assert not assembly.interferences(box)

sunk = assembly.location_on(sf.Plane(origin=(0, 0, 28)))
wrong = assembly.node(
    children=[
        assembly.node(case, name="case"),
        assembly.node(lid, name="lid", location=sunk),
    ]
)
for clash in assembly.interferences(wrong):
    print(clash.first, clash.second, f"{clash.volume:.0f} mm³")
```

`distance` measures the gap between two shapes, for example the play of a pin in its hole:

```python
plate = sf.box(size_x=30, size_y=30, size_z=5)
bored = plate - sf.cylinder(radius=5.2, height=5)
pin = sf.cylinder(radius=5, height=20)
print(f"{sf.distance(bored, pin):.2f} mm")  # 0.20 mm
```

It works on shapes where they stand. For the parts of an assembly, take them from
`assembly.placed(box)`.

## Use a part several times

Build the part once and use it in several nodes. The STEP file then holds it once too.
Give it a part number with `Product`:

```python
foot = assembly.node(
    sf.cylinder(radius=5, height=4),
    product=assembly.Product(name="Foot", number="F-10"),
    color="#303030",
)
feet = [
    assembly.node(
        foot,
        name=f"foot {i}",
        location=assembly.location_on(sf.Plane(origin=(x, y, -4))),
    )
    for i, (x, y) in enumerate([(-30, -15), (30, -15), (-30, 15), (30, 15)], 1)
]
device = assembly.node(name="device", children=[box, *feet])
```

## View and export

```python
assembly.export_step(device, "device.step")
```

In a notebook, `assembly.preview(device)` at the end of a cell shows the assembly in 3D.
`device` alone prints its outline.

`assembly.import_step("device.step")` reads the tree back, with the parts apart.

Nodes come from [cad-assembly](https://github.com/DavidMStraub/cad-assembly), a separate
library that works with parts from any CAD library that can export STEP. Its README shows
how to find, change, and number parts in a larger tree.

Reference: [Assemblies](../reference/assemblies.md)
