"""Cutting solids in two along a plane."""

from math import pi, sqrt

import pytest
import solidfunc as sf


def halves(shape: sf.Shape, plane: sf.Plane) -> tuple[sf.Shape, sf.Shape]:
    above, below = sf.split(shape, plane)
    assert above is not None and below is not None
    assert sf.volume(above) + sf.volume(below) == pytest.approx(
        sf.volume(shape), rel=1e-6
    )
    return above, below


def test_above_is_the_side_of_the_normal() -> None:
    block = sf.box(size_x=4, size_y=3, size_z=10)
    above, below = halves(block, sf.Plane(origin=(0, 0, 4)))
    assert sf.volume(above) == pytest.approx(72)
    assert sf.volume(below) == pytest.approx(48)
    assert sf.bounds(above).min[2] == pytest.approx(4)
    down = sf.Plane.from_normal(origin=(0, 0, 4), normal=(0, 0, -1))
    assert sf.volume(halves(block, down)[0]) == pytest.approx(48)
    assert sf.volume(block) == pytest.approx(120)


def test_the_origin_can_be_anywhere_on_the_plane() -> None:
    block = sf.translate(sf.box(size_x=4, size_y=3, size_z=10), x=5000, y=-300)
    above, _ = halves(block, sf.Plane(origin=(-200, 70, 4)))
    assert sf.volume(above) == pytest.approx(72)


def test_slanted_cut() -> None:
    cube = sf.translate(sf.box(size_x=2, size_y=2, size_z=2), z=-1)
    above, _ = halves(cube, sf.Plane.from_normal(normal=(1, 1, 1)))
    assert sf.volume(above) == pytest.approx(4)
    cut = [f for f in sf.faces(above) if f.area == pytest.approx(3 * sqrt(3))]
    assert len(cut) == 1  # the regular hexagon through the middle of a cube


def test_curved_solids() -> None:
    ball = sf.translate(sf.sphere(radius=3), z=-3)
    cap, _ = halves(ball, sf.Plane(origin=(0, 0, 1)))
    assert sf.volume(cap) == pytest.approx(pi * 2**2 * (3 * 3 - 2) / 3, rel=1e-6)
    ring = sf.torus(major_radius=10, minor_radius=3)
    half, _ = halves(ring, sf.Plane.from_normal(normal=(1, 0, 0)))
    assert sf.volume(half) == pytest.approx(pi**2 * 10 * 9, rel=1e-6)


def test_through_a_bore() -> None:
    bush = sf.cylinder(radius=5, height=8) - sf.cylinder(radius=3, height=8)
    half, _ = halves(bush, sf.Plane.from_normal(normal=(0, 1, 0)))
    assert sf.volume(half) == pytest.approx(16 * pi * 8 / 2, rel=1e-6)


@pytest.mark.parametrize("z", [0, -1, 10, 11])
def test_a_plane_that_misses_or_touches(z: float) -> None:
    block = sf.box(size_x=4, size_y=3, size_z=10)
    above, below = sf.split(block, sf.Plane(origin=(0, 0, z)))
    whole, nothing = (above, below) if z <= 0 else (below, above)
    assert nothing is None
    assert whole is not None and sf.volume(whole) == pytest.approx(120)


def test_a_slanted_plane_that_misses() -> None:
    # It passes through the bounds of the ball, but not through the ball.
    ball = sf.translate(sf.sphere(radius=3), z=-3)
    plane = sf.Plane.from_normal(origin=(2, 2, 2), normal=(1, 1, 1))
    above, below = sf.split(ball, plane)
    assert above is None
    assert below is not None and sf.volume(below) == pytest.approx(36 * pi)


def test_a_shape_is_split_on_its_own_kernel() -> None:
    others = [k for k in sf.available_kernels() if k != sf.current_kernel()]
    if not others:
        pytest.skip("only one kernel is installed")
    with sf.kernel(others[0]):
        block = sf.box(size_x=4, size_y=3, size_z=10)
    above, below = halves(block, sf.Plane(origin=(0, 0, 4)))
    assert above.kernel == below.kernel == others[0]
