# springrep backend (experimental)

The same private `_core` interface as solidfunc's SolidCore extension, implemented on
[springrep](https://github.com/springcraft-ai/springrep) 2.5.0, a B-rep kernel in safe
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
  selects by reference, so each call gets a fresh feature name and the names go unused.
- **Empty results.** A boolean with nothing left returns an empty solid set, not an
  error; the binding turns it into `None`.
- **Primitives.** `block` grows from its frame's origin; solidfunc's centring convention
  is applied in Python, as on SolidCore.
- **Loft sections.** springrep lofts planar profiles only. A closed planar `Path3D`
  becomes a profile on its own plane; a single closed spline is split in two exactly,
  since springrep closes a one-segment loop only with a periodic curve. A section off its
  plane raises `KernelError`. `degree=1` is a ruled loft, higher degrees a smooth one
  whose degree springrep chooses.
- **Sweeps.** A polyline path becomes springrep's legs, mitred at corners; a single
  spline goes through `along_curve`.
- **Splines.** `spline3d` interpolates at chord-length parameters, so `point_at` differs
  from SolidCore's along the curve, and only the degree the point count allows (a cubic
  from four points) is accepted.
- **Accuracy.** `relative_tolerance` reaches volume only; area and centroid use
  springrep's own accuracy.

## Tests that differ

Marked `kernel_differs("springrep", ...)`, expected to fail on springrep only:

| Test | Why |
|---|---|
| `test_sweep_along_a_line_then_a_spline` | springrep sweeps along legs or along one curve, not a path of both |
| `test_loft_refuses_a_section_that_crosses_itself` | springrep's chord-length cubic through those corners does not loop, so there is nothing to refuse |
| `test_a_fillet_too_large_names_the_largest_that_fits` | springrep's error does not name the largest radius that fits |
| `test_step_file_and_input_preservation` | springrep's STEP writer puts the part name on the product, not on `MANIFOLD_SOLID_BREP` |

The other 186 tests pass. [`bench/results.md`](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md)
compares the kernels' speed and accuracy.

## License

MIT, like solidfunc. springrep is MIT OR Apache-2.0; both of its license texts are in
`licenses/`.
