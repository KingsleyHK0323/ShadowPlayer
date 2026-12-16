"""Compare confirmed scene categories at identical source-pixel boxes. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import math
import secrets
import struct
import threading
from typing import Literal

from .scope_reading import (
    MAX_IMAGE_DIMENSION,
    SCENE_KINDS,
    SCENE_REPORTABLE_KINDS,
    SCENE_UNREPORTED_NOTE,
    SCOPE_EVIDENCE_THRESHOLD,
    NumericConflict,
    SceneEventEvidence,
    ScopeReadingVerification,
    ScopeSceneReview,
    VerifiedObservation,
)
from ..devices.window_geometry import (
    INT32_MAX,
    INT32_MIN,
    MAX_MONITORS,
    MonitorGeometry,
    WindowGeometry,
)


PixelBox = tuple[int, int, int, int]
HistoryStatus = Literal[
    "current_reported",
    "same_category_reported",
    "different_category_reported",
    "earlier_only_reported",
    "later_only_reported",
    "needs_review",
]

MAX_SCENE_EVENTS = 24
MAX_TEXT_OBSERVATIONS = 32
MAX_NUMERIC_CONFLICTS = MAX_TEXT_OBSERVATIONS * (MAX_TEXT_OBSERVATIONS + 1) // 2
MAX_SCOPE_BYTES = 16_384
MAX_SCOPE_NODES = 1_024
MAX_HISTORY_ROWS = MAX_SCENE_EVENTS * 2
MAX_FRAME_GAP_MS = 30_000
MAX_FORMATTED_CHARACTERS = 8_192


@dataclass(frozen=True, slots=True)
class SceneHistoryRow:
    """One exact source-box comparison without event text or image data."""

    source_box: PixelBox
    status: HistoryStatus
    earlier_category: str | None
    later_category: str | None
    earlier_reports: int
    later_reports: int


@dataclass(frozen=True, slots=True)
class SceneHistory:
    """A bounded comparison of two explicitly confirmed scene-reading results."""

    previous_frame_id: int | None
    current_frame_id: int
    previous_captured_at_ms: int | None
    current_captured_at_ms: int
    comparison_status: Literal["needs_later_frame", "compared"]
    rows: tuple[SceneHistoryRow, ...]
    earlier_event_count: int | None
    current_event_count: int
    earlier_located_count: int | None
    current_located_count: int
    earlier_needs_review_count: int | None
    current_needs_review_count: int
    earlier_unreported_kinds: tuple[str, ...] | None
    current_unreported_kinds: tuple[str, ...]
    earlier_numeric_conflict: bool | None
    current_numeric_conflict: bool


@dataclass(frozen=True, slots=True)
class _ScenePoint:
    source_box: PixelBox
    category: str | None
    trusted: bool
    report_count: int


@dataclass(frozen=True, slots=True)
class _SceneSnapshot:
    scope_digest: bytes
    frame_id: int
    captured_at_ms: int
    points: tuple[_ScenePoint, ...]
    unreported_kinds: tuple[str, ...]
    event_count: int
    located_count: int
    needs_review_count: int
    numeric_conflict: bool


class StaleSceneReading(ValueError):
    """A late frame cannot replace the newest confirmed scene reading."""


class _SupersededSceneReview(Exception):
    """A newer review or clear operation completed while this review was running."""


def _bounded_scope_bytes(scope: object) -> bytes:
    """Encode only bounded primitive tuples so arbitrary repr methods never run."""
    if type(scope) is not tuple or len(scope) != 4:
        raise ValueError("The scene-reading scope is invalid")
    remaining = [MAX_SCOPE_NODES]

    def encode_monitor(value: MonitorGeometry, depth: int) -> bytes:
        bounds = value.bounds
        if (type(value.handle) is not int or not 0 < value.handle <= 2**64 - 1
                or type(bounds) is not tuple or len(bounds) != 4
                or any(type(part) is not int or not INT32_MIN <= part <= INT32_MAX
                       for part in bounds)
                or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]
                or type(value.primary) is not bool):
            raise ValueError("The window geometry is invalid")
        return b"shadowplayer.scene-history.monitor.v1\0" + encode(
            (value.handle, bounds, value.primary), depth + 1,
        )

    def encode_window(value: WindowGeometry, depth: int) -> bytes:
        size = value.client_size
        origin = value.client_origin
        end = value.client_end
        bounds = value.monitor_bounds
        topology = value.topology
        pairs = (size, origin, end)
        if (any(type(pair) is not tuple or len(pair) != 2 for pair in pairs)
                or any(type(part) is not int for pair in pairs for part in pair)
                or any(part <= 0 for part in size)
                or any(not INT32_MIN <= part <= INT32_MAX for pair in (origin, end) for part in pair)
                or end[0] - origin[0] != size[0]
                or end[1] - origin[1] != size[1]
                or type(value.dpi) is not int or value.dpi <= 0
                or type(value.monitor_handle) is not int
                or not 0 < value.monitor_handle <= 2**64 - 1
                or type(bounds) is not tuple or len(bounds) != 4
                or any(type(part) is not int or not INT32_MIN <= part <= INT32_MAX
                       for part in bounds)
                or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]
                or type(topology) is not tuple or not 1 <= len(topology) <= MAX_MONITORS
                or any(type(item) is not MonitorGeometry for item in topology)):
            raise ValueError("The window geometry is invalid")
        encoded_topology = tuple(
            encode_monitor(monitor, depth + 1) for monitor in topology
        )
        handles = tuple(item.handle for item in topology)
        if len(set(handles)) != len(handles) or handles != tuple(sorted(handles)):
            raise ValueError("The monitor topology is invalid")
        primaries = tuple(item for item in topology if item.primary)
        selected = next((item for item in topology if item.handle == value.monitor_handle), None)
        if (len(primaries) != 1 or primaries[0].bounds[:2] != (0, 0)
                or selected is None or selected.bounds != bounds):
            raise ValueError("The monitor topology is invalid")
        geometry_fields = (
            size, origin, end, value.dpi, value.monitor_handle, bounds,
        )
        encoded_fields = encode(geometry_fields, depth + 1)
        return (
            b"shadowplayer.scene-history.window.v1\0"
            + encoded_fields
            + struct.pack(">H", len(topology))
            + b"".join(encoded_topology)
        )

    def encode(value: object, depth: int) -> bytes:
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 12:
            raise ValueError("The scene-reading scope is too large")
        if value is None:
            return b"n"
        if type(value) is bool:
            return b"b1" if value else b"b0"
        if type(value) is int:
            if value.bit_length() > 256:
                raise ValueError("The scene-reading scope is too large")
            data = str(value).encode("ascii")
            return b"i" + struct.pack(">H", len(data)) + data
        if type(value) is float:
            if not math.isfinite(value):
                raise ValueError("The scene-reading scope is invalid")
            return b"f" + struct.pack(">d", value)
        if type(value) is str:
            if len(value) > 4096:
                raise ValueError("The scene-reading scope is too large")
            data = value.encode("utf-8", errors="strict")
            return b"s" + struct.pack(">I", len(data)) + data
        if type(value) is MonitorGeometry:
            return encode_monitor(value, depth)
        if type(value) is WindowGeometry:
            return encode_window(value, depth)
        if type(value) is tuple:
            if len(value) > 128:
                raise ValueError("The scene-reading scope is too large")
            parts = tuple(encode(item, depth + 1) for item in value)
            return b"t" + struct.pack(">H", len(parts)) + b"".join(parts)
        raise ValueError("The scene-reading scope is invalid")

    encoded = encode(scope, 0)
    if len(encoded) > MAX_SCOPE_BYTES:
        raise ValueError("The scene-reading scope is too large")
    return encoded


def _valid_frame_number(value: object) -> bool:
    return type(value) is int and 0 <= value <= 2**63 - 1


def _valid_box(value: object) -> bool:
    return (
        type(value) is tuple
        and len(value) == 4
        and all(type(part) is int for part in value)
        and 0 <= value[0] < value[2] <= MAX_IMAGE_DIMENSION
        and 0 <= value[1] < value[3] <= MAX_IMAGE_DIMENSION
    )


def _validate_scene_review(
    review: ScopeSceneReview,
) -> tuple[tuple[_ScenePoint, ...], tuple[str, ...], int, int, bool]:
    if type(review) is not ScopeSceneReview:
        raise ValueError("The scene-reading review is invalid")
    if (type(review.located) is not tuple or type(review.needs_review) is not tuple
            or type(review.unreported_kinds) is not tuple
            or type(review.unreported_note) is not str
            or review.unreported_note != SCENE_UNREPORTED_NOTE):
        raise ValueError("The scene-reading review is invalid")
    verification = review.verification
    if (type(verification) is not ScopeReadingVerification
            or type(verification.observations) is not tuple
            or type(verification.conflicts) is not tuple
            or type(verification.evidence_sufficient) is not bool
            or type(verification.evidence_threshold) not in (int, float)
            or isinstance(verification.evidence_threshold, bool)
            or not math.isfinite(verification.evidence_threshold)
            or verification.evidence_threshold != SCOPE_EVIDENCE_THRESHOLD):
        raise ValueError("The scene-reading verification is invalid")

    rows = review.located + review.needs_review
    if len(rows) > MAX_SCENE_EVENTS:
        raise ValueError("The scene-reading review exceeds the supported event limit")
    if len(verification.observations) > MAX_SCENE_EVENTS + MAX_TEXT_OBSERVATIONS:
        raise ValueError("The scene-reading verification exceeds the supported limit")
    event_observations: dict[int, VerifiedObservation] = {}
    text_observation_indices: set[int] = set()
    for observation in verification.observations:
        if (type(observation) is not VerifiedObservation
                or type(observation.kind) is not str
                or observation.kind not in ("text", "event")):
            raise ValueError("The scene-reading verification is invalid")
        if observation.kind != "event":
            if (type(observation.index) is not int or observation.index < 0
                    or observation.index in text_observation_indices):
                raise ValueError("The scene-reading verification is invalid")
            text_observation_indices.add(observation.index)
            continue
        if (type(observation.index) is not int or observation.index < 0
                or observation.index >= len(rows)
                or observation.index in event_observations):
            raise ValueError("The scene-reading verification is invalid")
        event_observations[observation.index] = observation
    if set(event_observations) != set(range(len(rows))):
        raise ValueError("The scene-reading verification is incomplete")

    conflict = bool(verification.conflicts)
    if (len(text_observation_indices) > MAX_TEXT_OBSERVATIONS
            or text_observation_indices != set(range(len(text_observation_indices)))
            or len(verification.conflicts)
            > len(text_observation_indices) * (len(text_observation_indices) + 1) // 2
            or len(verification.conflicts) > MAX_NUMERIC_CONFLICTS):
        raise ValueError("The scene-reading verification exceeds the supported limit")
    previous_conflict_pair = None
    for item in verification.conflicts:
        if (type(item) is not NumericConflict
                or type(item.first_text_index) is not int
                or type(item.second_text_index) is not int
                or item.first_text_index < 0 or item.second_text_index < 0
                or item.first_text_index > item.second_text_index
                or item.first_text_index not in text_observation_indices
                or item.second_text_index not in text_observation_indices
                or previous_conflict_pair is not None
                and (item.first_text_index, item.second_text_index) <= previous_conflict_pair):
            raise ValueError("The scene-reading verification is invalid")
        previous_conflict_pair = (item.first_text_index, item.second_text_index)

    seen_indices: set[int] = set()
    grouped: dict[PixelBox, list[tuple[str, bool]]] = {}
    reported_categories: set[str] = set()
    located_count = 0
    needs_review_count = 0
    for expected_status, group in (
        ("located", review.located),
        ("needs_review", review.needs_review),
    ):
        for item in group:
            if (type(item) is not SceneEventEvidence
                    or type(item.status) is not str
                    or item.status != expected_status
                    or type(item.index) is not int
                    or item.index < 0 or item.index >= len(rows)
                    or item.index in seen_indices
                    or not _valid_box(item.source_box)
                    or not _valid_box(item.png_box)
                    or type(item.scene_kind) is not str
                    or item.scene_kind not in SCENE_KINDS
                    or type(item.confidence) not in (int, float)
                    or isinstance(item.confidence, bool)
                    or not math.isfinite(item.confidence)
                    or not 0.0 <= item.confidence <= 1.0
                    or type(item.reasons) is not tuple
                    or len(item.reasons) > 16
                    or any(type(reason) is not str or len(reason) > 96 for reason in item.reasons)):
                raise ValueError("The scene-reading event evidence is invalid")
            seen_indices.add(item.index)
            observation = event_observations[item.index]
            if (observation.source_box != item.source_box
                    or observation.png_box != item.png_box
                    or observation.scene_kind != item.scene_kind
                    or observation.confidence != item.confidence
                    or type(observation.adoptable) is not bool
                    or type(observation.reasons) is not tuple
                    or len(observation.reasons) > 16
                    or any(type(reason) is not str or len(reason) > 96
                           for reason in observation.reasons)):
                raise ValueError("The scene-reading event evidence is inconsistent")
            if expected_status == "located":
                if (item.scene_kind == "unknown" or not observation.adoptable
                        or item.reasons or observation.reasons or conflict
                        or item.confidence < SCOPE_EVIDENCE_THRESHOLD):
                    raise ValueError("The scene-reading review is inconsistent")
                located_count += 1
            else:
                needs_review_count += 1
            if item.scene_kind != "unknown":
                reported_categories.add(item.scene_kind)
            trusted = (
                expected_status == "located"
                and item.scene_kind != "unknown"
                and observation.adoptable is True
                and not item.reasons
                and not observation.reasons
                and item.confidence >= SCOPE_EVIDENCE_THRESHOLD
                and not conflict
            )
            grouped.setdefault(item.source_box, []).append((item.scene_kind, trusted))

    if seen_indices != set(range(len(rows))):
        raise ValueError("The scene-reading review is incomplete")
    if conflict and review.located:
        raise ValueError("The scene-reading review ignored a numeric conflict")
    if located_count and verification.evidence_sufficient is not True:
        raise ValueError("The scene-reading verification is inconsistent")

    expected_unreported = tuple(sorted(SCENE_REPORTABLE_KINDS - reported_categories))
    if (any(type(kind) is not str or kind not in SCENE_REPORTABLE_KINDS
            for kind in review.unreported_kinds)
            or len(set(review.unreported_kinds)) != len(review.unreported_kinds)
            or tuple(sorted(review.unreported_kinds)) != review.unreported_kinds
            or review.unreported_kinds != expected_unreported):
        raise ValueError("The scene-reading coverage is inconsistent")

    points = []
    for box in sorted(grouped, key=lambda value: (value[1], value[0], value[3], value[2])):
        reports = grouped[box]
        categories = {category for category, _trusted in reports}
        trusted = len(reports) == 1 and reports[0][1]
        category = next(iter(categories)) if len(categories) == 1 else None
        points.append(_ScenePoint(box, category, trusted, len(reports)))
    return tuple(points), expected_unreported, len(rows), located_count, conflict


def _compare_points(
    earlier: _SceneSnapshot,
    later_points: tuple[_ScenePoint, ...],
    later_numeric_conflict: bool,
) -> tuple[SceneHistoryRow, ...]:
    earlier_by_box = {point.source_box: point for point in earlier.points}
    later_by_box = {point.source_box: point for point in later_points}
    boxes = sorted(
        earlier_by_box.keys() | later_by_box.keys(),
        key=lambda value: (value[1], value[0], value[3], value[2]),
    )
    output = []
    for box in boxes:
        previous = earlier_by_box.get(box)
        current = later_by_box.get(box)
        previous_category = previous.category if previous else None
        current_category = current.category if current else None
        previous_count = previous.report_count if previous else 0
        current_count = current.report_count if current else 0
        status: HistoryStatus
        if earlier.numeric_conflict or later_numeric_conflict:
            status = "needs_review"
        elif previous is not None and current is not None:
            if (not previous.trusted or not current.trusted
                    or previous_category is None or current_category is None):
                status = "needs_review"
            elif previous_category == current_category:
                status = "same_category_reported"
            else:
                status = "different_category_reported"
        elif previous is not None:
            status = "earlier_only_reported" if previous.trusted else "needs_review"
        else:
            status = "later_only_reported" if current is not None and current.trusted else "needs_review"
        output.append(SceneHistoryRow(
            box, status, previous_category, current_category, previous_count, current_count,
        ))
    if len(output) > MAX_HISTORY_ROWS:
        raise ValueError("The scene-history result exceeds the supported limit")
    return tuple(output)


def _baseline_rows(points: tuple[_ScenePoint, ...]) -> tuple[SceneHistoryRow, ...]:
    return tuple(
        SceneHistoryRow(
            point.source_box,
            "current_reported" if point.trusted else "needs_review",
            None,
            point.category,
            0,
            point.report_count,
        )
        for point in points
    )


class SceneHistorySession:
    """Keep one short-lived, keyed summary for explicitly confirmed local readings."""

    def __init__(self):
        self._lock = threading.RLock()
        self._owner_thread_id = threading.get_ident()
        self._revision = 0
        self._key = secrets.token_bytes(32)
        self._baseline: _SceneSnapshot | None = None

    def __repr__(self) -> str:
        return "<SceneHistorySession with private transient state>"

    def clear(self) -> None:
        """Immediately discard the stored scene summary and its session key."""
        with self._lock:
            self._revision += 1
            self._key = secrets.token_bytes(32)
            self._baseline = None

    @staticmethod
    def _require_current(is_current) -> None:
        if not callable(is_current):
            raise ValueError("The scene reading is no longer current")
        try:
            current = is_current()
        except Exception:
            raise ValueError("The scene reading is no longer current") from None
        if current is not True:
            raise ValueError("The scene reading is no longer current")

    def _clear_if_revision(self, revision: int) -> None:
        with self._lock:
            if self._revision == revision:
                self._revision += 1
                self._key = secrets.token_bytes(32)
                self._baseline = None

    def review(
        self,
        scene_review: ScopeSceneReview,
        *,
        scope: tuple,
        frame_id: int,
        captured_at_ms: int,
        is_current,
    ) -> SceneHistory:
        """Compare a current review on the owner thread and replace one baseline.

        The currentness callback runs synchronously on the session's creation thread.
        """
        with self._lock:
            revision = self._revision
            key = self._key
            baseline = self._baseline
        if threading.get_ident() != self._owner_thread_id:
            self._clear_if_revision(revision)
            raise ValueError("The scene reading must be reviewed on its owner thread")
        try:
            self._require_current(is_current)
            if (not _valid_frame_number(frame_id)
                    or not _valid_frame_number(captured_at_ms)):
                raise ValueError("The scene-reading frame is invalid")
            scope_bytes = _bounded_scope_bytes(scope)
            points, unreported, event_count, located_count, numeric_conflict = (
                _validate_scene_review(scene_review)
            )
            scope_digest = hmac.digest(
                key,
                b"shadowplayer.scene-history.scope.v1\0" + scope_bytes,
                hashlib.sha256,
            )
            same_scope = baseline is not None and hmac.compare_digest(
                baseline.scope_digest, scope_digest,
            )
            if same_scope and baseline is not None and (
                    frame_id <= baseline.frame_id
                    or captured_at_ms <= baseline.captured_at_ms):
                self._require_current(is_current)
                with self._lock:
                    if self._revision != revision:
                        raise _SupersededSceneReview
                raise StaleSceneReading("A newer confirmed scene reading is already available")

            within_gap = (
                same_scope
                and baseline is not None
                and frame_id > baseline.frame_id
                and captured_at_ms > baseline.captured_at_ms
                and captured_at_ms - baseline.captured_at_ms <= MAX_FRAME_GAP_MS
            )
            if within_gap and baseline is not None:
                history = SceneHistory(
                    baseline.frame_id, frame_id,
                    baseline.captured_at_ms, captured_at_ms,
                    "compared",
                    _compare_points(baseline, points, numeric_conflict),
                    baseline.event_count, event_count,
                    baseline.located_count, located_count,
                    baseline.needs_review_count, event_count - located_count,
                    baseline.unreported_kinds, unreported,
                    baseline.numeric_conflict, numeric_conflict,
                )
            else:
                history = SceneHistory(
                    None, frame_id, None, captured_at_ms,
                    "needs_later_frame", _baseline_rows(points),
                    None, event_count, None, located_count,
                    None, event_count - located_count,
                    None, unreported, None, numeric_conflict,
                )

            candidate = _SceneSnapshot(
                scope_digest, frame_id, captured_at_ms, points,
                unreported, event_count, located_count,
                event_count - located_count, numeric_conflict,
            )
            self._require_current(is_current)
            with self._lock:
                if self._revision != revision:
                    raise _SupersededSceneReview
                self._baseline = candidate
                self._revision += 1
            return history
        except StaleSceneReading:
            raise
        except _SupersededSceneReview:
            raise StaleSceneReading("A newer confirmed scene reading is already available") from None
        except Exception:
            self._clear_if_revision(revision)
            raise ValueError("The scene reading is no longer current or valid") from None


def _validate_history(history: SceneHistory) -> None:
    if (type(history) is not SceneHistory
            or not _valid_frame_number(history.current_frame_id)
            or not _valid_frame_number(history.current_captured_at_ms)
            or type(history.rows) is not tuple
            or len(history.rows) > MAX_HISTORY_ROWS
            or type(history.comparison_status) is not str
            or history.comparison_status not in ("needs_later_frame", "compared")):
        raise ValueError("The scene-history result is invalid")
    current_counts = (
        history.current_event_count,
        history.current_located_count,
        history.current_needs_review_count,
    )
    if (any(type(value) is not int or value < 0 for value in current_counts)
            or history.current_located_count + history.current_needs_review_count
            != history.current_event_count
            or type(history.current_numeric_conflict) is not bool
            or type(history.current_unreported_kinds) is not tuple
            or any(type(kind) is not str or kind not in SCENE_REPORTABLE_KINDS
                   for kind in history.current_unreported_kinds)
            or len(set(history.current_unreported_kinds)) != len(history.current_unreported_kinds)
            or tuple(sorted(history.current_unreported_kinds)) != history.current_unreported_kinds):
        raise ValueError("The scene-history result is invalid")
    if history.comparison_status == "needs_later_frame":
        if (history.previous_frame_id is not None
                or history.previous_captured_at_ms is not None
                or history.earlier_event_count is not None
                or history.earlier_located_count is not None
                or history.earlier_needs_review_count is not None
                or history.earlier_unreported_kinds is not None
                or history.earlier_numeric_conflict is not None):
            raise ValueError("The scene-history result is invalid")
    else:
        if (not _valid_frame_number(history.previous_frame_id)
                or not _valid_frame_number(history.previous_captured_at_ms)
                or history.current_frame_id <= history.previous_frame_id
                or history.current_captured_at_ms <= history.previous_captured_at_ms
                or any(type(value) is not int or value < 0 for value in (
                    history.earlier_event_count,
                    history.earlier_located_count,
                    history.earlier_needs_review_count,
                ))
                or history.earlier_located_count + history.earlier_needs_review_count
                != history.earlier_event_count
                or type(history.earlier_numeric_conflict) is not bool
                or type(history.earlier_unreported_kinds) is not tuple
                or any(type(kind) is not str or kind not in SCENE_REPORTABLE_KINDS
                       for kind in history.earlier_unreported_kinds)
                or len(set(history.earlier_unreported_kinds))
                != len(history.earlier_unreported_kinds)
                or tuple(sorted(history.earlier_unreported_kinds))
                != history.earlier_unreported_kinds):
            raise ValueError("The scene-history result is invalid")
    for row in history.rows:
        if (type(row) is not SceneHistoryRow
                or not _valid_box(row.source_box)
                or type(row.status) is not str
                or row.status not in (
                    "current_reported", "same_category_reported", "different_category_reported",
                    "earlier_only_reported", "later_only_reported", "needs_review",
                )
                or row.earlier_category is not None
                and (type(row.earlier_category) is not str
                     or row.earlier_category not in SCENE_KINDS)
                or row.later_category is not None
                and (type(row.later_category) is not str
                     or row.later_category not in SCENE_KINDS)
                or type(row.earlier_reports) is not int or row.earlier_reports < 0
                or type(row.later_reports) is not int or row.later_reports < 0):
            raise ValueError("The scene-history result is invalid")
        if history.comparison_status == "needs_later_frame":
            if (row.status == "current_reported"
                    and (row.earlier_category is not None
                         or row.later_category is None
                         or row.earlier_reports != 0 or row.later_reports < 1)
                    or row.status == "needs_review"
                    and (row.earlier_category is not None
                         or row.earlier_reports != 0 or row.later_reports < 1)
                    or row.status not in ("current_reported", "needs_review")):
                raise ValueError("The scene-history result is invalid")
            continue
        if (row.status == "current_reported"
                or row.status == "needs_review"
                and row.earlier_reports + row.later_reports == 0
                or row.status == "same_category_reported"
                and (row.earlier_category is None
                     or row.earlier_category != row.later_category
                     or row.earlier_reports != 1 or row.later_reports != 1)
                or row.status == "different_category_reported"
                and (row.earlier_category is None or row.later_category is None
                     or row.earlier_category == row.later_category
                     or row.earlier_reports != 1 or row.later_reports != 1)
                or row.status == "earlier_only_reported"
                and (row.earlier_category is None or row.later_category is not None
                     or row.earlier_reports != 1 or row.later_reports != 0)
                or row.status == "later_only_reported"
                and (row.later_category is None or row.earlier_category is not None
                     or row.earlier_reports != 0 or row.later_reports != 1)):
            raise ValueError("The scene-history result is invalid")


def _format_coverage(label: str, event_count: int, located: int, needs_review: int,
                     unreported: tuple[str, ...]) -> str:
    kinds = ", ".join(unreported) if unreported else "none"
    return (
        f"{label} coverage: {event_count} event reports, {located} located, "
        f"{needs_review} needing review. Categories not reported: {kinds}. "
        "Unreported categories may still be visible."
    )


def _join_formatted_lines(lines: list[str]) -> str:
    formatted = "\n".join(lines)
    if len(formatted) > MAX_FORMATTED_CHARACTERS:
        raise ValueError("The scene-history summary exceeds the supported display limit")
    return formatted


def format_scene_history(history: SceneHistory) -> str:
    """Format bounded comparison facts without model text or inferred events."""
    _validate_history(history)
    lines = ["Local scene-category comparison · confirmed masked reads only"]
    if history.comparison_status == "needs_later_frame":
        lines.append(
            f"Frame {history.current_frame_id} was captured at "
            f"{history.current_captured_at_ms} ms."
        )
        lines.append("A later confirmed frame is needed for comparison.")
        lines.append(
            "The scene review reads reported categories only. It does not establish "
            "event order, object identity, or what happened between frames."
        )
        for row in history.rows:
            box_text = (
                f"({row.source_box[0]}, {row.source_box[1]}, "
                f"{row.source_box[2]}, {row.source_box[3]})"
            )
            if row.status == "current_reported":
                lines.append(f"Box {box_text}: current frame reported {row.later_category}.")
            else:
                category = row.later_category or "unknown"
                lines.append(
                    f"Box {box_text}: review needed. Current={category} "
                    f"({row.later_reports})."
                )
        baseline_review_count = sum(row.status == "needs_review" for row in history.rows)
        if baseline_review_count:
            lines.append(f"Human review is needed for {baseline_review_count} reported region(s).")
        lines.append(_format_coverage(
            "Current frame", history.current_event_count,
            history.current_located_count, history.current_needs_review_count,
            history.current_unreported_kinds,
        ))
        return _join_formatted_lines(lines)

    interval = history.current_captured_at_ms - history.previous_captured_at_ms
    lines.append(
        f"Frames {history.previous_frame_id} → {history.current_frame_id} were captured at "
        f"{history.previous_captured_at_ms} → {history.current_captured_at_ms} ms "
        f"({interval} ms apart)."
    )
    lines.append(
        "Rows match only by the exact half-open source-pixel box. Response-array order "
        "does not show event timing."
    )
    has_one_sided_report = False
    for row in history.rows:
        box_text = (
            f"({row.source_box[0]}, {row.source_box[1]}, "
            f"{row.source_box[2]}, {row.source_box[3]})"
        )
        if row.status == "same_category_reported":
            lines.append(f"Box {box_text}: both reported {row.earlier_category}.")
        elif row.status == "different_category_reported":
            lines.append(
                f"Box {box_text}: report changed from {row.earlier_category} to "
                f"{row.later_category}. Recheck this region."
            )
        elif row.status == "earlier_only_reported":
            has_one_sided_report = True
            lines.append(
                f"Box {box_text}: earlier reported {row.earlier_category} only. "
                "Check the later read."
            )
        elif row.status == "later_only_reported":
            has_one_sided_report = True
            lines.append(
                f"Box {box_text}: later reported {row.later_category} only. "
                "Check the earlier read."
            )
        else:
            earlier = row.earlier_category or "unknown"
            later = row.later_category or "unknown"
            lines.append(
                f"Box {box_text}: review needed. Earlier={earlier} ({row.earlier_reports}), "
                f"later={later} ({row.later_reports})."
            )
    if not history.rows:
        lines.append(
            "No event boxes were reported in either frame. This does not establish "
            "that no categories or objects were present."
        )
    if has_one_sided_report:
        lines.append(
            "A one-sided report means the other read did not report that exact box. It does not "
            "establish appearance, disappearance, object identity, or what happened between frames."
        )
    if history.earlier_numeric_conflict or history.current_numeric_conflict:
        lines.append(
            "Numeric evidence conflicted in at least one frame, so category matches "
            "were not accepted as positive comparisons."
        )
    review_count = sum(row.status == "needs_review" for row in history.rows)
    if review_count:
        lines.append(f"Human review is needed for {review_count} reported region(s).")
    lines.append(_format_coverage(
        "Earlier frame", history.earlier_event_count or 0,
        history.earlier_located_count or 0,
        history.earlier_needs_review_count or 0,
        history.earlier_unreported_kinds or (),
    ))
    lines.append(_format_coverage(
        "Later frame", history.current_event_count,
        history.current_located_count, history.current_needs_review_count,
        history.current_unreported_kinds,
    ))
    lines.append(
        "These are model-reported categories from two confirmed reads. They do not "
        "describe intermediate actions or prove that the whole scene was read."
    )
    return _join_formatted_lines(lines)
