# solidfunc

solidfunc is a Python library for designing solid parts in code. You draw flat
profiles and turn them into solids, or start from boxes and cylinders. Then you
combine the solids, round their edges, put parts together into assemblies, and
export STEP files for other CAD programs.

```python
import solidfunc as sf

plate = sf.box(size_x=80, size_y=50, size_z=10)
hole = sf.cylinder(diameter=20, height=10)
part = plate - hole

top = max(sf.faces(part), key=lambda face: face.centroid[2])
rim = [edge for edge in sf.edges(top) if edge.kind == "circle"]
part = sf.fillet(part, rim, radius=2)

sf.export_step(part, "plate.step")
```

<!-- render: part -->
![A plate with a rounded hole](images/plate.png)

## Install

```sh
pip install solidfunc
```

Wheels are available for Linux, macOS, and Windows on Python 3.11 and later. To try
it without installing anything,
[open the example notebook in Colab](https://colab.research.google.com/github/DavidMStraub/solidfunc/blob/main/examples/try_solidfunc.ipynb).

## How it works

Every operation returns a new shape and leaves its inputs unchanged: after
`part = plate - hole`, you can still use `plate` and `hole`. A part is usually written as
a function that takes dimensions and returns a shape.

To select faces and edges, you filter them in Python. `sf.faces(part)` returns a tuple of
faces, each with its position, area, and kind.

The modelling itself is done by a geometry kernel. solidfunc supports three, and you can
[switch between them](guide/kernels.md) without changing your code.

## Contents

- [Tutorial](tutorial.md): build a bracket step by step
- Guides:
    - [Profiles and solids](guide/profiles.md)
    - [Placing and combining](guide/placing.md)
    - [Selecting faces and edges](guide/selecting.md)
    - [Assemblies](guide/assemblies.md)
    - [Viewing and files](guide/files.md)
    - [Choosing a kernel](guide/kernels.md)
- [Gallery](gallery.md): example parts with their code
- Reference: every function and type, grouped by task, starting with
  [profiles](reference/profiles.md)

!!! warning "solidfunc is experimental"

    It is meant for exploring code-based CAD and comparing kernels. For parts you
    depend on, [CadQuery](https://github.com/CadQuery/cadquery) is recommended, as it
    is more mature.

    solidfunc is below 1.0, so a new minor version can change the API.
