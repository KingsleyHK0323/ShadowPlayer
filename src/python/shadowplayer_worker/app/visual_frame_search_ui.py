"""Tk-free worker and display helpers for one-frame visual search. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from queue import Empty, Queue
from threading import Event, Lock, Thread, get_ident
from time import monotonic
from typing import Literal

from shadowplayer_worker.perception import visual_frame_search as _frame_search
from shadowplayer_worker.perception import visual_screen_review as _screen_review
from shadowplayer_worker.teaching import visual_teaching as _teaching


Rect = tuple[int, int, int, int]
_MAX_GENERATION = 2_147_483_647
_MAX_BUDGET_MS = 2_500
_MAX_DISPLAY_COORDINATE = 1_000_000
_SELECTED_SEARCH_SCALES = (1.0, 0.9, 1.1, 0.75, 1.25, 0.875, 1.125)
_SUCCESS_STATUSES = frozenset({"supported", "unchanged"})
_SEARCH_STATUSES = frozenset({
    "supported", "unchanged", "unknown", "conflict", "ambiguous",
    "blocked", "cancelled", "budget_exhausted",
})

_STATUS_MESSAGES = {
    "supported": "One taught label was found away from its taught position.",
    "unchanged": "The selected label remains supported at its taught position.",
    "unknown": "No location met the selected label's support checks.",
    "conflict": "Taught labels disagree at a possible location. No box is shown.",
    "ambiguous": "More than one possible location was found. No box is shown.",
    "blocked": "The current frame or exclusion masks do not permit this search.",
    "cancelled": "Search cancelled. No location is shown.",
    "budget_exhausted": "The bounded search did not finish. No location is shown.",
    "error": "Search could not be completed. No location is shown.",
    "stale": "The frame or selection changed. The old result was cleared.",
}

# OpenAI-Codex_SourceCode03: fixed producer reasons are the only limit copy shown.
_LIMIT_MESSAGES = {
    "deadline": "The search time limit was reached.",
    "candidate_limit": "Too many candidate positions to check.",
    "ranking_limit": "Too many matches to compare in detail.",
}


def _integer(value, name, minimum=0, maximum=_MAX_GENERATION):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be a bounded integer")
    return value


def _size(value, name="frame_size"):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(type(item) is not int for item in value)):
        raise ValueError(f"{name} must contain two integers")
    width, height = value
    if (not 1 <= width <= _screen_review.MAX_FRAME_DIMENSION
            or not 1 <= height <= _screen_review.MAX_FRAME_DIMENSION
            or width * height > _screen_review.MAX_FRAME_PIXELS):
        raise ValueError(f"{name} is outside the supported frame bounds")
    return width, height


def _rect(value, name, frame_size):
    if (not isinstance(value, (tuple, list)) or len(value) != 4
            or any(type(item) is not int for item in value)):
        raise ValueError(f"{name} must be a half-open integer rectangle")
    left, top, right, bottom = value
    width, height = frame_size
    if (left < 0 or top < 0 or left >= right or top >= bottom
            or right > width or bottom > height):
        raise ValueError(f"{name} must have positive in-frame area")
    return left, top, right, bottom


def _display_rect(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 4
            or any(type(item) is not int for item in value)):
        raise ValueError("display_rect must be a half-open integer rectangle")
    left, top, right, bottom = value
    if (any(abs(item) > _MAX_DISPLAY_COORDINATE for item in value)
            or left >= right or top >= bottom):
        raise ValueError("display_rect must have bounded positive area")
    return left, top, right, bottom


def _close_owned_image(image):
    close = getattr(image, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def fit_image_rect(frame_size, viewport_rect) -> Rect:
    """Return the centered, aspect-preserving image area inside a widget viewport."""
    width, height = _size(frame_size)
    left, top, right, bottom = _display_rect(viewport_rect)
    viewport_width, viewport_height = right - left, bottom - top
    if viewport_width * height <= viewport_height * width:
        display_width = viewport_width
        display_height = max(1, height * viewport_width // width)
    else:
        display_height = viewport_height
        display_width = max(1, width * viewport_height // height)
    display_left = left + (viewport_width - display_width) // 2
    display_top = top + (viewport_height - display_height) // 2
    return (
        display_left, display_top,
        display_left + display_width, display_top + display_height,
    )


def project_half_open_rect(frame_rect, frame_size, display_rect) -> Rect:
    """Project a frame-space half-open box outward into the displayed image area."""
    width, height = _size(frame_size)
    left, top, right, bottom = _rect(frame_rect, "frame_rect", (width, height))
    display_left, display_top, display_right, display_bottom = _display_rect(display_rect)
    display_width = display_right - display_left
    display_height = display_bottom - display_top
    projected_left = display_left + left * display_width // width
    projected_top = display_top + top * display_height // height
    projected_right = display_left + (right * display_width + width - 1) // width
    projected_bottom = display_top + (bottom * display_height + height - 1) // height
    projected_right = min(display_right, max(projected_left + 1, projected_right))
    projected_bottom = min(display_bottom, max(projected_top + 1, projected_bottom))
    return projected_left, projected_top, projected_right, projected_bottom


@dataclass(frozen=True, slots=True)
class FrameSearchSnapshot:
    """Ephemeral freshness data with no image, label text, or action value."""

    source_generation: int
    source_identity: int = field(repr=False)
    scope_revision: int
    page_revision: int
    frame_id: int
    captured_at_ms: int
    frame_identity: int = field(repr=False)
    frame_size: tuple[int, int]
    masks: tuple[Rect, ...] = field(repr=False)
    project_slot: int
    project_identity: int = field(repr=False)
    model_identity: int = field(repr=False)
    model_revision: str = field(repr=False)
    label_id: int
    anchor_region: Rect = field(repr=False)
    search_region: Rect | None = field(default=None, repr=False)
    selection_identity: int | None = field(default=None, repr=False)

    def __post_init__(self):
        _integer(self.source_generation, "source_generation")
        _integer(self.source_identity, "source_identity", 1, 9_223_372_036_854_775_807)
        _integer(self.scope_revision, "scope_revision")
        _integer(self.page_revision, "page_revision")
        _integer(self.frame_id, "frame_id", 1)
        _integer(self.captured_at_ms, "captured_at_ms")
        _integer(self.frame_identity, "frame_identity", 1, 9_223_372_036_854_775_807)
        frame_size = _size(self.frame_size)
        object.__setattr__(self, "frame_size", frame_size)
        if not isinstance(self.masks, tuple):
            raise ValueError("masks must be an immutable tuple")
        masks = _screen_review._validate_masks(self.masks, frame_size)
        if masks != self.masks:
            raise ValueError("masks must be sorted and normalized")
        if not 1 <= _integer(self.project_slot, "project_slot", 1, 8) <= 8:
            raise ValueError("project_slot is outside the current project limit")
        _integer(self.project_identity, "project_identity", 1, 9_223_372_036_854_775_807)
        _integer(self.model_identity, "model_identity", 1, 9_223_372_036_854_775_807)
        if (not isinstance(self.model_revision, str) or len(self.model_revision) != 64
                or any(character not in "0123456789abcdef" for character in self.model_revision)):
            raise ValueError("model_revision must be a lowercase SHA-256 digest")
        _integer(self.label_id, "label_id", 1, _teaching.MAX_IDENTIFIER)
        object.__setattr__(
            self, "anchor_region",
            _rect(self.anchor_region, "anchor_region", frame_size),
        )
        if (self.search_region is None) != (self.selection_identity is None):
            raise ValueError("A selected search region and its identity must be provided together")
        if self.search_region is not None:
            _integer(self.selection_identity, "selection_identity", 1, 9_223_372_036_854_775_807)
            if type(self.search_region) is not tuple:
                raise ValueError("search_region must be an immutable rectangle")
            region = _rect(self.search_region, "search_region", frame_size)
            if min(region[2] - region[0], region[3] - region[1]) < _teaching.MIN_REGION_DIMENSION:
                raise ValueError("The selected search region is too small")
            if any(_screen_review._intersects(region, mask) for mask in masks):
                raise ValueError("The selected search region intersects an exclusion mask")
            if any(_screen_review._intersects(self.anchor_region, mask) for mask in masks):
                raise ValueError("The taught region intersects an exclusion mask")

    def __repr__(self):
        return "FrameSearchSnapshot(<ephemeral frame and project binding>)"


def make_frame_search_snapshot(
    *,
    source_generation,
    source,
    scope_revision,
    page_revision,
    frame_id,
    captured_at_ms,
    masked_frame,
    masks,
    project_slot,
    project,
    model,
    label_id,
    search_region: Rect | None = None,
    selection_identity: int | None = None,
) -> FrameSearchSnapshot:
    """Bind one caller-authorized masked frame to one fitted project and label."""
    if source is None or project is None:
        raise ValueError("A current source and visual project are required")
    if not isinstance(model, _teaching.VisualTeachingModel):
        raise ValueError("A fitted visual model is required")
    frame_size = _size(getattr(masked_frame, "size", None))
    examples = model.examples
    if not isinstance(examples, tuple) or len(examples) > _teaching.MAX_EXAMPLES:
        raise ValueError("The selected project examples are outside the safe bound")
    _integer(label_id, "label_id", 1, _teaching.MAX_IDENTIFIER)
    if sum(example.label_id == label_id for example in examples) < _teaching.MIN_PREDICTION_SUPPORT:
        raise ValueError("Choose a taught label with at least two examples")
    normalized_masks = _screen_review._validate_masks(masks, frame_size)
    anchor = _screen_review.project_region(
        frame_size, model.normalized_region_anchor,
    )
    return FrameSearchSnapshot(
        source_generation=source_generation,
        source_identity=id(source),
        scope_revision=scope_revision,
        page_revision=page_revision,
        frame_id=frame_id,
        captured_at_ms=captured_at_ms,
        frame_identity=id(masked_frame),
        frame_size=frame_size,
        masks=normalized_masks,
        project_slot=project_slot,
        project_identity=id(project),
        model_identity=id(model),
        model_revision=_screen_review._model_revision(examples),
        label_id=label_id,
        anchor_region=anchor,
        search_region=search_region,
        selection_identity=selection_identity,
    )


OutcomeStatus = Literal[
    "supported", "unchanged", "unknown", "conflict", "ambiguous",
    "blocked", "cancelled", "budget_exhausted", "error", "stale",
]


@dataclass(frozen=True, slots=True)
class FrameSearchOutcome:
    """Sanitized display facts. It never contains pixels, features, or actions."""

    status: OutcomeStatus
    message: str
    region: Rect | None
    support_count: int
    feature_distance: float | None
    feature_margin: float | None
    elapsed_ms: int
    completed_scales: int
    planned_scales: int
    limit_reason: _frame_search.SearchLimitReason | None = None

    def __post_init__(self):
        if self.status not in _STATUS_MESSAGES:
            raise ValueError("status is not supported")
        if self.limit_reason is not None and (
                self.status != "budget_exhausted" or type(self.limit_reason) is not str
                or self.limit_reason not in _LIMIT_MESSAGES):
            raise ValueError("limit reason is not supported")
        if not isinstance(self.message, str) or len(self.message) > 512:
            raise ValueError("message is outside the display limit")
        _integer(self.support_count, "support_count", 0, _teaching.MAX_EXAMPLES)
        _integer(self.elapsed_ms, "elapsed_ms", 0, _MAX_BUDGET_MS + 100)
        _integer(self.completed_scales, "completed_scales", 0, 32)
        _integer(self.planned_scales, "planned_scales", 0, 32)
        if self.completed_scales > self.planned_scales:
            raise ValueError("completed_scales cannot exceed planned_scales")
        if self.region is not None:
            if self.status not in _SUCCESS_STATUSES:
                raise ValueError("Only a supported result may expose a region")
            if (not isinstance(self.region, tuple) or len(self.region) != 4
                    or any(type(value) is not int for value in self.region)):
                raise ValueError("region must be a half-open integer rectangle")
        if self.status in _SUCCESS_STATUSES:
            if self.region is None or self.support_count < _teaching.MIN_PREDICTION_SUPPORT:
                raise ValueError("Supported results require a region and two examples")
            for value in (self.feature_distance, self.feature_margin):
                if (type(value) not in (int, float) or not math.isfinite(value)
                        or not 0.0 <= value <= 1.0):
                    raise ValueError("Supported results require finite evidence measures")
        elif (self.region is not None or self.support_count
              or self.feature_distance is not None or self.feature_margin is not None):
            raise ValueError("Unresolved results cannot expose a location or support evidence")


@dataclass(frozen=True, slots=True)
class FrameSearchUpdate:
    token: int
    state: Literal["complete", "stale"]
    outcome: FrameSearchOutcome


@dataclass(slots=True)
class _WorkerState:
    token: int
    snapshot: FrameSearchSnapshot
    cancelled: Event
    examples: tuple
    anchor: tuple[float, float, float, float]
    started_at: float = field(repr=False)
    frame_copy: object = field(repr=False)
    thread: Thread | None = field(default=None, repr=False)


class FrameSearchBusyError(RuntimeError):
    """Raised when the previous bounded search has not stopped."""


def _message(key, translate, *values):
    template = key if translate is None else translate(key)
    return template.format(*values) if values else template


def _outcome_message(status, support_count, distance, margin, completed, planned, *, translate=None):
    message = _message(_STATUS_MESSAGES[status], translate)
    if status in _SUCCESS_STATUSES:
        return message + " " + _message(
            "Support from {0} examples. Feature distance {1} and margin {2} "
            "are model measures, not probabilities.",
            translate, support_count, f"{distance:.3f}", f"{margin:.3f}",
        )
    if planned:
        message += " " + _message(
            "Completed {0} of {1} search scales.", translate, completed, planned,
        )
    return message


def _outcome(status, *, region=None, support_count=0, distance=None, margin=None,
             elapsed_ms=0, completed_scales=0, planned_scales=0, limit_reason=None):
    message = _outcome_message(status, support_count, distance, margin, completed_scales, planned_scales)
    return FrameSearchOutcome(
        status, message, region, support_count, distance, margin,
        elapsed_ms, completed_scales, planned_scales, limit_reason,
    )


def _sanitize_search_result(result, snapshot, budget_ms):
    if not isinstance(result, _frame_search.VisualSearchResult):
        return _outcome("error")
    coverage = result.coverage
    try:
        if (coverage.frame_width != snapshot.frame_size[0]
                or coverage.frame_height != snapshot.frame_size[1]):
            return _outcome("error")
        expected_region = snapshot.search_region
        reported_region = getattr(coverage, "search_region", None)
        if reported_region is not None and (
            type(reported_region) is not tuple
            or any(type(edge) is not int for edge in reported_region)
        ):
            return _outcome("error")
        if reported_region != expected_region:
            return _outcome("error")
        expected_scales = _frame_search.SEARCH_SCALES
        if expected_region is not None:
            expected_scales = _SELECTED_SEARCH_SCALES
            left, top, right, bottom = expected_region
            area = (right - left) * (bottom - top)
            if type(coverage.total_pixels) is not int or coverage.total_pixels != area:
                return _outcome("error")
        scale_factors = coverage.scale_factors
        if (type(scale_factors) is not tuple or any(type(scale) is not float for scale in scale_factors)
                or scale_factors != expected_scales):
            return _outcome("error")
        planned = _integer(coverage.planned_scales, "planned_scales", 0, 32)
        if planned != len(expected_scales):
            return _outcome("error")
        completed = _integer(coverage.completed_scales, "completed_scales", 0, 32)
        elapsed = _integer(result.elapsed_ms, "elapsed_ms", 0, budget_ms + 100)
        if completed > planned:
            return _outcome("error")
        if result.status not in _SEARCH_STATUSES:
            return _outcome("error")
        if result.status not in _SUCCESS_STATUSES:
            reason = None
            if result.status == "budget_exhausted":
                reported_reason = getattr(result, "limit_reason", None)
                if (type(reported_reason) is str and reported_reason in _LIMIT_MESSAGES
                        and (reported_reason != "deadline" or elapsed >= budget_ms)):
                    reason = reported_reason
            return _outcome(
                result.status,
                elapsed_ms=elapsed,
                completed_scales=completed,
                planned_scales=planned,
                limit_reason=reason,
            )
        if (planned == 0 or completed != planned
                or coverage.coarse_grid_exhaustive is not True
                or elapsed > budget_ms):
            return _outcome(
                "budget_exhausted",
                elapsed_ms=elapsed,
                completed_scales=completed,
                planned_scales=planned,
            )
        if result.label_id != snapshot.label_id:
            return _outcome("error")
        region = _rect(result.region, "search result region", snapshot.frame_size)
        if ((result.status == "unchanged" and region != snapshot.anchor_region)
                or (result.status == "supported" and region == snapshot.anchor_region)):
            return _outcome("error")
        if expected_region is not None and not (
            left <= region[0] and top <= region[1] and region[2] <= right and region[3] <= bottom
        ):
            return _outcome("error")
        if any(_screen_review._intersects(region, mask) for mask in snapshot.masks):
            return _outcome("error")
        support = _integer(
            result.support_count, "support_count",
            _teaching.MIN_PREDICTION_SUPPORT, _teaching.MAX_EXAMPLES,
        )
        distance, margin = result.distance, result.margin
        if any(type(value) not in (int, float) or not math.isfinite(value)
               or not 0.0 <= value <= 1.0 for value in (distance, margin)):
            return _outcome("error")
        return _outcome(
            result.status, region=region, support_count=support,
            distance=float(distance), margin=float(margin),
            elapsed_ms=elapsed, completed_scales=completed,
            planned_scales=planned,
        )
    except (AttributeError, TypeError, ValueError, OverflowError):
        return _outcome("error")


class FrameSearchCoordinator:
    """Run at most one cancellable search without calling a UI toolkit."""

    def __init__(self, *, search=None, budget_ms=2_500, clock=None):
        if type(budget_ms) is not int or not 50 <= budget_ms <= _MAX_BUDGET_MS:
            raise ValueError("budget_ms must be from 50 through 2500")
        if search is not None and not callable(search):
            raise ValueError("search must be callable")
        if clock is not None and not callable(clock):
            raise ValueError("clock must be callable")
        self._search = search or _frame_search.search_visual_label
        self._budget_ms = budget_ms
        self._clock = clock or monotonic
        self._owner_thread = get_ident()
        self._lock = Lock()
        self._results = Queue(maxsize=1)
        self._serial = 0
        self._state: _WorkerState | None = None
        self._visible: FrameSearchOutcome | None = None

    def _assert_owner_thread(self):
        if get_ident() != self._owner_thread:
            raise RuntimeError("Submit, poll, and cancellation must run on the owner thread")

    def _clock_value(self):
        try:
            value = self._clock()
            if type(value) not in (int, float) or not math.isfinite(value):
                return None
            return float(value)
        except Exception:
            return None

    @property
    def busy(self):
        self._assert_owner_thread()
        state = self._state
        return bool(state is not None and state.thread is not None and state.thread.is_alive())

    @property
    def visible_result(self):
        self._assert_owner_thread()
        return self._visible

    def _drain_results_locked(self):
        while True:
            try:
                self._results.get_nowait()
            except Empty:
                return

    def start(self, snapshot, masked_frame, project, model):
        """Copy one validated masked frame, then launch one bounded daemon worker."""
        self._assert_owner_thread()
        if not isinstance(snapshot, FrameSearchSnapshot):
            raise ValueError("A validated frame search snapshot is required")
        if not isinstance(model, _teaching.VisualTeachingModel):
            raise ValueError("A fitted visual model is required")
        if project is None or id(project) != snapshot.project_identity:
            raise ValueError("The selected visual project changed")
        if id(model) != snapshot.model_identity:
            raise ValueError("The selected visual model changed")
        size = _size(getattr(masked_frame, "size", None))
        if size != snapshot.frame_size or id(masked_frame) != snapshot.frame_identity:
            raise ValueError("The authorized frame changed")
        examples = model.examples
        if (not isinstance(examples, tuple) or len(examples) > _teaching.MAX_EXAMPLES
                or _screen_review._model_revision(examples) != snapshot.model_revision):
            raise ValueError("The selected visual examples changed")
        anchor = tuple(model.normalized_region_anchor)
        if _screen_review.project_region(size, anchor) != snapshot.anchor_region:
            raise ValueError("The selected project region changed")
        if sum(example.label_id == snapshot.label_id for example in examples) < _teaching.MIN_PREDICTION_SUPPORT:
            raise ValueError("The selected label no longer has two examples")
        mode = getattr(masked_frame, "mode", None)
        if mode not in ("RGB", "RGBA", "L", "LA"):
            raise ValueError("Only a supported masked image can be searched")
        with self._lock:
            state = self._state
            if state is not None and state.thread is not None and state.thread.is_alive():
                raise FrameSearchBusyError(
                    "The previous bounded search is still stopping. No second search was started."
                )
            self._drain_results_locked()
        try:
            copy_image = masked_frame.copy()
        except Exception:
            raise ValueError("A bounded frame copy could not be created") from None
        if (copy_image is masked_frame or getattr(copy_image, "size", None) != size
                or getattr(copy_image, "mode", None) != mode):
            if copy_image is not masked_frame:
                _close_owned_image(copy_image)
            raise ValueError("A bounded frame copy could not be created")

        started_at = self._clock_value()
        if started_at is None:
            _close_owned_image(copy_image)
            raise ValueError("The bounded search clock is unavailable")

        with self._lock:
            state = self._state
            if state is not None and state.thread is not None and state.thread.is_alive():
                _close_owned_image(copy_image)
                raise FrameSearchBusyError(
                    "The previous bounded search is still stopping. No second search was started."
                )
            self._drain_results_locked()
            self._serial += 1
            token = self._serial
            state = _WorkerState(
                token, snapshot, Event(), tuple(examples), anchor, started_at, copy_image,
            )
            worker = Thread(
                target=self._run_worker, args=(state,),
                name="shadowplayer-visual-frame-search", daemon=True,
            )
            state.thread = worker
            self._state = state
            self._visible = None
            try:
                worker.start()
            except Exception:
                self._state = None
                state.cancelled.set()
                state.frame_copy = None
                state.examples = ()
                _close_owned_image(copy_image)
                raise RuntimeError("The bounded search could not be started") from None
        return token

    def _run_worker(self, state):
        result = None
        outcome = None
        frame_copy = state.frame_copy
        model_snapshot = None
        try:
            if state.cancelled.is_set():
                outcome = _outcome("cancelled")
            else:
                model_snapshot = _teaching.VisualTeachingModel.fit(state.examples)
                options = {}
                if state.snapshot.search_region is not None:
                    options["search_region"] = state.snapshot.search_region
                result = self._search(
                    frame_copy, state.snapshot.masks, model_snapshot,
                    state.snapshot.label_id, scope_current=True,
                    original_region=state.snapshot.anchor_region,
                    cancelled=state.cancelled.is_set,
                    budget_ms=self._budget_ms,
                    **options,
                )
                outcome = _sanitize_search_result(result, state.snapshot, self._budget_ms)
        except PermissionError:
            outcome = _outcome("blocked")
        except Exception:
            outcome = _outcome("error")
        finally:
            result = None
            model_snapshot = None
            try:
                frame_copy.close()
            except Exception:
                outcome = _outcome("error")
            with self._lock:
                state.frame_copy = None
                state.examples = ()
                if state.cancelled.is_set():
                    outcome = None
                if (outcome is not None and self._state is state
                        and self._serial == state.token):
                    try:
                        self._results.put_nowait((state.token, state.snapshot, outcome))
                    except Exception:
                        pass

    def poll(self, token, current_snapshot):
        """Return one result only when its complete immutable context is still current."""
        self._assert_owner_thread()
        if type(token) is not int:
            return None
        with self._lock:
            state = self._state
            if (state is None or token != state.token or token != self._serial
                    or state.cancelled.is_set()):
                return None
            if (not isinstance(current_snapshot, FrameSearchSnapshot)
                    or current_snapshot != state.snapshot):
                state.cancelled.set()
                self._serial += 1
                self._visible = _outcome("stale")
                self._drain_results_locked()
                return FrameSearchUpdate(token, "stale", self._visible)
            now = self._clock_value()
            if (now is None or now < state.started_at
                    or (now - state.started_at) * 1000 >= self._budget_ms):
                state.cancelled.set()
                self._serial += 1
                self._visible = _outcome(
                    "budget_exhausted", elapsed_ms=self._budget_ms,
                    limit_reason="deadline" if now is not None and now >= state.started_at else None,
                )
                self._drain_results_locked()
                return FrameSearchUpdate(token, "complete", self._visible)
            try:
                result_token, snapshot, outcome = self._results.get_nowait()
            except Empty:
                thread = state.thread
                if thread is None or not thread.is_alive():
                    state.cancelled.set()
                    self._serial += 1
                    self._visible = _outcome("error")
                    self._drain_results_locked()
                    return FrameSearchUpdate(token, "complete", self._visible)
                return None
            if result_token != token or snapshot != state.snapshot:
                state.cancelled.set()
                self._serial += 1
                self._visible = _outcome("stale")
                return FrameSearchUpdate(token, "stale", self._visible)
            self._visible = outcome
            return FrameSearchUpdate(token, "complete", outcome)

    def cancel(self, token=None):
        """Invalidate the current result without waiting for or closing worker-owned pixels."""
        self._assert_owner_thread()
        with self._lock:
            state = self._state
            if token is not None and (
                type(token) is not int or state is None or token != state.token
                or token != self._serial
            ):
                return False
            self._serial += 1
            if state is not None:
                state.cancelled.set()
            self._visible = None
            self._drain_results_locked()
            return state is not None


# OpenAI-Codex_SourceCode04: Translate only owned templates, never an outcome or exception string.
def format_outcome_details(
    outcome: FrameSearchOutcome, *, translate=None, search_region: Rect | None = None,
) -> str:
    """Format fixed status and coverage text with an optional template translator."""
    if not isinstance(outcome, FrameSearchOutcome):
        raise ValueError("outcome must be a sanitized FrameSearchOutcome")
    base_message = _STATUS_MESSAGES[outcome.status]
    if translate is None and search_region is None and outcome.message == base_message:
        message = base_message
    else:
        message = _outcome_message(
            outcome.status, outcome.support_count, outcome.feature_distance, outcome.feature_margin,
            outcome.completed_scales, outcome.planned_scales, translate=translate,
        )
    if outcome.status in _SUCCESS_STATUSES:
        message += " " + _message(
            "Search coverage completed {0} of {1} scales.", translate,
            outcome.completed_scales, outcome.planned_scales,
        )
    if outcome.status == "budget_exhausted":
        if outcome.limit_reason is not None:
            message += " " + _message(_LIMIT_MESSAGES[outcome.limit_reason], translate)
            message += " " + _message("Select a smaller area and search again.", translate)
        elif translate is not None or search_region is not None:
            message += " " + _message(
                "The search limit was reached. Select a smaller area and search again.", translate,
            )
    if search_region is not None:
        message = _message("Selected area only.", translate) + " " + message
        message += " " + _message("A match outside the selected area cannot be ruled out.", translate)
    return message


__all__ = [
    "FrameSearchBusyError", "FrameSearchCoordinator", "FrameSearchOutcome",
    "FrameSearchSnapshot", "FrameSearchUpdate", "fit_image_rect",
    "format_outcome_details", "make_frame_search_snapshot",
    "project_half_open_rect",
]
