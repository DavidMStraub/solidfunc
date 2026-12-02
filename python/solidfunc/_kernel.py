"""Select the kernel extension before any other module imports it.

Experimental: ``SOLIDFUNC_KERNEL`` runs the package on another kernel. ``springrep``
is installed with ``pip install solidfunc-springrep`` or built from a checkout with
``backends/springrep/develop.sh``; ``occt`` with ``pip install 'solidfunc[occt]'``,
on Python 3.12 or later. Every module reaches the kernel through ``solidfunc._core``,
so registering the backend under that name before they load is enough. The default,
``solidcore``, changes nothing.
"""

import os
import sys
from importlib import import_module

KERNEL = os.environ.get("SOLIDFUNC_KERNEL", "solidcore")

# Each alternative kernel: its module, the module it needs, and how to install that.
_BACKENDS = {
    "springrep": (
        "solidfunc._core_springrep",
        "solidfunc._core_springrep",
        "pip install solidfunc-springrep",
    ),
    "occt": (
        "solidfunc._core_occt",
        "nanocct",
        "pip install 'solidfunc[occt]', on Python 3.12 or later",
    ),
}

if KERNEL in _BACKENDS:
    module, needs, install = _BACKENDS[KERNEL]
    try:
        core = import_module(module)
    except ModuleNotFoundError as error:
        if error.name != needs:
            raise
        raise ImportError(
            f"SOLIDFUNC_KERNEL={KERNEL} needs the {KERNEL} backend: {install}"
        ) from error
    sys.modules["solidfunc._core"] = core
    # A normal import binds the submodule on its package; do the same here.
    setattr(sys.modules["solidfunc"], "_core", core)  # noqa: B010  (mypy rejects the assignment)
elif KERNEL != "solidcore":
    raise ImportError(
        f"unknown SOLIDFUNC_KERNEL {KERNEL!r}; use one of 'solidcore', "
        + ", ".join(f"{name!r}" for name in _BACKENDS)
    )
