"""Fixed-path bridge to the optional frame-grid native library.

OpenAI-Codex_SourceCode02
"""

from __future__ import annotations

import ctypes
from functools import lru_cache
import os
from pathlib import Path
import stat
import sys


class NativeGridError(ValueError):
    """The native grid input, library, or response could not be verified."""


def _native_path() -> tuple[Path, Path, bool]:
    if sys.platform == "win32":
        name = "shadowplayer_frame_grid.dll"
    elif sys.platform.startswith("linux"):
        name = "libshadowplayer_frame_grid.so"
    else:
        raise NativeGridError("Native frame grids are unsupported on this platform.")

    frozen = bool(getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"))
    if frozen:
        bundle = getattr(sys, "_MEIPASS", None)
        if not isinstance(bundle, str) or not Path(bundle).is_absolute():
            raise NativeGridError("The native bundle location is invalid.")
        root = Path(bundle)
        return root / "shadowplayer_native" / name, root, True

    source_file = Path(__file__)
    if not source_file.is_absolute() or len(source_file.parents) < 4:
        raise NativeGridError("The native source location is invalid.")
    root = source_file.parents[3]
    return root / "rust" / "frame_grid" / "target" / "release" / name, root, False


def _checked_file(path: Path, *, missing_below: Path | None = None) -> os.stat_result | None:
    """Reject links and reparse points before using a fixed absolute path."""
    if (not path.is_absolute() or ".." in path.parts
            or (missing_below is not None and missing_below not in path.parents)):
        raise NativeGridError("The native library path is invalid.")
    try:
        for part in (*reversed(path.parents), path):
            try:
                info = part.lstat()
            except FileNotFoundError:
                if missing_below is not None and missing_below in part.parents:
                    return None
                raise
            if stat.S_ISLNK(info.st_mode) or (
                getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            ):
                raise NativeGridError("The native library path is not trusted.")
            if part == path:
                if not stat.S_ISREG(info.st_mode):
                    raise NativeGridError("The native library is not a regular file.")
                return info
            if not stat.S_ISDIR(info.st_mode):
                raise NativeGridError("The native library path is not a directory.")
    except OSError:
        raise NativeGridError("The native library path could not be checked.") from None
    raise NativeGridError("The native library path is invalid.")


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@lru_cache(maxsize=1)
def _load_bound(path: str, identity: tuple[int, ...]):
    """Cache only the library binding, never frame data."""
    try:
        if sys.platform == "win32":
            # Restrict dependency lookup to the DLL directory and System32.
            library = ctypes.CDLL(path, winmode=0x100 | 0x800)
        else:
            library = ctypes.CDLL(path, mode=os.RTLD_LOCAL | os.RTLD_NOW)
        abi = library.sp_grid_abi_v1
        abi.argtypes = []
        abi.restype = ctypes.c_uint32
        if abi() != 1:
            raise NativeGridError("The native grid ABI is incompatible.")
        count = library.sp_grid_count_v1
        count.argtypes = [
            ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t,
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_uint32, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint64), ctypes.c_size_t,
        ]
        count.restype = ctypes.c_int32
        return library, count
    except (OSError, AttributeError, TypeError, ValueError, ctypes.ArgumentError):
        raise NativeGridError("The native grid library could not be bound.") from None


def _native_library():
    path, root, frozen = _native_path()
    info = _checked_file(path, missing_below=None if frozen else root)
    if info is None:
        # A source tree must contain the crate manifest before fallback is allowed.
        _checked_file(root / "rust" / "frame_grid" / "Cargo.toml")
        return None
    identity = _identity(info)
    binding = _load_bound(str(path), identity)
    after = _checked_file(path)
    if after is None or _identity(after) != identity:
        raise NativeGridError("The native grid library changed while loading.")
    return binding


def native_available() -> bool:
    """Check the fixed library and ABI; invalid or frozen-missing libraries fail closed."""
    return _native_library() is not None


def _grid_counts(
    delta: bytes, visible: bytes, width: int, height: int,
    rows: int, cols: int, threshold: int,
) -> tuple[tuple[int, int, int], ...] | None:
    """Count visible deltas per row-major cell, or return None for an unbuilt source tree."""
    numbers = (width, height, rows, cols, threshold)
    if any(type(value) is not int for value in numbers):
        raise NativeGridError("Invalid native grid dimensions.")
    if not (
        1 <= width <= 8192 and 1 <= height <= 8192
        and width * height <= 16_000_000
        and 1 <= rows <= min(height, 64) and 1 <= cols <= min(width, 64)
        and 0 <= threshold <= 254
    ):
        raise NativeGridError("Invalid native grid dimensions.")
    size = width * height
    if type(delta) is not bytes or type(visible) is not bytes:
        raise NativeGridError("Native grid inputs must be bytes.")
    if len(delta) != size or len(visible) != size:
        raise NativeGridError("Invalid native grid input length.")
    # OpenAI-Codex_SourceCode04: A fully visible mask needs no second scan.
    visible_count = visible.count(255)
    if visible_count != size and visible_count + visible.count(0) != size:
        raise NativeGridError("Invalid native grid visibility mask.")

    binding = _native_library()
    if binding is None:
        return None
    _, count = binding
    try:
        # These owners point to the immutable bytes without copying. Keep
        # them alive throughout the synchronous call; never read as C strings.
        delta_owner = ctypes.c_char_p(delta)
        visible_owner = ctypes.c_char_p(visible)
        delta_buffer = ctypes.cast(delta_owner, ctypes.POINTER(ctypes.c_uint8))
        visible_buffer = ctypes.cast(visible_owner, ctypes.POINTER(ctypes.c_uint8))
        output = (ctypes.c_uint64 * (rows * cols * 3))()
        status = count(delta_buffer, size, visible_buffer, size, width, height,
                       rows, cols, threshold, output, len(output))
        if status != 0:
            raise NativeGridError("The native grid rejected the input.")
        result = tuple(
            (int(output[i]), int(output[i + 1]), int(output[i + 2]))
            for i in range(0, len(output), 3)
        )
    except (OSError, TypeError, ValueError, ctypes.ArgumentError):
        raise NativeGridError("The native grid call failed.") from None

    for index, (shown, changed, intensity) in enumerate(result):
        row, col = divmod(index, cols)
        area = ((row + 1) * height // rows - row * height // rows) * (
            (col + 1) * width // cols - col * width // cols
        )
        if not (
            0 <= changed <= shown <= area
            and changed * (threshold + 1) <= intensity
            <= changed * 255 + (shown - changed) * threshold
        ):
            raise NativeGridError("The native grid returned invalid counts.")
    if sum(cell[0] for cell in result) != visible_count:
        raise NativeGridError("The native grid returned invalid visibility.")
    return result


def grid_counts(
    delta: bytes, visible: bytes, width: int, height: int,
    rows: int, cols: int, threshold: int,
) -> tuple[tuple[int, int, int], ...] | None:
    """Count visible deltas without retaining frame data in error tracebacks."""
    try:
        return _grid_counts(delta, visible, width, height, rows, cols, threshold)
    except NativeGridError as error:
        message = str(error)
    del delta, visible
    raise NativeGridError(message) from None


def native_self_check() -> bool:
    """Verify the real ABI with a nonuniform synthetic grid, without fallback."""
    delta = bytes((0, 10, 11, 20, 255, 1, 2, 12, 13, 14, 15, 16, 17, 18, 19))
    visible = bytes((255, 255, 255, 0, 255, 255, 0, 255, 255, 255, 255, 255, 0, 255, 0))
    expected = ((1, 0, 0), (2, 1, 21), (1, 1, 255),
                (2, 1, 16), (2, 2, 28), (3, 3, 45))
    try:
        return grid_counts(delta, visible, 5, 3, 2, 3, 10) == expected
    except NativeGridError:
        return False

# Signature: OpenAI-Codex_SourceCode04
