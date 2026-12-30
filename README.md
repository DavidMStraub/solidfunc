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
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24395927-blue)](https://doi.org/10.5281/zenodo.24395927)

solidfunc is a Python library for designing solid parts in code. You draw flat
profiles and turn them into solids, or start from boxes and cylinders. Then you
combine the solids, round their edges, put parts together into assemblies, and
export STEP files for other CAD programs.

The same code runs on three geometry kernels, the libraries that do the actual
modelling. The default, [SolidCore](https://github.com/tangency-labs/solidcore), comes
with the package.

**[Documentation](https://davidstraub.de/solidfunc/)** ·
[Tutorial](https://davidstraub.de/solidfunc/tutorial/) ·
[Reference](https://davidstraub.de/solidfunc/reference/solids/) ·
[Try it in Colab](https://colab.research.google.com/github/DavidMStraub/solidfunc/blob/main/examples/try_solidfunc.ipynb)

## A first part

```sh
pip install solidfunc
```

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

<img alt="The plate with its rounded hole" src="https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/images/plate.png" width="560">

Every operation returns a new value and leaves its inputs unchanged. Faces and edges
are selected in plain Python. In a notebook, a part at the end of a cell shows itself
in 3D. The [tutorial](https://davidstraub.de/solidfunc/tutorial/) builds a bracket step by step.

Wheels are available for Linux, macOS, and Windows on Python 3.11 and later.

**solidfunc is experimental.** It is meant for exploring code-based CAD and
comparing kernels. For parts you depend on, I recommend
[CadQuery](https://github.com/CadQuery/cadquery), which is more mature.

## Gallery

Parts from the chapters of
[CAD as Code](https://github.com/DavidMStraub/cad-as-code-book), rebuilt in
solidfunc, plus a gasket drawn from flat profiles and an assembly.

| | |
|---|---|
| ![Clutch brick](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/clutch-brick.png) | ![Battery tray](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/battery-tray.png) |
| [**Clutch brick**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/clutch_brick.py): studs placed on the top face with `place()` | [**Battery tray**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/battery_tray.py): cell pockets, mirrored holes, and a lead-in round selected by radius |
| ![Swept elbow](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/swept-elbow.png) | ![Round-to-rectangle duct](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/duct.png) |
| [**Swept elbow**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/swept_elbow.py): a hollow section swept along a cornered path | [**Duct**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/duct.py): a loft from a circle to a rectangle |
| ![Gasket](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/gasket.png) | ![Bolted lid](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/bolted-lid.png) |
| [**Gasket**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/gasket.py): flat profiles united, cut, and offset into a window and a sealing bead | [**Bolted lid**](https://github.com/DavidMStraub/solidfunc/blob/main/examples/bolted_lid.py): an assembly of a case, a see-through lid, and four screws |

## What works, and what doesn't yet

- **[Profiles](https://davidstraub.de/solidfunc/guide/profiles/)** from lines, arcs, ellipses, and splines, which you can combine,
  offset, and round at the corners
- **Solids** from primitives, extrusions, revolutions, lofts, and sweeps
  along paths and helices
- **Changes to solids:** union, difference, and intersection, placing and
  mirroring, splitting and cross-sections, fillets, chamfers, and shells
- **[Selection](https://davidstraub.de/solidfunc/guide/selecting/) and measurement:** faces, edges, and vertices, volume, area,
  centroid, bounds, and the distance between two shapes
- **[Assemblies](https://davidstraub.de/solidfunc/guide/assemblies/)** of several parts, with a check that they fit
- **[Files](https://davidstraub.de/solidfunc/guide/files/):** STEP import and export, SVG import

Not supported yet: joints between parts, colours of single faces, and open
surfaces that don't enclose a solid.

solidfunc is below 1.0, so a new minor version can change the API.

## Kernels

A geometry kernel stores solids as exact faces and edges and computes with them.
SolidCore is the default. The other two are experimental:

| Kernel | Written in | Install | `SOLIDFUNC_KERNEL` |
| --- | --- | --- | --- |
| [SolidCore](https://github.com/tangency-labs/solidcore) | Rust | included | `solidcore` (default) |
| [springrep](https://github.com/springcraft-ai/springrep) | Rust | `pip install solidfunc-springrep` | `springrep` |
| [OCCT](https://github.com/Open-Cascade-SAS/OCCT), through [nanocct](https://github.com/build123d/nanocct) | C++ | `pip install 'solidfunc[occt]'`, on Python 3.12 or later | `occt` |

Set the environment variable to run a script on another kernel, unchanged:

```sh
SOLIDFUNC_KERNEL=springrep python my_part.py
```

You can also use several kernels in one program and convert solids between them. See
[Choosing a kernel](https://davidstraub.de/solidfunc/guide/kernels/) for how, and for what each kernel can't do. A
[benchmark](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md) of 37
small cases with known answers passes on all three.

## About this project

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

My book [CAD as Code](https://github.com/DavidMStraub/cad-as-code-book) uses
CadQuery's functional API throughout, and the first part above comes from
[chapter 2](https://github.com/DavidMStraub/cad-as-code-book/blob/main/chapters/ch02-first-parts.md).
solidfunc borrows many ideas from CadQuery and build123d.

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

`examples/render_gallery.py` regenerates the gallery images, and
`examples/render_docs.py` the pictures in the documentation. To preview the
documentation, run `uv run --only-group docs zensical serve`.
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
