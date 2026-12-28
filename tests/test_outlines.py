"""Rounded rectangles, slots, and regular polygons."""

from math import cos, inf, nan, pi, sqrt, tan

import pytest
import solidfunc as sf


def area(outline: sf.Path) -> float:
    return sf.volume(sf.extrude(sf.profile(outline), distance=1.0))


def kinds(outline: sf.Path) -> list[str]:
    solid = sf.extrude(sf.profile(outline), distance=1.0)
    top = max(sf.faces(solid), key=lambda face: face.centroid[2])
    return sorted(edge.kind for edge in sf.edges(top))


def test_rounded_rectangle() -> None:
    outline = sf.rectangle(size_x=10, size_y=6, corner_radius=2, center=(3, 4))
    assert outline.is_closed
    assert len(outline.curves) == 8
    assert area(outline) == pytest.approx(60 - 4 * (4 - pi))
    solid = sf.extrude(sf.profile(outline), distance=1.0)
    lower, upper = sf.bounds(solid)
    assert lower == pytest.approx((-2, 1, 0), abs=1e-6)
    assert upper == pytest.approx((8, 7, 1), abs=1e-6)


def test_rounded_rectangle_with_the_largest_radius() -> None:
    stadium = sf.rectangle(size_x=10, size_y=6, corner_radius=3)
    assert len(stadium.curves) == 6
    assert area(stadium) == pytest.approx(4 * 6 + 9 * pi)
    disc = sf.rectangle(size_x=6, size_y=6, corner_radius=3)
    assert len(disc.curves) == 4
    assert area(disc) == pytest.approx(9 * pi)


@pytest.mark.parametrize("radius", [0, -1, 3.1, inf, nan])
def test_rounded_rectangle_checks_the_radius(radius: float) -> None:
    with pytest.raises(ValueError, match="corner_radius"):
        sf.rectangle(size_x=10, size_y=6, corner_radius=radius)


@pytest.mark.parametrize("end", [(10, 0), (0, 10), (-6, -8), (8, -6)])
def test_slot(end: sf.Point2D) -> None:
    outline = sf.slot((0, 0), end, width=4)
    assert outline.is_closed
    assert area(outline) == pytest.approx(40 + 4 * pi)
    solid = sf.extrude(sf.profile(outline), distance=1.0)
    assert sf.centroid(solid) == pytest.approx((end[0] / 2, end[1] / 2, 0.5), abs=1e-6)


@pytest.mark.kernel_differs(
    "solidcore", "SolidCore extrudes a partial arc to a spline edge"
)
def test_round_parts_are_circular_edges() -> None:
    rounded = sf.rectangle(size_x=10, size_y=6, corner_radius=2)
    assert kinds(rounded) == ["circle"] * 4 + ["line"] * 4
    slot = sf.slot((0, 0), (10, 0), width=4)
    assert kinds(slot) == ["circle", "circle", "line", "line"]


def test_the_rim_of_a_rounded_plate_can_be_filleted() -> None:
    outline = sf.rectangle(size_x=40, size_y=20, corner_radius=5)
    plate = sf.extrude(sf.profile(outline), distance=6)
    top = max(sf.faces(plate), key=lambda face: face.centroid[2])
    rounded = sf.fillet(plate, sf.edges(top), radius=1)
    # Round the rim: along the straight sides, and about the corners' axes (Pappus).
    removed = 1 - pi / 4
    inset = (10 - 3 * pi) / (12 - 3 * pi)
    length = 2 * (30 + 10) + 2 * pi * (5 - inset)
    assert sf.volume(rounded) == pytest.approx(sf.volume(plate) - removed * length)


def test_slot_as_a_hole_on_another_plane() -> None:
    wall = sf.Plane(origin=(0, 0, 50), x_dir=(1, 0, 0), y_dir=(0, 0, 1))
    outer = sf.rectangle(size_x=30, size_y=20, corner_radius=3, plane=wall)
    hole = sf.slot((-5, 0), (5, 0), width=4, plane=wall)
    plate = sf.extrude(sf.profile(outer, holes=[hole]), distance=2.0)
    expected = 600 - 9 * (4 - pi) - (40 + 4 * pi)
    assert sf.volume(plate) == pytest.approx(2 * expected)
    assert sf.centroid(plate)[2] == pytest.approx(50)


def test_slot_checks_its_input() -> None:
    with pytest.raises(ValueError, match="distinct"):
        sf.slot((1, 1), (1, 1), width=2)
    with pytest.raises(ValueError, match="finite"):
        sf.slot((0, 0), (inf, 0), width=2)
    with pytest.raises(ValueError, match="width"):
        sf.slot((0, 0), (1, 0), width=0)


def test_regular_polygon() -> None:
    hexagon = sf.regular_polygon(sides=6, circumradius=2, center=(5, 1))
    assert len(hexagon.curves) == 6
    assert hexagon.curves[0].start == pytest.approx((7, 1, 0))
    assert area(hexagon) == pytest.approx(6 * sqrt(3))
    nut = sf.regular_polygon(sides=6, inradius=6.5, rotation_deg=30)
    assert area(nut) == pytest.approx(6 * 6.5**2 * tan(pi / 6))
    solid = sf.extrude(sf.profile(nut), distance=1.0)
    assert sf.bounds(solid).size == pytest.approx((13, 13 / cos(pi / 6), 1), abs=1e-6)


def test_regular_polygon_checks_its_input() -> None:
    with pytest.raises(ValueError, match="at least 3"):
        sf.regular_polygon(sides=2, circumradius=1)
    with pytest.raises(ValueError, match="inradius"):
        sf.regular_polygon(sides=3, inradius=-1)
    with pytest.raises(TypeError, match="exactly one"):
        sf.regular_polygon(sides=3)  # type: ignore[call-overload]
    with pytest.raises(TypeError, match="exactly one"):
        sf.regular_polygon(sides=3, circumradius=1, inradius=1)  # type: ignore[call-overload]
