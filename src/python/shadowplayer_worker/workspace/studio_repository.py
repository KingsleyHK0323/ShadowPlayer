"""Bounded, registered-root repository for independent studio game stores.

The Store56 document API owns document validation and history. This layer
publishes verified snapshots and retains originals as exclusive backups.
"""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_StepsStoreV
# OpenAI-Codex_RestoreAtomicY
# OpenAI-Codex_GamePublishAE

from contextlib import ExitStack, contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading
import uuid

from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive
from .learning_store_v2 import LearningStore, MAX_BYTES, _encode, _load_bytes, _same_json
from .learning_workspace import (
    WorkspaceConflict, WorkspaceError, _reject_internal, _reject_sensitive_relative,
    resolve_in_root,
)
from .learning_workspace_drop import ensure_local_drop_path
from .learning_workspace_store import (
    WorkspaceBusy, _canonical_root, _exclusive_database_write, _registered_roots,
)

_GAME_ID = re.compile(r"[0-9a-f]{32}")
_PENDING_ID = re.compile(r"\.pending-[0-9a-f]{32}")
_NAMESPACE = ".shadowplayer-studio"
_DOMAINS = frozenset(("knowledge", "video"))
_UNSPECIFIED = object()
_SUFFIXES = frozenset((".json", ".jsonl", ".spvideo", ".spknowledge"))
_MAX_GAMES = 256
_WRITER = threading.Lock()
_CREATION = threading.Lock()  # OpenAI-Codex_RestoreTestsZ: prevent same-thread mutex recursion.


def _key(path: Path) -> str:
    return os.path.normcase(str(path))


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink)


def _cross_stamp(info, *, windows=None):
    # Windows path stat reports creation time as ctime; fstat reports change time.
    # Compare birth time across APIs and change time only within the same API.
    if windows is None:
        windows = os.name == "nt"
    if not windows:
        return _stamp(info)
    birth = getattr(info, "st_birthtime_ns", None)
    if type(birth) is not int:
        raise WorkspaceError("A verified file birth time is required")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_nlink, birth)


def _reparse(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _local(path: Path) -> None:
    try:
        ensure_local_drop_path(path, platform="win32" if os.name == "nt" else "linux")
        if sys.platform.startswith("linux"):
            from shadowplayer_worker.privacy.linux_storage import require_local_path
            require_local_path(path)
    except (OSError, TypeError, ValueError):
        raise WorkspaceError("A verified local path is required") from None


def _components(path: Path) -> None:
    # Inspect only the explicitly named path and its ancestors.
    if not path.is_absolute() or ".." in path.parts:
        raise WorkspaceError("An absolute local path is required")
    _local(path)
    for part in reversed(path.parents):
        info = part.lstat()
        if _reparse(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino:
            raise WorkspaceError("Linked or unverified directories are not supported")
    if os.path.lexists(path) and _reparse(path.lstat()):
        raise WorkspaceError("Linked files are not supported")


def _directory_id(path: Path):
    _components(path)
    info = path.lstat()
    if _reparse(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise WorkspaceError("An ordinary directory is required")
    return info.st_dev, info.st_ino


def _read_file(path: Path) -> tuple[bytes, tuple]:
    _components(path)
    before = path.lstat()
    if (_reparse(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or not before.st_ino or not 0 < before.st_size <= MAX_BYTES):
        raise WorkspaceError("An ordinary bounded file is required")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if (_reparse(opened) or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or _cross_stamp(opened) != _cross_stamp(before)):
            raise WorkspaceConflict("The file identity changed")
        chunks = bytearray()
        while len(chunks) <= MAX_BYTES:
            block = os.read(fd, min(1024 * 1024, MAX_BYTES + 1 - len(chunks)))
            if not block:
                break
            chunks.extend(block)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    _components(path)
    path_after = path.lstat()
    if (_reparse(after) or _reparse(path_after)
            or _stamp(opened) != _stamp(after)
            or _stamp(before) != _stamp(path_after)
            or _cross_stamp(after) != _cross_stamp(path_after)
            or len(chunks) != before.st_size):
        raise WorkspaceConflict("The file changed while being read")
    return bytes(chunks), _stamp(before)


def _game_id(value: str) -> str:
    if type(value) is not str or _GAME_ID.fullmatch(value) is None:
        raise WorkspaceError("Invalid game identifier")
    return value


def _domain(value: str) -> str:
    if type(value) is not str or value not in _DOMAINS:
        raise WorkspaceError("Invalid document domain")
    return value


def _name(value: str) -> str:
    if (type(value) is not str or value != value.strip() or not 0 < len(value) <= 200
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise WorkspaceError("Invalid game name")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise WorkspaceError("Invalid game name") from None
    return value


def _metadata(store, game_id: str) -> str:
    if store.game_id != game_id:
        raise WorkspaceError("The game identity does not match")
    first = store.get(1)
    payload = first.get("payload")
    if (first.get("id") != 1 or first.get("kind") != "session"
            or first.get("session_id") is not None or first.get("parent_id") is not None
            or first.get("ordinal") is not None or type(payload) is not dict
            or set(payload) != {"role", "name"} or payload["role"] != "studio-game"):
        raise WorkspaceError("The studio game metadata is not recognized")
    sessions = store.list_items(kind="session")
    if sum(type(item.get("payload")) is dict and item["payload"].get("role") == "studio-game"
           for item in sessions) != 1:
        raise WorkspaceError("The studio game metadata is ambiguous")
    return _name(payload["name"])




def _created_knowledge(game_id: str, value: dict) -> dict:
    """Accept only the exact empty initial knowledge for a new game."""
    from .game_bindings import BindingLibrary, GameBindings
    from .game_knowledge import GameKnowledge

    _game_id(game_id)
    if uuid.UUID(hex=game_id).version != 4:
        raise WorkspaceError("A new game UUID is required")
    expected = {
        "schema": "shadowplayer-knowledge-domain/1", "game_id": game_id,
        "manual": GameKnowledge(game_id).to_dict(),
        "catalogue": GameKnowledge(game_id).to_dict(),
        "bindings": json.loads(BindingLibrary((GameBindings(game_id),)).to_json()),
        "steps": [{"number": 1, "action": "create-game", "section": 0, "subject": game_id}],
    }
    if type(value) is not dict or not _same_json(value, expected):
        raise WorkspaceError("Invalid initial knowledge")
    return expected


def _new_knowledge(game_id: str, value: dict) -> dict:
    # The caller validates knowledge semantics. Check the storage envelope and
    # detach a bounded, type-preserving snapshot before creating any directories.
    _game_id(game_id)
    if uuid.UUID(hex=game_id).version != 4:
        raise WorkspaceError("A new game UUID is required")
    try:
        value = json.loads(_encode(value))
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise WorkspaceError("Invalid knowledge document") from None
    if (type(value) is not dict
            or set(value) != {"schema", "game_id", "manual", "catalogue", "bindings", "steps"}
            or value["schema"] != "shadowplayer-knowledge-domain/1"
            or value["game_id"] != game_id):
        raise WorkspaceError("Invalid knowledge document")
    for key in ("manual", "catalogue"):
        document = value[key]
        if (type(document) is not dict
                or set(document) != {"schema", "game_id", "fields", "records", "steps"}
                or document["schema"] != "shadowplayer-game-knowledge/1"
                or document["game_id"] != game_id
                or any(type(document[field]) is not list for field in ("fields", "records", "steps"))):
            raise WorkspaceError("Invalid knowledge identity or structure")
    bindings = value["bindings"]
    if (type(bindings) is not dict or set(bindings) != {"version", "games"}
            or type(bindings["version"]) is not int or bindings["version"] != 1
            or type(bindings["games"]) is not list or len(bindings["games"]) != 1):
        raise WorkspaceError("Invalid binding structure")
    game = bindings["games"][0]
    if (type(game) is not dict or set(game) != {"game_id", "active_profile_id", "profiles"}
            or game["game_id"] != game_id or type(game["profiles"]) is not list):
        raise WorkspaceError("Invalid binding identity or structure")
    steps = value["steps"]
    if (type(steps) is not list or len(steps) != 1 or type(steps[0]) is not dict
            or not _same_json(steps[0], {"number": 1, "action": "restore", "section": 0, "subject": ""})):
        raise WorkspaceError("A single restore step is required")
    return value

# Recovery receipts cover only the new protocol. Legacy backup names are never
# discovered or adopted. An interrupted publication leaves its receipt and files.
_RECOVERY_NAME = re.compile(r"\.recovery-v1-([0-9a-f]{32})\.spdb")
_V2_NAME = re.compile(r"\.v2-original-([0-9a-f]{32})\.spdb")
_RECEIPT = ".retention-v1.json"
_RECEIPT_FORMAT = "shadowplayer-studio-retention/1"


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _store_version(data):
    if len(data) < 100 or not data.startswith(b"SQLite format 3\0"):
        raise WorkspaceError("Unrecognized studio store")
    version = int.from_bytes(data[60:64], "big")
    if version not in (2, 3):
        raise WorkspaceError("Unsupported studio store version")
    return version


def _receipt_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True) + "\n").encode("ascii")


def _reference(path, data):
    actual, stamp = _read_file(path)
    if actual != data:
        raise WorkspaceConflict("The recovery copy changed")
    return dict(name=path.name, sha256=_digest(data), device=str(stamp[0]), inode=str(stamp[1]))


def _reference_shape(ref, pattern):
    if (type(ref) is not dict or set(ref) != {"name", "sha256", "device", "inode"}
            or type(ref["name"]) is not str or not pattern.fullmatch(ref["name"])
            or type(ref["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", ref["sha256"])
            or type(ref["device"]) is not str or not re.fullmatch(r"0|[1-9][0-9]*", ref["device"])
            or type(ref["inode"]) is not str or not re.fullmatch(r"[1-9][0-9]*", ref["inode"])
            or len(ref["device"]) > 24 or len(ref["inode"]) > 40):
        raise WorkspaceConflict("Unrecognized studio recovery reference")


def _check_reference(directory, ref, pattern, game_id, *, missing=False):
    _reference_shape(ref, pattern)
    path = directory / ref["name"]
    if missing and not os.path.lexists(path):
        return None
    data, stamp = _read_file(path)
    if (str(stamp[0]) != ref["device"] or str(stamp[1]) != ref["inode"]
            or _digest(data) != ref["sha256"]):
        raise WorkspaceConflict("The recovery copy identity changed")
    if pattern is _V2_NAME and _store_version(data) != 2:
        raise WorkspaceConflict("The original version 2 copy changed")
    check = LearningStore.from_bytes(data, game_id)
    try:
        _metadata(check, game_id)
    finally:
        check.close()
    return data, stamp


def _move_noreplace(source, destination, source_id, destination_id):
    # Both directories must still be the directories checked by the caller.
    if (_directory_id(source.parent) != source_id
            or _directory_id(destination.parent) != destination_id
            or os.path.lexists(destination)):
        raise WorkspaceConflict("The recovery staging directory changed")
    if os.name == "nt":
        os.rename(source, destination)
    elif sys.platform.startswith("linux"):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        src_fd = os.open(source.parent, flags)
        try:
            dst_fd = os.open(destination.parent, flags)
            try:
                for fd, expected in ((src_fd, source_id), (dst_fd, destination_id)):
                    info = os.fstat(fd)
                    if (info.st_dev, info.st_ino) != expected:
                        raise WorkspaceConflict("The recovery staging directory changed")
                try:
                    rename = ctypes.CDLL(None, use_errno=True).renameat2
                except AttributeError:
                    raise WorkspaceError("Exclusive recovery staging is unavailable") from None
                rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                                   ctypes.c_char_p, ctypes.c_uint]
                rename.restype = ctypes.c_int
                if rename(src_fd, os.fsencode(source.name), dst_fd,
                          os.fsencode(destination.name), 1) != 0:
                    raise WorkspaceConflict("Exclusive recovery staging failed")
            finally:
                os.close(dst_fd)
        finally:
            os.close(src_fd)
    else:
        raise WorkspaceError("Exclusive recovery staging is unavailable")
    if (_directory_id(source.parent) != source_id
            or _directory_id(destination.parent) != destination_id):
        raise WorkspaceConflict("The recovery staging directory changed")



def _sync_directory(path, identity):
    if _directory_id(path) != identity:
        raise WorkspaceConflict("The studio game directory changed")
    if sys.platform.startswith("linux"):
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != identity:
                raise WorkspaceConflict("The recovery directory changed")
            os.fsync(fd)
        finally:
            os.close(fd)
    # Windows does not expose a portable directory fsync through Python.


def _remove_captured(path, data, stamp):
    if os.name != "nt":
        # The file was moved without replacement into a newly created 0700
        # directory. Do not unlink if its identity or contents changed.
        if _read_file(path) != (data, stamp):
            raise WorkspaceConflict("Recovery staging requires manual review")
        path.unlink()
        return
    # Delete the verified Windows file by handle, without sharing write/delete.
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    set_info = kernel.SetFileInformationByHandle
    set_info.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    set_info.restype = wintypes.BOOL

    class Disposition(ctypes.Structure):
        _fields_ = [("delete_file", ctypes.c_ubyte)]

    handle = create(str(path), 0x80010000, 1, None, 3, 0x00200080, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    try:
        opened = os.fstat(fd)
        if (_reparse(opened) or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or _cross_stamp(opened) != _cross_stamp(path.lstat())
                or (opened.st_dev, opened.st_ino) != stamp[:2]
                or opened.st_size != len(data)):
            raise WorkspaceConflict("Recovery staging requires manual review")
        actual = bytearray()
        while len(actual) <= len(data):
            block = os.read(fd, min(1024 * 1024, len(data) + 1 - len(actual)))
            if not block:
                break
            actual.extend(block)
        if bytes(actual) != data or _stamp(opened) != _stamp(os.fstat(fd)):
            raise WorkspaceConflict("Recovery staging requires manual review")
        disposition = Disposition(1)
        if not set_info(handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        os.close(fd)


def _retire_reference(directory, directory_id, ref, game_id):
    _reference_shape(ref, _RECOVERY_NAME)
    match = _RECOVERY_NAME.fullmatch(ref["name"])
    private = directory / (".retire-v1-" + match.group(1))
    # A leftover staging directory is unresolved evidence, never reclaimed.
    if os.path.lexists(private):
        raise WorkspaceConflict("Recovery staging requires manual review")
    checked = _check_reference(directory, ref, _RECOVERY_NAME, game_id, missing=True)
    if checked is None:
        return
    original, stamp = checked
    private.mkdir(mode=0o700)
    private_id = _directory_id(private)
    if os.name != "nt":
        info = private.lstat()
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise WorkspaceConflict("Private recovery staging is unavailable")
    source = directory / ref["name"]
    captured = private / "copy.spdb"
    if _read_file(source) != (original, stamp):
        raise WorkspaceConflict("The recovery copy changed before staging")
    _move_noreplace(source, captured, directory_id, private_id)
    try:
        data, moved_stamp = _read_file(captured)
        # Rename can change ctime. Identity and exact bytes must survive it.
        if (data != original or moved_stamp[:2] != stamp[:2]
                or _directory_id(private) != private_id):
            raise WorkspaceConflict("The staged recovery copy changed")
    except (OSError, WorkspaceError):
        # Never overwrite a new source or delete an unrecognized capture.
        try:
            _move_noreplace(captured, source, private_id, directory_id)
        except (OSError, WorkspaceError):
            pass
        raise WorkspaceConflict("Recovery staging requires manual review") from None
    if (_directory_id(directory) != directory_id or _directory_id(private) != private_id
            or _read_file(captured) != (data, moved_stamp)):
        raise WorkspaceConflict("Recovery staging requires manual review")
    _remove_captured(captured, data, moved_stamp)
    _sync_directory(private, private_id)
    if _directory_id(private) != private_id:
        raise WorkspaceConflict("Recovery staging requires manual review")
    private.rmdir()
    _sync_directory(directory, directory_id)


def _read_receipt(directory, game_id, original):
    path = directory / _RECEIPT
    if not os.path.lexists(path):
        return None, None
    data, stamp = _read_file(path)
    if len(data) > 4096:
        raise WorkspaceConflict("Unrecognized studio recovery receipt")
    try:
        value = json.loads(data.decode("ascii"))
        if (type(value) is not dict
                or set(value) != {"format", "game_id", "state", "published_sha256",
                                  "current", "retired", "v2"}
                or value["format"] != _RECEIPT_FORMAT or value["game_id"] != game_id
                or value["state"] != "committed"
                or value["published_sha256"] != _digest(original)
                or _receipt_bytes(value) != data):
            raise ValueError
        _reference_shape(value["current"], _RECOVERY_NAME)
        if value["retired"] is not None:
            _reference_shape(value["retired"], _RECOVERY_NAME)
        if value["v2"] is not None:
            _reference_shape(value["v2"], _V2_NAME)
        names = [ref["name"] for ref in (value["current"], value["retired"], value["v2"])
                 if ref is not None]
        if len(set(names)) != len(names):
            raise ValueError
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise WorkspaceConflict("Recovery receipt requires manual review") from None
    _check_reference(directory, value["current"], _RECOVERY_NAME, game_id)
    if value["v2"] is not None:
        _check_reference(directory, value["v2"], _V2_NAME, game_id)
    return value, (data, stamp)


def _write_receipt(directory, directory_id, value, previous):
    path = directory / _RECEIPT
    data = _receipt_bytes(value)
    if _directory_id(directory) != directory_id:
        raise WorkspaceConflict("The studio game directory changed")
    if previous is None:
        write_verified_exclusive(path, data)
    else:
        stage = directory / (".stage-" + uuid.uuid4().hex + ".spdb")
        write_verified_exclusive(stage, data)
        staged, stamp = _read_file(stage)
        if (staged != data or _directory_id(directory) != directory_id
                or _read_file(path) != previous or _read_file(stage) != (staged, stamp)):
            raise WorkspaceConflict("The recovery receipt changed")
        os.replace(stage, path)
    _sync_directory(directory, directory_id)
    actual = _read_file(path)
    if actual[0] != data or _directory_id(directory) != directory_id:
        raise WorkspaceConflict("The recovery receipt could not be verified")
    return actual

def _check_root_ids(roots, identities):
    if [_directory_id(root) for root in roots] != identities:
        raise WorkspaceConflict("A registered root changed")


# OpenAI-Codex_RestoreTestsZ: Lock the existing root itself before namespace creation.
@contextmanager
def _root_lock(root, identity):
    if _directory_id(root) != identity:
        raise WorkspaceConflict("The registered root changed")
    if os.name == "nt":
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.ReleaseMutex.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        key = hashlib.sha256(f"{identity[0]}:{identity[1]}".encode("ascii")).hexdigest()
        handle = kernel.CreateMutexW(None, False, "Global\\ShadowPlayer.StudioRoot." + key)
        if not handle:
            raise WorkspaceError("The studio root lock is unavailable")
        acquired = False
        try:
            result = kernel.WaitForSingleObject(handle, 0)
            if result == 0x102:
                raise WorkspaceConflict("Another studio operation is in progress")
            if result not in (0, 0x80):
                raise WorkspaceError("The studio root lock is unavailable")
            acquired = True
            if _directory_id(root) != identity:
                raise WorkspaceConflict("The registered root changed")
            yield
        finally:
            if acquired:
                kernel.ReleaseMutex(handle)
            kernel.CloseHandle(handle)
    elif sys.platform.startswith("linux"):
        import fcntl

        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != identity:
                raise WorkspaceConflict("The registered root changed")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise WorkspaceConflict("Another studio operation is in progress") from None
            try:
                if _directory_id(root) != identity:
                    raise WorkspaceConflict("The registered root changed")
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
    else:
        raise WorkspaceError("Studio root locking is unavailable")


class StudioRepository:
    """Use only a specifically registered root and its bounded studio namespace."""

    def __init__(self, root: Path, *, registered_roots):
        raw = Path(root)
        if not raw.is_absolute() or ".." in raw.parts:
            raise WorkspaceError("Select a registered absolute root")
        allowed = tuple(Path(item) for item in registered_roots)
        if not any(item.is_absolute() and _key(item) == _key(raw) for item in allowed):
            raise WorkspaceError("The root is not registered")
        self._root = _canonical_root(raw)
        self._root_id = _directory_id(self._root)
        self._other_roots = tuple(item for item in allowed if _key(item) != _key(raw))
        self._namespace = self._root / _NAMESPACE
        self._namespace_identity = None
        # Cache one exact, fully validated byte image for read-only step projections.
        self._steps_verified = None

    def _check_root(self):
        if _directory_id(self._root) != self._root_id:
            raise WorkspaceConflict("The registered root changed")

    def _namespace_id(self, create=False):
        self._check_root()
        if create:
            try:
                self._namespace.mkdir()
            except FileExistsError:
                pass
        if not os.path.lexists(self._namespace):
            return None
        return _directory_id(self._namespace)

    @contextmanager
    def _guard(self, *, create=False):
        if not _WRITER.acquire(blocking=False):
            raise WorkspaceBusy("Another studio operation is in progress")
        try:
            identity = self._namespace_id(create)
            if identity is None:
                yield False
                return
            if os.name == "nt":
                # The existing Windows mutex is keyed by a stable namespace path.
                with _exclusive_database_write(self._namespace / "learning.spdb"):
                    if self._namespace_id() != identity:
                        raise WorkspaceConflict("The studio namespace changed")
                    self._namespace_identity = identity
                    yield True
            elif sys.platform.startswith("linux"):
                import fcntl
                fd = os.open(self._namespace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    info = os.fstat(fd)
                    if (info.st_dev, info.st_ino) != identity:
                        raise WorkspaceConflict("The studio namespace changed")
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise WorkspaceBusy("Another studio operation is in progress") from None
                    try:
                        if self._namespace_id() != identity:
                            raise WorkspaceConflict("The studio namespace changed")
                        self._namespace_identity = identity
                        yield True
                    finally:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
            else:
                raise WorkspaceError("Studio locking is unavailable")
        finally:
            self._namespace_identity = None
            _WRITER.release()

    def _check_namespace(self):
        if self._namespace_identity is None or self._namespace_id() != self._namespace_identity:
            raise WorkspaceConflict("The studio namespace changed")

    def _path(self, game_id: str) -> Path:
        self._check_namespace()
        directory = self._namespace / _game_id(game_id)
        _directory_id(directory)
        return directory / "learning.spdb"

    def _load(self, game_id: str, *, document_steps=False):
        path = self._path(game_id)
        for suffix in ("-wal", "-shm", "-journal"):
            if os.path.lexists(str(path) + suffix):
                raise WorkspaceConflict("The studio store has an unexpected sidecar")
        directory_id = _directory_id(path.parent)
        data, stamp = _read_file(path)
        if self._path(game_id) != path or _directory_id(path.parent) != directory_id:
            raise WorkspaceConflict("The studio game directory changed")
        if document_steps and self._steps_verified == (game_id, data):
            # Reopen the identical verified image without replaying its history.
            return LearningStore(_load_bytes(data), game_id), data, stamp
        store = LearningStore.from_bytes(data, game_id)
        try:
            _metadata(store, game_id)
        except BaseException:
            store.close()
            raise
        if document_steps:
            self._steps_verified = (game_id, data)
        return store, data, stamp

    def _game_ids(self) -> list[str]:
        self._check_namespace()
        ids = []
        count = 0
        with os.scandir(self._namespace) as entries:
            for entry in entries:
                count += 1
                if count > _MAX_GAMES * 2:
                    raise WorkspaceError("The studio namespace limit was reached")
                if not entry.is_dir(follow_symlinks=False):
                    raise WorkspaceError("Unrecognized studio entry")
                # Only the reserved pending form is excluded. Formal UUID
                # directories are always loaded and validated by the caller.
                if _PENDING_ID.fullmatch(entry.name):
                    pending = self._namespace / entry.name
                    _directory_id(pending)
                    info = pending.lstat()
                    if os.name != "nt" and (info.st_uid != os.geteuid()
                                              or stat.S_IMODE(info.st_mode) & 0o077):
                        raise WorkspaceError("Unverified pending game directory")
                    continue
                if _GAME_ID.fullmatch(entry.name) is None or len(ids) >= _MAX_GAMES:
                    raise WorkspaceError("Unrecognized studio namespace")
                ids.append(entry.name)
        self._check_namespace()
        return ids

    def _publish_game(self, pending: Path, target: Path, identity) -> None:
        self._check_namespace()
        if _directory_id(pending) != identity:
            raise WorkspaceConflict("The pending game changed")
        if os.name == "nt":
            # Windows rename refuses an existing destination.
            os.rename(pending, target)
        elif sys.platform.startswith("linux"):
            fd = os.open(self._namespace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                info = os.fstat(fd)
                if (info.st_dev, info.st_ino) != self._namespace_identity:
                    raise WorkspaceConflict("The studio namespace changed")
                libc = ctypes.CDLL(None, use_errno=True)
                try:
                    rename = libc.renameat2
                except AttributeError:
                    raise WorkspaceError("Exclusive directory publication is unavailable") from None
                rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                                   ctypes.c_char_p, ctypes.c_uint]
                rename.restype = ctypes.c_int
                if rename(fd, os.fsencode(pending.name), fd, os.fsencode(target.name), 1) != 0:
                    raise WorkspaceConflict("The studio game could not be published")
            finally:
                os.close(fd)
        else:
            raise WorkspaceError("Exclusive directory publication is unavailable")
        self._check_namespace()
        if _directory_id(target) != identity:
            raise WorkspaceConflict("The published game changed")

    def games(self) -> list[dict]:
        with self._guard() as exists:
            if not exists:
                return []
            ids = self._game_ids()
            result = []
            for game_id in sorted(ids):
                store, _, _ = self._load(game_id)
                try:
                    result.append({"id": game_id, "name": _metadata(store, game_id)})
                finally:
                    store.close()
            return result

    @contextmanager
    def _peer_guard(self):
        # The caller holds _WRITER and the destination guard. Match the existing
        # namespace lock on each explicitly registered peer without creating it.
        identity = self._namespace_id()
        if identity is None:
            yield False
            return
        try:
            if os.name == "nt":
                from ctypes import wintypes
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
                kernel.CreateMutexW.restype = wintypes.HANDLE
                kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
                kernel.WaitForSingleObject.restype = wintypes.DWORD
                kernel.ReleaseMutex.argtypes = (wintypes.HANDLE,)
                kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
                key = hashlib.sha256(_key(self._namespace / "learning.spdb").encode("utf-8")).hexdigest()
                handle = kernel.CreateMutexW(None, False, "Local\\ShadowPlayer.WorkspaceDatabase." + key)
                if not handle:
                    raise WorkspaceError("The studio lock could not be created")
                acquired = False
                try:
                    result = kernel.WaitForSingleObject(handle, 0)
                    if result == 0x102:
                        raise WorkspaceConflict("Another studio operation is in progress")
                    if result not in (0, 0x80):
                        raise WorkspaceError("The studio lock is unavailable")
                    acquired = True
                    if self._namespace_id() != identity:
                        raise WorkspaceConflict("The studio namespace changed")
                    self._namespace_identity = identity
                    yield True
                finally:
                    if acquired:
                        kernel.ReleaseMutex(handle)
                    kernel.CloseHandle(handle)
            elif sys.platform.startswith("linux"):
                import fcntl
                fd = os.open(self._namespace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    info = os.fstat(fd)
                    if (info.st_dev, info.st_ino) != identity:
                        raise WorkspaceConflict("The studio namespace changed")
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        raise WorkspaceConflict("Another studio operation is in progress") from None
                    try:
                        if self._namespace_id() != identity:
                            raise WorkspaceConflict("The studio namespace changed")
                        self._namespace_identity = identity
                        yield True
                    finally:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
            else:
                raise WorkspaceError("Studio locking is unavailable")
        finally:
            self._namespace_identity = None

    @contextmanager
    def _creation_roots(self):
        # Lock all explicitly registered roots, including those without a namespace.
        # These advisory locks coordinate cooperating Studio creators only.
        if not _CREATION.acquire(blocking=False):
            raise WorkspaceConflict("Another studio creation is in progress")
        try:
            if any(not root.is_absolute() or ".." in root.parts for root in self._other_roots):
                raise WorkspaceError("Invalid registered roots")
            roots = _registered_roots((self._root, *self._other_roots))
            identities = [_directory_id(root) for root in roots]
            if len(set(identities)) != len(identities) or identities[0] != self._root_id:
                raise WorkspaceConflict("Registered game roots changed or overlap")
            with ExitStack() as locks:
                for identity, root in sorted(zip(identities, roots)):
                    locks.enter_context(_root_lock(root, identity))
                _check_root_ids(roots, identities)
                yield roots, identities
                _check_root_ids(roots, identities)
        finally:
            _CREATION.release()

    def create_game(self, name: str) -> str:
        name = _name(name)
        with self._creation_roots() as (roots, identities):
            return self._create_game_checked(name, uuid.uuid4().hex, None, roots, identities)

    def create_game_from_knowledge(self, name: str, game_id: str, value: dict) -> str:
        """Publish a new game and its restored knowledge as one exclusive directory."""
        name = _name(name)
        value = _new_knowledge(game_id, value)
        with self._creation_roots() as (roots, identities):
            return self._create_game_checked(name, game_id, value, roots, identities)

    def create_game_with_knowledge(self, name: str, game_id: str, value: dict) -> str:
        """Publish a new game with only its initial knowledge step."""
        name = _name(name)
        value = _created_knowledge(game_id, value)
        with self._creation_roots() as (roots, identities):
            return self._create_game_checked(name, game_id, value, roots, identities,
                                             summary="knowledge:create-game")

    def _create_game_checked(self, name, game_id, value, roots, identities, *, summary="knowledge:restore"):
        if len(set(identities)) != len(identities):
            raise WorkspaceConflict("Registered game roots cannot overlap")
        peers = [StudioRepository(root, registered_roots=roots) for root in roots
                 if _key(root) != _key(self._root)]
        with self._guard(create=True), ExitStack() as stack:
            for peer in peers:
                stack.enter_context(peer._peer_guard())
            seen = set()
            current_ids = self._game_ids()
            if len(current_ids) >= _MAX_GAMES:
                raise WorkspaceError("The studio game limit was reached")
            peer_ids = [peer._game_ids() if peer._namespace_identity is not None else []
                        for peer in peers]
            verified = []
            for owner, ids in [(self, current_ids), *zip(peers, peer_ids)]:
                for existing in ids:
                    if existing in seen or existing == game_id:
                        raise WorkspaceConflict("The game identifier already exists")
                    seen.add(existing)
                    store, _, stamp = owner._load(existing)
                    verified.append((owner, existing, stamp))
                    try:
                        if owner is self and _metadata(store, existing).casefold() == name.casefold():
                            raise WorkspaceConflict("The game name already exists")
                    finally:
                        store.close()

            def verify_roots():
                # Reject changed roots, newly created peer namespaces and changed
                # inventories before the single exclusive publication.
                _check_root_ids(roots, identities)
                self._check_namespace()
                if set(self._game_ids()) != set(current_ids):
                    raise WorkspaceConflict("The studio games changed")
                for peer, ids in zip(peers, peer_ids):
                    if peer._namespace_identity is None:
                        if peer._namespace_id() is not None:
                            raise WorkspaceConflict("A studio namespace changed")
                    else:
                        peer._check_namespace()
                        if set(peer._game_ids()) != set(ids):
                            raise WorkspaceConflict("The studio games changed")
                for owner, existing, stamp in verified:
                    path = owner._path(existing)
                    _components(path)
                    info = path.lstat()
                    if (_reparse(info) or not stat.S_ISREG(info.st_mode) or _stamp(info) != stamp
                            or any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))):
                        raise WorkspaceConflict("A studio game changed")

            return self._stage_game(name, game_id, value=value, summary=summary, before_publish=verify_roots)

    def _stage_game(self, name, game_id, *, value=None, summary="knowledge:restore", before_publish=None):
        directory = self._namespace / (".pending-" + game_id)
        self._check_namespace()
        directory.mkdir(mode=0o700)
        directory_id = _directory_id(directory)
        store = LearningStore.create(game_id)
        try:
            if store.add("session", {"role": "studio-game", "name": name}) != 1:
                raise WorkspaceError("Invalid initial game metadata")
            if _metadata(store, game_id) != name:
                raise WorkspaceError("Invalid initial game metadata")
            if value is not None:
                if store.write_document("knowledge", 0, value, summary) != 1:
                    raise WorkspaceError("Invalid initial knowledge revision")
            data = store.to_bytes()
        finally:
            store.close()
        self._check_namespace()
        target = directory / "learning.spdb"
        if _directory_id(directory) != directory_id:
            raise WorkspaceConflict("The studio game directory changed")
        write_verified_exclusive(target, data)
        actual, stamp = _read_file(target)
        check = LearningStore.from_bytes(actual, game_id)
        try:
            if actual != data or _metadata(check, game_id) != name:
                raise WorkspaceConflict("The new game could not be verified")
            if value is not None:
                revision, restored = check.read_document("knowledge")
                history = check.document_history("knowledge")
                if (revision != 1 or not _same_json(restored, value) or len(history) != 1
                        or history[0]["revision"] != 1 or history[0]["summary"] != summary
                        or not _same_json(history[0]["value"], value)):
                    raise WorkspaceConflict("The restored knowledge could not be verified")
        finally:
            check.close()
        if _directory_id(directory) != directory_id or _read_file(target) != (actual, stamp):
            raise WorkspaceConflict("The pending game changed")
        if before_publish is not None:
            before_publish()
        if _directory_id(directory) != directory_id or _read_file(target) != (actual, stamp):
            raise WorkspaceConflict("The pending game changed")
        with os.scandir(directory) as entries:
            if [entry.name for entry in entries] != ["learning.spdb"]:
                raise WorkspaceConflict("The pending game contains unexpected files")
        # Failed creation retains only the private pending directory.
        published = self._namespace / game_id
        self._publish_game(directory, published, directory_id)
        if _read_file(published / "learning.spdb")[0] != data:
            raise WorkspaceConflict("The published game could not be verified")
        return game_id

    def read(self, game_id: str, domain: str) -> tuple[int, dict | None]:
        domain = _domain(domain)
        with self._guard() as exists:
            if not exists:
                raise WorkspaceError("Unknown studio game")
            store, _, _ = self._load(game_id)
            try:
                return store.read_document(domain)
            finally:
                store.close()

    def history(self, game_id: str, domain: str) -> list[dict]:
        domain = _domain(domain)
        with self._guard() as exists:
            if not exists:
                raise WorkspaceError("Unknown studio game")
            store, _, _ = self._load(game_id)
            try:
                return store.document_history(domain)
            finally:
                store.close()

    def document_steps(self, game_id: str, *, before_seq: int | None = None, limit: int = 20) -> dict:
        """Read a bounded cross-domain audit page from the verified game store."""
        with self._guard() as exists:
            if not exists:
                raise WorkspaceError("Unknown studio game")
            store, _, _ = self._load(game_id, document_steps=True)
            try:
                return store.document_steps(before_seq=before_seq, limit=limit)
            finally:
                store.close()

    def write(self, game_id: str, domain: str, expected_revision: int,
              value: dict, summary: str, *, expected_value=_UNSPECIFIED) -> int:
        domain = _domain(domain)
        if (type(expected_revision) is not int or expected_revision < 0 or type(value) is not dict
                or (expected_value is not _UNSPECIFIED and expected_value is not None
                    and type(expected_value) is not dict)):
            raise WorkspaceError("Invalid document revision or value")
        with self._guard() as exists:
            if not exists:
                raise WorkspaceError("Unknown studio game")
            target = self._path(game_id)
            directory_id = _directory_id(target.parent)
            store, original, stamp = self._load(game_id)
            try:
                revision, current = store.read_document(domain)
                if (revision != expected_revision or
                        (expected_value is not _UNSPECIFIED and not _same_json(current, expected_value))):
                    raise WorkspaceConflict("The studio document changed")
                updated_revision = store.write_document(domain, expected_revision, value, summary)
                replacement = store.to_bytes()
            finally:
                store.close()
            if updated_revision == revision or replacement == original:
                return updated_revision
            check = LearningStore.from_bytes(replacement, game_id)
            try:
                _metadata(check, game_id)
                actual_revision, actual_value = check.read_document(domain)
                if actual_revision != updated_revision or not _same_json(actual_value, value):
                    raise WorkspaceError("The staged document could not be verified")
            finally:
                check.close()
            self._publish(game_id, target, directory_id, original, stamp, replacement)
            return updated_revision

    def _publish(self, game_id, target, directory_id, original, stamp, replacement):
        if (self._path(game_id) != target or _directory_id(target.parent) != directory_id
                or _read_file(target) != (original, stamp)):
            raise WorkspaceConflict("The studio store changed")
        before_version = _store_version(original)
        after_version = _store_version(replacement)
        if after_version < before_version:
            raise WorkspaceConflict("The studio store version changed")
        directory = target.parent
        receipt, receipt_stamp = _read_receipt(directory, game_id, original)
        if receipt is not None and receipt["retired"] is not None:
            if _read_file(target) != (original, stamp):
                raise WorkspaceConflict("The studio store changed")
            _retire_reference(directory, directory_id, receipt["retired"], game_id)
        permanent = receipt["v2"] if receipt is not None else None
        if before_version == 2 and after_version == 3:
            if permanent is not None:
                raise WorkspaceConflict("The original version 2 copy already exists")
            legacy = directory / (".v2-original-" + uuid.uuid4().hex + ".spdb")
            write_verified_exclusive(legacy, original)
            permanent = _reference(legacy, original)
            _check_reference(directory, permanent, _V2_NAME, game_id)
        # Retain the exact pre-change store. Only receipts from this protocol
        # can retire a prior copy; unrelated legacy backups are never touched.
        backup = directory / (".recovery-v1-" + uuid.uuid4().hex + ".spdb")
        write_verified_exclusive(backup, original)
        current = _reference(backup, original)
        _check_reference(directory, current, _RECOVERY_NAME, game_id)
        stage = directory / (".stage-" + uuid.uuid4().hex + ".spdb")
        write_verified_exclusive(stage, replacement)
        staged, stage_stamp = _read_file(stage)
        if staged != replacement:
            raise WorkspaceConflict("The staged store changed")
        if (self._path(game_id) != target or _directory_id(directory) != directory_id
                or _read_file(target) != (original, stamp)):
            raise WorkspaceConflict("The studio store changed before publication")
        prepared = dict(format=_RECEIPT_FORMAT, game_id=game_id, state="prepared",
                        published_sha256=_digest(replacement), current=current,
                        retired=receipt["current"] if receipt is not None else None, v2=permanent)
        prepared_stamp = _write_receipt(directory, directory_id, prepared, receipt_stamp)
        if (self._path(game_id) != target or _directory_id(directory) != directory_id
                or _read_file(target) != (original, stamp)
                or _read_file(stage) != (replacement, stage_stamp)
                or _read_file(directory / _RECEIPT) != prepared_stamp):
            raise WorkspaceConflict("The studio store changed before publication")
        os.replace(stage, target)
        try:
            _sync_directory(directory, directory_id)
            published, published_stamp = _read_file(target)
            if published != replacement or published_stamp[:2] != stage_stamp[:2]:
                raise WorkspaceConflict("The published store could not be verified")
        except (OSError, WorkspaceError):
            # A prepared receipt blocks further writes until recovery is reviewed.
            # Restore only a positively identified publication.
            try:
                if self._path(game_id) != target or _directory_id(directory) != directory_id:
                    raise WorkspaceConflict("The studio game directory changed")
                current_data, current_stamp = _read_file(target)
                if current_data != replacement or current_stamp[:2] != stage_stamp[:2]:
                    raise WorkspaceConflict("The published store changed")
                restore = directory / (".restore-" + uuid.uuid4().hex + ".spdb")
                write_verified_exclusive(restore, original)
                if _read_file(target) != (current_data, current_stamp):
                    raise WorkspaceConflict("The published store changed")
                os.replace(restore, target)
                _sync_directory(directory, directory_id)
                if _read_file(target)[0] != original:
                    raise WorkspaceConflict("The original could not be restored")
            except (OSError, WorkspaceError):
                raise WorkspaceConflict("Studio recovery requires the retained copy") from None
            raise WorkspaceConflict("Publication failed; the original was restored") from None
        # Do not report an unqualified failure if the new store was published.
        # A failed receipt commit leaves the prepared evidence for review.
        try:
            if (self._path(game_id) != target or _directory_id(directory) != directory_id
                    or _read_file(target) != (published, published_stamp)
                    or _read_file(directory / _RECEIPT) != prepared_stamp):
                raise WorkspaceConflict("The published store changed")
            committed = dict(prepared, state="committed")
            _write_receipt(directory, directory_id, committed, prepared_stamp)
        except (OSError, WorkspaceError):
            raise WorkspaceConflict("Store published; recovery receipt requires review") from None

    def _exchange_path(self, raw: str, *, missing=False) -> Path:
        if type(raw) is not str or not Path(raw).is_absolute() or ".." in Path(raw).parts:
            raise WorkspaceError("Select an absolute local exchange path")
        self._check_root()
        _local(Path(raw))
        path = resolve_in_root(self._root, raw, allow_missing=missing)
        relative = path.relative_to(self._root)
        if any(part.casefold().startswith((".shadowplayer-", ".pending-", ".backup-",
                                          ".stage-", ".restore-", ".retention-", ".recovery-v1-",
                                          ".v2-original-", ".retire-v1-"))
               or part.endswith((" ", ".")) or ":" in part for part in relative.parts):
            raise WorkspaceError("Reserved exchange path")
        _reject_internal(relative)
        _reject_sensitive_relative(relative)
        if path.suffix.casefold() not in _SUFFIXES:
            raise WorkspaceError("Unsupported exchange file type")
        for other in self._other_roots:
            if other.is_absolute() and (path == other or other in path.parents):
                raise WorkspaceError("Cross-root exchange is not supported")
        _components(path)
        return path

    def read_import(self, path: str) -> bytes:
        """Read one explicitly selected exchange file as opaque data."""
        return _read_file(self._exchange_path(path))[0]

    def write_export(self, path: str, data: bytes) -> None:
        """Publish a new exchange file. Existing destinations are never replaced."""
        if type(data) is not bytes or not 0 < len(data) <= MAX_BYTES:
            raise WorkspaceError("Invalid exchange data")
        target = self._exchange_path(path, missing=True)
        if os.path.lexists(target):
            raise WorkspaceConflict("The export destination already exists")
        write_verified_exclusive(target, data)
        if _read_file(target)[0] != data:
            raise WorkspaceConflict("The export could not be verified")
