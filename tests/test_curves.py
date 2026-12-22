"""Exercise ellipses, Bézier curves, splines, and arcs, on planes and in space."""

import math

import pytest
import solidfunc as sf

OUTLINE = [(10, 0), (6, 7), (-3, 5), (-8, 0), (-2, -6), (5, -4)]


def _prism_area(boundary: sf.Curve | sf.Path) -> float:
    return sf.volume(sf.extrude(sf.profile(boundary), distance=1))


def _sweep(profile: sf.Profile, route: sf.Curve | sf.Path) -> sf.Shape:
    """Sweep a profile drawn on world XY, placed at the start of the path."""
    path = sf.path([route])
    start = sf.Plane.from_normal(origin=path.point_at(0), normal=path.tangent_at(0))
    return sf.sweep(sf.place(profile, start), path)


def _pipe_bend() -> sf.Path:
    half = 5 * math.sqrt(0.5)
    return sf.path(
        [
            sf.line((0, 0, 0), (0, 0, 10)),
            sf.arc_through((0, 0, 10), (5 - half, 0, 10 + half), (5, 0, 15)),
            sf.line((5, 0, 15), (15, 0, 15)),
        ]
    )


@pytest.mark.parametrize("radii", [(5, 3), (3, 5), (4, 4)])
def test_ellipse_starts_at_its_own_x_and_encloses_its_area(
    radii: tuple[float, float],
) -> None:
    a, b = radii
    curve = sf.ellipse(radius_x=a, radius_y=b, center=(1, 2), rotation_deg=90)
    assert curve.start == curve.end == pytest.approx((1, 2 + a, 0))
    assert _prism_area(curve) == pytest.approx(math.pi * a * b, rel=1e-6)


def test_ellipse_as_a_hole() -> None:
    plate = sf.profile(sf.circle(radius=10), holes=[sf.ellipse(radius_x=2, radius_y=4)])
    volume = sf.volume(sf.extrude(plate, distance=1))
    assert volume == pytest.approx(math.pi * (100 - 8), rel=1e-6)


@pytest.mark.parametrize("radii", [(0, 1), (1, -1), (math.inf, 1)])
def test_ellipse_rejects_invalid_radii(radii: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="radius_"):
        sf.ellipse(radius_x=radii[0], radius_y=radii[1])


def test_bezier_area_and_ends() -> None:
    curve = sf.bezier([(0, 0), (0, 4), (6, 4), (6, 0)])
    assert (curve.start, curve.end) == ((0, 0, 0), (6, 0, 0))
    # Under a cubic arch with vertical ends: 3/5 of the control polygon's box.
    assert _prism_area(sf.path([curve, sf.line((6, 0), (0, 0))])) == pytest.approx(14.4)


def test_bezier_of_the_highest_degree_and_a_closed_one() -> None:
    poles = [(i, 0 if i in (0, 9) else 4) for i in range(10)]
    # Evenly spaced x, so the area is the mean of the control heights times 9.
    arch = sf.path([sf.bezier(poles), sf.line((9, 0), (0, 0))])
    assert _prism_area(arch) == pytest.approx(9 * 3.2)
    assert _prism_area(sf.bezier([(0, 0), (6, 6), (-6, 6), (0, 0)])) == (
        pytest.approx(10.8)
    )
    with pytest.raises(ValueError, match="at most 10"):
        sf.bezier([(i, i * i) for i in range(11)])
    with pytest.raises(ValueError, match="at least 3"):
        sf.bezier([(0, 0), (1, 1)])


def test_a_spline_on_xy_is_the_one_through_world_points() -> None:
    points = [(0, 0), (2, 3), (5, 4), (8, 0), (9, -2)]
    planar = sf.path([sf.spline(points)])
    spatial = sf.path([sf.spline([(x, y, 0) for x, y in points])])
    for t in (0, 0.2, 0.5, 0.9, 1):
        assert planar.point_at(t) == pytest.approx(spatial.point_at(t))
    assert planar.point_at(1) == pytest.approx((9, -2, 0))
    # Either one fills the same region.
    assert _prism_area(sf.path([spatial, sf.line((9, -2, 0), (0, 0, 0))])) == (
        pytest.approx(_prism_area(sf.path([planar, sf.line((9, -2), (0, 0))])))
    )


def test_spline_through_three_points_is_a_parabola() -> None:
    arch = sf.path([sf.spline([(0, 0), (2, 3), (4, 0)]), sf.line((4, 0), (0, 0))])
    assert _prism_area(arch) == pytest.approx(8)


def test_closed_spline_is_smooth_where_it_closes() -> None:
    path = sf.path([sf.spline(OUTLINE, closed=True)])
    assert path.is_closed
    assert path.point_at(0) == path.point_at(1) == pytest.approx((10, 0, 0))
    assert path.tangent_at(1) == pytest.approx(path.tangent_at(0))
    # Repeating the first point is optional, and the start does not change the curve.
    area = _prism_area(sf.spline(OUTLINE, closed=True))
    assert area == pytest.approx(174.2430709, rel=1e-8)
    assert _prism_area(sf.spline([*OUTLINE, OUTLINE[0]], closed=True)) == area
    turned = [*OUTLINE[2:], *OUTLINE[:2]]
    assert _prism_area(sf.spline(turned, closed=True)) == pytest.approx(area)


def test_closed_spline_follows_a_circle() -> None:
    angles = [math.tau * k / 24 for k in range(24)]
    points = [(5 * math.cos(a), 5 * math.sin(a)) for a in angles]
    area = _prism_area(sf.spline(points, closed=True))
    assert area == pytest.approx(25 * math.pi, rel=1e-4)


def test_spline_rejects_too_few_or_repeated_points() -> None:
    with pytest.raises(ValueError, match="at least 3"):
        sf.spline([(0, 0), (1, 1), (0, 0)], closed=True)
    with pytest.raises(ValueError, match="duplicate"):
        sf.spline([(0, 0), (1, 1), (1, 1), (2, 0)])


def test_arc_through_goes_the_way_of_the_middle_point() -> None:
    long_way = sf.arc_through((1, 0), (-1, 0), (0, -1))
    assert long_way.start == pytest.approx((1, 0, 0))
    assert long_way.end == pytest.approx((0, -1, 0))
    closed = sf.path([long_way, sf.line((0, -1), (1, 0))])
    # Three quarters of the unit disc and a triangle.
    assert _prism_area(closed) == pytest.approx(0.75 * math.pi + 0.5)

    clockwise = sf.path([sf.arc_through((1, 0), (0, -1), (-1, 0))])
    assert clockwise.point_at(0.5) == pytest.approx((0, -1, 0))
    assert clockwise.tangent_at(0) == pytest.approx((0, -1, 0))


@pytest.mark.parametrize(
    "points",
    [[(0, 0), (1, 1), (3, 3)], [(0, 0), (0, 0), (1, 0)], [(0, 0), (1, 0), (0, 0)]],
)
def test_arc_through_rejects_points_without_a_circle(
    points: list[tuple[float, float]],
) -> None:
    with pytest.raises(ValueError, match="arc_through"):
        sf.arc_through(*points)
    with pytest.raises(ValueError, match="arc_through"):
        sf.arc_through(*((x, y, 7.0) for x, y in points))


def test_place_carries_a_path_onto_a_plane() -> None:
    plane = sf.Plane(origin=(1, 2, 3), x_dir=(0, 1, 0), y_dir=(0, 0, 1))
    outline = sf.path(
        [
            sf.arc(center=(0, 0), radius=5, start_angle_deg=0, sweep_angle_deg=180),
            sf.line((-5, 0), (5, 0)),
        ]
    )
    path = sf.place(outline, plane)
    assert repr(path) == "<Path closed, 2 curves>"
    assert path.curves[0].plane == plane
    assert path.point_at(0) == pytest.approx(plane.point(5, 0))
    assert path.point_at(0.25) == pytest.approx(plane.point(0, 5))
    assert path.point_at(0.5) == pytest.approx(plane.point(-5, 0))
    assert path.tangent_at(0) == pytest.approx((0, 0, 1))
    placed = sf.place(sf.profile(outline), plane)
    assert placed.plane == plane
    lower, upper = sf.bounds(sf.extrude(placed, distance=2))
    assert lower == pytest.approx((1, -3, 3))
    assert upper == pytest.approx((3, 7, 8))


def test_ellipse_path_passes_its_quarter_points() -> None:
    path = sf.path([sf.ellipse(radius_x=3, radius_y=5)])
    assert repr(path) == "<Path closed, 1 curve>"
    quarters = [(3, 0, 0), (0, 5, 0), (-3, 0, 0), (0, -5, 0)]
    for k, point in enumerate(quarters):
        assert path.point_at(k / 4) == pytest.approx(point, abs=1e-12)


def test_pipe_with_an_exact_bend() -> None:
    length = 20 + 2.5 * math.pi
    tube = sf.profile(sf.circle(radius=1), holes=[sf.circle(radius=0.5)])
    solid = _sweep(tube, _pipe_bend())
    assert sf.volume(solid) == pytest.approx(0.75 * math.pi * length)
    assert {face.kind for face in sf.faces(solid)} == {"plane", "cylinder", "torus"}


def test_pipe_bend_followed_by_a_mitred_corner() -> None:
    path = sf.path([_pipe_bend(), sf.line((15, 0, 15), (15, 10, 15))])
    solid = _sweep(sf.profile(sf.circle(radius=1)), path)
    assert sf.volume(solid) == pytest.approx(math.pi * (30 + 2.5 * math.pi))


def test_sweep_round_a_circle_is_a_torus() -> None:
    ring = sf.place(sf.circle(radius=5), sf.Plane(origin=(1, 2, 3)))
    solid = _sweep(sf.profile(sf.circle(radius=1)), ring)
    assert sf.volume(solid) == pytest.approx(10 * math.pi**2)


def test_loft_through_placed_curves() -> None:
    planes = [sf.Plane(origin=(0, 0, z)) for z in (0, 4)]
    clockwise = sf.arc(
        center=(0, 0), radius=3, start_angle_deg=20, sweep_angle_deg=-360
    )
    for curve, area in (
        (sf.ellipse(radius_x=5, radius_y=3), 15 * math.pi),
        (clockwise, 9 * math.pi),
    ):
        solid = sf.loft([sf.place(curve, plane) for plane in planes])
        assert sf.volume(solid) == pytest.approx(4 * area, rel=1e-6)
        solid = sf.loft([sf.place(sf.profile(curve), plane) for plane in planes])
        assert sf.volume(solid) == pytest.approx(4 * area, rel=1e-6)


def test_revolved_ellipse() -> None:
    section = sf.profile(sf.ellipse(radius_x=2, radius_y=3, center=(10, 0)))
    solid = sf.revolve(section, axis_direction=(0, 1, 0))
    assert sf.volume(solid) == pytest.approx(120 * math.pi**2, rel=1e-6)


@pytest.mark.parametrize("closed", [False, True])
def test_a_curve_sweeps_one_wall_with_its_length_as_area(closed: bool) -> None:
    curve = sf.spline(OUTLINE, closed=closed)
    boundary: sf.Curve | sf.Path = curve
    if not closed:
        boundary = sf.path([curve, sf.line(OUTLINE[-1], OUTLINE[0])])
    solid = sf.extrude(sf.profile(boundary), distance=2)
    (wall,) = (face for face in sf.faces(solid) if face.kind != "plane")
    path = sf.path([curve])
    points = [path.point_at(k / 5000) for k in range(5001)]
    length = sum(map(math.dist, points, points[1:]))
    assert wall.area == pytest.approx(2 * length, rel=1e-5)
    down = sf.extrude(sf.profile(boundary), distance=-2)
    assert sf.bounds(down).min[2] == pytest.approx(-2)
    assert sf.volume(down) == pytest.approx(sf.volume(solid))


def test_freeform_holes_are_checked_against_the_outline() -> None:
    outer = sf.spline(OUTLINE, closed=True)
    small = sf.ellipse(radius_x=2, radius_y=1)
    plate = sf.profile(outer, holes=[small, sf.circle(radius=0.5, center=(3, 0))])
    volume = sf.volume(sf.extrude(plate, distance=1))
    assert volume == pytest.approx(_prism_area(outer) - 2.25 * math.pi, rel=1e-6)
    for center in ((8, 0), (30, 0)):
        with pytest.raises(ValueError, match="inside"):
            sf.profile(outer, holes=[sf.ellipse(radius_x=4, radius_y=1, center=center)])
    with pytest.raises(ValueError, match="disjoint"):
        sf.profile(outer, holes=[small, sf.circle(radius=0.5)])


def test_an_arc_may_not_meet_a_sharp_corner_in_a_sweep() -> None:
    arc = sf.arc(center=(5, 0), radius=5, start_angle_deg=0, sweep_angle_deg=90)
    path = sf.path([sf.line((0, 0), (10, 0)), arc])
    with pytest.raises(sf.KernelError):
        _sweep(sf.profile(sf.circle(radius=1)), path)


@pytest.mark.kernel_differs(
    "springrep", "springrep closes a sweep along lines and arcs only"
)
def test_sweep_round_a_closed_ellipse() -> None:
    ring = sf.ellipse(radius_x=8, radius_y=5)
    solid = _sweep(sf.profile(sf.circle(radius=1)), ring)
    # Pappus: the section's area times the ellipse's perimeter.
    assert sf.volume(solid) == pytest.approx(math.pi * 41.3862, rel=1e-4)


def test_a_two_tuple_is_on_the_plane_and_a_three_tuple_in_the_world() -> None:
    side = sf.Plane(origin=(0, 5, 0), x_dir=(0, 1, 0), y_dir=(0, 0, 1))
    assert sf.line((1, 2), (3, 4), plane=side).end == pytest.approx((0, 8, 4))
    assert sf.line((1, 2, 3), (3, 4, 5)).plane is None
    assert sf.line((1, 2), (3, 4)).plane == sf.Plane()
    with pytest.raises(ValueError, match="not both"):
        sf.polyline([(0, 0), (1, 0, 0)])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="world points"):
        sf.spline([(0, 0, 0), (1, 1, 0), (2, 0, 0)], plane=side)  # type: ignore[call-overload]
    with pytest.raises(ValueError, match="not both"):
        sf.line((0, 0, 0, 0), (1, 1, 1, 1))  # type: ignore[call-overload]


def test_place_keeps_the_type_and_arcs_exact() -> None:
    lifted = sf.Plane(origin=(0, 0, 7))
    arc = sf.place(sf.circle(radius=2), lifted)
    assert isinstance(arc, sf.Curve)
    assert repr(arc) == "<Curve arc r=2, (2, 0, 7) to (2, 0, 7)>"
    assert arc.plane == lifted
    spatial = sf.place(sf.bezier([(0, 0, 0), (1, 2, 3), (4, 0, 0)]), lifted)
    assert (spatial.start, spatial.end) == ((0, 0, 7), (4, 0, 7))
    assert sf.place(sf.profile(arc), lifted).plane == sf.Plane(origin=(0, 0, 14))


def test_profile_boundaries_must_share_a_plane() -> None:
    shifted = sf.Plane(origin=(0, 0, 1))
    with pytest.raises(ValueError, match="off the profile's plane"):
        sf.profile(sf.circle(radius=5), holes=[sf.circle(radius=1, plane=shifted)])
    tilted = [(0, 0, 0), (10, 0, 0), (10, 10, 1), (0, 10, 0)]
    with pytest.raises(ValueError, match="off the profile's plane"):
        sf.profile(sf.polygon(tilted))


def test_a_hole_drawn_on_a_coplanar_turned_or_flipped_plane() -> None:
    plate = sf.rectangle(size_x=40, size_y=20)
    turned = sf.Plane(origin=(5, 0, 0), x_dir=(0, 1, 0), y_dir=(-1, 0, 0))
    flipped = sf.Plane(origin=(-10, 0, 0), x_dir=(0, 1, 0), y_dir=(1, 0, 0))
    holes = [
        sf.arc_through((-3, 0), (0, 3), (3, 0), plane=turned),
        sf.line((3, 0), (-3, 0), plane=turned),
    ]
    region = sf.profile(
        plate,
        holes=[
            sf.path(holes),
            sf.ellipse(radius_x=4, radius_y=2, plane=flipped),
            sf.rectangle(size_x=2, size_y=2, center=(0, -5), plane=flipped),
        ],
    )
    area = 800 - 4.5 * math.pi - 8 * math.pi - 4
    assert sf.volume(sf.extrude(region, distance=1)) == pytest.approx(area, rel=1e-6)


@pytest.mark.parametrize("turn", [1, -1])
def test_a_profile_through_world_points_faces_up(turn: int) -> None:
    corners = [(0, 0, 5), (10, 0, 5), (10, 10, 5), (0, 10, 5)][::turn]
    region = sf.profile(sf.polygon(corners))
    assert region.plane.normal == (0, 0, 1)
    assert sf.bounds(sf.extrude(region, distance=2)).max[2] == pytest.approx(7)
    # A three-point arc through world points makes a plane that faces up too.
    arc = sf.arc_through(*[(x, y, 5.0) for x, y in ((1, 0), (0, 1), (-1, 0))][::turn])
    assert arc.plane is not None and arc.plane.normal == pytest.approx((0, 0, 1))


def test_sweep_needs_the_profile_on_a_plane_through_the_path_start() -> None:
    path = sf.polyline([(0, 0, 0), (0, 0, 10)])
    off = sf.Plane(origin=(1, 2, 0.5))
    with pytest.raises(ValueError, match="draw the profile on a plane through"):
        sf.sweep(sf.profile(sf.circle(radius=1, plane=off)), path)
    # The plane's origin may lie anywhere on it: the circle sweeps where it is drawn.
    aside = sf.Plane(origin=(1, 2, 0))
    solid = sf.sweep(
        sf.profile(sf.circle(radius=1, center=(-1, -2), plane=aside)), path
    )
    assert sf.bounds(solid).min == pytest.approx((-1, -1, 0))


def test_loft_sections_are_profiles_or_curves_not_both() -> None:
    ring = sf.circle(radius=2)
    with pytest.raises(ValueError, match="all profiles"):
        sf.loft([sf.profile(ring), sf.place(ring, sf.Plane(origin=(0, 0, 3)))])


def test_a_spatial_bezier_sweeps_like_its_planar_twin() -> None:
    poles = [(0, 0), (0, 10), (10, 10)]
    upright = sf.Plane(x_dir=(1, 0, 0), y_dir=(0, 0, 1))
    planar = sf.bezier(poles, plane=upright)
    spatial = sf.bezier([upright.point(x, y) for x, y in poles])
    for curve in (planar, spatial):
        path = sf.path([curve])
        assert path.point_at(0.5) == pytest.approx((2.5, 0, 7.5))


def test_spline_tangents_set_the_directions_at_its_ends() -> None:
    curve = sf.spline(
        [(0, 0), (5, 3), (10, 0)], start_tangent=(0, 2), end_tangent=(0, -1)
    )
    path = sf.path([curve])
    assert path.tangent_at(0) == pytest.approx((0, 1, 0))
    assert path.tangent_at(1) == pytest.approx((0, -1, 0))
    # By symmetry the middle point sits halfway along the parameter.
    assert path.point_at(0.5) == pytest.approx((5, 3, 0))
    assert curve.end == pytest.approx((10, 0, 0))


def test_two_points_and_two_tangents_make_a_cubic_arch() -> None:
    arch = sf.spline([(0, 0), (10, 0)], start_tangent=(0, 1), end_tangent=(0, -1))
    # The Bézier arch with control points 10/3 high: 3/5 of the box under them.
    assert _prism_area(sf.path([arch, sf.line((10, 0), (0, 0))])) == pytest.approx(20)


def test_a_tangent_joins_a_spline_smoothly_to_a_line() -> None:
    lead = sf.line((0, 0, 0), (10, 0, 5))
    tail = sf.spline([(10, 0, 5), (15, 3, 7), (20, 0, 4)], start_tangent=(2, 0, 1))
    path = sf.path([lead, tail])
    assert path.tangent_at(0.5) == pytest.approx(path.tangent_at(0.25))
    one_end = sf.spline([(0, 0), (4, 4)], end_tangent=(1, 0))
    assert sf.path([one_end]).tangent_at(1) == pytest.approx((1, 0, 0))


def test_spline_tangents_are_checked() -> None:
    with pytest.raises(ValueError, match="closed spline"):
        sf.spline(OUTLINE, closed=True, start_tangent=(1, 0))
    with pytest.raises(ValueError, match="nonzero"):
        sf.spline(OUTLINE, start_tangent=(0, 0))
    with pytest.raises(ValueError, match="given like its points"):
        sf.spline([(0, 0, 0), (1, 1, 1)], end_tangent=(1, 0))  # type: ignore[call-overload]
    with pytest.raises(ValueError, match="at least 3"):
        sf.spline([(0, 0), (1, 1)])
