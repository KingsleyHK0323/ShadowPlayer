"""Bounded, registered-root repository for independent studio game stores.

The Store56 document API owns document validation and history. This layer
publishes verified snapshots and retains originals as exclusive backups.
"""

# OpenAI-Codex_SourceCode01

from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import re
import stat
import sys
import threading
import uuid

from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive
from .learning_store_v2 import LearningStore, MAX_BYTES, _same_json
from .learning_workspace import (
    WorkspaceConflict, WorkspaceError, _reject_internal, _reject_sensitive_relative,
    resolve_in_root,
)
from .learning_workspace_drop import ensure_local_drop_path
from .learning_workspace_store import _canonical_root, _exclusive_database_write

_GAME_ID = re.compile(r"[0-9a-f]{32}")
_PENDING_ID = re.compile(r"\.pending-[0-9a-f]{32}")
_NAMESPACE = ".shadowplayer-studio"
_DOMAINS = frozenset(("knowledge", "video"))
_SUFFIXES = frozenset((".json", ".jsonl", ".spvideo", ".spknowledge"))
_MAX_GAMES = 256
_WRITER = threading.Lock()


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
            raise WorkspaceConflict("Another studio operation is in progress")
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
            _WRITER.release()

    def _check_namespace(self):
        if self._namespace_identity is None or self._namespace_id() != self._namespace_identity:
            raise WorkspaceConflict("The studio namespace changed")

    def _path(self, game_id: str) -> Path:
        self._check_namespace()
        directory = self._namespace / _game_id(game_id)
        _directory_id(directory)
        return directory / "learning.spdb"

    def _load(self, game_id: str):
        path = self._path(game_id)
        for suffix in ("-wal", "-shm", "-journal"):
            if os.path.lexists(str(path) + suffix):
                raise WorkspaceConflict("The studio store has an unexpected sidecar")
        directory_id = _directory_id(path.parent)
        data, stamp = _read_file(path)
        if self._path(game_id) != path or _directory_id(path.parent) != directory_id:
            raise WorkspaceConflict("The studio game directory changed")
        store = LearningStore.from_bytes(data, game_id)
        try:
            _metadata(store, game_id)
        except BaseException:
            store.close()
            raise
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

    def create_game(self, name: str) -> str:
        name = _name(name)
        with self._guard(create=True):
            # Only this explicit creation may create the namespace or a game folder.
            ids = self._game_ids()
            if len(ids) >= _MAX_GAMES:
                raise WorkspaceError("The studio game limit was reached")
            for existing in ids:
                store, _, _ = self._load(existing)
                store.close()
            game_id = uuid.uuid4().hex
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
            finally:
                check.close()
            if _directory_id(directory) != directory_id or _read_file(target) != (actual, stamp):
                raise WorkspaceConflict("The pending game changed")
            # Failed creation retains only the private pending directory.
            self._publish_game(directory, self._namespace / game_id, directory_id)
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

    def write(self, game_id: str, domain: str, expected_revision: int,
              value: dict, summary: str) -> int:
        domain = _domain(domain)
        if type(expected_revision) is not int or expected_revision < 0 or type(value) is not dict:
            raise WorkspaceError("Invalid document revision or value")
        with self._guard() as exists:
            if not exists:
                raise WorkspaceError("Unknown studio game")
            target = self._path(game_id)
            directory_id = _directory_id(target.parent)
            store, original, stamp = self._load(game_id)
            try:
                revision, _ = store.read_document(domain)
                if revision != expected_revision:
                    raise WorkspaceConflict("The studio document changed")
                updated_revision = store.write_document(domain, expected_revision, value, summary)
                replacement = store.to_bytes()
            finally:
                store.close()
            if replacement == original:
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
        # Keep the original even when a later check or publication fails.
        backup = target.parent / (".backup-" + uuid.uuid4().hex + ".spdb")
        write_verified_exclusive(backup, original)
        stage = target.parent / (".stage-" + uuid.uuid4().hex + ".spdb")
        write_verified_exclusive(stage, replacement)
        staged, stage_stamp = _read_file(stage)
        if staged != replacement:
            raise WorkspaceConflict("The staged store changed")
        if (self._path(game_id) != target or _directory_id(target.parent) != directory_id
                or _read_file(target) != (original, stamp)):
            raise WorkspaceConflict("The studio store changed before publication")
        if _read_file(stage) != (replacement, stage_stamp):
            raise WorkspaceConflict("The staged store changed before publication")
        os.replace(stage, target)
        try:
            published, published_stamp = _read_file(target)
            if published != replacement or published_stamp[:2] != stage_stamp[:2]:
                raise WorkspaceConflict("The published store could not be verified")
        except (OSError, WorkspaceError):
            # Restore only a positively identified publication; never replace
            # an independently changed file. Preserve the backup on failure.
            try:
                if self._path(game_id) != target or _directory_id(target.parent) != directory_id:
                    raise WorkspaceConflict("The studio game directory changed")
                current, current_stamp = _read_file(target)
                if current != replacement or current_stamp[:2] != stage_stamp[:2]:
                    raise WorkspaceConflict("The published store changed")
                restore = target.parent / (".restore-" + uuid.uuid4().hex + ".spdb")
                write_verified_exclusive(restore, original)
                if _read_file(target) != (current, current_stamp):
                    raise WorkspaceConflict("The published store changed")
                os.replace(restore, target)
                if _read_file(target)[0] != original:
                    raise WorkspaceConflict("The original could not be restored")
            except (OSError, WorkspaceError):
                raise WorkspaceConflict("Studio recovery requires the retained backup") from None
            raise WorkspaceConflict("Publication failed; the original was restored") from None

    def _exchange_path(self, raw: str, *, missing=False) -> Path:
        if type(raw) is not str or not Path(raw).is_absolute() or ".." in Path(raw).parts:
            raise WorkspaceError("Select an absolute local exchange path")
        self._check_root()
        _local(Path(raw))
        path = resolve_in_root(self._root, raw, allow_missing=missing)
        relative = path.relative_to(self._root)
        if any(part.casefold().startswith((".shadowplayer-", ".pending-", ".backup-",
                                          ".stage-", ".restore-"))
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
