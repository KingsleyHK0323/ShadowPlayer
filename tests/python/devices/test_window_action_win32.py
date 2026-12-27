"""Synthetic tests for the injected Win32 selected-window adapter.

Every operating-system call is replaced by an in-memory fake.
OpenAI-Codex
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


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
from shadowplayer_worker.devices.window_action_win32 import (  # noqa: E402
    Win32WindowActionAdapter,
    _NativeWin32Calls,
)
from shadowplayer_worker.devices.window_geometry import (  # noqa: E402
    MonitorGeometry,
    make_window_geometry,
)


APP_PID = 100
APP_HANDLE = 101
TARGET_HANDLE = 300
TARGET_PID = 200


class FakeSelectedWindowAPI:
    def __init__(self, target) -> None:
        self.foreground_handle = APP_HANDLE
        self.current_pid = APP_PID
        self.targets = {target.handle: target}
        self.visible = {}
        self.iconic = {}

    def GetForegroundWindow(self):
        return self.foreground_handle

    def foreground_pid(self):
        return self.current_pid

    def identify(self, handle):
        snapshot = self.targets.get(handle)
        if snapshot is None:
            return None
        return SimpleNamespace(
            handle=snapshot.handle,
            pid=snapshot.pid,
            thread=snapshot.thread,
            title=snapshot.title,
            kind=snapshot.kind,
            size=snapshot.client_size,
            geometry=snapshot.geometry,
        )

    def IsWindowVisible(self, handle):
        return self.visible.get(handle, True)

    def IsIconic(self, handle):
        return self.iconic.get(handle, False)


class FakeWin32Calls:
    def __init__(self, api) -> None:
        self.api = api
        self.windows = []
        self.rectangles = {}
        self.focus_allowed = True
        self.focus_calls = 0
        self.posts = []
        self.on_enumerate = None

    def set_foreground_window(self, target):
        self.focus_calls += 1
        if self.focus_allowed:
            self.api.foreground_handle = target.handle
            self.api.current_pid = target.pid
        return self.focus_allowed

    def window_rect(self, handle):
        return self.rectangles.get(handle)

    def enumerate_windows(self, visit, limit):
        count = 0
        completed = True
        for handle in self.windows[:limit + 1]:
            count += 1
            if count > limit:
                completed = False
                break
            if visit(handle) is not True:
                completed = False
                break
        if self.on_enumerate is not None:
            self.on_enumerate()
        return completed, count

    def post_fixed_direction(self, target, direction, pressed):
        self.posts.append((target, direction, pressed))
        return True


def make_target(**changes):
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


def make_context(target):
    return WindowActionContext(
        target=target,
        application_pid=APP_PID,
        source_rect=(20, 20, 460, 280),
        masks=(),
        scope_generation=1,
        frame_id=1,
        direction=Direction.RIGHT,
        captured_at=10.0,
    )


class Win32WindowActionAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.target = make_target()
        self.api = FakeSelectedWindowAPI(self.target)
        self.calls = FakeWin32Calls(self.api)
        self.calls.windows = [self.target.handle]
        self.calls.rectangles[self.target.handle] = (100, 100, 580, 400)
        self.adapter = Win32WindowActionAdapter(self.api, win32_calls=self.calls)
        self.context = make_context(self.target)
        self.clock_value = 10.0
        self.gate = WindowActionGate(clock=lambda: self.clock_value)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)

    def prepare_fresh_action(self):
        self.gate = WindowActionGate(clock=lambda: self.clock_value)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)

    def attempt(self):
        return self.gate.attempt(
            self.request,
            self.permit,
            self.adapter,
            current_context=lambda: self.context,
        )

    def test_import_and_fake_construction_do_not_request_focus_or_post(self):
        self.assertEqual(self.calls.focus_calls, 0)
        self.assertEqual(self.calls.posts, [])

    def test_one_explicit_gate_confirmation_posts_only_fixed_direction_pair(self):
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.QUEUED, OutcomeCode.QUEUED_TO_TARGET))
        self.assertEqual(self.calls.focus_calls, 1)
        self.assertEqual(
            self.calls.posts,
            [
                (self.target, Direction.RIGHT, True),
                (self.target, Direction.RIGHT, False),
            ],
        )

    def test_focus_denial_does_not_post(self):
        self.calls.focus_allowed = False
        result = self.attempt()
        self.assertEqual(result.code, OutcomeCode.FOCUS_DENIED)
        self.assertEqual(self.calls.posts, [])

    def test_same_handle_with_changed_pid_is_rejected(self):
        self.api.targets[TARGET_HANDLE] = make_target(pid=TARGET_PID + 1)
        result = self.attempt()
        self.assertEqual(result.code, OutcomeCode.TARGET_CHANGED)
        self.assertEqual(self.calls.focus_calls, 0)
        self.assertEqual(self.calls.posts, [])

    def test_changed_thread_class_title_or_client_geometry_is_rejected(self):
        resized_geometry = make_window_geometry(
            (479, 300), (100, 100), (579, 400), 96, 1,
            (0, 0, 1920, 1080),
            (MonitorGeometry(1, (0, 0, 1920, 1080), True),),
        )
        changed_targets = (
            make_target(thread=202),
            make_target(kind="OtherWindow"),
            make_target(title="Other target"),
            make_target(client_size=(479, 300), geometry=resized_geometry),
        )
        for changed in changed_targets:
            with self.subTest(identity_field=changed):
                self.prepare_fresh_action()
                self.api.targets[TARGET_HANDLE] = changed
                result = self.attempt()
                self.assertEqual(result.code, OutcomeCode.TARGET_CHANGED)
                self.assertEqual(self.calls.focus_calls, 0)
                self.assertEqual(self.calls.posts, [])
                self.api.targets[TARGET_HANDLE] = self.target

    def test_hidden_or_minimized_target_is_rejected(self):
        self.api.visible[TARGET_HANDLE] = False
        hidden = self.attempt()
        self.assertEqual(hidden.code, OutcomeCode.REGION_OBSCURED)
        self.assertEqual(self.calls.posts, [])

        self.api.foreground_handle = APP_HANDLE
        self.api.current_pid = APP_PID
        self.gate = WindowActionGate(clock=lambda: self.clock_value)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        self.api.visible[TARGET_HANDLE] = True
        self.api.iconic[TARGET_HANDLE] = True
        minimized = self.attempt()
        self.assertEqual(minimized.code, OutcomeCode.REGION_OBSCURED)
        self.assertEqual(self.calls.posts, [])

    def test_overlapping_window_above_target_is_rejected(self):
        overlay_handle = 400
        self.calls.windows = [overlay_handle, self.target.handle]
        self.calls.rectangles[overlay_handle] = (200, 200, 240, 240)
        result = self.attempt()
        self.assertEqual(result.code, OutcomeCode.REGION_OBSCURED)
        self.assertEqual(self.calls.focus_calls, 1)
        self.assertEqual(self.calls.posts, [])

    def test_focus_change_after_scope_check_prevents_key_down(self):
        self.calls.on_enumerate = lambda: self._set_other_foreground()
        result = self.attempt()
        self.assertEqual((result.status, result.code),
                         (OutcomeStatus.REJECTED, OutcomeCode.TARGET_NOT_FOREGROUND))
        self.assertEqual(self.calls.posts, [])

    def _set_other_foreground(self):
        self.api.foreground_handle = APP_HANDLE
        self.api.current_pid = APP_PID

    def test_old_or_expired_frame_is_rejected_without_focus_change(self):
        self.clock_value = 20.0
        result = self.attempt()
        self.assertEqual(result.code, OutcomeCode.EXPIRED)
        self.assertEqual(self.calls.focus_calls, 0)
        self.assertEqual(self.calls.posts, [])

    def test_replay_does_not_send_another_pair(self):
        first = self.attempt()
        second = self.attempt()
        self.assertEqual(first.status, OutcomeStatus.QUEUED)
        self.assertEqual(second.code, OutcomeCode.REPLAYED)
        self.assertEqual(self.calls.focus_calls, 1)
        self.assertEqual(len(self.calls.posts), 2)

    def test_incomplete_fake_backend_is_rejected_at_construction(self):
        with self.assertRaises(TypeError):
            Win32WindowActionAdapter(self.api, win32_calls=object())


class FakeNativeUser32:
    """Represent activation finishing in the receiver's queue only at the barrier."""

    def __init__(self, api, target):
        self.api = api
        self.target = target
        self.calls = []
        self.focus_allowed = True
        self.synchronous_focus = False
        self.barrier_result = 1
        self.on_barrier = self.activate_target
        self.SetForegroundWindow = Mock(side_effect=self.request_focus)
        self.GetForegroundWindow = Mock(side_effect=api.GetForegroundWindow)
        self.GetWindowThreadProcessId = Mock(side_effect=self.window_owner)
        self.SendMessageTimeoutW = Mock(side_effect=self.barrier)
        self.GetWindowRect = Mock(side_effect=self.window_rect)
        self.EnumWindows = Mock(side_effect=lambda visit, data: visit(target.handle, data))
        self.PostMessageW = Mock(side_effect=self.post)

    def activate_target(self):
        self.api.foreground_handle = self.target.handle
        self.api.current_pid = self.target.pid

    def request_focus(self, handle):
        self.calls.append(("focus", handle))
        if self.focus_allowed and self.synchronous_focus:
            self.activate_target()
        return int(self.focus_allowed)

    def window_owner(self, handle, process_id):
        actual = self.api.targets.get(handle)
        if actual is None:
            return 0
        ctypes.cast(process_id, ctypes.POINTER(wintypes.DWORD)).contents.value = actual.pid
        return actual.thread

    def barrier(self, handle, message, wparam, lparam, flags, timeout, message_result):
        self.calls.append(("barrier", handle, message, wparam, lparam, flags, timeout))
        ctypes.cast(message_result, ctypes.POINTER(ctypes.c_size_t)).contents.value = 0
        self.on_barrier()
        return self.barrier_result

    def window_rect(self, _handle, rectangle):
        rect = ctypes.cast(rectangle, ctypes.POINTER(wintypes.RECT)).contents
        rect.left, rect.top, rect.right, rect.bottom = (100, 100, 580, 400)
        return 1

    def post(self, handle, message, wparam, lparam):
        self.calls.append(("post", handle, message, wparam, lparam))
        return 1


# OpenAI-Codex_SourceCode02: exercise the real ctypes adapter through the existing permit gate.
class NativeWin32ForegroundBarrierTests(unittest.TestCase):
    def setUp(self):
        self.target = make_target()
        self.api = FakeSelectedWindowAPI(self.target)
        self.user32 = FakeNativeUser32(self.api, self.target)
        self.calls = _NativeWin32Calls(self.user32)
        self.context = make_context(self.target)
        self.now = 10.0

    def attempt(self, *, confirm=True):
        gate = WindowActionGate(clock=lambda: self.now)
        request = gate.prepare(self.context)
        permit = gate.confirm(request, confirm)
        port = Win32WindowActionAdapter(self.api, win32_calls=self.calls)
        outcome = gate.attempt(request, permit, port, current_context=lambda: self.context)
        if confirm:
            replay = gate.attempt(request, permit, port, current_context=lambda: self.context)
            self.assertEqual(replay.code, OutcomeCode.REPLAYED)
        return outcome

    def test_delayed_activation_waits_for_one_fixed_noop_before_posting(self):
        def finish_activation():
            self.assertEqual(self.api.GetForegroundWindow(), APP_HANDLE)
            self.assertEqual(self.user32.PostMessageW.call_count, 0)
            self.user32.activate_target()

        self.user32.on_barrier = finish_activation
        outcome = self.attempt()
        self.assertEqual((outcome.status, outcome.code),
                         (OutcomeStatus.QUEUED, OutcomeCode.QUEUED_TO_TARGET))
        self.assertEqual(self.user32.calls, [
            ("focus", TARGET_HANDLE),
            ("barrier", TARGET_HANDLE, 0, 0, 0, 0x0023, 200),
            ("post", TARGET_HANDLE, 0x0100, 0x27, 0x014D0001),
            ("post", TARGET_HANDLE, 0x0101, 0x27, 0xC14D0001),
        ])
        barrier = self.user32.SendMessageTimeoutW
        self.assertIs(barrier.restype, ctypes.c_ssize_t)
        self.assertEqual(barrier.argtypes, (
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
        ))

    def test_synchronous_activation_to_the_exact_window_skips_the_noop(self):
        self.user32.synchronous_focus = True
        self.assertEqual(self.attempt().status, OutcomeStatus.QUEUED)
        self.user32.SetForegroundWindow.assert_called_once_with(TARGET_HANDLE)
        self.user32.SendMessageTimeoutW.assert_not_called()
        self.assertEqual(self.user32.PostMessageW.call_count, 2)

    def test_rejected_focus_request_sends_no_message(self):
        self.user32.focus_allowed = False
        self.assertEqual(self.attempt().code, OutcomeCode.FOCUS_DENIED)
        self.assertEqual(self.user32.calls, [("focus", TARGET_HANDLE)])

    def test_zero_barrier_result_fails_closed_even_if_focus_arrived(self):
        # Win32 reports both timeout and failure as zero.
        self.user32.barrier_result = 0
        self.assertEqual(self.attempt().code, OutcomeCode.FOCUS_DENIED)
        self.assertEqual(self.api.GetForegroundWindow(), TARGET_HANDLE)
        self.assertEqual(self.user32.calls, [
            ("focus", TARGET_HANDLE),
            ("barrier", TARGET_HANDLE, 0, 0, 0, 0x0023, 200),
        ])

    def test_native_barrier_error_is_rejected_without_posting(self):
        self.user32.SendMessageTimeoutW.side_effect = OSError("Synthetic native error")
        self.assertEqual(self.attempt().code, OutcomeCode.FOCUS_DENIED)
        self.user32.SetForegroundWindow.assert_called_once_with(TARGET_HANDLE)
        self.user32.SendMessageTimeoutW.assert_called_once()
        self.user32.PostMessageW.assert_not_called()

    def test_successful_barrier_does_not_authorize_another_foreground(self):
        self.user32.on_barrier = lambda: setattr(self.api, "foreground_handle", TARGET_HANDLE + 1)
        self.assertEqual(self.attempt().code, OutcomeCode.TARGET_NOT_FOREGROUND)
        self.user32.SendMessageTimeoutW.assert_called_once()
        self.user32.PostMessageW.assert_not_called()

    def test_expiry_during_barrier_is_rechecked_by_the_gate(self):
        def expire():
            self.user32.activate_target()
            self.now = 20.0

        self.user32.on_barrier = expire
        self.assertEqual(self.attempt().code, OutcomeCode.CONTEXT_CHANGED)
        self.user32.SendMessageTimeoutW.assert_called_once()
        self.user32.PostMessageW.assert_not_called()

    def test_window_owner_change_before_barrier_blocks_the_noop(self):
        def replace_owner(_handle):
            self.api.targets[TARGET_HANDLE] = make_target(thread=self.target.thread + 1)
            return 1

        self.user32.SetForegroundWindow.side_effect = replace_owner
        self.assertEqual(self.attempt().code, OutcomeCode.FOCUS_DENIED)
        self.user32.SetForegroundWindow.assert_called_once_with(TARGET_HANDLE)
        self.user32.SendMessageTimeoutW.assert_not_called()
        self.user32.PostMessageW.assert_not_called()

    def test_missing_timeout_support_cannot_request_foreground(self):
        del self.user32.SendMessageTimeoutW
        self.calls = _NativeWin32Calls(self.user32)
        self.assertEqual(self.attempt().code, OutcomeCode.FOCUS_DENIED)
        self.user32.SetForegroundWindow.assert_not_called()
        self.user32.PostMessageW.assert_not_called()

    def test_unconfirmed_action_does_not_touch_any_native_call(self):
        self.assertEqual(self.attempt(confirm=False).code, OutcomeCode.INVALID_CONTEXT)
        self.user32.SetForegroundWindow.assert_not_called()
        self.user32.GetForegroundWindow.assert_not_called()
        self.user32.GetWindowThreadProcessId.assert_not_called()
        self.user32.SendMessageTimeoutW.assert_not_called()
        self.user32.EnumWindows.assert_not_called()
        self.user32.GetWindowRect.assert_not_called()
        self.user32.PostMessageW.assert_not_called()

    def test_adapter_rejects_the_reserved_broadcast_handle(self):
        self.assertIs(self.calls.set_foreground_window(make_target(handle=0xFFFF)), False)
        self.user32.SetForegroundWindow.assert_not_called()
        self.user32.SendMessageTimeoutW.assert_not_called()


if __name__ == "__main__":
    unittest.main()
