"""Assemble a case, a lid, and four screws, and check that they fit."""

import solidfunc as sf
from solidfunc import assembly
from solidfunc.assembly import Node, Product, export_step, node

HOLES = [(x, y) for x in (-32, 32) for y in (-17, 17)]


def screw() -> sf.Shape:
    """An M4 screw: the head rests on z = 0, and the shank points down."""
    head = sf.cylinder(diameter=7, height=4)
    return head + sf.translate(sf.cylinder(diameter=4, height=16), z=-16)


def drilled(part: sf.Shape, *, diameter: float) -> sf.Shape:
    drill = sf.translate(sf.cylinder(diameter=diameter, height=100), z=-50)
    return part - sf.union(*(sf.translate(drill, x=x, y=y) for x, y in HOLES))


def bolted_lid(*, clearance: float = 0.5) -> Node:
    """Return the assembly. ``clearance`` is added to the 4 mm holes."""
    block = sf.box(size_x=80, size_y=50, size_z=30)
    pocket = sf.translate(sf.box(size_x=50, size_y=40, size_z=30), z=4)
    case = drilled(block - pocket, diameter=4 + clearance)
    lid = drilled(sf.box(size_x=80, size_y=50, size_z=5), diameter=4 + clearance)

    rim = sf.Plane(origin=(0, 0, 30))
    top = rim.offset(z=5)
    bolt = node(screw(), product=Product(name="Screw", number="M4x16"), color="#505050")
    screws = [
        node(
            bolt, name=f"screw {i}", location=assembly.location_on(top.offset(x=x, y=y))
        )
        for i, (x, y) in enumerate(HOLES, 1)
    ]
    return node(
        name="bolted lid",
        children=[
            node(case, name="case", color="#6fa0bc"),
            node(
                lid, name="lid", color="#e0a03080", location=assembly.location_on(rim)
            ),
            *screws,
        ],
    )


if __name__ == "__main__":
    print(bolted_lid())
    print("interferences:", len(assembly.interferences(bolted_lid())))
    for clash in assembly.interferences(bolted_lid(clearance=-0.2)):
        print(
            f"too tight: {clash.first[0]} and {clash.second[0]}, {clash.volume:.2f} mm³"
        )
    export_step(bolted_lid(), "bolted_lid.step")
