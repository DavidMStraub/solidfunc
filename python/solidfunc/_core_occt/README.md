# OCCT backend (experimental)

The same private `_core` interface as solidfunc's SolidCore extension, implemented in
Python on [Open CASCADE Technology](https://github.com/Open-Cascade-SAS/OCCT) 8.0.2,
the kernel of CadQuery and build123d, through
[nanocct](https://github.com/build123d/nanocct) 8.0.2.2. The Python package runs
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
  empty result becomes `None`. `union(*shapes)` unites two at a time, not all in one
  OCCT call (see the bugs below).
- **Splines.** solidfunc fits splines through points itself, so OCCT gets the same
  control points as the other kernels.
- **Sweeps.** Corners of a polyline path are mitred (`BRepBuilderAPI_RightCorner`);
  holes are swept separately and cut out. An arc at a sharp corner is refused: OCCT makes
  a valid solid there with part of the arc missing (9% too small in one case).
- **Volume and area.** OCCT's adaptive integration ignores a spline's spans: a prism on a
  six-point closed spline measured 3% too large, with a reported error of 1e-16. Shapes
  with splines are converted to B-spline surfaces first, and solids with both splines and
  ellipses use Gauss-Kronrod integration, which can take seconds. An ellipse comes out
  within about 1e-6 for volumes, and its wall within 3e-5 for areas.
- **Shells.** A shell without open faces is built from the surface and its offset. A
  wall that leaves no valid solid inward is reported with SolidCore's wording.
- **Messages.** OCCT's console messages during STEP reading and writing are held back;
  failures raise `KernelError` instead.
- **Disconnected solids.** OCCT writes them to STEP as an assembly of one product each.
  The backend turns that setting off while it writes, so a shape is always one product.
- **Exit.** When solidfunc's modules import from the backend, OCCT objects reachable
  from its module globals outlive nanocct at interpreter exit, and nanobind then
  reports thousands of leaked objects. The backend clears its globals at exit.

## Bugs found in OCCT

Seen with OCCT 8.0.2. Except for the last one, they give a wrong result without an
error.

The backend works around these:

- **Rounded profile corners.** `BRepFilletAPI_MakeFillet2d` can report success for a
  corner it skipped or an arc that crosses a side, mostly beside arcs. In a face with
  holes it joins the holes and the outline into one broken wire. The backend rounds each
  boundary by itself, checks the result, and raises `KernelError` if a corner does not fit.
- **Unions of three or more solids** in one `BRepAlgoAPI_Fuse` can lose material or return
  no solid, as where a cone runs into a ball at the end of a rod: one case kept 4303 of
  9942 mm³. The backend unites two at a time, which gave the right volume in every such
  case.
- **Distances.** `BRepExtrema_DistShapeShape` can stop short of the closest points, and
  can miss that one solid lies inside another. The backend refines the points and tests
  for a solid inside the other.
- **Helical sweeps.** Turns that overlap, or a profile that reaches the axis, give a
  solid that crosses itself. The backend refuses them.
- **Names in STEP files.** The writer leaves non-ASCII characters unescaped, and the
  setting for the product name appends a count of the files written. The backend escapes
  the characters and names the product itself.
- **Sweeps with a sharp corner at an arc**, and the **volume and area** of shapes with
  splines: see above.

These remain:

- **Booleans on threads** can be wrong. A threaded nut had 873 mm³ instead of 825, and
  a groove cut along a whole rod left nothing.
- **Distances of solids that overlap.** Two tori that share 0.11 mm³ were reported
  0.04 mm apart, one case in about 30,000 random pairs.
- **Threads read from STEP** can be wrong. A nut from SolidCore was 0.03% off, and
  threaded rods from springrep between 4% and 90%. Whether OCCT or the file is at fault
  is not known.
- **Long helices.** A sweep of 100 turns fails with an error.

## Tests that differ

Marked `kernel_differs("occt", ...)`, expected to fail on OCCT only:

| Test | Why |
|---|---|
| `test_round_to_rectangular_loft` | OCCT pads the bounds of a curved surface by its 1e-7 mm tolerance |
| `test_torus_rests_on_z0` | the same padding |
| `test_a_fillet_too_large_names_the_largest_that_fits` | OCCT's error does not name the largest radius that fits |
| `test_step_file_and_input_preservation` | OCCT's STEP writer puts the part name on the product, not on `MANIFOLD_SOLID_BREP` |

The other tests pass, apart from a few that are skipped because they check another
kernel's behaviour.
