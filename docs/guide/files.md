# Viewing and files

## See a part

**In a notebook**, a part at the end of a cell shows itself in 3D. This needs no other
package.

**For a full CAD viewer** where you can also measure, use one of the OCP viewers:

| Where | Install | Import |
| --- | --- | --- |
| VS Code | [OCP CAD Viewer](https://github.com/bernhard-42/vscode-ocp-cad-viewer) extension and `pip install ocp-vscode` | `from ocp_vscode import show` |
| JupyterLab | `pip install jupyter-cadquery` | `from jupyter_cadquery import show` |
| Browser | `pip install ocp-viewer`, then run `python -m ocp_viewer` | `from ocp_viewer import show` |

Each also needs a plugin and the OCCT kernel, which draws the part whichever kernel built
it. Then call `show(part)`:

```sh
pip install ocp-viewer-cadinterface 'solidfunc[occt]'
```

**To save an image** from a script, `pip install pyvista` and use solidfunc's own `show`:

<!-- skip-test -->
```python
from solidfunc import view

view.show(part, screenshot="part.png")
```

## STEP files

STEP is the format to exchange exact geometry with other CAD programs:

```python
import solidfunc as sf

part = sf.box(size_x=30, size_y=20, size_z=10)
sf.export_step(part, "part.step", name="Spacer")
again = sf.import_step("part.step")
```

A STEP file can hold many parts. Choose the import by what you want to do with them:

- `sf.import_step` merges everything into **one shape**. Use it for a single part, or to
  cut or measure the whole.
- `assembly.import_step` returns **a tree** with the parts apart, with their names and
  places. See [Assemblies](assemblies.md).

There is no mesh export, such as STL, yet.

## SVG drawings

`sf.import_svg` reads the closed outlines of a drawing as profiles, one for each separate
area. Use it for logos, lettering, and shapes drawn in a program such as Inkscape:

```python
from pathlib import Path

Path("tag.svg").write_text("""
<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="20mm" viewBox="0 0 40 20">
  <rect id="outline" width="40" height="20" rx="4"/>
  <g id="mark"><circle cx="8" cy="10" r="3"/><path d="M16 6h16v8h-16z"/></g>
</svg>
""")

(outline,) = sf.import_svg("tag.svg", id="outline")
top = sf.Plane(origin=(0, 0, 2))
mark = [
    sf.extrude(p, distance=1) for p in sf.import_svg("tag.svg", id="mark", plane=top)
]
tag = sf.extrude(outline, distance=3) - sf.union(*mark)
```

The lower left corner of the page lies at the plane's origin, and sizes are those of the
drawing in millimetres. `id` picks one element or group. Without it you get every visible
outline, in drawing order.

Only the outlines count, not how they are painted:

- A stroke's width is ignored, so a ring drawn as a circle with a wide stroke becomes a
  full disc.
- A white shape on a black one does not cut a hole. Subtract it, or combine the two in the
  drawing (in Inkscape, Path > Combine).

**Text** must be converted to paths first, because drawing it needs its font. In Inkscape
use Path > Object to Path, or run:

```sh
inkscape in.svg --export-text-to-path --export-plain-svg -o out.svg
```

Open lines, outlines that cross themselves, images, clipping, and masks raise a
`ValueError` that names the element.

## Parts from other Python libraries

`sf.import_shape(obj)` takes a part straight from a library that supports
[`__cad_interface__`](https://github.com/DavidMStraub/cad-interface), a proposed protocol
for exchanging shapes. CadQuery and build123d don't support it: export a STEP file there
and import that.

Reference: [Measuring and files](../reference/files.md)
