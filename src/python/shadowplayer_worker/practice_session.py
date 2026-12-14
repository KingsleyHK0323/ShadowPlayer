"""Pure state transitions for the first-party offline practice candidate.

OpenAI-Codex_beta_practice_session
B17 integration: OpenAI-Codex
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import isfinite

if __package__:
    from .teach_rounds import MANUAL_SOURCES, TeachRoundOutcome
else:
    from teach_rounds import MANUAL_SOURCES, TeachRoundOutcome


WIDTH = 480
HEIGHT = 300
BALL_COLOR = (255, 183, 86)  # #ffb756
PADDLE_COLOR = (135, 244, 239)  # #87f4ef
PADDLE_CENTER_Y = 273.5
PADDLE_HALF_WIDTH = 32
PADDLE_TOP = 268
PADDLE_BOTTOM = 279
MAX_STEPS = 18
MAX_SESSION_MS = 30_000
MAX_FRAME_AGE_MS = 500
MIN_STEP_INTERVAL_MS = 250
MAX_GENERATION = 2_147_483_647
MAX_REVISION = 2_147_483_647
MAX_TIME_MS = 2**63 - 1

TRAINING_STARTS = (
    40, 440, 72, 408, 104, 376, 136, 344, 168, 312, 200, 280, 232, 248, 240,
    36, 436, 68, 404, 100, 372, 132, 340, 164, 308, 196, 276, 228, 244, 235,
    44, 444, 76, 412, 108, 380, 140, 348, 172, 316, 204, 284, 236, 252, 245,
)
DRY_STARTS = (
    48, 432, 88, 392, 123, 357, 156, 324, 176, 304,
    207, 273, 217, 263, 101, 379, 143, 337, 190, 290,
)
EVALUATION_STARTS = (
    55, 425, 84, 396, 115, 365, 152, 328, 181, 299,
    213, 267, 223, 257, 95, 385, 146, 334, 193, 287,
)

_SUPPORT_REASONS = frozenset({
    "supported", "no_strategy", "untrained", "insufficient_support",
    "conflicting_actions",
})
_STOP_REASONS = frozenset({
    "stop", "escape", "focus", "page", "unavailable", "capture",
    "capacity", "invalid", "close", "timeout",
})
_TEACH_OUTCOME_STOP_REASONS = _STOP_REASONS - {"timeout"}
_OBSERVATION_SEAL = object()
_STATE_SEAL = object()
_MATCH_LOOKUP = tuple(255 if value == 0 else 0 for value in range(256))


class PracticeError(ValueError):
    """Raised when a frame, action, timestamp, or state transition is invalid."""


def _integer(value, name, *, low=0, high=MAX_TIME_MS):
    if type(value) is not int or value < low or value > high:
        raise PracticeError(f"{name} must be a bounded integer")
    return value


def _finite_action(value):
    if type(value) not in (int, float):
        raise PracticeError("Action must be an int or float, never bool")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise PracticeError("Action is outside the supported range") from exc
    if not isfinite(numeric) or not -1.0 <= numeric <= 1.0:
        raise PracticeError("Action must be finite and between -1 and 1")
    return value


def _observation_signature(frame_id, generation, captured_at_ms, dx, dy):
    return (_OBSERVATION_SEAL, frame_id, generation, captured_at_ms, dx, dy)


def _state_signature(state):
    return (
        _STATE_SEAL,
        state.generation, state.mode, state.started_at_ms, state.round_id,
        state.base_revision, state.source, state.next_frame_id, state.steps,
        state.pending, state.result, state.outcome, state.last_now_ms,
        state.last_captured_at_ms, state.last_observation,
        state.last_proposal_at_ms, state.pending_captured_at_ms,
        state.pending_dx, state.pending_dy, state.pending_issued_at_ms,
        state.teach_origin_ms, state.teach_rows, state.teach_sources,
    )


def _replace_state(state, **changes):
    candidate = replace(state, _seal=None, **changes)
    return replace(candidate, _seal=_state_signature(candidate))


@dataclass(frozen=True, slots=True)
class AuthorizedObservation:
    """Coordinates extracted from one exact, visible practice frame."""

    frame_id: int
    generation: int
    captured_at_ms: int
    dx: int
    dy: float
    _seal: object = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class StepProposal:
    """One action proposal for a single visible frame."""

    frame_id: int
    sequence: int
    action: int | float


@dataclass(frozen=True, slots=True)
class PracticeRoundResult:
    success: bool
    reason: str
    steps: int
    elapsed_ms: int
    distance: int | None
    suggestion: int | float | None
    suggestion_reason: str | None = None


@dataclass(frozen=True, slots=True)
class PracticeSessionState:
    generation: int
    mode: str
    started_at_ms: int
    round_id: int
    base_revision: int
    source: str
    next_frame_id: int = 0
    steps: int = 0
    pending: StepProposal | None = None
    result: PracticeRoundResult | None = None
    outcome: TeachRoundOutcome | None = None
    last_now_ms: int = 0
    last_captured_at_ms: int | None = None
    last_observation: AuthorizedObservation | None = None
    last_proposal_at_ms: int | None = None
    pending_captured_at_ms: int | None = None
    pending_dx: int | None = None
    pending_dy: float | None = None
    pending_issued_at_ms: int | None = None
    teach_origin_ms: int | None = None
    teach_rows: tuple[tuple[float, int, float, int | float], ...] = ()
    teach_sources: tuple[str, ...] = ()
    _seal: object = field(default=None, repr=False, compare=False)


def begin_session(*, generation, mode, started_at_ms, round_id, base_revision,
                  source="manual_keyboard") -> PracticeSessionState:
    """Create a stopped-by-default logical session with no image or input handle."""
    generation = _integer(generation, "generation", high=MAX_GENERATION)
    started_at_ms = _integer(started_at_ms, "started_at_ms")
    round_id = _integer(round_id, "round_id", low=1, high=MAX_REVISION)
    base_revision = _integer(base_revision, "base_revision", high=MAX_REVISION)
    if type(mode) is not str or mode not in {"teach", "preview", "imitate"}:
        raise PracticeError("mode must be teach, preview, or imitate")
    if type(source) is not str or source not in MANUAL_SOURCES:
        raise PracticeError("source must identify a supported manual input category")
    state = PracticeSessionState(
        generation=generation,
        mode=mode,
        started_at_ms=started_at_ms,
        round_id=round_id,
        base_revision=base_revision,
        source=source,
        last_now_ms=started_at_ms,
    )
    return replace(state, _seal=_state_signature(state))


def _exact_color_mask(channels, color, size):
    from PIL import Image, ImageChops

    masks = []
    for channel, value in zip(channels, color):
        target = Image.new("L", size, value)
        difference = ImageChops.difference(channel, target)
        masks.append(difference.point(_MATCH_LOOKUP))
    return ImageChops.darker(ImageChops.darker(masks[0], masks[1]), masks[2])


def _expected_ellipse_mask(center_x, center_y):
    from PIL import Image, ImageDraw

    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    ImageDraw.Draw(mask).ellipse(
        (center_x - 9, center_y - 9, center_x + 9, center_y + 9), fill=255,
    )
    return mask


def _expected_paddle_mask(left, right):
    from PIL import Image, ImageDraw

    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    ImageDraw.Draw(mask).rectangle(
        (left, PADDLE_TOP, right - 1, PADDLE_BOTTOM), fill=255,
    )
    return mask


def observe_frame(image, *, generation, frame_id,
                  captured_at_ms) -> AuthorizedObservation:
    """Parse the visible ball and paddle markers without retaining image pixels."""
    generation = _integer(generation, "generation", high=MAX_GENERATION)
    frame_id = _integer(frame_id, "frame_id", high=MAX_STEPS)
    captured_at_ms = _integer(captured_at_ms, "captured_at_ms")
    try:
        from PIL import Image
    except ImportError as exc:
        raise PracticeError("Pillow is required to inspect a practice frame") from exc
    if not isinstance(image, Image.Image) or image.size != (WIDTH, HEIGHT):
        raise PracticeError("Practice frame must be a 480 by 300 PIL image")
    if image.mode not in {"RGB", "RGBA"}:
        raise PracticeError("Practice frame must use RGB or RGBA pixels")
    if image.mode == "RGBA":
        if image.getchannel("A").getextrema() != (255, 255):
            raise PracticeError("RGBA practice frames must be fully opaque")
        rgb = image.convert("RGB")
    else:
        rgb = image
    channels = rgb.split()
    ball_mask = _exact_color_mask(channels, BALL_COLOR, rgb.size)
    paddle_mask = _exact_color_mask(channels, PADDLE_COLOR, rgb.size)
    ball_bbox = ball_mask.getbbox()
    paddle_bbox = paddle_mask.getbbox()
    if ball_bbox is None or paddle_bbox is None:
        raise PracticeError("Practice frame is missing a required visible marker")

    ball_left, ball_top, ball_right, ball_bottom = ball_bbox
    if (ball_right - ball_left != 19 or ball_bottom - ball_top != 19):
        raise PracticeError("Ball marker geometry is ambiguous")
    ball_x = ball_left + 9
    ball_y = ball_top + 9
    expected_y = 132 if frame_id == MAX_STEPS else 18 + 14 * frame_id
    if ball_y != expected_y or not 9 <= ball_x <= WIDTH - 10:
        raise PracticeError("Ball marker does not match this visible frame")
    from PIL import ImageChops
    if ImageChops.difference(
            ball_mask, _expected_ellipse_mask(ball_x, ball_y),
    ).getbbox() is not None:
        raise PracticeError("Ball marker shape is ambiguous")

    paddle_left, paddle_top, paddle_right, paddle_bottom = paddle_bbox
    paddle_x = paddle_left + PADDLE_HALF_WIDTH
    if (paddle_top != PADDLE_TOP or paddle_bottom != PADDLE_BOTTOM + 1
            or not 32 <= paddle_x <= 448
            or paddle_left != paddle_x - PADDLE_HALF_WIDTH
            or paddle_right != min(paddle_x + PADDLE_HALF_WIDTH, WIDTH - 1) + 1):
        raise PracticeError("Paddle marker geometry is ambiguous")
    if ImageChops.difference(
            paddle_mask, _expected_paddle_mask(paddle_left, paddle_right),
    ).getbbox() is not None:
        raise PracticeError("Paddle marker shape is ambiguous")

    dx = ball_x - paddle_x
    dy = PADDLE_CENTER_Y - ball_y
    return AuthorizedObservation(
        frame_id=frame_id,
        generation=generation,
        captured_at_ms=captured_at_ms,
        dx=dx,
        dy=dy,
        _seal=_observation_signature(frame_id, generation, captured_at_ms, dx, dy),
    )


def _require_state(state):
    if (type(state) is not PracticeSessionState
            or type(state._seal) is not tuple
            or state._seal != _state_signature(state)):
        raise PracticeError("Expected a state returned by the practice session API")
    return state


def _require_observation(observation):
    if (type(observation) is not AuthorizedObservation
            or type(observation._seal) is not tuple
            or observation._seal != _observation_signature(
                observation.frame_id, observation.generation,
                observation.captured_at_ms, observation.dx, observation.dy,
            )):
        raise PracticeError("Expected a visible observation returned by observe_frame")
    _integer(observation.frame_id, "frame_id", high=MAX_STEPS)
    _integer(observation.generation, "generation", high=MAX_GENERATION)
    _integer(observation.captured_at_ms, "captured_at_ms")
    if type(observation.dx) is not int:
        raise PracticeError("Observation dx must be an integer pixel offset")
    if not -439 <= observation.dx <= 438:
        raise PracticeError("Observation dx is outside the visible canvas bounds")
    if type(observation.dy) not in (int, float) or not isfinite(observation.dy):
        raise PracticeError("Observation dy must be finite")
    expected_y = 132 if observation.frame_id == MAX_STEPS else 18 + 14 * observation.frame_id
    if observation.dy != PADDLE_CENTER_Y - expected_y:
        raise PracticeError("Observation dy does not match its visible frame")
    return observation


def _check_now(state, now_ms):
    now_ms = _integer(now_ms, "now_ms")
    if now_ms < state.last_now_ms:
        raise PracticeError("Timestamps must be monotonic")
    return now_ms


def _expired(state, now_ms):
    return now_ms - state.started_at_ms > MAX_SESSION_MS


def _support_action(policy, observation):
    if policy is None:
        return None, "no_strategy"
    reason_predictor = getattr(policy, "predict_supported_with_reason", None)
    if callable(reason_predictor):
        response = reason_predictor(observation.dx, observation.dy)
        if type(response) is not tuple or len(response) != 2:
            raise PracticeError("Policy returned an invalid support response")
        prediction, reason = response
        if type(reason) is not str or reason not in _SUPPORT_REASONS:
            raise PracticeError("Policy returned an unknown support reason")
        if reason != "supported" or prediction is None:
            return None, reason if reason != "supported" else "untrained"
    else:
        predictor = getattr(policy, "predict_supported", None)
        if not callable(predictor):
            return None, "untrained"
        prediction = predictor(observation.dx, observation.dy)
        if prediction is None:
            return None, "insufficient_support"
    try:
        prediction = _finite_action(prediction)
    except PracticeError as exc:
        raise PracticeError("Policy returned an invalid supported action") from exc
    return prediction, "supported"


def _result(state, *, success, reason, now_ms, distance=None,
            suggestion=None, suggestion_reason=None):
    return PracticeRoundResult(
        success=bool(success),
        reason=reason,
        steps=state.steps,
        elapsed_ms=now_ms - state.started_at_ms,
        distance=distance,
        suggestion=suggestion,
        suggestion_reason=suggestion_reason,
    )


def _outcome_for(state, result):
    if state.mode != "teach":
        return None
    complete = result.success and result.reason == "complete" and state.steps == MAX_STEPS
    if complete and len(state.teach_rows) != MAX_STEPS:
        raise PracticeError("A successful Teach outcome requires 18 acknowledged labels")
    if complete:
        outcome_reason = "complete"
    elif result.reason in _TEACH_OUTCOME_STOP_REASONS:
        outcome_reason = result.reason
    else:
        outcome_reason = "stop"
    return TeachRoundOutcome(
        round_id=state.round_id,
        base_revision=state.base_revision,
        rows=state.teach_rows,
        sample_sources=state.teach_sources,
        completed=complete,
        reason=outcome_reason,
        quality=(),
    )


def _finish(state, *, success, reason, now_ms, distance=None,
            suggestion=None, suggestion_reason=None):
    result = _result(
        state, success=success, reason=reason, now_ms=now_ms,
        distance=distance, suggestion=suggestion,
        suggestion_reason=suggestion_reason,
    )
    outcome = _outcome_for(state, result)
    return _replace_state(
        state,
        pending=None,
        result=result,
        outcome=outcome,
        last_now_ms=now_ms,
        last_observation=None,
        pending_captured_at_ms=None,
        pending_dx=None,
        pending_dy=None,
        pending_issued_at_ms=None,
    )


def _check_observation_for_state(state, observation, now_ms):
    observation = _require_observation(observation)
    if observation.generation != state.generation:
        raise PracticeError("Observation belongs to a stale source generation")
    if observation.frame_id != state.next_frame_id:
        raise PracticeError("Observation is duplicate or out of order")
    if observation.captured_at_ms < state.started_at_ms:
        raise PracticeError("Observation predates this session")
    if observation.captured_at_ms > now_ms:
        raise PracticeError("Observation capture time is in the future")
    if now_ms - observation.captured_at_ms > MAX_FRAME_AGE_MS:
        raise PracticeError("Observation is older than 500 milliseconds")
    if state.last_observation is not None:
        if observation.frame_id == state.last_observation.frame_id:
            raise PracticeError("An observed frame cannot be read twice")
    if state.last_captured_at_ms is not None:
        interval = observation.captured_at_ms - state.last_captured_at_ms
        if interval < MIN_STEP_INTERVAL_MS:
            raise PracticeError("Practice observations are limited to four per second")
    return observation


def _check_step_interval(state, now_ms):
    if (state.last_proposal_at_ms is not None
            and now_ms - state.last_proposal_at_ms < MIN_STEP_INTERVAL_MS):
        raise PracticeError("Practice actions are limited to four per second")


def observe_authorized_frame(state, observation, policy=None, *, now_ms):
    """Accept one fresh visible frame and, in Imitate, propose one supported action."""
    state = _require_state(state)
    now_ms = _check_now(state, now_ms)
    if state.result is not None:
        raise PracticeError("Practice session is already terminal")
    if state.pending is not None:
        raise PracticeError("A step is awaiting acknowledgement")
    observation = _check_observation_for_state(state, observation, now_ms)
    updated = _replace_state(
        state,
        last_now_ms=now_ms,
        last_captured_at_ms=observation.captured_at_ms,
        last_observation=observation,
    )
    if _expired(updated, now_ms):
        return _finish(updated, success=False, reason="timeout", now_ms=now_ms)

    if state.mode == "preview":
        if observation.frame_id != 0:
            raise PracticeError("Preview mode accepts only its first frame")
        suggestion, support_reason = _support_action(policy, observation)
        return _finish(
            updated, success=False, reason="preview", now_ms=now_ms,
            suggestion=suggestion, suggestion_reason=support_reason,
        )

    if observation.frame_id == MAX_STEPS:
        if state.steps != MAX_STEPS:
            raise PracticeError("Landing review requires 18 acknowledged steps")
        distance = abs(observation.dx)
        success = distance <= 32
        return _finish(
            updated,
            success=success,
            reason="complete" if success else "miss",
            now_ms=now_ms,
            distance=distance,
        )

    if state.mode == "teach":
        return updated

    _check_step_interval(updated, now_ms)
    action, support_reason = _support_action(policy, observation)
    if action is None:
        return _finish(
            updated, success=False, reason=support_reason, now_ms=now_ms,
        )
    proposal = StepProposal(
        frame_id=observation.frame_id,
        sequence=observation.frame_id + 1,
        action=action,
    )
    return _replace_state(
        updated,
        pending=proposal,
        last_proposal_at_ms=now_ms,
        pending_captured_at_ms=observation.captured_at_ms,
        pending_dx=observation.dx,
        pending_dy=observation.dy,
        pending_issued_at_ms=now_ms,
    )


def prepare_manual_step(state, action, *, now_ms):
    """Create one manually labelled Teach proposal from the latest fresh frame."""
    state = _require_state(state)
    now_ms = _check_now(state, now_ms)
    if state.result is not None or state.mode != "teach":
        raise PracticeError("Manual actions are available only in an active Teach session")
    if state.pending is not None:
        raise PracticeError("A step is awaiting acknowledgement")
    observation = state.last_observation
    if observation is None or observation.frame_id != state.next_frame_id:
        raise PracticeError("A fresh visible frame is required before a manual step")
    if now_ms - observation.captured_at_ms > MAX_FRAME_AGE_MS:
        raise PracticeError("Observation is older than 500 milliseconds")
    if _expired(state, now_ms):
        return _finish(state, success=False, reason="timeout", now_ms=now_ms)
    _check_step_interval(state, now_ms)
    action = _finite_action(action)
    proposal = StepProposal(
        frame_id=observation.frame_id,
        sequence=observation.frame_id + 1,
        action=action,
    )
    return _replace_state(
        state,
        last_now_ms=now_ms,
        pending=proposal,
        last_proposal_at_ms=now_ms,
        pending_captured_at_ms=observation.captured_at_ms,
        pending_dx=observation.dx,
        pending_dy=observation.dy,
        pending_issued_at_ms=now_ms,
    )


def accept_ack(state, sequence, *, now_ms):
    """Accept the exact acknowledgement for the one outstanding proposal."""
    state = _require_state(state)
    now_ms = _check_now(state, now_ms)
    if state.result is not None:
        raise PracticeError("Practice session is already terminal")
    pending = state.pending
    if pending is None:
        raise PracticeError("No step is awaiting acknowledgement")
    sequence = _integer(sequence, "sequence", low=1, high=MAX_STEPS)
    if sequence != pending.sequence:
        raise PracticeError("Acknowledgement sequence is stale or out of order")
    if _expired(state, now_ms):
        return _finish(state, success=False, reason="timeout", now_ms=now_ms)
    if (state.pending_issued_at_ms is None
            or now_ms - state.pending_issued_at_ms > MAX_FRAME_AGE_MS):
        raise PracticeError("Acknowledgement arrived after its proposal expired")

    rows = state.teach_rows
    sources = state.teach_sources
    teach_origin_ms = state.teach_origin_ms
    if state.mode == "teach":
        if (state.pending_dx is None or state.pending_dy is None
                or state.pending_issued_at_ms is None):
            raise PracticeError("Teach proposal lost its visible label context")
        if teach_origin_ms is None:
            teach_origin_ms = state.pending_issued_at_ms
        timestamp = (state.pending_issued_at_ms - teach_origin_ms) / 1000.0
        if rows and timestamp <= rows[-1][0]:
            raise PracticeError("Teach sample timestamps must increase")
        rows = rows + ((timestamp, state.pending_dx, state.pending_dy, pending.action),)
        sources = sources + (state.source,)

    steps = state.steps + 1
    if steps > MAX_STEPS or steps != pending.sequence:
        raise PracticeError("Acknowledgement exceeds the frozen step limit")
    return _replace_state(
        state,
        next_frame_id=steps,
        steps=steps,
        pending=None,
        last_now_ms=now_ms,
        last_observation=None,
        pending_captured_at_ms=None,
        pending_dx=None,
        pending_dy=None,
        pending_issued_at_ms=None,
        teach_origin_ms=teach_origin_ms,
        teach_rows=rows,
        teach_sources=sources,
    )


def stop_session(state, reason, *, now_ms):
    """Stop a session without training an incomplete Teach outcome."""
    state = _require_state(state)
    now_ms = _check_now(state, now_ms)
    if state.result is not None:
        raise PracticeError("Practice session is already terminal")
    if type(reason) is not str or reason not in _STOP_REASONS:
        raise PracticeError("Unsupported practice stop reason")
    if _expired(state, now_ms):
        reason = "timeout"
    return _finish(state, success=False, reason=reason, now_ms=now_ms)


__all__ = [
    "AuthorizedObservation",
    "DRY_STARTS",
    "EVALUATION_STARTS",
    "MAX_FRAME_AGE_MS",
    "MAX_SESSION_MS",
    "MAX_STEPS",
    "MIN_STEP_INTERVAL_MS",
    "PracticeError",
    "PracticeRoundResult",
    "PracticeSessionState",
    "StepProposal",
    "TRAINING_STARTS",
    "accept_ack",
    "begin_session",
    "observe_authorized_frame",
    "observe_frame",
    "prepare_manual_step",
    "stop_session",
]
