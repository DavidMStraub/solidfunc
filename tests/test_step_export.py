"""Check exchange with an independent kernel when CadQuery is available."""

import math
from pathlib import Path

import pytest
import solidfunc as sf


@pytest.mark.parametrize(
    "operation",
    ["cylinder", "union", "intersection", "difference", "disjoint_union", "split"],
)
def test_cylinder_and_boolean_step_round_trip(tmp_path: Path, operation: str) -> None:
    cq = pytest.importorskip("cadquery")
    # A through-cylinder on the axis of the centred block.
    cylinder = sf.translate(sf.cylinder(radius=2, height=12), z=-1)
    block = sf.box(size_x=10, size_y=10, size_z=10)
    solid_count = 1
    if operation == "cylinder":
        result = cylinder
        expected_volume = math.pi * 4 * 12
    elif operation == "union":
        result = sf.union(block, cylinder)
        expected_volume = 1000 + math.pi * 4 * 2
    elif operation == "intersection":
        result = sf.intersection(block, cylinder)
        expected_volume = math.pi * 4 * 10
    elif operation == "difference":
        result = sf.difference(block, cylinder)
        expected_volume = 1000 - math.pi * 4 * 10
    elif operation == "disjoint_union":
        result = sf.union(block, sf.translate(block, x=20))
        expected_volume = 2000
        solid_count = 2
    else:
        cutter = sf.translate(sf.box(size_x=2, size_y=12, size_z=12), z=-1)
        result = sf.difference(block, cutter)
        expected_volume = 800
        solid_count = 2
    assert result is not None
    path = tmp_path / f"{operation}.step"

    sf.export_step(result, path, name=operation)
    imported = cq.importers.importStep(str(path)).val()

    assert imported.isValid()
    assert len(imported.Solids()) == solid_count
    assert sf.volume(result) == pytest.approx(expected_volume, rel=1e-9)
    assert imported.Volume() == pytest.approx(expected_volume, rel=1e-9)
    lower, upper = sf.bounds(result)
    bounds = imported.BoundingBox()
    assert (bounds.xmin, bounds.ymin, bounds.zmin) == pytest.approx(lower, abs=1e-6)
    assert (bounds.xmax, bounds.ymax, bounds.zmax) == pytest.approx(upper, abs=1e-6)
    assert sf.volume(block) == pytest.approx(1000)
    assert sf.volume(cylinder) == pytest.approx(math.pi * 4 * 12)


@pytest.mark.parametrize("as_string", [False, True])
def test_step_round_trip(tmp_path: Path, as_string: bool) -> None:
    cq = pytest.importorskip("cadquery")
    original = sf.box(size_x=10, size_y=20, size_z=30)
    block = sf.translate(original, x=100, y=-5, z=2)
    path = tmp_path / "block.step"

    sf.export_step(block, str(path) if as_string else path, name="Block")
    imported = cq.importers.importStep(str(path)).val()

    assert imported.isValid()
    assert len(imported.Solids()) == 1
    assert imported.Volume() == pytest.approx(sf.volume(block), rel=1e-9)
    lower, upper = sf.bounds(block)
    bounds = imported.BoundingBox()
    assert (bounds.xmin, bounds.ymin, bounds.zmin) == pytest.approx(lower)
    assert (bounds.xmax, bounds.ymax, bounds.zmax) == pytest.approx(upper)
    assert sf.bounds(original) == ((-5, -10, 0), (5, 10, 30))


def _arched_band(y: float, rise: float) -> sf.Path:
    arch = [
        (-70, y, 0),
        (-30, y, 0.4 * rise),
        (0, y, rise),
        (30, y, 0.4 * rise),
        (70, y, 0),
    ]
    top = [(x, y, z + 5) for x, y, z in reversed(arch)]
    return sf.path(
        [
            sf.spline(arch),
            sf.line(arch[-1], top[0]),
            sf.spline(top),
            sf.line(top[-1], arch[0]),
        ]
    )


def test_step_round_trip_of_a_hole_through_a_spline_face(tmp_path: Path) -> None:
    # The hole's rims run across the loft's spline faces, so their pcurves have no
    # closed form and the importer has the kernel make them.
    band = sf.loft([_arched_band(-30, 20), _arched_band(30, 35)])
    pin = sf.translate(sf.cylinder(radius=3, height=100), x=10, z=-10)
    pierced = sf.difference(band, pin)
    assert pierced is not None
    path = tmp_path / "pierced.step"
    sf.export_step(pierced, path)

    imported = sf.import_step(path)

    # The band is 5 mm thick everywhere, so the pin takes 9 pi * 5 mm3 from 42000.
    assert sf.volume(imported) == pytest.approx(42000 - 45 * math.pi)
    assert len(sf.faces(imported)) == len(sf.faces(pierced))


@pytest.mark.kernel_differs(
    "springrep",
    "springrep's STEP writer names the product and representation, not the solid",
)
@pytest.mark.kernel_differs(
    "occt", "OCCT's STEP writer names the product, not the solid"
)
def test_step_file_and_input_preservation(tmp_path: Path) -> None:
    block = sf.box(size_x=10, size_y=20, size_z=30)
    path = tmp_path / "block.step"
    sf.export_step(block, path, name="Block")

    text = path.read_text(encoding="utf-8")
    assert text.startswith("ISO-10303-21;")
    assert text.rstrip().endswith("END-ISO-10303-21;")
    assert "MANIFOLD_SOLID_BREP('Block'" in text
    assert sf.bounds(block) == ((-5, -10, 0), (5, 10, 30))
    assert sf.volume(block) == pytest.approx(6000)


def test_step_io_error(tmp_path: Path) -> None:
    block = sf.box(size_x=1, size_y=2, size_z=3)
    with pytest.raises(FileNotFoundError):
        sf.export_step(block, tmp_path / "missing" / "block.step")


def test_step_names_are_part21_ascii(tmp_path: Path) -> None:
    """Part 21 files are 7-bit ASCII: other characters in a name are escaped, and a
    name is written as given, the same in every file."""
    part = sf.box(size_x=1, size_y=1, size_z=1)
    for attempt in range(2):
        path = tmp_path / f"part{attempt}.step"
        sf.export_step(part, path, name="Dübel")
        data = path.read_bytes()
        assert data.isascii()
        assert b"'D\\X2\\00FC\\X0\\bel'" in data
        assert sf.volume(sf.import_step(path)) == pytest.approx(1)


@pytest.mark.parametrize("unit", ["inch", "metre"])
def test_step_files_in_other_units_are_read_in_millimetres(unit: str) -> None:
    """A STEP file's own length unit governs. The files hold a 1 x 1 x 2 inch box,
    written by OCCT in inches and in metres."""
    path = Path(__file__).parent / "data" / f"box-{unit}.step"
    part = sf.import_step(path)
    assert sf.volume(part) == pytest.approx(25.4 * 25.4 * 50.8, rel=1e-9)
    for corner, expected in zip(sf.bounds(part).max, (25.4, 25.4, 50.8), strict=True):
        assert corner == pytest.approx(expected, abs=1e-6)
