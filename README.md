<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/logo/lockup-dark.svg">
    <img alt="solidfunc" src="https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/logo/lockup.svg" width="440">
  </picture>
</p>

[![PyPI](https://img.shields.io/pypi/v/solidfunc?cacheSeconds=3600)](https://pypi.org/project/solidfunc/)
[![Python](https://img.shields.io/pypi/pyversions/solidfunc?cacheSeconds=3600)](https://pypi.org/project/solidfunc/)
[![CI](https://github.com/DavidMStraub/solidfunc/actions/workflows/ci.yml/badge.svg)](https://github.com/DavidMStraub/solidfunc/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/DavidMStraub/solidfunc/blob/main/LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24395927.svg)](https://doi.org/10.5281/zenodo.24395927)

solidfunc is a typed, functional Python library for code-based CAD that
runs on three B-rep kernels. Write a part once and build it on
[SolidCore](https://github.com/tangency-labs/solidcore), the default, or,
experimentally, on [springrep](https://github.com/springcraft-ai/springrep)
or [OCCT](https://github.com/Open-Cascade-SAS/OCCT), or on several in one
program. Shapes move between kernels through
[`__cad_interface__`](https://github.com/DavidMStraub/cad-interface), the same
protocol that exchanges parts with other CAD libraries. A benchmark with
known answers checks all three. See
[Kernels](https://github.com/DavidMStraub/solidfunc#kernels).

You draw lines, arcs, and splines, fill them into flat profiles that you can
combine, offset, and round, and build solids from those and from primitives.
Then you place and combine the solids, select faces and edges, round and
chamfer edges, and export STEP files for use in other CAD tools.

## Install

```sh
pip install solidfunc
```

Wheels are available for Linux, macOS, and Windows on Python 3.11 and later.

To try it without installing anything, open the example notebook in Colab:
[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/DavidMStraub/solidfunc/blob/main/examples/try_solidfunc.ipynb)

## A first part

A plate with a hole whose rim is rounded, exported as STEP:

```python
import solidfunc as sf

plate = sf.box(size_x=80, size_y=50, size_z=10)
hole = sf.cylinder(diameter=20, height=10)
part = plate - hole

top = max(sf.faces(part), key=lambda face: face.centroid[2])
hole_edge = [edge for edge in sf.edges(top) if edge.kind == "circle"]
part = sf.fillet(part, hole_edge, radius=2.0)

print(f"{sf.volume(part):.3f} mm³")
sf.export_step(part, "plate.step")
```

Every operation returns a new value and leaves its inputs unchanged. Lengths
are in millimetres and angles in degrees. Selection is plain Python over
typed face and edge data. See the
[API reference](https://github.com/DavidMStraub/solidfunc/blob/main/API.md)
for signatures and conventions.

## Kernels

The same API runs on three B-rep kernels. SolidCore is the default and comes
with the package. The other two are experimental backends for comparison:

| Kernel | Written in | Install | `SOLIDFUNC_KERNEL` |
| --- | --- | --- | --- |
| [SolidCore](https://github.com/tangency-labs/solidcore) | Rust | included | `solidcore` (default) |
| [springrep](https://github.com/springcraft-ai/springrep) | Rust | `pip install solidfunc-springrep` | `springrep` |
| [OCCT](https://github.com/Open-Cascade-SAS/OCCT), through [nanocct](https://github.com/build123d/nanocct) | C++ | `pip install 'solidfunc[occt]'`, on Python 3.12 or later | `occt` |

Set the environment variable to run a script on another kernel, unchanged:

```sh
SOLIDFUNC_KERNEL=springrep python my_part.py
```

Several kernels can also work in one program. Every shape keeps the kernel
that built it, and operations on it run there; `with sf.kernel(...)` chooses
the kernel for new shapes, and `sf.convert` moves a shape to another kernel.
The target kernel reads it through
[`__cad_interface__`](https://github.com/DavidMStraub/cad-interface), the
same protocol `sf.import_shape` uses for parts from other CAD libraries. The
kernels share no in-memory format, so they agree on STEP.

```python
plate = sf.profile(sf.rectangle(size_x=40, size_y=20), holes=[sf.circle(radius=5)])
part = sf.extrude(plate, distance=4)  # on the default kernel
with sf.kernel("occt"):
    twin = sf.extrude(plate, distance=4)  # the same profile, on OCCT
print(part.kernel, twin.kernel, sf.volume(part) - sf.volume(twin))
both = part + sf.convert(twin, kernel=part.kernel)  # shapes must share a kernel
```

A [benchmark](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md)
of 37 small cases checks the kernels against answers known in closed form.
All three pass every case; the results also list accuracy and build times.

### What differs

The kernels agree on the contract, with these exceptions:

- **2D:** SolidCore has no corner fillet for profiles. springrep combines,
  offsets, and fillets profiles of lines and arcs only, and refuses an
  offset that would split an area.
- **Solids from profiles:** SolidCore revolves profiles without holes only.
  springrep sweeps along straight segments or along one curve, not a path of
  both.
- **Errors and files:** only SolidCore names the largest fillet radius that
  fits; springrep and OCCT put a STEP part's name on the product rather
  than the solid.
- **Geometry, to tolerance:** OCCT pads the bounds of some curved surfaces
  by 1e-7 mm, a smooth loft differs by about 0.03% between kernels, and
  kernels may split a solid into faces differently.

The backends' READMEs,
[springrep](https://github.com/DavidMStraub/solidfunc/tree/main/backends/springrep)
and
[OCCT](https://github.com/DavidMStraub/solidfunc/tree/main/python/solidfunc/_core_occt),
list each test that differs and what each binding has to bridge.

## Gallery

Parts from the chapters of
[CAD as Code](https://github.com/DavidMStraub/cad-as-code-book), rebuilt in
solidfunc, and a gasket drawn from flat profiles.

| | |
|---|---|
| ![Clutch brick](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/clutch-brick.png) | ![Battery tray](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/battery-tray.png) |
| [**Clutch brick**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/clutch_brick.py): studs placed on the top face with `place()` | [**Battery tray**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/battery_tray.py): cell pockets, mirrored holes, and a lead-in round selected by radius |
| ![Swept elbow](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/swept-elbow.png) | ![Round-to-rectangle duct](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/duct.png) |
| [**Swept elbow**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/swept_elbow.py): a hollow section swept along a cornered path | [**Duct**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/duct.py): a loft from a circle to a rectangle |
| ![Gasket](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/gasket.png) | |
| [**Gasket**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/gasket.py): flat profiles united, cut, and offset into a window and a sealing bead | |

## Assemblies

`solidfunc.assembly` arranges parts in a tree with names, places, colours, and
part numbers, reads and writes it as STEP, and finds parts that overlap. The
parts can come from different kernels.

```python
import solidfunc as sf
from solidfunc import assembly

case = sf.box(size_x=80, size_y=50, size_z=30)
top = max(sf.faces(case), key=lambda face: face.centroid[2])
lid = sf.box(size_x=80, size_y=50, size_z=5)
box = assembly.node(
    name="box",
    children=[
        assembly.node(case, name="case", color="#6fa0bc"),
        assembly.node(
            lid, name="lid", location=assembly.location_on(sf.Plane.from_face(top))
        ),
    ],
)

assembly.interferences(box)  # () because the parts only touch
assembly.export_step(box, "box.step")
assembly.preview(box)  # in 3D, at the end of a notebook cell
```

[`examples/bolted_lid.py`](https://github.com/DavidMStraub/solidfunc/blob/main/examples/bolted_lid.py)
adds screws and finds holes that are too tight. Places are fixed: there are no
joints or constraints.

The tree comes from [cad-assembly](https://github.com/DavidMStraub/cad-assembly),
a library without a geometry kernel that also works with CadQuery and build123d.
Its README describes everything a tree can do.

## Viewing parts

In Jupyter, VS Code, and other notebook frontends, a shape at the end of a
cell displays itself as an interactive 3D view, with a static image where
scripts can't run.

Outside notebooks, install [PyVista](https://github.com/pyvista/pyvista) with `pip install pyvista`,
then call `show()`:

```python
from solidfunc.view import show

show(part)
```

Pass `screenshot="part.png"` to save a PNG. In Jupyter, `show()` displays a
static preview by default. For an interactive view, install `pyvista[jupyter]`
and pass `jupyter_backend="client"`.

## About this project

### Motivation

The best-known open-source code-CAD libraries for Python,
[CadQuery](https://github.com/CadQuery/cadquery) and
[build123d](https://github.com/build123d/build123d), are built on the
[OpenCascade Technology (OCCT)](https://github.com/Open-Cascade-SAS/OCCT)
kernel. solidfunc asks how much of a parametric code-CAD API depends on its
kernel, and which of its ideas are properties of OCCT rather than of code-CAD
in general.

It was first built on SolidCore, which started as a Rust port of SMLib, the
NURBS B-rep kernel that NVIDIA published as part of
[USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep), and has diverged
from it since. Running the same API on springrep and on OCCT itself then shows
which parts of it hold on every kernel and which don't.

### Scope

solidfunc is a small academic experiment, not a replacement for CadQuery or
build123d. For real work, use one of them. My book
[CAD as Code](https://github.com/DavidMStraub/cad-as-code-book) uses
CadQuery's functional API throughout, and the first part above comes from
[chapter 2](https://github.com/DavidMStraub/cad-as-code-book/blob/main/chapters/ch02-first-parts.md).
solidfunc borrows many ideas from CadQuery and build123d.

### Coverage

solidfunc builds single solids from primitives, extrusions, revolutions,
lofts, and sweeps of profiles drawn with lines, arcs, ellipses, and splines.
Profiles combine with booleans and take offsets and, except on SolidCore,
corner fillets. Solids get booleans, placement, fillets, chamfers, and
shelling, face and edge queries, volume, area, and centroid, and STEP import
and export. Assemblies have fixed places, without joints. Colours of single faces, and open sheets
and shells, aren't supported yet. solidfunc is below 1.0: a new minor
version, such as 0.2, can change the API.

### Findings

- SolidCore builds solids from geometric sketch records (segments, loops,
  regions), not from OCCT's topological edges and wires. solidfunc's
  `Curve`, `Path`, and `Profile` are geometry like those records, and topology
  (`Face`, `Edge`, `Vertex`) only exists inside a solid. A `Profile` is a
  flat region together with its plane, which is what all three kernels take.
- A `Profile` records how it was made: drawn from boundaries, combined,
  offset, or filleted. Each kernel builds that record itself, so a profile,
  like a curve, belongs to no kernel, while a solid stays on the kernel that
  built it.
- The kernels differ most in 2D. SolidCore has exact region booleans and a
  round offset of lines and arcs, but no corner fillet; springrep's regions take lines and arcs
  only; OCCT does all of it for any curve.
- Selection by surface type depends on how the kernel stores surfaces.
  SolidCore stores a round on a straight edge as a cone with a zero
  half-angle, which solidfunc reports as a cylinder. The walls of a swept
  pipe are B-splines on SolidCore, but cylinders on springrep and OCCT.
- SolidCore's booleans consume their operands, so solidfunc copies its
  inputs to keep every value unchanged.
- SolidCore unites many bodies in one call, which became `union(*shapes)`.
- The examples build on all three kernels with the same volumes, except for
  the duct: each kernel fits its smooth loft its own way, so the volumes differ
  by about 0.03%. How a solid is split into faces can also differ.
- OCCT's adaptive volume and area integration can be several per cent off for
  solids with splines while it reports an error of 1e-16. The solids are right;
  the OCCT backend picks another integrator for them.
- The contract bends at the edges: only SolidCore names the largest fillet
  radius that fits, springrep and OCCT name the STEP product rather than the
  solid, and OCCT pads the bounds of some curved surfaces, such as a torus, by
  its 1e-7 mm tolerance.

## Development

The repository includes a [dev container](https://containers.dev/) in
`.devcontainer/` with the pinned Python and Rust toolchains, uv, and the
OCP CAD Viewer extension. Opening the repository in it builds solidfunc
and installs CadQuery for the STEP exchange tests.

To build from source without it, install [uv](https://docs.astral.sh/uv/) and
[Rust](https://rustup.rs/), then run from the cloned repository:

```sh
uv sync --locked --config-setting build-args=--profile=dev
uv run --no-sync pytest
uv run --no-sync python examples/hello_world.py
```

`examples/render_gallery.py` regenerates the gallery images.
`bench/run.py` builds 37 cases whose volume, area and centroid are known in
closed form on each installed kernel and writes the comparison to
[`bench/results.md`](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md).

## Citing

If you use solidfunc in your work, please cite it; GitHub's "Cite this
repository" button gives the reference from
[CITATION.cff](https://github.com/DavidMStraub/solidfunc/blob/main/CITATION.cff).

## License

solidfunc is MIT licensed. SolidCore and the SMLib code it derives from
([USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep)) are Apache-2.0
licensed. The distribution includes the corresponding upstream notices. The
other kernels are installed separately, under their own licenses.
solidfunc is not affiliated with or endorsed by NVIDIA.
