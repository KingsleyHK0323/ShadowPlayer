"""Synthetic native direction journeys. OpenAI-Codex_native111_direction_qa.

Only the injected window and action ports are used. No OS input or capture occurs.
"""

from dataclasses import replace
import io
import json
import unittest
from unittest.mock import patch

from PIL import Image

from shadowplayer_worker.app import native_direction, native_engine, native_monitor
from shadowplayer_worker.app.scope_preview import Target
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry


_SIZE = (96, 80)
_MASKS = [[80, 0, 16, 16]]
_BOUNDS = [8, 8, 72, 72]
_APP_PID = 100
_TARGET_PID = 200


def _target(handle, pid, title):
    bounds = (0, 0, 1024, 768)
    geometry = make_window_geometry(
        client_size=_SIZE, client_origin=(10, 10), client_end=(106, 90),
        dpi=96, monitor_handle=1, monitor_bounds=bounds,
        topology=(MonitorGeometry(1, bounds, True),),
    )
    return Target(handle, pid, handle + 1, title, "Synthetic", _SIZE, geometry)


class _Timer:
    """Keep expiration deterministic without starting a thread."""

    def __init__(self, delay, callback):
        self.delay, self.callback = delay, callback
        self.daemon = False

    def start(self):
        pass

    def cancel(self):
        pass


class _Backend:
    def __init__(self, scene):
        self.scene = scene

    def targets(self):
        return [self.scene["target"]]

    def identify(self, handle):
        target = self.scene["target"]
        return target if handle == target.handle else None

    def foreground_target(self):
        return self.scene["foreground"]

    def scope_uncovered(self, target, rect, masks):
        return target == self.scene["target"] and self.scene["uncovered"]

    def render(self, handle, size):
        if self.identify(handle) is None or size != _SIZE:
            raise ValueError("Unexpected synthetic capture")
        self.scene["captures"] += 1
        image = Image.new("RGB", size, (210, 210, 210))
        if not self.scene["flat"]:
            image.paste((40, 40, 40), (0, 0, 48, 80))
        return image

    def close(self):
        self.scene["closes"] += 1


class _Port:
    """Record outbound calls without touching a real window or input device."""

    def __init__(self, scene):
        self.scene = scene

    def _application_is_foreground(self, pid):
        return pid == _APP_PID and self.scene["foreground"] == self.scene["app"]

    def _target_is_current(self, target):
        return native_direction.WindowIdentitySnapshot.from_selected_target(
            self.scene["target"]
        ) == target

    def _target_scope_is_uncovered(self, target, rect):
        return self._target_is_current(target) and self.scene["uncovered"]

    def _request_target_foreground(self, target):
        self.scene["focus_calls"] += 1
        self.scene["events"].append("focus")
        if not self._target_is_current(target):
            return False
        self.scene["foreground"] = self.scene["target"]
        if self.scene["switch_after_focus"]:
            self.scene["foreground"] = replace(self.scene["app"], title="Other foreground")
        if self.scene["switch_handle_after_focus"]:
            self.scene["foreground"] = replace(self.scene["target"], handle=21)
        return True

    def _target_is_foreground(self, target):
        return (self._target_is_current(target)
                and self.scene["foreground"] == self.scene["target"])

    def _post_direction(self, target, direction, pressed):
        self.scene["posts"].append((target.handle, direction.value, pressed))
        self.scene["events"].append("down" if pressed else "up")
        if pressed and self.scene["switch_after_down"]:
            self.scene["foreground"] = replace(self.scene["target"], handle=21)
        return pressed or self.scene["release_ok"]


class _MemoryPipeReader(io.BytesIO):
    def __init__(self, data, limit=None):
        super().__init__(data)
        self.limit = limit

    def read1(self, size=-1):
        if self.limit is not None:
            size = min(size, self.limit)
        return super().read1(size)

    def pending(self):
        return len(self.getvalue()) - self.tell()


class NativeDirectionJourneyTests(unittest.TestCase):
    def setUp(self):
        app = _target(10, _APP_PID, "Synthetic application")
        self.scene = {
            "app": app, "target": _target(20, _TARGET_PID, "Synthetic target"),
            "foreground": app, "uncovered": True, "captures": 0, "closes": 0,
            "focus_calls": 0, "posts": [], "now": 100.0,
            "switch_after_focus": False, "release_ok": True,
            "events": [], "deny_stage": None, "denial": False,
            "switch_handle_after_focus": False, "switch_after_down": False,
            "switch_handle_at_checkpoint": None, "flat": False,
        }
        self.factory_calls = 0

        def make_port(_backend):
            self.factory_calls += 1
            return _Port(self.scene)

        self.checkpoint_impl = native_direction._direction_checkpoint

        def checkpoint(stage):
            self.scene["events"].append("check:" + stage)
            if stage == self.scene["switch_handle_at_checkpoint"]:
                self.scene["foreground"] = replace(self.scene["app"], handle=11)
            if stage == self.scene["deny_stage"]:
                return self.scene["denial"]
            return True

        patches = (
            patch.object(native_monitor, "_new_backend", side_effect=lambda: _Backend(self.scene)),
            patch.object(native_monitor, "monotonic", side_effect=lambda: self.scene["now"]),
            patch.object(native_monitor, "Timer", _Timer),
            patch.object(native_direction, "_adapter", side_effect=make_port),
            patch.object(native_direction, "_direction_checkpoint", side_effect=checkpoint),
            patch.object(native_direction.os, "getppid", return_value=_APP_PID),
            patch.object(native_direction.os, "getpid", return_value=999),
        )
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.engine = native_engine._Engine()
        self.addCleanup(self.engine.close)

    def call(self, op, **params):
        # Exercise the real dispatcher with the same JSON value types as IPC.
        request = json.loads(json.dumps({"op": op, "params": params}, allow_nan=False))
        result = self.engine.handle(request["op"], request["params"])
        return json.loads(json.dumps(result, allow_nan=False))

    def authorize(self):
        self.scene["foreground"] = self.scene["app"]
        self.assertEqual(self.call("monitor_sources"), {"sources": ["Synthetic target"]})
        self.assertEqual(self.call("monitor_authorize", index=0, region=None,
                                   masks=_MASKS, confirmed=True),
                         {"name": "Synthetic target", "width": 96, "height": 80})

    def still(self):
        result = self.call("monitor_still")
        self.assertEqual(set(result), {"frame", "width", "height", "rgb"})
        self.assertEqual((result["width"], result["height"]), _SIZE)
        pixels = bytes.fromhex(result["rgb"])
        self.assertEqual(len(pixels), 96 * 80 * 3)
        offset = (4 * 96 + 84) * 3
        self.assertEqual(pixels[offset:offset + 3], bytes(3))
        return {key: result[key] for key in ("frame", "width", "height")}

    def direction(self, frame_info, **changes):
        params = dict(frame_info, direction="left", confirmed=True)
        params.update(changes)
        return self.call("monitor_direction", **params)

    def assert_no_capture_authority(self):
        with self.assertRaises(native_engine.EngineError):
            self.call("monitor_still")

    def test_one_confirmed_direction_revokes_and_replay_cannot_post(self):
        self.authorize()
        frame = self.still()
        self.assertEqual(self.direction(frame), {"status": "queued"})
        self.assertEqual(self.scene["posts"], [(20, "left", True), (20, "left", False)])
        self.assertEqual((self.scene["focus_calls"], self.factory_calls), (1, 1))
        self.assertEqual(self.scene["events"],
                         ["check:focus", "focus", "check:press", "down", "up"])
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assert_no_capture_authority()
        self.assertEqual((self.scene["captures"], self.scene["focus_calls"]), (1, 1))
        self.assertEqual(len(self.scene["posts"]), 2)

    def test_invalid_confirmation_parameters_and_expiry_revoke_without_dispatch(self):
        for change in ({"confirmed": False}, {"confirmed": 1}, {"direction": "space"},
                       {"frame": True}, {"width": 95}, {"extra": 1}, {"expired": True}):
            with self.subTest(change=change):
                self.authorize()
                frame = self.still()
                if change == {"expired": True}:
                    self.scene["now"] += 10.01
                    self.assertEqual(self.direction(frame), {"status": "rejected"})
                else:
                    self.assertEqual(self.direction(frame, **change), {"status": "rejected"})
                self.assertEqual(self.direction(frame), {"status": "rejected"})
                self.assert_no_capture_authority()
        self.assertEqual((self.scene["focus_calls"], self.factory_calls), (0, 0))
        self.assertEqual(self.scene["posts"], [])

    def test_focus_switch_and_ambiguous_release_never_retry(self):
        self.authorize()
        frame = self.still()
        self.scene["switch_after_focus"] = True
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["posts"], [])
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["focus_calls"], 1)

        self.scene["switch_after_focus"] = False
        self.scene["release_ok"] = False
        self.authorize()
        frame = self.still()
        self.assertEqual(self.direction(frame), {"status": "unknown"})
        self.assertEqual(self.scene["posts"], [(20, "left", True), (20, "left", False)])
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["focus_calls"], 2)
        self.assertEqual(len(self.scene["posts"]), 2)
        self.assert_no_capture_authority()

    def test_checkpoints_revoke_before_focus_or_press_without_retry(self):
        for stage, expected in (("focus", ["check:focus"]),
                                ("press", ["check:focus", "focus", "check:press"])):
            for denial in (False, 1):
                with self.subTest(stage=stage, denial=denial):
                    self.scene["events"].clear()
                    self.scene["deny_stage"] = stage
                    self.scene["denial"] = denial
                    self.authorize()
                    frame = self.still()
                    self.assertEqual(self.direction(frame), {"status": "rejected"})
                    self.assertEqual(self.scene["events"], expected)
                    self.assertEqual(self.scene["posts"], [])
                    self.assertEqual(self.direction(frame), {"status": "rejected"})
                    self.assertEqual(self.scene["events"], expected)
                    self.assert_no_capture_authority()

    def test_checkpoint_rechecks_full_original_foreground_identity(self):
        self.scene["switch_handle_at_checkpoint"] = "focus"
        self.authorize()
        frame = self.still()
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["events"], ["check:focus"])
        self.assertEqual(self.scene["posts"], [])
        self.assertEqual(self.scene["focus_calls"], 0)
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["events"], ["check:focus"])
        self.assert_no_capture_authority()

    def test_checkpoint_pipe_framing_with_memory_streams(self):
        go = b"!sp-direction-go-v1\n"
        stop = b"!sp-direction-stop-v1\n"
        cases = ((go, None, True), (stop, None, False),
                 (go[:-1], None, False), (b"!sp-direction-no-v1\n", None, False),
                 (go + b"extra", len(go), False))
        for platform in ("linux", "win32"):
            for stage, marker in (("focus", b"!sp-direction-focus-v1\n"),
                                  ("press", b"!sp-direction-press-v1\n")):
                for reply, limit, accepted in cases:
                    with self.subTest(platform=platform, stage=stage, reply=reply):
                        reader = _MemoryPipeReader(reply, limit)
                        writer = io.BytesIO()
                        pending = []

                        def pipe_pending(fd):
                            self.assertEqual(fd, 42)
                            pending.append(reader.pending())
                            return pending[-1]

                        with (patch.object(native_direction.sys, "platform", platform),
                              patch.object(native_direction, "_checkpoint_pipes",
                                           return_value=(reader, writer, 42)) as pipes,
                              patch.object(native_direction, "_wait_checkpoint_reply",
                                           return_value=True) as wait,
                              patch.object(native_direction, "_pipe_pending",
                                           side_effect=pipe_pending),
                              patch.object(native_direction.os, "get_blocking",
                                           return_value=True) as get_blocking,
                              patch.object(native_direction.os, "set_blocking") as blocking):
                            self.assertIs(self.checkpoint_impl(stage), accepted)
                        self.assertEqual(writer.getvalue(), marker)
                        pipes.assert_called_once_with()
                        wait.assert_called_once_with(42)
                        if platform == "win32":
                            get_blocking.assert_not_called()
                            blocking.assert_not_called()
                            self.assertEqual(pending[0], len(reply))
                            expected_read = 0 if len(reply) < len(go) else min(48, limit or len(reply))
                        else:
                            get_blocking.assert_called_once_with(42)
                            self.assertEqual(blocking.call_args_list,
                                             [unittest.mock.call(42, False), unittest.mock.call(42, True)])
                            expected_read = min(48, limit or len(reply))
                        self.assertEqual(reader.tell(), expected_read)
                        if accepted or limit is not None:
                            self.assertEqual(pending[-1], len(reply) - expected_read)
        with patch.object(native_direction, "_checkpoint_pipes") as pipes:
            self.assertIs(self.checkpoint_impl("other"), False)
            pipes.assert_not_called()

    def test_same_pid_different_foreground_handle_is_rejected(self):
        self.authorize()
        frame = self.still()
        self.scene["foreground"] = replace(self.scene["app"], handle=11)
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["events"], [])
        self.assertEqual(self.scene["posts"], [])
        self.assert_no_capture_authority()

        self.scene["switch_handle_after_focus"] = True
        self.authorize()
        frame = self.still()
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["posts"], [])
        self.assertEqual(self.scene["focus_calls"], 1)
        events = list(self.scene["events"])
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["events"], events)
        self.assert_no_capture_authority()

    def test_focus_loss_after_down_releases_same_target_once(self):
        self.scene["switch_after_down"] = True
        self.authorize()
        frame = self.still()
        self.assertEqual(self.direction(frame), {"status": "unknown"})
        self.assertEqual(self.scene["events"],
                         ["check:focus", "focus", "check:press", "down", "up"])
        self.assertEqual(self.scene["posts"], [(20, "left", True), (20, "left", False)])
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual(self.scene["events"],
                         ["check:focus", "focus", "check:press", "down", "up"])
        self.assert_no_capture_authority()

    def test_flat_visual_region_is_rejected_and_consumed(self):
        self.scene["flat"] = True
        self.authorize()
        frame = self.still()
        with self.assertRaises(native_engine.EngineError):
            self.call("monitor_visual_feature", **frame, bounds=_BOUNDS, confirmed=True)
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual((self.factory_calls, self.scene["posts"]), (0, []))
        self.assert_no_capture_authority()

    def test_visual_feature_and_direction_cannot_share_one_still(self):
        self.authorize()
        frame = self.still()
        feature = self.call("monitor_visual_feature", **frame, bounds=_BOUNDS, confirmed=True)
        self.assertEqual(set(feature), {"frame", "feature", "region"})
        self.assertEqual(feature["frame"], frame["frame"])
        self.assertEqual(self.direction(frame), {"status": "rejected"})
        self.assertEqual((self.factory_calls, self.scene["posts"]), (0, []))
        self.assert_no_capture_authority()

        self.authorize()
        frame = self.still()
        self.assertEqual(self.direction(frame), {"status": "queued"})
        with self.assertRaises(native_engine.EngineError):
            self.call("monitor_visual_feature", **frame, bounds=_BOUNDS, confirmed=True)
        self.assertEqual(len(self.scene["posts"]), 2)
        self.assert_no_capture_authority()


# Signature: OpenAI-Codex_native111_direction_qa
