"""Build a flange gasket from flat profiles.

The outline is a rectangle united with two round lugs, less a window and the
bolt holes. Offsets do the rounding: growing a smaller rectangle gives the
window its round corners, and the space between two larger offsets of the
window is a raised sealing bead. Only booleans and offsets are used, so the
part builds on every kernel.
"""

import solidfunc as sf


def gasket(
    *,
    size_x: float = 60.0,
    size_y: float = 30.0,
    lug_radius: float = 8.0,
    bolt_radius: float = 3.0,
    window_x: float = 36.0,
    window_y: float = 16.0,
    corner_radius: float = 3.0,
    thickness: float = 2.0,
    bead_height: float = 1.0,
) -> sf.Shape:
    """Return the gasket, in millimetres, lying on world XY."""
    lug_x = size_x / 2
    body = sf.profile(sf.rectangle(size_x=size_x, size_y=size_y))
    lugs = [
        sf.profile(sf.circle(radius=lug_radius, center=(x, 0))) for x in (-lug_x, lug_x)
    ]
    bolts = [
        sf.profile(sf.circle(radius=bolt_radius, center=(x, 0)))
        for x in (-lug_x, lug_x)
    ]

    core = sf.rectangle(
        size_x=window_x - 2 * corner_radius, size_y=window_y - 2 * corner_radius
    )
    window = sf.offset(sf.profile(core), distance=corner_radius)

    flat = sf.union(body, *lugs) - window
    for bolt in bolts:
        flat = flat - bolt
    bead = sf.offset(window, distance=4.0) - sf.offset(window, distance=2.0)

    plate = sf.extrude(flat, distance=thickness)
    ridge = sf.place(bead, sf.Plane(origin=(0, 0, thickness)))
    return plate + sf.extrude(ridge, distance=bead_height)


if __name__ == "__main__":
    print(f"Gasket volume: {sf.volume(gasket()):.3f} mm³")
