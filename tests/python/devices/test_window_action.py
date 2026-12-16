"""Synthetic tests for one-shot selected-window direction actions.

No operating-system window or real input is used.
OpenAI-Codex
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.devices.window_action import (  # noqa: E402
    Direction,
    OutcomeCode,
    OutcomeStatus,
    WindowActionContext,
    WindowActionGate,
    WindowIdentitySnapshot,
)
from shadowplayer_worker.devices.window_geometry import (  # noqa: E402
    MonitorGeometry,
    make_window_geometry,
)


APP_PID = 100
TARGET_PID = 200
TARGET_HANDLE = 300
SCOPE_GENERATION = 4
FRAME_ID = 12


class FakeClock:
    def __init__(self, value: float = 100.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class FakeWindowPort:
    def __init__(self, target: WindowIdentitySnapshot) -> None:
        self.target = target
        self.app_foreground = True
        self.target_foreground = False
        self.focus_allowed = True
        self.uncovered = True
        self.focus_calls = 0
        self.posted: list[tuple[WindowIdentitySnapshot, Direction, bool]] = []
        self.on_down = None
        self.down_result = True
        self.up_result = True
        self.foreground_after_request = None
        self.identity_after_down = None
        self.on_uncovered = None
        self.foreground_checks = 0
        self.on_foreground_check = None

    def _application_is_foreground(self, application_pid: int) -> bool:
        return application_pid == APP_PID and self.app_foreground

    def _target_is_current(self, target: WindowIdentitySnapshot) -> bool:
        current = self.identity_after_down if self.identity_after_down is not None and self.posted else self.target
        return current == target

    def _target_scope_is_uncovered(self, target, source_rect) -> bool:
        result = self._target_is_current(target) and self.uncovered
        if self.on_uncovered is not None:
            self.on_uncovered()
        return result

    def _request_target_foreground(self, target: WindowIdentitySnapshot) -> bool:
        self.focus_calls += 1
        if self.focus_allowed:
            self.app_foreground = False
            self.target_foreground = True
            if self.foreground_after_request is False:
                self.target_foreground = False
        return self.focus_allowed

    def _target_is_foreground(self, target: WindowIdentitySnapshot) -> bool:
        self.foreground_checks += 1
        result = self.target_foreground and self._target_is_current(target)
        if self.on_foreground_check is not None:
            self.on_foreground_check(self.foreground_checks)
        return result

    def _post_direction(self, target: WindowIdentitySnapshot, direction: Direction, pressed: bool) -> bool:
        self.posted.append((target, direction, pressed))
        if pressed:
            if self.on_down is not None:
                self.on_down()
            return self.down_result
        return self.up_result


def make_target(**changes) -> WindowIdentitySnapshot:
    monitor = MonitorGeometry(1, (0, 0, 1920, 1080), True)
    geometry = make_window_geometry(
        (480, 300), (100, 100), (580, 400), 96, 1,
        (0, 0, 1920, 1080), (monitor,),
    )
    values = {
        "handle": TARGET_HANDLE,
        "pid": TARGET_PID,
        "thread": 201,
        "title": "Synthetic target",
        "kind": "SyntheticWindow",
        "client_size": (480, 300),
        "geometry": geometry,
    }
    values.update(changes)
    return WindowIdentitySnapshot(**values)


def make_context(target=None, *, generation=SCOPE_GENERATION, frame_id=FRAME_ID,
                 direction=Direction.LEFT, masks=(), captured_at=100.0):
    return WindowActionContext(
        target=target or make_target(),
        application_pid=APP_PID,
        source_rect=(20, 20, 460, 280),
        masks=tuple(masks),
        scope_generation=generation,
        frame_id=frame_id,
        direction=direction,
        captured_at=captured_at,
    )


class WindowActionGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.gate = WindowActionGate(clock=self.clock)
        self.context = make_context()
        self.port = FakeWindowPort(self.context.target)
        self.current = [self.context]
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)

    def attempt(self, *, request=None, permit=None):
        return self.gate.attempt(
            request or self.request,
            permit or self.permit,
            self.port,
            current_context=lambda: self.current[0],
        )

    def test_confirmed_direction_queues_one_fixed_key_pair(self):
        result = self.attempt()
        self.assertEqual(result.status, OutcomeStatus.QUEUED)
        self.assertEqual(result.code, OutcomeCode.QUEUED_TO_TARGET)
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(
            self.port.posted,
            [
                (self.context.target, Direction.LEFT, True),
                (self.context.target, Direction.LEFT, False),
            ],
        )

    def test_only_exact_confirmation_true_issues_a_permit(self):
        self.assertIsNone(self.gate.confirm(self.request, 1))
        self.assertIsNone(self.gate.confirm(self.request, False))
        self.assertEqual(self.port.posted, [])
        self.assertEqual(self.port.focus_calls, 0)

    def test_target_and_app_focus_are_checked_before_handoff(self):
        self.port.app_foreground = False
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.APP_NOT_FOREGROUND))
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])

    def test_same_handle_with_another_process_identity_is_rejected(self):
        self.port.target = make_target(pid=TARGET_PID + 1)
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.TARGET_CHANGED))
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])

    def test_focus_denial_or_wrong_foreground_sends_no_direction(self):
        self.port.focus_allowed = False
        denied = self.attempt()
        self.assertEqual(denied.code, OutcomeCode.FOCUS_DENIED)
        self.assertEqual(self.port.posted, [])

        self.gate = WindowActionGate(clock=self.clock)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        self.port.focus_allowed = True
        self.port.foreground_after_request = False
        refused = self.attempt()
        self.assertEqual(refused.code, OutcomeCode.TARGET_NOT_FOREGROUND)
        self.assertEqual(self.port.posted, [])

    def test_scope_or_context_change_after_focus_rejects_before_input(self):
        self.port.on_down = None
        self.port._request_target_foreground = self._change_context_after_focus
        result = self.attempt()
        self.assertEqual(result.status, OutcomeStatus.REJECTED)
        self.assertEqual(result.code, OutcomeCode.CONTEXT_CHANGED)
        self.assertEqual(self.port.posted, [])

    def _change_context_after_focus(self, _target):
        self.port.focus_calls += 1
        self.port.app_foreground = False
        self.port.target_foreground = True
        self.current[0] = make_context(frame_id=FRAME_ID + 1)
        return True

    def test_overlay_in_authorized_region_rejects_after_focus(self):
        self.port.uncovered = False
        result = self.attempt()
        self.assertEqual(result.code, OutcomeCode.REGION_OBSCURED)
        self.assertEqual(self.port.posted, [])

    def test_focus_change_after_occlusion_check_stops_before_key_down(self):
        self.port.on_uncovered = lambda: setattr(self.port, "target_foreground", False)
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.TARGET_NOT_FOREGROUND))
        self.assertEqual(self.port.posted, [])

    def test_expiry_between_final_focus_check_and_send_stops_before_key_down(self):
        self.port.on_foreground_check = lambda count: (
            setattr(self.clock, "value", 102.0) if count == 2 else None
        )
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.EXPIRED))
        self.assertEqual(self.port.posted, [])

    def test_permit_replay_and_new_permit_for_same_frame_are_rejected(self):
        first = self.attempt()
        self.assertEqual(first.status, OutcomeStatus.QUEUED)
        replay = self.attempt()
        self.assertEqual((replay.status, replay.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.REPLAYED))
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(len(self.port.posted), 2)

        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        second_permit = self.attempt()
        self.assertEqual(second_permit.code, OutcomeCode.REPLAYED)
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(len(self.port.posted), 2)

    def test_reentrant_attempt_cannot_send_a_second_pair(self):
        nested = []

        def reenter():
            nested.append(self.attempt())

        self.port._request_target_foreground = lambda target: self._focus_and_reenter(target, reenter)
        outer = self.attempt()
        self.assertEqual(outer.status, OutcomeStatus.QUEUED)
        self.assertEqual(nested[0].code, OutcomeCode.BUSY)
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(len(self.port.posted), 2)

    def _focus_and_reenter(self, _target, callback):
        self.port.focus_calls += 1
        self.port.app_foreground = False
        self.port.target_foreground = True
        callback()
        return True

    def test_mid_tap_focus_loss_releases_only_same_target_and_reports_unknown(self):
        self.port.on_down = lambda: setattr(self.port, "target_foreground", False)
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.UNKNOWN, OutcomeCode.QUEUED_UNVERIFIED))
        self.assertEqual(len(self.port.posted), 2)
        self.assertTrue(all(item[0] == self.context.target for item in self.port.posted))

    def test_replaced_handle_after_key_down_is_never_sent_a_release(self):
        self.port.identity_after_down = make_target(pid=TARGET_PID + 1)
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.UNKNOWN, OutcomeCode.PARTIAL_ACTION))
        self.assertEqual(len(self.port.posted), 1)

    def test_failed_key_down_is_not_retried(self):
        self.port.down_result = False
        result = self.attempt()
        self.assertEqual(result.status, OutcomeStatus.REJECTED)
        self.assertEqual(self.port.posted, [(self.context.target, Direction.LEFT, True)])
        self.assertEqual(self.port.focus_calls, 1)

    def test_failed_key_up_is_unknown_without_retry(self):
        self.port.up_result = False
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.UNKNOWN, OutcomeCode.PARTIAL_ACTION))
        self.assertEqual(len(self.port.posted), 2)

    def test_request_and_permit_expiry_and_clock_rollback_fail_closed(self):
        self.clock.advance(10.0)
        self.assertIsNone(self.gate.confirm(self.request, True))
        self.assertEqual(self.port.focus_calls, 0)

    def test_capture_timestamp_is_required_finite_and_fresh(self):
        for captured_at in (float("nan"), float("inf"), True, 10**10000):
            with self.subTest(captured_at_type=type(captured_at).__name__):
                with self.assertRaises(ValueError):
                    make_context(captured_at=captured_at)
        for captured_at in (89.999, 100.001):
            with self.subTest(captured_at=captured_at):
                context = make_context(captured_at=captured_at)
                with self.assertRaises(ValueError):
                    self.gate.prepare(context)

    def test_request_expiry_cannot_outlive_capture_age(self):
        context = make_context(captured_at=95.0)
        request = self.gate.prepare(context)
        self.assertEqual(request.expires_at, 105.0)
        self.clock.value = 104.999
        permit = self.gate.confirm(request, True)
        self.assertIsNotNone(permit)
        self.clock.value = 105.0
        result = self.gate.attempt(
            request, permit, self.port, current_context=lambda: context,
        )
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.EXPIRED))
        self.assertEqual(self.port.posted, [])

    def test_cancelled_requests_do_not_accumulate_confirmed_tokens(self):
        self.assertTrue(self.gate.cancel(self.request))
        for frame_id in range(FRAME_ID + 1, FRAME_ID + 101):
            request = self.gate.prepare(make_context(frame_id=frame_id))
            self.assertIsNone(self.gate.confirm(request, False))
        self.assertEqual(self.gate._requests, {})
        self.assertEqual(self.gate._confirmed, set())

    def test_invalid_confirmation_clock_discards_request_and_confirmation_token(self):
        self.gate = WindowActionGate(clock=self.clock)
        request = self.gate.prepare(self.context)
        self.clock.value = float("nan")
        self.assertIsNone(self.gate.confirm(request, True))
        self.assertEqual(self.gate._requests, {})
        self.assertEqual(self.gate._confirmed, set())

        self.clock = FakeClock(100.0)
        self.gate = WindowActionGate(clock=self.clock)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        self.clock.value = 99.0
        result = self.attempt()
        self.assertEqual(result.status, OutcomeStatus.REJECTED)
        self.assertEqual(self.port.focus_calls, 0)

    def test_expired_permit_does_not_reuse_the_paused_frame(self):
        self.clock.advance(2.0)
        result = self.attempt()
        self.assertEqual(result.status, OutcomeStatus.REJECTED)
        self.assertEqual(self.port.posted, [])
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        replay = self.attempt()
        self.assertEqual(replay.code, OutcomeCode.REPLAYED)
        self.assertEqual(self.port.focus_calls, 0)

    def test_old_generation_and_frame_cannot_be_replayed_after_new_frame(self):
        newer = make_context(frame_id=FRAME_ID + 1)
        self.request = self.gate.prepare(newer)
        self.permit = self.gate.confirm(self.request, True)
        self.current[0] = newer
        self.assertEqual(self.attempt().status, OutcomeStatus.QUEUED)

        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        self.current[0] = self.context
        stale = self.attempt()
        self.assertEqual(stale.code, OutcomeCode.REPLAYED)
        self.assertEqual(self.port.focus_calls, 1)

    def test_invalid_rectangles_masks_and_boolean_coordinates_are_rejected(self):
        with self.assertRaises(ValueError):
            make_context(masks=((20, 20, 460, 280),))
        with self.assertRaises(ValueError):
            WindowActionContext(
                target=make_target(), application_pid=APP_PID,
                source_rect=(True, 20, 460, 280), masks=(),
                scope_generation=1, frame_id=1, direction=Direction.UP,
                captured_at=100.0,
            )
        with self.assertRaises(ValueError):
            make_context(direction="left")


if __name__ == "__main__":
    unittest.main()
