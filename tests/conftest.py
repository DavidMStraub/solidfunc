"""Run the suite on whichever kernel ``SOLIDFUNC_KERNEL`` selects.

A test marked ``kernel_differs("springrep", reason)`` records where a kernel cannot
meet solidfunc's contract as written. It is expected to fail on that kernel, strictly,
so a mark that stops being true shows up as an unexpected pass.
"""

import pytest
import solidfunc as sf

KERNEL: str = sf.current_kernel()


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "kernel_differs(kernel, reason): expected to fail on that kernel",
    )


def pytest_report_header() -> str:
    return f"solidfunc kernel: {KERNEL}"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        for mark in item.iter_markers("kernel_differs"):
            kernel, reason = mark.args
            if kernel == KERNEL:
                item.add_marker(pytest.mark.xfail(reason=reason, strict=True))
