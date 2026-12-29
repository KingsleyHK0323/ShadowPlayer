"""Validate one explicitly confirmed batch of local video sources.

Open only the named files. The caller owns the single repository transaction
and must bind only these returned sources after that transaction succeeds.
"""

# OpenAI-Codex_VideoBatchBackend

from contextlib import contextmanager, ExitStack, nullcontext
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import unicodedata

from shadowplayer_worker.workspace.learning_workspace import _reject_sensitive_relative
from shadowplayer_worker.workspace.studio_repository import _components
from shadowplayer_worker.workspace.video_registry import VideoUseLeases, _digest
from shadowplayer_worker.workspace.video_storage import FileEvidence, _identity
from shadowplayer_worker.workspace.video_storage_io import (
    StorageError, _linux_dir, _open_verified, _same_stat,
)

_SUFFIXES = frozenset((".mp4", ".mkv", ".mov", ".avi", ".webm"))
_SHA = re.compile(r"[0-9a-f]{64}", re.ASCII)
_WINDOWS_DRIVE = re.compile(r"[A-Za-z]:[/\\]", re.ASCII)
_INTERNAL = (".shadowplayer-", ".pending-", ".stage-", ".restore-")


def _require(condition):
    if not condition:
        raise ValueError("invalid_batch")


def _path(value, *, video):
    # Validate the spelling before pathlib can collapse dot components.
    _require(type(value) is str and 0 < len(value) <= 4096)
    _require(len(value.encode("utf-8", "strict")) <= 4096
             and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value)
             and not any(c in value for c in '*?[]"') and "://" not in value)
    if os.name == "nt":
        _require(_WINDOWS_DRIVE.match(value) is not None)
        parts = re.split(r"[/\\]", value[3:])
        _require(all(p and p not in (".", "..") and ":" not in p
                     and not p.endswith((" ", ".")) and not PureWindowsPath(p).is_reserved()
                     and not any(c in p for c in '<>|') for p in parts))
    elif sys.platform.startswith("linux"):
        _require(value.startswith("/") and not value.startswith("//") and ":" not in value)
        parts = value[1:].split("/")
        _require(all(p and p not in (".", "..") for p in parts))
    else:
        raise ValueError("invalid_batch")
    path = Path(value)
    _require(path.is_absolute() and (not video or path.suffix.casefold() in _SUFFIXES)
             and not any(p.casefold().startswith(_INTERNAL) for p in parts))
    _reject_sensitive_relative(Path(*parts))
    return path


def _key(path):
    return str(path).casefold() if os.name == "nt" else str(path)


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_nlink,
            info.st_mtime_ns, info.st_ctime_ns)


def _evidence(path, digest):
    _components(path)
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
             and not getattr(info, "st_file_attributes", 0) & 0x400)
    file = FileEvidence(str(path), info.st_dev, info.st_ino, info.st_size, digest,
                        info.st_nlink, True, False, "windows" if os.name == "nt" else "posix")
    _identity(file)
    return file, _stamp(info)


@contextmanager
def _windows_lease(file):
    # Match VideoUseLeases' named semaphore so other studio operations
    # recognise the same exclusive use. The verified file handle denies writes.
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create, wait = kernel.CreateSemaphoreW, kernel.WaitForSingleObject
    release, close = kernel.ReleaseSemaphore, kernel.CloseHandle
    create.argtypes = [ctypes.c_void_p, wintypes.LONG, wintypes.LONG, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    wait.restype = wintypes.DWORD
    release.argtypes = [wintypes.HANDLE, wintypes.LONG, ctypes.c_void_p]
    release.restype = wintypes.BOOL
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    handle = create(None, 1, 1, "Local\\ShadowPlayer.VideoUse." + _digest(_identity(file)))
    _require(bool(handle))
    acquired = False
    try:
        acquired = wait(handle, 0) == 0
        _require(acquired)
        yield
    finally:
        if acquired:
            release(handle, 1, None)
        close(handle)


@contextmanager
def _verified_header(file, stamp):
    # Use the same lock protocol as VideoUseLeases, with one full digest pass.
    # Keep the verified no-follow descriptor until the caller finishes.
    lock = _windows_lease(file) if os.name == "nt" else nullcontext()
    with lock, _open_verified(file) as (fd, parent):
        if parent is not None:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            _require(_same_stat(os.fstat(fd), file) and _stamp(os.fstat(fd)) == stamp)
            _require(_header_ok(os.read(fd, 12)) and _stamp(os.fstat(fd)) == stamp)
            yield fd, parent
        finally:
            if parent is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)


def _header_ok(head):
    return (head[4:8] == b"ftyp" or head[:4] == b"\x1a\x45\xdf\xa3"
            or (head[:4] == b"RIFF" and head[8:12] == b"AVI "))


@contextmanager
def checked_batch(payload, *, start_ms, end_ms, existing, use_leases, single=False):
    """Yield verified FileEvidence in request order while all leases are held.

    Single mode permits one previously bound source with a different interval.
    No old source is opened. Invalid requests raise ValueError with a bounded
    code before yielding. Exceptions from the caller's transaction propagate.
    """
    with ExitStack() as stack:
        try:
            _require(type(start_ms) is int and type(end_ms) is int
                     and 0 <= start_ms < end_ms <= 3_600_000 and end_ms - start_ms <= 120_000)
            _require(type(use_leases) is VideoUseLeases and type(single) is bool)
            _require(type(payload) is dict and set(payload) == {"clips"}
                     and type(payload["clips"]) is list
                     and (len(payload["clips"]) == 1 if single else 2 <= len(payload["clips"]) <= 16))
            _require(type(existing) is list and len(existing) + len(payload["clips"]) <= 256)
            old_paths = {}
            for old in existing:
                _require(type(old) is dict and "path" in old)
                key = _key(_path(old["path"], video=False))
                old_paths.setdefault(key, []).append(old)
            seen_paths = set()
            requests = []
            draft_bytes = len(payload["clips"]) - 1
            for clip in payload["clips"]:
                _require(type(clip) is dict and set(clip) == {"path", "clip_sha256"})
                path = _path(clip["path"], video=True)
                digest = clip["clip_sha256"]
                _require(type(digest) is str and len(digest) == 64 and _SHA.fullmatch(digest))
                draft_bytes += len(clip["path"].encode("utf-8"))
                key = _key(path)
                _require(key not in seen_paths and draft_bytes <= 65_536)
                if key in old_paths:
                    # A single source may have multiple distinct time ranges.
                    # Never accept a changed digest or an existing interval.
                    _require(single)
                    for old in old_paths[key]:
                        _require(old.get("sha256") == digest and type(old.get("start")) is int
                                 and type(old.get("end")) is int
                                 and (old["start"], old["end"]) != (start_ms, end_ms))
                seen_paths.add(key)
                requests.append((path, digest))

            files, identities, opened = [], set(), []
            for path, digest in requests:
                file, stamp = _evidence(path, digest)
                identity = _identity(file)
                _require(identity not in identities)
                identities.add(identity)
                fd, parent = stack.enter_context(_verified_header(file, stamp))
                files.append(file)
                opened.append((file, stamp, fd, parent))
            # A later source must not have displaced an earlier source.
            for file, stamp, fd, parent in opened:
                path = Path(file.path)
                _components(path)
                if parent is not None:
                    with _linux_dir(str(path.parent)) as current:
                        old, new = os.fstat(parent), os.fstat(current)
                        _require((old.st_dev, old.st_ino) == (new.st_dev, new.st_ino))
                _require(_same_stat(os.fstat(fd), file) and _stamp(os.fstat(fd)) == stamp
                         and _same_stat(path.lstat(), file) and _stamp(path.lstat()) == stamp)
        except (OSError, ValueError, TypeError, OverflowError, StorageError):
            raise ValueError("invalid_batch") from None
        yield tuple(files)
