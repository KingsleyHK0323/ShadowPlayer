"""Synthetic tests for the Linux selected-window action adapter."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices.window_action import (
    Direction,
    OutcomeCode,
    OutcomeStatus,
    WindowActionContext,
    WindowActionGate,
    WindowIdentitySnapshot,
)
from shadowplayer_worker.devices.window_action_linux import LinuxWindowActionAdapter
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry


def _target(handle, pid, *, title="Synthetic target"):
    monitor = MonitorGeometry(1, (0, 0, 1920, 1080), True)
    geometry = make_window_geometry(
        (480, 300), (100, 100), (580, 400), 96, 1,
        (0, 0, 1920, 1080), (monitor,),
    )
    return WindowIdentitySnapshot(
        handle=handle, pid=pid, thread=handle + 1, title=title,
        kind="SyntheticWindow", client_size=(480, 300), geometry=geometry,
    )


class FakeLinuxWindowApi:
    def __init__(self):
        self.app = _target(101, 100, title="ShadowPlayer")
        self.target = _target(300, 200)
        self.foreground = self.identify(self.app.handle)
        self.focus_allowed = True
        self.uncovered = True
        self.posts = []

    def foreground_target(self):
        return self.foreground

    def identify(self, handle):
        for target in (self.app, self.target):
            if target.handle == handle:
                return SimpleNamespace(
                    handle=target.handle, pid=target.pid, thread=target.thread,
                    title=target.title, kind=target.kind, size=target.client_size,
                    geometry=target.geometry,
                )
        return None

    def scope_uncovered(self, target, source_rect, *, masks=()):
        return (target.handle == self.target.handle and source_rect == (20, 20, 460, 280)
                and not masks and self.uncovered)

    def request_foreground(self, target):
        if not self.focus_allowed:
            return False
        self.foreground = target
        return True

    def send_direction_event(self, target, direction, pressed):
        self.posts.append((WindowIdentitySnapshot.from_selected_target(target), direction, pressed))
        return True


class LinuxWindowActionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeLinuxWindowApi()
        self.adapter = LinuxWindowActionAdapter(self.api)
        self.context = WindowActionContext(
            target=self.api.target, application_pid=100,
            source_rect=(20, 20, 460, 280), masks=(),
            scope_generation=1, frame_id=1, direction=Direction.RIGHT,
            captured_at=10.0,
        )
        self.clock = 10.0
        self.gate = WindowActionGate(clock=lambda: self.clock)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)

    def _attempt(self):
        return self.gate.attempt(
            self.request, self.permit, self.adapter,
            current_context=lambda: self.context,
        )

    def test_one_explicit_confirmation_posts_only_one_fixed_direction_pair(self):
        outcome = self._attempt()
        self.assertEqual((outcome.status, outcome.code),
                         (OutcomeStatus.QUEUED, OutcomeCode.QUEUED_TO_TARGET))
        self.assertEqual(self.api.posts, [
            (self.api.target, Direction.RIGHT, True),
            (self.api.target, Direction.RIGHT, False),
        ])
        replay = self._attempt()
        self.assertEqual(replay.code, OutcomeCode.REPLAYED)
        self.assertEqual(len(self.api.posts), 2)

    def test_focus_denial_and_obscured_region_post_no_input(self):
        self.api.focus_allowed = False
        outcome = self._attempt()
        self.assertEqual(outcome.code, OutcomeCode.FOCUS_DENIED)
        self.assertEqual(self.api.posts, [])

        self.api.focus_allowed = True
        self.api.uncovered = False
        self.gate = WindowActionGate(clock=lambda: self.clock)
        self.request = self.gate.prepare(self.context)
        self.permit = self.gate.confirm(self.request, True)
        outcome = self._attempt()
        self.assertEqual(outcome.code, OutcomeCode.REGION_OBSCURED)
        self.assertEqual(self.api.posts, [])

    def test_changed_pid_at_the_same_handle_is_rejected(self):
        changed = _target(self.api.target.handle, self.api.target.pid + 1)
        self.api.target = changed
        outcome = self._attempt()
        self.assertEqual(outcome.code, OutcomeCode.TARGET_CHANGED)
        self.assertEqual(self.api.posts, [])


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SC01
