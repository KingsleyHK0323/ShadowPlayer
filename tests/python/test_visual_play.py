"""Headless visual play checks. OpenAI-Codex_vision; embedded integration OpenAI-Codex."""

import sys
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker import visual_play as play
from shadowplayer_worker.play_style import PlayStyle

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


class EmbeddedControllerTests(unittest.TestCase):
    def test_controller_dispatches_only_its_fixed_mode(self):
        widget = object()
        policy = PlayStyle()
        start = Mock(return_value="started")
        stop = Mock(return_value="stopped")
        replace_policy = Mock(return_value="replaced")
        controller = play.EmbeddedPlayController(
            widget, "Teach", policy, start, stop, replace_policy,
        )

        self.assertIs(controller.widget, widget)
        self.assertIs(controller.policy, policy)
        self.assertEqual(controller.mode, "Teach")
        self.assertEqual(controller.start(), "started")
        start.assert_called_once_with("Teach")
        self.assertEqual(controller.stop("Page left"), "stopped")
        stop.assert_called_once_with("Page left")

        replacement = PlayStyle()
        self.assertEqual(controller.set_policy(replacement), "replaced")
        self.assertIs(controller.policy, replacement)
        replace_policy.assert_called_once_with(replacement)

    def test_controller_rejects_unbounded_embedded_modes(self):
        for mode in ("Human", "Visual", "AI"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                play.EmbeddedPlayController(object(), mode, PlayStyle(), lambda _: None,
                                            lambda _reason: None, lambda _policy: None)



@unittest.skipIf(Image is None, "Pixel checks require Pillow")
class PixelTests(unittest.TestCase):
    def frame(self, x, y, center):
        image = Image.new("RGB", (480, 300), "#08121e")
        draw = ImageDraw.Draw(image)
        draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=play.SIGNAL)
        draw.rectangle((center - 32, 268, center + 31, 278), fill=play.PAD)
        return image

    def test_direction_from_pixels(self):
        for x, expected in ((50, -1), (241, 0), (410, 1)):
            dx, dy = play.observe(self.frame(x, 100, 240))
            self.assertEqual(play.choose_action(dx), expected)
            self.assertAlmostEqual(dy, 173, delta=1)

    def test_session_requires_explicit_activation_and_clears_on_stop(self):
        session = play.SignalCatchSession()
        frame = self.frame(240, 100, 240)
        with self.assertRaises(RuntimeError):
            session.observe(frame, 1.0)

        session.activate()
        session.observe(frame, 1.0)
        self.assertTrue(session.active)
        self.assertEqual(session.memory_size, 1)

        session.clear()
        self.assertFalse(session.active)
        self.assertEqual(session.memory_size, 0)
        with self.assertRaises(RuntimeError):
            session.observe(frame, 1.025)

    def test_session_tracks_motion_in_a_bounded_history(self):
        session = play.SignalCatchSession()
        session.activate()
        observation = None
        for index in range(10):
            frame = self.frame(100 + index, 100, 240 + index)
            observation = session.observe(frame, 1.0 + index * 0.02)

        self.assertEqual(session.memory_size, session.HISTORY_CAPACITY)
        self.assertAlmostEqual(observation.signal_velocity_x, 50, delta=1)
        self.assertAlmostEqual(observation.paddle_velocity_x, 50, delta=1)
        self.assertAlmostEqual(observation.relative_velocity_x, 0, delta=1)
        self.assertAlmostEqual(session.control_error(observation), observation.dx)

    def test_session_recognizes_visible_catch_and_miss_transitions(self):
        caught = play.SignalCatchSession()
        caught.activate()
        caught.observe(self.frame(240, 255, 240), 1.0)
        caught_event = caught.observe(self.frame(350, 18, 240), 1.05)
        self.assertEqual(caught_event.event, "catch-estimated")

        missed = play.SignalCatchSession()
        missed.activate()
        missed.observe(self.frame(100, 255, 240), 1.0)
        miss_event = missed.observe(self.frame(350, 18, 240), 1.05)
        self.assertEqual(miss_event.event, "miss-estimated")

    def test_expired_or_invalid_observation_clears_session_memory(self):
        session = play.SignalCatchSession()
        session.activate()
        frame = self.frame(200, 100, 240)
        session.observe(frame, 1.0)
        with self.assertRaisesRegex(ValueError, "expired"):
            session.observe(frame, 1.0 + play.MAX_FRAME_GAP + 0.001)
        self.assertFalse(session.active)
        self.assertEqual(session.memory_size, 0)

        session.activate()
        session.observe(frame, 2.0)
        with self.assertRaisesRegex(ValueError, "Missing or malformed marker"):
            session.observe(Image.new("RGB", (480, 300)), 2.025)
        self.assertFalse(session.active)
        self.assertEqual(session.memory_size, 0)

    def test_capture_failure(self):
        for size in ((480, 300), (10, 10)):
            with self.assertRaises(ValueError):
                play.observe(Image.new("RGB", size))
        frame = self.frame(50, 100, 240)
        ImageDraw.Draw(frame).ellipse((140, 90, 158, 108), fill=play.SIGNAL)
        with self.assertRaises(ValueError):
            play.observe(frame)

    def test_observe_requires_exact_marker_rgb(self):
        frame = self.frame(50, 100, 240)
        ImageDraw.Draw(frame).ellipse((41, 91, 59, 109), fill="#ffb856")
        with self.assertRaises(ValueError):
            play.observe(frame)

    def test_observe_rejects_disconnected_marker_pixels(self):
        frame = self.frame(50, 100, 240)
        ImageDraw.Draw(frame).point((61, 100), fill=play.SIGNAL)
        with self.assertRaises(ValueError):
            play.observe(frame)

    def test_observe_rejects_malformed_marker_shapes(self):
        signal_line = Image.new("RGB", (480, 300), "#08121e")
        draw = ImageDraw.Draw(signal_line)
        draw.line((41, 100, 59, 100), fill=play.SIGNAL)
        draw.rectangle((208, 268, 271, 278), fill=play.PAD)
        with self.assertRaises(ValueError):
            play.observe(signal_line)

        pad_line = Image.new("RGB", (480, 300), "#08121e")
        draw = ImageDraw.Draw(pad_line)
        draw.ellipse((41, 91, 59, 109), fill=play.SIGNAL)
        draw.line((208, 268, 271, 268), fill=play.PAD)
        with self.assertRaises(ValueError):
            play.observe(pad_line)

    def test_render_observe_act(self):
        game = play.Round("Visual")
        for _ in range(600):
            image = self.frame(play.COURSE[game.drops], game.y, game.x)
            dx, _ = play.observe(image)
            game.advance(play.choose_action(dx), 0.033)
            if game.drops == len(play.COURSE):
                break
        self.assertEqual(game.catches, len(play.COURSE))
        self.assertGreater(game.reversals, 0)
        self.assertGreater(game.travel_px, 0)

    def test_imitation_uses_demonstration_not_visual_rule(self):
        policy = PlayStyle()
        for tick in range(16):
            dx, dy = play.observe(self.frame(100 if tick < 8 else 350, 120, 230))
            # Deliberately move away from each signal in this synthetic fixture.
            policy.record(tick / 30, dx, dy, 1 if tick < 8 else -1)
        self.assertTrue(policy.train())
        dx, dy = play.observe(self.frame(110, 124, 230))
        self.assertEqual(play.choose_action(dx), -1)
        self.assertEqual(policy.predict(dx, dy), 1)
        self.assertIsNone(policy.predict(0, 10))


class RoundTests(unittest.TestCase):
    def test_limits_and_misses(self):
        game = play.Round("Idle")
        with self.assertRaises(ValueError):
            game.advance(2, .03)
        while game.drops < len(play.COURSE):
            game.advance(0, .03)
        self.assertEqual(game.catches, 0)
        self.assertEqual(game.travel_px, 0)
        with self.assertRaises(ValueError):
            game.advance(0, .03)


class CaptureWorkerTests(unittest.TestCase):
    def test_invalidation_discards_late_frame_and_closes_it(self):
        started = Event()
        release = Event()
        closed = Event()

        class Frame:
            def close(self):
                closed.set()

        frame = Frame()

        def capture(window_handle):
            self.assertEqual(window_handle, 73)
            started.set()
            release.wait(1)
            return frame

        worker = play.CanvasCaptureWorker(capture)
        self.assertTrue(worker.request(73))
        self.assertTrue(started.wait(1))
        worker.invalidate()
        release.set()

        self.assertTrue(closed.wait(1))
        deadline = time.monotonic() + 1
        while worker.busy and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertFalse(worker.busy)
        self.assertIsNone(worker.poll())

    def test_capture_exception_is_returned_as_an_error(self):
        worker = play.CanvasCaptureWorker(
            lambda _handle: (_ for _ in ()).throw(OSError("synthetic capture fault"))
        )
        self.assertTrue(worker.request(91))

        deadline = time.monotonic() + 1
        result = None
        while result is None and time.monotonic() < deadline:
            result = worker.poll()
            if result is None:
                time.sleep(0.005)

        self.assertIsNotNone(result)
        self.assertIsNone(result[1])
        self.assertIn("OSError: synthetic capture fault", result[3])
        worker.invalidate()


if __name__ == "__main__":
    unittest.main()
