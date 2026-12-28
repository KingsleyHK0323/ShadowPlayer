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

from shadowplayer_worker.perception import frame_grid_native, scope_reading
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



def stage_sample(before, after, options, backend):
    """Measure contiguous boundaries without retaining frame arguments."""
    require(backend in ("python", "rust"), "Invalid backend")
    original_available = frame_grid_native.native_available
    original_grid = frame_grid_native.grid_counts
    gate_start = gate_end = grid_start = grid_end = None

    def available():
        nonlocal gate_start, gate_end
        require(gate_start is None, "Repeated availability gate")
        gate_start = time.perf_counter_ns()
        result = original_available() if backend == "rust" else False
        gate_end = time.perf_counter_ns()
        require(result is (backend == "rust"), "Unexpected availability result")
        return result

    def grid(*args, **kwargs):
        nonlocal grid_start, grid_end
        require(backend == "rust" and gate_end is not None and grid_start is None,
                "Unexpected native grid call")
        grid_start = time.perf_counter_ns()
        result = original_grid(*args, **kwargs)
        grid_end = time.perf_counter_ns()
        require(result is not None, "Native grid fell back")
        return result

    with patch.object(frame_grid_native, "native_available", new=available), patch.object(
        frame_grid_native, "grid_counts", new=grid
    ):
        start = time.perf_counter_ns()
        summary = summarize(before, after, options)
        end = time.perf_counter_ns()

    require(summary.baseline_available is True and gate_start is not None
            and gate_end is not None, "Missing comparison or availability gate")
    if backend == "rust":
        require(grid_start is not None and grid_end is not None, "Missing native grid call")
        points = (start, gate_start, gate_end, grid_start, grid_end, end)
        prepare, grid_time, finish = grid_start - gate_end, grid_end - grid_start, end - grid_end
    else:
        require(grid_start is None and grid_end is None, "Unexpected native grid call")
        points = (start, gate_start, gate_end, end)
        prepare = grid_time = None
        finish = end - gate_end
    require(all(a <= b for a, b in zip(points, points[1:])), "Non-monotonic stage clock")
    durations = {
        "shared": gate_start - start,
        "gate": gate_end - gate_start,
        "prepare": prepare,
        "grid": grid_time,
        "finish": finish,
    }
    total = end - start
    require(total > 0 and sum(value for value in durations.values() if value is not None) == total,
            "Stage duration mismatch")
    # Shares are calculated for this run before any median is taken.
    shares = {key: None if value is None else value * 100.0 / total
              for key, value in durations.items()}
    durations["total"] = total
    return summary, (durations, shares)


def stage_median(records, index, key, scale):
    values = [record[index][key] for record in records]
    if all(value is None for value in values):
        return "NA"
    require(all(value is not None for value in values), "Inconsistent stage availability")
    return f"{statistics.median(values) / scale:.3f}"


def stage_checked_sample(before, after, options, backend, reference, deadline):
    check_deadline(deadline)
    summary, record = stage_sample(before, after, options, backend)
    check_deadline(deadline)
    require(summary == reference, "Stage result mismatch")
    return record


def stage_diagnostics(deadline):
    # The original uninstrumented timings and process peaks have already finished.
    cases = (("default", 1920, 1080, 8, 8), ("masked", *MEMORY_CASE))
    require(all(case in CASES for case in cases), "Unknown stage profile")
    sample_count = 6
    lines = []
    for profile, width, height, rows, columns in cases:
        check_deadline(deadline)
        before, after = make_frames(width, height)
        try:
            options = None if profile == "default" else options_for(width, height, rows, columns)
            reference = check_backend(before, after, options, "python")
            check_deadline(deadline)
            require(check_backend(before, after, options, "rust") == reference,
                    "Stage reference mismatch")

            for backend in ("python", "rust"):
                stage_checked_sample(before, after, options, backend, reference, deadline)
            records = {"python": [], "rust": []}
            for index in range(sample_count):
                order = ("python", "rust") if index % 2 == 0 else ("rust", "python")
                for backend in order:
                    records[backend].append(stage_checked_sample(
                        before, after, options, backend, reference, deadline
                    ))
            for backend, measurements in records.items():
                fields = [
                    f"RUST_GRID_STAGES profile={profile} backend={backend} n={len(measurements)}",
                    f"width={width} height={height} rows={rows} columns={columns}",
                ]
                for stage in ("shared", "gate", "prepare", "grid", "finish"):
                    fields.append(f"{stage}_p50_ms={stage_median(measurements, 0, stage, 1_000_000)}")
                    fields.append(f"{stage}_share_p50_pct={stage_median(measurements, 1, stage, 1)}")
                fields.append(f"total_p50_ms={stage_median(measurements, 0, 'total', 1_000_000)}")
                lines.append(" ".join(fields))
        finally:
            before.close()
            after.close()
    check_deadline(deadline)
    for line in lines:
        print(line)


def legacy_summary_visible_rgb(image, masks):
    """Reproduce the previous local summary preparation only."""
    source = scope_reading._pixel_only_rgba(image)
    try:
        scope_reading._apply_black_masks(source, masks, image.size)
        return scope_reading._visible_rgb(source)
    finally:
        source.close()


def preprocess_diagnostics(deadline):
    """Compare preparation helpers with the same native library and frames."""
    direct = getattr(scope_reading, "_summary_visible_rgb", None)
    require(callable(direct), "Summary preparation helper unavailable")
    helpers = {"legacy": legacy_summary_visible_rgb, "direct": direct}
    cases = (("default", 1920, 1080, 8, 8), ("masked", *MEMORY_CASE))
    require(all(case in CASES for case in cases), "Unknown preparation profile")
    lines = []
    for profile, width, height, rows, columns in cases:
        check_deadline(deadline)
        before, after = make_frames(width, height)
        try:
            options = None if profile == "default" else options_for(width, height, rows, columns)
            reference = None
            for helper in helpers.values():
                check_deadline(deadline)
                with patch.object(scope_reading, "_summary_visible_rgb", new=helper):
                    result = check_backend(before, after, options, "rust")
                check_deadline(deadline)
                if reference is None:
                    reference = result
                else:
                    require(result == reference, "Preparation warm-up mismatch")
            require(reference is not None and reference.baseline_available is True,
                    "Missing preparation baseline")
            require((reference.grid_rows, reference.grid_columns, reference.threshold)
                    == (rows, columns, 12 if profile == "default" else 32),
                    "Preparation profile parameters mismatch")
            require((reference.masked_pixels == 0) == (profile == "default"),
                    "Preparation profile masking mismatch")
            samples = {name: [] for name in helpers}
            for index in range(SAMPLES):
                order = ("legacy", "direct") if index % 2 == 0 else ("direct", "legacy")
                for name in order:
                    check_deadline(deadline)
                    # Patch setup and result validation are outside the timed call.
                    with patch.object(scope_reading, "_summary_visible_rgb", new=helpers[name]):
                        result, elapsed = measure(before, after, options, "rust")
                    check_deadline(deadline)
                    require(result == reference, "Preparation result mismatch")
                    samples[name].append(elapsed)
            for name, measurements in samples.items():
                require(len(measurements) == SAMPLES, "Preparation sample count mismatch")
                ordered = sorted(measurements)
                p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
                lines.append(
                    f"RUST_GRID_PREPROCESS profile={profile} backend=rust prep={name} "
                    f"n={len(ordered)} width={width} height={height} rows={rows} "
                    f"columns={columns} p50_ms={statistics.median(ordered):.3f} "
                    f"p95_ms={p95:.3f}"
                )
        finally:
            before.close()
            after.close()
    check_deadline(deadline)
    for line in lines:
        print(line)


# Signature: OpenAI-Codex_SourceCode02

def make_rgb_frames(width, height):
    """Build opaque, metadata-free RGB frames outside the timed region."""
    before = Image.new("RGB", (width, height), (23, 41, 67))
    for index in range(1, 9):
        x = width * index // 10
        y = height * index // 11
        before.paste((index * 21, 80, 140),
                     (x, y, min(width, x + width // 9), min(height, y + height // 8)))
    after = before.copy()
    after.paste((199, 46, 83), (width // 5, height // 4, width * 4 // 5, height * 3 // 4))
    after.paste((245, 10, 70), (width // 3, height // 3, width // 2, height // 2))
    return before, after


def rgb_diagnostics(deadline):
    """Compare preparation and backend separately on the same opaque RGB frames."""
    direct = getattr(scope_reading, "_summary_visible_rgb", None)
    composited = getattr(scope_reading, "_summary_composited_rgb", None)
    require(callable(direct) and callable(composited), "RGB preparation helpers unavailable")

    def unexpected_composite(*args, **kwargs):
        raise AssertionError("RGB fast path used composited fallback")

    comparisons = (
        ("prep", (("composited", "rust", composited, False),
                  ("direct", "rust", direct, True))),
        ("backend", (("python", "python", direct, True),
                     ("rust", "rust", direct, True))),
    )
    cases = (("default", 1920, 1080, 8, 8), ("masked", *MEMORY_CASE))
    require(all(case in CASES for case in cases), "Unknown RGB profile")
    lines = []
    for profile, width, height, rows, columns in cases:
        check_deadline(deadline)
        before, after = make_rgb_frames(width, height)
        try:
            require(before.mode == after.mode == "RGB" and not before.info and not after.info,
                    "RGB frames must have no metadata")
            options = None if profile == "default" else options_for(width, height, rows, columns)
            reference = None
            for comparison, arms in comparisons:
                for _, backend, helper, fast in arms:
                    check_deadline(deadline)
                    guard = (patch.object(scope_reading, "_summary_composited_rgb",
                                          new=unexpected_composite) if fast else nullcontext())
                    with patch.object(scope_reading, "_summary_visible_rgb", new=helper), guard:
                        result = check_backend(before, after, options, backend)
                    check_deadline(deadline)
                    if reference is None:
                        reference = result
                    else:
                        require(result == reference, "RGB warm-up result mismatch")
                require(reference is not None and reference.baseline_available is True,
                        "Missing RGB baseline")
                require((reference.grid_rows, reference.grid_columns, reference.threshold)
                        == (rows, columns, 12 if profile == "default" else 32),
                        "RGB profile parameters mismatch")
                require((reference.masked_pixels == 0) == (profile == "default"),
                        "RGB profile masking mismatch")
                samples = {name: [] for name, _, _, _ in arms}
                for index in range(SAMPLES):
                    for name, backend, helper, _ in (arms if index % 2 == 0 else arms[::-1]):
                        check_deadline(deadline)
                        with patch.object(scope_reading, "_summary_visible_rgb", new=helper):
                            result, elapsed = measure(before, after, options, backend)
                        check_deadline(deadline)
                        require(result == reference, "RGB timed result mismatch")
                        require(elapsed > 0, "Invalid RGB duration")
                        samples[name].append(elapsed)
                for name, measurements in samples.items():
                    require(len(measurements) == SAMPLES, "RGB sample count mismatch")
                    ordered = sorted(measurements)
                    p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
                    p50 = statistics.median(ordered)
                    require(p50 > 0 and p95 > 0, "Invalid RGB statistics")
                    lines.append(
                        f"RUST_GRID_RGB profile={profile} comparison={comparison} arm={name} "
                        f"n={len(ordered)} p50_ms={p50:.3f} p95_ms={p95:.3f}"
                    )
        finally:
            before.close()
            after.close()
    check_deadline(deadline)
    for line in lines:
        print(line)


# Signature: OpenAI-Codex_SourceCode02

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


def preview_diagnostics(deadline):
    """Measure only synthetic Pillow copy/thumbnail work and queue ownership."""
    from contextlib import ExitStack, closing
    from queue import Queue
    from threading import Event, Lock
    from shadowplayer_worker.app.scope_preview import (
        _make_preview_thumbnail, publish_preview_entry, publish_preview_failure,
    )

    check_deadline(deadline)
    before, after = make_rgb_frames(1920, 1080)
    after.close()
    try:
        display_size = (960, 540)

        def copy_thumbnail(image, size):
            thumbnail = image.copy()
            try:
                thumbnail.thumbnail(size, Image.Resampling.LANCZOS)
                return thumbnail
            except BaseException:
                thumbnail.close()
                raise

        # OpenAI-Codex_SourceCode04: compare the same source and display bounds.
        for viewport in (display_size, (851, 471)):
            check_deadline(deadline)
            with closing(copy_thumbnail(before, viewport)) as expected:
                with closing(_make_preview_thumbnail(before, viewport)) as actual:
                    require(actual.size == expected.size and actual.mode == expected.mode
                            and actual.tobytes() == expected.tobytes(),
                            "Preview thumbnail pixels differ from the display path")

        arms = {"copy_thumbnail": copy_thumbnail, "make_preview_thumbnail": _make_preview_thumbnail}
        samples = {name: [] for name in arms}
        for index in range(8):
            order = tuple(arms) if index % 2 == 0 else tuple(reversed(arms))
            for name in order:
                check_deadline(deadline)
                start = time.perf_counter_ns()
                thumbnail = arms[name](before, display_size)
                elapsed = time.perf_counter_ns() - start
                try:
                    require(thumbnail.size == display_size and thumbnail.mode == before.mode
                            and elapsed > 0, "Invalid preview thumbnail measurement")
                finally:
                    thumbnail.close()
                samples[name].append(elapsed / 1_000_000)
                check_deadline(deadline)
        ordered = sorted(samples["copy_thumbnail"])
        timing = (
            f"SYNTHETIC_PREVIEW_THUMBNAIL stage=copy_thumbnail width=1920 height=1080 "
            f"display_width=960 display_height=540 n={len(ordered)} "
            f"p50_ms={statistics.median(ordered):.3f} "
            f"p95_ms={ordered[math.ceil(0.95 * len(ordered)) - 1]:.3f}"
        )
        product_ordered = sorted(samples["make_preview_thumbnail"])
        comparison_timing = (
            f"SYNTHETIC_PREVIEW_THUMBNAIL_COMPARE arm=product stage=make_preview_thumbnail "
            f"width=1920 height=1080 display_width=960 display_height=540 n={len(product_ordered)} "
            f"p50_ms={statistics.median(product_ordered):.3f} "
            f"p95_ms={product_ordered[math.ceil(0.95 * len(product_ordered)) - 1]:.3f}"
        )
    finally:
        before.close()

    def require_closed(image):
        try:
            image.getpixel((0, 0))
        except ValueError:
            return
        raise AssertionError("Preview image was not closed")

    # Open only tiny synthetic images; no capture, Tk or platform API is used.
    with ExitStack() as owned:
        results, lock, stop, thumbnails = Queue(maxsize=1), Lock(), Event(), {}

        def entry_for(generation, color):
            image = owned.enter_context(closing(Image.new("RGB", (4, 3), color)))
            thumbnail = owned.enter_context(closing(_make_preview_thumbnail(image, (2, 2))))
            return (generation, image, None, None), (thumbnail, (2, 2))

        first, first_thumb = entry_for(1, "black")
        latest, latest_thumb = entry_for(1, "white")
        stale, stale_thumb = entry_for(0, "red")
        current = lambda: 1
        require(publish_preview_entry(results, lock, first, stop, current,
                                      thumbnails=thumbnails, thumbnail=first_thumb),
                "Initial preview was not published")
        require(publish_preview_entry(results, lock, latest, stop, current,
                                      thumbnails=thumbnails, thumbnail=latest_thumb),
                "Latest preview was not published")
        require_closed(first[1])
        require_closed(first_thumb[0])
        require(not publish_preview_entry(results, lock, stale, stop, current,
                                          thumbnails=thumbnails, thumbnail=stale_thumb),
                "Stale preview was accepted")
        require_closed(stale[1])
        require_closed(stale_thumb[0])
        delivered = results.get_nowait()
        require(delivered is latest and set(thumbnails) == {id(latest[1])},
                "Latest preview or thumbnail ownership changed")
        results.put_nowait(delivered)
        require(not publish_preview_failure(results, lock, 0, stop, "stale", current,
                                            thumbnails=thumbnails) and not stop.is_set(),
                "Stale failure changed the current preview")
        require(publish_preview_failure(results, lock, 1, stop, "synthetic", current,
                                         thumbnails=thumbnails),
                "Current preview failure was not published")
        require(stop.is_set() and not thumbnails and results.get_nowait()
                == (1, None, None, "synthetic"), "Preview failure cleanup mismatch")
        require_closed(latest[1])
        require_closed(latest_thumb[0])
        stopped, stopped_thumb = entry_for(1, "blue")
        require(not publish_preview_entry(results, lock, stopped, stop, current,
                                          thumbnails=thumbnails, thumbnail=stopped_thumb),
                "Stopped preview was accepted")
        require_closed(stopped[1])
        require_closed(stopped_thumb[0])
        require(results.empty() and not thumbnails, "Stopped preview retained data")
    check_deadline(deadline)
    print(timing)
    print(comparison_timing)
    print("SYNTHETIC_PREVIEW_QUEUE_OK overwrites=1 stale_rejected=1 "
          "stale_failure_rejected=1 stopped_rejected=1")


# Signature: OpenAI-Codex_SourceCode04

def monitor_frame_diagnostics(deadline):
    """Measure synthetic Pillow frame preparation, without capture or device access."""
    from contextlib import closing
    from shadowplayer_worker.app.native_monitor import _encode_frame

    # OpenAI-Codex_SourceCode04: These cases cover both modes and mask states.
    cases = (
        (320, 180, "RGB", False, (320, 180)),
        (320, 180, "RGBA", True, (320, 180)),
        (960, 540, "RGB", True, (960, 540)),
        (960, 540, "RGBA", False, (960, 540)),
        (1920, 1080, "RGB", False, (960, 540)),
        (1920, 1080, "RGBA", True, (960, 540)),
    )
    # Check the additional budget between calls, within the existing global budget.
    local_deadline = min(deadline, time.monotonic() + 8.0)
    warmups, samples = 3, 11
    lines = []
    for width, height, mode, masked, expected_size in cases:
        check_deadline(local_deadline)
        masks = ((width // 7, height // 5, width // 3, height // 2),
                 (width * 3 // 5, height * 2 // 3, width * 4 // 5, height * 4 // 5)) if masked else ()
        background = (23, 41, 67) if mode == "RGB" else (23, 41, 67, 255)
        color = (191, 83, 29) if mode == "RGB" else (191, 83, 29, 128)
        black = (0, 0, 0) if mode == "RGB" else (0, 0, 0, 255)
        with closing(Image.new(mode, (width, height), background)) as frame:
            frame.paste(color, (width // 4, height // 4, width * 3 // 4, height * 3 // 4))
            for bounds in masks:
                frame.paste(black, bounds)
            original = frame.tobytes()
            reference = None
            timings = []
            for index in range(warmups + samples):
                check_deadline(local_deadline)
                start = time.perf_counter_ns()
                result = _encode_frame(frame, masks, width, height, raw=True)
                elapsed = time.perf_counter_ns() - start
                check_deadline(local_deadline)
                out_width, out_height = expected_size
                require(type(result) is dict and set(result) == {"width", "height", "rgb"}
                        and (result["width"], result["height"]) == expected_size
                        and type(result["rgb"]) is bytes
                        and len(result["rgb"]) == out_width * out_height * 3,
                        "Invalid synthetic monitor frame shape")
                pixels = result["rgb"]
                # Compute outward half-open projection independently of the product helper.
                for left, top, right, bottom in masks:
                    x1, y1 = left * out_width // width, top * out_height // height
                    x2 = (right * out_width + width - 1) // width
                    y2 = (bottom * out_height + height - 1) // height
                    require(0 <= x1 < x2 <= out_width and 0 <= y1 < y2 <= out_height,
                            "Invalid synthetic mask projection")
                    for row in range(y1, y2):
                        offset = (row * out_width + x1) * 3
                        require(not any(pixels[offset:offset + (x2 - x1) * 3]),
                                "Synthetic projected mask is not black")
                if reference is None:
                    reference = pixels
                else:
                    require(pixels == reference, "Synthetic monitor output changed")
                if index >= warmups:
                    require(elapsed > 0, "Invalid synthetic monitor duration")
                    timings.append(elapsed / 1_000_000)
                del result, pixels
            require(frame.tobytes() == original, "Synthetic monitor input changed")
            require(len(timings) == samples, "Synthetic monitor sample count mismatch")
        ordered = sorted(timings)
        lines.append(
            f"SYNTHETIC_MONITOR_FRAME_PREP width={width} height={height} mode={mode} "
            f"masked={int(masked)} out_width={expected_size[0]} out_height={expected_size[1]} "
            f"bytes={len(reference)} warmup={warmups} n={samples} "
            f"p50_ms={statistics.median(ordered):.3f} "
            f"p95_ms={ordered[math.ceil(0.95 * len(ordered)) - 1]:.3f}"
        )
    check_deadline(local_deadline)
    for line in lines:
        print(line)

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
    stage_diagnostics(deadline)
    preprocess_diagnostics(deadline)
    rgb_diagnostics(deadline)
    preview_diagnostics(deadline)
    monitor_frame_diagnostics(deadline)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in ("--memory-python", "--memory-rust"),
                "Invalid diagnostic mode")
        memory_child("python" if sys.argv[1] == "--memory-python" else "rust")
    except Exception:
        print("RUST_GRID_BENCH_FAIL", file=sys.stderr)
        raise SystemExit(1) from None


# Signature: OpenAI-Codex_SourceCode04
