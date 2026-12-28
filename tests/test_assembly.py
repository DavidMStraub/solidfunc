"""Assemblies: parts at their places, and their 3D display."""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cad_assembly
import pytest
import solidfunc as sf
from cad_assembly import from_step, to_step
from solidfunc import assembly
from solidfunc.assembly import Location, Node, Product, node


def cube() -> sf.Shape:
    return sf.box(size_x=10, size_y=10, size_z=10)


def at(x: float, y: float = 0, z: float = 0) -> Location:
    return Location.translation(x, y, z)


class Foreign:
    """An object of another library, which counts how often it is asked."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.asked: list[Sequence[str] | None] = []

    def __cad_interface__(self, *, accept: Sequence[str] | None = None) -> Any:
        self.asked.append(accept)
        return self.inner.__cad_interface__(accept=accept)


def test_a_location_places_like_place() -> None:
    part = sf.box(size_x=1, size_y=2, size_z=3)
    top = sf.Plane(origin=(5, 6, 7), x_dir=(1, 2, 0), y_dir=(0, 1, 1))
    location = assembly.location_on(top)
    [found] = assembly.placed(node(part, location=location))
    for corner, expected in zip(
        sf.bounds(found.shape), sf.bounds(sf.place(part, top)), strict=True
    ):
        assert corner == pytest.approx(expected, abs=1e-6)
    back = assembly.plane_of(location)
    assert back.origin == pytest.approx(top.origin)
    assert back.x_dir == pytest.approx(top.x_dir)
    assert back.y_dir == pytest.approx(top.y_dir)


def test_placed_keeps_touching_parts_apart() -> None:
    part = cube()
    pair = node(
        name="pair",
        color="red",
        children=[
            node(part, name="left"),
            node(part, name="right", location=at(10), color="#0000ff80"),
        ],
    )
    tree = node(name="top", location=at(0, 0, 5), children=[node(pair, name="pair")])
    left, right = assembly.placed(tree)
    assert left.path == ("pair", "left")
    assert right.path == ("pair", "right")
    assert left.color == (1, 0, 0, 1)
    assert right.color == pytest.approx((0, 0, 1, 128 / 255))
    assert [sf.volume(p.shape) for p in (left, right)] == pytest.approx([1000, 1000])
    assert sf.bounds(right.shape).min == pytest.approx((5, -5, 5), abs=1e-6)


def test_a_part_of_another_library_is_imported_once() -> None:
    part = Foreign(cube())
    tree = node(children=[node(part, name="a"), node(part, name="b", location=at(20))])
    found = assembly.placed(tree)
    assert part.asked == [["step"]]
    assert [sf.volume(p.shape) for p in found] == pytest.approx([1000, 1000])
    assert found[0].shape.kernel == sf.current_kernel()


def test_an_assembly_of_another_library_is_taken_apart() -> None:
    inner = node(
        color="green",
        children=[
            node(cube(), name="a"),
            node(cube(), name="b", location=at(5), color="blue"),
        ],
    )
    tree = node(
        name="top", children=[node(Foreign(inner), name="x", location=at(0, 3))]
    )
    a, b = assembly.placed(tree)
    assert (a.path, b.path) == (("x", "a"), ("x", "b"))
    assert b.color == (0, 0, 1, 1)
    assert a.color is not None and a.color != b.color
    assert sf.bounds(b.shape).min == pytest.approx((0, -2, 0), abs=1e-6)
    # The overlap inside it is found, too.
    [clash] = assembly.interferences(tree)
    assert clash.volume == pytest.approx(500)


def test_interferences() -> None:
    part = cube()
    tree = node(
        children=[
            node(part, name="a"),
            node(part, name="touching", location=at(-10)),
            node(part, name="overlapping", location=at(8, 8)),
            node(part, name="far", location=at(100)),
        ]
    )
    [clash] = assembly.interferences(tree)
    assert (clash.first, clash.second) == (("a",), ("overlapping",))
    assert clash.volume == pytest.approx(40)
    assert sf.bounds(clash.shape).min == pytest.approx((3, 3, 0), abs=1e-6)
    assert assembly.interferences(tree, min_volume=41) == ()
    with pytest.raises(ValueError, match="min_volume"):
        assembly.interferences(tree, min_volume=-1)


def test_a_pin_that_fills_its_hole_only_touches_it() -> None:
    pin = sf.cylinder(radius=2, height=10)
    children = [node(cube() - pin, name="block"), node(pin, name="pin")]
    assert assembly.interferences(node(children=children)) == ()
    thick = node(sf.cylinder(radius=2.1, height=10), name="pin")
    [clash] = assembly.interferences(node(children=[children[0], thick]))
    assert clash.volume == pytest.approx(3.14159265 * (2.1**2 - 4) * 10, rel=1e-6)


@pytest.mark.skipif(len(sf.available_kernels()) < 2, reason="needs two kernels")
def test_interferences_between_kernels() -> None:
    here = cube()
    other = next(k for k in sf.available_kernels() if k != here.kernel)
    with sf.kernel(other):
        there = cube()
    tree = node(
        children=[node(here, name="a"), node(there, name="b", location=at(9))],
    )
    assert [p.shape.kernel for p in assembly.placed(tree)] == [here.kernel, other]
    [clash] = assembly.interferences(tree)
    assert clash.volume == pytest.approx(100)
    assert clash.shape.kernel == here.kernel


def test_a_failing_pair_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(left: sf.Shape, right: sf.Shape) -> None:
        raise sf.KernelError("no luck")

    monkeypatch.setattr(assembly, "intersection", fail)
    tree = node(children=[node(cube(), name="a"), node(cube(), name="b")])
    with pytest.raises(sf.KernelError, match="'a' with 'b': no luck"):
        assembly.interferences(tree)


def test_only_trees() -> None:
    for function in (assembly.placed, assembly.interferences, assembly.preview):
        with pytest.raises(TypeError, match="not Shape"):
            function(cube())  # type: ignore[operator]


def test_a_disconnected_part_stays_one_part() -> None:
    two = cube() + sf.translate(cube(), x=30)
    tree = from_step(to_step(node(children=[node(two, name="two")])))
    [part] = tree.walk()
    assert part.path == ("two",)
    assert sf.volume(sf.import_shape(part.part)) == pytest.approx(2000)


def test_equal_shapes_give_equal_step() -> None:
    """So two equal parts can have one part number."""
    screw = Product(number="M8")
    children: list[Node] = [
        node(cube() - sf.cylinder(radius=2, height=10), name=name, product=screw)
        for name in "ab"
    ]
    assert to_step(node(children=children)).count(b"MANIFOLD_SOLID_BREP(") == 1


def test_preview_draws_a_shared_part_from_one_mesh() -> None:
    part = cube()
    tree = node(
        name="pair",
        children=[
            node(part, name="a", color="red"),
            node(part, name="b", location=at(20), color="#0000ff80"),
        ],
    )
    shown = assembly.preview(tree)
    bundle = shown._repr_mimebundle_()
    assert bundle["text/plain"] == str(tree)
    svg = bundle["image/svg+xml"]
    assert re.search(r'fill="#[0-9a-f]{2}0000"', svg)
    assert 'fill-opacity="0.502"' in svg
    found = re.search(r", (\{.*\})\);</script>$", bundle["text/html"])
    assert found is not None
    data = json.loads(found[1])
    assert len(data["meshes"]) == 1
    assert [item["mesh"] for item in data["items"]] == [0, 0]
    assert data["items"][0]["color"] == [1, 0, 0, 1]
    assert data["items"][1]["matrix"][12:] == [20, 0, 0, 1]
    assert set(shown._repr_mimebundle_(include={"text/plain"})) == {"text/plain"}


def test_the_static_image_leaves_out_hidden_parts() -> None:
    inside = sf.box(size_x=2, size_y=2, size_z=2)
    red = node(inside, name="inside", location=at(0, 0, 4), color="red")

    def reds(outer: str) -> int:
        tree = node(children=[node(cube(), name="outer", color=outer), red])
        svg = assembly.preview(tree)._repr_mimebundle_()["image/svg+xml"]
        return len(re.findall(r'fill="#[0-9a-f]{2}0000"', svg))

    assert reds("blue") == 0
    assert reds("#0000ff80") > 0


def test_step_file_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "pair.step"
    screw = Product(number="M8")
    children = [node(cube(), name="a", product=screw), node(cube(), name="b")]
    assembly.export_step(node(name="pair", children=children), path)
    tree = assembly.import_step(path)
    assert tree["a"].product is not None and tree["a"].product.number == "M8"
    volumes = [sf.volume(part.shape) for part in assembly.placed(tree)]
    assert volumes == pytest.approx([1000, 1000])


def test_the_tree_is_cad_assembly_s_own() -> None:
    for name in ("Location", "Node", "Product", "export_step", "import_step", "node"):
        assert getattr(assembly, name) is getattr(cad_assembly, name)
