# springrep backend (experimental)

The same private `_core` interface as solidfunc's SolidCore extension, implemented on
[springrep](https://github.com/springcraft-ai/springrep) 2.6.1, a B-rep kernel in safe
Rust. The Python package runs unchanged on either kernel. The point is the comparison:
where the shared API holds on both, and where it bends.

```sh
pip install solidfunc-springrep
SOLIDFUNC_KERNEL=springrep python my_part.py
```

The package adds the extension `solidfunc._core_springrep` and requires the solidfunc
release of the same version, since it implements that release's private interface.
`SOLIDFUNC_KERNEL` is read once, when `solidfunc` is imported, so in a notebook set it
before the first import (`%env SOLIDFUNC_KERNEL=springrep`). `solidfunc._core.KERNEL`
says which kernel is loaded.

From a checkout, build it with Rust 1.99, which `rust-toolchain.toml` in this directory
pins, while solidfunc itself builds with 1.96:

```sh
backends/springrep/develop.sh                       # build, copy next to solidfunc._core
SOLIDFUNC_KERNEL=springrep uv run --no-sync pytest  # the suite on springrep
```

## What the binding has to bridge

- **Names.** springrep names every face after the operation that made it. solidfunc
  selects by reference, so each call gets a fresh feature name and the names go unused. STEP files leave
  them out, so equal shapes give equal files.
- **Empty results.** A boolean with nothing left returns an empty solid set, not an
  error; the binding turns it into `None`.
- **Primitives.** `block` grows from its frame's origin; solidfunc's centring convention
  is applied in Python, as on SolidCore.
- **Loft sections.** springrep lofts planar profiles only. A closed flat `Path`
  becomes a profile on its own plane; a single closed spline is split in two exactly,
  since springrep closes a one-segment loop only with a periodic curve. A section off its
  plane raises `KernelError`. `degree=1` is a ruled loft, higher degrees a smooth one
  whose degree springrep chooses.
- **Sweeps.** A path of lines and arcs becomes springrep's legs, mitred where two lines
  meet at a corner; a single other curve goes through `along_curve`, which cannot close.
- **Splines.** solidfunc fits splines through points itself, so springrep gets the same
  control points as the other kernels. Splines of degree 3 or less stay springrep
  B-splines unless they close; others, such as a ten-point Bézier, become NURBS.
- **Closed curves.** An arc of a whole turn goes in as two halves, unless it is springrep's
  own circle from +X.
- **Accuracy.** `relative_tolerance` reaches volume only; area and centroid use
  springrep's own accuracy.

## Bugs found in springrep

Seen with springrep 2.6.1. The binding works around these, which give a wrong result
without an error:

- **Rounded profile corners.** `Region::fillet` finds a corner by its two sides. Half a
  disc has two corners between the same two sides, and both get rounded when only one is
  asked for. The binding splits one of the sides to tell them apart.
- **Holes cut off by a rounded corner** disappear from the profile. The binding raises
  `KernelError`.

This one raises an error:

- **Corners beside an arc** are refused in rare cases where the fillet fits ("the region
  crosses itself"): 4 of 8,479 random profiles, of which three were checked by hand.

## Tests that differ

Marked `kernel_differs("springrep", ...)`, expected to fail on springrep only:

| Test | Why |
|---|---|
| `test_sweep_along_a_line_then_a_spline` | springrep sweeps along legs or along one curve, not a path of both |
| `test_sweep_round_a_closed_ellipse` | springrep closes a sweep along lines and arcs only |
| `test_a_fillet_too_large_names_the_largest_that_fits` | springrep's error does not name the largest radius that fits |
| `test_step_file_and_input_preservation` | springrep's STEP writer puts the part name on the product, not on `MANIFOLD_SOLID_BREP` |
| `test_booleans_of_freeform_profiles` | springrep combines, offsets, and fillets regions of lines and arcs only |
| `test_offset_that_leaves_nothing` | springrep refuses an offset that swallows an edge, rather than returning nothing |

The other tests pass, apart from a few that are skipped because they check another
kernel's behaviour. [`bench/results.md`](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md)
compares the kernels' speed and accuracy.

## License

MIT, like solidfunc. springrep is MIT OR Apache-2.0; both of its license texts are in
`licenses/`.
