# OpenAI-Codex_EditorExactU
# OpenAI-Codex_RetirementX
# OpenAI-Codex_WorkspaceNamesAP
"""Local, bounded learning workspace sessions. OpenAI-Codex_WorkspaceData."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat

from shadowplayer_worker.workspace import learning_workspace as workspace
from shadowplayer_worker.workspace import learning_workspace_steps as steps
from shadowplayer_worker.workspace import learning_workspace_store as store

_PAGE_SIZE = 100
_REQUEST_LIMIT = 1024 * 1024
_DOCUMENT_LIMIT = workspace.MAX_DATA_BYTES
_FILE_LIST_JSON_LIMIT = 1024 * 1024
_ROOT_LIST_JSON_LIMIT = 256 * 1024
_FOLDER_LIST_JSON_LIMIT = 256 * 1024
_INDEX = re.compile(r"0|[1-9][0-9]{0,8}", re.ASCII)
_OPS = frozenset({
    "root_open", "root_create", "root_switch", "files", "file_open", "recheck_file", "reload_file",
    "import_plan", "export_plan", "transfer_apply", "transfer_cancel", "new_json", "new_db",
    "new_folder", "rename_file", "move_file",
    "save", "discard", "edit", "trash", "restore", "db", "db_page", "record",
    "record_create", "record_save", "record_delete",
})

# OpenAI-Codex_RecordConfirmAP: Checked routes never fall back to the legacy routes.
_CHECKED_RECORD_OPS = {
    "workspace_checked_record_create": "record_create",
    "workspace_checked_record_save": "record_save",
    "workspace_checked_record_delete": "record_delete",
}


def _require(condition):
    if not condition:
        raise ValueError("workspace_request")


def _json_size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8"))


def _index(value, length):
    _require(_INDEX.fullmatch(value) is not None)
    index = int(value)
    _require(index < length)
    return index


def _absolute(value):
    _require(value and "\x00" not in value and not value.startswith(("//", "\\\\")))
    path = Path(value)
    _require(path.is_absolute() and ".." not in path.parts)
    return path


# OpenAI-Codex_RootSession: Bind a session root to its physical directory identity.
def _root_token(root):
    _require(store.register_game_root(root) == root)
    info = root.lstat()
    device, inode = getattr(info, "st_dev", None), getattr(info, "st_ino", None)
    _require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
             and type(device) is int and device >= 0 and type(inode) is int and inode > 0
             and root.resolve(strict=True) == root)
    identity = f"shadowplayer-native-root/1|{device}|{inode}".encode("ascii")
    return hashlib.sha256(identity).hexdigest()


# OpenAI-Codex_StepMetrics: Project only bounded, already-sanitised Step snapshots.
_STEP_FIELD = re.compile(r"\$(?:\.[A-Za-z_][A-Za-z0-9_]*|\[[0-9]+\]){1,12}", re.ASCII)
_STEP_LINE = re.compile(r"\$\[line ([1-9][0-9]{0,6})\](.*)", re.ASCII)
_STEP_KINDS = frozenset({"json_text", "jsonl_text", "sqlite_row", "file", "paths"})


def _step_field(value, kind):
    if type(value) is not steps.StepValue or value.kind not in ("number", "boolean", "null"):
        return None
    if type(value.path) is not str or steps._validate_value_path(value.path, kind, value.kind) is None:
        return None
    path = value.path
    if kind == "jsonl_text":
        # The history uses one-based line labels. Project them as zero-based indices.
        line = _STEP_LINE.fullmatch(path)
        if line is None:
            return None
        path = f"$[{int(line[1]) - 1}]{line[2]}"
    if (len(path) > 64 or _STEP_FIELD.fullmatch(path) is None
            or any(steps._is_sensitive_token(key) for key in re.findall(r"\.([A-Za-z_][A-Za-z0-9_]*)", path))):
        return None
    scalar = value.value
    if value.kind == "number":
        if type(scalar) is int:
            if abs(scalar) > 1_000_000_000_000:
                return None
        elif type(scalar) is float:
            if not math.isfinite(scalar) or abs(scalar) > 1_000_000_000_000:
                return None
        else:
            return None
    elif value.kind == "boolean":
        if type(scalar) is not bool:
            return None
    elif scalar is not None:
        return None
    return path, value.kind, scalar


def _step_fields(snapshot):
    values, seen = {}, set()
    limited = len(snapshot.values) > steps.MAX_DETAILS
    for item in snapshot.values[:steps.MAX_DETAILS]:
        field = _step_field(item, snapshot.kind)
        if field is None:
            limited = True
            continue
        path, kind, value = field
        if path in seen:
            values.pop(path, None)
            limited = True
            continue
        seen.add(path)
        values[path] = (kind, value)
    return values, limited


def _step_metrics(snapshot):
    limited = False
    present = snapshot.present
    if type(present) is not bool:
        present, limited = False, True
    count = snapshot.count
    if type(count) is not int or count < 0:
        count, limited = 0, True
    elif count > 1_000_000:
        count, limited = 1_000_000, True
    metrics = []
    for value in (snapshot.size_bytes, snapshot.line_count):
        if value is not None and (type(value) is not int or not 0 <= value <= (1 << 63) - 1):
            value, limited = None, True
        metrics.append(value)
    return [present, count, *metrics], limited


# OpenAI-Codex_WorkspaceNamesAP: Project only a complete, already redacted path pair.
def _step_display_target(item):
    if item.action not in {"rename_item", "move_items"} or item.scope != "saved":
        return item.target
    before, after = item.before, item.after
    if any(snapshot.kind != "paths" or not snapshot.present or snapshot.count != 1
           or not snapshot.changed or snapshot.hidden_paths or snapshot.omitted_count
           or len(snapshot.paths) != 1 for snapshot in (before, after)):
        return item.target
    paths = (before.paths[0], after.paths[0])
    for path in paths:
        if (type(path) is not str or not path or not all(char.isprintable() for char in path)
                or any(part in {"[redacted]", "[external path]", "[unsafe path]",
                                "[workspace root]", "[path hidden]"} for part in path.split("/"))
                or steps._sanitize_path(path) != (path, False)):
            return item.target
    if paths[0] == paths[1]:
        return item.target

    def quoted(path):
        # Escape the visual and wire separators inside names.
        return json.dumps(path, ensure_ascii=False).replace("|", "\\u007c").replace("→", "\\u2192")

    display = f"{quoted(paths[0])} → {quoted(paths[1])}"
    return display if len(display) <= steps.MAX_TARGET_LENGTH else item.target

def _step_change(item):
    before, after = item.before, item.after
    _require(type(item.number) is int and 0 < item.number <= (1 << 64) - 1
             and before.kind in _STEP_KINDS and before.kind == after.kind)
    before_metrics, before_limited = _step_metrics(before)
    after_metrics, after_limited = _step_metrics(after)
    old, old_limited = _step_fields(before)
    new, new_limited = _step_fields(after)
    limited = bool(before_limited or after_limited or old_limited or new_limited
                   or before.hidden_paths or after.hidden_paths
                   or before.omitted_count or after.omitted_count or before.paths or after.paths
                   or before.valid_count is not None or after.valid_count is not None
                   or before.invalid_count is not None or after.invalid_count is not None)
    fields = []
    for path in sorted(old.keys() | new.keys()):
        if path not in old or path not in new:
            limited = True
            continue
        old_kind, old_value = old[path]
        new_kind, new_value = new[path]
        if old_kind == new_kind and old_value == new_value:
            continue
        if len(fields) == 3:
            limited = True
            continue
        fields.append([path, old_value, new_value])
    if not fields and (before.changed or after.changed) and before.kind in ("json_text", "jsonl_text", "sqlite_row"):
        limited = True
    return {"number": item.number, "kind": before.kind, "before": before_metrics,
            "after": after_metrics, "fields": fields, "limited": limited}


def _row_document(row):
    document = json.dumps({"label": row.label, "kind": row.kind,
                           "payload": json.loads(row.payload)},
                          ensure_ascii=False, allow_nan=False, indent=2)
    _require(len(document.encode("utf-8")) <= _DOCUMENT_LIMIT)
    return document


def _record_fields(text):
    _require(not workspace.validate_document_text(text, ".json"))
    fields = json.loads(text)
    _require(type(fields) is dict and set(fields) == {"label", "kind", "payload"})
    return fields


# OpenAI-Codex_WorkspaceOrganize: Accept portable relative paths only.
def _organization_path(value, *, single=False, root_allowed=False):
    _require(type(value) is str and len(value.encode("utf-8")) <= 4096)
    if root_allowed and value == ".":
        return Path(".")
    parts = value.split("/")
    _require(0 < len(parts) <= 64 and (not single or len(parts) == 1))
    for part in parts:
        _require(part not in {"", ".", ".."} and len(part.encode("utf-8")) <= 255
                 and not re.search(r'[<>:"\\|?*\x00-\x1f]', part)
                 and not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?",
                                      part, re.IGNORECASE))
        _require(workspace._validate_name(part) == part)
    path = Path(*parts)
    _require(not path.is_absolute() and not path.drive)
    workspace._reject_internal(path)
    workspace._reject_sensitive_relative(path)
    return path


class NativeWorkspace:
    """Own selected roots, editor drafts and bounded in-memory Steps for one session."""

    def __init__(self):
        self._roots = []
        self._root_tokens = {}
        self._root_index = -1
        self._files = []
        self._folders = []
        self._document = None
        self._database = None
        self._draft = ""
        self._record_id = None
        self._page = 0
        self._history = steps.StepHistory()
        self._incomplete_history = set()
        self._restore_target = None
        self._transfer = None
        self._warning = ""
        self._studio_step_warnings = set()
        self._closed = False
        self._studio = None

    def _studio_session(self):
        if self._studio is None:
            from .native_studio import NativeStudio
            self._studio = NativeStudio()
        return self._studio

    def revoke_record_preview(self):
        """Invalidate pending record exports before unrelated engine operations."""
        if self._studio is not None:
            self._studio.revoke_records()

    def _studio_handle(self, op, params):
        studio = self._studio_session()
        # A joined worker may release its old lease even if the root was replaced.
        # This path never binds, reads the repository, or grants new authority.
        if studio._retiring:
            if op != "workspace_video":
                raise ValueError("studio_busy")
            return studio.finish_retiring(op, params)
        if self._root_index < 0:
            studio.revoke()
            if op == "workspace_studio":
                return {"games": [], "game_id": "", "status": "no_root"}
            raise ValueError("workspace_studio_no_root")
        try:
            roots = tuple(self._checked_root(i) for i in range(len(self._roots)))
            root = self._root()
            key = (root, tuple((item, self._root_tokens[item]) for item in roots))
            studio.bind(root, roots, key)
        except (OSError, ValueError, TypeError, ImportError):
            studio.revoke()
            if op == "workspace_studio":
                return {"games": [], "game_id": "", "status": "root_changed"}
            raise ValueError("workspace_studio_root") from None
        def check_root():
            for index in range(len(self._roots)):
                self._checked_root(index)
            return self._root()

        try:
            if op == "workspace_studio":
                _require(type(params) is dict and set(params) == {"action", "value", "confirmed"})
                action, value, confirmed = params["action"], params["value"], params["confirmed"]
                _require(type(action) is str and type(value) is str and type(confirmed) is bool
                         and "\x00" not in value and len(value.encode("utf-8")) <= 16384)
                if self._dirty() and action in {"select", "migration-preview", "migration-apply", "records-preview", "records-save"}:
                    studio.revoke()
                    return studio._view("dirty")
                result = studio.control(action, value, confirmed, root, check_root)
                # OpenAI-Codex_RecordStepsAI: Studio replies have a strict wire shape.
                # Report completed file operations in the workspace history instead.
                if confirmed and action in ("records-save", "migration-apply"):
                    self._studio_file_step(action, result, root, key, check_root)
                return result
            if op == "workspace_knowledge":
                return studio.delegate(
                    op, params, export_root=root,
                    export_completed=lambda relative: self._studio_knowledge_step(
                        relative, root, key, check_root))
            return studio.delegate(op, params)
        except Exception as error:
            try:
                studio.revoke()
            except ValueError as revoke_error:
                # Busy must remain visible, with the original failure retained as its cause.
                raise revoke_error from error
            if op == "workspace_studio":
                action = params.get("action") if type(params) is dict else None
                status = ("migration_invalid" if action == "migration-preview"
                          else "migration_stale" if action == "migration-apply"
                          else "records_invalid" if action == "records-preview"
                          else "records_unknown" if action == "records-save" and error.args == ("legacy_records_unknown",)
                          else "records_stale" if action in ("records-save", "records-cancel")
                          else "invalid")
                try:
                    return studio._view(status)
                except (OSError, ValueError, TypeError):
                    return {"games": [], "game_id": "", "status": "unavailable"}
            raise ValueError("workspace_studio") from None

    # OpenAI-Codex_RecordStepsAI: Only successful, revalidated file publications become Steps.
    def _studio_file_step(self, action, result, root, key, check_root):
        expected = "records_saved" if action == "records-save" else "migrated"
        if type(result) is not dict or result.get("status") != expected:
            return
        token = dict(key[1]).get(root)
        try:
            _require(not self._closed and check_root() == root
                     and key == (self._root(), tuple((item, self._root_tokens[item])
                                                     for item in self._roots)))
            if action == "records-save":
                data = result.get("records")
                _require(type(data) is dict and set(data) == {"destination", "bytes", "sha256"}
                         and type(data["bytes"]) is int and 0 < data["bytes"] <= _DOCUMENT_LIMIT
                         and type(data["sha256"]) is str
                         and re.fullmatch(r"[0-9a-f]{64}", data["sha256"], re.ASCII))
                raw_paths = (data["destination"],)
                suffix = ".jsonl"
                step_action = "database_export_jsonl"
            else:
                data = result.get("migration")
                _require(type(data) is dict and set(data) == {"game_id", "backup", "destination"}
                         and type(data["game_id"]) is str
                         and re.fullmatch(r"[0-9a-f]{32}", data["game_id"], re.ASCII))
                raw_paths = (data["backup"], data["destination"])
                suffix = ".sqlite3"
                step_action = "create_database"
            relative = []
            for raw in raw_paths:
                _require(type(raw) is str and 0 < len(raw.encode("utf-8")) <= 4096
                         and not any(ord(char) < 32 or ord(char) == 127 for char in raw))
                path = _absolute(raw)
                _require(str(path) == raw and path.suffix.casefold() == suffix)
                item = path.relative_to(root).as_posix()
                _require(item not in ("", ".") and "\\" not in item)
                relative.append(item)
            _require(len({os.path.normcase(item) for item in relative}) == len(relative))
            target = steps._safe_target(relative[-1])
            _require(target is not None)
            pair = steps.path_snapshots((None, item) for item in relative)
            # Use the workspace root identity, never the Studio's selected game.
            recorded = self._record_history(store.game_identity(root), step_action, target,
                                            before=pair[0], after=pair[1], scope="saved", count=1)
            _require(recorded is not None)
        except Exception:
            # A history failure cannot undo or repeat an already completed publication.
            if token is not None:
                self._studio_step_warnings.add((root, token))

    def close(self):
        """Drop session state without writing drafts or touching user files."""
        self._closed = True
        self._studio_step_warnings.clear()
        if self._studio is not None:
            self._studio.close()
            self._studio = None
        self._transfer = None
        self._roots.clear()
        self._root_tokens.clear()
        self._files.clear()
        self._folders.clear()
        self._document = self._database = None
        self._draft = ""
        self._record_id = None
        self._restore_target = None
        self._history = steps.StepHistory()
        self._incomplete_history.clear()
        self._root_index = -1
        self._page = 0
        self._warning = ""

    def _checked_root(self, index):
        _require(0 <= index < len(self._roots))
        root = self._roots[index]
        _require(_root_token(root) == self._root_tokens.get(root))
        return root

    def _root(self):
        return self._checked_root(self._root_index)

    def _dirty(self):
        return (self._document is not None
                and workspace.normalize_newlines(self._draft)
                != workspace.normalize_newlines(self._document.text))

    def _clean_required(self):
        _require(not self._dirty())

    def _clear_editor(self):
        self._document = self._database = None
        self._draft = ""
        self._record_id = None
        self._page = 0

    def _editor_path(self):
        if self._document is not None:
            return self._document.path
        if self._database is not None:
            return self._database.path
        return None

    def _retain_open_file(self, root, size):
        """Keep a verified open document visible when the bounded scan truncates."""
        opened = self._document if self._document is not None else self._database
        if opened is None or opened.root != root:
            return
        try:
            self._root()
            relative = opened.path.relative_to(root).as_posix()
            if relative in self._files:
                return
            path = workspace.resolve_in_root(root, relative)
            _require(path == opened.path)
            suffix = path.suffix.casefold()
            if self._document is not None:
                _require(suffix in {".json", ".jsonl"})
                verified = workspace.open_document(root, path)
            else:
                _require(suffix == ".sqlite3")
                verified = store.open_database(root, path)
            _require(verified.path == path and verified.snapshot == opened.snapshot)
            self._root()
            cost = _json_size(relative) + 1
            if cost + 2 > _FILE_LIST_JSON_LIMIT:
                return
            while self._files and size + cost > _FILE_LIST_JSON_LIMIT:
                size -= _json_size(self._files.pop()) + 1
            if size + cost <= _FILE_LIST_JSON_LIMIT:
                self._files.append(relative)
        except (OSError, ValueError, RuntimeError):
            # An unverified or replaced file must never be added to the listing.
            return

    def _refresh(self):
        root = self._root()
        self._files = []
        self._folders = []
        self._restore_target = None
        files_truncated = False
        try:
            listing = workspace.scan_workspace(root)
            entries = workspace.sort_entries(listing.entries)
            folder_size = 2
            for entry in entries:
                if not entry.is_directory:
                    continue
                try:
                    _organization_path(entry.relative)
                except ValueError:
                    continue
                cost = _json_size(entry.relative) + 1
                if folder_size + cost > _FOLDER_LIST_JSON_LIMIT:
                    self._warning = "file_list_truncated"
                    break
                self._folders.append(entry.relative)
                folder_size += cost
            self._folders.sort(key=str.casefold)
            size = 2
            for entry in entries:
                if entry.is_directory or entry.path.suffix.casefold() not in {".json", ".jsonl", ".sqlite3"}:
                    continue
                cost = _json_size(entry.relative) + 1
                if size + cost > _FILE_LIST_JSON_LIMIT:
                    files_truncated = True
                    self._warning = "file_list_truncated"
                    break
                self._files.append(entry.relative)
                size += cost
            if listing.truncated:
                files_truncated = True
                self._warning = "file_list_truncated"
        except (OSError, ValueError):
            self._files = []
            self._folders = []
            self._warning = "scan_failed"
        else:
            if files_truncated:
                self._retain_open_file(root, size)
        try:
            removed = workspace.list_recoverable_deletions(root)
            if removed:
                first = removed[0]
                self._restore_target = (first["bucket_id"], first["relative_path"], first["deleted_ns"])
        except (OSError, ValueError, KeyError):
            self._warning = self._warning or "recovery_unavailable"

    # OpenAI-Codex_WorkspaceStepsAQ: Mark only the root actually evicted on success.
    def _record_history(self, game_id, action, target, **kwargs):
        evicted = self._history.next_eviction
        recorded = self._history.record(game_id, action, target, **kwargs)
        if recorded is not None and evicted is not None:
            self._incomplete_history.add(evicted[0])
        return recorded

    def _studio_knowledge_step(self, relative, root, key, check_root):
        try:
            _require(not self._closed and check_root() == root
                     and key == (self._root(), tuple((item, self._root_tokens[item])
                                                     for item in self._roots)))
            _require(type(relative) is str and relative not in ("", ".")
                     and Path(relative).suffix.casefold() in {".json", ".spknowledge"}
                     and not Path(relative).is_absolute() and ".." not in Path(relative).parts)
            workspace._reject_sensitive_relative(Path(relative))
            target = steps._safe_target(relative)
            _require(target is not None)
            pair = steps.path_snapshots(((None, relative),))
            _require(self._record_history(store.game_identity(root), "export_items", target,
                                          before=pair[0], after=pair[1],
                                          scope="saved", count=1) is not None)
        except Exception:
            # A completed export must never be retried because reporting failed.
            token = dict(key[1]).get(root)
            if token is not None:
                self._studio_step_warnings.add((root, token))

    def _step(self, action, root, target, pair, *, scope="saved"):
        try:
            recorded = self._record_history(store.game_identity(root), action, target,
                                            before=pair[0], after=pair[1], scope=scope, count=1)
            if recorded is None:
                self._warning = self._warning or "step_unavailable"
        except (OSError, ValueError):
            # A reporting failure must not turn a completed write into a failed operation.
            self._warning = self._warning or "step_unavailable"

    def _relative(self, path):
        return path.relative_to(self._root()).as_posix()

    def _open(self, relative):
        root = self._root()
        workspace._reject_sensitive_relative(Path(relative))
        path = workspace.resolve_in_root(root, relative)
        suffix = path.suffix.casefold()
        if suffix == ".sqlite3":
            document = store.open_database(root, path)
            self._clear_editor()
            self._database = document
        else:
            _require(suffix in {".json", ".jsonl"})
            document = workspace.open_document(root, path)
            _require(len(document.text.encode("utf-8")) <= _DOCUMENT_LIMIT)
            self._clear_editor()
            self._document = document
            self._draft = document.text

    def _set_draft(self, value, *, record=True):
        _require(self._document is not None)
        _require(len(value.encode("utf-8")) <= _DOCUMENT_LIMIT)
        workspace.ensure_formatted_document_fits(self._document, value, preserve_mixed=True)
        if workspace.normalize_newlines(value) == workspace.normalize_newlines(self._draft):
            return False
        before = self._draft
        self._draft = value
        if record:
            pair = steps.text_snapshots(before, value, jsonl=self._document.path.suffix.casefold() == ".jsonl")
            self._step("edit_draft", self._document.root, self._relative(self._document.path),
                       pair, scope="draft")
        return True

    def _row(self):
        _require(self._database is not None and self._record_id is not None)
        row = next((row for row in self._database.rows if row.id == self._record_id), None)
        _require(row is not None)
        return row

    def _snapshot(self, changed=False, *, studio_warning=False):
        path = self._editor_path()
        name = path.relative_to(self._roots[self._root_index]).as_posix() if path is not None else ""
        file_index = self._files.index(name) if name in self._files else -1
        records = []
        record_index = -1
        more = False
        document = self._draft if self._document is not None else ""
        if self._database is not None:
            start = self._page * _PAGE_SIZE
            page_rows = self._database.rows[start:start + _PAGE_SIZE]
            records = [f"{row.id}: {row.label} ({row.kind})" for row in page_rows]
            more = start + _PAGE_SIZE < len(self._database.rows)
            for index, row in enumerate(page_rows):
                if row.id == self._record_id:
                    record_index = index
                    document = _row_document(row)
                    break
        history = ()
        incomplete = False
        if self._root_index >= 0:
            try:
                identity = store.game_identity(self._roots[self._root_index])
                history = self._history.for_game(identity)[-500:]
                incomplete = identity in self._incomplete_history
            except (OSError, ValueError):
                pass
        result = {
            "roots": [str(root) for root in self._roots],
            "root_index": self._root_index,
            "files": list(self._files),
            "folders": list(self._folders),
            "file_index": file_index,
            "file_name": name,
            "document": document,
            "steps": [f"{item.number}: {item.action} | {_step_display_target(item)} | {item.scope}" for item in history],
            "step_changes": [_step_change(item) for item in history],
            "records": records,
            "record_index": record_index,
            "record_page": self._page,
            "more_records": more,
            "can_save": self._dirty(),
            "dirty": self._dirty(),
            "workspace_path": str(self._roots[self._root_index]) if self._root_index >= 0 else "",
            "root_token": self._root_tokens[self._roots[self._root_index]] if self._root_index >= 0 else "",
            "changed": changed,
        }
        if incomplete:
            result["step_history_incomplete"] = True
        if self._warning:
            result["warning"] = self._warning
        elif studio_warning and self._root_index >= 0:
            root = self._roots[self._root_index]
            if (root, self._root_tokens[root]) in self._studio_step_warnings:
                result["warning"] = "step_unavailable"
        if self._restore_target is not None:
            result["restore_target"] = self._restore_target[1]
        return result

    def _select_root(self, root):
        self._clean_required()
        if root in self._roots:
            index = self._roots.index(root)
            self._checked_root(index)
            if index == self._root_index:
                return False
        else:
            if self._studio is not None:
                self._studio.ensure_switch()
            _require(_json_size([str(item) for item in (*self._roots, root)]) <= _ROOT_LIST_JSON_LIMIT)
            root = store.register_game_root(root, self._roots)
            token = _root_token(root)
            self._roots.append(root)
            self._root_tokens[root] = token
            index = len(self._roots) - 1
        if self._studio is not None:
            self._studio.unbind()
        self._root_index = index
        self._clear_editor()
        self._refresh()
        return True

    def _save(self, value):
        _require(self._document is not None)
        previous = self._document
        _require(len(value.encode("utf-8")) <= _DOCUMENT_LIMIT)
        try:
            workspace.ensure_formatted_document_fits(previous, value, preserve_mixed=True)
        except workspace.DocumentTooLarge:
            self._warning = "document_too_large"
            return False
        if workspace.validate_document_text(value, previous.path.suffix):
            # Validation is known to precede all writes. Keep the previous snapshot.
            self._warning = "invalid_document"
            return False
        if workspace.normalize_newlines(value) == workspace.normalize_newlines(previous.text):
            self._draft = previous.text
            return False
        # Commit the editor state only after validation and the atomic save succeed.
        try:
            saved = workspace.save_document(self._root(), previous, value, preserve_mixed=True)
        except workspace.DocumentTooLarge:
            self._warning = "document_too_large"
            return False
        self._document = saved
        self._draft = saved.text
        if saved.snapshot == previous.snapshot:
            return False
        pair = steps.text_snapshots(previous.text, saved.text,
                                    jsonl=saved.path.suffix.casefold() == ".jsonl")
        self._step("save_text", saved.root, self._relative(saved.path), pair)
        self._refresh()
        return True

    def _organization_document(self, root):
        """Recheck the selected clean document before a name or location change."""
        self._clean_required()
        previous = self._document
        _require(previous is not None and previous.root == root
                 and self._draft == previous.text)
        relative = previous.path.relative_to(root).as_posix()
        _require(relative in self._files and previous.path.suffix.casefold() in {".json", ".jsonl"})
        path = workspace.resolve_in_root(root, _organization_path(relative))
        _require(path == previous.path)
        info = path.lstat()
        _require(stat.S_ISREG(info.st_mode) and not workspace._stat_is_reparse_point(info)
                 and info.st_ino > 0 and info.st_nlink == 1
                 and info.st_ino == previous.snapshot.file_id)
        parent_identity = workspace._transaction_directory(path.parent)
        current = workspace.open_document(root, path)
        _require(current.snapshot == previous.snapshot
                 and workspace._transaction_directory(path.parent) == parent_identity
                 and workspace._transaction_stamp(path)[:2] == (info.st_dev, info.st_ino))
        self._root()
        return previous, relative, parent_identity

    def _organization_refresh(self, root, relative=None, previous=None):
        """Report a completed change even if the subsequent scan or reopen fails."""
        if previous is not None:
            self._clear_editor()
        try:
            self._refresh()
            self._root()
        except (OSError, ValueError, RuntimeError):
            self._clear_editor()
            self._files = []
            self._folders = []
            self._warning = self._warning or "scan_failed"
            return
        if previous is not None:
            try:
                _require(relative in self._files)
                reopened = workspace.open_document(root, relative)
                _require(reopened.snapshot == previous.snapshot)
                self._root()
                self._document, self._draft = reopened, reopened.text
            except (OSError, ValueError, RuntimeError):
                self._warning = self._warning or "open_failed"

    def _organize(self, action, value):
        self._clean_required()
        root = self._root()
        if action != "new_folder" and self._database is not None:
            # A separate process may create SQLite sidecars while the file is moved.
            self._warning = "sqlite_organization_unavailable"
            return False
        if action == "new_folder":
            path = _organization_path(value)
            parent = workspace.resolve_in_root(root, path.parent)
            _require(parent.is_dir())
            self._root()
            created = workspace.create_folder(root, parent, path.name)
            relative = created.relative_to(root).as_posix()
            self._step("create_folder", root, relative, steps.path_snapshots(((None, relative),)))
            self._organization_refresh(root)
            return True
        previous, old_relative, parent_identity = self._organization_document(root)
        source = previous.path
        if action == "rename_file":
            name = _organization_path(value, single=True).name
            _require(Path(name).suffix == source.suffix)
            if os.path.normcase(name) == os.path.normcase(source.name):
                return False
            self._root()
            target = source.parent / name
            step_action = "rename_item"
        else:
            folder = _organization_path(value, root_allowed=True)
            destination = workspace.resolve_in_root(root, folder)
            _require(destination.is_dir())
            if destination == source.parent:
                return False
            self._root()
            target = destination / source.name
            step_action = "move_items"
        self._root()
        target = workspace.move_document_guarded(
            root, source, target, expected=previous.snapshot,
            root_token=self._root_tokens[root], source_parent=parent_identity)
        new_relative = target.relative_to(root).as_posix()
        self._step(step_action, root, old_relative,
                   steps.path_snapshots(((old_relative, new_relative),)))
        self._organization_refresh(root, new_relative, previous)
        return True

    def _check_record_target(self, action, params):
        root = self._root()
        database = self._database
        _require(database is not None and self._document is None and database.root == root)
        token, relative, expected = params["root_token"], params["database"], params["record_id"]
        _require(type(token) is str and re.fullmatch(r"[0-9a-f]{64}", token, re.ASCII)
                 and token == self._root_tokens[root])
        # Compare the wire string to the selected path without resolving caller input.
        _require(type(relative) is str and relative == database.path.relative_to(root).as_posix())
        if expected is None:
            _require(action == "record_create" and self._record_id is None)
        else:
            _require(type(expected) is int and 0 < expected <= (1 << 63) - 1
                     and type(self._record_id) is int and expected == self._record_id)
            start = self._page * _PAGE_SIZE
            _require(any(row.id == expected for row in database.rows[start:start + _PAGE_SIZE]))

    def _database_change(self, op, value):
        _require(self._database is not None)
        previous = self._database
        old_row = None if op == "record_create" else self._row()
        if op == "record_delete":
            updated = store.delete_record(previous, old_row.id)
            new_row = None
            action = "database_row_delete"
        else:
            fields = _record_fields(value)
            _require(len(json.dumps(fields, ensure_ascii=False, allow_nan=False, indent=2)
                         .encode("utf-8")) <= _DOCUMENT_LIMIT)
            if op == "record_create":
                updated = store.insert_record(previous, **fields)
                new_row = updated.rows[-1]
                action = "database_row_insert"
            else:
                updated = store.update_record(previous, old_row.id, **fields)
                new_row = next(row for row in updated.rows if row.id == old_row.id)
                action = "database_row_update"
        if updated.rows == previous.rows:
            return False
        self._database = updated
        self._record_id = new_row.id if new_row is not None else None
        if self._record_id is not None:
            position = next(i for i, row in enumerate(updated.rows) if row.id == self._record_id)
            self._page = position // _PAGE_SIZE
        else:
            self._page = min(self._page, max(0, (len(updated.rows) - 1) // _PAGE_SIZE))
        pair = steps.row_snapshots(old_row, new_row)
        self._step(action, updated.root, self._relative(updated.path), pair)
        self._refresh()
        return True

    # OpenAI-Codex_WorkspaceCopies: One reviewed transfer may exist at a time.
    def _plan_transfer(self, kind, value):
        root = self._root()
        roots = tuple(self._checked_root(i) for i in range(len(self._roots)))
        if kind == "import":
            source = workspace._external_source(_absolute(value))
            source = store.validate_transfer_path(source, roots, directory=source.is_dir())
            plan = workspace.plan_import_entries(root, (source,), root)
            destination = root
            target = root / plan.items[0].name
        else:
            def unique(pairs):
                result = {}
                for key, item in pairs:
                    _require(key not in result)
                    result[key] = item
                return result

            request = json.loads(value, object_pairs_hook=unique)
            _require(type(request) is dict and set(request) == {"item", "folder"}
                     and all(type(item) is str for item in request.values()))
            relative = request["item"]
            _require(relative and "\\" not in relative and ":" not in relative and "\0" not in relative
                     and not Path(relative).is_absolute() and not Path(relative).drive
                     and all(part not in {"", ".", ".."} for part in relative.split("/")))
            workspace._reject_sensitive_relative(Path(relative))
            source = workspace.resolve_in_root(root, relative)
            _require(source != root)
            destination = store.validate_transfer_path(
                _absolute(request["folder"]), roots, directory=True)
            plan = workspace.plan_export_entries(root, (source,), destination)
            target = plan.targets[0]
        fingerprint = (workspace._transaction_stamp(root),
                       workspace._transaction_stamp(destination),
                       workspace._transaction_directory(source.parent),
                       workspace._rollback_tree(source, verify_contents=False))
        self._root()
        return plan, fingerprint, source, target

    def _transfer_plan(self, kind, value, confirmed):
        _require(not confirmed)
        self._clean_required()
        plan, fingerprint, source, target = self._plan_transfer(kind, value)
        # OpenAI-Codex_WorkspaceCopies: Empty directories are valid transfer items.
        _require(len(plan.items) == 1)
        directory = plan.items[0].is_directory
        files, size = plan.total_files, plan.total_bytes
        _require(type(directory) is bool and type(files) is int and type(size) is int
                 and 0 <= files <= workspace.MAX_SCAN_ENTRIES
                 and 0 <= size <= workspace.MAX_FOLDER_BYTES
                 and (files != 0 or (directory and size == 0))
                 and (directory or files == 1))
        ticket = secrets.token_hex(16)
        token = self._root_tokens[self._root()]
        self._transfer = (ticket, kind, value, token, plan, fingerprint)
        return {"kind": kind, "ticket": ticket, "root_token": token,
                "source": str(source), "target": str(target),
                "files": files, "bytes": size, "directory": directory}

    def _transfer_finish(self, previous, value, confirmed, *, apply):
        _require(previous is not None and type(value) is str
                 and re.fullmatch(r"[0-9a-f]{32}", value, re.ASCII)
                 and value == previous[0] and confirmed is apply)
        self._clean_required()
        if not apply:
            return self._snapshot()
        _ticket, kind, request, token, plan, fingerprint = previous
        _require(self._root_tokens[self._root()] == token)
        current, current_fingerprint, _source, target = self._plan_transfer(kind, request)
        _require(current == plan and current_fingerprint == fingerprint)
        self._root()
        if kind == "import":
            targets = workspace.execute_import_plan(plan)
            relative = target.relative_to(plan.root).as_posix()
            pair = steps.path_snapshots(((None, relative),))
            action = "import_items"
        else:
            targets = workspace.execute_export_plan(plan)
            relative = plan.items[0].source.relative_to(plan.root).as_posix()
            pair = steps.exported_copy_snapshots(relative)
            action = "export_items"
        _require(len(targets) == 1)
        self._step(action, plan.root, relative, pair)
        if kind == "import":
            self._refresh()
        return self._snapshot(changed=True)

    def _reload_file(self):
        self._clean_required()
        root = self._root()
        path = self._editor_path()
        _require(path is not None and (self._document is not None or self._database is not None))
        relative = self._relative(path)
        _require(workspace.resolve_in_root(root, relative) == path
                 and path.suffix.casefold() in {".json", ".jsonl", ".sqlite3"})
        previous = (self._document, self._database, self._draft, self._record_id, self._page)
        try:
            self._open(relative)
            self._root()
            _require(self._editor_path() == path)
            return self._snapshot(changed=True)
        except BaseException:
            self._document, self._database, self._draft, self._record_id, self._page = previous
            raise

    def handle(self, op: str, params: dict) -> dict:
        # OpenAI-Codex_WorkspaceFixR: Studio routes revoke their own previews.
        # Every other request revokes transient authority before validation.
        previous_transfer, self._transfer = self._transfer, None
        if type(op) is not str or op not in {"workspace_studio", "workspace_knowledge", "workspace_video"}:
            if self._studio is not None:
                self._studio.revoke()
        _require(not self._closed and type(op) is str and op.startswith("workspace_"))
        if op in {"workspace_studio", "workspace_knowledge", "workspace_video"}:
            return self._studio_handle(op, params)
        checked_action = _CHECKED_RECORD_OPS.get(op)
        action = checked_action or op[len("workspace_"):]
        if checked_action is not None:
            _require(type(params) is dict and set(params) == {
                "value", "confirmed", "root_token", "database", "record_id"})
            _require(params["confirmed"] is True)
        else:
            _require(action in _OPS and type(params) is dict and set(params) == {"value", "confirmed"})
        value, confirmed = params["value"], params["confirmed"]
        _require(type(value) is str and type(confirmed) is bool and "\x00" not in value)
        limit = _DOCUMENT_LIMIT if action in {"edit", "save"} else _REQUEST_LIMIT
        _require(len(value.encode("utf-8")) <= limit)
        self._warning = ""
        # Opening or switching checks the destination separately. Discard never writes.
        if self._root_index >= 0 and action not in {"root_open", "root_switch", "discard"}:
            self._root()
        if checked_action is not None:
            self._check_record_target(checked_action, params)
        if action in {"root_create", "new_json", "new_db", "new_folder", "rename_file", "move_file",
                      "save", "discard", "trash", "restore",
                      "record_create", "record_save", "record_delete"} and not confirmed:
            self._warning = "confirmation_required"
            return self._snapshot()
        try:
            if action in {"import_plan", "export_plan"}:
                return self._transfer_plan(action.split("_")[0], value, confirmed)
            if action in {"transfer_apply", "transfer_cancel"}:
                return self._transfer_finish(previous_transfer, value, confirmed, apply=action == "transfer_apply")
            if action == "reload_file":
                _require(value == "" and confirmed)
                return self._reload_file()
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            raise ValueError("workspace_transfer") from None
        changed = False
        if action in {"files", "discard", "trash", "restore", "db", "record_delete"}:
            _require(value == "")
        if action == "root_open":
            root = store.register_game_root(_absolute(value))
            changed = self._select_root(root)
        elif action == "root_create":
            self._clean_required()
            if self._studio is not None:
                self._studio.ensure_switch()
            path = _absolute(value)
            _require(bool(path.name))
            _require(_json_size([str(item) for item in (*self._roots, path)]) <= _ROOT_LIST_JSON_LIMIT)
            root = store.create_game_root(path.parent, path.name, self._roots)
            changed = self._select_root(root)
            pair = steps.path_snapshots(((None, "."),))
            self._step("create_game_folder", root, ".", pair)
        elif action == "root_switch":
            index = _index(value, len(self._roots))
            self._checked_root(index)
            if index != self._root_index:
                self._clean_required()
                store.register_game_root(self._roots[index])
                if self._studio is not None:
                    self._studio.unbind()
                self._root_index = index
                self._clear_editor()
                self._refresh()
                changed = True
        elif action == "files":
            self._refresh()
        elif action == "file_open":
            relative = self._files[_index(value, len(self._files))]
            if self._editor_path() is None or self._relative(self._editor_path()) != relative:
                self._clean_required()
                self._open(relative)
                changed = True
        elif action == "recheck_file":
            _require(not confirmed and self._document is not None
                     and self._draft == self._document.text)
            index = _index(value, len(self._files))
            root = self._root()
            relative = self._files[index]
            _require(self._document.root == root and self._document.path.suffix.casefold() in {".json", ".jsonl"}
                     and self._relative(self._document.path) == relative)
            path = workspace.resolve_in_root(root, relative)
            _require(path == self._document.path)
            # Restore the old editor if reading or publishing the snapshot fails.
            previous = (self._document, self._database, self._draft, self._record_id, self._page)
            try:
                self._open(relative)
                return self._snapshot(changed=True)
            except BaseException:
                self._document, self._database, self._draft, self._record_id, self._page = previous
                raise
        elif action in {"new_folder", "rename_file", "move_file"}:
            changed = self._organize(action, value)
        elif action in {"new_json", "new_db"}:
            self._clean_required()
            root = self._root()
            path = Path(value)
            suffixes = {".sqlite3"} if action == "new_db" else {".json", ".jsonl"}
            _require(not path.is_absolute() and not path.drive and ".." not in path.parts
                     and "\\" not in value and path.suffix.casefold() in suffixes)
            workspace._reject_sensitive_relative(path)
            folder = workspace.resolve_in_root(root, path.parent)
            if action == "new_db":
                database = store.create_database(root, folder / path.name)
                created, size = database.path, database.snapshot.size
            else:
                content = "{}\n" if path.suffix.casefold() == ".json" else ""
                created = workspace.create_file(root, folder, path.name, content)
                size = len(content.encode("utf-8"))
            self._step("create_file", root, created.relative_to(root).as_posix(),
                       (steps.file_snapshot(path.as_posix(), present=False, size_bytes=None),
                        steps.file_snapshot(path.as_posix(), present=True, size_bytes=size)))
            self._clear_editor()
            try:
                self._open(created.relative_to(root).as_posix())
            except (OSError, ValueError):
                self._warning = "open_failed"
            warning = self._warning
            self._refresh()
            self._warning = self._warning or warning
            changed = True
        elif action == "edit":
            changed = self._set_draft(value)
        elif action == "save":
            changed = self._save(value)
        elif action == "discard":
            if self._dirty():
                self._draft = self._document.text
                changed = True
        elif action == "trash":
            self._clean_required()
            root = self._root()
            path = self._editor_path()
            _require(path is not None)
            relative = self._relative(path)
            plan = workspace.plan_recovery(root, (path,))
            current = (workspace.open_document(root, path) if self._document is not None
                       else store.open_database(root, path))
            previous = self._document if self._document is not None else self._database
            _require(current.snapshot == previous.snapshot)
            workspace.trash_entries(root, (path,), expected=plan)
            self._clear_editor()
            self._step("move_to_recovery", root, relative, steps.path_snapshots(((relative, None),)))
            self._refresh()
            changed = True
        elif action == "restore":
            root = self._root()
            _require(self._restore_target is not None)
            expected = self._restore_target
            removed = workspace.list_recoverable_deletions(root)
            _require(bool(removed))
            first = removed[0]
            _require((first["bucket_id"], first["relative_path"], first["deleted_ns"]) == expected)
            workspace.restore_recoverable_item(root, expected[0], expected[1])
            self._step("restore_recovery_item", root, expected[1],
                       steps.path_snapshots(((None, expected[1]),)))
            self._refresh()
            changed = True
        elif action == "db":
            _require(self._database is not None)
        elif action == "db_page":
            _require(self._database is not None and value in {"-1", "1"})
            page = self._page + int(value)
            last = max(0, (len(self._database.rows) - 1) // _PAGE_SIZE)
            if 0 <= page <= last and page != self._page:
                self._page = page
                self._record_id = None
                changed = True
        elif action == "record":
            _require(self._database is not None)
            start = self._page * _PAGE_SIZE
            page_rows = self._database.rows[start:start + _PAGE_SIZE]
            row = page_rows[_index(value, len(page_rows))]
            _row_document(row)
            changed = self._record_id != row.id
            self._record_id = row.id
        elif action in {"record_create", "record_save", "record_delete"}:
            changed = self._database_change(action, value)
        # OpenAI-Codex_StepsWarningAJ: Keep each root's warning until its file list is explicitly refreshed.
        snapshot = self._snapshot(changed, studio_warning=action in {"root_open", "root_switch", "files"})
        if action == "files" and not self._warning and snapshot.get("warning") == "step_unavailable":
            root = self._roots[self._root_index]
            self._studio_step_warnings.discard((root, self._root_tokens[root]))
        return snapshot


# OpenAI-Codex_WorkspaceData
# OpenAI-Codex_RootSession
# OpenAI-Codex_StudioHost56
# OpenAI-Codex_LegacyRecordsHost

# OpenAI-Codex_WorkspaceFixR
