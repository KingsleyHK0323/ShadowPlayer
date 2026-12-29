# OpenAI-Codex_EditorExactU
"""Safe local file operations for explicitly selected learning workspaces. OpenAI-Codex_beta_workspace."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import difflib
import hashlib
from heapq import nsmallest
import json
from math import isfinite
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time
import uuid

from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive
from shadowplayer_worker.workspace.exclusive_move import rename_no_replace


MAX_DATA_BYTES = 4 * 1024 * 1024
# OpenAI-Codex_SourceCode02: Count the outer array or object as depth one.
MAX_DOCUMENT_JSON_DEPTH = 64
MAX_FOLDER_BYTES = 64 * 1024 * 1024
MAX_SCAN_ENTRIES = 20_000
_MAX_RECOVERY_DEPTH = 64
MAX_STATS_FILES = 500
MAX_STATS_BYTES = 16 * 1024 * 1024
MAX_PACKAGE_BYTES = 2 * 1024 * 1024
# OpenAI-Codex_StudioReserve56: Studio storage is owned by its repository.
INTERNAL_DIRECTORIES = {".shadowplayer-backups", ".shadowplayer-trash", ".shadowplayer-studio"}
EDITABLE_SUFFIXES = {".json", ".jsonl"}
TRANSFER_SUFFIXES = EDITABLE_SUFFIXES | {".zip", ".sqlite3"}
TRASH_SCHEMA = "shadowplayer-workspace-trash/1"
TRASH_BATCH_SCHEMA = "shadowplayer-workspace-trash/2"
_SENSITIVE_SUFFIXES = {".env", ".pem", ".key", ".p12", ".pfx", ".pkcs8"}
_SENSITIVE_TOKENS = {
    "apikey", "auth", "credential", "credentials", "password", "passwd",
    "privatekey", "secret", "secrets", "token",
}
_STAGING_PREFIXES = (".shadowplayer-transfer-", ".shadowplayer-batch-")
_TEMPORAL_UNSET = object()


class WorkspaceError(ValueError):
    """The requested workspace operation is invalid or outside its root."""


class DocumentTooLarge(WorkspaceError):
    """The encoded document exceeds the workspace save limit."""


class WorkspaceScanCancelled(Exception):
    """A cooperative scan was cancelled before publication."""


# OpenAI-Codex_SourceCode03
class WorkspaceConflict(WorkspaceError):
    """A file changed after it was opened and must not be overwritten."""


# OpenAI-Codex_SourceCode02
class ExportRollbackIncomplete(WorkspaceConflict):
    """An export stopped with staging or published copies that must be reviewed."""

    def __init__(self, staging_directory: Path):
        self.staging_directory = staging_directory
        super().__init__(
            f"Export stopped; check the destination and staging directory at {staging_directory} "
            "because rollback was incomplete"
        )


@dataclass(frozen=True)
class WorkspaceEntry:
    relative: str
    path: Path
    is_directory: bool
    size: int
    modified_ns: int


@dataclass(frozen=True)
class WorkspaceListing:
    entries: tuple[WorkspaceEntry, ...]
    skipped_links: int
    truncated: bool
    skipped_sensitive: int = 0


@dataclass(frozen=True)
class DocumentSnapshot:
    sha256: str
    size: int
    modified_ns: int
    file_id: int


@dataclass(frozen=True)
class WorkspaceDocument:
    root: Path
    path: Path
    text: str
    snapshot: DocumentSnapshot
    utf8_bom: bool
    newline: str
    backup_path: Path | None = None


@dataclass(frozen=True)
class ValidationIssue:
    line: int
    column: int
    message: str


@dataclass(frozen=True)
class TransferFileSnapshot:
    relative: str
    snapshot: DocumentSnapshot | None
    is_directory: bool = False


@dataclass(frozen=True)
class TransferItemPlan:
    source: Path
    name: str
    is_directory: bool
    files: tuple[TransferFileSnapshot, ...]


@dataclass(frozen=True)
class WorkspaceTransferPlan:
    root: Path
    destination: Path
    items: tuple[TransferItemPlan, ...]
    total_files: int
    total_bytes: int


@dataclass(frozen=True)
class _ExportSourceSnapshot:
    parent_identity: tuple[int, ...]
    stamp: tuple[int, ...]
    entries: tuple[tuple[Path, tuple[int, ...]], ...]


@dataclass(frozen=True)
class WorkspaceExportPlan:
    root: Path
    destination: Path
    items: tuple[TransferItemPlan, ...]
    total_files: int
    total_bytes: int
    root_identity: tuple[int, ...]
    destination_identity: tuple[int, ...]
    source_snapshots: tuple[_ExportSourceSnapshot, ...]

    @property
    def targets(self) -> tuple[Path, ...]:
        return tuple(self.destination / item.name for item in self.items)


def normalize_root(path: str | os.PathLike[str]) -> Path:
    """Resolve an explicitly selected existing directory."""
    try:
        selected = Path(path).expanduser()
        _reject_internal(selected)
        if sys.platform.startswith("linux"):
            from shadowplayer_worker.privacy.linux_storage import require_local_path

            if any(part == ".." for part in selected.parts):
                raise ValueError("Parent traversal is not allowed in a workspace root")
            require_local_path(Path(os.path.abspath(selected)))
        root = selected.resolve(strict=True)
        _reject_internal(root)
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        raise WorkspaceError("Select an existing local workspace folder") from error
    if not root.is_dir():
        raise WorkspaceError("The selected workspace is not a folder")
    return root


def _is_reparse_point(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return _stat_is_reparse_point(info)


def _stat_is_reparse_point(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & reparse_flag)


def _inside(root: Path, candidate: Path) -> bool:
    try:
        common = os.path.commonpath((os.path.normcase(str(root)), os.path.normcase(str(candidate))))
    except ValueError:
        return False
    return common == os.path.normcase(str(root))


# OpenAI-Codex
def _windows_short_path(path: Path) -> Path | None:
    """Return the selected root's Windows short spelling when available."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_short_path_name = kernel32.GetShortPathNameW
        get_short_path_name.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
        get_short_path_name.restype = ctypes.c_uint32
        buffer = ctypes.create_unicode_buffer(32768)
        length = get_short_path_name(str(path), buffer, len(buffer))
    except (AttributeError, OSError, TypeError, ValueError):
        return None
    if length == 0 or length >= len(buffer):
        return None
    return Path(buffer.value)


def _windows_short_components(path: Path) -> tuple[str, ...] | None:
    """Return authenticated short spellings for each selected-root component."""
    if os.name != "nt" or not path.drive or path.drive.startswith("\\\\"):
        return None
    components = [path.anchor]
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        short_path = _windows_short_path(current)
        if short_path is None:
            return None
        components.append(short_path.name)
    return tuple(components)


def _relative_to_selected_root(root: Path, candidate: Path) -> Path | None:
    """Match long or confirmed short root components without resolving candidate links."""
    if _inside(root, candidate):
        return Path(os.path.relpath(candidate, root))
    root_parts = root.parts
    candidate_parts = candidate.parts
    if len(candidate_parts) < len(root_parts):
        return None
    if os.path.normcase(root_parts[0]) != os.path.normcase(candidate_parts[0]):
        return None
    short_components = _windows_short_components(root)
    if short_components is None or len(short_components) != len(root_parts):
        return None
    for index in range(1, len(root_parts)):
        actual = os.path.normcase(candidate_parts[index])
        long_name = os.path.normcase(root_parts[index])
        short_name = os.path.normcase(short_components[index])
        if actual not in (long_name, short_name):
            return None
    suffix = candidate_parts[len(root_parts):]
    return Path(*suffix) if suffix else Path(".")


def resolve_in_root(
    root: str | os.PathLike[str],
    path: str | os.PathLike[str],
    *,
    allow_missing: bool = False,
) -> Path:
    """Resolve a path beneath a chosen root and reject traversal or reparse links."""
    canonical_root = normalize_root(root)
    raw = Path(path).expanduser()
    if any(part == ".." for part in raw.parts):
        raise WorkspaceError("Parent traversal is not allowed in a workspace path")
    if not raw.is_absolute():
        raw = canonical_root / raw
    raw_absolute = Path(os.path.abspath(raw))
    root_absolute = Path(os.path.abspath(canonical_root))
    relative = _relative_to_selected_root(root_absolute, raw_absolute)
    if relative is None:
        raise WorkspaceError("The path is outside the selected workspace")
    if sys.platform.startswith("linux"):
        from shadowplayer_worker.privacy.linux_storage import require_local_path

        try:
            require_local_path(raw_absolute)
        except (OSError, TypeError, ValueError) as error:
            raise WorkspaceError("The workspace path is not on a verified local filesystem") from error

    current = root_absolute
    for part in (() if str(relative) == "." else relative.parts):
        current = current / part
        if _is_reparse_point(current):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")

    try:
        resolved = raw_absolute.resolve(strict=not allow_missing)
    except (OSError, RuntimeError) as error:
        raise WorkspaceError("The workspace path could not be resolved") from error
    if not _inside(root_absolute, resolved):
        raise WorkspaceError("The resolved path is outside the selected workspace")
    if not allow_missing and not resolved.exists():
        raise FileNotFoundError(resolved)
    return resolved


def _reject_internal(path: Path) -> None:
    if any(part.casefold() in INTERNAL_DIRECTORIES for part in path.parts):
        raise WorkspaceError("ShadowPlayer recovery folders cannot be changed directly")


def _validate_name(name: str) -> str:
    if not isinstance(name, str):
        raise WorkspaceError("Enter a file or folder name")
    name = name.strip()
    if (not name or name in {".", ".."} or "/" in name or "\\" in name
            or ":" in name or "\0" in name or name.casefold() in INTERNAL_DIRECTORIES):
        raise WorkspaceError("Use a single valid name without a path or reserved recovery folder")
    if name.endswith((".", " ")):
        raise WorkspaceError("Names cannot end with a dot or space")
    if name.casefold().startswith(_STAGING_PREFIXES):
        raise WorkspaceError("ShadowPlayer transfer staging names are reserved")
    _reject_sensitive_name(name)
    return name


def _is_sensitive_name(name: str) -> bool:
    candidate = name.casefold()
    if candidate in {".env", ".ssh", ".aws", ".azure", ".gnupg"}:
        return True
    if candidate.startswith(".env.") or Path(candidate).suffix in _SENSITIVE_SUFFIXES:
        return True
    tokens = set(re.findall(r"[a-z0-9]+", candidate))
    return bool(tokens & _SENSITIVE_TOKENS)


def _reject_sensitive_name(name: str) -> None:
    if _is_sensitive_name(name):
        raise WorkspaceError("Credential, secret, and private-key files are blocked in this workspace")


def _reject_sensitive_relative(path: Path) -> None:
    for part in path.parts:
        _reject_sensitive_name(part)


def _load_learning_package(path: Path, data: bytes | None = None):
    """Validate one stable archive payload through the versioned package router."""
    from shadowplayer_worker.learning.learning_package import load_learning_project_bytes
    if data is None:
        with path.open("rb") as stream:
            data = stream.read(MAX_PACKAGE_BYTES + 1)
    if type(data) is not bytes or len(data) > MAX_PACKAGE_BYTES:
        raise WorkspaceError("Learning ZIP files larger than 2 MiB are not supported")
    return load_learning_project_bytes(data)


def _validate_transfer_file(path: Path, data: bytes | None = None) -> tuple[bytes, DocumentSnapshot]:
    """Read one allowlisted learning file and reject secrets or unsupported payloads."""
    _reject_sensitive_name(path.name)
    _assert_not_sqlite_sidecar(path)
    if path.suffix.casefold() not in TRANSFER_SUFFIXES:
        raise WorkspaceError("Only JSON, JSONL, SQLite, and validated Signal Catch ZIP files can be transferred")
    payload, snapshot = _read_stable(path)
    if data is not None and payload != data:
        raise WorkspaceConflict("The source file changed while the transfer was being prepared")
    if path.suffix.casefold() == ".zip":
        _load_learning_package(path, payload)
        _current, after = _read_stable(path)
        if after != snapshot:
            raise WorkspaceConflict("The learning ZIP changed while it was being checked")
    elif path.suffix.casefold() == ".sqlite3":
        from shadowplayer_worker.workspace import learning_workspace_store as store
        store.validate_database_path(path)
        current, after = _read_stable(path)
        if current != payload or after != snapshot:
            raise WorkspaceConflict("The SQLite database changed while the transfer was being checked")
    else:
        try:
            payload.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise WorkspaceError("Learning data files must use UTF-8 encoding") from error
    return payload, snapshot


def _assert_data_file(path: Path) -> None:
    if path.suffix.casefold() not in EDITABLE_SUFFIXES:
        raise WorkspaceError("Only JSON and JSONL files can be opened or imported")
    _reject_sensitive_name(path.name)


def _file_snapshot(data: bytes, info: os.stat_result) -> DocumentSnapshot:
    return DocumentSnapshot(
        hashlib.sha256(data).hexdigest(), len(data), info.st_mtime_ns, int(getattr(info, "st_ino", 0)),
    )


def _read_stable(path: Path) -> tuple[bytes, DocumentSnapshot]:
    if _is_reparse_point(path):
        raise WorkspaceError("Symbolic links and directory junctions are not allowed")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode):
        raise WorkspaceError("Only regular files are supported")
    if before.st_size > MAX_DATA_BYTES:
        raise WorkspaceError(f"Files larger than {MAX_DATA_BYTES // (1024 * 1024)} MiB cannot be edited")
    with path.open("rb") as stream:
        data = stream.read(MAX_DATA_BYTES + 1)
    after = path.stat()
    if len(data) > MAX_DATA_BYTES:
        raise WorkspaceError(f"Files larger than {MAX_DATA_BYTES // (1024 * 1024)} MiB cannot be edited")
    snapshot = _file_snapshot(data, after)
    before_snapshot = _file_snapshot(data, before)
    if before_snapshot != snapshot:
        raise WorkspaceConflict("The file changed while it was being read")
    return data, snapshot


def open_document(root: str | os.PathLike[str], path: str | os.PathLike[str]) -> WorkspaceDocument:
    """Read a bounded UTF-8 JSON or JSONL file without changing it."""
    canonical_root = normalize_root(root)
    candidate = resolve_in_root(canonical_root, path)
    _reject_internal(candidate.relative_to(canonical_root))
    _assert_data_file(candidate)
    data, snapshot = _read_stable(candidate)
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        text = data.decode("utf-8-sig" if bom else "utf-8")
    except UnicodeDecodeError as error:
        raise WorkspaceError("The file is not valid UTF-8") from error
    newline = "\r\n" if "\r\n" in text else "\r" if "\r" in text else "\n"
    return WorkspaceDocument(canonical_root, candidate, text, snapshot, bom, newline)


def _encode_document(text: str, newline: str, bom: bool) -> bytes:
    normalized = normalize_newlines(text)
    if newline != "\n":
        normalized = normalized.replace("\n", newline)
    return _encode_exact_document(normalized, bom)


def _encode_exact_document(text: str, bom: bool) -> bytes:
    prefix = b"\xef\xbb\xbf" if bom else b""
    data = prefix + text.encode("utf-8")
    if len(data) > MAX_DATA_BYTES:
        raise DocumentTooLarge(f"Files larger than {MAX_DATA_BYTES // (1024 * 1024)} MiB cannot be saved")
    return data


def _mixed_newlines(text: str) -> bool:
    pairs = text.count("\r\n")
    return sum((pairs > 0, text.count("\r") > pairs, text.count("\n") > pairs)) > 1


def _encode_for_document(document: WorkspaceDocument, text: str, preserve_mixed: bool) -> bytes:
    # Legacy editors normalize newlines. The native editor supplies a full draft
    # with original line endings, which must remain intact for mixed documents.
    if preserve_mixed and (_mixed_newlines(document.text) or _mixed_newlines(text)):
        return _encode_exact_document(text, document.utf8_bom)
    return _encode_document(text, document.newline, document.utf8_bom)


def ensure_formatted_document_fits(
    document: WorkspaceDocument, text: str, *, preserve_mixed: bool = False,
) -> None:
    """Check the exact bytes that the selected save mode would write."""
    _encode_for_document(document, text, preserve_mixed)


def normalize_newlines(text: str) -> str:
    """Compare editor text without treating platform newline normalization as an edit."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _write_exclusive(path: Path, data: bytes) -> None:
    write_verified_exclusive(path, data)


def _staged_file_identity(path: Path) -> tuple[int, int]:
    if _is_reparse_point(path):
        raise WorkspaceError("The staged file is not a regular app file")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise WorkspaceError("The staged file is not a regular app file")
    return info.st_dev, info.st_ino


def _remove_owned_stage(path: Path, identity: tuple[int, int] | None) -> None:
    if identity is None:
        return
    try:
        current = path.lstat()
        if (not _is_reparse_point(path) and stat.S_ISREG(current.st_mode)
                and (current.st_dev, current.st_ino) == identity):
            path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def _internal_directory(root: Path, name: str) -> Path:
    directory = resolve_in_root(root, root / name, allow_missing=True)
    if directory.exists():
        if not directory.is_dir():
            raise WorkspaceError(f"The recovery path {name} is not a folder")
    else:
        directory.mkdir()
    return directory


def save_document(
    root: str | os.PathLike[str], document: WorkspaceDocument, text: str, *,
    preserve_mixed: bool = False,
) -> WorkspaceDocument:
    """Save after an optimistic concurrency check, keeping a recoverable original."""
    canonical_root = normalize_root(root)
    if document.root != canonical_root:
        raise WorkspaceError("The open document belongs to another selected workspace")
    target = resolve_in_root(canonical_root, document.path)
    _reject_internal(target.relative_to(canonical_root))
    _assert_data_file(target)
    current, snapshot = _read_stable(target)
    if snapshot != document.snapshot:
        raise WorkspaceConflict("The file changed outside ShadowPlayer; reload it before saving")
    if normalize_newlines(text) == normalize_newlines(document.text):
        return document
    replacement = _encode_for_document(document, text, preserve_mixed)
    if replacement == current:
        return document

    backup_dir = _internal_directory(canonical_root, ".shadowplayer-backups")
    backup_path = backup_dir / f"{time.time_ns()}-{uuid.uuid4().hex}-{target.name}.bak"
    _write_exclusive(backup_path, current)

    temporary = target.parent / f".shadowplayer-save-{uuid.uuid4().hex}.tmp"
    temporary_identity = None
    try:
        _write_exclusive(temporary, replacement)
        temporary_identity = _staged_file_identity(temporary)
        if temporary.read_bytes() != replacement:
            raise WorkspaceConflict("The staged document changed before save; the original was not replaced")
        latest_identity = _staged_file_identity(temporary)
        if latest_identity != temporary_identity:
            raise WorkspaceConflict("The staged document changed before save; the original was not replaced")
        latest, latest_snapshot = _read_stable(target)
        if latest_snapshot != snapshot or latest != current:
            raise WorkspaceConflict("The file changed during save; the original was not replaced")
        os.replace(temporary, target)
        temporary_identity = None
    finally:
        _remove_owned_stage(temporary, temporary_identity)

    saved = open_document(canonical_root, target)
    if preserve_mixed and (saved.snapshot.sha256 != hashlib.sha256(replacement).hexdigest()
                           or saved.text != replacement.decode("utf-8-sig" if document.utf8_bom else "utf-8")):
        raise WorkspaceConflict("The saved document changed before it could be verified")
    return WorkspaceDocument(
        saved.root, saved.path, saved.text, saved.snapshot,
        saved.utf8_bom, saved.newline, backup_path,
    )


# OpenAI-Codex_SourceCode05
class _DocumentJSONError(ValueError):
    """A fixed diagnostic for a JSON value rejected by the workspace parser."""


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DocumentJSONError("JSON object contains a duplicate key")
        result[key] = value
    return result


def _reject_nonfinite_json(_token):
    raise _DocumentJSONError("Non-finite JSON numbers are not supported")


def _check_document_json_depth(text: str) -> None:
    """Bound container nesting before delegating JSON syntax checks to the decoder."""
    closers: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            if len(closers) == MAX_DOCUMENT_JSON_DEPTH:
                raise _DocumentJSONError("JSON nesting exceeds the supported depth")
            closers.append("]" if char == "[" else "}")
        elif char in "]}":
            if not closers or char != closers.pop():
                return  # The decoder reports the mismatched delimiter as a syntax error.


def _load_document_json(text: str, *, for_format: bool = False):
    _check_document_json_depth(text)

    def parse_float(token):
        value = float(token)
        if not isfinite(value):
            _reject_nonfinite_json(token)
        if for_format:
            try:
                # The JSON encoder writes the float's repr, which must preserve the original value.
                exact = Decimal(token) == Decimal(repr(value))
            except InvalidOperation:
                exact = False
            if not exact:
                raise _DocumentJSONError("A JSON number would lose precision during formatting")
        return value

    try:
        return json.loads(
            text, object_pairs_hook=_unique_json_object,
            parse_constant=_reject_nonfinite_json, parse_float=parse_float,
        )
    except (json.JSONDecodeError, _DocumentJSONError):
        raise
    except RecursionError:
        raise _DocumentJSONError("JSON nesting exceeds the supported depth") from None
    except ValueError:
        raise _DocumentJSONError("A JSON number exceeds the supported limits") from None


def _jsonl_rows(text: str):
    for row in normalize_newlines(text).split("\n"):
        yield row, not row.strip(" \t")


def _validate_json_value(text: str, record_line: int | None = None):
    try:
        return _load_document_json(text), None
    except json.JSONDecodeError as error:
        line = error.lineno if record_line is None else record_line
        return None, ValidationIssue(line, error.colno, "Invalid JSON syntax")
    except _DocumentJSONError as error:
        # Decoder hooks have no token offset. Report the start of the document or record.
        return None, ValidationIssue(1 if record_line is None else record_line, 1, str(error))


def _inspect_document(text: str, suffix: str) -> tuple[tuple[ValidationIssue, ...], int]:
    if suffix == ".json":
        value, issue = _validate_json_value(normalize_newlines(text))
        if issue is not None:
            return (issue,), 0
        return (), len(value) if isinstance(value, list) else 1
    if suffix != ".jsonl":
        raise WorkspaceError("Choose a JSON or JSONL document")
    issues = []
    record_count = 0
    for line_number, (row, blank) in enumerate(_jsonl_rows(text), 1):
        if blank:
            continue
        record_count += 1
        _, issue = _validate_json_value(row, line_number)
        if issue is not None:
            issues.append(issue)
    return tuple(issues), record_count


def validate_document_text(text: str, suffix: str) -> tuple[ValidationIssue, ...]:
    """Return JSON or per-line JSONL errors without hiding malformed rows."""
    issues, _ = _inspect_document(text, suffix.casefold())
    return issues


# OpenAI-Codex_SourceCode05
def _append_formatted_bytes(output: bytearray, chunk: str, *, errors: str = "strict") -> None:
    remaining = MAX_DATA_BYTES - len(output)
    if len(chunk) <= remaining:
        try:
            payload = chunk.encode("utf-8", errors=errors)
        except UnicodeEncodeError:
            raise WorkspaceError("Formatted text is not valid UTF-8") from None
        if len(payload) <= remaining:
            output.extend(payload)
            return
    raise WorkspaceError("Formatted text exceeds the workspace file size limit")


def _append_json_value(output: bytearray, text: str, *, indent=None, separators=None) -> None:
    value = _load_document_json(text, for_format=True)
    encoder = json.JSONEncoder(
        ensure_ascii=False, allow_nan=False, indent=indent, separators=separators,
    )
    try:
        for chunk in encoder.iterencode(value):
            # Preserve isolated surrogate escapes without sending invalid Unicode to Tk.
            _append_formatted_bytes(output, chunk, errors="backslashreplace")
    except WorkspaceError:
        raise
    except (ValueError, RecursionError):
        raise _DocumentJSONError("The JSON value exceeds the formatting limits") from None


def format_document_text(text: str, suffix: str) -> str:
    """Format JSON or JSONL within the workspace's UTF-8 byte limit."""
    suffix = suffix.casefold()
    trailing_newline = text.endswith(("\n", "\r"))
    output = bytearray()
    if suffix == ".json":
        try:
            _append_json_value(output, normalize_newlines(text), indent=2)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON syntax at line {error.lineno}, column {error.colno}") from None
    elif suffix == ".jsonl":
        for index, (row, blank) in enumerate(_jsonl_rows(text)):
            if index:
                _append_formatted_bytes(output, "\n")
            if blank:
                _append_formatted_bytes(output, row)
                continue
            row_start = len(output)
            try:
                _append_json_value(output, row, separators=(",", ":"))
            except (json.JSONDecodeError, _DocumentJSONError):
                del output[row_start:]
                _append_formatted_bytes(output, row)
    else:
        raise WorkspaceError("Choose a JSON or JSONL document")
    if trailing_newline and not output.endswith(b"\n"):
        _append_formatted_bytes(output, "\n")
    return output.decode("utf-8")


def create_file(
    root: str | os.PathLike[str], folder: str | os.PathLike[str], name: str, text: str = "",
) -> Path:
    canonical_root = normalize_root(root)
    parent = resolve_in_root(canonical_root, folder)
    if not parent.is_dir():
        raise WorkspaceError("Choose a destination folder")
    safe_name = _validate_name(name)
    target = resolve_in_root(canonical_root, parent / safe_name, allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    _assert_data_file(target)
    _write_exclusive(target, _encode_document(text, "\n", False))
    return target


def create_folder(root: str | os.PathLike[str], folder: str | os.PathLike[str], name: str) -> Path:
    canonical_root = normalize_root(root)
    parent = resolve_in_root(canonical_root, folder)
    if not parent.is_dir():
        raise WorkspaceError("Choose a destination folder")
    target = resolve_in_root(canonical_root, parent / _validate_name(name), allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    target.mkdir()
    return target


def _safe_entry(root: Path, path: str | os.PathLike[str]) -> Path:
    candidate = resolve_in_root(root, path)
    if candidate == root:
        raise WorkspaceError("The workspace root itself cannot be changed")
    _reject_internal(candidate.relative_to(root))
    _reject_sensitive_relative(candidate.relative_to(root))
    return candidate


def _store_api():
    from shadowplayer_worker.workspace import learning_workspace_store as store
    return store


def _assert_no_sqlite_sidecars(database_path: Path) -> None:
    _store_api()._assert_no_sidecars(Path(database_path))


def _assert_not_sqlite_sidecar(path: Path) -> None:
    folded = Path(path).name.casefold()
    if any(folded.endswith(f".sqlite3{suffix}") for suffix in ("-wal", "-shm", "-journal")):
        raise WorkspaceConflict("SQLite WAL, shared-memory, and journal sidecar files cannot be moved or transferred alone")
    if Path(path).suffix.casefold() == ".sqlite3":
        _assert_no_sqlite_sidecars(Path(path))


def _assert_tree_has_no_links(path: Path) -> None:
    _reject_internal(Path(path.name))
    if _is_reparse_point(path):
        raise WorkspaceError("Folders containing symbolic links or junctions cannot be moved")
    _reject_sensitive_name(path.name)
    _assert_not_sqlite_sidecar(path)
    if path.is_dir():
        with os.scandir(path) as entries:
            for entry in entries:
                child = Path(entry.path)
                if _is_reparse_point(child):
                    raise WorkspaceError("Folders containing symbolic links or junctions cannot be moved")
                _reject_internal(Path(child.name))
                _reject_sensitive_name(child.name)
                _assert_not_sqlite_sidecar(child)
                if entry.is_dir(follow_symlinks=False):
                    _assert_tree_has_no_links(child)


def _normalize_entry_paths(root: Path, paths, *, check_tree=True) -> tuple[Path, ...]:
    if isinstance(paths, (str, os.PathLike)):
        paths = (paths,)
    candidates = tuple(_safe_entry(root, path) for path in paths)
    if not candidates:
        raise WorkspaceError("Select at least one workspace item")
    normalized = [os.path.normcase(str(path)) for path in candidates]
    if len(set(normalized)) != len(normalized):
        raise WorkspaceError("The same workspace item cannot be selected more than once")
    candidate_paths = set(candidates)
    for path in candidates:
        if any(parent in candidate_paths for parent in path.parents if parent != root):
            raise WorkspaceError("Select a folder or its children, not both")
        if check_tree:
            _assert_tree_has_no_links(path)
    return candidates


# OpenAI-Codex_SourceCode02: Keep rollback ownership separate from destination exclusion.
def _transaction_stamp(path: Path) -> tuple[int, ...]:
    info = path.lstat()
    if (_stat_is_reparse_point(info) or not info.st_ino
            or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))):
        raise WorkspaceConflict("A transaction path is no longer an ordinary file or directory")
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_nlink, info.st_ctime_ns)


def _transaction_directory(path: Path) -> tuple[int, ...]:
    stamp = _transaction_stamp(path)
    if not stat.S_ISDIR(stamp[2]) or path.resolve(strict=True) != path:
        raise WorkspaceConflict("A transaction directory could not be verified")
    return stamp[:3]


class _RollbackUnavailable(WorkspaceConflict):
    """An item exceeded the bounded effort available for rollback verification."""


def _rollback_tree(
    path: Path, expected=None, *, verify_contents: bool, staged_copy=False,
) -> dict[Path, tuple]:
    """Capture bounded metadata, with hashes only for copies and recovery records."""
    parent = _transaction_directory(path.parent)
    root_stamp = _transaction_stamp(path)
    mounts = _recovery_nested_mounts(path) if stat.S_ISDIR(root_stamp[2]) else ()
    tree = {}
    remaining = MAX_FOLDER_BYTES

    def visit(relative, depth):
        nonlocal remaining
        if len(tree) >= MAX_SCAN_ENTRIES or depth > _MAX_RECOVERY_DEPTH:
            raise _RollbackUnavailable("A transaction tree exceeds the rollback scan limits")
        if relative in mounts:
            raise WorkspaceConflict("A transaction tree crosses a nested mount")
        entry = path / relative
        _reject_internal(Path(entry.name))
        _reject_sensitive_name(entry.name)
        before = _transaction_stamp(entry)
        if before[0] != root_stamp[0]:
            raise WorkspaceConflict("A transaction entry crossed filesystem boundaries")
        # A rename can change the top entry's ctime. Compare it during each
        # scan and retain it across rename for descendants only.
        signature = before if relative.parts else before[:-1]
        is_directory = stat.S_ISDIR(before[2])
        known = None
        if expected is not None:
            known = expected.get(relative)
            if known is None:
                raise WorkspaceConflict("A transaction tree contains an unrecognized entry")
            expected_signature, _digest = known
            if staged_copy and is_directory:
                # Directory timestamps changed as this transaction added children.
                signature_to_check = signature[:3]
                expected_signature = expected_signature[:3]
            else:
                signature_to_check = signature
            if signature_to_check != expected_signature:
                raise WorkspaceConflict("A transaction entry changed; its data was retained")
        digest = None
        if verify_contents and not is_directory:
            if before[3] > remaining:
                raise _RollbackUnavailable("A transaction tree exceeds the rollback byte limit")
            flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
                     | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(os.open(entry, flags), "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (not stat.S_ISREG(opened.st_mode)
                        or (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
                        != (before[0], before[1], before[3], before[4])):
                    raise WorkspaceConflict("A transaction file changed before it could be read")
                hasher = hashlib.sha256()
                unread = before[3]
                while unread:
                    chunk = stream.read(min(unread, 1024 * 1024))
                    if not chunk:
                        raise WorkspaceConflict("A transaction file changed while it was read")
                    hasher.update(chunk)
                    unread -= len(chunk)
                if stream.read(1):
                    raise WorkspaceConflict("A transaction file changed while it was read")
                digest = hasher.hexdigest()
            remaining -= before[3]
        if known is not None and digest != known[1]:
            raise WorkspaceConflict("A transaction file's contents changed")
        tree[relative] = (signature, digest)
        if is_directory:
            with os.scandir(entry) as children:
                for child in children:
                    visit(relative / child.name, depth + 1)
        if _transaction_stamp(entry) != before:
            raise WorkspaceConflict("A transaction entry changed while it was checked")

    visit(Path(), 0)
    if expected is not None and tree.keys() != expected.keys():
        raise WorkspaceConflict("A transaction tree is missing previously verified entries")
    if _transaction_stamp(path) != root_stamp or _transaction_directory(path.parent) != parent:
        raise WorkspaceConflict("A transaction directory changed while it was checked")
    return tree


def _snapshot_for_rollback(path: Path) -> dict[Path, tuple] | None:
    try:
        return _rollback_tree(path, verify_contents=False)
    except (PermissionError, _RollbackUnavailable):
        # A later failure cannot automatically move back an item whose
        # metadata could not be captured within the scan limits.
        return None


def _move_back(
    source: Path, destination: Path, tree, source_parent, destination_parent, *, verify_contents: bool,
) -> None:
    if (tree is None or _transaction_directory(source.parent) != source_parent
            or _transaction_directory(destination.parent) != destination_parent):
        raise WorkspaceConflict("A rollback entry or directory changed; its data was retained")
    _rollback_tree(source, tree, verify_contents=verify_contents)
    if (_transaction_directory(source.parent) != source_parent
            or _transaction_directory(destination.parent) != destination_parent):
        raise WorkspaceConflict("A rollback directory changed; its data was retained")
    rename_no_replace(source, destination)


def _remove_empty_transaction_directory(path: Path, identity) -> None:
    if _transaction_directory(path) != identity:
        raise WorkspaceConflict("A transaction directory changed; its data was retained")
    path.rmdir()

def plan_move_entries(
    root: str | os.PathLike[str], paths, destination_folder: str | os.PathLike[str],
) -> tuple[tuple[Path, Path], ...]:
    """Validate all move targets before changing any selected item."""
    canonical_root = normalize_root(root)
    sources = _normalize_entry_paths(canonical_root, paths)
    destination = resolve_in_root(canonical_root, destination_folder)
    if not destination.is_dir():
        raise WorkspaceError("Choose a destination folder inside the selected root")
    targets = []
    for source in sources:
        if source.is_dir() and (destination == source or source in destination.parents):
            raise WorkspaceError("A folder cannot be moved into itself or one of its children")
        target = resolve_in_root(canonical_root, destination / source.name, allow_missing=True)
        relative = target.relative_to(canonical_root)
        _reject_internal(relative)
        _reject_sensitive_relative(relative)
        _assert_not_sqlite_sidecar(target)
        targets.append(target)
    normalized_targets = [os.path.normcase(str(target)) for target in targets]
    if len(set(normalized_targets)) != len(normalized_targets):
        raise WorkspaceConflict("Two selected items would use the same destination name")
    source_set = {os.path.normcase(str(source)) for source in sources}
    for target, source in zip(targets, sources):
        if target.exists() and os.path.normcase(str(target)) not in source_set:
            raise FileExistsError(target)
    return tuple(zip(sources, targets))


def move_entries(
    root: str | os.PathLike[str], paths, destination_folder: str | os.PathLike[str],
) -> tuple[Path, ...]:
    """Move one or more entries through a staging folder and roll back on failure."""
    canonical_root = normalize_root(root)
    plan = plan_move_entries(canonical_root, paths, destination_folder)
    stage = canonical_root / f".shadowplayer-batch-{uuid.uuid4().hex}"
    stage.mkdir(mode=0o700)
    stage_identity = _transaction_directory(stage)
    staged = []
    committed = []
    try:
        for index, (source, target) in enumerate(plan):
            _assert_tree_has_no_links(source)
            _assert_not_sqlite_sidecar(target)
            slot = stage / f"item-{index:05d}"
            source_parent = _transaction_directory(source.parent)
            target_parent = _transaction_directory(target.parent)
            source_stamp = _transaction_stamp(source)
            tree = _snapshot_for_rollback(source)
            if (_transaction_stamp(source) != source_stamp
                    or _transaction_directory(source.parent) != source_parent
                    or _transaction_directory(stage) != stage_identity):
                raise WorkspaceConflict("A batch move directory changed")
            rename_no_replace(source, slot)
            staged.append((source, slot, target, tree, source_parent, target_parent))
        for source, slot, target, tree, source_parent, target_parent in staged:
            _assert_not_sqlite_sidecar(target)
            if (_transaction_directory(stage) != stage_identity
                    or _transaction_directory(target.parent) != target_parent):
                raise WorkspaceConflict("A batch move directory changed")
            if tree is not None:
                _rollback_tree(slot, tree, verify_contents=False)
            rename_no_replace(slot, target)
            committed.append((source, slot, target, tree, target_parent))
        _remove_empty_transaction_directory(stage, stage_identity)
    except Exception as error:
        unreturned = {slot for _source, slot, _target, _tree, _parent in committed}
        for _source, slot, target, tree, target_parent in reversed(committed):
            try:
                _move_back(target, slot, tree, target_parent, stage_identity, verify_contents=False)
            except (OSError, WorkspaceError):
                continue
            unreturned.remove(slot)
        for source, slot, _target, tree, source_parent, _target_parent in reversed(staged):
            if slot in unreturned:
                continue
            try:
                _move_back(slot, source, tree, stage_identity, source_parent, verify_contents=False)
            except (OSError, WorkspaceError):
                unreturned.add(slot)
        if not unreturned:
            try:
                _remove_empty_transaction_directory(stage, stage_identity)
            except (OSError, WorkspaceError):
                raise WorkspaceConflict(
                    f"Batch move stopped; its staging directory was retained at {stage}"
                ) from error
            raise
        raise WorkspaceConflict(
            f"Batch move stopped; check the original and destination paths and the staging directory at {stage}"
        ) from error
    return tuple(target for _source, target in plan)


# OpenAI-Codex_GuardedDocument: Bind the staged file to the reviewed snapshot.
def _guard_document_root(root: Path, token: str) -> None:
    stamp = _transaction_directory(root)
    identity = f"shadowplayer-native-root/1|{stamp[0]}|{stamp[1]}".encode("ascii")
    if hashlib.sha256(identity).hexdigest() != token:
        raise WorkspaceConflict("The workspace identity changed")


def _guard_document_file(path: Path, expected: DocumentSnapshot) -> tuple:
    stamp = _transaction_stamp(path)
    if not stat.S_ISREG(stamp[2]) or stamp[5] != 1 or stamp[1] != expected.file_id:
        raise WorkspaceConflict("The selected document identity changed")
    _data, snapshot = _read_stable(path)
    if snapshot != expected or _transaction_stamp(path) != stamp:
        raise WorkspaceConflict("The selected document changed")
    return stamp


def move_document_guarded(
    root: Path, source: Path, target: Path, *, expected: DocumentSnapshot,
    root_token: str, source_parent: tuple,
) -> Path:
    """Move one reviewed document through a private stage without replacing files."""
    if normalize_root(root) != root:
        raise WorkspaceConflict("The workspace path changed")
    _guard_document_root(root, root_token)
    source = _safe_entry(root, source)
    target = resolve_in_root(root, target, allow_missing=True)
    _reject_internal(target.relative_to(root))
    _reject_sensitive_relative(target.relative_to(root))
    _validate_name(target.name)
    if (source == target or source.suffix.casefold() not in EDITABLE_SUFFIXES
            or target.suffix != source.suffix or not isinstance(expected, DocumentSnapshot)):
        raise WorkspaceError("Choose a distinct document target with the original extension")
    if _transaction_directory(source.parent) != source_parent:
        raise WorkspaceConflict("The source directory changed")
    target_parent = _transaction_directory(target.parent)
    _guard_document_file(source, expected)
    if os.path.lexists(target):
        raise FileExistsError(target)

    stage = root / f".shadowplayer-batch-{uuid.uuid4().hex}"
    stage.mkdir(mode=0o700)
    stage_identity = _transaction_directory(stage)
    slot = stage / "document"
    staged = False
    committed = False
    staged_stamp = None

    def check_source_stage():
        _guard_document_root(root, root_token)
        if (_transaction_directory(source.parent) != source_parent
                or _transaction_directory(stage) != stage_identity):
            raise WorkspaceConflict("A document transaction directory changed")

    def check_directories():
        check_source_stage()
        if _transaction_directory(target.parent) != target_parent:
            raise WorkspaceConflict("The destination directory changed")

    try:
        check_directories()
        _guard_document_file(source, expected)
        rename_no_replace(source, slot)
        staged = True
        # Capture the actual moved entry before checking it against the review.
        # A replacement must be restored, never published as the reviewed file.
        staged_stamp = _transaction_stamp(slot)
        _guard_document_file(slot, expected)
        check_directories()
        if os.path.lexists(source):
            raise WorkspaceConflict("The source name changed during the move")
        if _transaction_stamp(slot) != staged_stamp:
            raise WorkspaceConflict("The staged document changed")
        rename_no_replace(slot, target)
        committed = True
    except BaseException as error:
        if staged and not committed:
            try:
                check_source_stage()
                if staged_stamp is None or _transaction_stamp(slot) != staged_stamp:
                    raise WorkspaceConflict("The staged entry changed")
                rename_no_replace(slot, source)
                staged = False
            except (OSError, ValueError):
                raise WorkspaceConflict(
                    f"Document move stopped; the staging directory was retained at {stage}"
                ) from error
        raise
    finally:
        # Never remove a file or a directory whose identity is no longer ours.
        if committed or not staged:
            try:
                _guard_document_root(root, root_token)
                _remove_empty_transaction_directory(stage, stage_identity)
            except (OSError, ValueError, RuntimeError):
                pass
    return target


def rename_entry(root: str | os.PathLike[str], path: str | os.PathLike[str], new_name: str) -> Path:
    canonical_root = normalize_root(root)
    source = _safe_entry(canonical_root, path)
    _assert_tree_has_no_links(source)
    target = resolve_in_root(canonical_root, source.parent / _validate_name(new_name), allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    _assert_not_sqlite_sidecar(target)
    if target == source:
        return source
    if target.exists():
        raise FileExistsError(target)
    rename_no_replace(source, target)
    return target


def move_entry(
    root: str | os.PathLike[str], path: str | os.PathLike[str], destination_folder: str | os.PathLike[str],
) -> Path:
    return move_entries(root, (path,), destination_folder)[0]


def _external_file(path: str | os.PathLike[str]) -> Path:
    _reject_nonlocal_path(path)
    candidate = Path(path)
    if not candidate.is_absolute():
        raise WorkspaceError("Choose an absolute local file path")
    absolute = Path(os.path.abspath(candidate))
    _reject_internal(absolute)
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if _is_reparse_point(current):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")
    return absolute


def _external_directory(path: str | os.PathLike[str]) -> Path:
    _reject_nonlocal_path(path)
    candidate = Path(path)
    if not candidate.is_absolute():
        raise WorkspaceError("Choose an absolute local folder path")
    absolute = Path(os.path.abspath(candidate))
    _reject_internal(absolute)
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if _is_reparse_point(current):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")
    resolved = absolute.resolve(strict=True)
    if not resolved.is_dir():
        raise WorkspaceError("Choose a folder")
    return resolved


def _reject_nonlocal_path(path: str | os.PathLike[str]) -> None:
    """Refuse network/device paths before pathlib performs any filesystem query."""
    try:
        from shadowplayer_worker.workspace.learning_workspace_drop import ensure_local_drop_path
        ensure_local_drop_path(path, platform="win32" if os.name == "nt" else "linux")
    except (TypeError, ValueError) as error:
        raise WorkspaceError(str(error)) from error


def _external_source(path: str | os.PathLike[str]) -> Path:
    _reject_nonlocal_path(path)
    candidate = Path(path)
    if not candidate.is_absolute():
        raise WorkspaceError("Choose an absolute local path")
    return _external_directory(candidate) if candidate.is_dir() else _external_file(candidate)


def _capture_transfer_tree(source: Path) -> tuple[tuple[TransferFileSnapshot, ...], int, int]:
    """Capture a bounded, allowlisted file tree before a copy operation."""
    nodes = []
    totals = [0, 0, 0]

    def visit(folder: Path, relative: PurePosixPath):
        _reject_sensitive_name(folder.name)
        try:
            children = sorted(folder.iterdir(), key=lambda item: item.name.casefold())
        except OSError as error:
            raise WorkspaceError("The selected folder could not be read") from error
        for child in children:
            if _is_reparse_point(child):
                raise WorkspaceError("Folders containing symbolic links or junctions cannot be transferred")
            name = _validate_name(child.name)
            _reject_sensitive_name(name)
            _assert_not_sqlite_sidecar(child)
            child_relative = relative / name
            totals[0] += 1
            if totals[0] > MAX_SCAN_ENTRIES:
                raise WorkspaceError("The folder contains too many entries for one operation")
            if child.is_dir():
                nodes.append(TransferFileSnapshot(child_relative.as_posix(), None, True))
                visit(child, child_relative)
                continue
            if not child.is_file():
                raise WorkspaceError("Only regular learning-data files and folders can be transferred")
            payload, snapshot = _validate_transfer_file(child)
            totals[1] += 1
            totals[2] += len(payload)
            if totals[1] > MAX_SCAN_ENTRIES or totals[2] > MAX_FOLDER_BYTES:
                raise WorkspaceError("The selected folder exceeds the learning-data transfer limits")
            nodes.append(TransferFileSnapshot(child_relative.as_posix(), snapshot, False))

    if source.is_dir():
        visit(source, PurePosixPath())
    else:
        _validate_name(source.name)
        payload, snapshot = _validate_transfer_file(source)
        totals[1] = 1
        totals[2] = len(payload)
        nodes.append(TransferFileSnapshot("", snapshot, False))
    return tuple(nodes), totals[1], totals[2]


def plan_import_entries(
    root: str | os.PathLike[str], sources, destination_folder: str | os.PathLike[str],
) -> WorkspaceTransferPlan:
    """Validate dropped/imported paths and all target names without writing files."""
    canonical_root = normalize_root(root)
    destination = resolve_in_root(canonical_root, destination_folder)
    if not destination.is_dir():
        raise WorkspaceError("Choose a destination folder inside the selected root")
    if isinstance(sources, (str, os.PathLike)):
        sources = (sources,)
    if not sources:
        raise WorkspaceError("Drop or select at least one JSON, JSONL, ZIP, or data folder")
    if len(sources) > 100:
        raise WorkspaceError("A single import is limited to 100 top-level items")

    items = []
    names = set()
    total_files = 0
    total_bytes = 0
    for raw_source in sources:
        source = _external_source(raw_source)
        name = _validate_name(source.name)
        _reject_sensitive_name(name)
        key = os.path.normcase(name)
        if key in names:
            raise WorkspaceConflict("Two imported items have the same destination name")
        names.add(key)
        if source.is_dir():
            if source == destination or source in destination.parents or destination in source.parents:
                raise WorkspaceError("A folder cannot be copied into itself, its parent, or one of its children")
        elif not source.is_file():
            raise WorkspaceError("Only regular files and folders can be imported")

        files, file_count, byte_count = _capture_transfer_tree(source)
        total_files += file_count
        total_bytes += byte_count
        if total_files > MAX_SCAN_ENTRIES or total_bytes > MAX_FOLDER_BYTES:
            raise WorkspaceError("The combined import exceeds the learning-data transfer limits")
        target = resolve_in_root(canonical_root, destination / name, allow_missing=True)
        _reject_internal(target.relative_to(canonical_root))
        _reject_sensitive_relative(target.relative_to(canonical_root))
        if target.suffix.casefold() == ".sqlite3":
            from shadowplayer_worker.workspace import learning_workspace_store as store
            store.validate_database_path(target, allow_missing=True)
        if target.exists():
            raise FileExistsError(target)
        items.append(TransferItemPlan(source, name, source.is_dir(), files))
    return WorkspaceTransferPlan(canonical_root, destination, tuple(items), total_files, total_bytes)


def _same_transfer_tree(source: Path, expected: tuple[TransferFileSnapshot, ...]) -> bool:
    current, _files, _bytes = _capture_transfer_tree(source)
    return current == expected


def _write_transfer_item(item: TransferItemPlan, target: Path, created: dict) -> None:
    if not _same_transfer_tree(item.source, item.files):
        raise WorkspaceConflict(f"The selected source changed after preflight: {item.source}")
    if item.is_directory:
        target.mkdir()
        created[Path()] = (_transaction_stamp(target)[:-1], None)
        for node in item.files:
            relative = Path(*PurePosixPath(node.relative).parts)
            destination = target / relative
            if _transaction_directory(destination.parent) != created[relative.parent][0][:3]:
                raise WorkspaceConflict("A staged copy directory changed")
            if node.is_directory:
                destination.mkdir()
                created[relative] = (_transaction_stamp(destination), None)
                continue
            source_file = item.source / relative
            payload, snapshot = _validate_transfer_file(source_file)
            if snapshot != node.snapshot:
                raise WorkspaceConflict(f"The selected source changed during import: {source_file}")
            _write_exclusive(destination, payload)
            created[relative] = (_transaction_stamp(destination), snapshot.sha256)
    else:
        payload, snapshot = _validate_transfer_file(item.source)
        if not item.files or snapshot != item.files[0].snapshot:
            raise WorkspaceConflict(f"The selected source changed during import: {item.source}")
        _write_exclusive(target, payload)
        created[Path()] = (_transaction_stamp(target)[:-1], snapshot.sha256)


def _rollback_transfer(stage, stage_identity, destination_identity, staged, committed):
    incomplete = False
    for slot, target, tree in reversed(committed):
        try:
            _move_back(target, slot, tree, destination_identity, stage_identity, verify_contents=True)
        except (OSError, WorkspaceError):
            incomplete = True
    if incomplete:
        raise WorkspaceConflict("One or more published items could not be safely moved back")
    if _transaction_directory(stage) != stage_identity:
        raise WorkspaceConflict("The transfer staging directory changed")
    if set(stage.iterdir()) != {slot for slot, _target, created in staged if created}:
        raise WorkspaceConflict("The transfer staging directory contains unrecognized entries")
    copies = [
        (slot, _rollback_tree(slot, created, verify_contents=True, staged_copy=True))
        for slot, _target, created in staged if created
    ]
    for slot, tree in copies:
        for relative in sorted(tree, key=lambda entry: len(entry.parts), reverse=True):
            entry = slot / relative
            stamp, digest = tree[relative]
            expected_parent = tree[relative.parent][0][:3] if relative.parts else stage_identity
            if _transaction_directory(entry.parent) != expected_parent:
                raise WorkspaceConflict("A staged copy directory changed")
            if digest is None:
                _remove_empty_transaction_directory(entry, stamp[:3])
            else:
                expected_stamp = stamp[:-1] if relative.parts else stamp
                _rollback_tree(entry, {Path(): (expected_stamp, digest)}, verify_contents=True)
                entry.unlink()
    _remove_empty_transaction_directory(stage, stage_identity)


def execute_import_plan(plan: WorkspaceTransferPlan) -> tuple[Path, ...]:
    """Copy a preflighted import as one staged transaction, refusing overwrites."""
    root = normalize_root(plan.root)
    destination = resolve_in_root(root, plan.destination)
    if not destination.is_dir():
        raise WorkspaceConflict("The import destination changed after preflight")
    targets = tuple(destination / item.name for item in plan.items)
    for target in targets:
        target = resolve_in_root(root, target, allow_missing=True)
        _reject_internal(target.relative_to(root))
        if target.suffix.casefold() == ".sqlite3":
            from shadowplayer_worker.workspace import learning_workspace_store as store
            store.validate_database_path(target, allow_missing=True)
        if target.exists():
            raise FileExistsError(target)

    stage = destination / f".shadowplayer-transfer-{uuid.uuid4().hex}"
    destination_identity = _transaction_directory(destination)
    stage.mkdir(mode=0o700)
    stage_identity = _transaction_directory(stage)
    staged = []
    committed = []
    try:
        for index, item in enumerate(plan.items):
            if _transaction_directory(stage) != stage_identity:
                raise WorkspaceConflict("The transfer staging directory changed")
            slot = stage / f"item-{index:05d}"
            created = {}
            staged.append((slot, destination / item.name, created))
            _write_transfer_item(item, slot, created)
        for item in plan.items:
            if not _same_transfer_tree(item.source, item.files):
                raise WorkspaceConflict(f"The selected source changed before import commit: {item.source}")
        for slot, target, created in staged:
            tree = _rollback_tree(slot, created, verify_contents=True, staged_copy=True)
            if (_transaction_directory(stage) != stage_identity
                    or _transaction_directory(destination) != destination_identity):
                raise WorkspaceConflict("A transfer directory changed before publication")
            rename_no_replace(slot, target)
            committed.append((slot, target, tree))
        for item, target in zip(plan.items, targets):
            for node in item.files:
                relative = PurePosixPath(node.relative)
                database_path = (
                    target if not item.is_directory
                    else target.joinpath(*relative.parts)
                )
                if not node.is_directory and database_path.suffix.casefold() == ".sqlite3":
                    from shadowplayer_worker.workspace import learning_workspace_store as store
                    store.validate_database_path(database_path)
        _remove_empty_transaction_directory(stage, stage_identity)
    except Exception as error:
        try:
            _rollback_transfer(stage, stage_identity, destination_identity, staged, committed)
        except (OSError, WorkspaceError):
            raise WorkspaceConflict(
                f"Import stopped; check the destination and staging directory at {stage} "
                "because rollback was incomplete"
            ) from error
        raise
    return targets


def import_entries(
    root: str | os.PathLike[str], sources, destination_folder: str | os.PathLike[str],
) -> tuple[Path, ...]:
    return execute_import_plan(plan_import_entries(root, sources, destination_folder))


def import_file(
    root: str | os.PathLike[str], source: str | os.PathLike[str], folder: str | os.PathLike[str],
) -> Path:
    return import_entries(root, (source,), folder)[0]


# OpenAI-Codex_SourceCode02: Bind the approved identities to the staged export.
def _export_source_snapshot(root: Path, source: Path) -> _ExportSourceSnapshot:
    if _safe_entry(root, source) != source:
        raise WorkspaceConflict("The reviewed export source path changed")
    parent_identity = _transaction_directory(source.parent)
    stamp = _transaction_stamp(source)
    # The ordinary transfer scan checks file contents. This binds empty
    # directories and source identities without reading another payload.
    tree = _rollback_tree(source, verify_contents=False)
    if _transaction_stamp(source) != stamp or _transaction_directory(source.parent) != parent_identity:
        raise WorkspaceConflict("The reviewed export source changed")
    entries = tuple((relative, tree[relative][0]) for relative in sorted(tree, key=Path.as_posix))
    return _ExportSourceSnapshot(parent_identity, stamp, entries)


def _verify_export_source(root: Path, item: TransferItemPlan, expected: _ExportSourceSnapshot) -> None:
    if (_export_source_snapshot(root, item.source) != expected
            or item.is_directory != stat.S_ISDIR(expected.stamp[2])):
        raise WorkspaceConflict("The reviewed export source changed")


def _verify_export_directories(plan: WorkspaceExportPlan) -> None:
    for path, expected, message in (
        (plan.root, plan.root_identity, "The export workspace root changed after preflight"),
        (plan.destination, plan.destination_identity, "The export destination changed after preflight"),
    ):
        try:
            current = _external_directory(path)
            matches = current == path and _transaction_directory(path) == expected
        except (OSError, WorkspaceError) as error:
            raise WorkspaceConflict(message) from error
        if not matches:
            raise WorkspaceConflict(message)
    if _inside(plan.root, plan.destination):
        raise WorkspaceError("Choose an export folder outside the selected workspace")


def _check_export_target(root: Path, destination: Path, source: Path, name: str, *, directory: bool) -> None:
    _validate_name(name)
    target = destination / name
    if directory:
        if name != source.name:
            raise WorkspaceError("Export must keep the selected folder name")
    elif target.suffix.casefold() != source.suffix.casefold():
        raise WorkspaceError("Export must keep the source learning-data file extension")
    _assert_not_sqlite_sidecar(target)
    try:
        target_info = target.lstat()
    except FileNotFoundError:
        pass
    else:
        if _stat_is_reparse_point(target_info):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")
        raise FileExistsError(target)
    if not directory and _store_api().validate_transfer_path(target, (root,)) != target:
        raise WorkspaceConflict("The reviewed export target changed")


def _plan_export(root, paths, destination_parent, *, filename=None) -> WorkspaceExportPlan:
    canonical_root = normalize_root(root)
    root_identity = _transaction_directory(canonical_root)
    destination = _external_directory(destination_parent)
    destination_identity = _transaction_directory(destination)
    if _inside(canonical_root, destination):
        raise WorkspaceError("Choose an export folder outside the selected workspace")
    sources = _normalize_entry_paths(canonical_root, paths, check_tree=False)
    items = []
    names = set()
    source_snapshots = []
    files_total = 0
    bytes_total = 0
    for source in sources:
        source_snapshot = _export_source_snapshot(canonical_root, source)
        directory = stat.S_ISDIR(source_snapshot.stamp[2])
        if filename is not None and directory:
            raise WorkspaceError("Choose a learning-data file to export")
        name = source.name if filename is None else filename
        key = os.path.normcase(name)
        if key in names:
            raise WorkspaceConflict("Two selected items have the same export name")
        names.add(key)
        _check_export_target(canonical_root, destination, source, name, directory=directory)
        files, count, size = _capture_transfer_tree(source)
        item = TransferItemPlan(source, name, directory, files)
        _verify_export_source(canonical_root, item, source_snapshot)
        files_total += count
        bytes_total += size
        if files_total > MAX_SCAN_ENTRIES or bytes_total > MAX_FOLDER_BYTES:
            raise WorkspaceError("The combined export exceeds the learning-data transfer limits")
        items.append(item)
        source_snapshots.append(source_snapshot)

    plan = WorkspaceExportPlan(
        canonical_root, destination, tuple(items), files_total, bytes_total,
        root_identity, destination_identity, tuple(source_snapshots),
    )
    _verify_export_directories(plan)
    return plan


def plan_export_entries(
    root: str | os.PathLike[str], paths, destination_parent: str | os.PathLike[str],
) -> WorkspaceExportPlan:
    """Validate selected workspace entries and export names without writing files."""
    return _plan_export(root, paths, destination_parent)


def plan_export_file(
    root: str | os.PathLike[str], source: str | os.PathLike[str], destination: str | os.PathLike[str],
) -> WorkspaceExportPlan:
    """Preflight one file copy under its exact, explicitly chosen output name."""
    target = _external_file(destination)
    return _plan_export(root, (source,), target.parent, filename=target.name)


def execute_export_plan(plan: WorkspaceExportPlan) -> tuple[Path, ...]:
    """Recheck a reviewed export and publish the verified copies without replacing anything."""
    if (type(plan) is not WorkspaceExportPlan or not plan.items
            or len(plan.items) != len(plan.source_snapshots)):
        raise WorkspaceError("A reviewed export plan is required")
    _verify_export_directories(plan)
    root = plan.root
    destination = plan.destination
    targets = plan.targets
    if len({os.path.normcase(str(target)) for target in targets}) != len(targets):
        raise WorkspaceConflict("Two selected items have the same export name")
    reviewed = tuple(zip(plan.items, plan.source_snapshots, targets, strict=True))
    for item, expected, _target in reviewed:
        _verify_export_source(root, item, expected)
        _check_export_target(root, destination, item.source, item.name, directory=item.is_directory)

    stage = destination / f".shadowplayer-transfer-{uuid.uuid4().hex}"
    _verify_export_directories(plan)
    stage.mkdir(mode=0o700)
    try:
        _verify_export_directories(plan)
        stage_identity = _transaction_directory(stage)
    except (OSError, WorkspaceError) as error:
        raise ExportRollbackIncomplete(stage) from error
    staged = []
    committed = []
    try:
        for index, (item, expected, target) in enumerate(reviewed):
            _verify_export_source(root, item, expected)
            _check_export_target(root, destination, item.source, item.name, directory=item.is_directory)
            _verify_export_directories(plan)
            if _transaction_directory(stage) != stage_identity:
                raise WorkspaceConflict("The transfer staging directory changed")
            slot = stage / f"item-{index:05d}"
            created = {}
            staged.append((slot, target, created))
            _write_transfer_item(item, slot, created)
        for item, expected, _target in reviewed:
            _verify_export_source(root, item, expected)
            if not _same_transfer_tree(item.source, item.files):
                raise WorkspaceConflict(f"The workspace source changed before export commit: {item.source}")
        for (slot, target, created), (item, expected, _target) in zip(staged, reviewed, strict=True):
            tree = _rollback_tree(slot, created, verify_contents=True, staged_copy=True)
            _verify_export_source(root, item, expected)
            _check_export_target(root, destination, item.source, item.name, directory=item.is_directory)
            _verify_export_directories(plan)
            if _transaction_directory(stage) != stage_identity:
                raise WorkspaceConflict("A transfer directory changed before publication")
            rename_no_replace(slot, target)
            committed.append((slot, target, tree))
            if _transaction_stamp(target)[:-1] != tree[Path()][0]:
                raise WorkspaceConflict("A published export entry changed; its data was retained")
        _verify_export_directories(plan)
        _remove_empty_transaction_directory(stage, stage_identity)
    except Exception as error:
        try:
            if _transaction_directory(destination) != plan.destination_identity:
                raise WorkspaceConflict("The export destination changed during rollback")
            _rollback_transfer(stage, stage_identity, plan.destination_identity, staged, committed)
        except (OSError, WorkspaceError):
            raise ExportRollbackIncomplete(stage) from error
        raise
    return targets


def export_entries(
    root: str | os.PathLike[str], paths, destination_parent: str | os.PathLike[str],
) -> tuple[Path, ...]:
    """Copy selected learning items to an explicit folder with preflight and rollback."""
    return execute_export_plan(plan_export_entries(root, paths, destination_parent))


def export_file(
    root: str | os.PathLike[str], source: str | os.PathLike[str], destination: str | os.PathLike[str],
) -> Path:
    return execute_export_plan(plan_export_file(root, source, destination))[0]


def import_folder(
    root: str | os.PathLike[str],
    source_folder: str | os.PathLike[str],
    destination_folder: str | os.PathLike[str],
) -> Path:
    return import_entries(root, (source_folder,), destination_folder)[0]


def export_folder(
    root: str | os.PathLike[str],
    source_folder: str | os.PathLike[str],
    destination_parent: str | os.PathLike[str],
) -> Path:
    source = _safe_entry(normalize_root(root), source_folder)
    if not source.is_dir():
        raise WorkspaceError("Choose a folder to export")
    return export_entries(root, (source,), destination_parent)[0]


def _trash_directory(root: Path) -> Path:
    return _internal_directory(root, ".shadowplayer-trash")


def has_recoverable_deletions(root: str | os.PathLike[str]) -> bool:
    canonical_root = normalize_root(root)
    trash = canonical_root / ".shadowplayer-trash"
    if not trash.exists():
        return False
    trash = resolve_in_root(canonical_root, trash)
    for item in trash.iterdir():
        if _is_reparse_point(item) or not item.is_dir():
            continue
        manifest = item / "restore.json"
        if _is_reparse_point(manifest) or not manifest.is_file():
            continue
        try:
            record = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            continue
        if isinstance(record, dict) and record.get("schema") == TRASH_SCHEMA and "stored_name" in record:
            return True
        if (isinstance(record, dict) and record.get("schema") == TRASH_BATCH_SCHEMA
                and isinstance(record.get("entries"), list) and record["entries"]):
            return True
    return False


# OpenAI-Codex_SourceCode05: Snapshot metadata for the Recovery confirmation and commit.
class RecoveryConflict(WorkspaceConflict):
    """The previously reviewed Recovery selection can no longer be verified."""


@dataclass(frozen=True)
class _RecoveryStamp:
    device: int
    inode: int
    mode: int
    size: int
    modified_ns: int
    changed_ns: int

    @property
    def identity(self):
        return self.device, self.inode, self.mode


def _recovery_stamp(path: Path) -> _RecoveryStamp:
    try:
        info = path.lstat()
    except OSError:
        raise RecoveryConflict("The selected recovery entries could not be checked") from None
    if _stat_is_reparse_point(info):
        raise RecoveryConflict("Folders containing symbolic links or junctions cannot be moved")
    if not (stat.S_ISDIR(info.st_mode)
            or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise RecoveryConflict("Only regular, singly linked files and folders can be moved to recovery")
    return _RecoveryStamp(
        info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
    )


def _recovery_nested_mounts(root: Path) -> frozenset[Path]:
    if not sys.platform.startswith("linux"):
        return frozenset()
    from shadowplayer_worker.privacy.linux_storage import _parse_mountinfo, _read_mountinfo

    try:
        mounts = _parse_mountinfo(_read_mountinfo())
    except (OSError, ValueError):
        raise RecoveryConflict("The selected recovery filesystem could not be verified") from None
    return frozenset(
        mount.mount_point.relative_to(root)
        for mount in mounts
        if mount.mount_point != root and mount.mount_point.is_relative_to(root)
    )


def _capture_recovery_item(root, relative, device, nested_mounts, limit):
    stamps = {}

    def visit(item, depth):
        if len(stamps) >= limit or depth > _MAX_RECOVERY_DEPTH:
            raise WorkspaceError("The selected folder exceeds the recovery scan limits")
        if item in nested_mounts:
            raise RecoveryConflict("A nested mount cannot be moved to recovery")
        _reject_internal(item)
        _reject_sensitive_name(item.name)
        path = root / item
        stamp = _recovery_stamp(path)
        if stamp.device != device:
            raise RecoveryConflict("A nested mount cannot be moved to recovery")
        _assert_not_sqlite_sidecar(path)
        stamps[item] = stamp
        if stat.S_ISDIR(stamp.mode):
            try:
                with os.scandir(path) as children:
                    for child in children:
                        visit(item / child.name, depth + 1)
            except OSError:
                raise RecoveryConflict("The selected recovery folders could not be checked") from None
            if _recovery_stamp(path) != stamp:
                raise RecoveryConflict("The selected recovery folder changed during its scan")

    if any(parent in nested_mounts for parent in relative.parents):
        raise RecoveryConflict("A nested mount cannot be moved to recovery")
    visit(relative, 0)
    return stamps


@dataclass
class RecoveryPlan:
    root: Path
    paths: tuple[Path, ...]
    root_identity: tuple[int, int, int]
    _trees: dict[Path, dict[Path, _RecoveryStamp]]

    def check_targets(self):
        if _recovery_stamp(self.root).identity != self.root_identity:
            raise RecoveryConflict("The selected recovery root changed identity")
        for relative, tree in self._trees.items():
            source = self.root / relative
            if (_safe_entry(self.root, source) != source
                    or _recovery_stamp(source) != tree[relative]):
                raise RecoveryConflict("A selected recovery entry changed after confirmation")

    def check_current(self, root, paths):
        try:
            current = plan_recovery(root, paths)
        except (OSError, ValueError):
            raise RecoveryConflict("The selected recovery entries could not be rechecked") from None
        if current != self:
            raise RecoveryConflict("The selected recovery entries changed after confirmation")

    def _save_tree(self, document):
        if document.root != self.root:
            raise RecoveryConflict("The approved save is outside the recovery selection")
        relative = document.path.relative_to(self.root)
        tree = next((self._trees[item] for item in (relative, *relative.parents)
                     if item in self._trees), None)
        if tree is None or relative not in tree or not stat.S_ISREG(tree[relative].mode):
            raise RecoveryConflict("The approved save is outside the recovery selection")
        return relative, tree

    def check_save_target(self, document):
        relative, tree = self._save_tree(document)
        for item in (relative, relative.parent):
            if item in tree and _recovery_stamp(self.root / item) != tree[item]:
                raise RecoveryConflict("The selected recovery entries changed before saving")

    def note_saved_document(self, document):
        """Accept just the explicitly saved replacement and its staging directory metadata."""
        relative, tree = self._save_tree(document)
        stamp = _recovery_stamp(document.path)
        snapshot = document.snapshot
        if (not stat.S_ISREG(stamp.mode)
                or stamp.device != self.root_identity[0]
                or (stamp.inode, stamp.size, stamp.modified_ns)
                != (snapshot.file_id, snapshot.size, snapshot.modified_ns)):
            raise RecoveryConflict("The saved recovery entry could not be verified")
        if relative.parent in tree:
            directory = _recovery_stamp(document.path.parent)
            if directory.identity != tree[relative.parent].identity:
                raise RecoveryConflict("The saved recovery directory changed identity")
            tree[relative.parent] = directory
        tree[relative] = stamp


def plan_recovery(root: str | os.PathLike[str], paths) -> RecoveryPlan:
    """Capture only the selected subtrees, without opening file contents."""
    canonical_root = normalize_root(root)
    root_stamp = _recovery_stamp(canonical_root)
    if not stat.S_ISDIR(root_stamp.mode):
        raise RecoveryConflict("The selected recovery root is no longer a directory")
    sources = _normalize_entry_paths(canonical_root, paths, check_tree=False)
    nested_mounts = _recovery_nested_mounts(canonical_root)
    remaining = MAX_SCAN_ENTRIES
    trees = {}
    for source in sources:
        relative = source.relative_to(canonical_root)
        stamps = _capture_recovery_item(canonical_root, relative, root_stamp.device,
                                        nested_mounts, remaining)
        remaining -= len(stamps)
        trees[relative] = stamps
    if _recovery_stamp(canonical_root).identity != root_stamp.identity:
        raise RecoveryConflict("The selected recovery root changed identity")
    return RecoveryPlan(canonical_root, sources, root_stamp.identity, trees)


def trash_entries(root: str | os.PathLike[str], paths, *, expected=None) -> tuple[Path, ...]:
    """Move selected entries into one recoverable bucket as a rollback-safe transaction."""
    if expected is None:
        plan = plan_recovery(root, paths)
    else:
        if type(expected) is not RecoveryPlan:
            raise ValueError("A reviewed recovery plan is required")
        expected.check_current(root, paths)
        plan = expected
    canonical_root, sources = plan.root, plan.paths
    nested_mounts = _recovery_nested_mounts(canonical_root)
    trash = _trash_directory(canonical_root)
    bucket = trash / uuid.uuid4().hex
    bucket.mkdir(mode=0o700)
    bucket_identity = _transaction_directory(bucket)
    manifest = bucket / "restore.json"
    entries = [
        {
            "original_relative": source.relative_to(canonical_root).as_posix(),
            "stored_name": f"entry-{index:05d}",
        }
        for index, source in enumerate(sources)
    ]
    moved = []
    try:
        for source, entry in zip(sources, entries):
            relative = source.relative_to(canonical_root)
            if (_recovery_stamp(canonical_root).identity != plan.root_identity
                    or _safe_entry(canonical_root, source) != source):
                raise RecoveryConflict("The selected recovery root or path changed")
            before_move = plan._trees[relative]
            if _capture_recovery_item(canonical_root, relative, plan.root_identity[0],
                                      nested_mounts, len(before_move)) != before_move:
                raise RecoveryConflict("The selected recovery entry changed before the move")
            stored = bucket / entry["stored_name"]
            source_parent = _transaction_directory(source.parent)
            tree = _snapshot_for_rollback(source)
            if (_transaction_directory(bucket) != bucket_identity
                    or _capture_recovery_item(canonical_root, relative, plan.root_identity[0],
                                              nested_mounts, len(before_move)) != before_move):
                raise RecoveryConflict("The selected recovery entry changed before the move")
            rename_no_replace(source, stored)
            moved.append((source, stored, entry, tree, source_parent))
        if len(entries) == 1:
            metadata = {
                "schema": TRASH_SCHEMA,
                "deleted_ns": time.time_ns(),
                "original_relative": entries[0]["original_relative"],
                "stored_name": entries[0]["stored_name"],
            }
        else:
            metadata = {
                "schema": TRASH_BATCH_SCHEMA,
                "deleted_ns": time.time_ns(),
                "entries": entries,
            }
        _write_exclusive(manifest, json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
    except Exception as error:
        incomplete = False
        remaining = []
        for source, stored, entry, tree, source_parent in reversed(moved):
            try:
                _move_back(stored, source, tree, bucket_identity, source_parent, verify_contents=False)
            except (OSError, WorkspaceError):
                incomplete = True
                try:
                    if tree is not None and _transaction_directory(bucket) == bucket_identity:
                        _rollback_tree(stored, tree, verify_contents=False)
                        remaining.append(entry)
                except (OSError, WorkspaceError):
                    continue
        if not incomplete:
            try:
                _remove_empty_transaction_directory(bucket, bucket_identity)
            except (OSError, WorkspaceError):
                incomplete = True
        if incomplete:
            if remaining:
                metadata = {
                    "schema": TRASH_BATCH_SCHEMA,
                    "deleted_ns": time.time_ns(),
                    "entries": list(reversed(remaining)),
                }
                try:
                    if _transaction_directory(bucket) == bucket_identity:
                        _write_exclusive(manifest, json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
                except (OSError, WorkspaceError):
                    # An independently created record remains untouched.
                    pass
            raise WorkspaceConflict(
                f"Recovery move stopped; check the original paths and the recovery bucket at {bucket}"
            ) from error
        raise
    return sources


def plan_trash_entries(root: str | os.PathLike[str], paths) -> tuple[Path, ...]:
    """Preflight all selected entries before a user confirms recoverable deletion."""
    return plan_recovery(root, paths).paths


def trash_entry(root: str | os.PathLike[str], path: str | os.PathLike[str]) -> Path:
    """Move one entry to an app-managed recovery folder; never permanently delete it."""
    return trash_entries(root, (path,))[0]


def _restore_entries_from_record(record: dict) -> tuple[tuple[Path, Path], ...]:
    if not isinstance(record, dict):
        raise WorkspaceError("The recovery record is invalid")
    if record.get("schema") == TRASH_SCHEMA:
        if not isinstance(record.get("original_relative"), str) or not isinstance(record.get("stored_name"), str):
            raise WorkspaceError("The recovery record is invalid")
        return ((Path(record["original_relative"]), Path(record["stored_name"])),)
    if record.get("schema") == TRASH_BATCH_SCHEMA and isinstance(record.get("entries"), list):
        if not record["entries"]:
            raise WorkspaceError("The recovery record contains no items")
        if any(
            not isinstance(entry, dict)
            or not isinstance(entry.get("original_relative"), str)
            or not isinstance(entry.get("stored_name"), str)
            for entry in record["entries"]
        ):
            raise WorkspaceError("The recovery record is invalid")
        entries = tuple(
            (Path(entry["original_relative"]), Path(entry["stored_name"]))
            for entry in record["entries"]
        )
        if len({str(stored).casefold() for _relative, stored in entries}) != len(entries):
            raise WorkspaceError("The recovery record contains duplicate stored items")
        if len({str(relative).casefold() for relative, _stored in entries}) != len(entries):
            raise WorkspaceError("The recovery record contains duplicate original paths")
        return entries
    raise WorkspaceError("The recovery record is unsupported")


def _recovery_bucket(root: Path, bucket_id: str) -> Path:
    if not isinstance(bucket_id, str) or not re.fullmatch(r"[0-9a-f]{32}", bucket_id):
        raise WorkspaceError("The recovery item identifier is invalid")
    trash = resolve_in_root(root, root / ".shadowplayer-trash")
    bucket = resolve_in_root(root, trash / bucket_id)
    if not bucket.is_dir():
        raise WorkspaceError("The selected recovery bucket is unavailable")
    return bucket


def list_recoverable_deletions(root: str | os.PathLike[str]) -> tuple[dict, ...]:
    """List recoverable data items without exposing internal storage paths."""
    canonical_root = normalize_root(root)
    trash = canonical_root / ".shadowplayer-trash"
    if not trash.exists():
        return ()
    trash = resolve_in_root(canonical_root, trash)
    result = []
    for bucket in trash.iterdir():
        if _is_reparse_point(bucket) or not bucket.is_dir():
            continue
        manifest = bucket / "restore.json"
        if _is_reparse_point(manifest) or not manifest.is_file():
            continue
        try:
            record = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or type(record.get("deleted_ns")) is not int:
                continue
            entries = _restore_entries_from_record(record)
            for relative_path, stored_name in entries:
                relative = PurePosixPath(relative_path.as_posix())
                if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                    continue
                if len(stored_name.parts) != 1 or stored_name.name in {".", ".."}:
                    continue
                stored = resolve_in_root(canonical_root, bucket / stored_name.name)
                _assert_tree_has_no_links(stored)
                result.append({
                    "bucket_id": bucket.name,
                    "relative_path": relative.as_posix(),
                    "name": relative.name,
                    "deleted_ns": record["deleted_ns"],
                    "is_directory": stored.is_dir(),
                })
        except (OSError, ValueError, TypeError, KeyError, WorkspaceError, UnicodeError):
            continue
    result.sort(key=lambda entry: (-entry["deleted_ns"], entry["relative_path"].casefold()))
    return tuple(result)


def _replace_recovery_manifest(path: Path, record: dict, *, expected_bytes: bytes | None = None) -> None:
    temporary = path.parent / f".restore-{uuid.uuid4().hex}.tmp"
    temporary_identity = None
    try:
        _write_exclusive(temporary, json.dumps(record, ensure_ascii=False).encode("utf-8"))
        temporary_identity = _staged_file_identity(temporary)
        if expected_bytes is not None:
            if _is_reparse_point(path):
                raise WorkspaceError("The recovery record is not a regular app file")
            if path.read_bytes() != expected_bytes:
                raise WorkspaceConflict("Recovery metadata changed during restore; the item remains recoverable")
        os.replace(temporary, path)
        temporary_identity = None
    finally:
        _remove_owned_stage(temporary, temporary_identity)


def _checked_recovery_manifest(manifest: Path, payload: bytes) -> dict:
    tree = _rollback_tree(manifest, verify_contents=True)
    if tree[Path()][1] != hashlib.sha256(payload).hexdigest():
        raise WorkspaceConflict("Recovery metadata changed during restore")
    return tree


def _finish_recovery_bucket(bucket, bucket_identity, manifest, manifest_tree):
    if (_transaction_directory(bucket) != bucket_identity
            or set(bucket.iterdir()) != {manifest}
            or _rollback_tree(manifest, verify_contents=True) != manifest_tree):
        raise WorkspaceConflict("The recovery bucket changed; its contents were retained")
    manifest.unlink()
    try:
        _remove_empty_transaction_directory(bucket, bucket_identity)
    except (OSError, WorkspaceError):
        # The restore is committed. A concurrent addition must stay in place.
        pass


def restore_recoverable_item(
    root: str | os.PathLike[str], bucket_id: str, relative_path: str,
) -> Path:
    """Restore one trash item, update its manifest transactionally, and refuse overwrites."""
    canonical_root = normalize_root(root)
    bucket = _recovery_bucket(canonical_root, bucket_id)
    manifest = bucket / "restore.json"
    if _is_reparse_point(manifest):
        raise WorkspaceError("The recovery record is not a regular app file")
    manifest_bytes = manifest.read_bytes()
    manifest_tree = _checked_recovery_manifest(manifest, manifest_bytes)
    bucket_identity = _transaction_directory(bucket)
    record = json.loads(manifest_bytes.decode("utf-8"))
    entries = _restore_entries_from_record(record)
    wanted = PurePosixPath(relative_path)
    matches = [index for index, (path, _stored) in enumerate(entries)
               if PurePosixPath(path.as_posix()) == wanted]
    if len(matches) != 1:
        raise WorkspaceError("The selected recovery item is not in this bucket")
    index = matches[0]
    original, stored_name = entries[index]
    relative = PurePosixPath(original.as_posix())
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise WorkspaceError("The recovery record contains an invalid path")
    _reject_sensitive_relative(Path(*relative.parts))
    if len(stored_name.parts) != 1 or stored_name.name in {".", ".."}:
        raise WorkspaceError("The recovery record contains an invalid stored name")
    destination = resolve_in_root(
        canonical_root, canonical_root.joinpath(*relative.parts), allow_missing=True,
    )
    _reject_internal(destination.relative_to(canonical_root))
    _assert_not_sqlite_sidecar(destination)
    if destination.exists():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise WorkspaceError(f"The original parent folder no longer exists: {destination.parent}")
    stored = resolve_in_root(canonical_root, bucket / stored_name.name)
    _assert_tree_has_no_links(stored)
    if destination.suffix.casefold() == ".sqlite3":
        _assert_no_sqlite_sidecars(stored)

    destination_parent = _transaction_directory(destination.parent)
    stored_stamp = _transaction_stamp(stored)
    tree = _snapshot_for_rollback(stored)
    if (_transaction_stamp(stored) != stored_stamp
            or _transaction_directory(bucket) != bucket_identity
            or _rollback_tree(manifest, verify_contents=True) != manifest_tree):
        raise WorkspaceConflict("Recovery metadata changed before restore; the item remains recoverable")

    rename_no_replace(stored, destination)
    try:
        if (_transaction_directory(bucket) != bucket_identity
                or _rollback_tree(manifest, verify_contents=True) != manifest_tree):
            raise WorkspaceConflict("Recovery metadata changed during restore; the item remains recoverable")
        if record.get("schema") == TRASH_SCHEMA:
            _finish_recovery_bucket(bucket, bucket_identity, manifest, manifest_tree)
        else:
            remaining = [entry for i, entry in enumerate(record["entries"]) if i != index]
            if remaining:
                updated = dict(record)
                updated["entries"] = remaining
                _replace_recovery_manifest(manifest, updated, expected_bytes=manifest_bytes)
            else:
                _finish_recovery_bucket(bucket, bucket_identity, manifest, manifest_tree)
    except Exception as error:
        try:
            _move_back(destination, stored, tree, destination_parent, bucket_identity, verify_contents=False)
        except (OSError, WorkspaceError) as rollback_error:
            raise WorkspaceConflict(
                f"Restore stopped; check {destination} and the recovery bucket at {bucket}"
            ) from rollback_error
        raise WorkspaceConflict("Restore was rolled back because recovery metadata could not be updated") from error
    return destination


def undo_last_delete(root: str | os.PathLike[str]) -> Path:
    canonical_root = normalize_root(root)
    trash = canonical_root / ".shadowplayer-trash"
    if not trash.exists():
        raise WorkspaceError("There is no recoverable deletion in this workspace")
    trash = resolve_in_root(canonical_root, trash)
    candidates = []
    for bucket in trash.iterdir():
        if _is_reparse_point(bucket) or not bucket.is_dir():
            continue
        manifest = bucket / "restore.json"
        if _is_reparse_point(manifest):
            continue
        try:
            manifest_bytes = manifest.read_bytes()
            record = json.loads(manifest_bytes.decode("utf-8"))
            if isinstance(record, dict) and record.get("schema") in {TRASH_SCHEMA, TRASH_BATCH_SCHEMA}:
                if type(record.get("deleted_ns")) is not int:
                    continue
                _restore_entries_from_record(record)
                candidates.append((int(record["deleted_ns"]), bucket, record, manifest_bytes))
        except (OSError, ValueError, TypeError, KeyError):
            continue
    if not candidates:
        raise WorkspaceError("There is no recoverable deletion in this workspace")
    _, bucket, record, manifest_bytes = max(candidates, key=lambda item: item[0])
    manifest = bucket / "restore.json"
    manifest_tree = _checked_recovery_manifest(manifest, manifest_bytes)
    bucket_identity = _transaction_directory(bucket)
    record_entries = _restore_entries_from_record(record)
    restore_plan = []
    targets = set()
    for relative_path, stored_name_path in record_entries:
        relative = PurePosixPath(relative_path.as_posix())
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise WorkspaceError("The recovery record contains an invalid path")
        _reject_sensitive_relative(Path(*relative.parts))
        destination = resolve_in_root(
            canonical_root, canonical_root.joinpath(*relative.parts), allow_missing=True,
        )
        _reject_internal(destination.relative_to(canonical_root))
        _assert_not_sqlite_sidecar(destination)
        if destination.exists():
            raise FileExistsError(destination)
        target_key = os.path.normcase(str(destination))
        if target_key in targets:
            raise WorkspaceError("The recovery record contains duplicate destinations")
        targets.add(target_key)
        stored_name = _validate_name(stored_name_path.name)
        stored = resolve_in_root(canonical_root, bucket / stored_name)
        _assert_tree_has_no_links(stored)
        if destination.suffix.casefold() == ".sqlite3":
            _assert_no_sqlite_sidecars(stored)
        restore_plan.append((stored, destination))
    destinations = tuple(destination for _stored, destination in restore_plan)
    for destination in destinations:
        if any(parent in destinations for parent in destination.parents if parent != canonical_root):
            raise WorkspaceError("The recovery record contains overlapping original paths")
    for _stored, destination in restore_plan:
        if not destination.parent.is_dir():
            raise WorkspaceError(f"The original parent folder no longer exists: {destination.parent}")

    restored = []
    try:
        for stored, destination in restore_plan:
            destination_parent = _transaction_directory(destination.parent)
            stored_stamp = _transaction_stamp(stored)
            tree = _snapshot_for_rollback(stored)
            if (_transaction_stamp(stored) != stored_stamp
                    or _transaction_directory(bucket) != bucket_identity
                    or _rollback_tree(manifest, verify_contents=True) != manifest_tree):
                raise WorkspaceConflict("Recovery metadata changed before restore")
            rename_no_replace(stored, destination)
            restored.append((stored, destination, tree, destination_parent))
        _finish_recovery_bucket(bucket, bucket_identity, manifest, manifest_tree)
    except Exception as error:
        incomplete = False
        for stored, destination, tree, destination_parent in reversed(restored):
            try:
                _move_back(destination, stored, tree, destination_parent, bucket_identity, verify_contents=False)
            except (OSError, WorkspaceError):
                incomplete = True
        if incomplete:
            raise WorkspaceConflict(
                f"Restore stopped; check the original paths and the recovery bucket at {bucket}"
            ) from error
        raise
    return restore_plan[0][1]


def _matches_filter(path: Path, is_directory: bool, filter_kind: str) -> bool:
    if is_directory:
        return True
    if filter_kind == "json":
        return path.suffix.casefold() == ".json"
    if filter_kind == "jsonl":
        return path.suffix.casefold() == ".jsonl"
    if filter_kind == "zip":
        return path.suffix.casefold() == ".zip"
    if filter_kind == "sqlite":
        return path.suffix.casefold() == ".sqlite3"
    if filter_kind == "all":
        return True
    if filter_kind == "folders":
        return False
    raise WorkspaceError("Choose a supported workspace filter")


def _check_scan_cancelled(is_cancelled):
    if is_cancelled is not None and is_cancelled():
        raise WorkspaceScanCancelled()


def _scan_directory(folder):
    # OpenAI-Codex_SourceCode03: Keep enumeration scoped to a closable stream.
    return os.scandir(folder)


def _eligible_scan_children(folder, entries, is_cancelled):
    iterator = iter(entries)
    while True:
        _check_scan_cancelled(is_cancelled)
        try:
            entry = next(iterator)
        except StopIteration:
            return
        name = entry.name.casefold()
        if name in INTERNAL_DIRECTORIES or name.startswith(_STAGING_PREFIXES):
            continue
        # Inspect only the name here. Link and path checks remain in scan_workspace.
        yield folder / entry.name


def scan_workspace(
    root: str | os.PathLike[str],
    *,
    query: str = "",
    filter_kind: str = "all",
    sort_by: str = "name",
    limit: int = MAX_SCAN_ENTRIES,
    is_cancelled=None,
) -> WorkspaceListing:
    """List regular files and folders without following links, bounded by an entry cap."""
    canonical_root = normalize_root(root)
    if filter_kind not in {"all", "json", "jsonl", "zip", "sqlite", "folders"}:
        raise WorkspaceError("Choose a supported workspace filter")
    if sort_by not in {"name", "type", "size", "modified"}:
        raise WorkspaceError("Choose a supported workspace sort")
    if type(limit) is not int or limit < 1:
        raise WorkspaceError("The scan limit must be positive")
    query_key = query.strip().casefold()
    pending = [canonical_root]
    candidates = {}
    skipped_links = 0
    skipped_sensitive = 0
    visited = 0
    truncated = False
    while pending:
        _check_scan_cancelled(is_cancelled)
        folder = pending.pop()
        try:
            folder = resolve_in_root(canonical_root, folder)
            # Keep only the sorted prefix needed for the existing global cap.
            # An individual filesystem call cannot be interrupted.
            with _scan_directory(folder) as entries:
                children = nsmallest(
                    limit - visited + 1, _eligible_scan_children(folder, entries, is_cancelled),
                    key=lambda item: item.name.casefold(),
                )
        except (OSError, WorkspaceError):
            # OpenAI-Codex_SourceCode04: An unreadable root is not an empty listing.
            if folder == canonical_root:
                raise WorkspaceError("This workspace folder could not be read. Refresh to try again.") from None
            skipped_links += 1
            continue
        for child in children:
            _check_scan_cancelled(is_cancelled)
            visited += 1
            if visited > limit:
                truncated = True
                pending.clear()
                break
            if _is_reparse_point(child):
                skipped_links += 1
                continue
            if _is_sensitive_name(child.name):
                skipped_sensitive += 1
                continue
            try:
                safe_path = resolve_in_root(canonical_root, child)
                info = safe_path.stat()
            except (OSError, WorkspaceError):
                skipped_links += 1
                continue
            is_directory = stat.S_ISDIR(info.st_mode)
            if not is_directory and not stat.S_ISREG(info.st_mode):
                continue
            if is_directory:
                pending.append(safe_path)
            relative = safe_path.relative_to(canonical_root).as_posix()
            entry = WorkspaceEntry(relative, safe_path, is_directory, info.st_size, info.st_mtime_ns)
            candidates[relative] = entry

    _check_scan_cancelled(is_cancelled)
    matching = {
        relative for relative, entry in candidates.items()
        if _matches_filter(entry.path, entry.is_directory, filter_kind)
        and (not query_key or query_key in relative.casefold())
    }
    included = set(matching)
    for relative in tuple(matching):
        _check_scan_cancelled(is_cancelled)
        parent = PurePosixPath(relative).parent
        while str(parent) not in {".", ""}:
            included.add(parent.as_posix())
            parent = parent.parent
    entries = tuple(candidates[path] for path in included if path in candidates)
    return WorkspaceListing(entries, skipped_links, truncated, skipped_sensitive)


def sort_entries(entries: tuple[WorkspaceEntry, ...], sort_by: str = "name") -> tuple[WorkspaceEntry, ...]:
    """Sort siblings predictably, keeping folders before files."""
    if sort_by not in {"name", "type", "size", "modified"}:
        raise WorkspaceError("Choose a supported workspace sort")
    if sort_by == "type":
        key = lambda item: (not item.is_directory, item.path.suffix.casefold(), item.path.name.casefold())
    elif sort_by == "size":
        key = lambda item: (not item.is_directory, item.size, item.path.name.casefold())
    elif sort_by == "modified":
        key = lambda item: (not item.is_directory, -item.modified_ns, item.path.name.casefold())
    else:
        key = lambda item: (not item.is_directory, item.path.name.casefold())
    return tuple(sorted(entries, key=key))


def diff_text(before: str, after: str, *, before_label: str = "saved", after_label: str = "draft") -> str:
    """Return a line-oriented diff without changing either text buffer."""
    lines = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=before_label, tofile=after_label,
    )
    result = []
    for line in lines:
        result.append(line)
        if (line and not line.endswith(("\n", "\r"))
                and not line.startswith(("--- ", "+++ ", "@@ "))):
            result.append("\n\\ No newline at end of file\n")
    return "".join(result)


def format_quality_summary(summary) -> str:
    """Reuse the Teach counter wording in the data-inspection pane."""
    from shadowplayer_worker.devices.human_input import format_quality_summary as format_teach_quality
    return format_teach_quality(summary)


def summarize_model_actions(samples):
    """Count left/neutral/right by sign and retain the observed float range."""
    actions = {-1: 0, 0: 0, 1: 0}
    continuous = []
    for sample in samples:
        if not isinstance(sample, (tuple, list)) or len(sample) != 4:
            raise WorkspaceError("The learning model contains a malformed action row")
        action = sample[3]
        if type(action) not in (int, float) or not isfinite(action):
            raise WorkspaceError("The learning model contains an invalid action value")
        direction = (action > 0) - (action < 0)
        actions[direction] += 1
        if type(action) is float:
            continuous.append(action)
    return {
        "action_counts": actions,
        "continuous_action_min": min(continuous) if continuous else None,
        "continuous_action_max": max(continuous) if continuous else None,
    }


def model_algorithm(model, samples=None, temporal_model=_TEMPORAL_UNSET):
    """Describe the active numeric model family without promoting a v5 option."""
    if samples is None:
        samples = model.trained_samples() if getattr(model, "ready", False) else ()
    algorithm = (
        "signal-catch-knn-v2-continuous"
        if any(type(sample[3]) is float for sample in samples)
        else "signal-catch-knn-v1"
    )
    if temporal_model is _TEMPORAL_UNSET:
        temporal_model = getattr(model, "temporal_model", None)
    if temporal_model is not None:
        checkpoint = temporal_model.to_dict()
        temporal_algorithm = checkpoint.get("algorithm") if isinstance(checkpoint, dict) else None
        if type(temporal_algorithm) is str and temporal_algorithm:
            algorithm += "+" + temporal_algorithm
    return algorithm


def _visual_projects_summary(projects):
    """Summarize each independent visual dataset without fitting or flattening it."""
    action_counts = {"unlabeled": 0, "left": 0, "neutral": 0, "right": 0}
    project_counts = []
    example_count = 0
    label_count = 0
    for project in projects:
        rows = tuple(project)
        if not rows:
            raise WorkspaceError("A visual project in the learning ZIP is empty")
        labels = {row.label_id for row in rows}
        project_counts.append({"examples": len(rows), "labels": len(labels)})
        example_count += len(rows)
        label_count += len(labels)
        for row in rows:
            action = row.action
            if action is None:
                action_counts["unlabeled"] += 1
            elif action < 0:
                action_counts["left"] += 1
            elif action > 0:
                action_counts["right"] += 1
            else:
                action_counts["neutral"] += 1
    return {
        "example_count": example_count,
        "project_count": len(project_counts),
        "label_count": label_count,
        "project_counts": project_counts,
        "action_counts": action_counts,
    }


def check_file_integrity(
    root: str | os.PathLike[str], path: str | os.PathLike[str],
) -> dict:
    """Hash and validate a supported workspace file without activating its model."""
    canonical_root = normalize_root(root)
    target = _safe_entry(canonical_root, path)
    if target.is_dir():
        raise WorkspaceError("Select a JSON, JSONL, or learning ZIP file")
    suffix = target.suffix.casefold()
    if suffix not in TRANSFER_SUFFIXES:
        raise WorkspaceError("Integrity inspection supports JSON, JSONL, and learning ZIP files")
    payload, snapshot = _read_stable(target)
    result = {
        "path": target,
        "format": suffix.lstrip("." ).upper(),
        "size_bytes": snapshot.size,
        "sha256": snapshot.sha256,
        "valid": False,
        "issues": (),
        "record_count": 0,
        "model": None,
    }
    if suffix in EDITABLE_SUFFIXES:
        try:
            text = payload.decode("utf-8-sig")
        except UnicodeDecodeError:
            result["issues"] = ("File is not valid UTF-8",)
            return result
        issues, record_count = _inspect_document(text, suffix)
        result["issues"] = tuple(
            f"line {issue.line}, column {issue.column}: {issue.message}" for issue in issues
        )
        result["valid"] = not issues
        result["record_count"] = record_count
        return result

    try:
        model = _load_learning_package(target, payload)
        current, current_snapshot = _read_stable(target)
        if current != payload or current_snapshot != snapshot:
            raise WorkspaceConflict("The learning ZIP changed while it was being checked")
    except (OSError, ValueError, WorkspaceError) as error:
        result["issues"] = (str(error),)
        return result
    package_version = getattr(
        model, "package_version",
        getattr(getattr(model, "provenance", None), "package_version", None),
    )
    # OpenAI-Codex_SourceCode04: v8 keeps the data shape of its validated base package.
    review_base_version = model.review_base_version if package_version == 8 else None
    data_version = review_base_version if review_base_version is not None else package_version
    if data_version in (6, 7):
        policy = model.play_style
        if data_version == 6:
            visual_examples = tuple(model.visual_examples)
            visual_projects = (visual_examples,) if visual_examples else ()
        else:
            visual_projects = tuple(tuple(project) for project in model.visual_projects)
        temporal_model = model.temporal_policy
        provenance = model.provenance
        source_category = provenance.source_category
        consent_scope = provenance.consent_scope
        sample_sources = model.sample_sources
        algorithm_names = provenance.algorithms
        algorithm = "+".join(algorithm_names) if algorithm_names else "no fitted model"
        teach_quality = getattr(policy, "teach_quality", None) if policy is not None else None
    else:
        policy = model.model if hasattr(model, "model") else model
        visual_projects = ()
        temporal_model = getattr(model, "temporal_model", None)
        source_category = getattr(model, "source_category", "unknown")
        consent_scope = getattr(model, "consent_scope", "unknown")
        sample_sources = getattr(model, "sample_sources", None)
        algorithm_names = ()
        algorithm = None
        teach_quality = getattr(policy, "teach_quality", None)
    samples = policy.trained_samples() if policy is not None and policy.ready else ()
    action_summary = summarize_model_actions(samples)
    source_counts = None
    if isinstance(sample_sources, tuple):
        source_counts = {category: sample_sources.count(category) for category in sorted(set(sample_sources))}
    visual_summary = _visual_projects_summary(visual_projects)
    if data_version not in (6, 7):
        algorithm = model_algorithm(policy, samples, temporal_model)
    review_summary = None
    if review_base_version is not None:
        round_counts = Counter(completed for completed, _mode in model.review_provenance)
        mode_counts = Counter(mode for _completed, mode in model.review_provenance)
        review_summary = {
            "completed": round_counts[True],
            "interrupted": round_counts[False],
            "round_unknown": round_counts[None],
            "ai_local": mode_counts["local"],
            "ai_cloud": mode_counts["cloud"],
            "ai_unknown": mode_counts["unknown"],
        }
    result["valid"] = True
    result["record_count"] = len(samples)
    result["model"] = {
        "algorithm": algorithm,
        "package_version": package_version,
        "review_base_version": review_base_version,
        "review_summary": review_summary,
        "time_basis": {
            "signal_catch": "elapsed_seconds_relative_to_first_row",
            "visual": "relative_milliseconds_within_segment",
        } if data_version in (6, 7) else "elapsed_seconds_relative_to_first_row",
        "ready": bool(policy is not None and policy.ready),
        "sample_count": policy.sample_count if policy is not None else 0,
        **action_summary,
        "teach_quality": teach_quality,
        "source_category": source_category,
        "consent_scope": consent_scope,
        "sample_source_counts": source_counts,
        "algorithms": tuple(algorithm_names),
        "visual_example_count": visual_summary["example_count"],
        "visual_project_count": visual_summary["project_count"],
        "visual_label_count": visual_summary["label_count"],
        "visual_project_counts": visual_summary["project_counts"],
        "visual_action_counts": visual_summary["action_counts"],
        "visual_model_status": (
            "data_only_not_activated" if visual_summary["example_count"] else "not_included"
        ),
        "temporal_status": (
            "included" if temporal_model is not None else
            "not_included" if data_version in (5, 6, 7) else
            "not_available_in_legacy_format"
        ),
        "temporal_sample_count": len(getattr(model, "temporal_indices", ())),
    }
    return result


def summarize_workspace(
    root: str | os.PathLike[str], *, max_files: int = MAX_STATS_FILES,
    max_bytes: int = MAX_STATS_BYTES,
) -> dict:
    """Compute bounded, read-only learning-data and validated model counts."""
    canonical_root = normalize_root(root)
    if type(max_files) is not int or not 1 <= max_files <= MAX_SCAN_ENTRIES:
        raise WorkspaceError("The statistics file limit is out of range")
    if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_FOLDER_BYTES:
        raise WorkspaceError("The statistics byte limit is out of range")
    listing = scan_workspace(canonical_root, limit=MAX_SCAN_ENTRIES)
    sqlite_suffixes = {".sqlite3"}
    candidates = [
        entry for entry in sort_entries(listing.entries, "name")
        if not entry.is_directory
        and entry.path.suffix.casefold() in (TRANSFER_SUFFIXES | sqlite_suffixes)
    ]
    result = {
        "root": canonical_root,
        "files_scanned": 0,
        "json_files": 0,
        "jsonl_files": 0,
        "valid_json_files": 0,
        "invalid_json_files": 0,
        "jsonl_records": 0,
        "jsonl_invalid_lines": 0,
        "valid_models": 0,
        "invalid_models": 0,
        "sqlite_files": 0,
        "valid_sqlite_databases": 0,
        "invalid_sqlite_databases": 0,
        "sqlite_rows": 0,
        "model_samples": 0,
        "model_action_counts": {-1: 0, 0: 0, 1: 0},
        "model_continuous_action_min": None,
        "model_continuous_action_max": None,
        "visual_examples": 0,
        "visual_datasets": 0,
        "visual_projects": 0,
        "visual_labels": 0,
        "bytes_scanned": 0,
        "skipped_files": 0,
        "truncated": listing.truncated,
        "skipped_links": listing.skipped_links,
        "skipped_sensitive": listing.skipped_sensitive,
    }
    for entry in candidates:
        if result["files_scanned"] >= max_files or result["bytes_scanned"] + entry.size > max_bytes:
            result["skipped_files"] += 1
            result["truncated"] = True
            continue
        result["files_scanned"] += 1
        result["bytes_scanned"] += entry.size
        suffix = entry.path.suffix.casefold()
        if suffix == ".sqlite3":
            result["sqlite_files"] += 1
            try:
                from shadowplayer_worker.workspace import learning_workspace_store as store
                database = store.open_database(canonical_root, entry.path)
            except (OSError, ValueError):
                result["invalid_sqlite_databases"] += 1
                continue
            result["valid_sqlite_databases"] += 1
            result["sqlite_rows"] += len(database.rows)
            continue
        if suffix == ".json":
            result["json_files"] += 1
        elif suffix == ".jsonl":
            result["jsonl_files"] += 1
        try:
            report = check_file_integrity(canonical_root, entry.path)
        except (OSError, ValueError):
            result["skipped_files"] += 1
            continue
        if suffix == ".json":
            result["valid_json_files" if report["valid"] else "invalid_json_files"] += 1
        elif suffix == ".jsonl":
            if report["valid"]:
                result["jsonl_records"] += report["record_count"]
            else:
                result["jsonl_invalid_lines"] += len(report["issues"])
                result["jsonl_records"] += report["record_count"]
        elif report["valid"]:
            result["valid_models"] += 1
            result["model_samples"] += report["record_count"]
            model_info = report["model"]
            result["visual_examples"] += model_info["visual_example_count"]
            result["visual_labels"] += model_info["visual_label_count"]
            data_version = model_info["review_base_version"] or model_info["package_version"]
            if data_version == 6:
                result["visual_datasets"] += model_info["visual_project_count"]
            elif data_version == 7:
                result["visual_projects"] += model_info["visual_project_count"]
            for action, count in report["model"]["action_counts"].items():
                result["model_action_counts"][action] += count
            minimum = report["model"]["continuous_action_min"]
            maximum = report["model"]["continuous_action_max"]
            if minimum is not None:
                current = result["model_continuous_action_min"]
                result["model_continuous_action_min"] = minimum if current is None else min(current, minimum)
                current = result["model_continuous_action_max"]
                result["model_continuous_action_max"] = maximum if current is None else max(current, maximum)
        else:
            result["invalid_models"] += 1
    result["skipped_files"] += max(0, len(candidates) - result["files_scanned"] - result["skipped_files"])
    return result


# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore

# OpenAI-Codex_StudioReserve56
