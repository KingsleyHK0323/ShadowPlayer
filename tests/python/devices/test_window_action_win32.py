"""Synthetic tests for the injected Win32 selected-window adapter.

Every operating-system call is replaced by an in-memory fake.
OpenAI-Codex
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace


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


if __name__ == "__main__":
    unittest.main()
