"""Kernels: which are installed, and which one builds new shapes.

solidfunc runs on SolidCore (``solidcore``), springrep (``springrep``), and OCCT
(``occt``), and can use several in one program. Every shape keeps the kernel that
built it, and operations on shapes run there. Only building from scratch, such as a
primitive, an extrusion of a profile, or a STEP import, uses the current kernel:
``SOLIDFUNC_KERNEL`` at start-up (default ``solidcore``), changed for the program
with ``set_kernel()`` or for a block with ``with kernel(...)``.

``springrep`` is installed with ``pip install solidfunc-springrep`` or built from a
checkout with ``backends/springrep/develop.sh``; ``occt`` with
``pip install 'solidfunc[occt]'``, on Python 3.12 or later.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from importlib import import_module
from typing import Literal, TypeAlias, cast, get_args

from ._backend import Kernel

KernelName: TypeAlias = Literal["solidcore", "springrep", "occt"]

# Each kernel: its module, the module it needs, and how to install that.
_BACKENDS: dict[str, tuple[str, str, str]] = {
    "solidcore": ("solidfunc._core", "solidfunc._core", "reinstall solidfunc"),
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
_loaded: dict[str, Kernel] = {}


def backend(name: str) -> Kernel:
    """The backend module of the named kernel, loaded on first use."""
    if name not in _BACKENDS:
        choices = ", ".join(map(repr, get_args(KernelName)))
        raise ValueError(f"unknown kernel {name!r}; use one of {choices}")
    if name not in _loaded:
        module, needs, install = _BACKENDS[name]
        try:
            _loaded[name] = cast(Kernel, import_module(module))
        except ModuleNotFoundError as error:
            if error.name != needs:
                raise
            raise ImportError(
                f"the {name} kernel is not installed: {install}"
            ) from error
    return _loaded[name]


def _startup() -> Kernel:
    name = os.environ.get("SOLIDFUNC_KERNEL", "solidcore")
    try:
        return backend(name)
    except ValueError as error:
        raise ImportError(f"SOLIDFUNC_KERNEL: {error}") from error


_default = _startup()
_block: ContextVar[Kernel | None] = ContextVar("solidfunc_kernel", default=None)


def current() -> Kernel:
    """The backend that builds new shapes."""
    return _block.get() or _default


def current_kernel() -> KernelName:
    """Return the name of the kernel that builds new shapes."""
    return cast(KernelName, current().KERNEL)


def set_kernel(name: KernelName, /) -> None:
    """Build new shapes on the named kernel from now on.

    Shapes built earlier stay on their own kernels. Inside ``with kernel(...)``
    the block's kernel still wins. An unknown name raises ``ValueError``, and a
    kernel that is not installed raises ``ImportError``.
    """
    global _default
    _default = backend(name)


@contextmanager
def kernel(name: KernelName, /) -> Iterator[None]:
    """Build new shapes on the named kernel inside a ``with`` block.

    The previous kernel returns when the block ends. Blocks nest, and each thread
    and task has its own. An unknown name raises ``ValueError``, and a kernel that
    is not installed raises ``ImportError``.
    """
    token = _block.set(backend(name))
    try:
        yield
    finally:
        _block.reset(token)


def available_kernels() -> tuple[KernelName, ...]:
    """Return the names of the installed kernels, loading each one to find out."""
    found: list[KernelName] = []
    for name in get_args(KernelName):
        try:
            backend(name)
        except ImportError:
            continue
        found.append(name)
    return tuple(found)
