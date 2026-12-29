# OpenAI-Codex_SourceCode01_native111_windows_pack
"""Copy the project and third-party notices into the hosted build payload."""

from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import re
import stat
import struct
import sys


# OpenAI-Codex_VideoPackWindows: use only the repository's shared verifier.
_video_spec = importlib.util.spec_from_file_location(
    "shadowplayer_shared_video_tools", Path(__file__).resolve().parents[2] / "shared" / "video_tools.py",
)
if _video_spec is None or _video_spec.loader is None:
    raise ImportError("The shared video tools verifier is unavailable.")
video_tools = importlib.util.module_from_spec(_video_spec)
_video_spec.loader.exec_module(video_tools)


# OpenAI-Codex_SourceCode02
DIST_NAME = "ShadowPlayer_1.1.1_x64"
NOTICE_STAGE_NAME = "ShadowPlayer_1.1.1_x64_notices"
MAX_COPY_BYTES = 2 * 1024 * 1024
# Only the independently built native notice may exceed the ordinary notice limit.
MAX_NATIVE_NOTICES = 32 * 1024 * 1024
MAX_NATIVE_DESKTOP = 512 * 1024 * 1024
NATIVE_NOTICE_NAME = "shadowplayer-native-notices.txt"
NATIVE_NOTICE_HEADER = "ShadowPlayer native desktop — third-party technical notices\n".encode("utf-8")


class BundleStageError(ValueError):
    """A fixed, non-sensitive staging failure."""


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _copy_exclusive(source: Path, target: Path) -> None:
    if _is_reparse(source) or not source.is_file():
        raise BundleStageError("A required staged file is unavailable.")
    try:
        size = source.stat().st_size
        if not 0 < size <= MAX_COPY_BYTES:
            raise BundleStageError("A required staged file has an invalid size.")
        content = source.read_bytes()
        if len(content) != size:
            raise BundleStageError("A staged file changed while it was copied.")
        with target.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise BundleStageError("The payload already contains a staged file.") from None
    except OSError:
        raise BundleStageError("A required file could not be staged.") from None


def _native_regular(path: Path, limit: int, *, allow_hardlink: bool = False) -> os.stat_result:
    try:
        info = path.lstat()
    except OSError:
        raise BundleStageError("A native build input is unavailable.") from None
    if (_is_reparse(path) or not stat.S_ISREG(info.st_mode)
            or (not allow_hardlink and getattr(info, "st_nlink", 1) > 1)
            or not 0 < info.st_size <= limit):
        raise BundleStageError("A native build input is not a bounded regular file.")
    return info


def _native_input(runner_temp: Path, supplied, relative: str, limit: int, digest) -> Path:
    if (not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None
            or not isinstance(supplied, (str, Path))):
        raise BundleStageError("The native build identity is missing or invalid.")
    path = Path(supplied)
    expected = runner_temp.joinpath(*relative.split("/"))
    if not path.is_absolute() or path != expected or ".." in path.parts:
        raise BundleStageError("The native build input is outside its fixed location.")
    current = runner_temp
    for part in expected.relative_to(runner_temp).parts:
        current = current / part
        if _is_reparse(current):
            raise BundleStageError("The native build input contains a link.")
    # Cargo may hard-link the fixed release binary to its deps artifact.
    # The pinned digest is checked again while making an independent copy.
    cargo_binary = relative.endswith(".exe")
    _native_regular(path, limit, allow_hardlink=cargo_binary)
    if _native_digest(path, limit, allow_hardlink=cargo_binary) != digest:
        raise BundleStageError("The native build input does not match its SHA-256.")
    return path


def _native_digest(path: Path, limit: int, *, allow_hardlink: bool = False) -> str:
    before = _native_regular(path, limit, allow_hardlink=allow_hardlink)
    digest = hashlib.sha256()
    length = 0
    try:
        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                length += len(block)
                if length > before.st_size:
                    raise BundleStageError("A native build input changed during validation.")
                digest.update(block)
        after = _native_regular(path, limit, allow_hardlink=allow_hardlink)
    except OSError:
        raise BundleStageError("A native build input could not be read.") from None
    if (length != before.st_size or after.st_size != before.st_size
            or after.st_mtime_ns != before.st_mtime_ns or after.st_ino != before.st_ino):
        raise BundleStageError("A native build input changed during validation.")
    return digest.hexdigest()


def validate_native_desktop(path: Path, *, allow_hardlink: bool = False) -> None:
    """Require a bounded AMD64 PE32+ executable without loading it."""
    info = _native_regular(path, MAX_NATIVE_DESKTOP, allow_hardlink=allow_hardlink)
    try:
        with path.open("rb") as stream:
            dos = stream.read(64)
            if len(dos) != 64 or dos[:2] != b"MZ":
                raise BundleStageError("The native executable is not a PE file.")
            offset = struct.unpack_from("<I", dos, 60)[0]
            if not 64 <= offset <= min(1024 * 1024, info.st_size - 26):
                raise BundleStageError("The native executable header is invalid.")
            stream.seek(offset)
            header = stream.read(26)
            if len(header) != 26 or header[:4] != b"PE\0\0":
                raise BundleStageError("The native executable header is invalid.")
            machine, sections = struct.unpack_from("<HH", header, 4)
            optional_size, flags, magic = struct.unpack_from("<HHH", header, 20)
            if (machine != 0x8664 or not 1 <= sections <= 96 or optional_size < 112
                    or offset + 24 + optional_size + sections * 40 > info.st_size
                    or not flags & 0x0002 or flags & 0x2000 or magic != 0x20B):
                raise BundleStageError("The native executable must be an AMD64 PE32+ image.")
    except (OSError, struct.error):
        raise BundleStageError("The native executable could not be inspected.") from None


def validate_native_notices(path: Path) -> None:
    """Check the separately bounded UTF-8 notice produced by the locked build."""
    _native_regular(path, MAX_NATIVE_NOTICES)
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="strict")
    except (OSError, UnicodeError):
        raise BundleStageError("The native notices could not be read.") from None
    if (len(raw) > MAX_NATIVE_NOTICES or not raw.startswith(NATIVE_NOTICE_HEADER)
            or not raw.endswith(b"\n") or raw.endswith((b" \n", b"\t\n", b"\n\n"))
            or b"\r" in raw or b"\0" in raw
            or "Selected Slint licensing reference: LicenseRef-Slint-Royalty-free-2.0\n" not in text
            or re.search(r"(?m)^slint [0-9][A-Za-z0-9.+-]*$", text) is None):
        raise BundleStageError("The native notices have an invalid format.")


def _copy_native_verified(source: Path, target: Path, limit: int, expected: str,
                          *, allow_hardlink: bool = False) -> None:
    before = _native_regular(source, limit, allow_hardlink=allow_hardlink)
    digest = hashlib.sha256()
    length = 0
    try:
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            while block := incoming.read(1024 * 1024):
                length += len(block)
                if length > before.st_size:
                    raise BundleStageError("A native build input changed during staging.")
                digest.update(block)
                outgoing.write(block)
            outgoing.flush()
            os.fsync(outgoing.fileno())
    except OSError:
        raise BundleStageError("A native build input could not be staged exclusively.") from None
    after = _native_regular(source, limit, allow_hardlink=allow_hardlink)
    if (length != before.st_size or after.st_size != before.st_size
            or after.st_mtime_ns != before.st_mtime_ns or after.st_ino != before.st_ino
            or digest.hexdigest() != expected or _native_digest(target, limit) != expected):
        raise BundleStageError("The staged native build identity did not match.")


def stage_payload(source_root: Path, runner_temp: Path, *, native_desktop, native_notices,
                  native_desktop_sha256, native_notices_sha256) -> Path:
    source_root = Path(source_root).resolve(strict=True)
    runner_temp = Path(runner_temp)
    if (not runner_temp.is_absolute() or _is_reparse(runner_temp) or not runner_temp.is_dir()
            or runner_temp.resolve(strict=True) != runner_temp):
        raise BundleStageError("The hosted runner temporary directory is unavailable.")
    desktop = _native_input(runner_temp, native_desktop,
        "shadowplayer-package-target/release/shadowplayer-desktop.exe",
        MAX_NATIVE_DESKTOP, native_desktop_sha256)
    native_notice = _native_input(runner_temp, native_notices,
        "shadowplayer-native-notices.txt", MAX_NATIVE_NOTICES, native_notices_sha256)
    validate_native_desktop(desktop, allow_hardlink=True)
    validate_native_notices(native_notice)
    payload = runner_temp / "ShadowPlayerDist" / DIST_NAME
    notices_source = runner_temp / NOTICE_STAGE_NAME / "ThirdPartyNotices"
    license_source = source_root / "LICENSE"
    if (_is_reparse(runner_temp / "ShadowPlayerDist") or _is_reparse(payload) or not payload.is_dir()
            or _is_reparse(notices_source.parent) or _is_reparse(notices_source) or not notices_source.is_dir()):
        raise BundleStageError("The bundle payload or notice staging area is unavailable.")
    if _is_reparse(license_source):
        raise BundleStageError("The project license is unavailable.")
    # The PyInstaller helper is not the product executable.
    validate_native_desktop(payload / "ShadowPlayerEngine.exe")
    if (payload / "ShadowPlayer.exe").exists() or (payload / "ShadowPlayer.exe").is_symlink():
        raise BundleStageError("The native desktop target already exists.")
    notice_target = payload / "ThirdPartyNotices"
    if notice_target.exists() or notice_target.is_symlink():
        raise BundleStageError("The payload already contains third-party notices.")
    # The shared stage requires the fixed hosted handoff and verifies every input.
    try:
        video_tools.stage_video_tools(payload, runner_temp, platform="win32")
    except (video_tools.VideoToolsError, OSError):
        raise BundleStageError("The required video tools could not be staged.") from None
    try:
        notice_target.mkdir()
        for source in sorted(notices_source.iterdir(), key=lambda item: item.name):
            if source.name in (".", "..") or Path(source.name).name != source.name:
                raise BundleStageError("The notice staging area has an invalid file name.")
            _copy_exclusive(source, notice_target / source.name)
        _copy_exclusive(license_source, payload / "LICENSE")
        _copy_native_verified(desktop, payload / "ShadowPlayer.exe", MAX_NATIVE_DESKTOP,
                              native_desktop_sha256, allow_hardlink=True)
        _copy_native_verified(native_notice, notice_target / NATIVE_NOTICE_NAME,
                              MAX_NATIVE_NOTICES, native_notices_sha256)
    except OSError:
        raise BundleStageError("The project license or notices could not be staged.") from None
    return payload


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments:
        return 2
    runner_temp_value = os.environ.get("RUNNER_TEMP")
    if not runner_temp_value:
        return 2
    source_root = Path(__file__).resolve().parents[3]
    try:
        stage_payload(
            source_root, Path(runner_temp_value),
            native_desktop=os.environ.get("SHADOWPLAYER_NATIVE_DESKTOP"),
            native_notices=os.environ.get("SHADOWPLAYER_NATIVE_NOTICES"),
            native_desktop_sha256=os.environ.get("SHADOWPLAYER_NATIVE_DESKTOP_SHA256"),
            native_notices_sha256=os.environ.get("SHADOWPLAYER_NATIVE_NOTICES_SHA256"),
        )
    except BundleStageError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_snapshot111_identity
# OpenAI-Codex_SourceCode02_VideoPackWindows
