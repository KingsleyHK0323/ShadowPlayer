"""One scoped direction tap in the existing hosted inputs checks.

The platform entry point owns and verifies the fresh first-party child window.
This common check never starts a process, captures pixels or retries input.
OpenAI-Codex_SourceCode01
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import replace
from typing import Callable

from shadowplayer_worker.app.window_action_ui import OneDirectionActionPanel
from shadowplayer_worker.devices.window_action import (
    MAX_CAPTURE_AGE_SECONDS,
    Direction,
    DispatchOutcome,
    OutcomeCode,
    OutcomeStatus,
    WindowActionContext,
    WindowActionGate,
    WindowIdentitySnapshot,
)


class DirectionProbeError(RuntimeError):
    """A fixed diagnostic code suitable for the hosted failure summary."""

    # OpenAI-Codex_SourceCode04: retain the typed gate reason without changing the public error text.
    def __init__(self, code: str, *, outcome_code: OutcomeCode | None = None):
        super().__init__(code)
        self.outcome_code = outcome_code


_entry_lock = threading.Lock()
_started = False


def _hosted_inputs_environment(platform, environment) -> bool:
    if (environment.get("GITHUB_ACTIONS") != "true"
            or environment.get("GITHUB_REPOSITORY") != "KingsleyHK0323/ShadowPlayer"
            or environment.get("GITHUB_REF") != "refs/heads/Source_Code"
            or environment.get("RUNNER_ENVIRONMENT") != "github-hosted"):
        return False
    if platform == "win32":
        return (environment.get("RUNNER_OS") == "Windows"
                and environment.get("SHADOWPLAYER_HOSTED_UI") == "1")
    if platform == "linux":
        return (environment.get("RUNNER_OS") == "Linux"
                and environment.get("SHADOWPLAYER_HOSTED_LINUX_INPUTS") == "1"
                and bool(environment.get("DISPLAY"))
                and not environment.get("WAYLAND_DISPLAY"))
    return False


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise DirectionProbeError(code)


def _require_events(read_events, expected: tuple[str, ...]) -> None:
    try:
        events = read_events()
    except Exception:
        raise DirectionProbeError("DIRECTION_PROBE_EVENTS") from None
    _require(
        type(events) is tuple and len(events) == len(expected)
        and all(type(event) is str for event in events) and events == expected,
        "DIRECTION_PROBE_EVENTS",
    )


# OpenAI-Codex_SourceCode05: keep the observation separate from the teaching rows.
def _visual_probe_fixture():
    """Return numeric demonstrations and an independent, unlabelled observation."""
    from shadowplayer_worker.teaching.visual_teaching import (
        CHROMA_VALUE_COUNT, LUMA_VALUE_COUNT, VisualExample, VisualFeature,
    )

    def feature(first, second):
        return VisualFeature(
            luma_grid=(first, second) * (LUMA_VALUE_COUNT // 2),
            chroma_grid=(0,) * CHROMA_VALUE_COUNT,
            aspect_ratio_milli=1000,
            mean_luminance_q255=(first + second) // 2,
            contrast_q255=abs(second - first) // 2,
        )

    region = (0.2, 0.2, 0.8, 0.8)
    examples = (
        VisualExample(1, feature(44, 76), 1, "Pattern A", 0, 1, -1.0, region, "keyboard"),
        VisualExample(2, feature(48, 72), 1, "Pattern A", 100, 1, -1.0, region, "keyboard"),
        VisualExample(3, feature(80, 40), 2, "Pattern B", 200, 1, 1.0, region, "keyboard"),
        VisualExample(4, feature(86, 34), 2, "Pattern B", 300, 1, 1.0, region, "keyboard"),
    )
    return examples, feature(46, 74)


def _exercise_direction_probe(*, adapter, target, child_pid, application_pid,
                              assert_owned, read_events, clock) -> None:
    _require(
        type(target) is WindowIdentitySnapshot
        and type(child_pid) is int and child_pid > 0
        and target.pid == child_pid and child_pid != application_pid
        and callable(assert_owned) and callable(read_events),
        "DIRECTION_PROBE_OWNERSHIP",
    )
    width, height = target.client_size
    source_rect = (0, 0, width, height)
    context = None
    armed = False

    def owned() -> bool:
        try:
            return assert_owned() is True
        except Exception:
            return False

    def require_owned() -> None:
        _require(owned() and adapter._target_is_current(target) is True, "DIRECTION_PROBE_OWNERSHIP")

    def require_quiet() -> None:
        require_owned()
        _require_events(read_events, ())
        require_owned()
        _require(adapter._application_is_foreground(application_pid) is True
                 and adapter._target_is_foreground(target) is False,
                 "DIRECTION_PROBE_FOCUS")
        _require(adapter._target_scope_is_uncovered(target, source_rect) is True,
                 "DIRECTION_PROBE_VISIBILITY")

    def require_receipt() -> None:
        require_owned()
        _require_events(read_events, ("down", "up"))
        require_owned()
        _require(adapter._target_is_foreground(target) is True, "DIRECTION_PROBE_FOCUS")

    def provide_context(direction):
        if direction is not Direction.LEFT or not owned():
            return None
        return context

    def authorize_once(expected) -> bool:
        nonlocal armed
        # Negative confirmations cannot reach native dispatch even if a stale prompt is accepted.
        permitted, armed = armed, False
        return permitted and expected is context and owned()

    def clear_observation() -> bool:
        nonlocal context
        context = None
        return True

    def make_panel(gate_clock, *, suggestion_provider=lambda: None):
        return OneDirectionActionPanel(
            WindowActionGate(clock=gate_clock), adapter,
            context_provider=provide_context,
            keyboard_suggestion_provider=suggestion_provider,
            revoke_capabilities=authorize_once,
            clear_observation=clear_observation,
        )

    def bind_context(generation: int, stamp: float) -> None:
        nonlocal context
        context = WindowActionContext(
            target=target, application_pid=application_pid, source_rect=source_rect, masks=(),
            scope_generation=generation, frame_id=1, direction=Direction.LEFT, captured_at=stamp,
        )

    def require_left_prompt(prompt):
        _require(prompt is not None and prompt.direction is Direction.LEFT
                 and prompt.default_button == "Cancel", "DIRECTION_PROBE_GATE")
        return prompt

    def prepare(panel, generation: int, stamp: float):
        bind_context(generation, stamp)
        return require_left_prompt(panel.prepare_manual(Direction.LEFT))

    def reject(outcome, code: OutcomeCode, failure="DIRECTION_PROBE_GATE") -> None:
        _require(outcome == DispatchOutcome(OutcomeStatus.REJECTED, code), failure)

    require_quiet()
    panel = make_panel(clock)

    cancelled = prepare(panel, 1, clock())
    reject(panel.cancel(cancelled), OutcomeCode.CANCELLED)
    reject(panel.confirm(cancelled, True), OutcomeCode.CONTEXT_CHANGED, "DIRECTION_PROBE_REPLAY")
    require_quiet()

    # Advance only the isolated negative gate; the real attempt uses the host's monotonic clock.
    expired_time = clock()
    expired_panel = make_panel(lambda: expired_time)
    expired = prepare(expired_panel, 2, expired_time)
    expired_time += MAX_CAPTURE_AGE_SECONDS + 1.0
    reject(expired_panel.confirm(expired, True), OutcomeCode.EXPIRED)
    require_quiet()

    changed = prepare(panel, 3, clock())
    context = replace(context, scope_generation=4)
    reject(panel.confirm(changed, True), OutcomeCode.CONTEXT_CHANGED)
    require_quiet()

    from shadowplayer_worker.app.scope_preview import keyboard_direction_suggestion_from_prediction
    from shadowplayer_worker.teaching.visual_teaching import VisualTeachingModel

    examples, observation = _visual_probe_fixture()
    prediction = VisualTeachingModel.fit(examples).observe(0, observation, action_source="keyboard")
    bind_context(5, clock())
    visual_context = context
    visual_token = object()

    def current_suggestion():
        return keyboard_direction_suggestion_from_prediction(
            prediction, visual_token, visual_token if context is visual_context else None, "keyboard",
        )

    panel = make_panel(clock, suggestion_provider=current_suggestion)
    prompt = require_left_prompt(panel.prepare_keyboard_suggestion())
    require_owned()
    # This affirmative value applies only to this synthetic prompt in the hosted fixture.
    armed = True
    try:
        outcome = panel.confirm(prompt, True)
    finally:
        armed = False
    if outcome != DispatchOutcome(OutcomeStatus.QUEUED, OutcomeCode.QUEUED_TO_TARGET):
        outcome_code = outcome.code if type(outcome) is DispatchOutcome else None
        raise DirectionProbeError("DIRECTION_PROBE_GATE", outcome_code=outcome_code)
    require_receipt()

    reject(panel.confirm(prompt, True), OutcomeCode.CONTEXT_CHANGED, "DIRECTION_PROBE_REPLAY")
    require_receipt()


def run_direction_probe(*, adapter, target: WindowIdentitySnapshot, child_pid: int,
                        assert_owned: Callable[[], bool],
                        read_events: Callable[[], tuple[str, ...]]) -> None:
    """Check one completed LEFT tap in the caller's already verified hosted fixture.

    The standalone platform check must first establish its own foreground window,
    non-overlapping parent and child windows, and the child's empty event stream.
    The callbacks recheck ownership and return the child's cumulative events with
    a finite deadline. No failure permits a second attempt in this process.
    """
    global _started
    _require(_hosted_inputs_environment(sys.platform, os.environ), "DIRECTION_PROBE_HOST")
    with _entry_lock:
        _require(not _started, "DIRECTION_PROBE_REPLAY")
        _started = True

    try:
        if sys.platform == "win32":
            from shadowplayer_worker.devices.window_action_win32 import Win32WindowActionAdapter

            adapter_type = Win32WindowActionAdapter
        else:
            from shadowplayer_worker.devices.window_action_linux import LinuxWindowActionAdapter

            adapter_type = LinuxWindowActionAdapter
        _require(type(adapter) is adapter_type, "DIRECTION_PROBE_ADAPTER")
        _exercise_direction_probe(
            adapter=adapter, target=target, child_pid=child_pid, application_pid=os.getpid(),
            assert_owned=assert_owned, read_events=read_events, clock=time.monotonic,
        )
    except DirectionProbeError:
        raise
    except Exception:
        raise DirectionProbeError("DIRECTION_PROBE_GATE") from None
