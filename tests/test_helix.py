"""Profiles turned about an axis while they move along it."""

from math import pi

import pytest
import solidfunc as sf

KERNEL = sf.current_kernel()
XZ = sf.Plane(y_dir=(0, 0, 1))
UP = (0.0, 0.0, 1.0)


def beside(radius: float = 1.0, x: float = 10.0) -> sf.Profile:
    return sf.profile(sf.circle(radius=radius, center=(x, 0), plane=XZ))


def is_inside(shape: sf.Shape, point: sf.Point3D) -> bool:
    probe = sf.translate(
        sf.sphere(radius=0.05), x=point[0], y=point[1], z=point[2] - 0.05
    )
    return sf.intersection(shape, probe) is not None


@pytest.mark.parametrize("turns", [0.3, 1, 2.5])
def test_a_spring(turns: float) -> None:
    spring = sf.sweep_helix(beside(), axis_direction=UP, pitch=4, turns=turns)
    # Pappus: the area times the way of its centroid around the axis.
    assert sf.volume(spring) == pytest.approx(pi * 2 * pi * 10 * turns)
    assert sf.bounds(spring).min[2] == pytest.approx(-1, abs=1e-5)
    assert sf.bounds(spring).max[2] == pytest.approx(1 + 4 * turns, abs=1e-5)


@pytest.mark.parametrize(("left_handed", "y"), [(False, 10), (True, -10)])
def test_handedness(left_handed: bool, y: float) -> None:
    spring = sf.sweep_helix(
        beside(), axis_direction=UP, pitch=8, turns=1, left_handed=left_handed
    )
    assert is_inside(spring, (0, y, 2))
    assert not is_inside(spring, (0, -y, 2))
    assert sf.bounds(spring).max[2] == pytest.approx(9, abs=1e-5)


def test_the_profile_moves_in_the_direction_of_the_axis() -> None:
    down = sf.sweep_helix(beside(), axis_direction=(0, 0, -3), pitch=8, turns=1)
    assert sf.bounds(down).min[2] == pytest.approx(-9, abs=1e-5)
    # Still right-handed: a right-handed screw looks the same upside down.
    assert is_inside(down, (0, -10, -2))


def test_an_axis_anywhere() -> None:
    plane = sf.Plane(origin=(5, 6, 7), x_dir=(0, 1, 0), y_dir=(1, 0, 0))
    p = sf.profile(sf.circle(radius=1, center=(4, 0), plane=plane))
    spring = sf.sweep_helix(
        p, axis_origin=(-50, 6, 7), axis_direction=(1, 0, 0), pitch=3, turns=2
    )
    assert sf.volume(spring) == pytest.approx(pi * 2 * pi * 4 * 2)
    assert sf.bounds(spring).min[0] == pytest.approx(4, abs=1e-5)
    assert sf.bounds(spring).max[0] == pytest.approx(12, abs=1e-5)


def test_a_hollow_spring() -> None:
    bore = sf.circle(radius=0.5, center=(10, 0), plane=XZ)
    pipe = beside() - sf.profile(bore)
    spring = sf.sweep_helix(pipe, axis_direction=UP, pitch=4, turns=2)
    assert sf.volume(spring) == pytest.approx(0.75 * pi * 2 * pi * 10 * 2)


def test_a_thread_cut_into_a_rod() -> None:
    root, tip, pitch = 3.25, 4.2, 1.25
    groove = sf.polygon(
        [(tip, -0.55), (tip, 0.55), (root, 0.15), (root, -0.15)], plane=XZ
    )
    tool = sf.sweep_helix(sf.profile(groove), axis_direction=UP, pitch=pitch, turns=6)
    rod = sf.translate(sf.cylinder(radius=4, height=12), z=-2)
    screw = rod - tool
    # The groove between the root and the surface: its half width falls evenly.
    slope = (0.55 - 0.15) / (tip - root)

    def moment(r: float) -> float:
        return 2 * (0.15 - slope * root) * r**2 / 2 + 2 * slope * r**3 / 3

    removed = 2 * pi * 6 * (moment(4) - moment(root))
    assert sf.volume(screw) == pytest.approx(16 * pi * 12 - removed, rel=1e-5)


def test_a_twisted_extrusion() -> None:
    square = sf.profile(sf.rectangle(size_x=10, size_y=10))
    bar = sf.extrude(square, distance=20, twist_deg=45)
    assert sf.volume(bar) == pytest.approx(2000)
    assert sf.bounds(bar).max == pytest.approx((50**0.5, 50**0.5, 20), abs=1e-4)
    same = sf.sweep_helix(square, axis_direction=UP, pitch=160, turns=1 / 8)
    assert sf.volume(same) == pytest.approx(2000)
    assert sf.bounds(same).max == pytest.approx(sf.bounds(bar).max, abs=1e-4)


@pytest.mark.parametrize(
    ("distance", "twist", "y"), [(20, 90, 5), (20, -90, -5), (-20, 90, 5)]
)
def test_the_way_a_twist_turns(distance: float, twist: float, y: float) -> None:
    arm = sf.profile(sf.circle(radius=1, center=(5, 0)))
    bar = sf.extrude(arm, distance=distance, twist_deg=twist)
    assert sf.volume(bar) == pytest.approx(20 * pi)
    assert is_inside(bar, (0, y, distance * 0.99))
    assert not is_inside(bar, (0, -y, distance * 0.99))


def test_a_twist_is_about_the_origin_of_the_plane() -> None:
    plane = sf.Plane(origin=(30, 0, 5), x_dir=(0, 1, 0), y_dir=(0, 0, 1))
    arm = sf.profile(sf.circle(radius=1, center=(5, 0), plane=plane))
    bar = sf.extrude(arm, distance=10, twist_deg=90)
    assert is_inside(bar, (30.1, 5, 5))
    assert is_inside(bar, (39.9, 0, 10))


def test_a_profile_across_the_axis() -> None:
    p = beside(radius=2, x=1)
    with pytest.raises(sf.KernelError):
        sf.sweep_helix(p, axis_direction=UP, pitch=5, turns=2)


@pytest.mark.skipif(KERNEL == "solidcore", reason="SolidCore joins the turns")
def test_turns_that_overlap() -> None:
    with pytest.raises(sf.KernelError, match="pitch is too short"):
        sf.sweep_helix(beside(), axis_direction=UP, pitch=1.5, turns=3)


def test_the_plane_must_suit_the_axis() -> None:
    leaning = sf.Plane.from_normal(normal=(0, 1, 1))
    off = sf.Plane(origin=(0, 1, 0), y_dir=(0, 0, 1))
    for plane in (leaning, off):
        p = sf.profile(sf.circle(radius=1, center=(10, 0), plane=plane))
        with pytest.raises(ValueError, match="must contain the axis"):
            sf.sweep_helix(p, axis_direction=UP, pitch=4, turns=1)


@pytest.mark.parametrize(("pitch", "turns"), [(0, 1), (-4, 1), (4, 0), (4, -1)])
def test_pitch_and_turns_are_positive(pitch: float, turns: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        sf.sweep_helix(beside(), axis_direction=UP, pitch=pitch, turns=turns)
    with pytest.raises(ValueError, match="nonzero"):
        sf.extrude(beside(), distance=0, twist_deg=20)
