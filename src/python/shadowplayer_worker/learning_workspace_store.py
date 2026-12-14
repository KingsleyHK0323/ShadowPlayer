"""Bounded, app-owned SQLite storage for selected learning workspaces. OpenAI-Codex_store36."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
import time
import uuid
from typing import Iterable, TypeAlias

if __package__:
    from .learning_workspace import (
        DocumentSnapshot,
        WorkspaceConflict,
        WorkspaceError,
        _internal_directory,
        _is_reparse_point,
        _reject_internal,
        _reject_sensitive_relative,
        _read_stable,
        normalize_root,
        resolve_in_root,
    )
    from .learning_workspace_drop import ensure_local_drop_path
    from .verified_storage import write_verified_exclusive
else:
    from learning_workspace import (
        DocumentSnapshot,
        WorkspaceConflict,
        WorkspaceError,
        _internal_directory,
        _is_reparse_point,
        _reject_internal,
        _reject_sensitive_relative,
        _read_stable,
        normalize_root,
        resolve_in_root,
    )
    from learning_workspace_drop import ensure_local_drop_path
    from verified_storage import write_verified_exclusive


DB_SUFFIXES = frozenset({".sqlite3"})
MAX_DATABASE_BYTES = 4 * 1024 * 1024
MAX_DATABASE_ROWS = 50_000
MAX_LABEL_CHARS = 200
MAX_KIND_CHARS = 80
DATABASE_APPLICATION_ID = 0x53505753
DATABASE_SCHEMA_VERSION = 1
DATABASE_RECORD_ENVELOPE = "shadowplayer-database-record/1"

JSONValue: TypeAlias = (
    str | int | float | bool | None | list["JSONValue"] | dict[str, "JSONValue"]
)

_METADATA_SQL = (
    "CREATE TABLE metadata ("
    "key TEXT PRIMARY KEY CHECK (key = 'next_id'), "
    "value INTEGER NOT NULL CHECK (value > 0)"
    ") WITHOUT ROWID"
)
_RECORDS_SQL = (
    "CREATE TABLE records ("
    "id INTEGER PRIMARY KEY CHECK (id > 0), "
    "label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 200), "
    "kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 80), "
    "payload TEXT NOT NULL"
    ")"
)
_EXPECTED_SCHEMA = (
    ("table", "metadata", _METADATA_SQL),
    ("table", "records", _RECORDS_SQL),
)
_ENVELOPE_KEYS = frozenset({"$schema", "label", "kind", "payload"})
_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
_MAX_INTEGER_ID = (1 << 63) - 1
_DATABASE_WRITE_LOCK = threading.Lock()


@dataclass(frozen=True)
class DatabaseRow:
    """An immutable row; payload is canonical JSON text."""

    id: int
    label: str
    kind: str
    payload: str


@dataclass(frozen=True)
class DatabaseDocument:
    """A stable view of one validated app-owned database file."""

    root: Path
    path: Path
    snapshot: DocumentSnapshot
    backup_path: Path | None
    rows: tuple[DatabaseRow, ...]


def _reject_nonlocal_path(path: str | os.PathLike[str]) -> None:
    try:
        ensure_local_drop_path(
            path,
            platform="win32" if os.name == "nt" else "linux",
        )
    except (TypeError, ValueError) as error:
        raise WorkspaceError(str(error)) from error


def _absolute_path(path: str | os.PathLike[str]) -> Path:
    _reject_nonlocal_path(path)
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        raise WorkspaceError("Choose an absolute local path")
    return Path(os.path.abspath(candidate))


def _reject_reparse_components(path: Path) -> None:
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        if _is_reparse_point(current):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")


def _canonical_root(path: str | os.PathLike[str]) -> Path:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = Path(os.path.abspath(candidate))
    _reject_nonlocal_path(candidate)
    _reject_reparse_components(candidate)
    _reject_internal(candidate)
    _reject_sensitive_relative(candidate)
    try:
        root = normalize_root(candidate)
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        if isinstance(error, WorkspaceError):
            raise
        raise WorkspaceError("Select an existing local game-data folder") from error
    if _is_reparse_point(root) or not root.is_dir():
        raise WorkspaceError("The selected game-data root is not a regular folder")
    return root


def game_identity(root: str | os.PathLike[str]) -> str:
    """Return a path-derived opaque identity without retaining the absolute path."""
    canonical = _canonical_root(root)
    path_key = os.path.normcase(str(canonical))
    return hashlib.sha256(path_key.encode("utf-8")).hexdigest()


def _path_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _paths_overlap(first: Path, second: Path) -> bool:
    try:
        common = os.path.commonpath((_path_key(first), _path_key(second)))
    except ValueError:
        return False
    common_key = os.path.normcase(os.path.normpath(common))
    return common_key in {_path_key(first), _path_key(second)}


def _registered_roots(
    registered: Iterable[str | os.PathLike[str]],
) -> tuple[Path, ...]:
    try:
        values = tuple(registered)
    except TypeError as error:
        raise WorkspaceError("The registered game-root list is invalid") from error
    roots = []
    identities = set()
    for value in values:
        root = _canonical_root(value)
        identity = game_identity(root)
        if identity in identities:
            raise WorkspaceConflict("The game-data root is already registered")
        if any(_paths_overlap(root, previous) for previous in roots):
            raise WorkspaceConflict("Registered game-data roots cannot overlap")
        identities.add(identity)
        roots.append(root)
    return tuple(roots)


def register_game_root(
    root: str | os.PathLike[str],
    registered: Iterable[str | os.PathLike[str]] = (),
) -> Path:
    """Validate a newly selected root and return its canonical local path."""
    canonical = _canonical_root(root)
    roots = _registered_roots(registered)
    if any(_paths_overlap(canonical, current) for current in roots):
        raise WorkspaceConflict("The selected game-data root is already open or overlaps another root")
    return canonical


def _validate_folder_name(name: str) -> str:
    if not isinstance(name, str):
        raise WorkspaceError("Enter one folder name")
    value = name.strip()
    if (
        not value
        or value in {".", ".."}
        or any(separator in value for separator in ("/", "\\", ":", "\0"))
        or value.endswith((".", " "))
    ):
        raise WorkspaceError("Use one valid folder name without a path")
    stem = value.split(".", 1)[0].casefold()
    if stem in {"con", "prn", "aux", "nul"} or (
        len(stem) == 4 and stem[:3] in {"com", "lpt"} and stem[3] in "123456789"
    ):
        raise WorkspaceError("That folder name is reserved by the operating system")
    return value


def create_game_root(
    parent: str | os.PathLike[str],
    name: str,
    registered: Iterable[str | os.PathLike[str]] = (),
) -> Path:
    """Create one new non-overlapping game-data root under an existing parent."""
    canonical_parent = _canonical_root(parent)
    folder_name = _validate_folder_name(name)
    roots = _registered_roots(registered)
    candidate = canonical_parent / folder_name
    _reject_internal(candidate)
    _reject_sensitive_relative(candidate)
    if candidate.exists():
        raise FileExistsError(candidate)
    if any(_paths_overlap(candidate, current) for current in roots):
        raise WorkspaceConflict("The new game-data folder would overlap an open game root")
    _reject_reparse_components(candidate.parent)
    candidate.mkdir()
    return _canonical_root(candidate)


def _candidate_path(
    path: str | os.PathLike[str],
    *,
    allow_missing: bool,
    directory: bool,
) -> Path:
    candidate = _absolute_path(path)
    _reject_reparse_components(candidate)
    try:
        exists = candidate.exists()
    except OSError as error:
        raise WorkspaceError("The selected path could not be checked") from error
    if exists:
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise WorkspaceError("The selected path could not be resolved") from error
        if directory:
            if not resolved.is_dir():
                raise WorkspaceError("Choose a local folder")
        elif not resolved.is_file():
            raise WorkspaceError("Choose a regular local file")
        return resolved
    if not allow_missing:
        raise FileNotFoundError(candidate)
    parent = candidate.parent
    if not parent.exists() or not parent.is_dir():
        raise WorkspaceError("The destination folder must already exist")
    try:
        resolved_parent = parent.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise WorkspaceError("The destination folder could not be resolved") from error
    return resolved_parent / candidate.name


def validate_transfer_path(
    path: str | os.PathLike[str],
    registered: Iterable[str | os.PathLike[str]],
    *,
    directory: bool = False,
) -> Path:
    """Validate one local transfer path outside every open game-data root."""
    candidate = _candidate_path(path, allow_missing=not directory, directory=directory)
    _reject_internal(candidate)
    _reject_sensitive_relative(candidate)
    roots = _registered_roots(registered)
    if any(_paths_overlap(candidate, root) for root in roots):
        raise WorkspaceError("Transfer paths cannot overlap an open game-data root")
    if not directory and candidate.suffix.casefold() in DB_SUFFIXES:
        validate_database_path(candidate, allow_missing=not candidate.exists())
    return candidate


def _database_sidecars(path: Path) -> tuple[Path, ...]:
    return tuple(path.with_name(path.name + suffix) for suffix in _SIDECAR_SUFFIXES)


def _assert_no_sidecars(path: Path) -> None:
    for sidecar in _database_sidecars(path):
        try:
            sidecar.lstat()
        except FileNotFoundError:
            continue
        except OSError as error:
            raise WorkspaceError("SQLite sidecar files could not be checked") from error
        raise WorkspaceConflict("SQLite WAL, shared-memory, and journal sidecars are not supported")


def _canonical_json(value: JSONValue) -> str:
    _validate_json_value(value)
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        encoded.encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError) as error:
        raise WorkspaceError("The payload is not valid UTF-8 JSON data") from error
    if len(encoded.encode("utf-8")) > MAX_DATABASE_BYTES:
        raise WorkspaceError("A record payload exceeds the database size limit")
    return encoded


def _validate_json_value(value, depth: int = 0) -> None:
    if depth > 64:
        raise WorkspaceError("JSON nesting is too deep")
    if value is None or type(value) in (str, bool, int):
        if type(value) is str:
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as error:
                raise WorkspaceError("JSON strings must use valid UTF-8") from error
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise WorkspaceError("JSON numbers must be finite")
        return
    if type(value) is list:
        for item in value:
            _validate_json_value(item, depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise WorkspaceError("JSON object keys must be strings")
            _validate_json_value(key, depth + 1)
            _validate_json_value(item, depth + 1)
        return
    raise WorkspaceError("Only standard JSON values can be stored")


def _object_without_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _reject_json_constant(value: str):
    raise ValueError(f"Unsupported JSON constant: {value}")


def _parse_json(text: str):
    try:
        value = json.loads(
            text,
            object_pairs_hook=_object_without_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (json.JSONDecodeError, ValueError, RecursionError) as error:
        raise WorkspaceError("The JSON payload is invalid") from error
    _validate_json_value(value)
    return value


def _text_field(value: str, *, name: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise WorkspaceError(f"{name} must be text")
    normalized = value.strip()
    if (
        not normalized
        or len(normalized) > maximum
        or any(ord(character) < 32 or ord(character) == 127 for character in normalized)
    ):
        raise WorkspaceError(f"{name} must contain 1 to {maximum} printable characters")
    try:
        normalized.encode("utf-8")
    except UnicodeEncodeError as error:
        raise WorkspaceError(f"{name} must use valid UTF-8") from error
    return normalized


def _validated_record(
    label: str,
    kind: str,
    payload: JSONValue,
) -> tuple[str, str, str]:
    return (
        _text_field(label, name="Label", maximum=MAX_LABEL_CHARS),
        _text_field(kind, name="Kind", maximum=MAX_KIND_CHARS),
        _canonical_json(payload),
    )


def _sqlite_connection(data: bytes | None = None) -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("PRAGMA trusted_schema = OFF")
        connection.execute("PRAGMA temp_store = MEMORY")
        if data is not None:
            deserialize = getattr(connection, "deserialize", None)
            if not callable(deserialize):
                raise WorkspaceError(
                    "This SQLite build lacks deserialize support; database storage is unavailable, "
                    "while JSON and JSONL workspace functions remain available"
                )
            deserialize(data)
            return connection
        connection.execute("PRAGMA page_size = 4096")
        connection.execute(f"PRAGMA application_id = {DATABASE_APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version = {DATABASE_SCHEMA_VERSION}")
        connection.execute(_METADATA_SQL)
        connection.execute(_RECORDS_SQL)
        connection.execute("INSERT INTO metadata(key, value) VALUES ('next_id', 1)")
        return connection
    except Exception:
        connection.close()
        raise


def _read_database_rows(connection: sqlite3.Connection) -> tuple[DatabaseRow, ...]:
    metadata = connection.execute(
        "SELECT key, value FROM metadata ORDER BY key"
    ).fetchall()
    if len(metadata) != 1 or metadata[0][0] != "next_id" or type(metadata[0][1]) is not int:
        raise WorkspaceError("The SQLite metadata is invalid")
    next_id = metadata[0][1]
    if next_id < 1 or next_id > _MAX_INTEGER_ID:
        raise WorkspaceError("The next database row id is out of range")

    raw_rows = connection.execute(
        "SELECT id, label, kind, payload FROM records ORDER BY id"
    ).fetchall()
    if len(raw_rows) > MAX_DATABASE_ROWS:
        raise WorkspaceError("The database contains too many records")
    rows = []
    previous_id = 0
    for row_id, label, kind, payload in raw_rows:
        if (
            type(row_id) is not int
            or row_id <= previous_id
            or type(label) is not str
            or type(kind) is not str
            or type(payload) is not str
        ):
            raise WorkspaceError("A database record has invalid fields")
        normalized_label = _text_field(label, name="Label", maximum=MAX_LABEL_CHARS)
        normalized_kind = _text_field(kind, name="Kind", maximum=MAX_KIND_CHARS)
        value = _parse_json(payload)
        if (
            normalized_label != label
            or normalized_kind != kind
            or _canonical_json(value) != payload
        ):
            raise WorkspaceError("A database record is not in canonical form")
        rows.append(DatabaseRow(row_id, label, kind, payload))
        previous_id = row_id
    if rows and next_id <= rows[-1].id:
        raise WorkspaceError("The next database row id would reuse an existing id")
    return tuple(rows)


def validate_database_bytes(data: bytes) -> tuple[DatabaseRow, ...]:
    """Validate a bounded serialized database without executing stored SQL."""
    if type(data) is not bytes or not data or len(data) > MAX_DATABASE_BYTES:
        raise WorkspaceError("The SQLite database bytes are empty or exceed 4 MiB")
    if not data.startswith(b"SQLite format 3\x00"):
        raise WorkspaceError("The selected file is not a SQLite database")
    connection = None
    try:
        connection = _sqlite_connection(data)
        if connection.execute("PRAGMA application_id").fetchone()[0] != DATABASE_APPLICATION_ID:
            raise WorkspaceError("The SQLite file is not a ShadowPlayer learning database")
        if connection.execute("PRAGMA user_version").fetchone()[0] != DATABASE_SCHEMA_VERSION:
            raise WorkspaceError("The ShadowPlayer database version is unsupported")
        if connection.execute("PRAGMA encoding").fetchone()[0] != "UTF-8":
            raise WorkspaceError("The database must use UTF-8 encoding")
        schema = tuple(connection.execute(
            "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
        ).fetchall())
        if schema != _EXPECTED_SCHEMA:
            raise WorkspaceError("The SQLite database schema is not supported")
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        page_count = connection.execute("PRAGMA page_count").fetchone()[0]
        if (
            type(page_size) is not int
            or type(page_count) is not int
            or page_size < 512
            or page_size > 65_536
            or page_size & (page_size - 1)
            or page_count < 1
            or page_count * page_size != len(data)
        ):
            raise WorkspaceError("The SQLite file length does not match its complete page set")
        integrity = connection.execute("PRAGMA quick_check").fetchall()
        if integrity != [("ok",)]:
            raise WorkspaceError("The SQLite database failed its integrity check")
        return _read_database_rows(connection)
    except WorkspaceError:
        raise
    except (sqlite3.Error, TypeError, ValueError, OverflowError, RecursionError, AttributeError) as error:
        raise WorkspaceError("The SQLite database is damaged or unsupported") from error
    finally:
        if connection is not None:
            connection.close()


def _stable_database_bytes(path: Path) -> tuple[bytes, DocumentSnapshot, tuple[DatabaseRow, ...]]:
    _reject_reparse_components(path)
    if path.resolve(strict=True) != path:
        raise WorkspaceConflict("The SQLite database path changed while it was being checked")
    _assert_no_sidecars(path)
    data, snapshot = _read_stable(path)
    rows = validate_database_bytes(data)
    _reject_reparse_components(path)
    if path.resolve(strict=True) != path:
        raise WorkspaceConflict("The SQLite database path changed while it was being checked")
    _assert_no_sidecars(path)
    current, current_snapshot = _read_stable(path)
    if current_snapshot != snapshot or current != data:
        raise WorkspaceConflict("The SQLite database changed while it was being checked")
    _assert_no_sidecars(path)
    return data, snapshot, rows


def validate_database_path(
    path: str | os.PathLike[str],
    *,
    allow_missing: bool = False,
) -> Path:
    """Validate an app-owned SQLite path; call again after a generic transfer read."""
    candidate = _candidate_path(path, allow_missing=allow_missing, directory=False)
    _reject_internal(candidate)
    _reject_sensitive_relative(candidate)
    if candidate.suffix.casefold() not in DB_SUFFIXES:
        raise WorkspaceError("Only ShadowPlayer .sqlite3 databases are supported")
    _assert_no_sidecars(candidate)
    if candidate.exists():
        _stable_database_bytes(candidate)
    else:
        if not allow_missing:
            raise FileNotFoundError(candidate)
        _assert_no_sidecars(candidate)
    return candidate


def _database_target(root: str | os.PathLike[str], path: str | os.PathLike[str], *, allow_missing: bool) -> tuple[Path, Path]:
    canonical_root = _canonical_root(root)
    candidate = resolve_in_root(canonical_root, path, allow_missing=allow_missing)
    relative = candidate.relative_to(canonical_root)
    _reject_internal(relative)
    _reject_sensitive_relative(relative)
    if candidate.suffix.casefold() not in DB_SUFFIXES:
        raise WorkspaceError("Choose a .sqlite3 database file")
    return canonical_root, candidate


def _load_database(
    root: Path,
    path: Path,
    *,
    backup_path: Path | None = None,
) -> DatabaseDocument:
    validate_database_path(path)
    _data, snapshot, rows = _stable_database_bytes(path)
    return DatabaseDocument(root, path, snapshot, backup_path, rows)


def open_database(
    root: str | os.PathLike[str],
    path: str | os.PathLike[str],
) -> DatabaseDocument:
    """Read one validated, stable database beneath the explicitly selected root."""
    canonical_root, candidate = _database_target(root, path, allow_missing=False)
    _reject_reparse_components(candidate)
    return _load_database(canonical_root, candidate)


def _new_database_bytes() -> bytes:
    connection = _sqlite_connection()
    try:
        serialize = getattr(connection, "serialize", None)
        if not callable(serialize):
            raise WorkspaceError(
                "This SQLite build lacks serialize support; database storage is unavailable, "
                "while JSON and JSONL workspace functions remain available"
            )
        data = serialize()
    except WorkspaceError:
        raise
    except sqlite3.Error as error:
        raise WorkspaceError("The in-memory database could not be serialized") from error
    finally:
        connection.close()
    validate_database_bytes(data)
    return data


def create_database(
    root: str | os.PathLike[str],
    path: str | os.PathLike[str],
) -> DatabaseDocument:
    """Create a new app-owned database exclusively beneath the selected root."""
    canonical_root, candidate = _database_target(root, path, allow_missing=True)
    _reject_reparse_components(candidate)
    validate_database_path(candidate, allow_missing=True)
    data = _new_database_bytes()
    checked_root, checked_candidate = _database_target(
        canonical_root, candidate, allow_missing=True,
    )
    if checked_root != canonical_root or checked_candidate != candidate:
        raise WorkspaceConflict("The database destination changed before creation")
    validate_database_path(candidate, allow_missing=True)
    write_verified_exclusive(candidate, data)
    return _load_database(canonical_root, candidate)


def _current_document(document: DatabaseDocument) -> tuple[bytes, tuple[DatabaseRow, ...]]:
    if not isinstance(document, DatabaseDocument):
        raise WorkspaceError("Open a ShadowPlayer database before editing it")
    root = _canonical_root(document.root)
    if root != document.root:
        raise WorkspaceError("The database document belongs to another selected root")
    target = resolve_in_root(root, document.path)
    if target != document.path:
        raise WorkspaceError("The database path changed after it was opened")
    if target.suffix.casefold() not in DB_SUFFIXES:
        raise WorkspaceError("The selected file is not an app-owned database")
    data, snapshot, rows = _stable_database_bytes(target)
    if snapshot != document.snapshot:
        raise WorkspaceConflict("The database changed outside ShadowPlayer; reopen it before editing")
    return data, rows


def _serialize_mutation(data: bytes, operation) -> bytes:
    connection = None
    try:
        connection = _sqlite_connection(data)
        connection.execute("BEGIN IMMEDIATE")
        operation(connection)
        connection.commit()
        connection.execute("VACUUM")
        serialize = getattr(connection, "serialize", None)
        if not callable(serialize):
            raise WorkspaceError(
                "This SQLite build lacks serialize support; database storage is unavailable, "
                "while JSON and JSONL workspace functions remain available"
            )
        result = serialize()
    except WorkspaceError:
        if connection is not None:
            connection.rollback()
        raise
    except (sqlite3.Error, TypeError, ValueError, OverflowError, AttributeError) as error:
        if connection is not None:
            connection.rollback()
        raise WorkspaceError("The database update could not be prepared") from error
    finally:
        if connection is not None:
            connection.close()
    if len(result) > MAX_DATABASE_BYTES:
        raise WorkspaceError("The updated database would exceed 4 MiB")
    validate_database_bytes(result)
    return result


def _stage_identity(path: Path) -> tuple[int, int]:
    if _is_reparse_point(path):
        raise WorkspaceConflict("The staged database was replaced before publication")
    details = path.lstat()
    if not stat.S_ISREG(details.st_mode):
        raise WorkspaceConflict("The staged database is not a regular file")
    return details.st_dev, details.st_ino


def _same_stage(path: Path, identity: tuple[int, int]) -> bool:
    try:
        return _stage_identity(path) == identity
    except (OSError, WorkspaceError):
        return False


@contextmanager
def _exclusive_database_write(path: Path):
    """Acquire a non-blocking app-writer lock without creating sidecars."""
    if not _DATABASE_WRITE_LOCK.acquire(blocking=False):
        raise WorkspaceConflict("Another database update is already in progress")
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = (
                ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR,
            )
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            kernel32.WaitForSingleObject.restype = wintypes.DWORD
            kernel32.ReleaseMutex.argtypes = (wintypes.HANDLE,)
            kernel32.ReleaseMutex.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
            kernel32.CloseHandle.restype = wintypes.BOOL
            lock_key = hashlib.sha256(
                os.path.normcase(str(path)).encode("utf-8")
            ).hexdigest()
            handle = kernel32.CreateMutexW(
                None, False, f"Local\\ShadowPlayer.WorkspaceDatabase.{lock_key}",
            )
            if not handle:
                raise WorkspaceError("The database write lock could not be created")
            acquired = False
            try:
                result = kernel32.WaitForSingleObject(handle, 0)
                if result == 0x00000102:
                    raise WorkspaceConflict("Another process is updating this database")
                if result not in (0x00000000, 0x00000080):
                    raise ctypes.WinError(ctypes.get_last_error())
                acquired = True
                yield
            finally:
                if acquired:
                    kernel32.ReleaseMutex(handle)
                kernel32.CloseHandle(handle)
            return

        try:
            import fcntl
        except ImportError as error:
            raise WorkspaceError("The database write lock is unavailable on this platform") from error
        with path.open("rb") as stream:
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise WorkspaceConflict("Another process is updating this database") from error
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        _DATABASE_WRITE_LOCK.release()


def _publish_database(
    document: DatabaseDocument,
    original: bytes,
    replacement: bytes,
    *,
    pre_publish_check=None,
) -> DatabaseDocument:
    with _exclusive_database_write(document.path):
        current, _rows = _current_document(document)
        if current != original:
            raise WorkspaceConflict("The database changed before the update was prepared")
        if replacement == original:
            return document
        validate_database_bytes(replacement)
        if pre_publish_check is not None:
            pre_publish_check()

        target = document.path
        backup_directory = _internal_directory(document.root, ".shadowplayer-backups")
        backup_path = backup_directory / (
            f"{time.time_ns()}-{uuid.uuid4().hex}-{target.name}.bak"
        )
        write_verified_exclusive(backup_path, original)

        stage = target.with_name(f".shadowplayer-db-{uuid.uuid4().hex}.tmp")
        stage_identity = None
        try:
            write_verified_exclusive(stage, replacement)
            stage_identity = _stage_identity(stage)
            staged_bytes, _stage_snapshot = _read_stable(stage)
            if staged_bytes != replacement or _stage_identity(stage) != stage_identity:
                raise WorkspaceConflict("The staged database changed before publication")

            current_again, _rows_again = _current_document(document)
            if current_again != original:
                raise WorkspaceConflict("The database changed during the update; the original was preserved")
            if pre_publish_check is not None:
                pre_publish_check()
            _assert_no_sidecars(target)
            if _stage_identity(stage) != stage_identity:
                raise WorkspaceConflict("The staged database changed before publication")
            os.replace(stage, target)
            stage_identity = None
        finally:
            if stage_identity is not None and _same_stage(stage, stage_identity):
                stage.unlink()

        return _load_database(document.root, target, backup_path=backup_path)


def insert_record(
    document: DatabaseDocument,
    *,
    label: str,
    kind: str,
    payload: JSONValue,
) -> DatabaseDocument:
    """Append one record and atomically replace the validated database."""
    normalized_label, normalized_kind, payload_text = _validated_record(label, kind, payload)
    original, _rows = _current_document(document)

    def insert(connection: sqlite3.Connection) -> None:
        next_id_row = connection.execute(
            "SELECT value FROM metadata WHERE key = 'next_id'"
        ).fetchone()
        if next_id_row is None or type(next_id_row[0]) is not int:
            raise WorkspaceError("The database row id sequence is invalid")
        row_id = next_id_row[0]
        if row_id > _MAX_INTEGER_ID:
            raise WorkspaceError("The database row id sequence is exhausted")
        connection.execute(
            "INSERT INTO records(id, label, kind, payload) VALUES (?, ?, ?, ?)",
            (row_id, normalized_label, normalized_kind, payload_text),
        )
        connection.execute(
            "UPDATE metadata SET value = ? WHERE key = 'next_id'",
            (row_id + 1,),
        )

    replacement = _serialize_mutation(original, insert)
    return _publish_database(document, original, replacement)


def update_record(
    document: DatabaseDocument,
    row_id: int,
    *,
    label: str,
    kind: str,
    payload: JSONValue,
) -> DatabaseDocument:
    """Update one row, preserving the previous database bytes as a backup."""
    if type(row_id) is not int or row_id < 1:
        raise WorkspaceError("Choose a valid database row id")
    normalized_label, normalized_kind, payload_text = _validated_record(label, kind, payload)
    original, rows = _current_document(document)
    existing = next((row for row in rows if row.id == row_id), None)
    if existing is None:
        raise WorkspaceError("The database row no longer exists")
    if (
        existing.label == normalized_label
        and existing.kind == normalized_kind
        and existing.payload == payload_text
    ):
        return document

    def update(connection: sqlite3.Connection) -> None:
        cursor = connection.execute(
            "UPDATE records SET label = ?, kind = ?, payload = ? WHERE id = ?",
            (normalized_label, normalized_kind, payload_text, row_id),
        )
        if cursor.rowcount != 1:
            raise WorkspaceConflict("The database row changed before it could be updated")

    replacement = _serialize_mutation(original, update)
    return _publish_database(document, original, replacement)


def delete_record(document: DatabaseDocument, row_id: int) -> DatabaseDocument:
    """Delete one row while retaining the exact previous database bytes."""
    if type(row_id) is not int or row_id < 1:
        raise WorkspaceError("Choose a valid database row id")
    original, _rows = _current_document(document)

    def delete(connection: sqlite3.Connection) -> None:
        cursor = connection.execute("DELETE FROM records WHERE id = ?", (row_id,))
        if cursor.rowcount != 1:
            raise WorkspaceError("The database row no longer exists")

    replacement = _serialize_mutation(original, delete)
    return _publish_database(document, original, replacement)


def _read_selected_game_json(
    document: DatabaseDocument,
    source_path: str | os.PathLike[str],
) -> tuple[Path, bytes, str, DocumentSnapshot]:
    root = _canonical_root(document.root)
    source = resolve_in_root(root, source_path)
    relative = source.relative_to(root)
    if any(part.casefold() in {".shadowplayer-backups", ".shadowplayer-trash"} for part in relative.parts):
        raise WorkspaceError("Recovery folders cannot be imported as active data")
    suffix = source.suffix.casefold()
    if suffix not in {".json", ".jsonl"}:
        raise WorkspaceError("Choose a JSON or JSONL file from the selected game root")
    _reject_internal(relative)
    _reject_sensitive_relative(relative)
    data, snapshot = _stable_game_source_bytes(root, source)
    return source, data, suffix, snapshot


def _stable_game_source_bytes(root: Path, source: Path) -> tuple[bytes, DocumentSnapshot]:
    relative = source.relative_to(root)
    current_path = resolve_in_root(root, relative)
    if current_path != source:
        raise WorkspaceConflict("The selected game-data path changed while it was being read")
    data, snapshot = _read_stable(source)
    current_path = resolve_in_root(root, relative)
    if current_path != source:
        raise WorkspaceConflict("The selected game-data path changed while it was being read")
    current_data, current_snapshot = _read_stable(source)
    if current_snapshot != snapshot or current_data != data:
        raise WorkspaceConflict("The selected game-data file changed while it was being read")
    return data, snapshot


def _import_values(data: bytes, suffix: str) -> list[object]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise WorkspaceError("Imported JSON and JSONL files must use UTF-8") from error
    if suffix == ".json":
        root_value = _parse_json(text)
        values = root_value if type(root_value) is list else [root_value]
    else:
        values = []
        for line in re.split(r"\r\n|\r|\n", text):
            if not line.strip():
                continue
            values.append(_parse_json(line))
    if not values:
        raise WorkspaceError("The selected file contains no records")
    if len(values) > MAX_DATABASE_ROWS:
        raise WorkspaceError("The selected file contains too many records")
    return values


def _record_from_import(value, index: int, suffix: str) -> tuple[str, str, str]:
    if (
        type(value) is dict
        and value.get("$schema") == DATABASE_RECORD_ENVELOPE
        and frozenset(value) == _ENVELOPE_KEYS
    ):
        return _validated_record(value["label"], value["kind"], value["payload"])
    return _validated_record(f"Imported record {index}", suffix[1:], value)


def import_json_records(
    document: DatabaseDocument,
    source_path: str | os.PathLike[str],
    *,
    expected_source_snapshot: DocumentSnapshot | None = None,
) -> DatabaseDocument:
    """Batch-import JSON/JSONL values from the same selected game root."""
    if expected_source_snapshot is not None and not isinstance(
        expected_source_snapshot, DocumentSnapshot,
    ):
        raise WorkspaceError("The expected source snapshot is invalid")
    original, _rows = _current_document(document)
    source, source_data, suffix, initial_source_snapshot = _read_selected_game_json(document, source_path)
    if (
        expected_source_snapshot is not None
        and initial_source_snapshot != expected_source_snapshot
    ):
        raise WorkspaceConflict("The selected game-data file changed after it was reviewed")
    values = _import_values(source_data, suffix)
    records = tuple(
        _record_from_import(value, index, suffix)
        for index, value in enumerate(values, start=1)
    )

    def source_unchanged() -> None:
        current_source, current_source_snapshot = _stable_game_source_bytes(
            document.root, source,
        )
        if current_source != source_data or current_source_snapshot != initial_source_snapshot:
            raise WorkspaceConflict("The selected game-data file changed during import")

    source_unchanged()

    def insert_batch(connection: sqlite3.Connection) -> None:
        next_id_row = connection.execute(
            "SELECT value FROM metadata WHERE key = 'next_id'"
        ).fetchone()
        if next_id_row is None or type(next_id_row[0]) is not int:
            raise WorkspaceError("The database row id sequence is invalid")
        next_id = next_id_row[0]
        if next_id + len(records) - 1 > _MAX_INTEGER_ID:
            raise WorkspaceError("The database row id sequence is exhausted")
        for label, kind, payload_text in records:
            connection.execute(
                "INSERT INTO records(id, label, kind, payload) VALUES (?, ?, ?, ?)",
                (next_id, label, kind, payload_text),
            )
            next_id += 1
        connection.execute(
            "UPDATE metadata SET value = ? WHERE key = 'next_id'",
            (next_id,),
        )

    replacement = _serialize_mutation(original, insert_batch)
    source_unchanged()
    return _publish_database(
        document,
        original,
        replacement,
        pre_publish_check=source_unchanged,
    )


def _jsonl_export_bytes(rows: tuple[DatabaseRow, ...]) -> bytes:
    if not rows:
        return b""
    lines = []
    for row in rows:
        payload = _parse_json(row.payload)
        envelope = {
            "$schema": DATABASE_RECORD_ENVELOPE,
            "label": row.label,
            "kind": row.kind,
            "payload": payload,
        }
        lines.append(_canonical_json(envelope))
    data = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
    if len(data) > MAX_DATABASE_BYTES:
        raise WorkspaceError("The JSONL export would exceed 4 MiB")
    return data


def export_database_jsonl(
    document: DatabaseDocument,
    destination: str | os.PathLike[str],
    registered: Iterable[str | os.PathLike[str]] = (),
) -> Path:
    """Save row envelopes as JSONL outside every registered game-data root."""
    _reject_nonlocal_path(destination)
    try:
        destination_suffix = Path(destination).suffix.casefold()
    except (TypeError, ValueError) as error:
        raise WorkspaceError("Choose an absolute local JSONL destination") from error
    if destination_suffix != ".jsonl":
        raise WorkspaceError("Choose a .jsonl destination")
    canonical_roots = list(_registered_roots(registered))
    document_root = _canonical_root(document.root)
    document_identity = game_identity(document_root)
    known_identities = {game_identity(root) for root in canonical_roots}
    if document_identity not in known_identities:
        if any(_paths_overlap(document_root, root) for root in canonical_roots):
            raise WorkspaceConflict("The selected game root overlaps another open root")
        canonical_roots.append(document_root)
    roots = tuple(canonical_roots)
    target = validate_transfer_path(destination, roots, directory=False)
    if target.exists():
        raise FileExistsError(target)
    original, rows = _current_document(document)
    data = _jsonl_export_bytes(rows)
    _assert_no_sidecars(document.path)
    current, _rows_again = _current_document(document)
    if current != original:
        raise WorkspaceConflict("The database changed while its JSONL export was prepared")
    write_verified_exclusive(target, data)
    _assert_no_sidecars(document.path)
    return target


# Signature: OpenAI-Codex_store36
