# OpenAI-Codex_SourceCode01_native111_windows_pack
"""Validate a hosted Windows payload and write its external exact-file manifest."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import zipfile

import stage_bundle


SCHEMA = "shadowplayer-windows-payload/1"
VERSION = "1.1.1"  # OpenAI-Codex_SourceCode02
MAX_FILES = 100_000
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
VIDEO_SOURCE_SHA256 = "4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a"
MANIFEST_KEYS = {"schema", "version", "architecture", "files"}
FILE_KEYS = {"path", "size", "sha256"}


class BundleValidationError(ValueError):
    """A fixed validation failure suitable for a hosted build log."""


def _is_reparse(path: Path, *, info=None) -> bool:
    try:
        info = path.lstat() if info is None else info
    except OSError:
        return True
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _reject_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BundleValidationError("The manifest contains duplicate JSON keys.")
        result[key] = value
    return result


def _parse_manifest(raw: bytes) -> dict:
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_MANIFEST_BYTES:
        raise BundleValidationError("The manifest size is invalid.")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise BundleValidationError("The manifest must not contain a UTF-8 byte-order mark.")
    try:
        value = json.loads(raw.decode("utf-8", errors="strict"),
                           object_pairs_hook=_reject_duplicate_pairs)
    except BundleValidationError:
        raise
    except (UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        raise BundleValidationError("The manifest is not valid UTF-8 JSON.") from None
    if not isinstance(value, dict) or set(value) != MANIFEST_KEYS:
        raise BundleValidationError("The manifest schema is invalid.")
    if (value["schema"] != SCHEMA or value["version"] != VERSION
            or value["architecture"] != "x64"):
        raise BundleValidationError("The manifest version or architecture is invalid.")
    entries = value["files"]
    if not isinstance(entries, list) or not entries or len(entries) > MAX_FILES:
        raise BundleValidationError("The manifest file list is invalid.")
    previous = None
    exact_paths = set()
    folded_paths = set()
    for item in entries:
        if not isinstance(item, dict) or set(item) != FILE_KEYS:
            raise BundleValidationError("A manifest file record is invalid.")
        path = item["path"]
        size = item["size"]
        digest = item["sha256"]
        if not isinstance(path, str) or not path or "\\" in path or ":" in path:
            raise BundleValidationError("A manifest path is invalid.")
        pure = PurePosixPath(path)
        if (pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts)
                or any(part.casefold() == ".git" for part in pure.parts)
                or pure.as_posix() != path):
            raise BundleValidationError("A manifest path is not a normalized relative path.")
        if type(size) is not int or size <= 0:
            raise BundleValidationError("A manifest file size is invalid.")
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise BundleValidationError("A manifest SHA-256 value is invalid.")
        folded = path.casefold()
        if path in exact_paths or folded in folded_paths:
            raise BundleValidationError("The manifest contains duplicate file paths.")
        exact_paths.add(path)
        folded_paths.add(folded)
        if previous is not None and path <= previous:
            raise BundleValidationError("Manifest paths are not in fixed sorted order.")
        previous = path
    return value


def _validate_path_prefixes(paths: list[str]) -> None:
    prefix_spellings = {}
    for path in paths:
        parts = PurePosixPath(path).parts
        for length in range(1, len(parts) + 1):
            prefix = "/".join(parts[:length])
            folded = prefix.casefold()
            previous = prefix_spellings.get(folded)
            if previous is not None and previous != prefix:
                raise BundleValidationError("Payload paths collide on Windows.")
            prefix_spellings[folded] = prefix


def _walk_payload(root: Path):
    results = []
    total = 0

    def visit(directory: Path, prefix: PurePosixPath):
        nonlocal total
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError:
            raise BundleValidationError("The payload could not be read completely.") from None
        for entry in entries:
            name = entry.name
            if name in (".", "..") or "/" in name or "\\" in name or ":" in name:
                raise BundleValidationError("The payload contains an invalid path.")
            try:
                # OpenAI-Codex_WinTreeStat: DirEntry.stat may omit Windows link counts.
                info = os.stat(entry.path, follow_symlinks=False)
            except OSError:
                raise BundleValidationError("The payload changed during validation.") from None
            path = Path(entry.path)
            relative = prefix / name
            if _is_reparse(path, info=info):
                raise BundleValidationError("The payload contains a link or reparse point.")
            if entry.is_dir(follow_symlinks=False) and stat.S_ISDIR(info.st_mode):
                visit(path, relative)
            elif entry.is_file(follow_symlinks=False) and stat.S_ISREG(info.st_mode):
                if type(info.st_size) is not int or info.st_size <= 0:
                    raise BundleValidationError("The payload contains a zero-length or invalid-sized file.")
                links = getattr(info, "st_nlink", None)
                if type(links) is not int or links != 1:
                    raise BundleValidationError("The payload contains a linked file.")
                total += info.st_size
                if total > MAX_TOTAL_BYTES or len(results) >= MAX_FILES:
                    raise BundleValidationError("The payload exceeds its file or size limit.")
                rel = relative.as_posix()
                results.append((rel, path, info.st_size))
            else:
                raise BundleValidationError("The payload contains an unsupported file type.")

    visit(root, PurePosixPath())
    results.sort(key=lambda item: item[0])
    paths = [item[0] for item in results]
    _validate_path_prefixes(paths)
    return results


def _file_sha256(path: Path, expected_size: int) -> str:
    digest = hashlib.sha256()
    read = 0
    try:
        before = path.stat()
        if before.st_size != expected_size:
            raise BundleValidationError("A payload file changed during validation.")
        with path.open("rb") as stream:
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                read += len(block)
                digest.update(block)
        current = path.stat()
    except OSError:
        raise BundleValidationError("A payload file could not be hashed.") from None
    if (read != expected_size or current.st_size != expected_size
            or current.st_mtime_ns != before.st_mtime_ns
            or current.st_ctime_ns != before.st_ctime_ns
            or getattr(current, "st_ino", None) != getattr(before, "st_ino", None)):
        raise BundleValidationError("A payload file changed during validation.")
    return digest.hexdigest()


def _archive_has_bounded_file(archive_path: Path, member_name: str) -> bool:
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = [item for item in archive.infolist() if item.filename == member_name]
            if len(members) != 1:
                return False
            member = members[0]
            if member.is_dir() or not 0 < member.file_size <= 2 * 1024 * 1024:
                return False
            with archive.open(member) as stream:
                content = stream.read(2 * 1024 * 1024 + 1)
                return len(content) == member.file_size and stream.read(1) == b""
    except (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile):
        return False


def _validate_runtime_shape(root: Path, files: list[tuple[str, Path, int]], expected_commit: str):
    top = {item.name for item in root.iterdir()}
    required = {"ShadowPlayer.exe", "ShadowPlayerEngine.exe", "ShadowPlayerPractice.exe",
                "_internal", "LICENSE", "ThirdPartyNotices", "VideoTools"}
    if top != required:
        raise BundleValidationError("The payload root does not match the one-folder layout.")
    file_names = {PurePosixPath(relative).as_posix() for relative, _path, _size in files}
    required_files = {
        "ShadowPlayer.exe",
        "ShadowPlayerEngine.exe",
        "ShadowPlayerPractice.exe",
        "LICENSE",
        "ThirdPartyNotices/README.txt",
        "ThirdPartyNotices/shadowplayer-native-notices.txt",
        "VideoTools/ffmpeg.exe", "VideoTools/ffprobe.exe", "VideoTools/build-info.json",
        "_internal/shadowplayer_worker/assets/shadowplayer-app-icon.ico",
        "_internal/shadowplayer_worker/assets/shadowplayer-app-icon.png",
        "_internal/shadowplayer_worker/assets/build-commit.txt",
    }
    if not required_files.issubset(file_names):
        raise BundleValidationError("Required runtime or license files are missing.")
    try:
        for executable in ("ShadowPlayer.exe", "ShadowPlayerEngine.exe", "ShadowPlayerPractice.exe"):
            stage_bundle.validate_native_desktop(root / executable)
        stage_bundle.validate_native_notices(root / "ThirdPartyNotices" / stage_bundle.NATIVE_NOTICE_NAME)
    except stage_bundle.BundleStageError as error:
        raise BundleValidationError(str(error)) from None
    try:
        video_digests = stage_bundle.video_tools.verify_video_tools(root, platform="win32")
    except (stage_bundle.video_tools.VideoToolsError, OSError):
        raise BundleValidationError("The required video tools are invalid.") from None
    notice_names = {PurePosixPath(name).name.casefold() for name in file_names
                    if name.startswith("ThirdPartyNotices/")}
    if any(not any(token in name for name in notice_names)
           for token in ("python-license", "tcl-9.0.5-license.terms",
                         "tk-9.0.5-license.terms", "pillow-notice", "pyinstaller-notice")):
        raise BundleValidationError("A required third-party license notice is missing.")
    internal_entries = [entry for entry in files if entry[0].startswith("_internal/")]
    internal_files = [PurePosixPath(name) for name, _path, _size in internal_entries]
    if not any(path.name.casefold() == "python314.dll" for path in internal_files):
        raise BundleValidationError("The Python 3.14 runtime DLL is missing.")
    if not any(path.name.casefold() == "_tkinter.pyd" for path in internal_files):
        raise BundleValidationError("The Tk runtime extension is missing.")
    for library_name, member_name, label in (
        ("tcl90.dll", "tcl_library/init.tcl", "Tcl"),
        ("tcl9tk90.dll", "tk_library/tk.tcl", "Tk"),
    ):
        matches = [path for _relative, path, _size in internal_entries
                   if path.name.casefold() == library_name]
        if (len(matches) != 1 or not _archive_has_bounded_file(matches[0], member_name)):
            raise BundleValidationError(f"The {label} 9.0 zipfs runtime is incomplete.")
    if not any(path.name.casefold().startswith("_imaging") and path.suffix.casefold() == ".pyd"
               for path in internal_files):
        raise BundleValidationError("The Pillow image extension is missing.")
    commit_entry = next((entry for entry in files
                         if entry[0] == "_internal/shadowplayer_worker/assets/build-commit.txt"), None)
    if commit_entry is None:
        raise BundleValidationError("The public build identity is missing.")
    try:
        commit = commit_entry[1].read_bytes()
    except OSError:
        raise BundleValidationError("The public build identity could not be read.") from None
    if commit != expected_commit.encode("ascii") + b"\n":
        raise BundleValidationError("The payload identity does not match this GitHub revision.")
    return video_digests


def _manifest_path_is_external(payload_root: Path, manifest_path: Path) -> Path:
    if not manifest_path.is_absolute() or manifest_path.exists() or manifest_path.is_symlink():
        raise BundleValidationError("The external manifest path must be a new absolute file.")
    parent = manifest_path.parent
    if not parent.is_dir():
        raise BundleValidationError("The external manifest directory is unavailable.")
    current = parent
    while True:
        if _is_reparse(current):
            raise BundleValidationError("The external manifest directory contains a link.")
        if current.parent == current:
            break
        current = current.parent
    resolved_parent = parent.resolve(strict=True)
    try:
        resolved_parent.relative_to(payload_root)
    except ValueError:
        return resolved_parent / manifest_path.name
    raise BundleValidationError("The manifest must remain outside the payload.")


def create_payload_manifest(payload_root: Path, manifest_path: Path, expected_commit: str) -> str:
    if not isinstance(expected_commit, str) or re.fullmatch(r"[0-9a-f]{40}", expected_commit) is None:
        raise BundleValidationError("The expected GitHub revision is invalid.")
    payload_root = Path(payload_root)
    if _is_reparse(payload_root) or not payload_root.is_dir():
        raise BundleValidationError("The payload root is unavailable.")
    root = payload_root.resolve(strict=True)
    external_manifest = _manifest_path_is_external(root, Path(manifest_path))
    files = _walk_payload(root)
    if not files or len(files) > MAX_FILES:
        raise BundleValidationError("The payload file list is invalid.")
    video_digests = _validate_runtime_shape(root, files, expected_commit)
    entries = [
        {"path": relative, "size": size, "sha256": _file_sha256(path, size)}
        for relative, path, size in files
    ]
    by_path = {entry["path"]: entry["sha256"] for entry in entries}
    if any(by_path.get(f"VideoTools/{name}.exe") != video_digests.get(name)
           or not video_digests.get(name) for name in ("ffmpeg", "ffprobe")):
        raise BundleValidationError("The video tools changed after verification.")
    if by_path.get("VideoTools/source/ffmpeg-8.0.4.tar.xz") != VIDEO_SOURCE_SHA256:
        raise BundleValidationError("The FFmpeg source archive does not match its pin.")
    manifest = {
        "schema": SCHEMA,
        "version": VERSION,
        "architecture": "x64",
        "files": entries,
    }
    raw = (json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(raw) > MAX_MANIFEST_BYTES:
        raise BundleValidationError("The payload manifest exceeds its size limit.")
    try:
        with external_manifest.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        readback = external_manifest.read_bytes()
    except FileExistsError:
        raise BundleValidationError("The external manifest already exists.") from None
    except OSError:
        raise BundleValidationError("The external manifest could not be written and read back.") from None
    if readback != raw or _parse_manifest(readback) != manifest:
        raise BundleValidationError("The external manifest readback did not match.")
    return hashlib.sha256(readback).hexdigest()


def _arguments(argv):
    values = list(argv)
    if len(values) != 4 or values[0] != "--payload-root" or values[2] != "--manifest":
        return None
    return values[1], values[3]


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    parsed = _arguments(arguments)
    if parsed is None or sys.platform != "win32" or sys.version_info[:2] != (3, 14) \
            or struct.calcsize("P") != 8:
        sys.stderr.write("Usage or hosted Python runtime is invalid.\n")
        return 2
    expected_commit = os.environ.get("GITHUB_SHA")
    if not expected_commit:
        sys.stderr.write("The hosted GitHub revision is unavailable.\n")
        return 2
    try:
        digest = create_payload_manifest(Path(parsed[0]), Path(parsed[1]), expected_commit)
    except BundleValidationError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    sys.stdout.write(digest + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_snapshot111_identity
# OpenAI-Codex_SourceCode02_VideoPackWindows
