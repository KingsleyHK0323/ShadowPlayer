"""Synthetic tests for the explicit local monitor contract.

OpenAI-Codex_Monitor, OpenAI-Codex_VisualStill, OpenAI-Codex_FrameEmitter
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import unittest
from unittest.mock import patch

from PIL import Image

from shadowplayer_worker.app import native_monitor as monitor


@dataclass(frozen=True)
class Target:
    handle: int
    pid: int
    title: str
    size: tuple[int, int]
    geometry: tuple[int, int] = (0, 0)


class Backend:
    def __init__(self):
        self.first = Target(1, 10, "Alpha", (8, 6))
        self.second = Target(2, 20, "Beta", (8, 6))
        self.focus = Target(3, 30, "Foreground", (8, 6))
        self.windows = [self.second, self.first]
        self.captures = []
        self.closed = False
        self.uncovered = True
        self.after_capture = None
        self.last_image = None

    def targets(self):
        return self.windows

    def identify(self, handle):
        return next((target for target in self.windows if target.handle == handle), None)

    def foreground_target(self):
        return self.focus

    def scope_uncovered(self, target, rect, masks):
        return self.uncovered

    def close(self):
        self.closed = True

    def capture(self, target, rect, masks):
        self.captures.append((target, rect, masks))
        if self.after_capture is not None:
            self.after_capture()
        width, height = target.size
        if rect is not None:
            width, height = rect[2] - rect[0], rect[3] - rect[1]
        self.last_image = Image.new("RGB", (width, height), (255, 10, 20))
        return self.last_image


def capture(backend, target, rect, masks):
    return backend.capture(target, rect, masks)


class FakeTimer:
    def __init__(self, delay, callback):
        self.delay, self.callback = delay, callback
        self.started = self.cancelled = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def fire(self):
        # A callback can already be queued when cancellation occurs.
        self.callback()


class NativeMonitorTests(unittest.TestCase):
    def setUp(self):
        self.backends = []

        def factory():
            backend = Backend()
            self.backends.append(backend)
            return backend

        self.now, self.timers = 100.0, []

        def timer_factory(delay, callback):
            timer = FakeTimer(delay, callback)
            self.timers.append(timer)
            return timer

        self.monitor = monitor.NativeMonitor(backend_factory=factory, clock=lambda: self.now,
                                             timer_factory=timer_factory)
        self.same = patch.object(monitor, "_same_target", side_effect=lambda a, b: a is not None and a == b)
        self.capture = patch.object(monitor, "_capture_masked", side_effect=capture)
        self.same.start()
        self.capture.start()
        self.addCleanup(self.same.stop)
        self.addCleanup(self.capture.stop)
        self.addCleanup(self.monitor.close)

    def sources(self):
        return self.monitor.handle("monitor_sources", {})

    def authorize(self, **overrides):
        params = {"index": 0, "region": None, "masks": [], "confirmed": True}
        params.update(overrides)
        return self.monitor.handle("monitor_authorize", params)

    def assert_error(self, code, op, params):
        with self.assertRaises(monitor.MonitorError) as caught:
            self.monitor.handle(op, params)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(str(caught.exception), code)

    def visual_ready(self):
        backend = Backend()
        backend.first = Target(1, 10, "Alpha", (64, 64))
        backend.windows = [backend.second, backend.first]

        def synthetic_capture(target, rect, masks):
            backend.captures.append((target, rect, masks))
            if backend.after_capture is not None:
                backend.after_capture()
            image = Image.new("RGB", (64, 64))
            image.putdata([(240, 240, 240) if (x // 4 + y // 4) % 2 else (15, 15, 15)
                           for y in range(64) for x in range(64)])
            backend.last_image = image
            return image

        backend.capture = synthetic_capture
        self.monitor._factory = lambda: backend
        self.sources()
        self.authorize(masks=[[36, 36, 2, 2]])
        return backend

    def feature_request(self, captured_still, **overrides):
        params = {"frame": captured_still["frame"], "width": captured_still["width"],
                  "height": captured_still["height"],
                  "bounds": [0, 0, 32, 32], "confirmed": True}
        params.update(overrides)
        return params

    def test_still_is_masked_bounded_and_consumed_once_without_capture(self):
        backend = self.visual_ready()
        frame = self.monitor.handle("monitor_still", {})
        self.assertEqual(set(frame), {"frame", "width", "height", "rgb"})
        self.assertEqual((frame["width"], frame["height"]), (64, 64))
        still = self.monitor._still
        self.assertEqual(still.image.mode, "RGB")
        self.assertEqual(still.image.getpixel((36, 36)), (0, 0, 0))
        self.assertEqual(still.masks, ((36, 36, 38, 38),))
        self.assertTrue(self.timers[-1].started)
        self.assertEqual(self.timers[-1].delay, 10.0)
        with self.assertRaises(ValueError):
            backend.last_image.getpixel((0, 0))
        result = self.monitor.handle("monitor_visual_feature", self.feature_request(frame))
        self.assertEqual(set(result), {"frame", "feature", "region"})
        self.assertEqual(result["frame"], frame["frame"])
        self.assertEqual(result["region"], [0.0, 0.0, 0.5, 0.5])
        self.assertIn("luma_grid", result["feature"])
        self.assertIsNone(self.monitor._still)
        self.assertTrue(self.timers[-1].cancelled)
        with self.assertRaises(ValueError):
            still.image.getpixel((0, 0))
        self.assert_error("not_authorized", "monitor_visual_feature", self.feature_request(frame))
        self.assertEqual(len(backend.captures), 1)

    def test_projection_and_invalid_visual_requests_fail_closed(self):
        self.assertEqual(monitor._project_masks(((1, 1, 5, 5),), 1920, 1080, 960, 540),
                         ((0, 0, 3, 3),))
        for overrides, code in (
            ({"bounds": [32, 32, 48, 48]}, "invalid_request"),
            ({"bounds": [0, 0, 15, 32]}, "invalid_request"),
            ({"bounds": [0, 0, 65, 32]}, "invalid_request"),
            ({"bounds": [False, 0, 32, 32]}, "invalid_request"),
            ({"confirmed": 1}, "invalid_request"), ({"width": True}, "invalid_request"),
            ({"height": 63}, "source_changed"), ({"frame": 99}, "source_changed"),
            ({"extra": True}, "invalid_request"),
        ):
            with self.subTest(overrides=overrides):
                backend = self.visual_ready()
                frame = self.monitor.handle("monitor_still", {})
                self.assert_error(code, "monitor_visual_feature", self.feature_request(frame, **overrides))
                self.assertIsNone(self.monitor._still)
                self.assertEqual(len(backend.captures), 1)

    def test_stale_timer_live_frame_and_reauthorization_cannot_reuse_a_still(self):
        backend = self.visual_ready()
        first = self.monitor.handle("monitor_still", {})
        old_timer, old_image = self.timers[-1], self.monitor._still.image
        self.now += 1
        second = self.monitor.handle("monitor_still", {})
        current = self.monitor._still
        self.assertTrue(old_timer.cancelled)
        with self.assertRaises(ValueError):
            old_image.getpixel((0, 0))
        old_timer.fire()
        self.assertIs(self.monitor._still, current)
        self.assertGreater(second["frame"], first["frame"])
        self.monitor.handle("monitor_frame", {})
        self.assertIsNone(self.monitor._still)
        self.assert_error("not_authorized", "monitor_visual_feature", self.feature_request(second))
        self.assertEqual(len(backend.captures), 3)

    def test_expiry_focus_and_revocation_release_without_retry(self):
        for reason in ("timer", "deadline", "focus", "covered", "revoke", "authorize"):
            with self.subTest(reason=reason):
                backend = self.visual_ready()
                frame = self.monitor.handle("monitor_still", {})
                still, timer = self.monitor._still, self.timers[-1]
                if reason == "timer":
                    self.now += 10
                    timer.fire()
                elif reason == "deadline":
                    self.now += 10
                elif reason == "focus":
                    backend.focus = None
                elif reason == "covered":
                    backend.uncovered = False
                elif reason == "revoke":
                    self.monitor.handle("monitor_revoke", {})
                else:
                    self.authorize(masks=[])
                code = "source_changed" if reason in ("deadline", "focus", "covered") else "not_authorized"
                self.assert_error(code, "monitor_visual_feature", self.feature_request(frame))
                self.assertIsNone(self.monitor._still)
                with self.assertRaises(ValueError):
                    still.image.getpixel((0, 0))
                self.assertEqual(len(backend.captures), 1)

    def test_capture_time_counts_toward_still_expiry(self):
        backend = self.visual_ready()
        backend.after_capture = lambda: setattr(self, "now", self.now + 11)
        frame = self.monitor.handle("monitor_still", {})
        self.assertIsNone(self.monitor._still)
        self.assertEqual(self.timers, [])
        self.assert_error("not_authorized", "monitor_visual_feature", self.feature_request(frame))
        self.assertEqual(len(backend.captures), 1)

    # OpenAI-Codex_DirectionCapture: all dispatches below use a fake port.
    def test_direction_consumes_still_and_revokes_before_one_dispatch(self):
        backend = self.visual_ready()
        frame = self.monitor.handle("monitor_still", {})
        still, auth, timer = self.monitor._still, self.monitor._authorization, self.timers[-1]
        params = {"frame": frame["frame"], "width": frame["width"], "height": frame["height"],
                  "direction": "left", "confirmed": True}

        def dispatch(port, authorization, *, frame_id, captured_at, direction, clock):
            self.assertIs(port, backend)
            self.assertIs(authorization, auth)
            self.assertEqual((frame_id, captured_at, direction), (frame["frame"], self.now, "left"))
            self.assertEqual(clock(), self.now)
            self.assertIsNone(self.monitor._authorization)
            self.assertIsNone(self.monitor._still)
            self.assertIsNone(self.monitor._backend)
            self.assertFalse(backend.closed)
            self.assertTrue(timer.cancelled)
            with self.assertRaises(ValueError):
                still.image.getpixel((0, 0))
            return "queued"

        with patch("shadowplayer_worker.app.native_direction.dispatch_direction", side_effect=dispatch) as call:
            self.assertEqual(self.monitor.handle("monitor_direction", params), {"status": "queued"})
            self.assertEqual(self.monitor.handle("monitor_direction", params), {"status": "rejected"})
            call.assert_called_once()
        self.assertTrue(backend.closed)
        self.assertEqual(len(backend.captures), 1)
        self.assert_error("not_authorized", "monitor_frame", {})

    def test_direction_tampering_and_changed_scope_never_dispatch(self):
        for change in ("frame", "width", "height", "direction", "confirmed", "extra",
                       "focus", "identity", "covered", "deadline", "reauthorize", "live"):
            with self.subTest(change=change):
                backend = self.visual_ready()
                frame = self.monitor.handle("monitor_still", {})
                still = self.monitor._still
                params = {"frame": frame["frame"], "width": frame["width"], "height": frame["height"],
                          "direction": "right", "confirmed": True}
                if change == "frame":
                    params["frame"] += 1
                elif change == "width":
                    params["width"] = True
                elif change == "height":
                    params["height"] -= 1
                elif change == "direction":
                    params["direction"] = "RIGHT"
                elif change == "confirmed":
                    params["confirmed"] = 1
                elif change == "extra":
                    params["pid"] = 10
                elif change == "focus":
                    backend.focus = None
                elif change == "identity":
                    backend.windows[1] = Target(1, 99, "Alpha", (64, 64))
                elif change == "covered":
                    backend.uncovered = False
                elif change == "deadline":
                    self.now += 10
                elif change == "reauthorize":
                    self.authorize()
                else:
                    self.monitor.handle("monitor_frame", {})
                with patch("shadowplayer_worker.app.native_direction.dispatch_direction") as call:
                    self.assertEqual(self.monitor.handle("monitor_direction", params), {"status": "rejected"})
                    call.assert_not_called()
                self.assertTrue(backend.closed)
                self.assertIsNone(self.monitor._authorization)
                self.assertIsNone(self.monitor._still)
                with self.assertRaises(ValueError):
                    still.image.getpixel((0, 0))
                self.assertEqual(len(backend.captures), 2 if change == "live" else 1)

    def test_direction_and_visual_feature_cannot_share_a_still(self):
        backend = self.visual_ready()
        frame = self.monitor.handle("monitor_still", {})
        self.monitor.handle("monitor_visual_feature", self.feature_request(frame))
        params = {"frame": frame["frame"], "width": frame["width"], "height": frame["height"],
                  "direction": "up", "confirmed": True}
        with patch("shadowplayer_worker.app.native_direction.dispatch_direction") as call:
            self.assertEqual(self.monitor.handle("monitor_direction", params), {"status": "rejected"})
            call.assert_not_called()
        self.assertTrue(backend.closed)
        self.assertEqual(len(backend.captures), 1)

    def test_direction_dispatch_uncertainty_is_not_rejected_or_retried(self):
        for result, expected in (("rejected", "rejected"), ("unknown", "unknown"),
                                 (None, "unknown"), (RuntimeError("private"), "unknown")):
            with self.subTest(expected=expected, result=type(result).__name__):
                backend = self.visual_ready()
                frame = self.monitor.handle("monitor_still", {})
                params = {"frame": frame["frame"], "width": frame["width"], "height": frame["height"],
                          "direction": "down", "confirmed": True}
                options = {"side_effect": result} if isinstance(result, Exception) else {"return_value": result}
                with patch("shadowplayer_worker.app.native_direction.dispatch_direction", **options) as call:
                    self.assertEqual(self.monitor.handle("monitor_direction", params), {"status": expected})
                    self.assertEqual(self.monitor.handle("monitor_direction", params), {"status": "rejected"})
                    call.assert_called_once()
                self.assertTrue(backend.closed)
                self.assertEqual(len(backend.captures), 1)

    def test_reauthorization_cannot_replay_a_previous_frame(self):
        for operation in ("monitor_direction", "monitor_visual_feature"):
            with self.subTest(operation=operation):
                backend = self.visual_ready()
                first = self.monitor.handle("monitor_still", {})
                previous = self.monitor._still
                self.authorize()
                second = self.monitor.handle("monitor_still", {})
                current = self.monitor._still
                self.assertGreater(second["frame"], first["frame"])
                with self.assertRaises(ValueError):
                    previous.image.getpixel((0, 0))
                if operation == "monitor_direction":
                    params = {"frame": first["frame"], "width": first["width"],
                              "height": first["height"], "direction": "left", "confirmed": True}
                    with patch("shadowplayer_worker.app.native_direction.dispatch_direction") as call:
                        self.assertEqual(self.monitor.handle(operation, params), {"status": "rejected"})
                        call.assert_not_called()
                else:
                    self.assert_error("source_changed", operation, self.feature_request(first))
                self.assertTrue(backend.closed)
                self.assertIsNone(self.monitor._authorization)
                self.assertIsNone(self.monitor._still)
                with self.assertRaises(ValueError):
                    current.image.getpixel((0, 0))
                self.assertEqual(len(backend.captures), 2)

    def test_live_rgb_matches_legacy_masked_frame_and_does_not_retain_still(self):
        self.sources()
        self.authorize(region=[1, 1, 6, 4], masks=[[1, 0, 2, 2]])
        legacy = self.monitor.handle("monitor_frame", {})
        raw = self.monitor.handle("monitor_frame_rgb", {})
        self.assertEqual((raw["width"], raw["height"]), (6, 4))
        self.assertEqual(raw["frame"], legacy["frame"] + 1)
        self.assertIs(type(raw["rgb"]), bytes)
        self.assertEqual(raw["rgb"], bytes.fromhex(legacy["rgb"]))
        self.assertEqual(raw["rgb"][3:9], bytes(6))
        self.assertIsNone(self.monitor._still)
        self.assertEqual(len(self.backends[-1].captures), 2)
        self.assert_error("not_authorized", "monitor_visual_feature",
                          self.feature_request(legacy))
        self.assert_error("not_authorized", "monitor_frame_rgb", {})

    def test_rgb_encoding_preserves_black_alpha_and_outward_masks(self):
        for size in ((4, 2), (1000, 600)):
            with self.subTest(size=size), Image.new("RGBA", size, (255, 10, 20, 128)) as image:
                image.putpixel((0, 0), (255, 255, 255, 0))
                masks = ((1, 0, 2, 1),)
                legacy = monitor._encode_frame(image, masks, *size)
                raw = monitor._encode_frame(image, masks, *size, raw=True)
                self.assertEqual((raw["width"], raw["height"]),
                                 (legacy["width"], legacy["height"]))
                self.assertLessEqual(raw["width"], 960)
                self.assertLessEqual(raw["height"], 540)
                self.assertEqual(raw["rgb"], bytes.fromhex(legacy["rgb"]))
                if size == (4, 2):
                    self.assertEqual(raw["rgb"][:6], bytes(6))
                    self.assertEqual(raw["rgb"][6:9], bytes((128, 5, 10)))

    def test_rgb_requires_same_authority_and_empty_params(self):
        self.assert_error("not_authorized", "monitor_frame_rgb", {})
        self.sources()
        self.authorize()
        self.assert_error("invalid_request", "monitor_frame_rgb", {"retain": True})
        self.assert_error("not_authorized", "monitor_frame_rgb", {})
        self.sources()
        self.authorize()
        self.backends[-1].focus = None
        self.assert_error("source_changed", "monitor_frame_rgb", {})
        self.assertEqual(self.backends[-1].captures, [])

    def test_explicit_requests_only_and_stable_order(self):
        self.assertEqual(self.backends, [])
        self.assertEqual(self.sources(), {"sources": ["Alpha", "Beta"]})
        backend = self.backends[-1]
        self.assertEqual(backend.captures, [])
        self.assertEqual(self.authorize(), {"name": "Alpha", "width": 8, "height": 6})
        self.assertEqual(backend.captures, [])
        first = self.monitor.handle("monitor_frame", {})
        second = self.monitor.handle("monitor_frame", {})
        self.assertEqual((first["frame"], second["frame"]), (1, 2))
        self.assertEqual(set(first), {"width", "height", "rgb", "frame"})
        self.assertEqual(len(bytes.fromhex(first["rgb"])), 8 * 6 * 3)
        self.assertEqual(len(backend.captures), 2)

    def test_relisting_and_revoke_close_and_invalidate(self):
        self.sources()
        previous = self.backends[-1]
        self.authorize()
        self.sources()
        self.assertTrue(previous.closed)
        self.assert_error("not_authorized", "monitor_frame", {})
        self.sources()
        backend = self.backends[-1]
        self.authorize()
        self.assertEqual(self.monitor.handle("monitor_revoke", {}), {})
        self.assertTrue(backend.closed)
        self.assert_error("not_authorized", "monitor_frame", {})

    def test_duplicate_names_are_not_selectable(self):
        backend = Backend()
        backend.windows.append(Target(4, 40, "alpha", (8, 6)))
        self.monitor._factory = lambda: backend
        self.assertEqual(self.sources(), {"sources": ["Beta"]})
        self.assertEqual(backend.captures, [])

    def test_region_and_masks_use_relative_half_open_bounds(self):
        self.sources()
        backend = self.backends[-1]
        self.assertEqual(self.authorize(region=[2, 1, 4, 3], masks=[[1, 0, 2, 2]]),
                         {"name": "Alpha", "width": 4, "height": 3})
        result = self.monitor.handle("monitor_frame", {})
        self.assertEqual(backend.captures[0][1:], ((2, 1, 6, 4), ((1, 0, 3, 2),)))
        pixels = bytes.fromhex(result["rgb"])
        self.assertEqual(pixels[3:9], bytes(6))
        self.assertEqual(pixels[0:3], bytes((255, 10, 20)))
        with self.assertRaises(ValueError):
            backend.last_image.getpixel((0, 0))

    def test_invalid_requests_revoke_without_capture(self):
        for changes in (
            {"confirmed": False}, {"confirmed": 1}, {"index": True},
            {"index": -1}, {"index": 2}, {"region": [0, 0, 0, 1]},
            {"region": [0, 0, 9, 1]}, {"region": [0, 0, True, 1]},
            {"masks": [[0, 0, 9, 1]]}, {"masks": [[0, 0, 1, 1]] * 65},
            {"masks": None},
        ):
            with self.subTest(changes=changes):
                self.sources()
                backend = self.backends[-1]
                self.authorize()
                with self.assertRaises(monitor.MonitorError) as caught:
                    self.authorize(**changes)
                self.assertEqual(caught.exception.code, "invalid_request")
                self.assertTrue(backend.closed)
                self.assertEqual(backend.captures, [])
                self.assert_error("not_authorized", "monitor_frame", {})

    def test_focus_identity_and_geometry_changes_revoke(self):
        for change in ("focus", "pid", "geometry", "covered"):
            with self.subTest(change=change):
                self.sources()
                backend = self.backends[-1]
                self.authorize()
                if change == "focus":
                    backend.focus = None
                elif change == "pid":
                    backend.windows[1] = Target(1, 99, "Alpha", (8, 6))
                elif change == "geometry":
                    backend.windows[1] = Target(1, 10, "Alpha", (8, 6), (1, 0))
                else:
                    backend.uncovered = False
                self.assert_error("source_changed", "monitor_frame", {})
                self.assertEqual(backend.captures, [])
                self.assertTrue(backend.closed)

    def test_change_during_capture_discards_image(self):
        self.sources()
        backend = self.backends[-1]
        self.authorize()
        backend.after_capture = lambda: setattr(backend, "focus", None)
        self.assert_error("source_changed", "monitor_frame", {})
        self.assertTrue(backend.closed)
        with self.assertRaises(ValueError):
            backend.last_image.getpixel((0, 0))

    def test_change_during_encoding_never_returns_pixels(self):
        self.sources()
        backend = self.backends[-1]
        self.authorize()
        encode = monitor._encode_frame

        def changed(*args):
            result = encode(*args)
            backend.focus = None
            return result

        with patch.object(monitor, "_encode_frame", side_effect=changed):
            self.assert_error("source_changed", "monitor_frame", {})
        self.assertTrue(backend.closed)
        with self.assertRaises(ValueError):
            backend.last_image.getpixel((0, 0))

    def test_capture_exception_is_bounded_and_revokes(self):
        self.sources()
        backend = self.backends[-1]
        self.authorize()
        with patch.object(monitor, "_capture_masked", side_effect=RuntimeError("private detail")):
            self.assert_error("capture_failed", "monitor_frame", {})
        self.assertTrue(backend.closed)
        self.assert_error("not_authorized", "monitor_frame", {})

    def test_scaled_masks_cover_outward_and_output_is_bounded(self):
        with Image.new("RGB", (1920, 1080), (255, 10, 20)) as image:
            result = monitor._encode_frame(image, ((1, 1, 5, 5),), 1920, 1080)
        self.assertEqual((result["width"], result["height"]), (960, 540))
        pixels = bytes.fromhex(result["rgb"])
        self.assertEqual(len(pixels), 960 * 540 * 3)
        for y in range(3):
            for x in range(3):
                start = (y * 960 + x) * 3
                self.assertEqual(pixels[start:start + 3], bytes(3))
        self.assertNotEqual(pixels[300:303], bytes(3))

    def test_close_is_idempotent_and_cannot_reopen(self):
        self.sources()
        backend = self.backends[-1]
        self.authorize()
        self.monitor.close()
        self.monitor.close()
        self.assertTrue(backend.closed)
        self.assert_error("closed", "monitor_sources", {})
        self.assertEqual(len(self.backends), 1)

    def test_unknown_operations_and_extra_parameters_fail_closed(self):
        self.sources()
        self.authorize()
        self.assert_error("invalid_request", "monitor_frame", {"extra": True})
        self.assert_error("not_authorized", "monitor_frame", {})
        self.assert_error("invalid_request", "unknown", {})




# OpenAI-Codex_MonitorIdentityAP: Exercise the real identity comparison with
# validated geometry and a synthetic backend, without opening a desktop.
class MonitorIdentityTests(unittest.TestCase):
    def setUp(self):
        from shadowplayer_worker.app.scope_preview import Target as WindowTarget
        from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry

        bounds = (0, 0, 1920, 1080)
        topology = (MonitorGeometry(10, bounds, True),)
        self.geometry = make_window_geometry((8, 6), (20, 30), (28, 36),
                                             96, 10, bounds, topology)
        self.target = WindowTarget(101, 201, 301, "Alpha", "Game", (8, 6), self.geometry)
        self.backends = []

        def factory():
            backend = Backend()
            backend.windows = [self.target]
            backend.focus = self.target
            self.backends.append(backend)
            return backend

        self.monitor = monitor.NativeMonitor(backend_factory=factory)
        self.addCleanup(self.monitor.close)
        self.capture = patch.object(monitor, "_capture_masked", side_effect=capture)
        self.capture.start()
        self.addCleanup(self.capture.stop)

    def sources(self):
        return self.monitor.handle("monitor_sources", {"scope_ids": True})

    def authorize(self, scope_id):
        return self.monitor.handle("monitor_authorize", {
            "index": 0, "scope_id": scope_id, "region": [1, 1, 4, 3],
            "masks": [[0, 0, 1, 1]], "confirmed": True,
        })

    def assert_error(self, code, op, params):
        with self.assertRaises(monitor.MonitorError) as caught:
            self.monitor.handle(op, params)
        self.assertEqual(caught.exception.code, code)

    def test_relist_same_identity_requires_new_authorization(self):
        first = self.sources()
        self.assertEqual(set(first), {"sources", "scope_ids"})
        self.assertEqual(first["sources"], ["Alpha"])
        scope_id = first["scope_ids"][0]
        self.assertRegex(scope_id, r"\A[0-9a-f]{64}\Z")
        self.assertEqual(self.authorize(scope_id),
                         {"name": "Alpha", "width": 4, "height": 3, "scope_id": scope_id})
        previous = self.backends[-1]
        self.assertEqual(self.sources(), first)
        self.assertTrue(previous.closed)
        self.assert_error("not_authorized", "monitor_frame", {})
        self.sources()
        self.authorize(scope_id)
        frame = self.monitor.handle("monitor_frame", {})
        self.assertEqual((frame["width"], frame["height"]), (4, 3))
        self.assertEqual(bytes.fromhex(frame["rgb"])[:3], bytes(3))
        self.assertEqual(len(self.backends[-1].captures), 1)

    def test_same_name_different_identity_or_geometry_cannot_reuse_scope(self):
        original = self.target
        scope_id = self.sources()["scope_ids"][0]
        moved = replace(self.geometry, client_origin=(21, 30), client_end=(29, 36))
        for changes in ({"handle": 102}, {"pid": 202}, {"thread": 302},
                        {"kind": "Other"}, {"geometry": moved},
                        {"geometry": replace(self.geometry, dpi=120)}):
            with self.subTest(changes=changes):
                self.target = replace(original, **changes)
                listed = self.sources()
                self.assertEqual(listed["sources"], ["Alpha"])
                self.assertNotEqual(listed["scope_ids"][0], scope_id)
                self.assert_error("source_changed", "monitor_authorize", {
                    "index": 0, "scope_id": scope_id, "region": None,
                    "masks": [], "confirmed": True,
                })
                self.assertFalse(self.backends[-1].captures)
                self.assert_error("not_authorized", "monitor_frame", {})
                new_id = self.sources()["scope_ids"][0]
                self.assertEqual(self.authorize(new_id)["scope_id"], new_id)

    def test_changed_after_list_and_during_capture_are_rejected(self):
        scope_id = self.sources()["scope_ids"][0]
        backend = self.backends[-1]
        changed = replace(self.target, pid=202)
        backend.windows = [changed]
        backend.focus = changed
        with self.assertRaises(monitor.MonitorError) as caught:
            self.authorize(scope_id)
        self.assertEqual(caught.exception.code, "source_changed")
        self.assertFalse(backend.captures)
        self.authorize(self.sources()["scope_ids"][0])
        backend = self.backends[-1]
        backend.after_capture = lambda: setattr(backend, "focus", changed)
        self.assert_error("source_changed", "monitor_frame", {})
        self.assertTrue(backend.closed)
        with self.assertRaises(ValueError):
            backend.last_image.getpixel((0, 0))

    def test_legacy_and_scoped_requests_cannot_mix(self):
        scope_id = self.sources()["scope_ids"][0]
        base = {"index": 0, "region": None, "masks": [], "confirmed": True}
        self.assert_error("invalid_request", "monitor_authorize", base)
        self.assertEqual(self.monitor.handle("monitor_sources", {}), {"sources": ["Alpha"]})
        self.assert_error("invalid_request", "monitor_authorize", {**base, "scope_id": scope_id})
        self.monitor.handle("monitor_sources", {})
        self.assertEqual(self.monitor.handle("monitor_authorize", base),
                         {"name": "Alpha", "width": 8, "height": 6})
        for bad in (False, 1, None, "true"):
            self.assert_error("invalid_request", "monitor_sources", {"scope_ids": bad})
        self.assert_error("invalid_request", "monitor_sources", {"scope_ids": True, "extra": True})
        for bad in (None, True, "A" * 64, "0" * 63, "g" * 64):
            self.sources()
            self.assert_error("invalid_request", "monitor_authorize", {**base, "scope_id": bad})
        self.assertTrue(all(not b.captures for b in self.backends))


    def test_valid_shaped_forgery_and_wrong_index_do_not_authorize(self):
        other = replace(self.target, handle=102, pid=202, title="Beta")
        factory = self.monitor._factory

        def two_windows():
            backend = factory()
            backend.windows.append(other)
            return backend

        self.monitor._factory = two_windows
        listed = self.sources()
        self.assertEqual(listed["sources"], ["Alpha", "Beta"])
        first, second = listed["scope_ids"]
        self.assertNotEqual(first, second)
        base = {"index": 0, "region": None, "masks": [], "confirmed": True}
        self.assert_error("source_changed", "monitor_authorize", {**base, "scope_id": second})
        self.sources()
        self.assert_error("source_changed", "monitor_authorize", {**base, "scope_id": "0" * 64})
        self.assertTrue(all(not b.captures for b in self.backends))

    def test_duplicate_names_and_invalid_geometry_are_not_listed(self):
        other = replace(self.target, handle=102, title="alpha")
        invalid = replace(self.target, handle=103, title="Invalid", geometry=None)
        factory = self.monitor._factory

        def duplicates():
            backend = factory()
            backend.windows.extend((other, invalid))
            return backend

        self.monitor._factory = duplicates
        self.assertEqual(self.sources(), {"sources": [], "scope_ids": []})


if __name__ == "__main__":
    unittest.main()
