"""Select the kernel extension before any other module imports it.

Experimental: ``SOLIDFUNC_KERNEL=springrep`` runs the package on the springrep backend,
installed with ``pip install solidfunc-springrep`` or built from a checkout with
``backends/springrep/develop.sh``. Every module reaches the kernel
through ``solidfunc._core``, so registering the backend under that name before they
load is enough. The default, ``solidcore``, changes nothing.
"""

import os
import sys
from importlib import import_module

KERNEL = os.environ.get("SOLIDFUNC_KERNEL", "solidcore")

if KERNEL == "springrep":
    try:
        core = import_module("solidfunc._core_springrep")
    except ModuleNotFoundError as error:
        raise ImportError(
            "SOLIDFUNC_KERNEL=springrep needs the springrep backend: "
            "pip install solidfunc-springrep"
        ) from error
    sys.modules["solidfunc._core"] = core
    # A normal import binds the submodule on its package; do the same here.
    setattr(sys.modules["solidfunc"], "_core", core)  # noqa: B010  (mypy rejects the assignment)
elif KERNEL != "solidcore":
    raise ImportError(
        f"unknown SOLIDFUNC_KERNEL {KERNEL!r}; use 'solidcore' or 'springrep'"
    )
