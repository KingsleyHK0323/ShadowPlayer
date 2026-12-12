"""Safe local file operations for explicitly selected learning workspaces. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import time
import uuid


MAX_DATA_BYTES = 4 * 1024 * 1024
MAX_FOLDER_BYTES = 64 * 1024 * 1024
MAX_SCAN_ENTRIES = 20_000
INTERNAL_DIRECTORIES = {".shadowplayer-backups", ".shadowplayer-trash"}
EDITABLE_SUFFIXES = {".json", ".jsonl"}
TRASH_SCHEMA = "shadowplayer-workspace-trash/1"


class WorkspaceError(ValueError):
    """The requested workspace operation is invalid or outside its root."""


class WorkspaceConflict(WorkspaceError):
    """A file changed after it was opened and must not be overwritten."""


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


def normalize_root(path: str | os.PathLike[str]) -> Path:
    """Resolve an explicitly selected existing directory."""
    try:
        root = Path(path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError) as error:
        raise WorkspaceError("Select an existing local workspace folder") from error
    if not root.is_dir():
        raise WorkspaceError("The selected workspace is not a folder")
    return root


def _is_reparse_point(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & reparse_flag)


def _inside(root: Path, candidate: Path) -> bool:
    try:
        common = os.path.commonpath((os.path.normcase(str(root)), os.path.normcase(str(candidate))))
    except ValueError:
        return False
    return common == os.path.normcase(str(root))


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
    if not _inside(root_absolute, raw_absolute):
        raise WorkspaceError("The path is outside the selected workspace")

    relative = Path(os.path.relpath(raw_absolute, root_absolute))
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
    return name


def _assert_data_file(path: Path) -> None:
    if path.suffix.casefold() not in EDITABLE_SUFFIXES:
        raise WorkspaceError("Only JSON and JSONL files can be opened or imported")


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
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if newline != "\n":
        normalized = normalized.replace("\n", newline)
    prefix = b"\xef\xbb\xbf" if bom else b""
    data = prefix + normalized.encode("utf-8")
    if len(data) > MAX_DATA_BYTES:
        raise WorkspaceError(f"Files larger than {MAX_DATA_BYTES // (1024 * 1024)} MiB cannot be saved")
    return data


def _write_exclusive(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _internal_directory(root: Path, name: str) -> Path:
    directory = resolve_in_root(root, root / name, allow_missing=True)
    if directory.exists():
        if not directory.is_dir():
            raise WorkspaceError(f"The recovery path {name} is not a folder")
    else:
        directory.mkdir()
    return directory


def save_document(
    root: str | os.PathLike[str], document: WorkspaceDocument, text: str,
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
    replacement = _encode_document(text, document.newline, document.utf8_bom)
    if replacement == current:
        return open_document(canonical_root, target)

    backup_dir = _internal_directory(canonical_root, ".shadowplayer-backups")
    backup_path = backup_dir / f"{time.time_ns()}-{uuid.uuid4().hex}-{target.name}.bak"
    _write_exclusive(backup_path, current)

    descriptor, temporary_name = tempfile.mkstemp(prefix=".shadowplayer-save-", dir=target.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        latest, latest_snapshot = _read_stable(target)
        if latest_snapshot != snapshot or latest != current:
            raise WorkspaceConflict("The file changed during save; the original was not replaced")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)

    saved = open_document(canonical_root, target)
    return WorkspaceDocument(
        saved.root, saved.path, saved.text, saved.snapshot,
        saved.utf8_bom, saved.newline, backup_path,
    )


def validate_document_text(text: str, suffix: str) -> tuple[ValidationIssue, ...]:
    """Return JSON or per-line JSONL errors without hiding malformed rows."""
    suffix = suffix.casefold()
    if suffix == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as error:
            return (ValidationIssue(error.lineno, error.colno, error.msg),)
        return ()
    if suffix != ".jsonl":
        raise WorkspaceError("Choose a JSON or JSONL document")
    issues = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            json.loads(line)
        except json.JSONDecodeError as error:
            issues.append(ValidationIssue(line_number, error.colno, error.msg))
    return tuple(issues)


def format_document_text(text: str, suffix: str) -> str:
    """Format JSON or valid JSONL rows while preserving invalid JSONL lines."""
    suffix = suffix.casefold()
    trailing_newline = text.endswith(("\n", "\r"))
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if suffix == ".json":
        formatted = json.dumps(json.loads(normalized), ensure_ascii=False, indent=2)
    elif suffix == ".jsonl":
        rows = []
        for line in normalized.split("\n"):
            if not line.strip():
                rows.append(line)
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                rows.append(line)
            else:
                rows.append(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        formatted = "\n".join(rows)
    else:
        raise WorkspaceError("Choose a JSON or JSONL document")
    if trailing_newline and not formatted.endswith("\n"):
        formatted += "\n"
    return formatted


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
    return candidate


def _assert_tree_has_no_links(path: Path) -> None:
    if _is_reparse_point(path):
        raise WorkspaceError("Folders containing symbolic links or junctions cannot be moved")
    if path.is_dir():
        with os.scandir(path) as entries:
            for entry in entries:
                child = Path(entry.path)
                if _is_reparse_point(child):
                    raise WorkspaceError("Folders containing symbolic links or junctions cannot be moved")
                if entry.is_dir(follow_symlinks=False):
                    _assert_tree_has_no_links(child)


def rename_entry(root: str | os.PathLike[str], path: str | os.PathLike[str], new_name: str) -> Path:
    canonical_root = normalize_root(root)
    source = _safe_entry(canonical_root, path)
    _assert_tree_has_no_links(source)
    target = resolve_in_root(canonical_root, source.parent / _validate_name(new_name), allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    if target == source:
        return source
    if target.exists():
        raise FileExistsError(target)
    os.rename(source, target)
    return target


def move_entry(
    root: str | os.PathLike[str], path: str | os.PathLike[str], destination_folder: str | os.PathLike[str],
) -> Path:
    canonical_root = normalize_root(root)
    source = _safe_entry(canonical_root, path)
    _assert_tree_has_no_links(source)
    destination = resolve_in_root(canonical_root, destination_folder)
    if not destination.is_dir():
        raise WorkspaceError("Choose a destination folder")
    if source.is_dir() and (destination == source or source in destination.parents):
        raise WorkspaceError("A folder cannot be moved into itself or one of its children")
    target = resolve_in_root(canonical_root, destination / source.name, allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    if target.exists():
        raise FileExistsError(target)
    os.rename(source, target)
    return target


def _external_file(path: str | os.PathLike[str]) -> Path:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        raise WorkspaceError("Choose an absolute local file path")
    absolute = Path(os.path.abspath(candidate))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if _is_reparse_point(current):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")
    return absolute


def import_file(
    root: str | os.PathLike[str], source: str | os.PathLike[str], folder: str | os.PathLike[str],
) -> Path:
    canonical_root = normalize_root(root)
    source_path = _external_file(source)
    data, _ = _read_stable(source_path)
    destination_folder = resolve_in_root(canonical_root, folder)
    if not destination_folder.is_dir():
        raise WorkspaceError("Choose a destination folder")
    target = resolve_in_root(canonical_root, destination_folder / source_path.name, allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    _write_exclusive(target, data)
    return target


def export_file(
    root: str | os.PathLike[str], source: str | os.PathLike[str], destination: str | os.PathLike[str],
) -> Path:
    canonical_root = normalize_root(root)
    source_path = _safe_entry(canonical_root, source)
    data, _ = _read_stable(source_path)
    destination_path = _external_file(destination)
    _write_exclusive(destination_path, data)
    return destination_path


def _external_directory(path: str | os.PathLike[str]) -> Path:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        raise WorkspaceError("Choose an absolute local folder path")
    absolute = Path(os.path.abspath(candidate))
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if _is_reparse_point(current):
            raise WorkspaceError("Symbolic links and directory junctions are not allowed")
    resolved = absolute.resolve(strict=True)
    if not resolved.is_dir():
        raise WorkspaceError("Choose a folder")
    return resolved


def _copy_directory_contents(source: Path, destination: Path, counts: list[int]) -> None:
    with os.scandir(source) as children:
        for item in sorted(children, key=lambda entry: entry.name.casefold()):
            child = Path(item.path)
            if _is_reparse_point(child):
                raise WorkspaceError("Folders containing symbolic links or junctions cannot be imported or exported")
            name = _validate_name(item.name)
            target = destination / name
            counts[0] += 1
            if counts[0] > MAX_SCAN_ENTRIES:
                raise WorkspaceError("The folder contains too many entries for one operation")
            if item.is_dir(follow_symlinks=False):
                target.mkdir()
                _copy_directory_contents(child, target, counts)
                continue
            if not item.is_file(follow_symlinks=False):
                raise WorkspaceError("Only regular files and folders can be transferred")
            data, _ = _read_stable(child)
            counts[1] += len(data)
            if counts[1] > MAX_FOLDER_BYTES:
                raise WorkspaceError("The folder exceeds the 64 MiB transfer limit")
            _write_exclusive(target, data)


def _copy_folder_to_new_path(source: Path, target: Path) -> Path:
    if target.exists():
        raise FileExistsError(target)
    staging = target.parent / f".shadowplayer-transfer-{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        _copy_directory_contents(source, staging, [0, 0])
        if target.exists():
            raise FileExistsError(target)
        os.rename(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return target


def import_folder(
    root: str | os.PathLike[str],
    source_folder: str | os.PathLike[str],
    destination_folder: str | os.PathLike[str],
) -> Path:
    """Copy one explicitly selected folder into the workspace without overwrite."""
    canonical_root = normalize_root(root)
    source = _external_directory(source_folder)
    destination = resolve_in_root(canonical_root, destination_folder)
    if not destination.is_dir():
        raise WorkspaceError("Choose a destination folder")
    try:
        source.relative_to(destination)
    except ValueError:
        try:
            destination.relative_to(source)
        except ValueError:
            pass
        else:
            raise WorkspaceError("A folder cannot be imported into itself or one of its children")
    else:
        raise WorkspaceError("A folder cannot be imported into itself or one of its children")
    target = resolve_in_root(canonical_root, destination / _validate_name(source.name), allow_missing=True)
    _reject_internal(target.relative_to(canonical_root))
    return _copy_folder_to_new_path(source, target)


def export_folder(
    root: str | os.PathLike[str],
    source_folder: str | os.PathLike[str],
    destination_parent: str | os.PathLike[str],
) -> Path:
    """Copy one workspace folder to an explicitly selected external folder without overwrite."""
    canonical_root = normalize_root(root)
    source = _safe_entry(canonical_root, source_folder)
    if not source.is_dir():
        raise WorkspaceError("Choose a folder to export")
    destination = _external_directory(destination_parent)
    try:
        destination.relative_to(source)
    except ValueError:
        pass
    else:
        raise WorkspaceError("A folder cannot be exported into itself or one of its children")
    target = destination / source.name
    return _copy_folder_to_new_path(source, target)


def _trash_directory(root: Path) -> Path:
    return _internal_directory(root, ".shadowplayer-trash")


def has_recoverable_deletions(root: str | os.PathLike[str]) -> bool:
    canonical_root = normalize_root(root)
    trash = canonical_root / ".shadowplayer-trash"
    if not trash.exists():
        return False
    trash = resolve_in_root(canonical_root, trash)
    return any(
        not _is_reparse_point(item) and item.is_dir()
        and not _is_reparse_point(item / "restore.json")
        and (item / "restore.json").is_file()
        for item in trash.iterdir()
    )


def trash_entry(root: str | os.PathLike[str], path: str | os.PathLike[str]) -> Path:
    """Move an entry to an app-managed recovery folder; never permanently delete it."""
    canonical_root = normalize_root(root)
    source = _safe_entry(canonical_root, path)
    _assert_tree_has_no_links(source)
    trash = _trash_directory(canonical_root)
    bucket = trash / uuid.uuid4().hex
    bucket.mkdir()
    metadata = {
        "schema": TRASH_SCHEMA,
        "deleted_ns": time.time_ns(),
        "original_relative": source.relative_to(canonical_root).as_posix(),
        "stored_name": source.name,
    }
    manifest = bucket / "restore.json"
    try:
        _write_exclusive(manifest, json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
        os.rename(source, bucket / source.name)
    except BaseException:
        manifest.unlink(missing_ok=True)
        bucket.rmdir()
        raise
    return source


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
            record = json.loads(manifest.read_text(encoding="utf-8"))
            if record.get("schema") == TRASH_SCHEMA:
                candidates.append((int(record["deleted_ns"]), bucket, record))
        except (OSError, ValueError, TypeError, KeyError):
            continue
    if not candidates:
        raise WorkspaceError("There is no recoverable deletion in this workspace")
    _, bucket, record = max(candidates, key=lambda item: item[0])
    relative = PurePosixPath(record["original_relative"])
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise WorkspaceError("The recovery record contains an invalid path")
    destination = resolve_in_root(canonical_root, canonical_root.joinpath(*relative.parts), allow_missing=True)
    _reject_internal(destination.relative_to(canonical_root))
    if destination.exists():
        raise FileExistsError(destination)
    stored_name = _validate_name(record["stored_name"])
    stored = resolve_in_root(canonical_root, bucket / stored_name)
    _assert_tree_has_no_links(stored)
    os.rename(stored, destination)
    (bucket / "restore.json").unlink(missing_ok=True)
    bucket.rmdir()
    return destination


def _matches_filter(path: Path, is_directory: bool, filter_kind: str) -> bool:
    if is_directory:
        return True
    if filter_kind == "json":
        return path.suffix.casefold() == ".json"
    if filter_kind == "jsonl":
        return path.suffix.casefold() == ".jsonl"
    if filter_kind == "zip":
        return path.suffix.casefold() == ".zip"
    if filter_kind == "all":
        return True
    if filter_kind == "folders":
        return False
    raise WorkspaceError("Choose a supported workspace filter")


def scan_workspace(
    root: str | os.PathLike[str],
    *,
    query: str = "",
    filter_kind: str = "all",
    sort_by: str = "name",
    limit: int = MAX_SCAN_ENTRIES,
) -> WorkspaceListing:
    """List regular files and folders without following links, bounded by an entry cap."""
    canonical_root = normalize_root(root)
    if filter_kind not in {"all", "json", "jsonl", "zip", "folders"}:
        raise WorkspaceError("Choose a supported workspace filter")
    if sort_by not in {"name", "type", "size", "modified"}:
        raise WorkspaceError("Choose a supported workspace sort")
    if type(limit) is not int or limit < 1:
        raise WorkspaceError("The scan limit must be positive")
    query_key = query.strip().casefold()
    pending = [canonical_root]
    candidates = {}
    skipped_links = 0
    visited = 0
    truncated = False
    while pending:
        folder = pending.pop()
        try:
            folder = resolve_in_root(canonical_root, folder)
            children = sorted(folder.iterdir(), key=lambda item: item.name.casefold())
        except (OSError, WorkspaceError):
            skipped_links += 1
            continue
        for child in children:
            if child.name.casefold() in INTERNAL_DIRECTORIES:
                continue
            visited += 1
            if visited > limit:
                truncated = True
                pending.clear()
                break
            if _is_reparse_point(child):
                skipped_links += 1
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

    matching = {
        relative for relative, entry in candidates.items()
        if _matches_filter(entry.path, entry.is_directory, filter_kind)
        and (not query_key or query_key in relative.casefold())
    }
    included = set(matching)
    for relative in tuple(matching):
        parent = PurePosixPath(relative).parent
        while str(parent) not in {".", ""}:
            included.add(parent.as_posix())
            parent = parent.parent
    entries = tuple(candidates[path] for path in included if path in candidates)
    return WorkspaceListing(entries, skipped_links, truncated)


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
