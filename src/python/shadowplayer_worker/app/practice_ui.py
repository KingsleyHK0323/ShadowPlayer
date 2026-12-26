"""UI and bounded coordination for the first-party offline practice window.

OpenAI-Codex
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from queue import Empty, Full, Queue
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
import math
import secrets

from shadowplayer_worker.app import display_language
from shadowplayer_worker.app.display_choices import bind_display_choices
from shadowplayer_worker.practice.practice_host import _DispatchPermit


_PRACTICE_WORK_SLOT = BoundedSemaphore(1)
_ALLOWED_GROUPS = {
    "teach": ("training",),
    "preview": ("dry",),
    "imitate": ("dry", "evaluation"),
}
_ALLOWED_SOURCES = {
    "manual_keyboard", "manual_pointer", "manual_game_controller",
}
_MAX_IN_FLIGHT_MS = 450
_CAPTURE_INTERVAL_MS = 250
_MAX_SESSION_MS = 30_000
_KEYBOARD_POLICY_NAME = "Keyboard decision tree (experimental)"
_PRACTICE_POLICY_LABELS = (
    "PlayStyle", _KEYBOARD_POLICY_NAME, "Temporal", "Fixed dx rule",
)
_PRACTICE_AUTHORIZATION_TEMPLATE = (
    "Mode: {0}\nStart group: {1} · start number: {2}\n"
    "Input source: {3}\n"
    "Target: ShadowPlayer Practice child process, PID {4}, client {5}\n"
    "{6}\n"
    "Maximum session: 30 seconds · step timeout: 500 ms · capture rate: at most 4 images per second.\n"
    "The first image waits until at least 250 ms after target readiness. Every action uses one fresh image.\n"
    "This separate child process is not an in-process game. Stop, Escape, focus loss, page change, timeout, or target change revokes the round. No screenshot is saved.{7}\n\n"
    "Authorize the first image and this one round?"
)


def _clock_milliseconds(clock):
    value = _clock_seconds(clock)
    try:
        milliseconds = value * 1000
        if not math.isfinite(milliseconds):
            raise ValueError
    except (OverflowError, TypeError, ValueError):
        raise ValueError("The monotonic clock is unavailable")
    return int(milliseconds)


def _clock_seconds(clock):
    value = clock()
    if type(value) not in (int, float):
        raise ValueError("The monotonic clock is unavailable")
    try:
        value = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError("The monotonic clock is unavailable") from error
    if not math.isfinite(value) or value < 0:
        raise ValueError("The monotonic clock is unavailable")
    return value


def _close_image(image):
    close = getattr(image, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _keyboard_number(value, minimum, maximum):
    """Return a bounded normalized number, rejecting bools and overflow."""
    if type(value) not in (int, float):
        return None
    try:
        normalized = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    if not math.isfinite(normalized) or not minimum <= normalized <= maximum:
        return None
    return normalized


def _keyboard_row(row):
    if type(row) not in (tuple, list) or len(row) != 4:
        return None
    timestamp = _keyboard_number(row[0], 0, 3600)
    dx = _keyboard_number(row[1], -480, 480)
    dy = _keyboard_number(row[2], 0, 300)
    action = row[3]
    if (timestamp is None or dx is None or dy is None
            or type(action) is not int or action not in (-1, 0, 1)):
        return None
    return (timestamp, dx, dy, action)


def _valid_review_identifier(value):
    return (
        type(value) is str and 0 < len(value) <= 256
        and all(ord(character) >= 32 and ord(character) != 127 for character in value)
    )


def _keyboard_ledger_snapshot(records):
    """Validate bounded historical review metadata without treating it as current rows."""
    if len(records) > 64:
        return None
    snapshot = []
    for record in records:
        action = getattr(record, "action", None)
        accepted = getattr(record, "accepted", None)
        reason = getattr(record, "reason", None)
        confidence = _keyboard_number(getattr(record, "confidence", None), 0, 1)
        suggestion_reason = getattr(record, "suggestion_reason", None)
        provider_mode = getattr(record, "provider_mode", None)
        provider = getattr(record, "provider", None)
        model_name = getattr(record, "model", None)
        training_label_added = getattr(record, "training_label_added", None)
        if (
            type(action) is not str or not 0 < len(action) <= 64
            or type(accepted) is not bool
            or type(reason) is not str or len(reason) > 500
            or confidence is None
            or type(suggestion_reason) is not str or len(suggestion_reason) > 1000
            or type(provider_mode) is not str or provider_mode not in ("local", "cloud")
            or type(provider) is not str or not 0 < len(provider) <= 64
            or type(model_name) is not str or not 0 < len(model_name) <= 128
            or type(training_label_added) is not bool
            or (training_label_added and not accepted)
        ):
            return None
        snapshot.append((
            action, accepted, reason, confidence, suggestion_reason,
            provider_mode, provider, model_name, training_label_added,
        ))
    return tuple(snapshot)


def validate_keyboard_practice_data(
        model, examples, ledger_records, *, active_teach=False,
        pending_teach=False, ai_pending=False):
    """Validate a frozen, keyboard-only PlayStyle snapshot for the opt-in tree."""
    if active_teach is True or pending_teach is True:
        return False, "A Teach round or pending Teach review must be cleared first.", (), (), None
    if ai_pending is True:
        return False, "A pending AI result or review must be resolved first.", (), (), None
    try:
        if getattr(model, "ready", False) is not True:
            return False, "PlayStyle is not trained and frozen.", (), (), None
        recorded = tuple(model.recorded_samples())
        trained = tuple(model.trained_samples())
        examples = tuple(examples)
        ledger_records = tuple(ledger_records)
    except Exception:
        return False, "The model, reviewed rows, or review ledger could not be verified.", (), (), None
    if not 12 <= len(trained) <= 2048 or len(recorded) != len(trained):
        return False, "Recorded and frozen model rows do not match the supported 12–2,048 row range.", (), (), None
    if len(examples) != len(trained) or len(ledger_records) > 64:
        return False, "Reviewed row provenance or the bounded review ledger is out of sync.", (), (), None
    sources = []
    typed_rows = []
    example_rows = []
    example_ids = set()
    previous_recorded_time = None
    previous_trained_time = None
    for index, (row, example) in enumerate(zip(trained, examples)):
        recorded_row = recorded[index]
        try:
            source = getattr(example, "source_category", None)
            example_row = getattr(example, "row", None)
            example_id = getattr(example, "example_id", None)
        except Exception:
            return False, "Reviewed keyboard row provenance could not be read.", (), (), None
        if type(source) is not str or source != "manual_keyboard":
            return False, "Every frozen row must come from a manually recorded keyboard action.", (), (), None
        recorded_normalized = _keyboard_row(recorded_row)
        trained_normalized = _keyboard_row(row)
        example_normalized = _keyboard_row(example_row)
        if (recorded_normalized is None or trained_normalized is None
                or example_normalized is None):
            return False, f"Recorded, frozen, or reviewed row {index + 1} has invalid values or types.", (), (), None
        if (not _valid_review_identifier(example_id) or example_id in example_ids):
            return False, "Reviewed example identifiers must be valid and unique.", (), (), None
        example_ids.add(example_id)
        if (recorded_normalized != trained_normalized
                or trained_normalized != example_normalized):
            return False, f"Reviewed provenance differs from frozen row {index + 1}.", (), (), None
        if (previous_recorded_time is not None
                and recorded_normalized[0] < previous_recorded_time):
            return False, "Recorded keyboard row times must be nondecreasing.", (), (), None
        if (previous_trained_time is not None
                and trained_normalized[0] < previous_trained_time):
            return False, "Frozen keyboard row times must be nondecreasing.", (), (), None
        previous_recorded_time = recorded_normalized[0]
        previous_trained_time = trained_normalized[0]
        sources.append(source)
        typed_rows.append(tuple(row))
        example_rows.append(tuple(example_row))
    try:
        ledger_snapshot = _keyboard_ledger_snapshot(ledger_records)
    except Exception:
        ledger_snapshot = None
    if ledger_snapshot is None:
        return False, "A review ledger entry could not be verified.", (), (), None
    binding_payload = {
        "schema": "shadowplayer-practice-keyboard-source/1",
        "rows": [[(type(value).__name__, value) for value in row] for row in typed_rows],
        "examples": [
            {
                "id": getattr(example, "example_id", None),
                "row": [
                    (type(value).__name__, value)
                    for value in example_rows[index]
                ],
            }
            for index, example in enumerate(examples)
        ],
        "sources": sources,
        "ledger": ledger_snapshot,
    }
    try:
        import json
        encoded = json.dumps(
            binding_payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        ).encode("ascii")
    except (TypeError, ValueError, OverflowError):
        return False, "The keyboard-only source snapshot could not be fingerprinted safely.", (), (), None
    return True, "Ready for explicit per-round selection.", tuple(typed_rows), tuple(sources), sha256(encoded).hexdigest()


def _action_text(action):
    if action is None:
        return "no action"
    if type(action) is int:
        label = {-1: "left", 0: "neutral", 1: "right"}.get(action)
        return f"{label} ({action})" if label is not None else f"{action}"
    if type(action) is float and math.isfinite(action):
        label = "neutral" if action == 0 else "left" if action < 0 else "right"
        return f"{label} ({action:+.3f}, continuous)"
    return "unavailable"


def _display_action_text(action, language_code):
    if action is None:
        return display_language.text("no action", language_code)
    if type(action) is int:
        label = {-1: "left", 0: "neutral", 1: "right"}.get(action)
        if label is None:
            return f"{action}"
        return f"{display_language.text(label, language_code)} ({action})"
    if type(action) is float and math.isfinite(action):
        label = "neutral" if action == 0 else "left" if action < 0 else "right"
        return (
            f"{display_language.text(label, language_code)} ({action:+.3f}, "
            f"{display_language.text('continuous', language_code)})"
        )
    return display_language.text("Unavailable", language_code)


def _support_reason_text(reason):
    return {
        "no_strategy": "No model strategy was prepared for this round.",
        "untrained": "The selected model is not trained.",
        "insufficient_support": "There are too few similar demonstrations for this position.",
        "conflicting_actions": "Nearby demonstrations conflict, so no action was sent.",
        "supported": "A supported suggestion is available.",
    }.get(reason, "The reason could not be verified.")


def _stop_reason_text(reason):
    return {
        "timeout": "The 30-second round or 500-millisecond image limit expired.",
        "focus": "The Practice Canvas lost focus.",
        "unavailable": "The authorized Practice target or clock is unavailable.",
        "invalid": "The model, source identity, or one-round authorization changed.",
        "capture": "The current Practice image could not be verified or displayed.",
        "capacity": "A previous bounded operation did not finish; no retry was queued.",
        "escape": "The user pressed Escape.",
        "page": "The app left Game Monitor.",
        "close": "The Practice window was closed.",
        "stop": "The user stopped the round.",
    }.get(reason, "The round stopped safely.")


def _dispatch_status_text(state):
    if state in {"pending", "expired", "revoked_before_admission"}:
        return "Stopped before dispatch. No action was sent or counted."
    if state in {"admitted", "revoked_after_admission"}:
        return (
            "The action may have been sent. No acknowledgement was accepted before this step stopped. "
            "Later replies are ignored. The step was not counted or retried."
        )
    if state in {
        "reply_received", "revoked_after_reply", "acknowledged",
        "revoked_after_acknowledgement",
    }:
        return (
            "A valid target reply arrived, but the step was not committed to this round. "
            "No next action was sent."
        )
    return None


def _input_source_text(source):
    return {
        "manual_keyboard": "Keyboard",
        "manual_pointer": "Practice Canvas pointer",
        "manual_game_controller": "Game controller",
    }.get(source, "Unavailable")


def format_preview_suggestion(result):
    suggestion = getattr(result, "suggestion", None)
    reason = getattr(result, "suggestion_reason", None)
    if suggestion is None:
        detail = _support_reason_text(reason)
    else:
        detail = f"Suggested manual action: {_action_text(suggestion)}."
    return f"Preview only · No action was sent. {detail}"


def format_practice_result(mode, result, *, group, index, policy_name,
                           policy_digest, policy_samples):
    """Format a result for people without exposing Python values or raw reason codes."""
    start = f"{group.title()} start {index + 1}"
    fingerprint = (
        f"Policy: {policy_name} · {policy_samples} frozen row(s).\n"
        f"Policy SHA-256: {policy_digest}"
        if type(policy_digest) is str and len(policy_digest) == 64
        else f"Strategy: {policy_name}.\nPolicy fingerprint: not applicable (no policy was used)."
    )
    common = (
        f"{start}\n{fingerprint}\n"
        f"Round {('caught' if result.success is True else 'not caught')} · "
        f"{result.steps} acknowledged action(s) · {result.elapsed_ms} ms"
    )
    if result.distance is not None:
        common += f" · landing distance {result.distance} px"
    if mode == "preview":
        suggestion = getattr(result, "suggestion", None)
        suggestion_reason = getattr(result, "suggestion_reason", None)
        if suggestion is None:
            advice = _support_reason_text(suggestion_reason)
        else:
            advice = f"Suggested manual action: {_action_text(suggestion)}."
        read_status = (
            "One authorized frame was read; this is not a success-rate measurement."
            if result.reason == "preview" else
            f"Preview did not complete: {_stop_reason_text(result.reason)} "
            "No completed frame read is being reported."
        )
        return (
            f"{start}\nPreview only · No action was sent.\n{fingerprint}\n"
            f"{advice}\n{read_status}"
        )
    if mode == "teach":
        if result.reason == "complete" and result.success is True:
            outcome = (
                "Teach round complete. Its manual labels are pending explicit review; "
                "they have not been trained."
            )
        elif result.reason == "miss":
            outcome = "Teach round reached landing review but missed; its labels are review-only."
        else:
            outcome = f"Teach round interrupted. {_stop_reason_text(result.reason)} Its labels are review-only."
        return f"{start}\n{outcome}\n{fingerprint}\n{result.steps} manual action(s) · {result.elapsed_ms} ms"
    if result.reason == "complete" and result.success is True:
        outcome = "Imitation result: caught in the visible landing review."
    elif result.reason == "miss":
        outcome = "Imitation result: missed the visible landing target."
    else:
        outcome = (
            f"Imitation stopped: {_support_reason_text(result.reason) if result.reason in {'no_strategy', 'untrained', 'insufficient_support', 'conflicting_actions'} else _stop_reason_text(result.reason)} "
            "No fallback strategy was used. Review or add suitable demonstrations before a new round."
        )
    return f"{outcome}\n{common}\nA synthetic local result is not real-game acceptance."


class PracticeRun:
    """Coordinate one explicitly authorized round without blocking Tk."""

    def __init__(self, session_api, *, host_launcher, identify_target,
                 validate_target, capture_frame, scope_is_current,
                 on_ready, on_frame, on_status, on_complete,
                 clock=monotonic, token_factory=secrets.token_hex,
                 worker_slot=None):
        self._session_api = session_api
        self._host_launcher = host_launcher
        self._identify_target = identify_target
        self._validate_target = validate_target
        self._capture_frame = capture_frame
        self._scope_is_current = scope_is_current
        self._on_ready = on_ready
        self._on_frame = on_frame
        self._on_status = on_status
        self._on_complete = on_complete
        self._clock = clock
        self._token_factory = token_factory
        self._worker_slot = worker_slot or _PRACTICE_WORK_SLOT
        self._lock = Lock()
        self._revoked = Event()
        self._authorized = Event()
        self._host = None
        self._target = None
        self._state = None
        self._policy = None
        self._mode = None
        self._group = None
        self._index = None
        self._source = None
        self._generation = None
        self._round_id = None
        self._base_revision = None
        self._phase = "idle"
        self._task = None
        self._task_serial = 0
        self._task_started_ms = None
        self._capture_due = 0.0
        self._target_ready_at = None
        self._frame_displayed = False
        self._awaiting_frame = False
        self._completion_delivered = False
        self._thread = None
        self._stop_reason = None
        self._last_poll_clock_value = None
        self._dispatch_permit = None

    @property
    def phase(self):
        with self._lock:
            return self._phase

    @property
    def state(self):
        with self._lock:
            return self._state

    @property
    def host(self):
        with self._lock:
            return self._host

    @property
    def target(self):
        with self._lock:
            return self._target

    @property
    def generation(self):
        return self._generation

    @property
    def mode(self):
        return self._mode

    @property
    def authorized(self):
        return self._authorized.is_set() and not self._revoked.is_set()

    @property
    def is_active(self):
        with self._lock:
            return self._phase in ("launching", "ready", "authorized")

    @property
    def has_pending_operation(self):
        with self._lock:
            return self._task is not None

    @property
    def needs_frame(self):
        with self._lock:
            return (
                self._phase == "authorized" and self._authorized.is_set()
                and self._awaiting_frame and self._task is None
                and self._state is not None
            )

    def launch(self, *, mode, group, index, source, generation, round_id,
               base_revision, policy=None):
        if (type(mode) is not str or mode not in _ALLOWED_GROUPS
                or type(group) is not str or group not in _ALLOWED_GROUPS[mode]
                or type(index) is not int or index < 0
                or (group == "training" and index >= 45)
                or (group in ("dry", "evaluation") and index >= 20)
                or type(generation) is not int or generation <= 0
                or type(round_id) is not int or round_id <= 0
                or type(base_revision) is not int or base_revision < 0
                or type(source) is not str or source not in _ALLOWED_SOURCES):
            return False
        try:
            ready = getattr(policy, "ready", False) is True
        except Exception:
            ready = False
        if mode == "imitate" and (group == "evaluation" or group == "dry") and not ready:
            return False
        try:
            policy_snapshot = deepcopy(policy) if ready or (mode == "preview" and policy is not None) else None
        except Exception:
            return False
        if mode == "preview" and group != "dry":
            return False
        if mode == "teach" and group != "training":
            return False
        try:
            session_id = self._token_factory(16)
        except Exception:
            return False
        if (type(session_id) is not str or len(session_id) != 32
                or any(ch not in "0123456789abcdef" for ch in session_id)):
            return False
        with self._lock:
            if self._phase != "idle":
                return False
            self._mode, self._group, self._index = mode, group, index
            self._source = source
            self._generation, self._round_id = generation, round_id
            self._base_revision = base_revision
            self._policy = policy_snapshot
            self._phase = "launching"
            self._last_poll_clock_value = None
        self._notify_status(
            "Opening the fixed first-party practice window. No capture or action is authorized yet."
        )

        def work(emit):
            host = None
            try:
                host = self._host_launcher(session_id, group, index)
                if self._revoked.is_set():
                    self._stop_host(host)
                    emit("cancelled", None)
                    return
                if getattr(host, "is_alive", lambda: False)() is not True:
                    raise RuntimeError("Practice process is unavailable")
                target = self._identify_target(host)
                if not self._target_current(host, target):
                    raise RuntimeError("Practice target identity could not be verified")
                if not self._is_current_for(host, target):
                    self._stop_host(host)
                    emit("cancelled", None)
                    return
                with self._lock:
                    current = self._phase == "launching" and not self._revoked.is_set()
                    if current:
                        self._host, self._target = host, target
                        self._phase = "ready"
                        self._target_ready_at = self._clock()
                if not current:
                    self._stop_host(host)
                    emit("cancelled", None)
                    return
                emit("ready", target)
            except Exception:
                if host is not None:
                    self._stop_host(host)
                emit("error", "The first-party practice window could not be verified.")

        return self._start_task("launch", 5000, work)

    def authorize_first_frame(self):
        with self._lock:
            if self._phase != "ready" or self._host is None or self._target is None:
                return False
            host, target = self._host, self._target
        if not self._is_current_for(host, target):
            self.stop("invalid")
            return False
        try:
            now_seconds = _clock_seconds(self._clock)
            with self._lock:
                previous_poll_time = self._last_poll_clock_value
                target_ready_at = self._target_ready_at
            if ((previous_poll_time is not None and now_seconds < previous_poll_time)
                    or (target_ready_at is not None and now_seconds < target_ready_at)):
                self.stop("invalid")
                return False
            started_at_ms = int(now_seconds * 1000)
            state = self._session_api.begin_session(
                generation=self._generation,
                mode=self._mode,
                started_at_ms=started_at_ms,
                round_id=self._round_id,
                base_revision=self._base_revision,
                source=self._source,
            )
        except Exception:
            self.stop("invalid")
            return False
        with self._lock:
            if (self._phase != "ready" or self._revoked.is_set()
                    or (self._last_poll_clock_value is not None
                        and now_seconds < self._last_poll_clock_value)):
                became_stale = True
            else:
                became_stale = False
                self._last_poll_clock_value = now_seconds
            if became_stale:
                pass
            else:
                self._state = state
                self._authorized.set()
                self._phase = "authorized"
                self._awaiting_frame = True
                self._capture_due = self._target_ready_at + (_CAPTURE_INTERVAL_MS / 1000)
        if became_stale:
            self.stop("invalid")
            return False
        if not self._scope_ok(host, target):
            self.stop("invalid")
            return False
        self._notify_status(
            "This one round is authorized. Waiting until 250 ms after target readiness before its first image."
        )
        return True

    def request_frame(self):
        with self._lock:
            if (self._phase != "authorized" or self._task is not None
                    or not self._authorized.is_set() or not self._awaiting_frame
                    or self._frame_displayed or self._state is None
                    or getattr(self._state, "pending", None) is not None
                    or getattr(self._state, "result", None) is not None):
                return False
            now = self._clock()
            if (type(now) not in (int, float) or not math.isfinite(now)
                    or now < self._capture_due):
                return False
            state, host, target = self._state, self._host, self._target
            self._awaiting_frame = False
        if not self._scope_ok(host, target):
            self.stop("invalid")
            return False

        def work(emit):
            image = None
            try:
                if not self._scope_ok(host, target):
                    raise RuntimeError("Practice authorization changed")
                frame_id = getattr(state, "next_frame_id", None)
                if type(frame_id) is not int or not 0 <= frame_id <= 18:
                    raise RuntimeError("Practice frame sequence is invalid")
                image = self._capture_frame(target)
                if getattr(image, "size", None) != (480, 300):
                    raise RuntimeError("Practice frame dimensions changed")
                captured_at_ms = _clock_milliseconds(self._clock)
                if not self._scope_ok(host, target):
                    raise RuntimeError("Practice authorization changed during capture")
                observation = self._session_api.observe_frame(
                    image, generation=self._generation, frame_id=frame_id,
                    captured_at_ms=captured_at_ms,
                )
                candidate = self._session_api.observe_authorized_frame(
                    state, observation, self._policy,
                    now_ms=_clock_milliseconds(self._clock),
                )
                if not self._scope_ok(host, target):
                    raise RuntimeError("Practice authorization changed during observation")
                with self._lock:
                    if (self._phase != "authorized" or self._state is not state
                            or self._revoked.is_set()):
                        raise RuntimeError("Practice result became stale")
                    self._frame_displayed = False
                result = (image, observation, candidate, state)
                image = None
                emit("frame", result)
            except Exception:
                _close_image(image)
                emit("error", "The authorized practice frame was unavailable or ambiguous.")

        if not self._start_task("capture", _MAX_IN_FLIGHT_MS, work):
            self.stop("capacity")
            return False
        return True

    def submit_manual_action(self, action):
        if type(action) not in (int, float):
            return False
        try:
            numeric = float(action)
        except OverflowError:
            return False
        if not math.isfinite(numeric) or not -1 <= numeric <= 1:
            return False
        with self._lock:
            state = self._state
            if (self._phase != "authorized" or self._mode != "teach"
                    or not self._frame_displayed or self._task is not None
                    or state is None or getattr(state, "pending", None) is not None
                    or getattr(state, "result", None) is not None):
                return False
            host, target = self._host, self._target
            self._frame_displayed = False
        try:
            now_ms = _clock_milliseconds(self._clock)
            started_at = getattr(state, "started_at_ms", None)
            last_now = getattr(state, "last_now_ms", None)
            observation = getattr(state, "last_observation", None)
            captured_at = getattr(observation, "captured_at_ms", None)
            if (type(started_at) is not int or type(last_now) is not int
                    or now_ms < started_at or now_ms < last_now):
                self.stop("invalid")
                return False
            if now_ms - started_at > _MAX_SESSION_MS:
                self.stop("timeout")
                return False
            if type(captured_at) is not int or now_ms - captured_at > 500:
                self.stop("timeout")
                return False
        except Exception:
            self.stop("unavailable")
            return False
        if not self._scope_ok(host, target):
            self.stop("invalid")
            return False
        if not self._start_manual_step(state, host, target, action):
            self.stop("capacity")
            return False
        return True

    def _start_manual_step(self, state, host, target, action):
        permit = self._new_dispatch_permit(state, host, target)
        if permit is None:
            return False

        def work(emit):
            try:
                if not self._scope_ok(host, target):
                    raise RuntimeError("Practice authorization changed")
                candidate = self._session_api.prepare_manual_step(
                    state, action, now_ms=_clock_milliseconds(self._clock),
                )
                proposal = getattr(candidate, "pending", None)
                if proposal is None or not self._send_and_accept(
                        state, candidate, proposal, host, target, emit,
                        permit=permit):
                    raise RuntimeError("Practice action was not accepted")
            except Exception:
                emit("error", _dispatch_status_text(permit.state)
                     or "The practice action could not be completed safely.")

        started = self._start_task("step", _MAX_IN_FLIGHT_MS, work)
        if not started:
            self._release_dispatch_permit(permit)
        return started

    def _start_model_step(self, state, host, target, proposal):
        permit = self._new_dispatch_permit(state, host, target)
        if permit is None:
            return False

        def work(emit):
            try:
                if not self._scope_ok(host, target):
                    raise RuntimeError("Practice authorization changed")
                if not self._send_and_accept(
                        state, state, proposal, host, target, emit,
                        permit=permit):
                    raise RuntimeError("Practice action was not accepted")
            except Exception:
                emit("error", _dispatch_status_text(permit.state)
                     or "The practice action could not be completed safely.")

        started = self._start_task("step", _MAX_IN_FLIGHT_MS, work)
        if not started:
            self._release_dispatch_permit(permit)
        return started

    def _new_dispatch_permit(self, state, host, target):
        permit = _DispatchPermit()
        with self._lock:
            if (self._phase != "authorized" or self._revoked.is_set()
                    or not self._authorized.is_set() or self._state is not state
                    or self._host is not host or self._target is not target
                    or self._task is not None or self._dispatch_permit is not None):
                return None
            self._dispatch_permit = permit
        return permit

    def _release_dispatch_permit(self, permit):
        permit.revoke()
        with self._lock:
            if self._dispatch_permit is permit:
                self._dispatch_permit = None

    def _send_and_accept(self, previous, candidate, proposal, host, target,
                         emit, *, permit=None):
        if permit is None:
            with self._lock:
                permit = self._dispatch_permit
        if type(permit) is not _DispatchPermit:
            return False
        if not self._scope_ok(host, target):
            return False

        def authorize():
            with self._lock:
                current = (
                    self._phase == "authorized" and not self._revoked.is_set()
                    and self._authorized.is_set() and self._state is previous
                    and self._host is host and self._target is target
                    and self._dispatch_permit is permit
                )
                task_started_ms = self._task_started_ms
            if not current or not self._scope_ok(host, target):
                return False
            try:
                now_ms = _clock_milliseconds(self._clock)
                captured_at = getattr(candidate, "pending_captured_at_ms", None)
                started_at = getattr(candidate, "started_at_ms", None)
                last_now_ms = getattr(candidate, "last_now_ms", None)
                if (type(task_started_ms) is not int
                        or type(last_now_ms) is not int
                        or now_ms < last_now_ms or now_ms < task_started_ms):
                    return False
                capture_age = now_ms - captured_at if type(captured_at) is int else -1
                session_age = now_ms - started_at if type(started_at) is int else -1
                task_age = now_ms - task_started_ms
                if not (
                    type(captured_at) is int and type(started_at) is int
                    and 0 <= capture_age <= 500
                    and 0 <= session_age <= _MAX_SESSION_MS
                    and 0 <= task_age <= _MAX_IN_FLIGHT_MS
                    and getattr(candidate, "pending", None) is proposal
                    and proposal.frame_id == getattr(candidate, "next_frame_id", None)
                    and proposal.sequence == proposal.frame_id + 1
                ):
                    return False
                remaining_ms = min(
                    500 - capture_age,
                    _MAX_SESSION_MS - session_age,
                    _MAX_IN_FLIGHT_MS - task_age,
                )
                return permit.arm(remaining_ms) is True
            except Exception:
                return False

        authorize._practice_dispatch_permit = permit
        status = host.send_step(
            proposal.frame_id, proposal.sequence, proposal.action,
            authorize=authorize,
        )
        expected = "finished" if proposal.sequence == 18 else "running"
        if status != expected or not self._scope_ok(host, target):
            return False
        accepted = self._session_api.accept_ack(
            candidate, proposal.sequence, now_ms=_clock_milliseconds(self._clock),
        )
        if not self._scope_ok(host, target):
            return False
        with self._lock:
            if (self._phase != "authorized" or self._revoked.is_set()
                    or self._state is not previous or self._host is not host
                    or self._dispatch_permit is not permit
                    or permit.state != "acknowledged"):
                return False
            if not permit.accept():
                return False
            self._state = accepted
            self._dispatch_permit = None
            self._capture_due = self._clock() + (_CAPTURE_INTERVAL_MS / 1000)
            self._awaiting_frame = getattr(accepted, "result", None) is None
        emit("ack", accepted)
        return True

    def stop(self, reason="stop", *, deliver_outcome=True):
        if reason not in {"stop", "escape", "focus", "page", "close", "unavailable", "invalid", "capture", "capacity", "timeout"}:
            reason = "invalid"
        with self._lock:
            if self._phase in ("idle", "stopped", "complete"):
                return False
            self._revoked.set()
            self._authorized.clear()
            self._awaiting_frame = False
            self._stop_reason = reason
            host = self._host
            state = self._state
            permit = self._dispatch_permit
            dispatch_state = permit.revoke() if permit is not None else None
            self._dispatch_permit = None
            self._phase = "stopped"
            self._frame_displayed = False
            task = self._task
        if task is not None:
            self._drain_results(task[4])
        self._stop_host(host)
        stopped_state = state
        if state is not None and getattr(state, "result", None) is None:
            try:
                try:
                    stop_now_ms = _clock_milliseconds(self._clock)
                except Exception:
                    stop_now_ms = getattr(state, "last_now_ms", 0)
                if type(stop_now_ms) is not int or stop_now_ms < getattr(state, "last_now_ms", 0):
                    stop_now_ms = getattr(state, "last_now_ms", 0)
                stopped_state = self._session_api.stop_session(
                    state, reason, now_ms=stop_now_ms,
                )
            except Exception:
                stopped_state = state
        with self._lock:
            self._state = stopped_state
            if self._task is task and task is not None and task[5].is_set():
                self._task = None
                self._task_started_ms = None
            should_deliver = (
                deliver_outcome and not self._completion_delivered
                and stopped_state is not None
                and getattr(stopped_state, "result", None) is not None
            )
            if should_deliver:
                self._completion_delivered = True
        if should_deliver:
            self._deliver_complete(stopped_state)
            dispatch_status = _dispatch_status_text(dispatch_state)
            if dispatch_status is not None:
                self._notify_status(dispatch_status)
        else:
            self._notify_status(
                _dispatch_status_text(dispatch_state)
                or "Practice stopped and its one-round permission was revoked."
            )
        return True

    def poll(self):
        with self._lock:
            task = self._task
            phase = self._phase
            state = self._state
            host, target = self._host, self._target
            frame_displayed = self._frame_displayed
        if phase in ("ready", "authorized"):
            try:
                now_seconds = _clock_seconds(self._clock)
                now_ms = int(now_seconds * 1000)
            except Exception:
                self.stop("unavailable")
                return True
            with self._lock:
                previous_poll_time = self._last_poll_clock_value
                target_ready_at = self._target_ready_at
                clock_reversed = (
                    (previous_poll_time is not None and now_seconds < previous_poll_time)
                    or (target_ready_at is not None and now_seconds < target_ready_at)
                )
                if not clock_reversed and self._phase == phase:
                    self._last_poll_clock_value = now_seconds
            if clock_reversed:
                self.stop("invalid")
                return True
            if phase == "authorized":
                started_at = getattr(state, "started_at_ms", None)
                last_now = getattr(state, "last_now_ms", None)
                if (type(started_at) is not int or type(last_now) is not int
                        or now_ms < started_at or now_ms < last_now):
                    self.stop("invalid")
                    return True
                if now_ms - started_at > _MAX_SESSION_MS:
                    self.stop("timeout")
                    return True
                observation = getattr(state, "last_observation", None)
                captured_at = getattr(observation, "captured_at_ms", None)
                if (frame_displayed and type(captured_at) is int
                        and now_ms - captured_at > 500):
                    self.stop("timeout")
                    return True
            if not self._target_current(host, target):
                self.stop("unavailable")
                return True
            if not self._is_current_for(host, target):
                self.stop("invalid")
                return True
        if task is None:
            return False
        task_id, task_name, limit, started, results = task[:5]
        if phase in ("ready", "authorized"):
            elapsed = now_ms - started
        else:
            try:
                elapsed = _clock_milliseconds(self._clock) - started
            except ValueError:
                elapsed = limit + 1
        if elapsed > limit and self.is_active:
            self.stop("timeout")
        try:
            result_id, kind, payload = results.get_nowait()
        except Empty:
            return False
        with self._lock:
            if self._task is task and result_id == task_id:
                self._task = None
                self._task_started_ms = None
            active = self._phase not in ("stopped", "complete")
        if not active:
            if kind == "frame":
                _close_image(payload[0])
            return True
        if kind == "cancelled":
            return True
        if kind == "ready":
            if not self._is_current_for(self._host, payload):
                self.stop("invalid")
                return True
            try:
                ready = self._on_ready(payload) is not False
            except Exception:
                ready = False
            if not ready or not self._is_current_for(self._host, payload):
                self.stop("invalid")
                self._notify_status("Practice target details could not be shown. No frame was read.")
            return True
        if kind == "frame":
            image, observation, candidate, previous = payload
            if not self._scope_ok(self._host, self._target) or self._state is not previous:
                _close_image(image)
                self.stop("invalid")
                return True
            try:
                displayed = self._on_frame(image, observation, candidate) is True
            except Exception:
                displayed = False
            finally:
                _close_image(image)
            if (not displayed or self._state is not previous
                    or not self._frame_is_current(observation, started)
                    or not self._scope_ok(self._host, self._target)):
                self.stop("capture")
                self._notify_status("The authorized frame could not be displayed as current. The round was stopped.")
                return True
            result = getattr(candidate, "result", None)
            if result is not None:
                if result.success is True and (
                        self._mode == "preview" or getattr(candidate, "steps", None) != 18):
                    self.stop("invalid")
                else:
                    self._complete(
                        candidate, previous=previous, observation=observation,
                        task_started_ms=started,
                    )
                return True
            with self._lock:
                if (self._phase != "authorized" or self._state is not previous
                        or self._revoked.is_set()):
                    return True
                self._state = candidate
                self._frame_displayed = True
            state = candidate
            if self._mode == "imitate":
                proposal = getattr(state, "pending", None)
                if proposal is None:
                    self.stop("invalid")
                elif not self._start_model_step(state, self._host, self._target, proposal):
                    self.stop("unavailable")
            return True
        if kind == "ack":
            state = payload
            with self._lock:
                if self._phase != "authorized" or self._state is not state:
                    return True
                self._frame_displayed = False
            if not self._scope_ok(self._host, self._target):
                self.stop("focus")
            elif getattr(state, "result", None) is not None:
                self._complete(state)
            else:
                self._notify_status(
                    "The step was acknowledged. Waiting at least 250 ms for a new authorized image."
                )
            return True
        if kind == "error":
            self.stop("capture" if task_name == "capture" else "invalid")
            self._notify_status(payload)
            return True
        return True

    def _complete(self, state, *, previous=None, observation=None,
                  task_started_ms=None):
        result = getattr(state, "result", None)
        expected_state = state if previous is None else previous
        if result is None or self._state is not expected_state:
            return False
        if not self._scope_ok(self._host, self._target):
            self.stop("invalid")
            return False
        if observation is not None and not self._frame_is_current(
                observation, task_started_ms):
            self.stop("timeout")
            return False
        if result.success is True and (
                self._mode == "preview" or getattr(state, "steps", None) != 18):
            self.stop("invalid")
            return False
        with self._lock:
            if self._phase in ("stopped", "complete") or self._completion_delivered:
                return False
            if self._state is not expected_state or self._revoked.is_set():
                return False
            self._state = state
            self._phase = "complete"
            self._revoked.set()
            self._authorized.clear()
            self._awaiting_frame = False
            self._frame_displayed = False
            self._completion_delivered = True
            host = self._host
        try:
            self._deliver_complete(state)
        finally:
            self._stop_host(host)
        return True

    def _frame_is_current(self, observation, task_started_ms):
        try:
            now_ms = _clock_milliseconds(self._clock)
            captured_at = getattr(observation, "captured_at_ms", None)
            if (type(task_started_ms) is not int or type(captured_at) is not int
                    or not task_started_ms <= captured_at <= now_ms
                    or now_ms - captured_at > 500
                    or now_ms - task_started_ms > _MAX_IN_FLIGHT_MS):
                return False
            return True
        except Exception:
            return False

    def _deliver_complete(self, state):
        try:
            self._on_complete(state)
        except Exception:
            self._notify_status(
                "Practice ended, but its result could not be handed to review. No data was added automatically."
            )

    def _is_current_for(self, host, target):
        if self._revoked.is_set() or not self._target_current(host, target):
            return False
        try:
            return self._scope_is_current(self._generation, host, target) is True
        except Exception:
            return False

    def _scope_ok(self, host, target):
        if self._revoked.is_set() or not self._authorized.is_set():
            return False
        try:
            now_ms = _clock_milliseconds(self._clock)
            started = getattr(self._state, "started_at_ms", None)
            if (type(started) is not int
                    or not 0 <= now_ms - started <= _MAX_SESSION_MS):
                return False
        except Exception:
            return False
        return self._is_current_for(host, target)

    def _target_current(self, host, target):
        try:
            if (host is None or target is None
                    or getattr(host, "is_alive", lambda: False)() is not True
                    or self._validate_target(host, target) is not True):
                return False
            current = self._identify_target(host)
            return self._validate_target(host, current) is True and current == target
        except Exception:
            return False

    def _start_task(self, name, timeout_ms, work):
        with self._lock:
            if self._task is not None or self._phase in ("stopped", "complete", "idle"):
                return False
            self._task_serial += 1
            task_id = self._task_serial
            results = Queue(maxsize=1)
            started = _clock_milliseconds(self._clock)
            done = Event()
            task = (task_id, name, timeout_ms, started, results, done)
            self._task = task
            self._task_started_ms = started

        if not self._worker_slot.acquire(blocking=False):
            with self._lock:
                if self._task is task:
                    self._task = None
                    self._task_started_ms = None
            self.stop("capacity")
            self._notify_status(
                "A previous bounded practice operation has not returned. The host was stopped; no retry was queued."
            )
            return False

        with self._lock:
            current = (
                self._task is task and self._phase not in ("stopped", "complete", "idle")
                and not self._revoked.is_set()
            )
            if not current and self._task is task:
                self._task = None
                self._task_started_ms = None
        if not current:
            self._worker_slot.release()
            return False

        emitted = []

        def emit(kind, payload):
            if emitted:
                if kind == "frame":
                    _close_image(payload[0])
                return False
            emitted.append((kind, payload))
            return True

        def worker():
            try:
                work(emit)
                if not emitted and not self._revoked.is_set():
                    emit("error", "The bounded practice operation returned no result.")
            except Exception:
                emit("error", "The bounded practice operation failed safely.")
            finally:
                self._worker_slot.release()
                stale_image = None
                with self._lock:
                    current = self._task is task
                    revoked = self._revoked.is_set() or not current
                    if emitted and not revoked:
                        kind, payload = emitted[0]
                        try:
                            results.put_nowait((task_id, kind, payload))
                        except Full:
                            if kind == "frame":
                                stale_image = payload[0]
                    elif emitted and emitted[0][0] == "frame":
                        stale_image = emitted[0][1][0]
                    if revoked and self._task is task:
                        self._task = None
                        self._task_started_ms = None
                    done.set()
                _close_image(stale_image)

        thread = Thread(target=worker, name="ShadowPlayerPracticeOperation", daemon=True)
        self._thread = thread
        try:
            thread.start()
        except Exception:
            self._worker_slot.release()
            with self._lock:
                if self._task is task:
                    self._task = None
                    self._task_started_ms = None
            self.stop("unavailable")
            self._notify_status("The bounded practice worker could not start. The host was stopped.")
            return False
        return True

    def _drain_results(self, results):
        while True:
            try:
                _task_id, kind, payload = results.get_nowait()
            except Empty:
                return
            if kind == "frame":
                _close_image(payload[0])

    def _notify_status(self, text):
        try:
            self._on_status(text)
        except Exception:
            pass

    @staticmethod
    def _stop_host(host):
        if host is not None:
            try:
                host.stop()
            except Exception:
                pass


class PracticeWindow:
    """Accessible Tk view for one isolated practice target and session."""

    def __init__(self, parent, *, tk, ttk, messagebox, image_tk,
                 on_launch, on_authorize, on_manual_action, on_stop, on_close,
                 on_focus_changed, playstyle_ready, temporal_selected,
                 model_digest, ui_test=False, input_session_factory=None,
                 joystick_source="Game controller", scope_is_current=None,
                 clock=monotonic, selected_strategy="PlayStyle",
                 keyboard_policy_available=False,
                 keyboard_policy_reason="The experimental policy is unavailable.",
                 keyboard_policy_samples=0, playstyle_samples=0):
        self._tk, self._ttk = tk, ttk
        self._messagebox = messagebox
        self._image_tk = image_tk
        self._on_launch = on_launch
        self._on_authorize = on_authorize
        self._on_manual_action = on_manual_action
        self._on_stop = on_stop
        self._on_close = on_close
        self._on_focus_changed = on_focus_changed
        self._scope_is_current = scope_is_current or (lambda: True)
        self._clock = clock
        self._input_session_factory = input_session_factory
        self._joystick_source = joystick_source
        self._playstyle_ready = playstyle_ready is True
        self._temporal_selected = temporal_selected is True
        self._model_digest = model_digest if type(model_digest) is str else "Unavailable"
        self._default_strategy = "Temporal (currently selected; unsupported here)" if temporal_selected is True else (
            "PlayStyle" if selected_strategy == "PlayStyle" else "Unavailable"
        )
        self._keyboard_policy_available = keyboard_policy_available is True
        self._keyboard_policy_reason = (
            keyboard_policy_reason if type(keyboard_policy_reason) is str
            else "The experimental policy eligibility could not be verified."
        )
        self._keyboard_policy_samples = (
            keyboard_policy_samples if type(keyboard_policy_samples) is int
            and keyboard_policy_samples >= 0 else 0
        )
        self._active_policy_name = self._default_strategy
        self._active_policy_digest = self._model_digest
        self._active_policy_samples = (
            playstyle_samples if type(playstyle_samples) is int and playstyle_samples >= 0 else 0
        )
        self._launch_error = None
        self._ui_test = ui_test is True
        self._photo = None
        self._target = None
        self._phase = "planning"
        self._plan_selection_revision = 0
        self._mode = None
        self._source = None
        self._group = None
        self._index = None
        self._frame_ready = False
        self._canvas_focused = False
        self._controller_session = None
        self._controller_after = None
        self._controller_value = None
        self._controller_value_at = None
        self._close_started = False
        self.window = tk.Toplevel(parent)
        self.window.title("ShadowPlayer First-party Practice")
        self.window.geometry("840x640")
        self.window.minsize(560, 360)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", self._escape)
        self._build()

    def _build(self):
        ttk = self._ttk
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        scroll_shell = ttk.Frame(self.window)
        scroll_shell.grid(row=0, column=0, sticky="nsew")
        scroll_shell.columnconfigure(0, weight=1)
        scroll_shell.rowconfigure(0, weight=1)
        self._content_canvas = self._tk.Canvas(scroll_shell, highlightthickness=0)
        self._content_canvas.grid(row=0, column=0, sticky="nsew")
        self._content_scroll = ttk.Scrollbar(
            scroll_shell, orient="vertical", command=self._content_canvas.yview,
        )
        self._content_scroll.grid(row=0, column=1, sticky="ns")
        self._content_canvas.configure(yscrollcommand=self._content_scroll.set)
        shell = ttk.Frame(self._content_canvas, padding=12)
        self._content_window = self._content_canvas.create_window(
            (0, 0), window=shell, anchor="nw",
        )
        shell.bind("<Configure>", lambda _event: self._content_canvas.configure(
            scrollregion=self._content_canvas.bbox("all"),
        ))
        self._content_canvas.bind("<Configure>", lambda event: self._content_canvas.itemconfigure(
            self._content_window, width=event.width,
        ))
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(4, weight=1)
        ttk.Label(shell, text="FIRST-PARTY OFFLINE PRACTICE").grid(
            row=0, column=0, sticky="w",
        )
        ttk.Label(
            shell,
            text=("Only the fixed ShadowPlayer Practice child process is eligible. "
                  "This is a separate window, not an in-process game. No external window, "
                  "OS input, network, or AI service is used."),
            wraplength=840, justify="left",
        ).grid(row=1, column=0, sticky="ew", pady=(4, 10))

        plan = ttk.LabelFrame(shell, text="1 · Choose one mode and fixed start")
        plan.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        plan.columnconfigure(1, weight=1)
        self.mode_var = self._tk.StringVar(master=self.window, value="preview")
        self.source_var = self._tk.StringVar(master=self.window, value="")
        self.training_group_var = self._tk.StringVar(master=self.window, value="Training set A")
        self.training_index_var = self._tk.StringVar(master=self.window, value="1")
        self.dry_index_var = self._tk.StringVar(master=self.window, value="1")
        self.evaluation_index_var = self._tk.StringVar(master=self.window, value="1")
        self.policy_var = self._tk.StringVar(master=self.window, value=self._default_strategy)
        self.formal_evaluation_var = self._tk.BooleanVar(master=self.window, value=False)
        for variable in (
                self.mode_var, self.source_var, self.training_group_var,
                self.training_index_var, self.dry_index_var,
                self.evaluation_index_var, self.policy_var,
                self.formal_evaluation_var):
            variable.trace_add("write", self._plan_selection_changed)
        self.mode_controls = []
        for row, (value, label) in enumerate((
            ("teach", "Teach manually · record numeric input for later review"),
            ("preview", "Preview advice only · one image, never sends an action"),
            ("imitate", "Imitate · explicitly allow the selected PlayStyle for this round"),
        )):
            control = ttk.Radiobutton(
                plan, text=label, value=value, variable=self.mode_var,
                command=self._selection_changed,
            )
            control.grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=2)
            self.mode_controls.append(control)

        self.training_group = ttk.Combobox(
            plan, state="readonly", width=22,
            values=("Training set A", "Training set B", "Training set C"),
            textvariable=self.training_group_var,
        )
        bind_display_choices(self.training_group, self.training_group_var)
        self.training_group.grid(row=3, column=0, sticky="w", padx=8, pady=3)
        self.training_index = ttk.Combobox(
            plan, state="readonly", width=10, values=tuple(str(n) for n in range(1, 16)),
            textvariable=self.training_index_var,
        )
        self.training_index.grid(row=3, column=1, sticky="w", padx=8, pady=3)
        self.dry_index = ttk.Combobox(
            plan, state="readonly", width=18, values=tuple(str(n) for n in range(1, 21)),
            textvariable=self.dry_index_var,
        )
        self.dry_index.grid(row=4, column=0, sticky="w", padx=8, pady=3)
        self.evaluation_check = ttk.Checkbutton(
            plan, text="Explicitly choose the reserved formal evaluation set",
            variable=self.formal_evaluation_var, command=self._selection_changed,
        )
        self.evaluation_check.grid(row=5, column=0, columnspan=2, sticky="w", padx=8, pady=2)
        self.evaluation_index = ttk.Combobox(
            plan, state="readonly", width=18, values=tuple(str(n) for n in range(1, 21)),
            textvariable=self.evaluation_index_var,
        )
        self.evaluation_index.grid(row=6, column=0, sticky="w", padx=8, pady=3)
        for widget in (self.training_group, self.training_index, self.dry_index, self.evaluation_index):
            widget.bind("<<ComboboxSelected>>", lambda _event: self._selection_changed(), add="+")

        source_row = ttk.Frame(plan)
        source_row.grid(row=7, column=0, columnspan=2, sticky="ew", padx=8, pady=3)
        ttk.Label(source_row, text="Teach input source").pack(side="left", padx=(0, 8))
        self.source_controls = []
        # OpenAI-Codex_SourceCode01: This isolated round uses the default controller binding.
        for text, source in (
            ("Keyboard arrows / Space", "manual_keyboard"),
            ("Canvas pointer", "manual_pointer"),
            ("Game controller · fixed slot 0", "manual_game_controller"),
        ):
            control = ttk.Radiobutton(
                source_row, text=text, value=source, variable=self.source_var,
                command=self._selection_changed,
            )
            control.pack(side="left", padx=3)
            self.source_controls.append(control)

        self.strategy_note = ttk.Label(plan, wraplength=840, justify="left")
        self.strategy_note.grid(row=8, column=0, columnspan=2, sticky="ew", padx=8, pady=(3, 6))
        ttk.Label(plan, text="Per-round policy (Teach always records manual input):").grid(
            row=9, column=0, sticky="w", padx=8, pady=3,
        )
        policy_values = ["PlayStyle", _KEYBOARD_POLICY_NAME]
        if self._temporal_selected:
            policy_values.append("Temporal (currently selected; unsupported here)")
        self.policy_control = ttk.Combobox(
            plan, state="readonly", values=tuple(policy_values), width=45,
            textvariable=self.policy_var,
        )
        bind_display_choices(self.policy_control, self.policy_var)
        self.policy_control.grid(row=9, column=1, sticky="ew", padx=8, pady=3)
        self.policy_control.bind("<<ComboboxSelected>>", lambda _event: self._selection_changed(), add="+")
        self.plan_note = ttk.Label(
            plan,
            text=("Dry starts are the default for preview and imitation. Training starts are for manual Teach. "
                  "The 20 evaluation starts are reserved for a user-explicit formal evaluation and must not "
                  "be used for development, preview, retries, or tuning."),
            wraplength=840, justify="left",
        )
        self.plan_note.grid(row=10, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 8))
        self.launch_button = ttk.Button(
            plan, text="Open fixed practice window…", command=self.launch,
        )
        self.launch_button.grid(row=11, column=0, sticky="w", padx=8, pady=(0, 8))

        target = ttk.LabelFrame(shell, text="2 · Verify the first-party child target")
        target.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        target.columnconfigure(0, weight=1)
        self.target_text = self._tk.StringVar(master=self.window, value="No practice target is open.")
        ttk.Label(target, textvariable=self.target_text, wraplength=840, justify="left").grid(
            row=0, column=0, sticky="ew", padx=8, pady=6,
        )
        self.target_confirmed = self._tk.BooleanVar(master=self.window, value=False)
        self.target_check = ttk.Checkbutton(
            target, text="I checked this new ShadowPlayer Practice child target.",
            variable=self.target_confirmed, command=self._selection_changed,
        )
        self.target_check.grid(row=1, column=0, sticky="w", padx=8, pady=2)
        self.authorize_button = ttk.Button(
            target, text="Authorize this round and its first image…",
            command=self.authorize,
        )
        self.authorize_button.grid(row=2, column=0, sticky="w", padx=8, pady=(3, 8))
        self.authorize_button.configure(state="disabled")

        display = ttk.LabelFrame(shell, text="3 · Practice observation · 480 × 300 client pixels")
        display.grid(row=4, column=0, sticky="nsew", pady=(0, 8))
        display.columnconfigure(0, weight=1)
        display.rowconfigure(0, weight=1)
        self.canvas = self._tk.Canvas(
            display, width=480, height=300, background="#000000",
            highlightthickness=1, takefocus=True,
        )
        self.canvas.grid(row=0, column=0, sticky="n", padx=8, pady=8)
        self.canvas.bind("<FocusIn>", self._focus_in)
        self.canvas.bind("<FocusOut>", self._focus_out)
        self.canvas.bind("<Escape>", self._escape)
        self.canvas.bind("<KeyPress-Left>", lambda _event: self._keyboard_action(-1))
        self.canvas.bind("<KeyPress-Right>", lambda _event: self._keyboard_action(1))
        self.canvas.bind("<KeyPress-space>", lambda _event: self._keyboard_action(0))
        self.canvas.bind("<Button-1>", self._pointer_action)
        input_actions = ttk.Frame(display)
        input_actions.grid(row=1, column=0, sticky="ew", padx=8)
        self.input_help = ttk.Label(
            input_actions,
            text=("Teach only: the focused Canvas accepts one explicit action for the current image. "
                  "Keyboard values are integers; pointer and controller values remain continuous."),
            wraplength=680, justify="left",
        )
        self.input_help.pack(side="left", fill="x", expand=True)
        self.controller_button = ttk.Button(
            input_actions, text="Use sampled controller value once",
            command=self._submit_controller_value, state="disabled",
        )
        self.controller_button.pack(side="right", padx=(8, 0))

        self.status_var = self._tk.StringVar(master=self.window, value="Dry start 1 is selected by default.")
        ttk.Label(shell, textvariable=self.status_var, wraplength=840, justify="left").grid(
            row=5, column=0, sticky="ew", pady=(0, 5),
        )
        self.result_var = self._tk.StringVar(master=self.window, value="")
        ttk.Label(shell, textvariable=self.result_var, wraplength=840, justify="left").grid(
            row=6, column=0, sticky="ew",
        )

        persistent_actions = ttk.Frame(self.window, padding=(8, 5))
        persistent_actions.grid(row=1, column=0, sticky="ew")
        persistent_actions.columnconfigure(0, weight=1)
        self.stop_button = ttk.Button(
            persistent_actions, text="Stop and revoke", command=self.stop,
            state="disabled",
        )
        self.stop_button.grid(row=0, column=1, sticky="e")
        self.close_button = ttk.Button(
            persistent_actions, text="Close", command=self.close,
        )
        self.close_button.grid(row=0, column=2, sticky="e", padx=(6, 0))
        self._selection_changed()
        if self._ui_test:
            self.launch_button.configure(state="disabled")
            self.status_var.set("Practice is disabled in UI test mode.")

    def _selection_changed(self):
        mode = self.mode_var.get()
        language_code = display_language.current()
        planning = self._phase == "planning"
        policy_choice = self.policy_var.get()
        if mode == "teach" and policy_choice != self._default_strategy:
            self.policy_var.set(self._default_strategy)
            policy_choice = self._default_strategy
        self.training_group.configure(state="readonly" if planning and mode == "teach" else "disabled")
        self.training_index.configure(state="readonly" if planning and mode == "teach" else "disabled")
        self.dry_index.configure(
            state="readonly" if planning and mode in ("preview", "imitate")
            and not (mode == "imitate" and self.formal_evaluation_var.get() is True)
            else "disabled",
        )
        self.evaluation_check.configure(state="normal" if planning and mode == "imitate" else "disabled")
        self.evaluation_index.configure(
            state="readonly" if planning and mode == "imitate"
            and self.formal_evaluation_var.get() is True else "disabled",
        )
        for control in self.source_controls:
            control.configure(state="normal" if planning and mode == "teach" else "disabled")
        for control in self.mode_controls:
            control.configure(state="normal" if planning else "disabled")
        self.policy_control.configure(
            state="readonly" if planning and mode in ("preview", "imitate")
            and not self._temporal_selected else "disabled",
        )
        if mode == "teach":
            self.strategy_note.configure(
                text="Manual input is recorded only as pending PlayStyle Teach rows after explicit per-image actions. "
                     "The selected imitation strategy is not changed."
            )
        elif self._temporal_selected:
            self.strategy_note.configure(
                text="Temporal remains selected and is incompatible with 4 Hz practice. No PlayStyle fallback is used. "
                     "Change the selected strategy manually before using a model."
            )
        elif policy_choice == _KEYBOARD_POLICY_NAME:
            policy_label = display_language.text(_KEYBOARD_POLICY_NAME, language_code)
            if mode == "imitate" and self.formal_evaluation_var.get() is True:
                self.strategy_note.configure(
                    text=display_language.text(
                        "{0} is unavailable for reserved formal evaluation. Select a dry start or choose PlayStyle manually; no policy will be substituted.",
                        language_code,
                    ).format(policy_label)
                )
            elif self._keyboard_policy_available:
                self.strategy_note.configure(
                    text=display_language.text(
                        "{0}: {1} frozen manual-keyboard rows. It is built only after explicit selection and never replaces PlayStyle.",
                        language_code,
                    ).format(policy_label, self._keyboard_policy_samples)
                )
            else:
                self.strategy_note.configure(
                    text=display_language.text("{0} is unavailable: {1}", language_code).format(
                        policy_label, self._keyboard_policy_reason,
                    )
                )
        elif mode == "imitate" and not self._playstyle_ready:
            self.strategy_note.configure(
                text="PlayStyle is not trained. Imitate stays unavailable; no fallback strategy is selected."
            )
        elif mode == "imitate":
            self.strategy_note.configure(
                text=f"Selected PlayStyle SHA-256 {self._model_digest}. The model receives only the current visible dx/dy."
            )
        else:
            if self._playstyle_ready:
                self.strategy_note.configure(
                    text=(f"Preview uses the explicitly selected PlayStyle for one read-only suggestion. "
                          f"SHA-256: {self._model_digest}. No action is sent.")
                )
            else:
                self.strategy_note.configure(
                    text="Preview reads one authorized frame. No trained strategy is prepared; no action is sent."
                )
        enabled = planning and self._selection_valid()
        if self._ui_test or (mode == "imitate" and (self._temporal_selected or not self._playstyle_ready)):
            enabled = False
        self.launch_button.configure(state="normal" if enabled else "disabled")
        self.authorize_button.configure(
            state="normal" if self._phase == "ready" and self.target_confirmed.get() is True else "disabled",
        )

    def _plan_selection_changed(self, *_args):
        if self._phase == "planning":
            self._plan_selection_revision += 1

    def _plan_selection_signature(self):
        mode = self.mode_var.get()
        group, index = self._selected_start()
        source = self.source_var.get() if mode == "teach" else "manual_keyboard"
        return (
            mode, group, index, source, self.policy_var.get(),
            self.formal_evaluation_var.get(),
        )

    def _launch_plan_is_current(self, revision, signature):
        if self._phase != "planning" or self._plan_selection_revision != revision:
            return False
        exists = getattr(self.window, "winfo_exists", None)
        if callable(exists):
            try:
                if exists() != 1:
                    return False
            except Exception:
                return False
        try:
            return self._selection_valid() and self._plan_selection_signature() == signature
        except Exception:
            return False

    def _selection_valid(self):
        mode = self.mode_var.get()
        if type(mode) is not str or mode not in _ALLOWED_GROUPS:
            return False
        policy_choice = self.policy_var.get()
        if policy_choice == _KEYBOARD_POLICY_NAME:
            if (mode not in ("preview", "imitate")
                    or self._temporal_selected
                    or not self._keyboard_policy_available
                    or (mode == "imitate" and self.formal_evaluation_var.get() is True)):
                return False
        elif policy_choice not in (
                "PlayStyle", "Unavailable",
                "Temporal (currently selected; unsupported here)"):
            return False
        if mode == "teach":
            return (
                self.training_group_var.get() in ("Training set A", "Training set B", "Training set C")
                and self.training_index_var.get() in tuple(str(n) for n in range(1, 16))
                and self.source_var.get() in _ALLOWED_SOURCES
            )
        if mode == "preview":
            return self.dry_index_var.get() in tuple(str(n) for n in range(1, 21))
        if self.formal_evaluation_var.get() is True:
            return self.evaluation_index_var.get() in tuple(str(n) for n in range(1, 21))
        return self.dry_index_var.get() in tuple(str(n) for n in range(1, 21))

    @property
    def selected_policy(self):
        choice = self.policy_var.get()
        if choice == _KEYBOARD_POLICY_NAME:
            return "keyboard_tree"
        return "play_style" if choice == "PlayStyle" else "none"

    def set_policy_identity(self, name, digest, sample_count):
        if type(name) is not str or type(sample_count) is not int or sample_count < 0:
            return False
        if (digest is not None and (type(digest) is not str or len(digest) != 64
                or any(ch not in "0123456789abcdef" for ch in digest))):
            return False
        self._active_policy_name = name
        self._active_policy_digest = digest
        self._active_policy_samples = sample_count
        return True

    def set_launch_error(self, text):
        if type(text) is str:
            self._launch_error = text

    def _selected_start(self):
        mode = self.mode_var.get()
        if mode == "teach":
            offset = {
                "Training set A": 0, "Training set B": 15, "Training set C": 30,
            }[self.training_group_var.get()]
            return "training", offset + int(self.training_index_var.get()) - 1
        if mode == "preview":
            return "dry", int(self.dry_index_var.get()) - 1
        if mode == "imitate" and self.formal_evaluation_var.get() is True:
            return "evaluation", int(self.evaluation_index_var.get()) - 1
        return "dry", int(self.dry_index_var.get()) - 1

    def launch(self):
        if self._phase != "planning" or not self._selection_valid():
            return False
        try:
            launch_revision = self._plan_selection_revision
            launch_signature = self._plan_selection_signature()
        except Exception:
            return False
        mode = self.mode_var.get()
        group, index = self._selected_start()
        source = self.source_var.get() if mode == "teach" else "manual_keyboard"
        if group == "evaluation":
            try:
                confirmed_evaluation = self._messagebox.askyesno(
                    "Use one formal evaluation start",
                    "This consumes one reserved evaluation start. Use it only for an explicitly planned formal "
                    "Windows evaluation. Do not use it for development, preview, retries, or model tuning. "
                    "One round will be run and recorded without automatic retry. Continue?",
                    parent=self.window,
                )
            except Exception:
                return False
            if confirmed_evaluation is not True:
                return False
            if not self._launch_plan_is_current(launch_revision, launch_signature):
                self.status_var.set(
                    "The plan changed during confirmation. Review the current mode and start before opening Practice."
                )
                return False
        try:
            confirmed_target = self._messagebox.askyesno(
                "Open the first-party practice target",
                "Open only the fixed ShadowPlayer Practice child process? It has no network, external input, "
                "or access to other windows. No frame will be read until the separate authorization step.",
                parent=self.window,
            )
        except Exception:
            return False
        if confirmed_target is not True:
            return False
        if not self._launch_plan_is_current(launch_revision, launch_signature):
            self.status_var.set(
                "The plan changed during confirmation. Review the current mode and start before opening Practice."
            )
            return False
        self._launch_error = None
        try:
            started = self._on_launch(mode, group, index, source)
        except Exception:
            started = False
        if started is not True:
            self.status_var.set(
                self._launch_error or
                "Practice could not start safely. No frame was read and no external target was used."
            )
            return False
        self._mode, self._group, self._index, self._source = mode, group, index, source
        self._phase = "launching"
        self._lock_plan()
        self.status_var.set("Waiting for the fixed child process and its verified identity.")
        return True

    def target_ready(self, target):
        if self._phase != "launching":
            return False
        self._target = target
        self._phase = "ready"
        handle = getattr(target, "handle", 0)
        pid = getattr(target, "pid", 0)
        thread = getattr(target, "thread", 0)
        title = getattr(target, "title", "")
        kind = getattr(target, "kind", "")
        size = getattr(target, "size", None)
        geometry = getattr(target, "geometry", None)
        self.target_text.set(
            f"Separate child process · PID {pid} · HWND {handle:#x} · thread {thread}\n"
            f"Class: {kind} · Title: {title} · Client: {size}\n"
            f"Geometry: {geometry!r}"
        )
        self.target_confirmed.set(False)
        self._selection_changed()
        return True

    def authorize(self):
        if (self._phase != "ready" or self.target_confirmed.get() is not True
                or self._target is None):
            return False
        mode, group, index, source = self._mode, self._group, self._index, self._source
        language_code = display_language.current()
        mode_labels = {"teach": "Teach", "preview": "Preview", "imitate": "Imitate"}
        group_labels = {
            "training": "Training", "dry": "Dry", "evaluation": "Formal evaluation",
        }
        mode_label = display_language.text(mode_labels[mode], language_code) if mode in mode_labels else mode
        group_label = display_language.text(group_labels[group], language_code) if group in group_labels else group
        policy_name = self._active_policy_name
        policy_label = (
            display_language.text(policy_name, language_code)
            if policy_name in _PRACTICE_POLICY_LABELS else policy_name
        )
        policy_digest = self._active_policy_digest
        policy_details = (
            display_language.text(
                "Selected strategy: {0} · {1} frozen row(s)\nPolicy SHA-256: {2}",
                language_code,
            ).format(policy_label, self._active_policy_samples, policy_digest)
            if type(policy_digest) is str and len(policy_digest) == 64
            else display_language.text(
                "Selected strategy: {0}\nPolicy fingerprint: not applicable (no policy is used).",
                language_code,
            ).format(policy_label)
        )
        mode_note = ""
        if mode == "preview":
            mode_note = "\n" + display_language.text(
                "Preview is read-only and sends no action.", language_code,
            )
        elif mode == "teach":
            mode_note = "\n" + display_language.text(
                "Teach rows remain pending for separate review and confirmation.", language_code,
            )
        details = display_language.text(
            _PRACTICE_AUTHORIZATION_TEMPLATE, language_code,
        ).format(
            mode_label, group_label, index + 1,
            display_language.text(_input_source_text(source), language_code),
            self._target.pid, self._target.size, policy_details, mode_note,
        )
        if self._messagebox.askyesno(
                display_language.text("Authorize one practice round", language_code),
                details,
                parent=self.window,
        ) is not True:
            return False
        try:
            self.canvas.focus_set()
            focused = self.window.focus_get() is self.canvas
        except Exception:
            focused = False
        if not focused:
            self.status_var.set("The practice Canvas did not receive focus. Nothing was authorized or captured.")
            return False
        self._canvas_focused = True
        self.set_focus_active(True)
        try:
            if mode == "teach" and source == "manual_game_controller":
                self._start_controller_session()
            authorized = self._on_authorize() is True
        except Exception:
            authorized = False
        if not authorized:
            self._stop_controller_session()
            self._canvas_focused = False
            self.set_focus_active(False)
            self.status_var.set("Authorization did not start. No image or action was accepted.")
            return False
        self._phase = "authorized"
        self.target_check.configure(state="disabled")
        self.authorize_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("This one round is authorized. Waiting for the first verified image at the 4 Hz limit.")
        return True

    def show_frame(self, image, observation, state):
        if self._phase != "authorized" or self._scope_is_current() is not True:
            return False
        try:
            photo = self._image_tk.PhotoImage(image, master=self.canvas)
            self.canvas.delete("all")
            self.canvas.create_image(0, 0, anchor="nw", image=photo)
            self._photo = photo
            self.canvas.update_idletasks()
            if self._phase != "authorized" or self._scope_is_current() is not True:
                self._frame_ready = False
                return False
            self._frame_ready = self._mode == "teach"
            frame_id = getattr(observation, "frame_id", None)
            dx, dy = getattr(observation, "dx", None), getattr(observation, "dy", None)
            language_code = display_language.current()
            self.status_var.set(
                display_language.text(
                    "Authorized image {0} · visible observation dx={1}, dy={2}. The model receives only this current observation.",
                    language_code,
                ).format(frame_id, dx, dy)
            )
            if self._mode == "imitate":
                action = getattr(getattr(state, "pending", None), "action", None)
                policy_name = self._active_policy_name
                policy_label = (
                    display_language.text(policy_name, language_code)
                    if policy_name in _PRACTICE_POLICY_LABELS else policy_name
                )
                self.result_var.set(
                    display_language.text(
                        "{0} proposes {1}; one action is pending acknowledgement. No fallback policy is used.",
                        language_code,
                    ).format(policy_label, _display_action_text(action, language_code))
                )
            elif self._mode == "preview":
                result = getattr(state, "result", None)
                if result is not None:
                    self.result_var.set(format_preview_suggestion(result))
            if self._frame_ready and self._source == "manual_game_controller":
                self._schedule_controller_poll()
            return True
        except Exception:
            self._photo = None
            return False

    def set_status(self, text):
        if type(text) is str:
            try:
                self.status_var.set(text)
            except Exception:
                pass

    def show_result(self, state):
        result = getattr(state, "result", None)
        if result is None:
            return False
        self._phase = "complete"
        self._clear_frame()
        self.set_focus_active(False)
        self._stop_controller_session()
        self.stop_button.configure(state="disabled")
        self.result_var.set(format_practice_result(
            self._mode, result, group=self._group, index=self._index,
            policy_name=self._active_policy_name,
            policy_digest=self._active_policy_digest,
            policy_samples=self._active_policy_samples,
        ))
        self.status_var.set("Round finished. Its permission is revoked; start a new explicitly authorized round to continue.")
        return True

    def set_focus_active(self, active):
        self._canvas_focused = active is True
        try:
            self._on_focus_changed(self._canvas_focused)
        except Exception:
            pass

    def stop(self, reason="stop"):
        if self._phase not in ("launching", "ready", "authorized"):
            return False
        try:
            prior_status = self.status_var.get()
        except Exception:
            prior_status = None
        self._clear_frame()
        self._stop_controller_session()
        self.set_focus_active(False)
        try:
            self._on_stop(reason if reason in {
                "stop", "escape", "focus", "page", "close", "unavailable",
                "invalid", "capture", "capacity", "timeout",
            } else "invalid")
        except Exception:
            pass
        if self._phase != "complete":
            self._phase = "stopped"
            try:
                self.stop_button.configure(state="disabled")
            except Exception:
                pass
            try:
                callback_status = self.status_var.get()
            except Exception:
                callback_status = prior_status
            if callback_status == prior_status:
                self.status_var.set(
                    "Stopped. This round's permission was revoked; no action will be replayed."
                )
        return True

    def set_stopped(self, text):
        if self._phase in ("complete", "closed"):
            return
        if self._phase not in ("complete", "closed"):
            self._clear_frame()
            self._stop_controller_session()
            self.set_focus_active(False)
            self._phase = "stopped"
            try:
                self.stop_button.configure(state="disabled")
            except Exception:
                pass
        self.set_status(text)

    def _clear_frame(self):
        self._frame_ready = False
        self._photo = None
        try:
            self.canvas.delete("all")
        except Exception:
            pass

    def _keyboard_action(self, action):
        if (self._phase != "authorized" or self._mode != "teach"
                or self._source != "manual_keyboard" or not self._frame_ready
                or not self._canvas_focused):
            return "break"
        self._submit_action(action)
        return "break"

    def _pointer_action(self, event):
        if (self._phase != "authorized" or self._mode != "teach"
                or self._source != "manual_pointer" or not self._frame_ready
                or not self._canvas_focused):
            return "break"
        x, y = getattr(event, "x", None), getattr(event, "y", None)
        if (type(x) is not int or type(y) is not int
                or not 0 <= x < 480 or not 0 <= y < 300):
            self.stop("invalid")
            return "break"
        self._submit_action(float(x - 240) / 240.0)
        return "break"

    def _start_controller_session(self):
        if not callable(self._input_session_factory):
            raise RuntimeError("Canvas-scoped controller input is unavailable")
        session = self._input_session_factory()
        session.configure((self._joystick_source,))
        self._controller_session = session

    def _schedule_controller_poll(self):
        if self._controller_after is not None:
            return
        try:
            self._controller_after = self.window.after(50, self._poll_controller)
        except Exception:
            self.stop()

    def _poll_controller(self):
        self._controller_after = None
        if (self._phase != "authorized" or self._mode != "teach"
                or self._source != "manual_game_controller" or not self._frame_ready
                or not self._canvas_focused):
            return
        if self._scope_is_current() is not True:
            self.stop()
            return
        try:
            session = self._controller_session
            if session is None:
                raise RuntimeError("Controller input is unavailable")
            value = session.poll(
                focused=True, canvas_handle=self.canvas.winfo_id(),
                paddle_x=240.0, canvas_width=480.0,
            )
            if session.selected_sources_are_unavailable:
                raise RuntimeError("The selected controller is unavailable")
            if value is None:
                self._controller_value = None
                self._controller_value_at = None
                self.controller_button.configure(state="disabled")
                self.status_var.set(display_language.text(
                    "No controller sample is available for this image. No zero action was recorded.",
                    display_language.current(),
                ))
            else:
                if type(value) not in (int, float) or not math.isfinite(float(value)):
                    raise ValueError("Controller value is invalid")
                self._controller_value = float(value)
                self._controller_value_at = _clock_milliseconds(self._clock_for_ui)
                self.controller_button.configure(state="normal")
                self.status_var.set(
                    display_language.text(
                        "Controller sample {0} is ready for this image. Click Use sampled controller value once to record it.",
                        display_language.current(),
                    ).format(f"{self._controller_value:.6g}")
                )
            self._schedule_controller_poll()
        except Exception:
            self.stop()
            self.status_var.set("Controller input stopped safely. No fallback or neutral action was recorded.")

    @property
    def _clock_for_ui(self):
        return self._clock

    def _submit_controller_value(self):
        if (self._phase != "authorized" or self._mode != "teach"
                or self._source != "manual_game_controller" or not self._frame_ready
                or not self._canvas_focused or self._controller_value is None
                or self._controller_value_at is None
                or _clock_milliseconds(self._clock_for_ui) - self._controller_value_at > 500):
            return False
        value = self._controller_value
        self._controller_value = self._controller_value_at = None
        self.controller_button.configure(state="disabled")
        return self._submit_action(value)

    def _stop_controller_session(self):
        after = self._controller_after
        self._controller_after = None
        if after is not None:
            try:
                self.window.after_cancel(after)
            except Exception:
                pass
        session = self._controller_session
        self._controller_session = None
        self._controller_value = self._controller_value_at = None
        try:
            self.controller_button.configure(state="disabled")
        except Exception:
            pass
        if session is not None:
            try:
                session.stop()
            except Exception:
                pass

    def _submit_action(self, action):
        if (self._phase != "authorized" or not self._canvas_focused
                or self._scope_is_current() is not True):
            self.stop("focus")
            return False
        self._frame_ready = False
        try:
            sent = self._on_manual_action(action) is True
        except Exception:
            sent = False
        if not sent:
            self.status_var.set("No step was accepted for this image. The round is stopped; the action was not retried.")
            self.stop()
            return False
        self.status_var.set("One explicit manual action was accepted for this image. Waiting for its acknowledgement and a new image.")
        return True

    def _focus_in(self, _event=None):
        self.set_focus_active(True)

    def _focus_out(self, _event=None):
        self.set_focus_active(False)
        self._frame_ready = False
        self._stop_controller_session()
        if self._phase == "authorized":
            self.stop("focus")

    def _recheck_focus(self):
        if self._phase != "authorized":
            return
        try:
            focused = self.window.focus_get() is self.canvas
        except Exception:
            focused = False
        self.set_focus_active(focused)
        if not focused:
            self.stop("focus")

    def _escape(self, _event=None):
        self.stop("escape")
        return "break"

    def _lock_plan(self):
        for widget in (
            *self.mode_controls, self.training_group, self.training_index,
            self.dry_index, self.evaluation_check, self.evaluation_index,
            *self.source_controls, self.policy_control, self.launch_button,
        ):
            widget.configure(state="disabled")

    def close(self):
        if self._phase == "closed" or getattr(self, "_close_started", False):
            return False
        self._close_started = True
        if self._phase in ("launching", "ready", "authorized"):
            try:
                self._on_stop("close")
            except Exception:
                pass
        self._stop_controller_session()
        self.set_focus_active(False)
        self._phase = "closed"
        self._frame_ready = False
        self._photo = None
        try:
            self.canvas.delete("all")
        except Exception:
            pass
        try:
            self._on_close(self)
        except Exception:
            pass
        try:
            if self.window.winfo_exists():
                self.window.destroy()
        except Exception:
            pass
        return True


__all__ = ("PracticeRun", "PracticeWindow")
