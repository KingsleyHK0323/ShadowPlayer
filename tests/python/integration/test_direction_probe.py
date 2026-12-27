"""Offline checks of the hosted direction probe contract. OpenAI-Codex_SourceCode01."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


INTEGRATION = Path(__file__).resolve().parent
sys.path.insert(0, str(INTEGRATION))
sys.path.insert(0, str(INTEGRATION.parents[2] / "src" / "python"))

import direction_probe as probe
from shadowplayer_worker.devices.window_action import (
    MAX_CAPTURE_AGE_SECONDS,
    Direction,
    WindowIdentitySnapshot,
)
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry


class _Fixture:
    """A pure recording port with no dependency on a display or native adapter."""

    parent_pid = 410
    child_pid = 420

    def __init__(self):
        monitor = MonitorGeometry(1, (0, 0, 1600, 900), True)
        geometry = make_window_geometry(
            client_size=(240, 180), client_origin=(600, 350), client_end=(840, 530),
            dpi=96, monitor_handle=1, monitor_bounds=monitor.bounds, topology=(monitor,),
        )
        self.target = WindowIdentitySnapshot(
            handle=500, pid=self.child_pid, thread=520, title="Synthetic fixture",
            kind="SyntheticWindow", client_size=(240, 180), geometry=geometry,
        )
        self.identity = self.target
        self.foreground = self.parent_pid
        self.owned = True
        self.uncovered = True
        self.clock = 100.0
        self.on_focus = None
        self.on_read = None
        self.focus_requests = []
        self.posts = []
        self.observations = []

    def _application_is_foreground(self, pid):
        return self.foreground == pid

    def _target_is_current(self, target):
        return target == self.identity

    def _target_scope_is_uncovered(self, target, source_rect):
        return self.uncovered and target == self.identity and source_rect == (0, 0, 240, 180)

    def _request_target_foreground(self, target):
        self.focus_requests.append(target)
        self.foreground = target.pid
        if self.on_focus is not None:
            self.on_focus()
        return True

    def _target_is_foreground(self, target):
        return self.foreground == target.pid and target == self.identity

    def _post_direction(self, target, direction, pressed):
        self.posts.append((target, direction, pressed))
        return True

    def read_events(self):
        events = tuple("down" if pressed else "up" for _target, _direction, pressed in self.posts)
        self.observations.append((events, len(self.focus_requests)))
        return self.on_read(events) if self.on_read is not None else events

    def run(self, **overrides):
        arguments = dict(
            adapter=self, target=self.target, child_pid=self.child_pid, application_pid=self.parent_pid,
            assert_owned=lambda: self.owned, read_events=self.read_events, clock=lambda: self.clock,
        )
        arguments.update(overrides)
        return probe._exercise_direction_probe(**arguments)


class DirectionProbeTests(unittest.TestCase):
    def assert_probe_error(self, fixture, code, **overrides):
        with self.assertRaises(probe.DirectionProbeError) as caught:
            fixture.run(**overrides)
        self.assertEqual(str(caught.exception), code)

    def test_cancel_expiry_scope_change_and_replay_leave_only_one_left_pair(self):
        fixture = _Fixture()
        self.assertIsNone(fixture.run())
        self.assertEqual(fixture.focus_requests, [fixture.target])
        self.assertEqual(fixture.posts, [
            (fixture.target, Direction.LEFT, True), (fixture.target, Direction.LEFT, False),
        ])
        # Initial state, cancelled and replayed prompt, expired prompt, changed scope,
        # the completed tap, and the same receipt after a replay of the consumed prompt.
        self.assertEqual(fixture.observations, [
            ((), 0), ((), 0), ((), 0), ((), 0), (("down", "up"), 1), (("down", "up"), 1),
        ])

    def test_missing_extra_or_wrong_receipts_fail_without_resending(self):
        for receipt in ((), ("down",), ("up", "down"), ("down", "up", "down"), ("down", "other"), ["down", "up"]):
            with self.subTest(receipt=receipt):
                fixture = _Fixture()
                fixture.on_read = lambda events: receipt if events else ()
                self.assert_probe_error(fixture, "DIRECTION_PROBE_EVENTS")
                self.assertEqual(fixture.focus_requests, [fixture.target])
                self.assertEqual(len(fixture.posts), 2)

    def test_replay_detects_additional_receipts(self):
        fixture = _Fixture()

        def extra_after_replay(events):
            if len(fixture.observations) == 6:
                return (*events, "down", "up")
            return events

        fixture.on_read = extra_after_replay
        self.assert_probe_error(fixture, "DIRECTION_PROBE_EVENTS")
        self.assertEqual(fixture.focus_requests, [fixture.target])
        self.assertEqual(len(fixture.posts), 2)

    def test_event_timeout_is_sanitized_and_never_retries(self):
        for after_dispatch in (False, True):
            with self.subTest(after_dispatch=after_dispatch):
                fixture = _Fixture()

                def timed_read(events):
                    if bool(events) == after_dispatch:
                        raise TimeoutError("private synthetic child detail")
                    return events

                fixture.on_read = timed_read
                self.assert_probe_error(fixture, "DIRECTION_PROBE_EVENTS")
                self.assertEqual(len(fixture.focus_requests), int(after_dispatch))
                self.assertEqual(len(fixture.posts), 2 if after_dispatch else 0)

    def test_owner_or_identity_loss_before_approval_never_hands_off_focus(self):
        for changed in ("pid", "owner", "identity", "truthy"):
            with self.subTest(changed=changed):
                fixture = _Fixture()
                arguments = {}
                if changed == "pid":
                    arguments["child_pid"] = fixture.child_pid + 1
                else:
                    def lose_before_approval(events):
                        if len(fixture.observations) == 4:
                            if changed == "identity":
                                fixture.identity = replace(fixture.target, thread=fixture.target.thread + 1)
                            else:
                                fixture.owned = 1 if changed == "truthy" else False
                        return events

                    fixture.on_read = lose_before_approval
                self.assert_probe_error(fixture, "DIRECTION_PROBE_OWNERSHIP", **arguments)
                self.assertEqual(fixture.focus_requests, [])
                self.assertEqual(fixture.posts, [])

    def test_missing_foreground_or_visibility_never_sends(self):
        for field, value, code in (
            ("foreground", 999, "DIRECTION_PROBE_FOCUS"),
            ("uncovered", False, "DIRECTION_PROBE_VISIBILITY"),
        ):
            with self.subTest(field=field):
                fixture = _Fixture()
                setattr(fixture, field, value)
                self.assert_probe_error(fixture, code)
                self.assertEqual(fixture.focus_requests, [])
                self.assertEqual(fixture.posts, [])

    def test_stale_time_or_ownership_during_native_handoff_blocks_the_key(self):
        for field, value in (("clock", 100 + MAX_CAPTURE_AGE_SECONDS + 1), ("owned", False)):
            with self.subTest(field=field):
                fixture = _Fixture()
                fixture.on_focus = lambda: setattr(fixture, field, value)
                self.assert_probe_error(fixture, "DIRECTION_PROBE_GATE")
                self.assertEqual(fixture.focus_requests, [fixture.target])
                self.assertEqual(fixture.posts, [])

    def test_public_probe_is_blocked_outside_the_existing_hosted_inputs_jobs(self):
        shared = {
            "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
            "GITHUB_REF": "refs/heads/Source_Code", "RUNNER_ENVIRONMENT": "github-hosted",
        }
        windows = dict(shared, RUNNER_OS="Windows", SHADOWPLAYER_HOSTED_UI="1")
        linux = dict(shared, RUNNER_OS="Linux", SHADOWPLAYER_HOSTED_LINUX_INPUTS="1", DISPLAY=":99")
        self.assertTrue(probe._hosted_inputs_environment("win32", windows))
        self.assertTrue(probe._hosted_inputs_environment("linux", linux))
        self.assertFalse(probe._hosted_inputs_environment("linux", dict(linux, WAYLAND_DISPLAY="wayland-0")))
        self.assertFalse(probe._hosted_inputs_environment("win32", dict(windows, RUNNER_ENVIRONMENT="self-hosted")))
        self.assertFalse(probe._hosted_inputs_environment("win32", dict(windows, GITHUB_REF="refs/heads/Website")))

        fixture = _Fixture()
        with patch.dict(probe.os.environ, {}, clear=True):
            with self.assertRaisesRegex(probe.DirectionProbeError, "^DIRECTION_PROBE_HOST$"):
                probe.run_direction_probe(
                    adapter=fixture, target=fixture.target, child_pid=fixture.child_pid,
                    assert_owned=lambda: True, read_events=fixture.read_events,
                )
        self.assertEqual(fixture.observations, [])
        self.assertEqual(fixture.posts, [])
