"""Create, measure, and export a first solid."""

import solidfunc as sf

block = sf.box(size_x=10, size_y=20, size_z=30)
moved = sf.translate(block, x=100)

print(f"Hello, solidfunc! Box volume: {sf.volume(block):.1f} mm³")
print(f"Original bounds: {sf.bounds(block)}")
print(f"Translated bounds: {sf.bounds(moved)}")

sf.export_step(block, "hello.step", name="Hello, solidfunc!")
print("Wrote hello.step; open it in a STEP viewer or import it with CadQuery.")
