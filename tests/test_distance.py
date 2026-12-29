"""The shortest distance between two solids."""

import math

import pytest
import solidfunc as sf


def _cube(size: float = 10, x: float = 0, y: float = 0, z: float = 0) -> sf.Shape:
    return sf.translate(sf.box(size_x=size, size_y=size, size_z=size), x=x, y=y, z=z)


@pytest.mark.parametrize(
    ("other", "expected"),
    [
        (_cube, 0),
        (lambda: _cube(x=13), 3),
        (lambda: _cube(x=13, y=14), 5),
        (lambda: _cube(x=13, y=14, z=22), 13),
        (lambda: _cube(x=10.001), 0.001),
        (lambda: _cube(x=10), 0),
        (lambda: _cube(x=5), 0),
        (lambda: _cube(2, z=4), 0),
        (lambda: sf.translate(sf.sphere(radius=2), z=3), 0),
    ],
    ids=[
        *("same", "face", "edge", "corner", "near", "touching", "overlapping"),
        *("cube inside", "ball inside"),
    ],
)
def test_distance_from_a_cube(other, expected: float) -> None:
    cube, second = _cube(), other()
    assert sf.distance(cube, second) == pytest.approx(expected, abs=1e-9)
    assert sf.distance(second, cube) == pytest.approx(expected, abs=1e-9)


def test_a_shape_has_no_distance_from_itself() -> None:
    cube = _cube()
    assert sf.distance(cube, cube) == 0


def test_a_part_in_a_cavity_is_measured_to_the_wall() -> None:
    hollow = _cube(20) - _cube(10, z=5)
    ball = sf.translate(sf.sphere(radius=2), z=8.5)
    assert sf.distance(hollow, ball) == pytest.approx(2.5)


def test_play_of_a_pin_in_a_hole() -> None:
    plate = sf.box(size_x=30, size_y=30, size_z=5)
    bored = plate - sf.cylinder(radius=5.2, height=5)
    pin = sf.cylinder(radius=5, height=20)
    assert sf.distance(bored, pin) == pytest.approx(0.2)
    assert sf.distance(bored, sf.translate(pin, x=0.1)) == pytest.approx(0.1)
    assert sf.distance(bored, sf.translate(pin, x=0.2)) == pytest.approx(0, abs=1e-9)


def test_the_nearest_of_several_solids_counts() -> None:
    pair = sf.union(_cube(), _cube(x=40))
    assert sf.distance(pair, _cube(x=17)) == pytest.approx(7)


def test_distance_of_a_ball_from_a_turned_box() -> None:
    """The kernels' own searches stop short of the closest points on such pairs."""
    for step in range(40):
        angle = 9.0 * step
        axis = (math.cos(step), math.sin(step), 0.5)
        box = sf.box(size_x=6, size_y=4, size_z=9)
        turned = sf.rotate(box, axis_direction=axis, angle_deg=angle)
        ball = sf.translate(sf.sphere(radius=2), x=9, y=5, z=1 + step / 8)
        # The same from the box's side, where the nearest point has a formula.
        back = sf.rotate(ball, axis_direction=axis, angle_deg=-angle)
        lower, upper = sf.bounds(back)
        centre = [(a + b) / 2 for a, b in zip(lower, upper, strict=True)]
        outside = [
            max(low - c, 0, c - high)
            for c, low, high in zip(centre, (-3, -2, 0), (3, 2, 9), strict=True)
        ]
        expected = max(math.hypot(*outside) - 2, 0)
        assert sf.distance(turned, ball) == pytest.approx(expected, abs=1e-6)


def test_distance_between_curved_solids_is_the_same_both_ways() -> None:
    ring = sf.torus(major_radius=10, minor_radius=2)
    second = sf.translate(ring, z=5)
    assert sf.distance(ring, second) == pytest.approx(1)
    tilted = sf.rotate(
        sf.cone(base_radius=4, top_radius=1, height=8),
        axis_direction=(1, 2, 0),
        angle_deg=70,
    )
    apart = sf.translate(tilted, x=16, y=3)
    assert sf.distance(ring, apart) == pytest.approx(sf.distance(apart, ring), abs=1e-7)


def test_distance_takes_shapes_of_one_kernel() -> None:
    with pytest.raises(TypeError, match="distance takes shapes"):
        sf.distance(_cube(), sf.profile(sf.circle(radius=1)))  # type: ignore[arg-type]
