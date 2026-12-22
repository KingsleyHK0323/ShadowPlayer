"""Prepare isolated, local historical Teach comparisons. OpenAI-Codex. OpenAI-Codex_SourceCode05."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
import re
from string import Formatter
from threading import Lock
import unicodedata

from shadowplayer_worker.learning.learning_comparison import (
    ComparisonDataset, ComparisonReport, ComparisonRow, GroupResult, RowPrediction,
    compare_learning_data, validate_comparison_dataset,
)
from shadowplayer_worker.app.learning_comparison_ui import build_comparison_dataset
from shadowplayer_worker.learning.learning_review import ReviewedExample
from shadowplayer_worker.perception.numeric_selection import comparison_id_map
from shadowplayer_worker.learning.play_style import PlayStyle


HISTORICAL_REVIEW_PURPOSE = "historical_review"
HISTORICAL_REVIEW_SCHEMA = "shadowplayer-historical-review/1"
MIN_CONFIDENCE = 0.75
HISTORICAL_WAIT_DEFAULT_TRANSPORT_SECONDS = 20
HISTORICAL_WAIT_DEFAULT_APP_SECONDS = 30.0
HISTORICAL_WAIT_EXTENDED_TRANSPORT_SECONDS = 60
HISTORICAL_WAIT_EXTENDED_APP_SECONDS = 70.0
_MANUAL_SOURCES = frozenset({
    "manual_keyboard", "manual_pointer", "manual_game_controller",
})
_ACTIONS = {"left": -1, "stay": 0, "right": 1}
_PLAN_OWNER = object()
_SUGGESTION_OWNER = object()
_WAIT_SELECTION_AUTHORITY = object()
_REASON_MAX = 500
_SAMPLE_ID = re.compile(r"sample-([0-9]{4})\Z", re.ASCII)


@dataclass(frozen=True, slots=True)
class HistoricalReviewPlan:
    """Session-only candidate and three fixed comparison partitions."""

    request_context: tuple[tuple[str, float], ...]
    candidate_id: str = field(repr=False)
    candidate_row: ComparisonRow = field(repr=False)
    new_sample_id: str = field(repr=False)
    original_dataset: ComparisonDataset = field(repr=False)
    original_human_dataset: ComparisonDataset = field(repr=False)
    reference_dataset: ComparisonDataset = field(repr=False)
    existing_local_ai_count: int
    existing_cloud_ai_count: int
    existing_unknown_ai_count: int
    _owner: object = field(repr=False, compare=False)
    _plan_token: object = field(repr=False, compare=False)

    def context(self) -> dict[str, float]:
        return dict(self.request_context)


@dataclass(frozen=True, slots=True)
class HistoricalSuggestion:
    """Validated local advice with its text hidden from incidental repr output."""

    action: str | None
    reason: str = field(repr=False)
    confidence: float
    eligible_for_adoption: bool
    _owner: object = field(repr=False, compare=False)
    _plan_token: object = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class HistoricalComparison:
    """Aggregate results for original, label-excluded, and assisted copies."""

    original_training_count: int
    reference_training_count: int
    existing_local_ai_count: int
    existing_cloud_ai_count: int
    existing_unknown_ai_count: int
    holdout_count: int
    original_correct: int
    original_incorrect: int
    original_unknown: int
    reference_correct: int
    reference_incorrect: int
    reference_unknown: int
    assisted_correct: int
    assisted_incorrect: int
    assisted_unknown: int
    improved_count: int
    tied_count: int
    regressed_count: int
    dataset: ComparisonDataset = field(repr=False)
    original_improved_count: int
    original_tied_count: int
    original_regressed_count: int


@dataclass(frozen=True, slots=True)
class HistoricalRequestSnapshot:
    """Immutable request identity kept only for one local review attempt."""

    generation: int
    request_token: int
    epoch_token: int
    plan: HistoricalReviewPlan = field(repr=False, compare=False)
    config: object = field(repr=False, compare=False)
    proof: object = field(repr=False, compare=False)
    context_json: str = field(repr=False)
    body_sha256: str = field(repr=False)


@dataclass(frozen=True, slots=True, init=False)
class HistoricalWaitSelection:
    """One preview-bound wait choice, active only for a single local request."""

    transport_timeout_seconds: int
    app_wait_limit_seconds: float
    started_at: float | None
    _permit: object = field(repr=False, compare=False)
    _snapshot: HistoricalRequestSnapshot = field(repr=False, compare=False)
    _review: object = field(repr=False, compare=False)
    _owner: object = field(repr=False, compare=False)

    def __init__(self, authority, permit, snapshot, review, owner,
                 transport_timeout_seconds, app_wait_limit_seconds, started_at):
        if authority is not _WAIT_SELECTION_AUTHORITY:
            raise ValueError("The local wait choice could not be bound safely.")
        allowed = (
            (HISTORICAL_WAIT_DEFAULT_TRANSPORT_SECONDS, HISTORICAL_WAIT_DEFAULT_APP_SECONDS),
            (HISTORICAL_WAIT_EXTENDED_TRANSPORT_SECONDS, HISTORICAL_WAIT_EXTENDED_APP_SECONDS),
        )
        if (type(transport_timeout_seconds) is not int
                or type(app_wait_limit_seconds) is not float
                or (transport_timeout_seconds, app_wait_limit_seconds) not in allowed
                or type(snapshot) is not HistoricalRequestSnapshot
                or type(owner) is not object
                or type(started_at) not in (float, type(None))
                or started_at is not None and (not math.isfinite(started_at) or started_at < 0)):
            raise ValueError("The local wait choice could not be bound safely.")
        object.__setattr__(self, "transport_timeout_seconds", transport_timeout_seconds)
        object.__setattr__(self, "app_wait_limit_seconds", app_wait_limit_seconds)
        object.__setattr__(self, "started_at", started_at)
        object.__setattr__(self, "_permit", permit)
        object.__setattr__(self, "_snapshot", snapshot)
        object.__setattr__(self, "_review", review)
        object.__setattr__(self, "_owner", owner)


class HistoricalRequestPermit:
    """Thread-safe revocation and one-send claim for a frozen local request."""

    __slots__ = (
        "_snapshot", "_lock", "_revoked", "_send_authorized",
        "_wait_selection", "_wait_owner",
    )

    def __init__(self, snapshot):
        if (type(snapshot) is not HistoricalRequestSnapshot
                or type(snapshot.generation) is not int or snapshot.generation < 1
                or type(snapshot.request_token) is not int or snapshot.request_token < 0
                or type(snapshot.epoch_token) is not int or snapshot.epoch_token < 1
                or type(snapshot.plan) is not HistoricalReviewPlan
                or type(snapshot.context_json) is not str
                or type(snapshot.body_sha256) is not str
                or re.fullmatch(r"[0-9a-f]{64}", snapshot.body_sha256) is None):
            raise ValueError("The local request could not be bound safely.")
        self._snapshot = snapshot
        self._lock = Lock()
        self._revoked = False
        self._send_authorized = False
        self._wait_selection = None
        self._wait_owner = object()

    @staticmethod
    def _configuration_matches(snapshot, epoch, current_config, current_proof):
        config = snapshot.config
        proof = snapshot.proof
        try:
            return (
                epoch.current(snapshot.epoch_token) is True
                and current_config is config and current_proof is proof
                and getattr(config, "provider", None) == "ollama_local"
                and getattr(config, "mode", None) == "local"
                and getattr(config, "modality", None) == "text"
                and getattr(config, "api_key", None) == ""
                and getattr(proof, "endpoint", None) == getattr(config, "endpoint", None)
                and getattr(getattr(proof, "identity", None), "name", None)
                == getattr(config, "model", None)
                and getattr(proof, "modality", None) == "text"
                and "completion" in getattr(proof, "capabilities", ())
            )
        except Exception:
            return False

    @staticmethod
    def _review_matches_snapshot(snapshot, review):
        try:
            return (
                type(review.purpose) is str
                and review.purpose == HISTORICAL_REVIEW_PURPOSE
                and review.recipient == "Ollama local"
                and review.mode == "local"
                and review.modality == "text"
                and review.model == getattr(snapshot.config, "model", None)
                and review.endpoint == getattr(snapshot.config, "endpoint", None)
                and review.context_json == snapshot.context_json
                and review.body_sha256 == snapshot.body_sha256
                and type(review.body_bytes) is int and review.body_bytes > 0
                and review.image_png is None
                and type(review.image_bytes) is int and review.image_bytes == 0
                and review.image_sha256 is None
            )
        except Exception:
            return False

    def select_wait(self, snapshot, review, epoch, current_config, current_proof, *, extended):
        """Mint a pending selection only from the active explicit request preview."""
        if type(extended) is not bool:
            return None
        with self._lock:
            if (self._snapshot is not snapshot or self._revoked or self._wait_selection is not None
                    or not self._configuration_matches(
                        snapshot, epoch, current_config, current_proof,
                    ) or not self._review_matches_snapshot(snapshot, review)):
                return None
            timeout, app_limit = (
                (HISTORICAL_WAIT_EXTENDED_TRANSPORT_SECONDS,
                 HISTORICAL_WAIT_EXTENDED_APP_SECONDS)
                if extended else
                (HISTORICAL_WAIT_DEFAULT_TRANSPORT_SECONDS,
                 HISTORICAL_WAIT_DEFAULT_APP_SECONDS)
            )
            selection = HistoricalWaitSelection(
                _WAIT_SELECTION_AUTHORITY, self, snapshot, review, self._wait_owner,
                timeout, app_limit, None,
            )
            self._wait_selection = selection
            return selection

    def activate_wait(self, selection, snapshot, review, epoch, current_config,
                      current_proof, started_at):
        """Bind the post-confirm monotonic start to the one preview choice."""
        if type(started_at) is not float or not math.isfinite(started_at) or started_at < 0:
            return None
        with self._lock:
            if (self._snapshot is not snapshot or self._wait_selection is not selection
                    or self._revoked or self._send_authorized
                    or type(selection) is not HistoricalWaitSelection
                    or selection._permit is not self or selection._owner is not self._wait_owner
                    or selection._snapshot is not snapshot or selection._review is not review
                    or selection.started_at is not None
                    or not self._configuration_matches(
                        snapshot, epoch, current_config, current_proof,
                    ) or not self._review_matches_snapshot(snapshot, review)):
                return None
            active = HistoricalWaitSelection(
                _WAIT_SELECTION_AUTHORITY, self, snapshot, review, self._wait_owner,
                selection.transport_timeout_seconds, selection.app_wait_limit_seconds,
                started_at,
            )
            self._wait_selection = active
            return active

    def wait_selection_current(self, selection, snapshot, review, epoch,
                               current_config, current_proof, *, require_started=True):
        with self._lock:
            return (
                self._snapshot is snapshot and self._wait_selection is selection
                and not self._revoked and type(selection) is HistoricalWaitSelection
                and selection._permit is self and selection._owner is self._wait_owner
                and selection._snapshot is snapshot and selection._review is review
                and (selection.started_at is not None if require_started else True)
                and self._configuration_matches(
                    snapshot, epoch, current_config, current_proof,
                ) and self._review_matches_snapshot(snapshot, review)
            )

    def current(self, snapshot, epoch, current_config, current_proof, *, wait_selection=None):
        """Check frozen state and revocation without consulting any UI object."""
        with self._lock:
            return (
                self._snapshot is snapshot and not self._revoked
                and self._wait_selection is wait_selection
                and self._configuration_matches(snapshot, epoch, current_config, current_proof)
            )

    def revoke(self):
        """Stop future authorization without waiting for transport work."""
        with self._lock:
            self._revoked = True
            return True

    def authorize_once(self, snapshot, epoch, current_config, current_proof, send_gate,
                       *, wait_selection=None):
        """Consume the already armed request gate once, without calling the UI."""
        if not callable(getattr(send_gate, "authorize", None)):
            return False
        with self._lock:
            if (self._snapshot is not snapshot or self._revoked or self._send_authorized
                    or self._wait_selection is not wait_selection
                    or self._wait_selection is not None
                    and (type(wait_selection) is not HistoricalWaitSelection
                         or wait_selection._permit is not self
                         or wait_selection._owner is not self._wait_owner
                         or wait_selection._snapshot is not snapshot
                         or wait_selection.started_at is None)
                    or not self._configuration_matches(
                        snapshot, epoch, current_config, current_proof,
                    )):
                return False
            if send_gate.authorize(snapshot.request_token) is not True:
                return False
            self._send_authorized = True
            return True

    def _active_wait_limits(self, selection):
        with self._lock:
            if (type(selection) is not HistoricalWaitSelection
                    or self._snapshot is not selection._snapshot
                    or self._wait_selection is not selection or self._revoked
                    or selection._permit is not self or selection._owner is not self._wait_owner
                    or type(selection.transport_timeout_seconds) is not int
                    or type(selection.app_wait_limit_seconds) is not float
                    or type(selection.started_at) is not float):
                return None
            pair = (selection.transport_timeout_seconds, selection.app_wait_limit_seconds)
            if pair == (
                    HISTORICAL_WAIT_DEFAULT_TRANSPORT_SECONDS,
                    HISTORICAL_WAIT_DEFAULT_APP_SECONDS):
                return pair
            if pair == (
                    HISTORICAL_WAIT_EXTENDED_TRANSPORT_SECONDS,
                    HISTORICAL_WAIT_EXTENDED_APP_SECONDS):
                return pair
            return None

    def transport_timeout_for(self, selection, prepared, config, identity, endpoint):
        limits = self._active_wait_limits(selection)
        if limits is None:
            return None
        snapshot = selection._snapshot
        review = selection._review
        try:
            if (config is not snapshot.config
                    or identity is not getattr(snapshot.proof, "identity", None)
                    or endpoint != getattr(snapshot.proof, "endpoint", None)
                    or endpoint != getattr(config, "endpoint", None)
                    or type(getattr(prepared, "body", None)) is not bytes
                    or prepared.purpose != HISTORICAL_REVIEW_PURPOSE
                    or prepared.provider != "ollama_local"
                    or prepared.mode != "local" or prepared.modality != "text"
                    or prepared.model != getattr(config, "model", None)
                    or prepared.endpoint != endpoint
                    or prepared.context_json != snapshot.context_json
                    or prepared.body_sha256 != snapshot.body_sha256
                    or hashlib.sha256(prepared.body).hexdigest() != snapshot.body_sha256
                    or not self._review_matches_snapshot(snapshot, review)):
                return None
        except Exception:
            return None
        return limits[0]


def historical_wait_app_limit(selection):
    """Return only the fixed app deadline bound to an active one-shot selection."""
    try:
        limits = selection._permit._active_wait_limits(selection)
    except Exception:
        return None
    return None if limits is None else limits[1]


def historical_wait_transport_timeout(selection, prepared, config, identity, endpoint):
    """Return a fixed transport limit only for its active preview-bound request."""
    try:
        return selection._permit.transport_timeout_for(
            selection, prepared, config, identity, endpoint,
        )
    except Exception:
        return None


def _finite_number(value, *, minimum, maximum, message="The selected Teach row cannot be verified."):
    if type(value) not in (int, float):
        raise ValueError(message)
    try:
        number = float(value)
    except OverflowError:
        raise ValueError(message) from None
    if (not math.isfinite(number) or not minimum <= number <= maximum
            or type(value) is int and int(number) != value):
        raise ValueError(message)
    return number


def _row_identity(row):
    if type(row) is not tuple or len(row) != 4:
        raise ValueError("The selected Teach row cannot be verified.")
    timestamp = _finite_number(row[0], minimum=0, maximum=3_600_000)
    dx = _finite_number(row[1], minimum=-480, maximum=480)
    dy = _finite_number(row[2], minimum=0, maximum=300)
    action = row[3]
    _finite_number(action, minimum=-1, maximum=1, message="The selected Teach action cannot be verified.")
    return timestamp, dx, dy, action


def _typed_row_signature(row):
    _row_identity(row)
    return tuple((type(value), value) for value in row)


def _position_key(row):
    _timestamp, dx, dy, _action = _row_identity(row)
    return (0.0 if dx == 0 else dx, 0.0 if dy == 0 else dy)


def _dataset_signature(dataset):
    validate_comparison_dataset(dataset)
    return tuple(
        tuple((
            row.sample_id, _typed_row_signature(row.row),
            row.source_category, row.ai_mode,
        ) for row in group)
        for group in (
            dataset.training_rows, dataset.reviewed_ai_rows,
            dataset.human_holdout_rows,
        )
    )


def _fresh_sample_id(occupied, candidate_id):
    for number in range(1, PlayStyle.CAPACITY + 1):
        value = f"sample-{number:04d}"
        if value not in occupied and value != candidate_id:
            return value
    raise ValueError(
        "There is no unused comparison ID for a separate local annotation. "
        "Reduce the saved comparison rows and compare again."
    )


def prepare_historical_review(dataset, examples, selected_example_id) -> HistoricalReviewPlan:
    """Bind one completed manual training row to the current comparison.

    The request context contains only dx and dy. Old AI rows are checked for
    position conflicts and counted as excluded, then omitted from all variants.
    """
    try:
        validate_comparison_dataset(dataset)
        if not dataset.human_holdout_rows:
            raise ValueError(
                "Select and compare at least one completed human holdout row before reviewing a Teach row."
            )
        if (type(examples) not in (tuple, list) or not examples
                or len(examples) > PlayStyle.CAPACITY
                or type(selected_example_id) is not str or not selected_example_id
                or len(selected_example_id) > 256):
            raise ValueError("The selected Teach row and comparison could not be verified.")
        examples = tuple(examples)
        if any(type(item) is not ReviewedExample for item in examples):
            raise ValueError("The selected Teach row and comparison could not be verified.")
        identifiers = tuple(item.example_id for item in examples)
        if (any(type(value) is not str or not value or len(value) > 256 for value in identifiers)
                or len(set(identifiers)) != len(identifiers)
                or selected_example_id not in identifiers):
            raise ValueError("The selected Teach row and comparison could not be verified.")

        id_pairs = comparison_id_map(examples)
        local_by_wire_id = {wire_id: local_id for local_id, wire_id in id_pairs}
        holdout_local_ids = tuple(
            local_by_wire_id[row.sample_id]
            for row in dataset.human_holdout_rows
            if row.sample_id in local_by_wire_id
        )
        if len(holdout_local_ids) != len(dataset.human_holdout_rows):
            raise ValueError(
                "The comparison holdout cannot be matched to the current completed Teach data. "
                "Compare the current rows again."
            )
        expected, _summary = build_comparison_dataset(examples, holdout_local_ids)
        if _dataset_signature(dataset) != _dataset_signature(expected):
            raise ValueError(
                "The full comparison partitions do not match the current Teach data. "
                "Compare the current rows again."
            )

        candidate = next(item for item in examples if item.example_id == selected_example_id)
        if (candidate.source_category not in _MANUAL_SOURCES
                or candidate.round_completed is not True or candidate.ai_mode is not None):
            raise ValueError(
                "Only a completed manual keyboard, pointer, or controller row can be reviewed."
            )
        timestamp, dx, dy, action = _row_identity(candidate.row)
        if type(action) is not int or action not in (-1, 0, 1):
            raise ValueError("Select a manually labeled discrete direction. Continuous actions are not eligible.")

        wire_id = dict(id_pairs).get(selected_example_id)
        training_matches = tuple(
            row for row in dataset.training_rows if row.sample_id == wire_id
        )
        if (len(training_matches) != 1
                or any(row.sample_id == wire_id for row in dataset.human_holdout_rows)):
            raise ValueError(
                "The selected row is not available for training because it belongs to the human holdout."
            )
        comparison_row = training_matches[0]
        if (comparison_row.source_category != candidate.source_category
                or comparison_row.ai_mode is not None
                or _typed_row_signature(comparison_row.row) != _typed_row_signature(candidate.row)):
            raise ValueError("The selected Teach row does not match the current comparison training data.")

        selected_position = _position_key(candidate.row)
        if sum(_position_key(item.row) == selected_position for item in examples) != 1:
            raise ValueError("The selected dx/dy position is repeated in the current Teach data.")
        all_dataset_rows = (
            *dataset.training_rows, *dataset.reviewed_ai_rows,
            *dataset.human_holdout_rows,
        )
        if sum(_position_key(item.row) == selected_position for item in all_dataset_rows) != 1:
            raise ValueError(
                "The selected dx/dy position overlaps a training, holdout, or accepted AI row."
            )

        manual_training_rows = tuple(dataset.training_rows)
        reference_rows = tuple(row for row in manual_training_rows if row.sample_id != wire_id)
        if (len(manual_training_rows) < PlayStyle.MIN_SAMPLES
                or len({row.row[3] for row in manual_training_rows}) < 2
                or len(reference_rows) < PlayStyle.MIN_SAMPLES
                or len({row.row[3] for row in reference_rows}) < 2):
            raise ValueError(
                "The original and label-excluded manual groups both need enough rows and two action labels."
            )
        occupied_ids = {row.sample_id for row in all_dataset_rows}
        occupied_ids.update(local_by_wire_id)
        new_sample_id = _fresh_sample_id(occupied_ids, wire_id)

        original_human = ComparisonDataset(
            training_rows=manual_training_rows,
            reviewed_ai_rows=(),
            human_holdout_rows=dataset.human_holdout_rows,
        )
        reference = ComparisonDataset(
            training_rows=reference_rows,
            reviewed_ai_rows=(),
            human_holdout_rows=dataset.human_holdout_rows,
        )
        validate_comparison_dataset(original_human)
        validate_comparison_dataset(reference)
        return HistoricalReviewPlan(
            (("dx", dx), ("dy", dy)), selected_example_id, comparison_row,
            new_sample_id, dataset, original_human, reference,
            sum(row.ai_mode == "local" for row in dataset.reviewed_ai_rows),
            sum(row.ai_mode == "cloud" for row in dataset.reviewed_ai_rows),
            sum(row.ai_mode == "unknown" for row in dataset.reviewed_ai_rows),
            _PLAN_OWNER, object(),
        )
    except ValueError:
        raise
    except Exception:
        raise ValueError("The selected Teach row and comparison could not be verified.") from None


def _safe_review_text(value, *, maximum):
    if (type(value) is not str or not value.strip() or len(value) > maximum
            or len(value.encode("utf-8", errors="strict")) > maximum * 4
            or any(unicodedata.category(character) in ("Cc", "Cf", "Cs", "Zl", "Zp")
                   for character in value)):
        raise ValueError("The local review text could not be verified safely.")
    return value.strip()


def validate_historical_suggestion(action, reason, confidence, *, plan,
                                   configured_secrets=()) -> HistoricalSuggestion:
    """Validate one bounded response and mark only confident known actions adoptable."""
    if (type(plan) is not HistoricalReviewPlan or plan._owner is not _PLAN_OWNER
            or action is not None
            and (type(action) is not str or action not in (*_ACTIONS, "unknown"))):
        raise ValueError("The local suggestion could not be verified.")
    reason = _safe_review_text(reason, maximum=_REASON_MAX)
    if type(confidence) not in (int, float):
        raise ValueError("The local suggestion could not be verified.")
    try:
        value = float(confidence)
    except OverflowError:
        raise ValueError("The local suggestion could not be verified.") from None
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("The local suggestion could not be verified.")
    secrets = (configured_secrets,) if type(configured_secrets) is str else tuple(configured_secrets)
    if any(type(secret) is not str for secret in secrets):
        raise ValueError("The local suggestion could not be verified.")
    if any(secret and secret in reason for secret in secrets):
        raise ValueError("The local suggestion contains sensitive data and was not shown.")
    normalized_action = None if action in (None, "unknown") or value < MIN_CONFIDENCE else action
    eligible = normalized_action in _ACTIONS and value >= MIN_CONFIDENCE
    return HistoricalSuggestion(
        normalized_action, reason, value, eligible, _SUGGESTION_OWNER,
        plan._plan_token,
    )


def validate_historical_adoption_reason(reason, *, configured_secrets=()) -> str:
    """Validate an unsaved local explanation required for explicit adoption."""
    reason = _safe_review_text(reason, maximum=_REASON_MAX)
    secrets = (configured_secrets,) if type(configured_secrets) is str else tuple(configured_secrets)
    if any(type(secret) is not str for secret in secrets):
        raise ValueError("The adoption reason could not be verified safely.")
    if any(secret and secret in reason for secret in secrets):
        raise ValueError("The adoption reason contains sensitive data. Nothing was recorded.")
    return reason


def build_historical_comparison(plan, suggestion, *, accepted=False, reason=None,
                                configured_secrets=()) -> ComparisonDataset:
    """Add one explicitly adopted local label to a separate manual-only copy."""
    if (type(plan) is not HistoricalReviewPlan or plan._owner is not _PLAN_OWNER
            or type(suggestion) is not HistoricalSuggestion
            or suggestion._owner is not _SUGGESTION_OWNER
            or suggestion._plan_token is not plan._plan_token
            or suggestion.eligible_for_adoption is not True
            or suggestion.action not in _ACTIONS
            or suggestion.confidence < MIN_CONFIDENCE
            or accepted is not True):
        raise ValueError("Only a current, confident local suggestion can enter a comparison copy.")
    validate_historical_adoption_reason(reason, configured_secrets=configured_secrets)
    if plan.new_sample_id == plan.candidate_row.sample_id:
        raise ValueError("A separate comparison ID could not be assigned to the local annotation.")
    row = tuple(plan.candidate_row.row[:3]) + (_ACTIONS[suggestion.action],)
    annotation = ComparisonRow(
        plan.new_sample_id, row, "reviewed_ai_annotation", "local",
    )
    assisted = ComparisonDataset(
        training_rows=plan.reference_dataset.training_rows,
        reviewed_ai_rows=(annotation,),
        human_holdout_rows=plan.reference_dataset.human_holdout_rows,
    )
    try:
        validate_comparison_dataset(assisted)
    except Exception:
        raise ValueError("The local label could not be added to the isolated comparison copy.") from None
    return assisted


def _group(report, mode, holdout_count):
    if (type(report) is not ComparisonReport
            or report.status != "available"
            or type(report.holdout_count) is not int
            or report.holdout_count != holdout_count
            or type(report.groups) is not tuple):
        raise ValueError("The historical comparison is unavailable for this dataset.")
    matches = tuple(
        item for item in report.groups
        if type(item) is GroupResult and item.mode == mode
    )
    if len(matches) != 1:
        raise ValueError("The historical comparison is unavailable for this dataset.")
    return matches[0]


def _counts(group, holdout_count):
    names = ("correct_count", "incorrect_count", "unknown_count")
    if (type(group) is not GroupResult
            or group.status != "available"
            or type(group.holdout_count) is not int
            or group.holdout_count != holdout_count):
        raise ValueError("The historical comparison is unavailable for this dataset.")
    values = tuple(getattr(group, name, None) for name in names)
    if (any(type(value) is not int or value < 0 for value in values)
            or sum(values) != holdout_count):
        raise ValueError("The historical comparison did not produce complete holdout counts.")
    return values


def _holdout_expectations(rows):
    if type(rows) is not tuple or not rows:
        raise ValueError("The historical comparison requires the selected human holdout.")
    identifiers = []
    directions = {}
    signatures = []
    for row in rows:
        if (type(row) is not ComparisonRow
                or type(row.sample_id) is not str
                or not row.sample_id
                or row.sample_id in directions
                or type(row.source_category) is not str
                or row.source_category not in _MANUAL_SOURCES
                or row.ai_mode is not None):
            raise ValueError("The historical comparison holdout could not be verified.")
        if type(row.row) is not tuple or len(row.row) != 4:
            raise ValueError("The historical comparison holdout could not be verified.")
        action = _finite_number(
            row.row[3], minimum=-1, maximum=1,
            message="The historical comparison holdout could not be verified.",
        )
        direction = 1 if action > 0 else -1 if action < 0 else 0
        identifiers.append(row.sample_id)
        directions[row.sample_id] = direction
        signatures.append((
            row.sample_id, _typed_row_signature(row.row),
            row.source_category, row.ai_mode,
        ))
    return tuple(identifiers), directions, tuple(signatures)


def _validated_prediction_rows(group, expected_directions, sample_ids, holdout_count):
    if (type(group) is not GroupResult
            or type(group.holdout_count) is not int
            or group.holdout_count != holdout_count
            or type(group.predictions) is not tuple
            or len(group.predictions) != holdout_count):
        raise ValueError("The historical comparison holdout changed between variants.")
    rows = {}
    totals = {"correct": 0, "incorrect": 0, "unknown": 0}
    for prediction in group.predictions:
        if type(prediction) is not RowPrediction:
            raise ValueError("The historical comparison holdout changed between variants.")
        sample_id = prediction.sample_id
        if (type(sample_id) is not str
                or sample_id not in expected_directions
                or sample_id in rows):
            raise ValueError("The historical comparison holdout changed between variants.")
        expected = expected_directions[sample_id]
        if (type(prediction.expected_direction) is not int
                or prediction.expected_direction != expected):
            raise ValueError("The historical comparison holdout changed between variants.")
        outcome = prediction.outcome
        if type(outcome) is not str or outcome not in ("correct", "incorrect", "unknown"):
            raise ValueError("The historical comparison produced an invalid row outcome.")
        predicted_direction = prediction.predicted_direction
        if outcome == "unknown":
            if predicted_direction is not None or prediction.prediction is not None:
                raise ValueError("The historical comparison produced an invalid row outcome.")
        else:
            if (type(predicted_direction) is not int
                    or predicted_direction not in (-1, 0, 1)):
                raise ValueError("The historical comparison produced an invalid row outcome.")
            predicted_action = _finite_number(
                prediction.prediction, minimum=-1, maximum=1,
                message="The historical comparison produced an invalid row outcome.",
            )
            actual_direction = (
                1 if predicted_action > 0 else -1 if predicted_action < 0 else 0
            )
            if (predicted_direction != actual_direction
                    or (outcome == "correct") != (predicted_direction == expected)):
                raise ValueError("The historical comparison produced an invalid row outcome.")
        rows[sample_id] = prediction
        totals[outcome] += 1
    if set(rows) != set(sample_ids):
        raise ValueError("The historical comparison holdout changed between variants.")
    if tuple(totals[name] for name in ("correct", "incorrect", "unknown")) != _counts(
            group, holdout_count):
        raise ValueError("The historical comparison did not produce complete holdout counts.")
    return rows


def _paired_outcome_counts(baseline, assisted, sample_ids):
    rank = {"incorrect": 0, "unknown": 1, "correct": 2}
    improved = tied = regressed = 0
    for sample_id in sample_ids:
        delta = rank[assisted[sample_id].outcome] - rank[baseline[sample_id].outcome]
        improved += delta > 0
        regressed += delta < 0
        tied += delta == 0
    return improved, tied, regressed


def compare_historical_variants(plan, suggestion, *, accepted=False, reason=None,
                                configured_secrets=()) -> HistoricalComparison:
    """Score three isolated variants against one validated human holdout."""
    assisted = build_historical_comparison(
        plan, suggestion, accepted=accepted, reason=reason,
        configured_secrets=configured_secrets,
    )
    holdout_rows = plan.original_human_dataset.human_holdout_rows
    sample_ids, expected_directions, holdout_signature = _holdout_expectations(holdout_rows)
    holdout_count = len(sample_ids)
    for dataset in (plan.reference_dataset, assisted):
        _ids, _directions, signature = _holdout_expectations(dataset.human_holdout_rows)
        if signature != holdout_signature:
            raise ValueError("The historical comparison holdout changed between variants.")

    original_report = compare_learning_data(plan.original_human_dataset)
    reference_report = compare_learning_data(plan.reference_dataset)
    assisted_report = compare_learning_data(assisted)
    original_group = _group(original_report, "baseline", holdout_count)
    reference_group = _group(reference_report, "baseline", holdout_count)
    assisted_group = _group(assisted_report, "local", holdout_count)
    original_counts = _counts(original_group, holdout_count)
    reference_counts = _counts(reference_group, holdout_count)
    assisted_counts = _counts(assisted_group, holdout_count)
    original_rows = _validated_prediction_rows(
        original_group, expected_directions, sample_ids, holdout_count,
    )
    reference_rows = _validated_prediction_rows(
        reference_group, expected_directions, sample_ids, holdout_count,
    )
    assisted_rows = _validated_prediction_rows(
        assisted_group, expected_directions, sample_ids, holdout_count,
    )
    improved, tied, regressed = _paired_outcome_counts(
        reference_rows, assisted_rows, sample_ids,
    )
    original_improved, original_tied, original_regressed = _paired_outcome_counts(
        original_rows, assisted_rows, sample_ids,
    )
    return HistoricalComparison(
        len(plan.original_human_dataset.training_rows),
        len(plan.reference_dataset.training_rows),
        plan.existing_local_ai_count, plan.existing_cloud_ai_count,
        plan.existing_unknown_ai_count, holdout_count,
        *original_counts, *reference_counts, *assisted_counts,
        improved, tied, regressed, assisted,
        original_improved, original_tied, original_regressed,
    )


def format_historical_comparison(result, *, translate=None) -> str:
    """Format aggregate-only paired results with optional template translation."""
    if type(result) is not HistoricalComparison or type(result.holdout_count) is not int:
        raise ValueError("The historical comparison cannot be displayed.")
    denominator = result.holdout_count
    summary_counts = (
        result.original_training_count, result.reference_training_count,
        result.existing_local_ai_count, result.existing_cloud_ai_count,
        result.existing_unknown_ai_count, result.original_correct,
        result.original_incorrect, result.original_unknown, result.reference_correct,
        result.reference_incorrect, result.reference_unknown, result.assisted_correct,
        result.assisted_incorrect, result.assisted_unknown, result.improved_count,
        result.tied_count, result.regressed_count, result.original_improved_count,
        result.original_tied_count, result.original_regressed_count,
    )
    if (denominator < 1
            or any(type(value) is not int or value < 0 for value in summary_counts)
            or result.improved_count + result.tied_count + result.regressed_count != denominator
            or result.original_improved_count + result.original_tied_count
            + result.original_regressed_count != denominator):
        raise ValueError("The historical comparison cannot be displayed.")
    if translate is not None and not callable(translate):
        raise ValueError("The historical comparison translation could not be verified.")

    def render(template, *values):
        try:
            localized = template if translate is None else translate(template)
            if type(localized) is not str:
                raise ValueError
            expected_fields = {str(index) for index in range(len(values))}
            fields = []
            for _literal, field_name, format_spec, conversion in Formatter().parse(localized):
                if field_name is None:
                    continue
                if (type(field_name) is not str or field_name not in expected_fields
                        or format_spec or conversion is not None):
                    raise ValueError
                fields.append(field_name)
            if len(fields) != len(values) or set(fields) != expected_fields:
                raise ValueError
            return localized.format(*values)
        except Exception:
            raise ValueError(
                "The historical comparison translation template could not be verified."
            ) from None

    def outcomes(template, training_count, correct, incorrect, unknown):
        if (any(type(value) is not int or value < 0
                for value in (training_count, correct, incorrect, unknown))
                or correct + incorrect + unknown != denominator):
            raise ValueError("The historical comparison cannot be displayed.")
        answered = correct + incorrect
        accuracy = (
            render("Direction accuracy among answered rows: {0}/{1}.", correct, answered)
            if answered else render("Direction accuracy is not available.")
        )
        return render(
            template, training_count, denominator, correct, incorrect, unknown, accuracy,
        )

    return "\n".join((
        render("Local historical Teach review · retrospective comparison only"),
        render("The same manually selected human holdout was used for all three groups ({0} rows).", denominator),
        outcomes("Original human-only data · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                 result.original_training_count, result.original_correct,
                 result.original_incorrect, result.original_unknown),
        outcomes("After excluding the selected human label · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                 result.reference_training_count, result.reference_correct,
                 result.reference_incorrect, result.reference_unknown),
        outcomes("With the accepted local annotation · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                 result.reference_training_count, result.assisted_correct,
                 result.assisted_incorrect, result.assisted_unknown),
        render("Assisted versus label-excluded manual reference · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.",
               denominator, result.improved_count, result.tied_count, result.regressed_count),
        render("Assisted versus original human-only data · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.",
               denominator, result.original_improved_count,
               result.original_tied_count, result.original_regressed_count),
        render("Paired direction outcomes rank correct above unknown above incorrect on the same human holdout. These are not game success rates."),
        render("Older AI rows were excluded from every variant · local {0} · cloud {1} · mode not recorded {2}.",
               result.existing_local_ai_count, result.existing_cloud_ai_count,
               result.existing_unknown_ai_count),
        render("The three variants compare direction only. Other continuous control values remain in the comparison data, but their magnitude, game response, and independent test performance are not measured."),
        render("The active model and original Teach rows were not changed. The AI annotation exists only in this separate comparison copy."),
    ))


# OpenAI-Codex
