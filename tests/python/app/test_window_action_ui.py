"""Synthetic tests for the one-direction action panel coordinator.

Tests use callback doubles and never create a window or send real input.
OpenAI-Codex
"""

from __future__ import annotations

import sys
import threading
import unittest
from dataclasses import replace
from pathlib import Path


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app.window_action_ui import (  # noqa: E402
    DirectionConfirmation,
    KeyboardDirectionSuggestion,
    OneDirectionActionPanel,
    describe_action_outcome,
)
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
_TOKEN_UNSET = object()


class FakeClock:
    def __init__(self, value=10.0):
        self.value = value

    def __call__(self):
        return self.value


class FakeActionPort:
    def __init__(self, target):
        self.target = target
        self.app_foreground = True
        self.target_foreground = False
        self.focus_calls = 0
        self.posted = []
        self.focus_allowed = True
        self.uncovered = True

    def _application_is_foreground(self, application_pid):
        return application_pid == APP_PID and self.app_foreground

    def _target_is_current(self, target):
        return self.target == target

    def _target_scope_is_uncovered(self, target, source_rect):
        return self._target_is_current(target) and self.uncovered

    def _request_target_foreground(self, target):
        self.focus_calls += 1
        if self.focus_allowed:
            self.app_foreground = False
            self.target_foreground = True
        return self.focus_allowed

    def _target_is_foreground(self, target):
        return self.target_foreground and self._target_is_current(target)

    def _post_direction(self, target, direction, pressed):
        self.posted.append((target, direction, pressed))
        return True


def make_target():
    monitor = MonitorGeometry(1, (0, 0, 1920, 1080), True)
    geometry = make_window_geometry(
        (480, 300), (100, 100), (580, 400), 96, 1,
        (0, 0, 1920, 1080), (monitor,),
    )
    return WindowIdentitySnapshot(
        300, TARGET_PID, 201, "  Demo\nWindow  ", "SyntheticWindow",
        (480, 300), geometry,
    )


def make_context(direction=Direction.LEFT, *, frame_id=12, captured_at=10.0):
    return WindowActionContext(
        target=make_target(),
        application_pid=APP_PID,
        source_rect=(20, 20, 460, 280),
        masks=(),
        scope_generation=4,
        frame_id=frame_id,
        direction=direction,
        captured_at=captured_at,
    )


def supported_suggestion(action=-1, *, token=_TOKEN_UNSET, **changes):
    values = {
        "status": "supported",
        "action_source": "keyboard",
        "action_reason": "supported",
        "action_support_count": 2,
        "action": action,
        "token": object() if token is _TOKEN_UNSET else token,
    }
    values.update(changes)
    return KeyboardDirectionSuggestion(**values)


class OneDirectionActionPanelTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.gate = WindowActionGate(clock=self.clock)
        self.context = make_context()
        self.current_context = [self.context]
        self.suggestion = [None]
        self.port = FakeActionPort(self.context.target)
        self.revoke_calls = []
        self.clear_calls = 0
        self.clear_result = True
        self.panel = self.make_panel()

    def make_panel(self, *, revoke=None):
        def revoke_callback(context):
            self.revoke_calls.append(context)
            return True if revoke is None else revoke(context)

        return OneDirectionActionPanel(
            self.gate,
            self.port,
            context_provider=self._context_for_direction,
            keyboard_suggestion_provider=lambda: self.suggestion[0],
            revoke_capabilities=revoke_callback,
            clear_observation=self._clear,
        )

    def _context_for_direction(self, direction):
        context = self.current_context[0]
        return None if context is None else replace(context, direction=direction)

    def _clear(self):
        self.clear_calls += 1
        return self.clear_result

    def test_manual_direction_requires_explicit_confirmation_and_one_frame(self):
        prompt = self.panel.prepare_manual(Direction.LEFT)
        self.assertIs(type(prompt), DirectionConfirmation)
        self.assertEqual(prompt.default_button, "Cancel")
        self.assertEqual(prompt.target_label, "DemoWindow")
        self.assertIn("request focus once", prompt.confirmation_text)
        self.assertIn("stop screen capture", prompt.confirmation_text)
        self.assertIn("may ignore the message", prompt.confirmation_text)
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])

        result = self.panel.confirm(prompt, True)
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.QUEUED, OutcomeCode.QUEUED_TO_TARGET))
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(self.port.posted,
                         [(self.context.target, Direction.LEFT, True),
                          (self.context.target, Direction.LEFT, False)])
        self.assertEqual(len(self.revoke_calls), 1)
        self.assertEqual(self.clear_calls, 1)
        self.assertIn("may ignore", describe_action_outcome(result))

    def test_cancel_escape_and_focus_loss_clear_without_sending(self):
        prompt = self.panel.prepare_manual(Direction.UP)
        result = self.panel.cancel(prompt)
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.CANCELLED))
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])
        self.assertEqual(self.clear_calls, 1)

        next_prompt = self.panel.prepare_manual(Direction.DOWN)
        self.panel.invalidate()
        stale = self.panel.confirm(next_prompt, True)
        self.assertEqual(stale.code, OutcomeCode.CONTEXT_CHANGED)
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])

    def test_supported_keyboard_suggestion_requires_exact_provenance_and_token(self):
        token = object()
        self.suggestion[0] = supported_suggestion(-1, token=token)
        state = self.panel.state()
        self.assertTrue(state.suggestion_enabled)
        self.assertEqual(state.suggested_direction, Direction.LEFT)

        prompt = self.panel.prepare_keyboard_suggestion()
        self.suggestion[0] = supported_suggestion(-1, token=token)
        result = self.panel.confirm(prompt, True)
        self.assertEqual(result.status, OutcomeStatus.QUEUED)
        self.assertEqual(self.port.posted[0][1], Direction.LEFT)

    def test_model_suggestion_must_remain_current_until_confirmation(self):
        self.suggestion[0] = supported_suggestion(1)
        prompt = self.panel.prepare_keyboard_suggestion()
        self.suggestion[0] = supported_suggestion(1)
        result = self.panel.confirm(prompt, True)
        self.assertEqual(result.code, OutcomeCode.CONTEXT_CHANGED)
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])

    def test_unsupported_or_continuous_predictions_never_enable_model_action(self):
        rejected = (
            supported_suggestion(0),
            supported_suggestion(None),
            supported_suggestion(1.0),
            supported_suggestion(True),
            supported_suggestion(1, action_source="controller"),
            supported_suggestion(1, action_reason="low_support"),
            supported_suggestion(1, action_support_count=1),
            supported_suggestion(1, status="unknown"),
            supported_suggestion(1, token=None),
        )
        for item in rejected:
            with self.subTest(item=item):
                self.suggestion[0] = item
                self.assertFalse(self.panel.state().suggestion_enabled)
                self.assertIsNone(self.panel.prepare_keyboard_suggestion())
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])

    def test_current_frame_change_prevents_confirmation(self):
        prompt = self.panel.prepare_manual(Direction.RIGHT)
        self.current_context[0] = make_context(Direction.RIGHT, frame_id=13)
        result = self.panel.confirm(prompt, True)
        self.assertEqual(result.code, OutcomeCode.CONTEXT_CHANGED)
        self.assertEqual(self.port.posted, [])

    def test_frame_expiry_prevents_handoff_and_reuse(self):
        prompt = self.panel.prepare_manual(Direction.DOWN)
        self.clock.value = 12.0
        result = self.panel.confirm(prompt, True)
        self.assertEqual(result.code, OutcomeCode.EXPIRED)
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])
        self.assertEqual(self.panel.confirm(prompt, True).code, OutcomeCode.CONTEXT_CHANGED)

    def test_expired_frame_disables_the_direction_panel(self):
        self.current_context[0] = make_context(captured_at=0.0)
        state = self.panel.state()
        self.assertEqual(state.manual_directions, ())
        self.assertFalse(state.suggestion_enabled)

    def test_reentrant_confirmation_is_busy_and_never_duplicates_action(self):
        nested = []

        def reenter(_context):
            nested.append(self.panel.confirm(prompt, True))
            return True

        self.panel = self.make_panel(revoke=reenter)
        prompt = self.panel.prepare_manual(Direction.RIGHT)
        result = self.panel.confirm(prompt, True)
        self.assertEqual(nested[0].code, OutcomeCode.BUSY)
        self.assertEqual(result.status, OutcomeStatus.QUEUED)
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(len(self.port.posted), 2)

    def test_reentrant_invalidation_cancels_before_handoff(self):
        def invalidate(_context):
            self.panel.invalidate()
            return True

        self.panel = self.make_panel(revoke=invalidate)
        prompt = self.panel.prepare_manual(Direction.UP)
        result = self.panel.confirm(prompt, True)
        self.assertEqual(result.code, OutcomeCode.CONTEXT_CHANGED)
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])
        self.assertEqual(self.clear_calls, 1)

    def test_clear_failure_does_not_report_a_verified_action(self):
        self.clear_result = False
        prompt = self.panel.prepare_manual(Direction.LEFT)
        result = self.panel.confirm(prompt, True)
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.UNKNOWN, OutcomeCode.QUEUED_UNVERIFIED))
        self.assertIn("could not be cleared", self.panel.last_message)
        self.assertEqual(self.panel.state().manual_directions, ())
        self.assertIsNone(self.panel.prepare_manual(Direction.LEFT))
        self.current_context[0] = make_context(Direction.LEFT, frame_id=13)
        self.assertEqual(len(self.panel.state().manual_directions), 4)

    def test_wrong_thread_cannot_prepare_a_prompt(self):
        result = []
        thread = threading.Thread(target=lambda: result.append(self.panel.prepare_manual(Direction.LEFT)))
        thread.start()
        thread.join()
        self.assertEqual(result, [None])
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posted, [])


if __name__ == "__main__":
    unittest.main()
