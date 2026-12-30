"""Profile booleans, offsets, and corner fillets."""

from math import pi

import pytest
import solidfunc as sf

KERNEL = sf.current_kernel()

lines_and_arcs = pytest.mark.kernel_differs(
    "springrep", "springrep combines regions of lines and arcs only"
)


def square(x: float, y: float, size: float) -> sf.Profile:
    center = (x + size / 2, y + size / 2)
    return sf.profile(sf.rectangle(size_x=size, size_y=size, center=center))


def area(profile: sf.Profile) -> float:
    return sf.volume(sf.extrude(profile, distance=1.0))


def test_booleans_of_overlapping_squares() -> None:
    a, b = square(0, 0, 10), square(5, 5, 10)
    assert area(a + b) == pytest.approx(175)
    assert area(a - b) == pytest.approx(75)
    assert area(a & b) == pytest.approx(25)
    assert area(sf.union(a, b, square(20, 0, 5))) == pytest.approx(200)
    assert repr(a - b) == "<Profile>"


def test_empty_results() -> None:
    a, b = square(0, 0, 10), square(20, 0, 10)
    assert sf.intersection(a, b) is None
    assert sf.difference(a, square(-1, -1, 12)) is None
    with pytest.raises(sf.EmptyResultError):
        a & b
    with pytest.raises(sf.EmptyResultError):
        a - square(-1, -1, 12)


def test_a_cut_through_the_middle_leaves_two_regions() -> None:
    parts = square(0, 0, 10) - sf.profile(
        sf.rectangle(size_x=2, size_y=12, center=(5, 5))
    )
    assert repr(parts) == "<Profile of 2 regions>"
    assert area(parts) == pytest.approx(80)
    solid = sf.extrude(parts, distance=2.0)
    assert sf.volume(solid) == pytest.approx(160)
    with pytest.raises(ValueError, match="one region"):
        sf.loft([parts, sf.place(parts, sf.Plane(origin=(0, 0, 5)))])


def test_a_cut_inside_makes_a_hole() -> None:
    holed = square(0, 0, 10) - square(3, 3, 4)
    assert repr(holed) == "<Profile with 1 hole>"
    assert area(holed) == pytest.approx(84)


def test_booleans_keep_arcs_exact() -> None:
    disc = sf.profile(sf.circle(radius=5.0))
    assert area(square(0, -5, 10) + disc) == pytest.approx(100 + 25 * pi / 2)
    assert area(disc - square(0, -5, 10)) == pytest.approx(25 * pi / 2)


def test_operands_must_share_a_plane() -> None:
    lifted = sf.place(square(0, 0, 10), sf.Plane(origin=(0, 0, 1)))
    with pytest.raises(ValueError, match="one plane"):
        square(0, 0, 10) + lifted
    turned = sf.place(square(0, 0, 10), sf.Plane(origin=(5, 0, 0)))
    assert area(square(0, 0, 10) + turned) == pytest.approx(150)


def test_booleans_take_profiles_or_shapes_not_both() -> None:
    box = sf.box(size_x=1, size_y=1, size_z=1)
    with pytest.raises(TypeError):
        sf.union(square(0, 0, 1), box)  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        sf.difference(box, square(0, 0, 1))  # type: ignore[call-overload]


def test_a_combined_profile_belongs_to_no_kernel() -> None:
    others = [k for k in sf.available_kernels() if k != KERNEL]
    if not others:
        pytest.skip("only one kernel is installed")
    holed = square(0, 0, 10) - sf.profile(sf.circle(radius=2.0, center=(5, 5)))
    with sf.kernel(others[0]):
        solid = sf.extrude(holed, distance=1.0)
    assert solid.kernel == others[0]
    assert sf.volume(solid) == pytest.approx(100 - 4 * pi)


def test_revolve_and_sweep_a_combined_profile() -> None:
    xz = sf.Plane(x_dir=(1, 0, 0), y_dir=(0, 0, 1))
    inner = sf.rectangle(size_x=2, size_y=4, center=(6, 0), plane=xz)
    outer = sf.rectangle(size_x=2, size_y=2, center=(8, 0), plane=xz)
    stepped = sf.profile(inner) + sf.profile(outer)
    solid = sf.revolve(stepped, axis_direction=(0, 0, 1))
    assert sf.volume(solid) == pytest.approx(2 * pi * (6 * 8 + 8 * 4))
    section = square(-1, -1, 2) - square(-0.5, -0.5, 1)
    tube = sf.sweep(section, sf.line((0, 0, 0), (0, 0, 5)))
    assert sf.volume(tube) == pytest.approx(15)


def test_corners() -> None:
    assert sf.corners(square(0, 0, 10)) == ((0, 0), (10, 0), (10, 10), (0, 10))
    assert sf.corners(sf.profile(sf.circle(radius=1.0))) == ()
    notched = square(0, 0, 10) - sf.profile(sf.circle(radius=2.0, center=(10, 10)))
    assert len(sf.corners(notched)) == 5


def test_offset_grows_with_round_corners() -> None:
    grown = sf.offset(square(0, 0, 10), distance=1.0)
    assert area(grown) == pytest.approx(140 + pi)
    assert sf.corners(grown) == ()


def test_offset_shrinks_with_sharp_corners() -> None:
    shrunk = sf.offset(square(0, 0, 10), distance=-1.0)
    assert area(shrunk) == pytest.approx(64)
    assert len(sf.corners(shrunk)) == 4


def test_offset_shrinks_holes_as_it_grows() -> None:
    holed = square(0, 0, 10) - square(3, 3, 4)
    assert area(sf.offset(holed, distance=1.0)) == pytest.approx(140 + pi - 4)


def test_offset_merges_areas_that_grow_together() -> None:
    pair = square(0, 0, 10) + square(11, 0, 10)
    assert repr(pair) == "<Profile of 2 regions>"
    assert repr(sf.offset(pair, distance=1.0)) == "<Profile>"


@pytest.mark.kernel_differs(
    "springrep", "springrep refuses an offset that swallows an edge"
)
def test_offset_that_leaves_nothing() -> None:
    with pytest.raises(sf.EmptyResultError):
        sf.offset(square(0, 0, 10), distance=-6.0)


def test_offset_needs_a_nonzero_distance() -> None:
    with pytest.raises(ValueError, match="nonzero"):
        sf.offset(square(0, 0, 10), distance=0.0)


def test_fillet_corners() -> None:
    p = square(0, 0, 10)
    rounded = sf.fillet(p, [(0, 0), (10, 10)], radius=2.0)
    assert area(rounded) == pytest.approx(100 - 2 * (4 - pi))
    assert sf.corners(rounded) == ((10, 0), (0, 10))
    every = sf.fillet(p, sf.corners(p), radius=1.0)
    assert area(every) == pytest.approx(96 + pi)


def test_fillet_takes_corners_of_the_profile() -> None:
    with pytest.raises(ValueError, match="not a corner"):
        sf.fillet(square(0, 0, 10), [(5, 0)], radius=1.0)
    with pytest.raises(ValueError, match="at least one corner"):
        sf.fillet(square(0, 0, 10), [], radius=1.0)


def test_a_filleted_profile_moves_with_its_corners() -> None:
    rounded = sf.fillet(square(0, 0, 10), [(0, 0)], radius=2.0)
    turned = sf.Plane(origin=(0, 0, 3), x_dir=(0, 1, 0), y_dir=(-1, 0, 0))
    placed = sf.place(rounded, turned)
    assert area(placed) == pytest.approx(100 - (4 - pi))
    route = sf.line((0, 0, 3), (0, 0, 5))
    assert sf.volume(sf.sweep(placed, route)) == pytest.approx(2 * (100 - (4 - pi)))


def test_fillet_inward_corners_and_holes() -> None:
    ell = square(0, 0, 10) - square(5, 5, 10)
    assert area(sf.fillet(ell, [(5, 5)], radius=2.0)) == pytest.approx(75 + 4 - pi)
    holed = square(0, 0, 10) - square(3, 3, 4)
    rounded = sf.fillet(holed, [(3, 3), (7, 7)], radius=1.0)
    assert area(rounded) == pytest.approx(84 + 2 * (1 - pi / 4))


def test_fillet_corners_that_are_not_square() -> None:
    # Each corner of a triangle turns by 120 degrees.
    triangle = sf.profile(sf.regular_polygon(sides=3, inradius=3.0))
    rounded = sf.fillet(triangle, sf.corners(triangle), radius=1.0)
    assert area(rounded) == pytest.approx(area(triangle) - 3 * 3**0.5 + pi)


def test_a_fillet_must_fit_the_sides() -> None:
    with pytest.raises(sf.KernelError):
        sf.fillet(square(0, 0, 10), [(0, 0)], radius=11.0)
    with pytest.raises(sf.KernelError):
        sf.fillet(square(0, 0, 10), [(0, 0), (10, 0)], radius=6.0)


solidcore_only = pytest.mark.skipif(
    KERNEL != "solidcore", reason="solidfunc makes these fillets on SolidCore only"
)


def test_a_fillet_must_not_cross_the_outline() -> None:
    # A notch from the right, whose tip is 1 mm from the corner at the origin.
    notched = square(0, 0, 10) - sf.profile(sf.polygon([(1, 1), (11, 4), (11, 6)]))
    assert area(sf.fillet(notched, [(0, 0)], radius=1.0)) < area(notched)
    with pytest.raises(sf.KernelError):
        sf.fillet(notched, [(0, 0)], radius=5.0)


not_on_solidcore = pytest.mark.skipif(
    KERNEL == "solidcore", reason="SolidCore rounds corners between straight lines only"
)


@solidcore_only
def test_two_fillets_can_use_up_a_side() -> None:
    p = square(0, 0, 10)
    disc = sf.fillet(p, sf.corners(p), radius=5.0)
    assert area(disc) == pytest.approx(25 * pi)
    assert sf.corners(disc) == ()


def test_a_fillet_must_not_cross_another_boundary() -> None:
    holed = square(0, 0, 10) - sf.profile(sf.circle(radius=0.5, center=(1, 1)))
    assert area(sf.fillet(holed, [(0, 0)], radius=1.0)) < area(holed)
    for radius in (3.0, 9.0):  # the arc crosses the hole, or leaves it outside
        with pytest.raises(sf.KernelError):
            sf.fillet(holed, [(0, 0)], radius=radius)


@not_on_solidcore
def test_one_corner_of_half_a_disc() -> None:
    """Both corners lie between the same two sides, but only one is asked for."""
    half = sf.profile(sf.circle(radius=8)) - square(-20, -20, 20) - square(0, -20, 20)
    one = area(half) - area(sf.fillet(half, [(8, 0)], radius=1.0))
    assert one > 0.01
    both = area(half) - area(sf.fillet(half, sf.corners(half), radius=1.0))
    assert both == pytest.approx(2 * one)


@not_on_solidcore
def test_a_fillet_that_does_not_fit_beside_an_arc() -> None:
    """OCCT reports success for these, with an arc that runs across a side."""
    bitten = square(0, 0, 10) - sf.profile(sf.circle(radius=3, center=(5, 10)))
    assert area(sf.fillet(bitten, [(2, 10)], radius=0.5)) < area(bitten)
    with pytest.raises(sf.KernelError):
        sf.fillet(bitten, [(2, 10)], radius=5.0)


def test_a_fillet_keeps_the_holes() -> None:
    plate = square(0, 0, 10) - sf.profile(sf.circle(radius=1, center=(5, 5)))
    rounded = sf.fillet(plate, [(0, 0)], radius=2.0)
    assert repr(rounded) == "<Profile with 1 hole>"
    assert area(rounded) == pytest.approx(100 - pi - (4 - pi))
    assert sf.volume(sf.extrude(rounded, distance=3)) == pytest.approx(
        3 * area(rounded)
    )
    assert len(sf.corners(rounded)) == 3


@solidcore_only
def test_solidcore_fillets_corners_between_lines_only() -> None:
    half = square(0, 0, 10) & sf.profile(sf.circle(radius=8.0))
    assert area(sf.fillet(half, [(0, 0)], radius=2.0)) == pytest.approx(17 * pi - 4)
    with pytest.raises(sf.KernelError, match="between straight lines only"):
        sf.fillet(half, [(8, 0)], radius=1.0)


@solidcore_only
def test_a_fillet_keeps_a_spline_whole() -> None:
    arch = sf.spline([(10, 0), (5, 6), (0, 0)])
    sides = [sf.line((0, 0), (0, -5)), sf.line((0, -5), (10, -5))]
    p = sf.profile(sf.path([arch, *sides, sf.line((10, -5), (10, 0))]))
    rounded = sf.fillet(p, [(0, -5), (10, -5)], radius=2.0)
    assert area(rounded) == pytest.approx(area(p) - 2 * (4 - pi))
    faces = len(sf.faces(sf.extrude(rounded, distance=1.0)))
    assert faces == len(sf.faces(sf.extrude(p, distance=1.0))) + 2


@lines_and_arcs
def test_booleans_of_freeform_profiles() -> None:
    oval = sf.profile(sf.ellipse(radius_x=6.0, radius_y=3.0))
    assert area(oval - sf.profile(sf.circle(radius=1.0))) == pytest.approx(17 * pi)


def test_holes_in_line_with_each_other_beside_a_curve() -> None:
    bulge = sf.bezier([(10, 0), (16, 5), (10, 10)])
    outline = sf.path([sf.polyline([(10, 10), (0, 10), (0, 0), (10, 0)]), bulge])
    holes = [sf.rectangle(size_x=2, size_y=2, center=(x, 5)) for x in (3, 7)]
    plate = sf.profile(outline, holes=holes)
    assert area(plate) == pytest.approx(100 + 20 - 8)
    notched = sf.path(
        [sf.polyline([(10, 10), (4, 10), (4, 7), (0, 7), (0, 0), (10, 0)]), bulge]
    )
    in_line = sf.rectangle(size_x=2, size_y=2, center=(7, 6))
    assert area(sf.profile(notched, holes=[in_line])) == pytest.approx(108 - 4)
    overlapping = sf.rectangle(size_x=2, size_y=2, center=(5.5, 5))
    with pytest.raises(ValueError, match="disjoint"):
        sf.profile(notched, holes=[in_line, overlapping])
