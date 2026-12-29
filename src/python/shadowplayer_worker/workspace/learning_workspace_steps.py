"""Bounded, privacy-safe in-memory history for learning workspace operations.

The module never persists Steps and never records source text, row payloads, or
absolute paths. OpenAI-Codex_steps36.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import re
from typing import Callable, Literal


SnapshotKind = Literal["json_text", "jsonl_text", "sqlite_row", "file", "paths"]
ValueKind = Literal["number", "boolean", "null"]
StepScope = Literal["draft", "saved"]

DEFAULT_MAX_STEPS = 500
MAX_HISTORY_STEPS = 10_000
MAX_COUNT = 1_000_000
MAX_SNAPSHOT_METRIC = (1 << 63) - 1
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_JSONL_SCAN_LINES = 4_096
MAX_JSON_DEPTH = 20
MAX_JSON_NODES = 8_192
MAX_DETAILS = 64
MAX_PATH_CHANGES = 64
MAX_PATH_SCAN = 100_000
MAX_PATH_LENGTH = 240
MAX_TARGET_LENGTH = 160
MAX_SUMMARY_LENGTH = 512
MAX_SAFE_NUMBER = 1_000_000_000_000

__all__ = (
    "Step",
    "StepHistory",
    "StepSnapshot",
    "StepValue",
    "file_snapshot",
    "path_snapshots",
    "row_snapshots",
    "text_snapshots",
)

_GAME_ID_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_ACTION_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
_FIELD_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_PATH_FIELD_RE = re.compile(r"\.([A-Za-z][A-Za-z0-9_-]{0,63})")
_PATH_INDEX_RE = re.compile(r"\[(\d{1,10})\]")
_PATH_LINE_RE = re.compile(r"\[line (\d{1,10})\]")
_PATH_PLACEHOLDER_RE = re.compile(r"\.\[(field|redacted)\]")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:")
_ABSOLUTE_FRAGMENT_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
_SENSITIVE_WORDS = {
    "apikey", "auth", "credential", "credentials", "key", "password",
    "passwd", "privatekey", "secret", "secrets", "token",
}
_SENSITIVE_SUFFIXES = {".env", ".key", ".pem", ".p12", ".pfx", ".pkcs8"}
_SAFE_JSON_FIELDS = {
    "action", "action_id", "active", "ai_mode", "algorithm", "buttons", "confidence",
    "count", "dx", "dy", "episode", "frame", "frame_id", "id", "index", "input",
    "kind", "label", "left", "level", "line", "mode", "name", "observation",
    "position", "prediction", "result", "right", "sample", "samples", "sample_id", "score",
    "source", "state", "step", "success", "target", "time", "timestamp", "type",
    "valid", "value", "version", "x", "y",
}
_SAFE_NUMERIC_FIELDS = {
    "action", "action_id", "confidence", "count", "dx", "dy", "episode", "frame",
    "frame_id", "id", "index", "left", "level", "line", "right", "sample_id",
    "score", "step", "time", "timestamp", "version", "x", "y",
}
_SAFE_BOOLEAN_FIELDS = {"active", "success", "valid"}
_MISSING = object()
_JSONL_UNSCANNED = object()


@dataclass(frozen=True)
class StepValue:
    """A changed JSON/row value safe to retain in memory."""

    path: str
    kind: ValueKind
    value: int | float | bool | None


@dataclass(frozen=True)
class StepSnapshot:
    """A bounded before/after view containing metadata and safe scalar diffs."""

    kind: SnapshotKind
    present: bool
    count: int
    size_bytes: int | None = None
    line_count: int | None = None
    valid_count: int | None = None
    invalid_count: int | None = None
    values: tuple[StepValue, ...] = ()
    hidden_paths: tuple[str, ...] = ()
    paths: tuple[str | None, ...] = ()
    changed: bool = False
    omitted_count: int = 0


@dataclass(frozen=True)
class Step:
    """One successful semantic operation in a bounded workspace session."""

    number: int
    game_id: str
    time: str
    action: str
    target: str
    scope: StepScope
    before: StepSnapshot
    after: StepSnapshot
    summary: str
    count: int


class _DiffCollector:
    def __init__(self, snapshot_kind: SnapshotKind) -> None:
        self.snapshot_kind = snapshot_kind
        self.before_values: list[StepValue] = []
        self.after_values: list[StepValue] = []
        self.hidden_paths: list[str] = []
        self.omitted_count = 0
        self._detail_count = 0

    def add(
        self,
        path: str,
        before_value: object,
        after_value: object,
        *,
        before_present: bool = True,
        after_present: bool = True,
        force_hidden: bool = False,
    ) -> None:
        safe_path = _validate_value_path(path, self.snapshot_kind)
        if safe_path is None:
            self._add_hidden(path)
            return
        if force_hidden or not before_present or not after_present:
            self._add_hidden(safe_path)
            return
        before_safe = _safe_scalar(before_value, safe_path)
        after_safe = _safe_scalar(after_value, safe_path)
        if before_safe is None or after_safe is None:
            self._add_hidden(safe_path)
            return
        if (
            _validate_value_path(safe_path, self.snapshot_kind, before_safe[0]) is None
            or _validate_value_path(safe_path, self.snapshot_kind, after_safe[0]) is None
        ):
            self._add_hidden(safe_path)
            return
        if self._detail_count >= MAX_DETAILS:
            self.omitted_count += 1
            return
        before_kind, before_display = before_safe
        after_kind, after_display = after_safe
        self.before_values.append(StepValue(safe_path, before_kind, before_display))
        self.after_values.append(StepValue(safe_path, after_kind, after_display))
        self._detail_count += 1

    def _add_hidden(self, path: str) -> None:
        path = _sanitize_hidden_path(path, self.snapshot_kind)
        if path in self.hidden_paths:
            return
        if len(self.hidden_paths) >= MAX_DETAILS:
            self.omitted_count += 1
            return
        self.hidden_paths.append(path)


def text_snapshots(
    before_text: str,
    after_text: str,
    *,
    jsonl: bool = False,
) -> tuple[StepSnapshot, StepSnapshot]:
    """Return safe JSON/JSONL snapshots without retaining either text value."""
    kind: SnapshotKind = "jsonl_text" if jsonl is True else "json_text"
    if type(before_text) is not str or type(after_text) is not str or type(jsonl) is not bool:
        return _empty_pair(kind)

    before_size = _bounded_size(before_text)
    after_size = _bounded_size(after_text)
    before_lines = _line_count(before_text)
    after_lines = _line_count(after_text)
    changed = before_text != after_text
    if not changed:
        return (
            StepSnapshot(kind, True, 1, before_size, before_lines),
            StepSnapshot(kind, True, 1, after_size, after_lines),
        )

    collector = _DiffCollector(kind)
    if before_size is None or after_size is None:
        collector._add_hidden("$")
        collector.omitted_count = 1
    elif jsonl:
        _collect_jsonl_diff(before_text, after_text, collector)
    else:
        _collect_json_diff(before_text, after_text, collector)

    if not collector.before_values and not collector.after_values and not collector.hidden_paths:
        collector._add_hidden("$")
    return _snapshot_pair(
        kind,
        changed=True,
        before_size=before_size,
        after_size=after_size,
        before_lines=before_lines,
        after_lines=after_lines,
        collector=collector,
    )


def row_snapshots(
    before_row: Mapping[str, object] | object | None,
    after_row: Mapping[str, object] | object | None,
) -> tuple[StepSnapshot, StepSnapshot]:
    """Summarize only id, label, kind, and payload from two row-like values."""
    if before_row is None and after_row is None:
        return (
            StepSnapshot("sqlite_row", False, 0),
            StepSnapshot("sqlite_row", False, 0),
        )

    before_fields = _row_fields(before_row)
    after_fields = _row_fields(after_row)
    if before_fields is None or after_fields is None:
        return _empty_pair("sqlite_row")

    before_readable = any(value is not _MISSING for value in before_fields.values())
    after_readable = any(value is not _MISSING for value in after_fields.values())
    if (before_row is not None and not before_readable) or (after_row is not None and not after_readable):
        return _empty_pair("sqlite_row")

    changed = (before_row is None) != (after_row is None) or any(
        not _values_equal(before_fields.get(name, _MISSING), after_fields.get(name, _MISSING))
        for name in ("id", "label", "kind", "payload")
    )
    collector = _DiffCollector("sqlite_row")
    if changed:
        for name in ("id", "label", "kind", "payload"):
            before_value = before_fields.get(name, _MISSING)
            after_value = after_fields.get(name, _MISSING)
            if _values_equal(before_value, after_value):
                continue
            path = f"$.{name}"
            if name == "id" and (before_value is _MISSING or after_value is _MISSING):
                existing = after_value if before_value is _MISSING else before_value
                safe = _safe_scalar(existing, path)
                if safe is None:
                    collector._add_hidden(path)
                elif before_value is _MISSING:
                    collector.after_values.append(StepValue(path, safe[0], safe[1]))
                else:
                    collector.before_values.append(StepValue(path, safe[0], safe[1]))
                continue
            if before_value is _MISSING or after_value is _MISSING:
                collector._add_hidden(path)
                continue
            if name == "payload":
                before_payload = _decode_payload(before_value)
                after_payload = _decode_payload(after_value)
                _collect_value_diff(before_payload, after_payload, path, collector)
            else:
                collector.add(path, before_value, after_value, force_hidden=name in ("label", "kind"))
        if not collector.before_values and not collector.after_values and not collector.hidden_paths:
            collector._add_hidden("$.[row]")

        if before_row is not None and after_row is not None:
            before_id = before_fields.get("id", _MISSING)
            after_id = after_fields.get("id", _MISSING)
            if _values_equal(before_id, after_id):
                safe_id = _safe_scalar(after_id, "$.id")
                if safe_id is not None:
                    collector.before_values.append(StepValue("$.id", safe_id[0], safe_id[1]))
                    collector.after_values.append(StepValue("$.id", safe_id[0], safe_id[1]))

    return (
        StepSnapshot(
            "sqlite_row", before_row is not None, 1 if before_row is not None else 0,
            values=tuple(collector.before_values),
            hidden_paths=tuple(collector.hidden_paths), changed=changed,
            omitted_count=collector.omitted_count,
        ),
        StepSnapshot(
            "sqlite_row", after_row is not None, 1 if after_row is not None else 0,
            values=tuple(collector.after_values),
            hidden_paths=tuple(collector.hidden_paths), changed=changed,
            omitted_count=collector.omitted_count,
        ),
    )


def path_snapshots(
    changes: Iterable[tuple[str | None, str | None]],
) -> tuple[StepSnapshot, StepSnapshot]:
    """Summarize path additions, removals, and moves as one bounded batch."""
    before_paths: list[str | None] = []
    after_paths: list[str | None] = []
    hidden_paths: list[str] = []
    total = 0
    before_count = 0
    after_count = 0
    raw_changed = False
    omitted = 0
    try:
        iterator = iter(changes)
    except (TypeError, ValueError):
        return _empty_pair("paths")

    try:
        try:
            declared_length = len(changes)  # type: ignore[arg-type]
        except (TypeError, AttributeError, OverflowError):
            declared_length = None
        for item in iterator:
            if total >= MAX_PATH_SCAN:
                remaining = declared_length - total if declared_length is not None else 1
                omitted += max(1, remaining)
                break
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                omitted += 1
                total += 1
                continue
            before_raw, after_raw = item
            if before_raw is not None and type(before_raw) is not str:
                before_raw = None
            if after_raw is not None and type(after_raw) is not str:
                after_raw = None
            if before_raw != after_raw:
                raw_changed = True
            total += 1
            if before_raw is not None:
                before_count += 1
            if after_raw is not None:
                after_count += 1
            if len(before_paths) >= MAX_PATH_CHANGES:
                omitted += 1
                continue
            before_safe, before_hidden = _sanitize_path(before_raw)
            after_safe, after_hidden = _sanitize_path(after_raw)
            before_paths.append(before_safe)
            after_paths.append(after_safe)
            if before_hidden or after_hidden:
                hidden_paths.append("[path hidden]")
    except Exception:
        return _empty_pair("paths")

    before_snapshot = StepSnapshot(
        "paths", before_count > 0, before_count,
        hidden_paths=tuple(dict.fromkeys(hidden_paths[:MAX_DETAILS])),
        paths=tuple(before_paths), changed=raw_changed,
        omitted_count=min(omitted, MAX_COUNT),
    )
    after_snapshot = StepSnapshot(
        "paths", after_count > 0, after_count,
        hidden_paths=tuple(dict.fromkeys(hidden_paths[:MAX_DETAILS])),
        paths=tuple(after_paths), changed=raw_changed,
        omitted_count=min(omitted, MAX_COUNT),
    )
    return before_snapshot, after_snapshot


# OpenAI-Codex_WorkspaceStepsAQ: The source remains in place; the copy is external.
def exported_copy_snapshots(source: str) -> tuple[StepSnapshot, StepSnapshot]:
    """Describe a verified export without inventing its destination."""
    safe, hidden = _sanitize_path(source)
    paths = (safe,)
    concealed = ("[path hidden]",) if hidden else ()
    before = StepSnapshot("paths", True, 1, paths=paths, hidden_paths=concealed)
    after = StepSnapshot("paths", True, 1, paths=paths,
                         hidden_paths=tuple(dict.fromkeys((*concealed, "[path hidden]"))),
                         changed=True)
    return before, after


def file_snapshot(
    path: str,
    *,
    present: bool,
    size_bytes: int | None,
) -> StepSnapshot:
    """Return safe presence and size metadata for one file path."""
    safe_path, hidden = _sanitize_path(path)
    valid_present = type(present) is bool and present
    size = _bounded_metric(size_bytes, allow_none=True)
    if not valid_present:
        size = None
    return StepSnapshot(
        "file", valid_present, 1 if valid_present else 0,
        size_bytes=size,
        hidden_paths=("[path hidden]",) if hidden else (),
        paths=(safe_path,),
    )


class StepHistory:
    """Keep globally numbered Steps in a bounded deque, partitioned by game ID."""

    def __init__(
        self,
        max_steps: int = DEFAULT_MAX_STEPS,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if type(max_steps) is not int or not 1 <= max_steps <= MAX_HISTORY_STEPS:
            raise ValueError("max_steps must be between 1 and 10000")
        self.max_steps = max_steps
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._steps: deque[Step] = deque()
        self._next_number = 1

    # OpenAI-Codex_SourceCode02: Identify the oldest Step before a successful append.
    @property
    def next_eviction(self) -> tuple[str, int] | None:
        """Return the game ID and number that the next successful record would evict."""
        if len(self._steps) < self.max_steps:
            return None
        oldest = self._steps[0]
        return oldest.game_id, oldest.number

    def record(
        self,
        game_id: str,
        action: str,
        target: str,
        *,
        before: StepSnapshot,
        after: StepSnapshot,
        scope: StepScope = "saved",
        count: int | None = None,
    ) -> Step | None:
        """Record a completed change; invalid/unsafe records are ignored."""
        try:
            normalized_game = _safe_game_id(game_id)
            normalized_action = _safe_action(action)
            normalized_target = _safe_target(target)
            normalized_before = _normalize_snapshot(before)
            normalized_after = _normalize_snapshot(after)
            if (
                normalized_game is None
                or normalized_action is None
                or normalized_target is None
                or normalized_before is None
                or normalized_after is None
                or scope not in ("draft", "saved")
                or type(scope) is not str
            ):
                return None
            if not _pair_changed(normalized_before, normalized_after):
                return None
            affected = _bounded_count(count, allow_none=True)
            if count is not None and affected is None:
                return None
            if affected is None:
                affected = _default_step_count(normalized_before, normalized_after)
            if affected < 1:
                return None
            stamp = self._format_time(self._clock())
            if stamp is None:
                return None
            summary = _build_summary(
                normalized_action, normalized_target, normalized_before, normalized_after,
            )
            step = Step(
                self._next_number,
                normalized_game,
                stamp,
                normalized_action,
                normalized_target,
                scope,
                normalized_before,
                normalized_after,
                summary[:MAX_SUMMARY_LENGTH],
                min(affected, MAX_COUNT),
            )
            self._append(step)
            return step
        except Exception:
            # Step reporting must not turn a completed workspace operation into a failure.
            return None

    def for_game(
        self,
        game_id: str,
        *,
        scope: StepScope | None = None,
    ) -> tuple[Step, ...]:
        normalized_game = _safe_game_id(game_id)
        if normalized_game is None or (scope is not None and scope not in ("draft", "saved")):
            return ()
        return tuple(
            step for step in self._steps
            if step.game_id == normalized_game and (scope is None or step.scope == scope)
        )

    def close_game(self, game_id: str) -> int:
        """Clear one game's Steps; the global Step number remains monotonic."""
        normalized_game = _safe_game_id(game_id)
        if normalized_game is None:
            return 0
        retained = [step for step in self._steps if step.game_id != normalized_game]
        removed = len(self._steps) - len(retained)
        self._steps = deque(retained)
        return removed

    def _append(self, step: Step) -> None:
        while len(self._steps) >= self.max_steps:
            self._steps.popleft()
        self._steps.append(step)
        self._next_number += 1

    @staticmethod
    def _format_time(value: object) -> str | None:
        if not isinstance(value, datetime):
            return None
        try:
            stamp = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
            return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        except (OverflowError, ValueError):
            return None


def _empty_pair(kind: SnapshotKind) -> tuple[StepSnapshot, StepSnapshot]:
    return StepSnapshot(kind, False, 0), StepSnapshot(kind, False, 0)


def _snapshot_pair(
    kind: SnapshotKind,
    *,
    changed: bool,
    before_size: int | None = None,
    after_size: int | None = None,
    before_lines: int | None = None,
    after_lines: int | None = None,
    collector: _DiffCollector,
) -> tuple[StepSnapshot, StepSnapshot]:
    common = {
        "kind": kind,
        "present": True,
        "count": 1,
        "changed": changed,
        "hidden_paths": tuple(collector.hidden_paths),
        "omitted_count": min(collector.omitted_count, MAX_COUNT),
    }
    return (
        StepSnapshot(
            **common,
            size_bytes=before_size,
            line_count=before_lines,
            values=tuple(collector.before_values),
        ),
        StepSnapshot(
            **common,
            size_bytes=after_size,
            line_count=after_lines,
            values=tuple(collector.after_values),
        ),
    )


def _collect_json_diff(before_text: str, after_text: str, collector: _DiffCollector) -> None:
    try:
        before_value = json.loads(before_text)
        after_value = json.loads(after_text)
    except (json.JSONDecodeError, RecursionError, ValueError, TypeError):
        collector._add_hidden("$")
        return
    before_flat, before_truncated = _flatten_json(before_value)
    after_flat, after_truncated = _flatten_json(after_value)
    _diff_flattened(before_flat, after_flat, collector)
    if before_truncated or after_truncated:
        collector._add_hidden("$.[additional fields]")
        collector.omitted_count += 1


def _collect_jsonl_diff(before_text: str, after_text: str, collector: _DiffCollector) -> None:
    before_line_count = _line_count(before_text)
    after_line_count = _line_count(after_text)
    scanned = min(max(before_line_count, after_line_count), MAX_JSONL_SCAN_LINES)
    before_iter = _line_iterator(before_text)
    after_iter = _line_iterator(after_text)
    for index in range(scanned):
        before_line = next(before_iter, _MISSING)
        after_line = next(after_iter, _MISSING)
        if before_line is _MISSING and after_line is _MISSING:
            break
        if before_line == after_line:
            continue
        prefix = f"$[line {index + 1}]"
        if before_line is _MISSING or after_line is _MISSING:
            collector._add_hidden(prefix)
            continue
        try:
            before_value = json.loads(before_line)
            after_value = json.loads(after_line)
        except (json.JSONDecodeError, RecursionError, ValueError, TypeError):
            collector._add_hidden(prefix)
            continue
        before_flat, before_truncated = _flatten_json(before_value, prefix=prefix)
        after_flat, after_truncated = _flatten_json(after_value, prefix=prefix)
        _diff_flattened(before_flat, after_flat, collector)
        if before_truncated or after_truncated:
            collector._add_hidden(prefix + ".[additional fields]")
            collector.omitted_count += 1

    if max(before_line_count, after_line_count) > scanned:
        collector._add_hidden("$[remaining lines]")
        collector.omitted_count += max(1, max(before_line_count, after_line_count) - scanned)
    if not collector.before_values and not collector.after_values and not collector.hidden_paths:
        collector._add_hidden("$")


def _line_iterator(text: str):
    start = 0
    index = 0
    length = len(text)
    while index < length:
        carriage = text.find("\r", index)
        newline = text.find("\n", index)
        if carriage < 0:
            separator = newline
        elif newline < 0:
            separator = carriage
        else:
            separator = min(carriage, newline)
        if separator < 0:
            break
        yield text[start:separator]
        if text[separator] == "\r" and separator + 1 < length and text[separator + 1] == "\n":
            index = separator + 2
        else:
            index = separator + 1
        start = index
    if start < length:
        yield text[start:]


def _flatten_json(
    root: object,
    *,
    prefix: str = "$",
) -> tuple[dict[tuple[object, ...], tuple[str, object]], bool]:
    result: dict[tuple[object, ...], tuple[str, object]] = {}
    nodes = 0
    truncated = False

    def visit(value: object, raw_path: tuple[object, ...], display_path: str, depth: int) -> None:
        nonlocal nodes, truncated
        nodes += 1
        if nodes > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            truncated = True
            return
        if isinstance(value, dict):
            for key, child in value.items():
                if type(key) is not str:
                    truncated = True
                    continue
                safe_key = _safe_json_key(key)
                visit(child, raw_path + (key,), display_path + "." + safe_key, depth + 1)
                if nodes > MAX_JSON_NODES:
                    truncated = True
                    break
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, raw_path + (index,), f"{display_path}[{index}]", depth + 1)
                if nodes > MAX_JSON_NODES:
                    truncated = True
                    break
        else:
            result[raw_path] = (_sanitize_field_path(display_path), value)

    try:
        visit(root, (), prefix, 0)
    except (RecursionError, RuntimeError, TypeError, ValueError):
        truncated = True
    return result, truncated


def _diff_flattened(
    before_flat: dict[tuple[object, ...], tuple[str, object]],
    after_flat: dict[tuple[object, ...], tuple[str, object]],
    collector: _DiffCollector,
) -> None:
    keys = set(before_flat) | set(after_flat)
    for raw_path in sorted(keys, key=repr):
        before_item = before_flat.get(raw_path)
        after_item = after_flat.get(raw_path)
        before_present = before_item is not None
        after_present = after_item is not None
        before_value = before_item[1] if before_item else _MISSING
        after_value = after_item[1] if after_item else _MISSING
        if before_present and after_present and _values_equal(before_value, after_value):
            continue
        display_path = (
            after_item[0] if after_item is not None
            else before_item[0] if before_item is not None else "$"
        )
        collector.add(
            display_path,
            before_value,
            after_value,
            before_present=before_present,
            after_present=after_present,
            force_hidden="[redacted]" in display_path,
        )


def _collect_value_diff(before: object, after: object, path: str, collector: _DiffCollector) -> None:
    if _values_equal(before, after):
        return
    if isinstance(before, (dict, list)) or isinstance(after, (dict, list)):
        before_flat, before_truncated = _flatten_json(before, prefix=path)
        after_flat, after_truncated = _flatten_json(after, prefix=path)
        _diff_flattened(before_flat, after_flat, collector)
        if before_truncated or after_truncated:
            collector._add_hidden(path + ".[additional fields]")
            collector.omitted_count += 1
        return
    collector.add(path, before, after, force_hidden="[redacted]" in path)


def _decode_payload(value: object) -> object:
    if type(value) is str and len(value) <= MAX_TEXT_BYTES:
        try:
            return json.loads(value)
        except (json.JSONDecodeError, RecursionError, ValueError, TypeError):
            return value
    if type(value) is bytes and len(value) <= MAX_TEXT_BYTES:
        try:
            return json.loads(value.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError, TypeError):
            return value
    return value


def _row_fields(row: object | None) -> dict[str, object] | None:
    if row is None:
        return {"id": _MISSING, "label": _MISSING, "kind": _MISSING, "payload": _MISSING}
    result: dict[str, object] = {}
    for name in ("id", "label", "kind", "payload"):
        try:
            value = _read_row_field(row, name)
        except Exception:
            return None
        result[name] = value
    return result


def _read_row_field(row: object, name: str) -> object:
    if isinstance(row, Mapping):
        try:
            return row[name] if name in row else _MISSING
        except (KeyError, TypeError, ValueError):
            return _MISSING
    keys = getattr(row, "keys", None)
    if callable(keys):
        try:
            if name in keys():
                return row[name]  # sqlite3.Row supports keyed access.
        except (KeyError, TypeError, ValueError):
            pass
    try:
        return getattr(row, name)
    except (AttributeError, TypeError, ValueError):
        return _MISSING


def _values_equal(left: object, right: object) -> bool:
    if left is _MISSING or right is _MISSING:
        return left is right
    if type(left) is not type(right):
        return False
    try:
        result = left == right
        return result if type(result) is bool else False
    except Exception:
        return False


def _safe_scalar(value: object, path: str) -> tuple[ValueKind, int | float | bool | None] | None:
    if _path_is_sensitive(path):
        return None
    if value is None:
        return "null", None
    if type(value) is bool:
        return "boolean", value
    if type(value) is int and abs(value) <= MAX_SAFE_NUMBER:
        return "number", value
    if type(value) is float and math.isfinite(value) and abs(value) <= MAX_SAFE_NUMBER:
        return "number", value
    return None


def _safe_json_key(key: str) -> str:
    if _is_sensitive_token(key):
        return "[redacted]"
    if not _FIELD_RE.fullmatch(key) or key.casefold() not in _SAFE_JSON_FIELDS:
        return "[field]"
    return key


def _is_sensitive_token(value: str) -> bool:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    tokens = re.findall(r"[A-Za-z0-9]+", spaced.casefold())
    return any(token in _SENSITIVE_WORDS for token in tokens)


def _parse_field_path(path: object) -> tuple[tuple[str, str | int], ...] | None:
    if type(path) is not str or len(path) > 512 or not path.startswith("$"):
        return None
    tokens: list[tuple[str, str | int]] = []
    index = 1
    while index < len(path):
        line_match = _PATH_LINE_RE.match(path, index)
        if line_match is not None:
            if index != 1 or tokens:
                return None
            try:
                line_number = int(line_match.group(1))
            except ValueError:
                return None
            if line_number < 1 or line_number > MAX_COUNT:
                return None
            tokens.append(("line", line_number))
            index = line_match.end()
            continue

        placeholder_match = _PATH_PLACEHOLDER_RE.match(path, index)
        if placeholder_match is not None:
            tokens.append(("placeholder", placeholder_match.group(1)))
            index = placeholder_match.end()
            continue

        field_match = _PATH_FIELD_RE.match(path, index)
        if field_match is not None:
            tokens.append(("field", field_match.group(1)))
            index = field_match.end()
            continue

        array_match = _PATH_INDEX_RE.match(path, index)
        if array_match is not None:
            try:
                array_index = int(array_match.group(1))
            except ValueError:
                return None
            if array_index > MAX_COUNT:
                return None
            tokens.append(("index", array_index))
            index = array_match.end()
            continue
        return None
    return tuple(tokens)


def _validate_value_path(
    path: object,
    snapshot_kind: SnapshotKind,
    value_kind: ValueKind | None = None,
) -> str | None:
    if snapshot_kind not in ("json_text", "jsonl_text", "sqlite_row"):
        return None
    tokens = _parse_field_path(path)
    if tokens is None:
        return None
    has_line = bool(tokens and tokens[0][0] == "line")
    if snapshot_kind == "jsonl_text":
        if not has_line:
            return None
    elif has_line:
        return None

    fields = [str(value) for token_kind, value in tokens if token_kind == "field"]
    for position, field in enumerate(fields):
        if _is_sensitive_token(field):
            return None
        if field.casefold() in _SAFE_JSON_FIELDS:
            continue
        if snapshot_kind == "sqlite_row" and position == 0 and field.casefold() == "payload":
            continue
        return None
    if any(token_kind == "placeholder" for token_kind, _value in tokens):
        return None

    if snapshot_kind == "sqlite_row":
        if fields:
            if fields[0] == "id":
                if fields != ["id"] or any(token_kind in ("index", "field") for token_kind, _ in tokens[1:]):
                    return None
            elif fields[0] == "payload":
                pass
            else:
                return None
    elif any(field == "payload" for field in fields):
        return None

    if value_kind is not None:
        last_field = fields[-1].casefold() if fields else None
        if snapshot_kind == "sqlite_row" and fields[:1] == ["id"] and value_kind != "number":
            return None
        if value_kind == "number" and last_field in _SAFE_BOOLEAN_FIELDS:
            return None
        if value_kind == "number" and last_field is not None and last_field not in _SAFE_NUMERIC_FIELDS:
            return None
        if value_kind == "boolean" and last_field is not None and last_field not in _SAFE_BOOLEAN_FIELDS:
            return None
    return path


def _sanitize_hidden_path(path: object, snapshot_kind: SnapshotKind) -> str:
    if path in ("[path hidden]", "[external path]", "[unsafe path]", "[remaining lines]"):
        return str(path)
    tokens = _parse_field_path(path)
    if tokens is None:
        return "$.[field]"
    has_line = bool(tokens and tokens[0][0] == "line")
    if has_line and snapshot_kind != "jsonl_text":
        return "$.[field]"
    if snapshot_kind == "jsonl_text" and not has_line and tokens:
        return "$.[field]"

    result = "$"
    field_index = 0
    for token_kind, value in tokens:
        if token_kind == "line":
            result += f"[line {value}]"
        elif token_kind == "index":
            result += f"[{value}]"
        elif token_kind == "placeholder":
            result += f".[{value}]"
            field_index += 1
        elif token_kind == "field":
            name = str(value)
            lower_name = name.casefold()
            if _is_sensitive_token(name):
                result += ".[redacted]"
            elif snapshot_kind == "sqlite_row" and field_index == 0 and lower_name == "payload":
                result += ".payload"
            elif lower_name in _SAFE_JSON_FIELDS:
                result += f".{name}"
            else:
                result += ".[field]"
            field_index += 1
    return result


def _path_is_sensitive(path: str) -> bool:
    return "[redacted]" in path or "[field]" in path


def _sanitize_field_path(path: str) -> str:
    if type(path) is not str or len(path) > 512 or _CONTROL_RE.search(path):
        return "$.[field]"
    if path in ("[path hidden]", "[external path]", "[unsafe path]", "[remaining lines]"):
        return path
    if not path.startswith("$"):
        return "$.[field]"
    if _DRIVE_PATH_RE.match(path) or "\\" in path or "/" in path:
        return "$.[field]"
    parts = re.findall(r"\.[A-Za-z][A-Za-z0-9_-]{0,63}|\.\[field\]|\.\[redacted\]|\[\d+\]|\[line \d+\]|\.$", path[1:])
    reconstructed = "$" + "".join(parts)
    if reconstructed != path:
        return "$.[field]"
    return path


def _sanitize_path(path: object) -> tuple[str | None, bool]:
    if path is None:
        return None, False
    if type(path) is not str or not path or _CONTROL_RE.search(path):
        return "[unsafe path]", True
    raw = path.strip()
    if not raw:
        return "[unsafe path]", True
    if raw.startswith(("\\", "/")) or _DRIVE_PATH_RE.match(raw):
        return "[external path]", True
    parts = raw.replace("\\", "/").split("/")
    safe_parts: list[str] = []
    hidden = False
    for part in parts:
        if part in ("", "."):
            continue
        if part == "..":
            return "[unsafe path]", True
        if part.casefold().endswith(tuple(_SENSITIVE_SUFFIXES)) or _is_sensitive_token(part):
            safe_parts.append("[redacted]")
            hidden = True
            continue
        safe_parts.append(part)
    if not safe_parts:
        return "[workspace root]", hidden
    result = "/".join(safe_parts)
    if len(result) > MAX_PATH_LENGTH:
        result = result[: MAX_PATH_LENGTH - 1] + "…"
        hidden = True
    return result, hidden


def _safe_target(target: object) -> str | None:
    if type(target) is not str:
        return None
    clean = target.strip()
    if not clean or _CONTROL_RE.search(clean):
        return None
    if _ABSOLUTE_FRAGMENT_RE.search(clean) or "\\\\" in clean or clean.startswith(("\\", "/")):
        return "[external path]"
    if "/" in clean or "\\" in clean or clean in (".", ".."):
        safe, _hidden = _sanitize_path(clean)
        return safe[:MAX_TARGET_LENGTH]
    if _is_sensitive_token(clean):
        return "[redacted]"
    if len(clean) > MAX_TARGET_LENGTH:
        clean = clean[: MAX_TARGET_LENGTH - 1] + "…"
    return clean


def _safe_game_id(game_id: object) -> str | None:
    if type(game_id) is not str or not _GAME_ID_RE.fullmatch(game_id):
        return None
    return game_id.lower()


def _safe_action(action: object) -> str | None:
    if type(action) is not str or len(action) > 48 or not _ACTION_RE.fullmatch(action):
        return None
    return action


def _bounded_count(value: object, *, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if type(value) is not int or value < 0:
        return None
    return min(value, MAX_COUNT)


def _bounded_metric(value: object, *, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if type(value) is not int or value < 0 or value > MAX_SNAPSHOT_METRIC:
        return None
    return value


def _bounded_size(text: str) -> int | None:
    if len(text) > MAX_TEXT_BYTES:
        return None
    try:
        size = len(text.encode("utf-8"))
    except (UnicodeEncodeError, ValueError):
        return None
    return size if size <= MAX_TEXT_BYTES else None


def _line_count(text: str) -> int:
    if not text:
        return 0
    separators = text.count("\r") + text.count("\n") - text.count("\r\n")
    return separators + (0 if text.endswith(("\r", "\n")) else 1)


def _normalize_snapshot(snapshot: object) -> StepSnapshot | None:
    if type(snapshot) is not StepSnapshot or snapshot.kind not in {
        "json_text", "jsonl_text", "sqlite_row", "file", "paths",
    }:
        return None
    if type(snapshot.present) is not bool or type(snapshot.changed) is not bool:
        return None
    count = _bounded_metric(snapshot.count)
    size = _bounded_metric(snapshot.size_bytes, allow_none=True)
    lines = _bounded_metric(snapshot.line_count, allow_none=True)
    valid = _bounded_metric(snapshot.valid_count, allow_none=True)
    invalid = _bounded_metric(snapshot.invalid_count, allow_none=True)
    omitted = _bounded_metric(snapshot.omitted_count)
    if None in (count, omitted):
        return None
    if snapshot.size_bytes is not None and size is None:
        return None
    if snapshot.line_count is not None and lines is None:
        return None
    if snapshot.valid_count is not None and valid is None:
        return None
    if snapshot.invalid_count is not None and invalid is None:
        return None
    if type(snapshot.values) is not tuple or type(snapshot.hidden_paths) is not tuple or type(snapshot.paths) is not tuple:
        return None
    if len(snapshot.values) > MAX_DETAILS or len(snapshot.hidden_paths) > MAX_DETAILS or len(snapshot.paths) > MAX_PATH_CHANGES:
        return None
    values: list[StepValue] = []
    for item in snapshot.values:
        if type(item) is not StepValue or item.kind not in ("number", "boolean", "null"):
            return None
        path = _validate_value_path(item.path, snapshot.kind, item.kind)
        if path is None:
            return None
        safe = _safe_scalar(item.value, path)
        if safe is None or safe[0] != item.kind:
            return None
        values.append(StepValue(path, safe[0], safe[1]))
    hidden_paths = tuple(_sanitize_hidden_path(path, snapshot.kind) for path in snapshot.hidden_paths)
    paths: list[str | None] = []
    for path in snapshot.paths:
        if path is None:
            paths.append(None)
        elif type(path) is str:
            paths.append(_sanitize_path(path)[0])
        else:
            return None
    return StepSnapshot(
        snapshot.kind,
        snapshot.present,
        count,
        size,
        lines,
        valid,
        invalid,
        tuple(values),
        hidden_paths,
        tuple(paths),
        snapshot.changed,
        omitted,
    )


def _pair_changed(before: StepSnapshot, after: StepSnapshot) -> bool:
    return before.changed or after.changed or before != after


def _default_step_count(before: StepSnapshot, after: StepSnapshot) -> int:
    if before.kind == "paths" or after.kind == "paths":
        count = max(before.count, after.count, 1)
    else:
        count = 1
    return min(max(count, 1), MAX_COUNT)


def _build_summary(
    action: str,
    target: str,
    before: StepSnapshot,
    after: StepSnapshot,
) -> str:
    label = _action_label(action)
    prefix = f"{label}: {target}" if target not in ("[redacted]", "[external path]") else label
    lines: list[str] = []

    if before.kind == "sqlite_row" and before.present != after.present:
        inserted = after.present
        row_id = _row_identifier(after if inserted else before)
        row_wording = f"row id {row_id}" if row_id is not None else "row"
        verb = "Inserted" if inserted else "Removed"
        return _bounded_summary(f"{prefix}: {verb} {row_wording}; values hidden.")

    if before.kind == "sqlite_row" and before.present and after.present:
        row_id = _row_identifier(after) or _row_identifier(before)
        if row_id is not None:
            prefix = f"{prefix} (row id {row_id})"

    if action == "export_items" and before.kind == after.kind == "paths" and after.hidden_paths:
        return _bounded_summary(f"{prefix}: Exported copy; source retained.")

    if before.kind == "paths" or after.kind == "paths":
        for old, new in zip(before.paths, after.paths):
            if old == new:
                continue
            if old == "[external path]" or new == "[external path]" or old == "[redacted]" or new == "[redacted]":
                continue
            lines.append(f"{old or '[added]'} -> {new or '[removed]'}")
            if len(lines) >= 4:
                break
        if lines:
            detail = "; ".join(lines)
            if before.omitted_count or after.omitted_count:
                detail += f"; {max(before.omitted_count, after.omitted_count)} more path change(s) omitted"
            return _bounded_summary(f"{prefix}: {detail}")
        if before.changed or after.changed:
            return _bounded_summary(f"{prefix}: Changed; path hidden.")

    before_values = {item.path: item for item in before.values}
    after_values = {item.path: item for item in after.values}
    for path in sorted(set(before_values) | set(after_values)):
        old = before_values.get(path)
        new = after_values.get(path)
        if old is None or new is None:
            continue
        if old.kind == new.kind and old.value == new.value:
            continue
        lines.append(f"{path}: {_display_value(old)} -> {_display_value(new)}")
        if len(lines) >= 5:
            break

    hidden = tuple(dict.fromkeys(before.hidden_paths + after.hidden_paths))
    if lines:
        detail = "; ".join(lines)
        if hidden:
            detail += "; additional value(s) hidden"
        if before.omitted_count or after.omitted_count:
            detail += f"; {max(before.omitted_count, after.omitted_count)} change(s) omitted"
        return _bounded_summary(f"{prefix}: {detail}")
    if hidden or before.changed or after.changed:
        if hidden and hidden[0] not in ("$", "$.[row]", "$.[field]", "[path hidden]"):
            return _bounded_summary(f"{prefix}: {hidden[0]} changed; value hidden.")
        return _bounded_summary(f"{prefix}: Changed; value hidden.")
    return _bounded_summary(f"{prefix}: Workspace state changed.")


def _row_identifier(snapshot: StepSnapshot) -> str | None:
    for value in snapshot.values:
        if value.path == "$.id" and value.kind == "number":
            return _display_value(value)
    return None


def _action_label(action: str) -> str:
    labels = {
        "batch_import": "Imported batch",
        "batch_move": "Moved batch",
        "batch_recovery_delete": "Moved batch to recovery",
        "batch_export": "Exported batch copy",
        "create": "Created item",
        "delete": "Moved item to recovery",
        "edit": "Edited draft",
        "export": "Exported copy",
        "format": "Formatted draft",
        "import": "Imported copy",
        "move": "Moved item",
        "redo": "Applied redo",
        "rename": "Renamed item",
        "restore": "Restored item",
        "save": "Saved changes",
        "undo": "Applied undo",
        "update": "Updated item",
    }
    return labels.get(action, action.replace("_", " ").capitalize())


def _display_value(value: StepValue) -> str:
    if value.kind == "boolean":
        return "true" if value.value else "false"
    if value.kind == "null":
        return "null"
    if type(value.value) is int:
        return str(value.value)
    if type(value.value) is float:
        return format(value.value, ".12g")
    return "value hidden"


def _bounded_summary(summary: str) -> str:
    if len(summary) <= MAX_SUMMARY_LENGTH:
        return summary
    return summary[: MAX_SUMMARY_LENGTH - 1] + "…"


# OpenAI-Codex_steps36
