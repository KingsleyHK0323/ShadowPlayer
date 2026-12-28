# Authored by: OpenAI-Codex_LayoutArtifacts
"""Convert hosted synthetic Slint snapshots to lossless RGB PNG files."""

import hashlib
import os
import re
import stat
import struct
import sys
import zlib
from fractions import Fraction
from pathlib import Path


# Bounds include the probe's scale range and two physical snapshot pixels.
MAX_WIDTH = 1258
MAX_HEIGHT = 809
MAX_PPM_BYTES = MAX_WIDTH * MAX_HEIGHT * 3 + 32


class EvidenceError(ValueError):
    """A fixed, path-free evidence contract error."""


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise EvidenceError(reason)


def is_reparse(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) &
                getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def directory_identity(path: Path) -> tuple[int, int]:
    require(path.is_absolute() and ".." not in path.parts, "Invalid directory")
    for part in reversed((path, *path.parents)):
        info = part.lstat()
        require(stat.S_ISDIR(info.st_mode) and not is_reparse(info), "Linked or invalid directory")
    info = path.lstat()
    return info.st_dev, info.st_ino


def file_identity(info: os.stat_result, expected_size: int | None = None, *, windows: bool | None = None) -> tuple[int, ...]:
    require(stat.S_ISREG(info.st_mode) and not is_reparse(info) and info.st_nlink == 1
            and 0 < info.st_size <= MAX_PPM_BYTES + 65536, "Linked or invalid evidence file")
    require(expected_size is None or info.st_size == expected_size, "Invalid evidence file size")
    # OpenAI-Codex_WinProbeClock
    if windows is None:
        windows = os.name == "nt"
    clock = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if windows else info.st_ctime_ns
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, clock


def window_contract(width: int, height: int, wide: int) -> bool:
    """Check whether one permitted scale and physical window can explain the snapshot."""
    if wide not in (0, 1) or not (0 < width <= MAX_WIDTH and 0 < height <= MAX_HEIGHT):
        return False
    scale_low, scale_high = Fraction(49, 50), Fraction(51, 50)
    max_height = 792 if wide else 512
    for physical_width in range(max(1, width - 2), width + 3):
        for physical_height in range(max(1, height - 2), height + 3):
            # The same scale must satisfy both logical dimensions.
            if wide:
                low = max(scale_low, Fraction(physical_width, 1232),
                          Fraction(physical_height, max_height))
                high = min(scale_high, Fraction(physical_width, 900),
                           Fraction(physical_height, 440))
                if low <= high:
                    return True
            else:
                low = max(scale_low, Fraction(physical_height, max_height))
                high = min(scale_high, Fraction(physical_width, 700),
                           Fraction(physical_height, 440))
                # Narrow windows have a strict upper logical width of 900.
                if low <= high and high > Fraction(physical_width, 900):
                    return True
    return False


def read_snapshot(path: Path, wide: int) -> tuple[bytes, int, int, tuple[int, ...], str]:
    identity = file_identity(path.lstat())
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        require(file_identity(opened) == identity, "Evidence file changed")
        data = stream.read(MAX_PPM_BYTES + 1)
        finished = os.fstat(stream.fileno())
        require(file_identity(finished) == identity and
                finished.st_ctime_ns == opened.st_ctime_ns, "Evidence file changed")
    require(file_identity(path.lstat()) == identity and len(data) == identity[2]
            and len(data) <= MAX_PPM_BYTES, "Evidence file changed")
    parts = data.split(b"\n", 3)
    require(len(parts) == 4 and parts[0] == b"P6" and parts[2] == b"255", "Invalid PPM header")
    dimensions = re.fullmatch(rb"([1-9][0-9]{0,3}) ([1-9][0-9]{0,3})", parts[1])
    require(dimensions is not None, "Invalid PPM dimensions")
    width, height = map(int, dimensions.groups())
    require(window_contract(width, height, wide) and len(parts[3]) == width * height * 3,
            "Invalid PPM dimensions or RGB length")
    return parts[3], width, height, identity, hashlib.sha256(data).hexdigest()

def png_chunk(kind: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))


def encode_png(rgb: bytes, width: int, height: int) -> bytes:
    stride = width * 3
    require(len(rgb) == stride * height, "Invalid RGB length")
    scanlines = b"".join(b"\0" + rgb[start:start + stride]
                         for start in range(0, len(rgb), stride))
    compressed = zlib.compress(scanlines)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header) +
            png_chunk(b"IDAT", compressed) + png_chunk(b"IEND", b""))


def main() -> None:
    require(not sys.argv[1:] and sys.platform in ("win32", "linux"), "Invalid invocation")
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("RUNNER_ARCH") == "X64" and
            os.environ.get("GITHUB_JOB") == "native" and
            os.environ.get("GITHUB_REPOSITORY") == "KingsleyHK0323/ShadowPlayer" and
            os.environ.get("GITHUB_REF") == "refs/heads/Source_Code" and
            os.environ.get("SHADOWPLAYER_LAYOUT_EVIDENCE") == "1", "Untrusted evidence context")
    temp = Path(os.environ.get("RUNNER_TEMP", ""))
    directory_identity(temp)
    raw = temp / "shadowplayer-layout-raw"
    raw_identity = directory_identity(raw)
    if os.name == "posix":
        require(raw.lstat().st_mode & 0o077 == 0, "Evidence directory is not private")
    names = {f"{language}-{view}-{wide}.ppm": wide
             for language in (0, 2) for view in range(10) for wide in (0, 1)}
    require({path.name for path in raw.iterdir()} == set(names), "Unexpected PPM inventory")
    snapshots = {name: read_snapshot(raw / name, wide) for name, wide in names.items()}
    require(directory_identity(raw) == raw_identity and
            {path.name for path in raw.iterdir()} == set(names), "Evidence directory changed")
    for name, snapshot in snapshots.items():
        require(file_identity((raw / name).lstat()) == snapshot[3], "Evidence file changed")

    output = temp / "shadowplayer-layout-png"
    output.mkdir(mode=0o700)
    output_identity = directory_identity(output)
    for name, wide in names.items():
        require(directory_identity(output) == output_identity, "Output directory changed")
        rgb, width, height, identity, digest = snapshots[name]
        current = read_snapshot(raw / name, wide)
        require(current[3:] == (identity, digest), "Evidence file changed")
        png = encode_png(rgb, width, height)
        destination = output / (name[:-4] + ".png")
        with destination.open("xb") as stream:
            stream.write(png)
        file_identity(destination.lstat(), len(png))
        print(f"LAYOUT_EVIDENCE_FILE name={name} ppm_sha256={digest} "
              f"png_sha256={hashlib.sha256(png).hexdigest()}")
    require(directory_identity(output) == output_identity and
            {path.name for path in output.iterdir()} == {name[:-4] + ".png" for name in names},
            "Unexpected PNG inventory")
    print("LAYOUT_EVIDENCE_OK synthetic_png=40")


if __name__ == "__main__":
    try:
        main()
    except (EvidenceError, OSError, ValueError, OverflowError) as error:
        reason = str(error) if isinstance(error, EvidenceError) else type(error).__name__
        print(f"Layout evidence rejected ({reason}).", file=sys.stderr)
        sys.exit(1)
