# Kernel notes

solidfunc runs the same API on SolidCore, springrep, and OCCT. This page lists
where they differ and what the comparison has shown so far. To install and
switch kernels, see [Choosing a kernel](guide/kernels.md).

## What differs

- **2D:** On SolidCore, `fillet` rounds a profile's corners between straight
  lines only. springrep combines, offsets, and fillets profiles of lines and
  arcs only, and refuses an offset that would split an area.
- **Solids from profiles:** springrep sweeps along straight segments or along
  one curve, not a path of both.
- **Helices:** SolidCore joins turns that overlap; springrep and OCCT refuse
  them, and profiles that touch the axis. OCCT's booleans can go wrong on
  threads: a nut came out with the wrong volume, without an error.
- **Distance:** OCCT can miss that two solids overlap: it gave 0.04 mm for one
  pair of tori in about 30,000 random pairs.
- **Errors and files:** only SolidCore names the largest fillet radius that
  fits; springrep and OCCT put a STEP part's name on the product rather
  than the solid.
- **Geometry, to tolerance:** OCCT pads the bounds of some curved surfaces
  by 1e-7 mm, a smooth loft differs by about 0.03% between kernels, and
  kernels may split a solid into faces differently.

The backends' READMEs, [springrep](https://github.com/DavidMStraub/solidfunc/blob/main/backends/springrep/README.md) and
[OCCT](https://github.com/DavidMStraub/solidfunc/blob/main/python/solidfunc/_core_occt/README.md), list each test that differs and
what each binding has to bridge. The [benchmark](https://github.com/DavidMStraub/solidfunc/blob/main/bench/results.md) compares
accuracy and build times.

## Exchange between kernels

`sf.convert` has the target kernel read the shape through
[`__cad_interface__`](https://github.com/DavidMStraub/cad-interface), as
`sf.import_shape` reads a part from another library. The kernels share no
in-memory format, so they exchange STEP.

## Findings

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
  round offset of lines and arcs, but no corner fillet, so solidfunc rounds the
  corners between straight lines itself; springrep's regions take lines and arcs
  only; OCCT does all of it for any curve.
- Selection by surface type depends on how the kernel stores surfaces.
  SolidCore stores a round on a straight edge as a cone with a zero
  half-angle, which solidfunc reports as a cylinder. The walls of a swept
  pipe are B-splines on SolidCore, but cylinders on springrep and OCCT.
- SolidCore's booleans consume their operands, so solidfunc copies its
  inputs to keep every value unchanged.
- SolidCore's own plane section is wrong where the plane runs along a step of the
  solid or only touches it, so solidfunc cuts the solid in two and reads the
  cut face. The edges of such a face can miss each other by about 1e-6 mm;
  solidfunc joins them, and raises `KernelError` if a face cannot be read whole.
- SolidCore unites many bodies in one call, which became `union(*shapes)`.
- The examples build on all three kernels with the same volumes, except for
  the duct: each kernel fits its smooth loft its own way, so the volumes differ
  by about 0.03%. How a solid is split into faces can also differ.
- OCCT's adaptive volume and area integration can be several per cent off for
  solids with splines while it reports an error of 1e-16. The solids are right;
  the OCCT backend picks another integrator for them.
