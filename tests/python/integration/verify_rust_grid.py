"""Hosted parity checks for the source-tree native frame grid. OpenAI-Codex_SourceCode04."""

from __future__ import annotations

from pathlib import Path
import random
import sys
from unittest.mock import patch

from PIL import Image

from shadowplayer_worker.perception import frame_grid_native
from shadowplayer_worker.perception.scope_reading import summarize_frame_changes


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_native_abi():
    root = Path(__file__).resolve().parents[3] / "src"
    if sys.platform == "win32":
        library_name = "shadowplayer_frame_grid.dll"
    elif sys.platform.startswith("linux"):
        library_name = "libshadowplayer_frame_grid.so"
    else:
        raise AssertionError("Unsupported hosted platform")
    path, source_root, frozen = frame_grid_native._native_path()
    require(frozen is False and source_root == root
            and path == root / "rust/frame_grid/target/release" / library_name,
            "Native source path mismatch")
    # The production loader must be the first code to bind the library.
    require(frame_grid_native.native_available() is True, "Native library unavailable")
    binding = frame_grid_native._native_library()
    require(binding is not None, "Native binding unavailable")
    library, _ = binding
    require(library.sp_grid_abi_v1() == 1, "Native ABI mismatch")
    require(frame_grid_native.native_self_check() is True, "Native self-check failed")


def reference_grid(delta, visible, width, height, rows, columns, threshold):
    """Independent scalar oracle using half-open cell bounds and visible bytes."""
    cells = []
    for row in range(rows):
        for column in range(columns):
            count = changed = intensity = 0
            for y in range(row * height // rows, (row + 1) * height // rows):
                for x in range(column * width // columns, (column + 1) * width // columns):
                    index = y * width + x
                    if visible[index] == 255:
                        value = delta[index]
                        count += 1
                        changed += value > threshold
                        intensity += value
            cells.append((count, changed, intensity))
    return tuple(cells)


def check_scalar_grid():
    width, height, rows, columns = 7, 5, 3, 4
    delta = bytes((index * 37 + 12) % 256 for index in range(width * height))
    visible = bytes(0 if index % 5 == 0 else 255 for index in range(width * height))
    for threshold in (0, 12, 127, 254):
        expected = reference_grid(delta, visible, width, height, rows, columns, threshold)
        actual = frame_grid_native.grid_counts(
            delta, visible, width, height, rows, columns, threshold,
        )
        require(actual is not None and actual == expected, "Scalar grid mismatch")


def check_pair(previous, current, *, rows, columns, threshold, masks=()):
    native_calls = 0
    original = frame_grid_native.grid_counts

    def checked_grid(*args, **kwargs):
        nonlocal native_calls
        result = original(*args, **kwargs)
        require(result is not None, "Native grid fell back")
        native_calls += 1
        return result

    options = dict(grid_rows=rows, grid_columns=columns, threshold=threshold, masks=masks)
    with patch.object(frame_grid_native, "grid_counts", side_effect=checked_grid):
        actual = summarize_frame_changes(previous, current, **options)
    require(native_calls == 1, "Native grid call count mismatch")
    with patch.object(frame_grid_native, "grid_counts", return_value=None) as fallback:
        expected = summarize_frame_changes(previous, current, **options)
    require(fallback.call_count == 1, "Pillow fallback call count mismatch")
    require(actual == expected, "Frame summary mismatch")
    return actual, native_calls


def check_early_returns():
    with Image.new("RGB", (3, 2)) as frame, Image.new("RGB", (2, 2)) as other:
        with patch.object(frame_grid_native, "grid_counts", side_effect=AssertionError):
            first = summarize_frame_changes(None, frame)
            require(first.baseline_available is False, "First frame mismatch")
            for previous, masks in ((frame, ((0, 0, 3, 2),)), (other, ())):
                try:
                    summarize_frame_changes(previous, frame, masks=masks)
                except ValueError:
                    continue
                raise AssertionError("Invalid comparison accepted")


def main():
    check_native_abi()
    check_scalar_grid()
    check_early_returns()
    cases = native_calls = 0
    rng = random.Random(42017)

    def compare(previous, current, **options):
        nonlocal cases, native_calls
        result, calls = check_pair(previous, current, **options)
        cases += 1
        native_calls += calls
        return result

    # Non-divisible cells, alpha, overlapping masks and threshold extremes.
    size = (37, 23)
    with Image.frombytes("RGBA", size, rng.randbytes(37 * 23 * 4)) as before:
        with Image.frombytes("RGBA", size, rng.randbytes(37 * 23 * 4)) as after:
            masks = ((0, 0, 12, 9), (7, 4, 18, 12), (30, 16, 37, 23))
            for rows, columns, threshold, selected_masks in (
                (1, 1, 0, ()),
                (3, 7, 12, masks),
                (8, 5, 127, ()),
                (23, 37, 254, masks),
            ):
                compare(before, after, rows=rows, columns=columns,
                        threshold=threshold, masks=selected_masks)

    # Equality at the threshold and intensity from all visible pixels.
    with Image.new("RGB", (4, 1)) as before, Image.new("RGB", (4, 1)) as after:
        after.putdata(((0, 0, 0), (12, 0, 0), (13, 0, 0), (255, 0, 0)))
        summary = compare(before, after, rows=1, columns=1, threshold=12)
        require(summary.changed_pixels == 2, "Threshold calibration mismatch")
        require(abs(summary.mean_intensity - 280 / (4 * 255)) <= 1e-15,
                "Intensity calibration mismatch")

    # Changes under masks and fully transparent pixels must remain invisible.
    with Image.new("RGBA", (9, 7), (0, 0, 0, 255)) as before:
        with before.copy() as after:
            after.paste((255, 255, 255, 255), (0, 0, 4, 4))
            before.putpixel((8, 6), (10, 20, 30, 0))
            after.putpixel((8, 6), (240, 230, 220, 0))
            summary = compare(before, after, rows=3, columns=4, threshold=0,
                              masks=((0, 0, 3, 4), (2, 0, 4, 4)))
            require(summary.changed_pixels == 0 and summary.mean_intensity == 0,
                    "Masked or transparent change counted")

    # A bounded 1080p comparison also covers the normal RGB input path.
    with Image.new("RGB", (1920, 1080), (19, 37, 53)) as before:
        with before.copy() as after:
            after.paste((210, 90, 17), (701, 309, 1204, 722))
            compare(before, after, rows=7, columns=11, threshold=32,
                    masks=((800, 400, 1000, 650), (950, 500, 1050, 680)))

    require(cases == native_calls, "Native comparison count mismatch")
    print(f"RUST_GRID_PARITY_OK cases={cases} native={native_calls}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("RUST_GRID_PARITY_FAIL", file=sys.stderr)
        raise SystemExit(1) from None
    try:
        from benchmark_rust_grid import run_benchmark

        run_benchmark()
    except Exception:
        print("RUST_GRID_BENCH_FAIL", file=sys.stderr)
        raise SystemExit(1) from None


# Signature: OpenAI-Codex_SourceCode04
