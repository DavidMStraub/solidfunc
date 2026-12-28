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

solidfunc is a Python library for designing solid parts in code. You draw flat
profiles and turn them into solids, or start from boxes and cylinders. Then you
combine the solids, round their edges, put parts together into assemblies, and
export STEP files for other CAD programs.

What sets it apart is that the same code runs on three geometry kernels, the
libraries that do the actual modelling. The default,
[SolidCore](https://github.com/tangency-labs/solidcore), comes with the package,
and [you can switch](https://github.com/DavidMStraub/solidfunc#kernels).

**solidfunc is experimental.** It is meant for exploring code-based CAD and
comparing kernels. For parts you depend on, I recommend
[CadQuery](https://github.com/CadQuery/cadquery), which is more mature.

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

## Viewing parts

In Jupyter, VS Code, and other notebooks, a part at the end of a cell shows
itself in 3D. This needs no other package.

For a full CAD viewer, where you can also measure, use one of the OCP viewers:

| Where | Viewer | Import |
| --- | --- | --- |
| VS Code | [OCP CAD Viewer](https://github.com/bernhard-42/vscode-ocp-cad-viewer) extension and `pip install ocp-vscode` | `from ocp_vscode import show` |
| JupyterLab | `pip install jupyter-cadquery` | `from jupyter_cadquery import show` |
| Browser | `pip install ocp-viewer`, then run `python -m ocp_viewer` | `from ocp_viewer import show` |

Each also needs a plugin and the OCCT kernel, which draws the part whichever
kernel built it:

```sh
pip install ocp-viewer-cadinterface 'solidfunc[occt]'
```

Then call `show(part)`.

To save an image from a script, `pip install pyvista` and use solidfunc's own
`show`:

```python
from solidfunc import view

view.show(part, screenshot="part.png")
```

## Assemblies

With `solidfunc.assembly`, you put parts together, check that they fit, and
export them as one STEP file that keeps their names, colours, and part numbers.

![A case with a see-through lid and four screws](https://raw.githubusercontent.com/DavidMStraub/solidfunc/main/docs/gallery/bolted-lid.png)

This puts a lid on a hollow case:

```python
import solidfunc as sf
from solidfunc import assembly


def top(part):
    return max(sf.faces(part), key=lambda face: face.centroid[2])


block = sf.box(size_x=80, size_y=50, size_z=30)
case = sf.shell(block, [top(block)], thickness=4)
lid = sf.box(size_x=80, size_y=50, size_z=5)

on_top = assembly.location_on(sf.Plane.from_face(top(case)))
box = assembly.node(
    name="box",
    children=[
        assembly.node(case, name="case", color="#6fa0bc"),
        assembly.node(lid, name="lid", location=on_top),
    ],
)

print(assembly.interferences(box))  # (): the parts touch, but don't overlap
assembly.export_step(box, "box.step")
```

A `node` is a part at a place, or a group of other nodes. Here,
`location_on(...)` puts the lid's origin, the centre of its base, at the centre
of the case's top face. A place is worked out once: there are no joints or
constraints, so if you change the case, run the script again to move the lid.

To see the assembly in a notebook, put `assembly.preview(box)` at the end of a
cell. The [viewers above](https://github.com/DavidMStraub/solidfunc#viewing-parts)
take it too, with `show(box)`. The picture is from
[`examples/bolted_lid.py`](https://github.com/DavidMStraub/solidfunc/blob/main/examples/bolted_lid.py),
which also finds screw holes that are too tight.

The nodes and STEP files come from
[cad-assembly](https://github.com/DavidMStraub/cad-assembly), which is installed
with solidfunc. It is independent of the CAD library: it works with parts from any
library that can export STEP, so one assembly can mix them. Its README shows how to
find, change, and number parts.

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

## Parts from other CAD programs

Import a STEP file, for example from CadQuery, build123d, or a desktop CAD
program:

```python
part = sf.import_step("bracket.step")  # everything merged into one shape
tree = assembly.import_step("gearbox.step")  # an assembly, with its parts apart
```

Python objects can be passed directly if their library supports
[`__cad_interface__`](https://github.com/DavidMStraub/cad-interface), a proposed
protocol for exchanging shapes: `sf.import_shape(obj)`. CadQuery and build123d
don't support it, so use a STEP file for them.

## What works, and what doesn't yet

- **Profiles** from lines, arcs, ellipses, and splines, which you can combine,
  offset, and, except on SolidCore, round at the corners
- **Solids** from primitives, extrusions, revolutions, lofts, and sweeps
- **Changes to solids:** union, difference, and intersection, placing and
  mirroring, fillets, chamfers, and shells
- **Selection and measurement:** faces, edges, and vertices, volume, area,
  centroid, and bounds
- **Assemblies** and STEP import and export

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

You can also use several in one program. A solid stays on the kernel that built
it, and `sf.convert` moves it to another:

```python
plate = sf.profile(sf.rectangle(size_x=40, size_y=20), holes=[sf.circle(radius=5)])
part = sf.extrude(plate, distance=4)  # on the default kernel
with sf.kernel("occt"):
    twin = sf.extrude(plate, distance=4)  # the same profile, on OCCT
print(part.kernel, twin.kernel, sf.volume(part) - sf.volume(twin))
both = part + sf.convert(twin, kernel=part.kernel)  # shapes must share a kernel
```

A few things don't work on every kernel:

- **SolidCore** can't round the corners of profiles, or revolve a profile with
  holes.
- **springrep** combines, offsets, and rounds only profiles made of lines and
  arcs, and can't sweep along a path that mixes straight segments and splines.

A [benchmark](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md)
of 37 small cases with known answers passes on all three. The
[kernel notes](https://github.com/DavidMStraub/solidfunc/blob/main/docs/kernels.md)
list the remaining differences and what the comparison has shown so far.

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
