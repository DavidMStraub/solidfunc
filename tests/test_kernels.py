"""Use several kernels in one program: each shape keeps the kernel that built it."""

import math
import threading

import pytest
import solidfunc as sf

KERNELS = sf.available_kernels()
OTHERS = [k for k in KERNELS if k != sf.current_kernel()]
needs_another = pytest.mark.skipif(not OTHERS, reason="only one kernel is installed")


def _plate() -> sf.Profile:
    return sf.profile(sf.rectangle(size_x=10, size_y=6), holes=[sf.circle(radius=2)])


def test_the_current_kernel_is_installed() -> None:
    assert sf.current_kernel() in KERNELS
    assert sf.box(size_x=1, size_y=1, size_z=1).kernel == sf.current_kernel()


def test_an_unknown_kernel_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown kernel 'acis'"):
        with sf.kernel("acis"):  # type: ignore[arg-type]
            pass
    with pytest.raises(ValueError, match="unknown kernel"):
        sf.set_kernel("acis")  # type: ignore[arg-type]


@needs_another
@pytest.mark.parametrize("other", OTHERS)
def test_a_block_builds_on_its_kernel_and_then_restores(other: sf.KernelName) -> None:
    before = sf.current_kernel()
    with sf.kernel(other):
        assert sf.current_kernel() == other
        inner = sf.box(size_x=2, size_y=2, size_z=2)
        with sf.kernel(before):
            assert sf.cylinder(radius=1, height=1).kernel == before
        assert sf.current_kernel() == other
    assert sf.current_kernel() == before
    assert inner.kernel == other
    # Operations on a shape run on its own kernel, whatever the current one is.
    moved = sf.translate(inner, x=5)
    assert moved.kernel == other
    assert sf.volume(moved) == pytest.approx(8)
    assert all(edge.length == pytest.approx(2) for edge in sf.edges(moved))


@needs_another
@pytest.mark.parametrize("other", OTHERS)
def test_set_kernel_changes_the_default(other: sf.KernelName) -> None:
    before = sf.current_kernel()
    try:
        sf.set_kernel(other)
        assert sf.sphere(radius=1).kernel == other
    finally:
        sf.set_kernel(before)


@needs_another
def test_a_block_belongs_to_its_thread() -> None:
    seen: list[str] = []
    before = sf.current_kernel()
    with sf.kernel(OTHERS[0]):
        worker = threading.Thread(target=lambda: seen.append(sf.current_kernel()))
        worker.start()
        worker.join()
    assert seen == [before]


@needs_another
@pytest.mark.parametrize("other", OTHERS)
def test_shapes_from_different_kernels_do_not_mix(other: sf.KernelName) -> None:
    here = sf.box(size_x=4, size_y=4, size_z=4)
    with sf.kernel(other):
        there = sf.cylinder(radius=1, height=6)
    for combine in (sf.union, sf.difference, sf.intersection):
        with pytest.raises(ValueError, match="different kernels"):
            combine(here, there)
    with pytest.raises(ValueError, match="different kernels"):
        here + there
    top = max(sf.faces(there), key=lambda face: face.centroid[2])
    with pytest.raises(ValueError, match="belong"):
        sf.fillet(here, sf.edges(top), radius=0.2)
    with pytest.raises(ValueError, match="belong"):
        sf.shell(here, [top], thickness=0.5)
    # Converted, the cylinder joins the box.
    joined = here - sf.convert(there, kernel=here.kernel)
    assert sf.volume(joined) == pytest.approx(64 - 4 * math.pi, rel=1e-6)


@needs_another
@pytest.mark.parametrize("other", OTHERS)
def test_convert_rebuilds_a_shape_on_another_kernel(other: sf.KernelName) -> None:
    part = sf.extrude(_plate(), distance=3)
    moved = sf.convert(part, kernel=other)
    assert moved.kernel == other
    assert sf.volume(moved) == pytest.approx(sf.volume(part), rel=1e-6)
    for corner, expected in zip(sf.bounds(moved), sf.bounds(part), strict=True):
        assert corner == pytest.approx(expected, abs=1e-6)
    assert sf.convert(part, kernel=part.kernel) is part
    # References do not carry over: the new shape has its own.
    rim = [edge for edge in sf.edges(moved) if edge.kind == "circle"]
    with pytest.raises(ValueError, match="belong"):
        sf.fillet(part, rim, radius=0.5)
    assert sf.volume(sf.fillet(moved, rim, radius=0.5)) < sf.volume(moved)


@needs_another
def test_convert_goes_through_cad_interface(monkeypatch: pytest.MonkeyPatch) -> None:
    offer = sf.Shape.__cad_interface__
    asked: list[object] = []

    def recorded(self: sf.Shape, *, accept: list[str] | None = None) -> object:
        asked.append(accept)
        return offer(self, accept=accept)

    monkeypatch.setattr(sf.Shape, "__cad_interface__", recorded)
    part = sf.box(size_x=2, size_y=3, size_z=4)
    moved = sf.convert(part, kernel=OTHERS[0])
    assert asked == [["step"]]
    assert sf.volume(moved) == pytest.approx(24)


def test_a_profile_extrudes_on_every_kernel() -> None:
    plate = _plate()
    volumes = []
    for name in KERNELS:
        with sf.kernel(name):
            solid = sf.extrude(plate, distance=2)
        assert solid.kernel == name
        volumes.append(sf.volume(solid))
    assert volumes == pytest.approx([2 * (60 - 4 * math.pi)] * len(KERNELS))


def test_a_path_sweeps_on_every_kernel() -> None:
    path = sf.polyline([(0, 0, 0), (0, 0, 10), (10, 0, 10)])
    start = sf.Plane.from_normal(origin=(0, 0, 0), normal=path.tangent_at(0))
    section = sf.profile(sf.circle(radius=1, plane=start))
    for name in KERNELS:
        with sf.kernel(name):
            solid = sf.sweep(section, path)
        assert sf.volume(solid, relative_tolerance=1e-6) == pytest.approx(20 * math.pi)


@pytest.mark.parametrize("name", KERNELS)
def test_every_kernel_raises_solidfuncs_kernel_error(name: sf.KernelName) -> None:
    with sf.kernel(name):
        block = sf.box(size_x=10, size_y=10, size_z=10)
    top = max(sf.faces(block), key=lambda face: face.centroid[2])
    with pytest.raises(sf.KernelError) as caught:
        sf.fillet(block, sf.edges(top), radius=6)
    assert type(caught.value) is sf.KernelError
