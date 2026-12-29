"""The flat region where a plane cuts a solid."""

from math import pi, sqrt

import pytest
import solidfunc as sf

XZ = sf.Plane(y_dir=(0, 0, 1))


def level(z: float) -> sf.Plane:
    return sf.Plane(origin=(0, 0, z))


def cut(shape: sf.Shape, plane: sf.Plane) -> sf.Profile:
    profile = sf.section(shape, plane)
    assert profile is not None
    assert profile.plane == plane
    return profile


def area(profile: sf.Profile) -> float:
    return sf.volume(sf.extrude(profile, distance=1.0))


def test_a_section_lies_in_the_solid() -> None:
    block = sf.translate(sf.box(size_x=4, size_y=3, size_z=10), x=20, y=-5)
    plane = sf.Plane(origin=(1, 2, 4), x_dir=(0, 1, 0), y_dir=(-1, 0, 0))
    slab = sf.extrude(cut(block, plane), distance=2)
    assert sf.volume(slab) == pytest.approx(24)
    assert sf.bounds(slab).min == pytest.approx((18, -6.5, 4))
    assert sf.bounds(slab).max == pytest.approx((22, -3.5, 6))


def test_cavities_become_holes() -> None:
    bush = sf.cylinder(radius=5, height=8) - sf.cylinder(radius=3, height=8)
    across = cut(bush, level(2))
    assert repr(across) == "<Profile with 1 hole>"
    assert area(across) == pytest.approx(16 * pi)
    along = cut(bush, XZ)
    assert repr(along) == "<Profile of 2 regions>"
    assert area(along) == pytest.approx(32)


def test_slanted_sections() -> None:
    cube = sf.translate(sf.box(size_x=2, size_y=2, size_z=2), z=-1)
    hexagon = cut(cube, sf.Plane.from_normal(normal=(1, 1, 1)))
    assert area(hexagon) == pytest.approx(3 * sqrt(3))
    assert len(sf.corners(hexagon)) == 6
    rod = sf.cylinder(radius=5, height=20)
    ellipse = cut(rod, sf.Plane.from_normal(origin=(0, 0, 10), normal=(0, 1, 1)))
    assert area(ellipse) == pytest.approx(25 * pi * sqrt(2), rel=1e-5)


def test_curved_solids() -> None:
    ball = sf.translate(sf.sphere(radius=3), z=-3)
    assert area(cut(ball, level(1))) == pytest.approx(8 * pi)
    ring = sf.torus(major_radius=10, minor_radius=3)
    assert area(cut(ring, XZ)) == pytest.approx(18 * pi)


@pytest.mark.parametrize("z", [0, 10])
def test_a_face_in_the_plane_is_the_section(z: float) -> None:
    block = sf.box(size_x=4, size_y=3, size_z=10)
    assert area(cut(block, level(z))) == pytest.approx(12)


def test_a_plane_through_a_step() -> None:
    base = sf.box(size_x=20, size_y=20, size_z=5)
    stepped = base + sf.cylinder(radius=5, height=10)
    stair = base + sf.translate(sf.box(size_x=10, size_y=20, size_z=10), x=5)
    floor = sf.translate(sf.cylinder(radius=5, height=10), z=5)
    pocket = sf.box(size_x=20, size_y=20, size_z=10) - floor
    for part in (stepped, stair, pocket):
        whole = cut(part, level(5))
        assert repr(whole) == "<Profile>"
        assert area(whole) == pytest.approx(400)


def test_a_plane_that_touches_a_groove() -> None:
    groove = sf.translate(sf.torus(major_radius=10, minor_radius=3), z=7)
    part = sf.box(size_x=40, size_y=40, size_z=10) - groove
    assert area(cut(part, level(7))) == pytest.approx(1600)


def test_a_plane_that_misses_or_touches() -> None:
    ball = sf.translate(sf.sphere(radius=3), z=-3)
    assert sf.section(ball, level(4)) is None
    assert sf.section(ball, level(3)) is None
    assert sf.section(sf.torus(major_radius=10, minor_radius=3), level(6)) is None
    block = sf.box(size_x=2, size_y=2, size_z=2)
    edge = sf.Plane.from_normal(origin=(1, 1, 0), normal=(1, 1, 0))
    assert sf.section(block, edge) is None


@pytest.mark.parametrize("normal", [(1, 0, 0), (0.3, 0.5, 1), (-0.2, 1, 0.4)])
def test_arcs_cut_by_a_boolean_join(normal: tuple[float, float, float]) -> None:
    part = (
        sf.translate(sf.torus(major_radius=7, minor_radius=2), z=1)
        + sf.cylinder(radius=5, height=6)
        - sf.translate(sf.cylinder(radius=3, height=9), x=6, y=2)
    )
    plane = sf.Plane.from_normal(origin=(1, 1, 3), normal=normal)
    thick = 1e-3
    above, _ = sf.split(part, plane)
    beyond, _ = sf.split(part, plane.offset(z=thick))
    assert above is not None and beyond is not None
    slab = sf.volume(above) - sf.volume(beyond)
    assert area(cut(part, plane)) == pytest.approx(slab / thick, rel=1e-3)


def test_a_section_is_a_profile_like_any_other() -> None:
    block = sf.box(size_x=10, size_y=10, size_z=10)
    square = cut(block, level(3))
    assert area(sf.offset(square, distance=-1)) == pytest.approx(64)
    assert area(sf.fillet(square, [(5, 5)], radius=2)) == pytest.approx(96 + pi)
    # Drawn on another frame of the same plane, one that faces down.
    down = sf.Plane(origin=(2, 1, 3), x_dir=(0, 1, 0), y_dir=(1, 0, 0))
    corner = sf.profile(sf.rectangle(size_x=4, size_y=4, plane=down))
    assert area(square - corner) == pytest.approx(84)
    both = corner & cut(sf.translate(block, x=5), level(3))
    assert area(both) == pytest.approx(16)
    apart = corner & cut(sf.translate(block, x=7), level(3))
    assert area(apart) == pytest.approx(8)
    placed = sf.place(square, sf.Plane(origin=(0, 0, 50)))
    assert sf.bounds(sf.extrude(placed, distance=1)).min[2] == pytest.approx(53)


def test_a_section_goes_to_another_kernel() -> None:
    others = [k for k in sf.available_kernels() if k != sf.current_kernel()]
    if not others:
        pytest.skip("only one kernel is installed")
    bush = sf.cylinder(radius=5, height=8) - sf.cylinder(radius=3, height=8)
    ring = cut(bush, level(2))
    with sf.kernel(others[0]):
        solid = sf.extrude(ring, distance=1)
    assert solid.kernel == others[0]
    assert sf.volume(solid) == pytest.approx(16 * pi)
