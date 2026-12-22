"""The errors solidfunc raises, shared by every kernel.

The backends raise ``KernelError`` from here, so ``except sf.KernelError`` catches a
refusal from any kernel.
"""


class KernelError(RuntimeError):
    """The kernel refused an operation or could not carry it out."""


class EmptyResultError(ValueError):
    """A boolean operator left no material."""


KernelError.__module__ = EmptyResultError.__module__ = "solidfunc"
