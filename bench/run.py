"""Run the benchmark cases on each kernel and compare them with the known answers.

    uv run --no-sync python bench/run.py                       # every kernel installed
    uv run --no-sync python bench/run.py --kernels solidcore   # one kernel
    uv run --no-sync python bench/run.py --case fillet         # names with "fillet"

``SOLIDFUNC_KERNEL`` is read when solidfunc is imported, so each kernel runs in a
process of its own. The results go to ``bench/results.json`` and a Markdown
summary (accuracy, build times, face counts) to ``bench/results.md``;
commit them to see what a kernel update moves.
Times are wall-clock medians on this machine, for comparing kernels with each
other, not across machines.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from math import dist, floor, log10
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
KERNELS = ("solidcore", "springrep", "occt")


@dataclass
class Result:
    """What one case gave on one kernel."""

    case: str
    group: str
    status: str  # "pass", "off", "error", "skip"
    volume_error: float | None = None
    area_error: float | None = None
    centroid_error: float | None = None
    faces: int | None = None
    faces_expected: int | None = None
    time_ms: float | None = None
    message: str = ""


def _relative(actual: float, expected: float) -> float:
    return abs(actual - expected) / abs(expected)


def _measure(case: Any, repeat: int, tolerance: float) -> Result:
    import solidfunc as sf

    result = Result(case.name, case.group, "pass", faces_expected=case.faces)
    times = []
    shape = None
    for _ in range(repeat):
        start = time.perf_counter()
        try:
            shape = case.build()
        except Exception as error:  # every failure is a result
            if case.refuses and isinstance(error, case.refuses):
                result.message = f"{type(error).__name__}: {error}"
                return result
            result.status = "error"
            result.message = f"{type(error).__name__}: {error}"
            return result
        times.append((time.perf_counter() - start) * 1000)
    result.time_ms = statistics.median(times)

    if case.refuses:
        result.status = "off"
        result.message = f"built, expected {case.refuses.__name__}"
        return result
    if case.empty or shape is None:
        if not (case.empty and shape is None):
            result.status = "off"
            result.message = "not empty" if case.empty else "empty result"
        return result

    try:
        if case.volume is not None:
            result.volume_error = _relative(sf.volume(shape), case.volume)
        if case.area is not None:
            result.area_error = _relative(sf.area(shape), case.area)
        if case.centroid is not None:
            # Relative to the part's size, so it reads like the other errors.
            size = dist(*sf.bounds(shape))
            result.centroid_error = dist(sf.centroid(shape), case.centroid) / size
        result.faces = len(sf.faces(shape))
    except Exception as error:
        result.status = "error"
        result.message = f"measuring: {type(error).__name__}: {error}"
        return result

    errors = [result.volume_error, result.area_error, result.centroid_error]
    worst = max((e for e in errors if e is not None), default=0.0)
    if worst > tolerance:
        result.status = "off"
        result.message = f"worst relative error {worst:.1e}"
    return result


def _worker(names: list[str], repeat: int, tolerance: float) -> None:
    sys.path.insert(0, str(HERE))
    from cases import CASES
    from solidfunc import current_kernel

    KERNEL = current_kernel()

    results = [
        asdict(_measure(case, repeat, tolerance))
        for case in CASES
        if case.name in names
    ]
    json.dump({"kernel": KERNEL, "results": results}, sys.stdout)


def _run_kernel(
    kernel: str, names: list[str], repeat: int, tolerance: float
) -> list[dict[str, Any]] | str:
    command = [
        sys.executable,
        __file__,
        "--worker",
        "--repeat",
        str(repeat),
        "--tolerance",
        str(tolerance),
        "--names",
        ",".join(names),
    ]
    env = {**os.environ, "SOLIDFUNC_KERNEL": kernel}
    done = subprocess.run(command, env=env, capture_output=True, text=True)
    if done.returncode != 0:
        lines = done.stderr.strip().splitlines()
        return lines[-1] if lines else f"exit {done.returncode}"
    results: list[dict[str, Any]] = json.loads(done.stdout)["results"]
    return results


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True)
    return done.stdout.strip()


def _worst(result: dict[str, Any]) -> float | None:
    errors = [result[key] for key in ("volume_error", "area_error", "centroid_error")]
    return max((e for e in errors if e is not None), default=None)


def _digits(result: dict[str, Any] | None) -> str:
    """Correct significant digits of the worst measured value, or the outcome."""
    if result is None:
        return "–"
    status = result["status"]
    if status == "error":
        return "error"
    if result["group"] == "refusal":
        return "refused" if status == "pass" else "✗ built"
    worst = _worst(result)
    if worst is None:
        text = "✓"
    elif worst < 1e-15:
        text = "15+"
    else:
        text = str(floor(-log10(worst)))
    return text if status == "pass" else f"✗ {text}"


def _ms(result: dict[str, Any] | None) -> str:
    if result is None or result["time_ms"] is None:
        return ""
    time_ms: float = result["time_ms"]
    if time_ms < 1:
        return "<1"
    return f"{time_ms:.1f}" if time_ms < 10 else f"{time_ms:.0f}"


def _table(
    header: list[str], rows: list[list[str]], numeric_from: int = 1
) -> list[str]:
    align = ["---" if i < numeric_from else "---:" for i in range(len(header))]
    return [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(align) + " |",
        *("| " + " | ".join(row) + " |" for row in rows),
    ]


def _markdown(runs: dict[str, list[dict[str, Any]]], tolerance: float) -> str:
    kernels = list(runs)
    by_kernel = {k: {r["case"]: r for r in rs} for k, rs in runs.items()}
    names = list(dict.fromkeys(r["case"] for rs in runs.values() for r in rs))
    groups = {r["case"]: r["group"] for rs in runs.values() for r in rs}
    expected = {r["case"]: r["faces_expected"] for rs in runs.values() for r in rs}

    def row(name: str) -> list[dict[str, Any] | None]:
        return [by_kernel[k].get(name) for k in kernels]

    passed = ", ".join(
        f"{k} {sum(r['status'] == 'pass' for r in runs[k])}/{len(runs[k])}"
        for k in kernels
    )
    dirty = " (uncommitted changes)" if _git("status", "--porcelain") else ""
    lines = [
        "# Benchmark results",
        "",
        f"solidfunc {_git('rev-parse', '--short', 'HEAD')}{dirty},"
        f" Python {platform.python_version()}, {platform.machine()}.",
        "",
        f"**Passed:** {passed}. A case passes when its volume, area and centroid"
        f" are all within {tolerance:.0e} (relative) of the closed-form answer,"
        " or when it is refused as it should be.",
        "",
        "## Accuracy",
        "",
        "Correct significant digits of the least accurate measured value"
        " (15+ is full double precision; 6 is the pass mark).",
        "",
        *_table(
            ["Case", *kernels],
            [[name, *(_digits(r) for r in row(name))] for name in names],
        ),
        "",
        "## Build time",
        "",
        "Median of the timed builds, in milliseconds, on this machine.",
        "",
    ]
    timed = [name for name in names if groups[name] != "refusal"]
    totals = [
        f"**{sum(r['time_ms'] or 0 for r in runs[k] if r['group'] != 'refusal'):.0f}**"
        for k in kernels
    ]
    lines += _table(
        ["Case", *kernels],
        [[name, *(_ms(r) for r in row(name))] for name in timed]
        + [["**total**", *totals]],
    )

    differing = []
    for name in timed:
        counts = [r["faces"] if r else None for r in row(name)]
        known = [c for c in counts if c is not None]
        if known and (len(set(known)) > 1 or expected[name] not in (None, known[0])):
            want = "" if expected[name] is None else str(expected[name])
            differing.append(
                [name, want, *("" if c is None else str(c) for c in counts)]
            )
    lines += ["", "## Face counts", ""]
    if differing:
        lines += [
            "Where a kernel splits the boundary differently from the expected count"
            " (a kernel that merges what it can) or from another kernel. Every other"
            " case has the expected count on every kernel.",
            "",
            *_table(["Case", "expected", *kernels], differing, numeric_from=1),
        ]
    else:
        lines.append("Every case has the expected count on every kernel.")

    problems = [
        f"- **{k}**, {r['case']}: {r['message']}"
        for k in kernels
        for r in runs[k]
        if r["status"] != "pass" and r["message"]
    ]
    if problems:
        lines += ["", "## Failures", "", *problems]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--kernels", default=",".join(KERNELS))
    parser.add_argument("--case", default="", help="only cases whose name has this")
    parser.add_argument("--repeat", type=int, default=5, help="builds timed per case")
    parser.add_argument("--tolerance", type=float, default=1e-6)
    parser.add_argument("--no-write", action="store_true", help="print only")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--names", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        _worker(args.names.split(","), args.repeat, args.tolerance)
        return

    sys.path.insert(0, str(HERE))
    os.environ.setdefault("SOLIDFUNC_KERNEL", "solidcore")
    from cases import CASES

    names = [case.name for case in CASES if args.case in case.name]
    runs: dict[str, list[dict[str, Any]]] = {}
    for kernel in args.kernels.split(","):
        outcome = _run_kernel(kernel, names, args.repeat, args.tolerance)
        if isinstance(outcome, str):
            print(f"{kernel}: not run ({outcome})", file=sys.stderr)
            continue
        runs[kernel] = outcome

    report = _markdown(runs, args.tolerance)
    print(report)
    if not args.no_write and not args.case:
        (HERE / "results.json").write_text(json.dumps(runs, indent=1) + "\n")
        (HERE / "results.md").write_text(report)
    failed = any(r["status"] != "pass" for rs in runs.values() for r in rs)
    sys.exit(1 if failed or not runs else 0)


if __name__ == "__main__":
    main()
