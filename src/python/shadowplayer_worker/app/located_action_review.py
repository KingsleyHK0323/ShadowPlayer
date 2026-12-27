"""Read-only action evidence from a located frame patch. OpenAI-Codex_SourceCode03."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from queue import Empty, Queue
from threading import Event, Thread, get_ident
from time import monotonic

from shadowplayer_worker.app.visual_frame_search_ui import (
    FrameSearchOutcome, FrameSearchSnapshot, _MAX_BUDGET_MS, _rect,
)
from shadowplayer_worker.perception import visual_frame_search as search
from shadowplayer_worker.perception import visual_screen_review as screen
from shadowplayer_worker.teaching import visual_teaching as teaching


_STATUSES = frozenset({"supported", "insufficient", "conflict", "unknown", "stale", "timeout", "error"})


@dataclass(frozen=True, slots=True)
class LocatedActionResult:
    """Display facts only, with an explicit zero for supported neutral evidence."""

    status: str
    source: str
    support_count: int
    value: float | None

    def __post_init__(self):
        if type(self.status) is not str or self.status not in _STATUSES:
            raise ValueError("Invalid action review status")
        if type(self.source) is not str or self.source not in teaching.ACTION_SOURCES:
            raise ValueError("Invalid action review source")
        if type(self.support_count) is not int or not 0 <= self.support_count <= teaching.MAX_EXAMPLES:
            raise ValueError("Invalid action review support count")
        if self.status == "supported":
            if (self.support_count < teaching.MIN_PREDICTION_SUPPORT or type(self.value) is not float
                    or not -1.0 <= self.value <= 1.0):
                raise ValueError("Supported action review requires bounded evidence")
        elif self.value is not None:
            raise ValueError("Only supported action review can contain a value")


@dataclass(frozen=True, slots=True, repr=False)
class _Request:
    token: int
    snapshot: FrameSearchSnapshot
    outcome: FrameSearchOutcome
    source: str
    started_at: float
    cancelled: Event
    results: Queue[LocatedActionResult]


def _now():
    try:
        value = monotonic()
        if type(value) in (int, float) and 0 <= value <= 1e15:
            return float(value)
    except Exception:
        pass
    return None


def _time_status(started_at):
    now = _now()
    if now is None or now < started_at:
        return "error"
    return "timeout" if (now - started_at) * 1000 >= _MAX_BUDGET_MS else None


def _validate_request(snapshot, outcome, model, source):
    if type(source) is not str or source not in teaching.ACTION_SOURCES:
        raise ValueError("Select one supported action source")
    if type(snapshot) is not FrameSearchSnapshot or type(outcome) is not FrameSearchOutcome:
        raise ValueError("A validated frame search result is required")
    selection = snapshot.search_region
    scales = search.SEARCH_SCALES if selection is None else search.SCOPED_SEARCH_SCALES
    if (outcome.status not in ("supported", "unchanged")
            or outcome.completed_scales != len(scales) or outcome.planned_scales != len(scales)
            or outcome.elapsed_ms > _MAX_BUDGET_MS):
        raise ValueError("A complete unique frame search result is required")
    region = _rect(outcome.region, "located region", snapshot.frame_size)
    if (outcome.status == "unchanged") != (region == snapshot.anchor_region):
        raise ValueError("The result does not match the taught region")
    if selection is not None and not (
        selection[0] <= region[0] and selection[1] <= region[1]
        and region[2] <= selection[2] and region[3] <= selection[3]
    ):
        raise ValueError("The result is outside the confirmed search area")
    if any(screen._intersects(region, mask) or screen._intersects(snapshot.anchor_region, mask)
           for mask in snapshot.masks):
        raise ValueError("The result or taught region intersects an exclusion mask")
    width, height = region[2] - region[0], region[3] - region[1]
    if (min(width, height) < teaching.MIN_REGION_DIMENSION
            or max(width, height) > teaching.MAX_REGION_DIMENSION
            or width * height > teaching.MAX_REGION_PIXELS
            or max(width, height) > teaching.MAX_ASPECT_RATIO * min(width, height)):
        raise ValueError("The result exceeds the supported patch bounds")
    if type(model) is not teaching.VisualTeachingModel or id(model) != snapshot.model_identity:
        raise ValueError("The fitted visual model changed")
    if screen.project_region(snapshot.frame_size, model.normalized_region_anchor) != snapshot.anchor_region:
        raise ValueError("The taught region changed")
    examples = model.examples
    if (type(examples) is not tuple or not teaching.MIN_EXAMPLES <= len(examples) <= teaching.MAX_EXAMPLES
            or any(type(row) is not teaching.VisualExample or type(row.feature) is not teaching.VisualFeature
                   for row in examples)):
        raise ValueError("Bounded immutable visual examples are required")
    label_count = sum(row.label_id == snapshot.label_id for row in examples)
    if not teaching.MIN_PREDICTION_SUPPORT <= outcome.support_count <= label_count:
        raise ValueError("The located label has insufficient demonstrated support")
    return region, examples


def _copy_patch(masked_frame, frame_size, region):
    from PIL import Image

    if (type(masked_frame) is not Image.Image or masked_frame.size != frame_size
            or masked_frame.mode not in ("RGB", "RGBA", "L", "LA")
            or ("A" not in masked_frame.getbands() and "transparency" in masked_frame.info)):
        raise ValueError("A matching materialized masked frame is required")
    image = None
    try:
        with closing(masked_frame.crop(region)) as patch:
            # Make an independent pixel buffer without the original image's metadata.
            image = Image.frombytes(patch.mode, patch.size, patch.tobytes())
    except Exception:
        if image is not None:
            image.close()
        image = None
    if image is None:
        raise ValueError("The located pixel patch could not be copied")
    return image


def _prediction_result(prediction, label_id, source):
    if type(prediction) is not teaching.VisualPrediction:
        return LocatedActionResult("error", source, 0, None)
    if prediction.status in ("conflict", "unknown"):
        return LocatedActionResult(prediction.status, source, 0, None)
    if prediction.status != "supported" or prediction.action_source != source:
        return LocatedActionResult("error", source, 0, None)
    if prediction.label_id != label_id:
        return LocatedActionResult("unknown", source, 0, None)

    count = prediction.action_support_count
    reason = prediction.action_reason
    if reason == "conflicting_action_directions":
        return LocatedActionResult("conflict", source, count, None)
    if reason == "insufficient_source_support":
        return LocatedActionResult("insufficient", source, count, None)
    if reason == "supported" and type(prediction.action) is float:
        value = prediction.action
        return LocatedActionResult("supported", source, count, 0.0 if value == 0.0 else value)
    return LocatedActionResult("error", source, 0, None)


def _evaluate(image, examples, revision, label_id, source, checkpoint):
    with closing(image):
        if stopped := checkpoint():
            return stopped
        if "A" in image.getbands():
            with closing(image.getchannel("A")) as alpha:
                if alpha.getextrema() != (255, 255):
                    return LocatedActionResult("unknown", source, 0, None)
        try:
            feature = teaching.extract_masked_region_feature(image, mask_applied=True)
        except ValueError:
            return LocatedActionResult("unknown", source, 0, None)
    if stopped := checkpoint():
        return stopped
    if screen._model_revision(examples) != revision:
        return LocatedActionResult("stale", source, 0, None)
    if stopped := checkpoint():
        return stopped
    isolated = teaching.VisualTeachingModel.fit(examples)
    if stopped := checkpoint():
        return stopped
    return _prediction_result(isolated.observe(0, feature, action_source=source), label_id, source)


def _run_review(image, examples, revision, label_id, source, started_at, cancelled, results):
    def checkpoint():
        status = "stale" if cancelled.is_set() else _time_status(started_at)
        return LocatedActionResult(status, source, 0, None) if status is not None else None

    try:
        result = _evaluate(image, examples, revision, label_id, source, checkpoint)
    except Exception:
        result = LocatedActionResult("error", source, 0, None)
    if not cancelled.is_set():
        results.put_nowait(checkpoint() or result)


class LocatedActionReview:
    """An owner-thread poller with one worker, even while cancellation is draining."""

    def __init__(self):
        self._owner = get_ident()
        self._serial = 0
        self._request: _Request | None = None
        self._worker: Thread | None = None

    def _assert_owner(self):
        if get_ident() != self._owner:
            raise RuntimeError("Use the action review on its owner thread")

    @property
    def busy(self) -> bool:
        self._assert_owner()
        return self._worker is not None and self._worker.is_alive()

    def start(self, snapshot, outcome, masked_frame, model, source) -> int:
        """Take a bounded pixel copy. The caller can close its masked frame on return."""
        self._assert_owner()
        if self.busy:
            raise RuntimeError("The previous action review is still stopping")
        started_at = _now()
        if started_at is None:
            raise RuntimeError("The action review clock is unavailable")
        region, examples = _validate_request(snapshot, outcome, model, source)
        image = _copy_patch(masked_frame, snapshot.frame_size, region)

        self.cancel()
        self._serial += 1
        try:
            request = _Request(self._serial, snapshot, outcome, source, started_at, Event(), Queue(maxsize=1))
            worker = Thread(
                target=_run_review, daemon=True, name="shadowplayer-located-action-review",
                args=(image, examples, snapshot.model_revision, snapshot.label_id, source,
                      started_at, request.cancelled, request.results),
            )
            worker.start()
        except Exception:
            image.close()
        else:
            self._request, self._worker = request, worker
            return request.token
        raise RuntimeError("The action review could not be started")

    def poll(self, token, current_snapshot, current_outcome, source) -> LocatedActionResult | None:
        """Consume one current result. The caller revalidates live scope before presenting it."""
        self._assert_owner()
        request = self._request
        if request is None or type(token) is not int or token != request.token:
            return None
        if (type(current_snapshot) is not FrameSearchSnapshot or current_snapshot != request.snapshot
                or current_outcome is not request.outcome or type(source) is not str or source != request.source):
            self.cancel()
            return LocatedActionResult("stale", request.source, 0, None)
        if status := _time_status(request.started_at):
            self.cancel()
            return LocatedActionResult(status, request.source, 0, None)

        # Read liveness first, so an exit between the check and get cannot hide a result.
        running = self.busy
        try:
            result = request.results.get_nowait()
        except Empty:
            if running:
                return None
            result = LocatedActionResult("error", request.source, 0, None)
        if status := _time_status(request.started_at):
            self.cancel()
            return LocatedActionResult(status, request.source, 0, None)
        self._request = None
        return result

    def cancel(self) -> None:
        """Forget the ticket without waiting for or closing worker-owned pixels."""
        self._assert_owner()
        if self._request is not None:
            self._request.cancelled.set()
            self._request = None
