# Choosing a kernel

A geometry kernel stores solids as exact faces and edges and does the calculations for
modelling operations. solidfunc supports three:

| Kernel | Written in | Install | Name |
| --- | --- | --- | --- |
| [SolidCore](https://github.com/tangency-labs/solidcore) | Rust | included | `solidcore` |
| [springrep](https://github.com/springcraft-ai/springrep) | Rust | `pip install solidfunc-springrep` | `springrep` |
| [OCCT](https://github.com/Open-Cascade-SAS/OCCT) | C++ | `pip install 'solidfunc[occt]'`, on Python 3.12 or later | `occt` |

SolidCore is the default. The other two are experimental. Try one of them if SolidCore
doesn't support an operation, or to check a result on a second kernel.

## Switch the whole script

Set an environment variable, and leave the script as it is:

```sh
SOLIDFUNC_KERNEL=springrep python my_part.py
```

## Use several at once

`with sf.kernel(...)` builds new shapes on another kernel. A shape stays on the kernel
that built it, and shapes on different kernels can't be combined until you convert one:

<!-- skip-test -->
```python
import solidfunc as sf

plate = sf.profile(sf.rectangle(size_x=40, size_y=20))
part = sf.extrude(plate, distance=4)  # on the default kernel
with sf.kernel("occt"):
    twin = sf.extrude(plate, distance=4)  # the same profile, on OCCT

print(part.kernel, twin.kernel, sf.volume(part) - sf.volume(twin))
both = part + sf.convert(twin, kernel=part.kernel)
```

Curves and profiles belong to no kernel, so `plate` works on both. `convert` goes through
STEP. The geometry carries over, but faces may be split differently, and faces and edges
you selected before don't carry over.

## What doesn't work everywhere

| | SolidCore | springrep | OCCT |
| --- | --- | --- | --- |
| Round the corners of a profile | no | lines and arcs only | yes |
| Combine profiles with splines | yes | no | yes |
| Offset profiles with splines | no | no | yes |
| Offset that splits an area or removes an edge | yes | no | yes |
| Revolve a profile with holes | no | yes | yes |
| Sweep along straight segments and splines in one path | yes | no | yes |

An operation a kernel can't do raises `KernelError`. The [kernel notes](../kernels.md)
have the finer differences and what the comparison has shown so far.

Reference: [Kernels and errors](../reference/kernels.md)
