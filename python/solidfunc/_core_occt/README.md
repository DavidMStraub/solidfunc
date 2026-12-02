# OCCT backend (experimental)

The same private `_core` interface as solidfunc's SolidCore extension, implemented in
Python on [Open CASCADE Technology](https://github.com/Open-Cascade-SAS/OCCT) 8.0.2,
the kernel of CadQuery and build123d, through
[nanocct](https://github.com/bernhard-42/nanocct) 8.0.2.1. The Python package runs
unchanged on it. The point is the comparison: where the shared API holds on OCCT, and
where it bends.

```sh
pip install 'solidfunc[occt]'
SOLIDFUNC_KERNEL=occt python my_part.py
```

nanocct ships prebuilt wheels for Linux (x86_64, aarch64), macOS (arm64, x86_64), and
Windows (x64), on Python 3.12 or later, and no source distribution: on other platforms
and on Python 3.11 the extra does not install. `SOLIDFUNC_KERNEL` is read once, when
`solidfunc` is imported, so in a notebook set it before the first import
(`%env SOLIDFUNC_KERNEL=occt`). `solidfunc._core.KERNEL` says which kernel is loaded.

## What the binding has to bridge

- **Values.** OCCT's shapes are shared, immutable handles, so a `Shape` wraps one and
  every operation builds a new one; no copies are needed to keep inputs unchanged.
- **References.** A face, edge, or vertex is its shape and its index in that shape's
  indexed map of subshapes. Degenerate edges, at a sphere's poles or a cone's apex, are
  left out, as on the other kernels.
- **Booleans.** OCCT keeps the faces and edges a boolean splits on one surface;
  `ShapeUpgrade_UnifySameDomain` merges them, as SolidCore's results have them. An
  empty result becomes `None`.
- **Splines.** `spline3d` interpolates as SolidCore does (chord-length parameters,
  averaged knots, The NURBS Book §9.2.1), in the binding, so the curves are the same.
- **Sweeps.** Corners of a polyline path are mitred (`BRepBuilderAPI_RightCorner`);
  holes are swept separately and cut out.
- **Shells.** A shell without open faces is built from the surface and its offset. A
  wall that leaves no valid solid inward is reported with SolidCore's wording.
- **Messages.** OCCT's console messages during STEP reading and writing are held back;
  failures raise `KernelError` instead.
- **Exit.** When solidfunc's modules import from the backend, OCCT objects reachable
  from its module globals outlive nanocct at interpreter exit, and nanobind then
  reports thousands of leaked objects. The backend clears its globals at exit.

## Tests that differ

Marked `kernel_differs("occt", ...)`, expected to fail on OCCT only:

| Test | Why |
|---|---|
| `test_round_to_rectangular_loft` | OCCT pads the bounds of a curved surface by its 1e-7 mm tolerance |
| `test_torus_rests_on_z0` | the same padding |
| `test_a_fillet_too_large_names_the_largest_that_fits` | OCCT's error does not name the largest radius that fits |
| `test_step_file_and_input_preservation` | OCCT's STEP writer puts the part name on the product, not on `MANIFOLD_SOLID_BREP` |

The other 186 tests pass, in about 1.5 s, against 85 s on SolidCore. Two of them fail
on springrep: OCCT sweeps along a path of a line and a spline, which springrep cannot,
and the binding refuses a loft section that crosses itself because it fits
`spline3d` as SolidCore does, so the section loops as it does there.
