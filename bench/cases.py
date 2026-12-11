"""Benchmark cases with answers known in closed form.

Every expected value comes from geometry, not from a kernel, so each kernel is
judged against the same truth rather than against another kernel. The formula
is written next to each case.

A case either builds a shape and states some of its volume, area, centroid and
face count, or states the error it must be refused with. A face count is how a
kernel splits the boundary into faces, which differs between kernels without
being wrong: the runner reports it next to the geometry, not as a failure.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from math import pi, sqrt
from pathlib import Path

import solidfunc as sf


@dataclass(frozen=True)
class Case:
    """One benchmark case: how to build it and what is known about the result."""

    name: str
    build: Callable[[], sf.Shape | None]
    group: str
    volume: float | None = None
    area: float | None = None
    centroid: sf.Point3D | None = None
    faces: int | None = None
    empty: bool = False
    refuses: type[Exception] | None = None


def _top(shape: sf.Shape) -> sf.Face:
    return max(sf.faces(shape), key=lambda face: face.centroid[2])


def _edges_along(shape: sf.Shape, axis: int) -> list[sf.Edge]:
    return [
        edge
        for edge in sf.edges(shape)
        if edge.line_direction and abs(edge.line_direction[axis]) == 1
    ]


# Primitives -------------------------------------------------------------------


def _frustum() -> tuple[float, float, float]:
    # Base 5, top 2, height 6. V = pi h (R^2 + R r + r^2) / 3; lateral area
    # pi (R + r) s with slant s = sqrt(h^2 + (R - r)^2); centroid height
    # h (R^2 + 2 R r + 3 r^2) / (4 (R^2 + R r + r^2)).
    big, small, h = 5.0, 2.0, 6.0
    sum_squares = big**2 + big * small + small**2
    volume = pi * h * sum_squares / 3
    slant = sqrt(h**2 + (big - small) ** 2)
    area = pi * (big + small) * slant + pi * (big**2 + small**2)
    z = h * (big**2 + 2 * big * small + 3 * small**2) / (4 * sum_squares)
    return volume, area, z


_FRUSTUM_V, _FRUSTUM_A, _FRUSTUM_Z = _frustum()

PRIMITIVES = [
    Case(
        "box",
        lambda: sf.box(size_x=10, size_y=20, size_z=30),
        "primitive",
        volume=10 * 20 * 30,
        area=2 * (10 * 20 + 10 * 30 + 20 * 30),
        centroid=(0, 0, 15),
        faces=6,
    ),
    Case(
        "cylinder",
        lambda: sf.cylinder(radius=5, height=10),
        "primitive",
        volume=pi * 5**2 * 10,
        area=2 * pi * 5 * 10 + 2 * pi * 5**2,
        centroid=(0, 0, 5),
        faces=3,
    ),
    Case(
        "sphere",
        lambda: sf.sphere(radius=5),
        "primitive",
        volume=4 / 3 * pi * 5**3,
        area=4 * pi * 5**2,
        centroid=(0, 0, 5),
        faces=1,
    ),
    Case(
        "cone",
        # V = pi R^2 h / 3, area pi R s + pi R^2, centroid h / 4 above the base.
        lambda: sf.cone(base_radius=5, top_radius=0, height=6),
        "primitive",
        volume=pi * 5**2 * 6 / 3,
        area=pi * 5 * sqrt(5**2 + 6**2) + pi * 5**2,
        centroid=(0, 0, 6 / 4),
        faces=2,
    ),
    Case(
        "frustum",
        lambda: sf.cone(base_radius=5, top_radius=2, height=6),
        "primitive",
        volume=_FRUSTUM_V,
        area=_FRUSTUM_A,
        centroid=(0, 0, _FRUSTUM_Z),
        faces=3,
    ),
    Case(
        "torus",
        # Pappus: V = 2 pi^2 R r^2, A = 4 pi^2 R r.
        lambda: sf.torus(major_radius=10, minor_radius=2),
        "primitive",
        volume=2 * pi**2 * 10 * 2**2,
        area=4 * pi**2 * 10 * 2,
        centroid=(0, 0, 2),
        faces=1,
    ),
]

# Sketch-based solids ----------------------------------------------------------


def _plate_with_hole() -> sf.Shape:
    outline = sf.rectangle(size_x=40, size_y=20)
    return sf.extrude(sf.profile(outline, holes=[sf.circle(radius=5)]), distance=4)


def _tube(angle_deg: float) -> sf.Shape:
    # The rectangle 3 <= x <= 5, 0 <= y <= 10 turned about the Y axis.
    section = sf.profile(sf.rectangle(size_x=2, size_y=10, center=(4, 5)))
    return sf.revolve(section, axis_direction=(0, 1, 0), angle_deg=angle_deg)


def _square_tube_l() -> sf.Shape:
    # A 2 x 2 square swept along two 10 mm legs with a mitred corner. Each
    # mitre cut moves a wedge from one leg to the other, so the volume is the
    # section's area times the centreline's length.
    path = sf.polyline3d([(0, 0, 0), (10, 0, 0), (10, 10, 0)])
    start = sf.Plane.from_normal(
        origin=path.point_at(0), normal=path.tangent_at(0), x_dir=(0, 0, 1)
    )
    return sf.sweep(sf.profile(sf.rectangle(size_x=2, size_y=2)), path, plane=start)


def _straight_sweep() -> sf.Shape:
    path = sf.polyline3d([(0, 0, 0), (0, 0, 10)])
    return sf.sweep(sf.profile(sf.circle(radius=1)), path, plane=sf.Plane())


def _pyramid_frustum() -> sf.Shape:
    return sf.loft(
        [
            (sf.profile(sf.rectangle(size_x=4, size_y=4)), sf.Plane()),
            (
                sf.profile(sf.rectangle(size_x=2, size_y=2)),
                sf.Plane(origin=(0, 0, 6)),
            ),
        ]
    )


SKETCHES = [
    Case(
        "extrude_triangle",
        lambda: sf.extrude(
            sf.profile(sf.polygon([(0, 0), (6, 0), (0, 8)])), distance=5
        ),
        "sketch",
        # Right triangle 6 x 8 (hypotenuse 10), prism 5 high.
        volume=6 * 8 / 2 * 5,
        area=2 * (6 * 8 / 2) + (6 + 8 + 10) * 5,
        centroid=(2, 8 / 3, 2.5),
        faces=5,
    ),
    Case(
        "extrude_plate_with_hole",
        _plate_with_hole,
        "sketch",
        volume=(40 * 20 - pi * 5**2) * 4,
        area=2 * (40 * 20 - pi * 5**2) + 2 * (40 + 20) * 4 + 2 * pi * 5 * 4,
        centroid=(0, 0, 2),
        faces=7,
    ),
    Case(
        "revolve_tube",
        lambda: _tube(360),
        "sketch",
        # Hollow cylinder, radii 3 and 5, 10 long along Y.
        volume=pi * (5**2 - 3**2) * 10,
        area=2 * pi * (5 + 3) * 10 + 2 * pi * (5**2 - 3**2),
        centroid=(0, 5, 0),
        faces=4,
    ),
    Case(
        "revolve_quarter_tube",
        lambda: _tube(90),
        "sketch",
        # A quarter of the tube, plus the two 2 x 10 end faces.
        volume=pi * (5**2 - 3**2) * 10 / 4,
        area=(2 * pi * (5 + 3) * 10 + 2 * pi * (5**2 - 3**2)) / 4 + 2 * 2 * 10,
        faces=6,
    ),
    Case(
        "revolve_circle_to_torus",
        lambda: sf.revolve(
            sf.profile(sf.circle(radius=2, center=(10, 0))), axis_direction=(0, 1, 0)
        ),
        "sketch",
        volume=2 * pi**2 * 10 * 2**2,
        area=4 * pi**2 * 10 * 2,
        centroid=(0, 0, 0),
    ),
    Case(
        "sweep_straight",
        _straight_sweep,
        "sketch",
        volume=pi * 1**2 * 10,
        area=2 * pi * 1 * 10 + 2 * pi * 1**2,
        centroid=(0, 0, 5),
    ),
    Case(
        "sweep_mitred_corner",
        _square_tube_l,
        "sketch",
        volume=2 * 2 * 20,
    ),
    Case(
        "loft_pyramid_frustum",
        _pyramid_frustum,
        "sketch",
        # V = h (A1 + A2 + sqrt(A1 A2)) / 3; each side is a trapezoid with
        # parallel sides 4 and 2 and slant height sqrt(6^2 + 1^2).
        volume=6 * (16 + 4 + sqrt(16 * 4)) / 3,
        area=16 + 4 + 4 * (4 + 2) / 2 * sqrt(6**2 + 1**2),
        faces=6,
    ),
]

# Booleans and transformations ---------------------------------------------------


def _drilled_cube() -> sf.Shape:
    cube = sf.translate(sf.box(size_x=20, size_y=20, size_z=20), z=-10)
    drill = sf.translate(sf.cylinder(radius=5, height=30), z=-15)
    return cube - drill


def _cross_drilled_cube() -> sf.Shape:
    # Three bores of radius 2 along X, Y and Z through a 20 mm cube. Their
    # common part is a Steinmetz solid of three cylinders, 8 (2 - sqrt 2) r^3;
    # inclusion-exclusion gives the volume removed.
    cube = sf.translate(sf.box(size_x=20, size_y=20, size_z=20), z=-10)
    bore = sf.translate(sf.cylinder(radius=2, height=30), z=-15)
    bores = [
        bore,
        sf.rotate(bore, axis_direction=(1, 0, 0), angle_deg=90),
        sf.rotate(bore, axis_direction=(0, 1, 0), angle_deg=90),
    ]
    return cube - sf.union(*bores)


def _cross_drilled_volume(side: float = 20, r: float = 2) -> float:
    one = pi * r**2 * side
    two = 16 / 3 * r**3  # two crossing cylinders
    three = 8 * (2 - sqrt(2)) * r**3
    return side**3 - (3 * one - 3 * two + three)


def _offset_boxes() -> sf.Shape:
    a = sf.box(size_x=10, size_y=10, size_z=10)
    return sf.union(a, sf.translate(a, x=5))


def _hemisphere() -> sf.Shape | None:
    return sf.intersection(sf.sphere(radius=5), sf.box(size_x=20, size_y=20, size_z=5))


def _turned_box() -> sf.Shape:
    box = sf.box(size_x=10, size_y=20, size_z=30)
    turned = sf.rotate(
        box, axis_direction=(1, 1, 1), angle_deg=37, axis_origin=(3, 0, 0)
    )
    return sf.mirror(sf.translate(turned, x=100, y=-50), normal=(1, 0, 0))


BOOLEANS = [
    Case(
        "difference_drilled_cube",
        _drilled_cube,
        "boolean",
        volume=20**3 - pi * 5**2 * 20,
        area=6 * 20**2 - 2 * pi * 5**2 + 2 * pi * 5 * 20,
        centroid=(0, 0, 0),
        faces=7,
    ),
    Case(
        "difference_cross_drilled_cube",
        _cross_drilled_cube,
        "boolean",
        volume=_cross_drilled_volume(),
        centroid=(0, 0, 0),
    ),
    Case(
        "union_overlapping_boxes",
        _offset_boxes,
        "boolean",
        # One 15 x 10 x 10 block; 6 faces if coplanar faces are merged.
        volume=15 * 10 * 10,
        area=2 * (15 * 10 + 15 * 10 + 10 * 10),
        centroid=(2.5, 0, 5),
        faces=6,
    ),
    Case(
        "intersection_hemisphere",
        _hemisphere,
        "boolean",
        # The lower half of a sphere of radius 5 centred at z = 5; the centroid
        # of a solid hemisphere is 3 r / 8 from its flat face.
        volume=2 / 3 * pi * 5**3,
        area=2 * pi * 5**2 + pi * 5**2,
        centroid=(0, 0, 5 - 3 * 5 / 8),
        faces=2,
    ),
    Case(
        "transform_invariance",
        _turned_box,
        "boolean",
        volume=10 * 20 * 30,
        area=2 * (10 * 20 + 10 * 30 + 20 * 30),
        faces=6,
    ),
    Case(
        "difference_empty",
        lambda: sf.difference(
            sf.box(size_x=10, size_y=10, size_z=10),
            sf.translate(sf.box(size_x=20, size_y=20, size_z=20), z=-5),
        ),
        "boolean",
        empty=True,
    ),
]

# Finishing --------------------------------------------------------------------


def _rounded_cube_volume(a: float, r: float) -> float:
    # Core, six slabs, twelve quarter cylinders, eight eighth spheres.
    inner = a - 2 * r
    return inner**3 + 6 * inner**2 * r + 3 * pi * r**2 * inner + 4 / 3 * pi * r**3


def _rounded_cube_area(a: float, r: float) -> float:
    inner = a - 2 * r
    return 6 * inner**2 + 6 * pi * r * inner + 4 * pi * r**2


def _cube() -> sf.Shape:
    return sf.box(size_x=10, size_y=10, size_z=10)


def _fillet_vertical_edges() -> sf.Shape:
    cube = _cube()
    return sf.fillet(cube, _edges_along(cube, 2), radius=2)


def _fillet_all_edges() -> sf.Shape:
    cube = _cube()
    return sf.fillet(cube, sf.edges(cube), radius=1)


def _chamfer_top_edges() -> sf.Shape:
    cube = _cube()
    return sf.chamfer(cube, sf.edges(_top(cube)), setback=1)


def _shell_open_top() -> sf.Shape:
    cube = sf.box(size_x=20, size_y=20, size_z=20)
    return sf.shell(cube, [_top(cube)], thickness=2)


def _shell_closed() -> sf.Shape:
    cube = sf.box(size_x=20, size_y=20, size_z=20)
    return sf.shell(cube, [], thickness=2)


FINISHING = [
    Case(
        "fillet_vertical_edges",
        _fillet_vertical_edges,
        "finishing",
        # Four corners of r^2 (1 - pi / 4) each, over the height.
        volume=10**3 - 4 * (1 - pi / 4) * 2**2 * 10,
        area=2 * (10**2 - 4 * (1 - pi / 4) * 2**2) + (4 * (10 - 4) + 2 * pi * 2) * 10,
        centroid=(0, 0, 5),
        faces=10,
    ),
    Case(
        "fillet_all_edges",
        _fillet_all_edges,
        "finishing",
        volume=_rounded_cube_volume(10, 1),
        area=_rounded_cube_area(10, 1),
        centroid=(0, 0, 5),
        faces=26,
    ),
    Case(
        "chamfer_top_edges",
        _chamfer_top_edges,
        "finishing",
        # A 45 degree setback s removes a prism s^2 / 2 along each edge; the
        # four prisms overlap at the corners in pyramids of s^3 / 3 each, which
        # mitred corners count twice: V = a^3 - 4 a s^2 / 2 + 4 s^3 / 3.
        volume=10**3 - 4 * 10 * 1**2 / 2 + 4 * 1**3 / 3,
        faces=10,
    ),
    Case(
        "shell_open_top",
        _shell_open_top,
        "finishing",
        # Outer 20 cube, inner 16 x 16 x 18 pocket open at the top.
        volume=20**3 - 16 * 16 * 18,
        area=5 * 20**2 + (20**2 - 16**2) + 16**2 + 4 * 16 * 18,
        faces=11,
    ),
    Case(
        "shell_closed_void",
        _shell_closed,
        "finishing",
        volume=20**3 - 16**3,
        area=6 * 20**2 + 6 * 16**2,
        centroid=(0, 0, 10),
        faces=12,
    ),
]

# Exchange ---------------------------------------------------------------------


def _step_round_trip() -> sf.Shape:
    shape = _fillet_vertical_edges()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "part.step"
        sf.export_step(shape, path)
        return sf.import_step(path)


EXCHANGE = [
    Case(
        "step_round_trip",
        _step_round_trip,
        "exchange",
        volume=10**3 - 4 * (1 - pi / 4) * 2**2 * 10,
        centroid=(0, 0, 5),
        faces=10,
    ),
]

# Refusals ---------------------------------------------------------------------


def _fillet_too_large() -> sf.Shape:
    cube = _cube()
    return sf.fillet(cube, sf.edges(_top(cube)), radius=6)


def _shell_too_thick() -> sf.Shape:
    cube = _cube()
    return sf.shell(cube, [_top(cube)], thickness=6)


REFUSALS = [
    Case(
        "refuse_fillet_too_large", _fillet_too_large, "refusal", refuses=sf.KernelError
    ),
    Case("refuse_shell_too_thick", _shell_too_thick, "refusal", refuses=sf.KernelError),
    Case(
        "refuse_revolve_crossing_axis",
        lambda: sf.revolve(
            sf.profile(sf.rectangle(size_x=4, size_y=4)), axis_direction=(0, 1, 0)
        ),
        "refusal",
        refuses=sf.KernelError,
    ),
]

# Harder cases -----------------------------------------------------------------
#
# Still closed-form, but on curved edges, coincident or tangent faces, or many
# bodies at once: where kernels tend to differ.


def _corner_offcut(rho: float) -> tuple[float, float]:
    """Area of a square corner minus its rounded quarter disk, and its centroid's
    distance from the sharp corner along either leg."""
    area = (1 - pi / 4) * rho**2
    return area, rho * (10 - 3 * pi) / (3 * (4 - pi))


def _filleted_cylinder() -> tuple[float, float]:
    # Cylinder R 5, h 10, top rim rounded with rho 1. Pappus on the offcut and
    # on the quarter-circle arc, whose centroid is 2 rho / pi outward of its
    # centre.
    big, h, rho = 5.0, 10.0, 1.0
    offcut, from_corner = _corner_offcut(rho)
    volume = pi * big**2 * h - 2 * pi * (big - from_corner) * offcut
    torus_patch = 2 * pi * (big - rho + 2 * rho / pi) * (pi * rho / 2)
    area = pi * big**2 + pi * (big - rho) ** 2 + 2 * pi * big * (h - rho) + torus_patch
    return volume, area


def _chamfered_cylinder() -> tuple[float, float]:
    # Cylinder R 5, h 10, top rim chamfered with setback 1: Pappus on the
    # removed right triangle, whose centroid is s / 3 in from the rim.
    big, h, s = 5.0, 10.0, 1.0
    volume = pi * big**2 * h - 2 * pi * (big - s / 3) * s**2 / 2
    cone = pi * (big + big - s) * s * sqrt(2)
    area = pi * big**2 + pi * (big - s) ** 2 + 2 * pi * big * (h - s) + cone
    return volume, area


def _top_rim(shape: sf.Shape, z: float) -> list[sf.Edge]:
    return [
        edge
        for edge in sf.edges(shape)
        if edge.circle_center is not None and abs(edge.circle_center[2] - z) < 1e-9
    ]


def _cylinder_rim(blend: str) -> sf.Shape:
    body = sf.cylinder(radius=5, height=10)
    rim = _top_rim(body, 10)
    if blend == "fillet":
        return sf.fillet(body, rim, radius=1)
    return sf.chamfer(body, rim, setback=1)


def _plate_hole_rim_rounded() -> sf.Shape:
    plate = _plate_with_hole()
    return sf.fillet(plate, _top_rim(plate, 4), radius=1)


def _plate_hole_rim_volume() -> float:
    # The offcut runs round the hole, its centroid outward of the bore.
    offcut, from_corner = _corner_offcut(1.0)
    return (40 * 20 - pi * 5**2) * 4 - 2 * pi * (5 + from_corner) * offcut


def _napkin_ring() -> sf.Shape:
    # A sphere of radius 5 bored through its centre with radius 3 leaves a ring
    # 2 sqrt(5^2 - 3^2) = 8 high, of volume pi h^3 / 6 whatever the sphere.
    ball = sf.sphere(radius=5)
    return ball - sf.translate(sf.cylinder(radius=3, height=20), z=-5)


def _coplanar_cut() -> sf.Shape:
    cube = sf.box(size_x=10, size_y=10, size_z=10)
    return cube - sf.translate(sf.box(size_x=10, size_y=10, size_z=5), z=5)


def _stacked_cubes() -> sf.Shape:
    cube = sf.box(size_x=10, size_y=10, size_z=10)
    return sf.union(cube, sf.translate(cube, z=10))


def _tangent_bite() -> sf.Shape:
    # A cylinder of radius 5 centred on the cube's face x = 5 removes that face
    # and half a disk, and touches the faces y = +-5 along the cube's edges.
    cube = sf.box(size_x=10, size_y=10, size_z=10)
    return cube - sf.translate(sf.cylinder(radius=5, height=20), x=5, z=-5)


def _stud_grid() -> sf.Shape:
    plate = sf.box(size_x=100, size_y=100, size_z=2)
    stud = sf.translate(sf.cylinder(radius=1.5, height=3), z=2)
    studs = [
        sf.translate(stud, x=x, y=y)
        for x in range(-45, 50, 10)
        for y in range(-45, 50, 10)
    ]
    return sf.union(plate, *studs)


_FILLET_CYL_V, _FILLET_CYL_A = _filleted_cylinder()
_CHAMFER_CYL_V, _CHAMFER_CYL_A = _chamfered_cylinder()

HARDER = [
    Case(
        "fillet_cylinder_rim",
        lambda: _cylinder_rim("fillet"),
        "harder",
        volume=_FILLET_CYL_V,
        area=_FILLET_CYL_A,
        faces=4,
    ),
    Case(
        "chamfer_cylinder_rim",
        lambda: _cylinder_rim("chamfer"),
        "harder",
        volume=_CHAMFER_CYL_V,
        area=_CHAMFER_CYL_A,
        faces=4,
    ),
    Case(
        "fillet_hole_rim",
        _plate_hole_rim_rounded,
        "harder",
        volume=_plate_hole_rim_volume(),
        faces=8,
    ),
    Case(
        "napkin_ring",
        _napkin_ring,
        "harder",
        volume=pi * 8**3 / 6,
        # Spherical zone 2 pi R h plus the bore's wall.
        area=2 * pi * 5 * 8 + 2 * pi * 3 * 8,
        centroid=(0, 0, 5),
        faces=2,
    ),
    Case(
        "coplanar_cut",
        _coplanar_cut,
        "harder",
        volume=10 * 10 * 5,
        area=2 * 10 * 10 + 4 * 10 * 5,
        centroid=(0, 0, 2.5),
        faces=6,
    ),
    Case(
        "union_stacked_cubes",
        _stacked_cubes,
        "harder",
        volume=2 * 10**3,
        area=2 * 10 * 10 + 4 * 10 * 20,
        centroid=(0, 0, 10),
        faces=6,
    ),
    Case(
        "tangent_bite",
        _tangent_bite,
        "harder",
        volume=10**3 - pi * 5**2 / 2 * 10,
        area=6 * 10**2 - 10**2 - pi * 5**2 + pi * 5 * 10,
        faces=6,
    ),
    Case(
        "union_100_studs",
        _stud_grid,
        "harder",
        volume=100 * 100 * 2 + 100 * pi * 1.5**2 * 3,
        area=2 * 100 * 100 + 4 * 100 * 2 + 100 * 2 * pi * 1.5 * 3,
        faces=6 + 200,
    ),
]

CASES: list[Case] = [
    *PRIMITIVES,
    *SKETCHES,
    *BOOLEANS,
    *FINISHING,
    *HARDER,
    *EXCHANGE,
    *REFUSALS,
]
