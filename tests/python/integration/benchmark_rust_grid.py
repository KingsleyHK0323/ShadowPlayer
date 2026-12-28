"""Bounded hosted frame-grid diagnostics. OpenAI-Codex_SourceCode04."""

from __future__ import annotations

from contextlib import nullcontext
import ctypes
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
from unittest.mock import patch

from PIL import Image

from shadowplayer_worker.perception import frame_grid_native
from shadowplayer_worker.perception.scope_reading import summarize_frame_changes


BUDGET_SECONDS = 90
SAMPLES = 20
CASES = (
    ("masked", 512, 288, 8, 8),
    ("masked", 1920, 1080, 8, 8),
    ("masked", 1920, 1080, 32, 32),
    ("default", 1920, 1080, 8, 8),
)
MEMORY_CASE = (1920, 1080, 32, 32)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("Diagnostic budget reached")


def make_frames(width, height):
    """Build deterministic in-memory RGB and alpha differences outside timing."""
    before = Image.new("RGBA", (width, height), (23, 41, 67, 255))
    for index in range(1, 9):
        x = width * index // 10
        y = height * index // 11
        before.paste((index * 21, 80, 140, 128),
                     (x, y, min(width, x + width // 9), min(height, y + height // 8)))
    after = before.copy()
    after.paste((199, 46, 83, 210),
                (width // 5, height // 4, width * 4 // 5, height * 3 // 4))
    after.paste((245, 10, 70, 0),
                (width // 3, height // 3, width // 2, height // 2))
    return before, after


def options_for(width, height, rows, columns):
    return dict(
        grid_rows=rows, grid_columns=columns, threshold=32,
        masks=((width // 8, height // 8, width // 3, height // 3),
               (width // 4, height // 4, width // 2, height // 2)),
    )


def summarize(before, after, options):
    if options is None:
        return summarize_frame_changes(before, after)
    return summarize_frame_changes(before, after, **options)


def check_backend(before, after, options, backend):
    """Prove the selected path outside the timed region."""
    if backend == "python":
        def unexpected_grid(*args, **kwargs):
            raise AssertionError("Python baseline called the native grid")

        with patch.object(frame_grid_native, "native_available", new=lambda: False), patch.object(
            frame_grid_native, "grid_counts", new=unexpected_grid
        ):
            return summarize(before, after, options)
    require(backend == "rust" and frame_grid_native.native_available() is True,
            "Native library unavailable")
    original = frame_grid_native.grid_counts
    calls = 0

    def checked_grid(*args, **kwargs):
        nonlocal calls
        result = original(*args, **kwargs)
        require(result is not None, "Native grid fell back")
        calls += 1
        return result

    with patch.object(frame_grid_native, "grid_counts", new=checked_grid):
        result = summarize(before, after, options)
    require(calls == 1, "Native grid call count mismatch")
    return result


def measure(before, after, options, backend):
    # Patch only the availability gate for the Python baseline. This keeps
    # native byte conversion outside the fallback path and outside patch setup.
    gate = (patch.object(frame_grid_native, "native_available", new=lambda: False)
            if backend == "python" else nullcontext())
    with gate:
        start = time.perf_counter_ns()
        summary = summarize(before, after, options)
        elapsed = (time.perf_counter_ns() - start) / 1_000_000
    require(summary.baseline_available is True, "Missing comparison baseline")
    if backend == "rust":
        require(frame_grid_native.native_available() is True, "Native library unavailable")
    return summary, elapsed


def timing_case(case, deadline):
    profile, width, height, rows, columns = case
    before, after = make_frames(width, height)
    try:
        options = None if profile == "default" else options_for(width, height, rows, columns)
        check_deadline(deadline)
        python_result = check_backend(before, after, options, "python")
        check_deadline(deadline)
        rust_result = check_backend(before, after, options, "rust")
        require(python_result == rust_result, "Warm-up parity mismatch")
        require((rust_result.grid_rows, rust_result.grid_columns, rust_result.threshold)
                == (rows, columns, 12 if profile == "default" else 32),
                "Profile parameters mismatch")
        require((rust_result.masked_pixels == 0) == (profile == "default"),
                "Profile masking mismatch")
        samples = {"python": [], "rust": []}
        for index in range(SAMPLES):
            order = ("python", "rust") if index % 2 == 0 else ("rust", "python")
            results = {}
            for backend in order:
                check_deadline(deadline)
                results[backend], elapsed = measure(before, after, options, backend)
                samples[backend].append(elapsed)
            require(results["python"] == results["rust"], "Timed parity mismatch")
        check_deadline(deadline)
        return samples
    finally:
        before.close()
        after.close()


def process_peak_bytes():
    if sys.platform.startswith("linux"):
        import resource

        # Linux reports ru_maxrss in KiB.
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    if sys.platform == "win32":
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.argtypes = []
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(
                kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise OSError("Process memory query failed")
        return counters.PeakWorkingSetSize
    raise AssertionError("Unsupported hosted platform")


def memory_child(backend):
    if backend == "rust":
        require(frame_grid_native.native_available() is True, "Native library unavailable")
    width, height, _, _ = MEMORY_CASE
    before, after = make_frames(width, height)
    try:
        check_backend(before, after, options_for(*MEMORY_CASE), backend)
        # This is the entire process peak, including imports and frame creation.
        peak = process_peak_bytes()
        require(peak > 0, "Invalid process peak")
        print(f"RUST_GRID_PEAK bytes={peak}")
    finally:
        before.close()
        after.close()


def child_peak(backend, deadline):
    check_deadline(deadline)
    require(backend in ("python", "rust"), "Invalid backend")
    completed = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), "--memory-" + backend],
        capture_output=True, text=True, check=True,
        timeout=max(0.001, deadline - time.monotonic()),
    )
    match = re.fullmatch(r"RUST_GRID_PEAK bytes=([0-9]+)\s*", completed.stdout)
    require(match is not None and not completed.stderr, "Invalid child result")
    peak = int(match.group(1))
    require(peak > 0, "Invalid child peak")
    return peak


def run_benchmark():
    deadline = time.monotonic() + BUDGET_SECONDS
    require(frame_grid_native.native_available() is True, "Native library unavailable")
    lines = []
    for case in CASES:
        profile, width, height, rows, columns = case
        threshold = 12 if profile == "default" else 32
        for backend, samples in timing_case(case, deadline).items():
            ordered = sorted(samples)
            p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
            lines.append(
                f"RUST_GRID_TIMING width={width} height={height} rows={rows} "
                f"columns={columns} profile={profile} threshold={threshold} "
                f"backend={backend} n={len(samples)} "
                f"p50_ms={statistics.median(ordered):.3f} p95_ms={p95:.3f}"
            )
    python_peak = child_peak("python", deadline)
    rust_peak = child_peak("rust", deadline)
    check_deadline(deadline)
    width, height, rows, columns = MEMORY_CASE
    lines.append(
        f"RUST_GRID_MEMORY width={width} height={height} rows={rows} columns={columns} "
        f"profile=masked threshold=32 scope=process_peak "
        f"python_peak_rss_bytes={python_peak} rust_peak_rss_bytes={rust_peak}"
    )
    for line in lines:
        print(line)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in ("--memory-python", "--memory-rust"),
                "Invalid diagnostic mode")
        memory_child("python" if sys.argv[1] == "--memory-python" else "rust")
    except Exception:
        print("RUST_GRID_BENCH_FAIL", file=sys.stderr)
        raise SystemExit(1) from None


# Signature: OpenAI-Codex_SourceCode04
