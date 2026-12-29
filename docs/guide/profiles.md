# Profiles and solids

To make a solid from a drawing, you join curves into a closed path, fill the path to get a
profile, and then extrude, revolve, sweep, or loft the profile.

| | What it is | Made with |
| --- | --- | --- |
| **Curve** | one line, arc, ellipse, or spline | `line`, `arc`, `arc_through`, `circle`, `ellipse`, `spline`, `bezier` |
| **Path** | curves joined end to end | `polyline`, `polygon`, `rectangle`, `slot`, `regular_polygon`, `path` |
| **Profile** | a filled area, with or without holes | `profile` |

`extrude`, `revolve`, and `sweep` need a profile. Curves and paths serve as boundaries, or as
the route of a sweep.

## Draw an outline

Common outlines have their own functions. `rectangle` can round its corners, `slot` takes
the centres of its two ends, and `regular_polygon` makes hexagons and the like:

```python
import solidfunc as sf

outline = sf.rectangle(size_x=60, size_y=30, corner_radius=5)
slot = sf.slot((-20, -5), (-20, 5), width=6)
nut = sf.regular_polygon(sides=6, inradius=6.5, center=(10, 0))  # 13 mm across flats
cover = sf.extrude(sf.profile(outline, holes=[slot, nut]), distance=4)
```

For other straight-sided outlines, use `polygon`. For anything else, join pieces with
`path`. Each piece must start where the last one ended:

```python
import solidfunc as sf

slot = sf.path(
    [
        sf.line((-20, -8), (20, -8)),
        sf.arc_through((20, -8), (28, 0), (20, 8)),
        sf.line((20, 8), (-20, 8)),
        sf.arc_through((-20, 8), (-28, 0), (-20, -8)),
    ]
)
plate = sf.profile(slot, holes=[sf.circle(radius=4, center=(x, 0)) for x in (-20, 20)])
link = sf.extrude(plate, distance=6)
```

<!-- render: link -->
![A flat link with round ends and two holes](../images/link.png)

## Combine profiles

Profiles can be added, subtracted, and intersected with `+`, `-`, and `&`, like solids.
Arcs stay exact.

`offset` moves the whole boundary outwards, or inwards with a negative distance. The
difference of a profile and its offset is a wall of constant thickness:

```python
outer = sf.profile(sf.rectangle(size_x=50, size_y=30)) + sf.profile(
    sf.circle(radius=15, center=(25, 0))
)
frame = sf.extrude(outer - sf.offset(outer, distance=-3), distance=10)
```

<!-- render: frame -->
![A thin-walled frame with one round end](../images/frame.png)

Growing outwards rounds the corners. For a rounded rectangle, use `corner_radius`. To round
chosen corners, pass them to `fillet`. `corners` lists the corners of a profile as points
on its plane:

```python
ell = sf.profile(sf.polygon([(0, 0), (40, 0), (40, 10), (10, 10), (10, 30), (0, 30)]))
bracket = sf.fillet(ell, [(10, 10)], radius=6)
softened = sf.fillet(bracket, sf.corners(bracket), radius=2)
```

SolidCore, the default kernel, rounds corners between straight lines only. Where a corner
touches an arc or a spline, round the edge of the solid instead.

## Ways to make a solid

**Extrude** moves a profile straight along its plane's normal, as above. `twist_deg` turns
it on the way, about the origin of its plane:

```python
bar = sf.extrude(
    sf.profile(sf.rectangle(size_x=8, size_y=8)), distance=40, twist_deg=90
)
```

**Revolve** turns it around an axis that lies in its plane. Draw half the cross-section,
on one side of the axis:

```python
upright = sf.Plane(y_dir=(0, 0, 1))
half = sf.polygon([(4, 0), (20, 0), (20, 5), (9, 8), (9, 20), (4, 20)], plane=upright)
hub = sf.revolve(sf.profile(half), axis_direction=(0, 0, 1))
```

<!-- render: hub -->
![A turned hub with a bore](../images/hub.png)

The bore is there because the outline starts 4 mm from the axis. Holes in the profile
become closed channels around the axis.

**Sweep** moves a profile along a path. The profile must lie at the start of the path, at a
right angle to it. `Plane.from_normal` makes that plane:

```python
route = sf.polyline([(0, 0, 0), (40, 0, 0), (40, 40, 0)])
start = sf.Plane.from_normal(origin=route.point_at(0), normal=route.tangent_at(0))
ring = sf.profile(
    sf.circle(radius=8, plane=start), holes=[sf.circle(radius=6, plane=start)]
)
tube = sf.sweep(ring, route)
```

<!-- render: tube -->
![A tube with a mitred corner](../images/tube.png)

Sharp corners between straight segments are mitred.

**Sweep along a helix** with `sweep_helix`, for springs and threads. The profile stands
beside the axis, in a plane that contains it. `pitch` is the distance from one turn to the
next:

```python
wire = sf.profile(sf.circle(radius=1, center=(10, 0), plane=upright))
spring = sf.sweep_helix(wire, axis_direction=(0, 0, 1), pitch=4, turns=5)
```

For a thread, draw the groove and subtract it from a rod. Let the groove stick out a little
past the rod's surface:

```python
groove = sf.polygon([(4.2, -0.6), (4.2, 0.6), (3.3, 0.1), (3.3, -0.1)], plane=upright)
cutter = sf.sweep_helix(
    sf.profile(groove), axis_direction=(0, 0, 1), pitch=1.25, turns=12
)
threaded = sf.translate(sf.cylinder(radius=4, height=18), z=-2) - cutter
```

**Loft** blends between profiles on different planes:

```python
bottom = sf.profile(sf.circle(radius=25))
top = sf.profile(sf.rectangle(size_x=60, size_y=40, plane=sf.Plane(origin=(0, 0, 50))))
duct = sf.loft([bottom, top])
```

<!-- render: duct -->
![A transition from a circle to a rectangle](../images/duct.png)

Sections for a loft can't have holes. For a hollow duct, make a second, smaller loft and
subtract it, or use `shell`.

## Start from a primitive

`box`, `cylinder`, `cone`, `sphere`, and `torus` make solids directly. They are centred on
the Z axis and rise from z = 0. `shell` hollows out a solid:

```python
block = sf.box(size_x=60, size_y=40, size_z=25)
lid_side = max(sf.faces(block), key=lambda face: face.centroid[2])
tray = sf.shell(block, [lid_side], thickness=2)
```

<!-- render: tray -->
![An open box with thin walls](../images/tray.png)

The faces you list are left open. The outside keeps its size, unless you pass
`side="outward"`.

Reference: [Profiles](../reference/profiles.md), [Solids](../reference/solids.md)
