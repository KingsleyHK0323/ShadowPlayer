"""First-party practice UI lifecycle regressions. OpenAI-Codex."""

from pathlib import Path
from types import SimpleNamespace
import sys
import time
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from PIL import Image, ImageDraw
from shadowplayer_worker import practice_session
from shadowplayer_worker.practice_ui import PracticeRun, PracticeWindow


class _Variable:
    def __init__(self):
        self.value = None

    def set(self, value):
        self.value = value


class _Canvas:
    def __init__(self):
        self.deleted = []

    def delete(self, tag):
        self.deleted.append(tag)


class _Button:
    def __init__(self):
        self.states = []

    def configure(self, **kwargs):
        self.states.append(kwargs)


class _Host:
    def __init__(self):
        self.stopped = False

    def is_alive(self):
        return not self.stopped

    def stop(self):
        self.stopped = True


def _practice_frame():
    image = Image.new("RGB", (480, 300), "black")
    draw = ImageDraw.Draw(image)
    draw.ellipse((31, 9, 49, 27), fill="#ffb756")
    draw.rectangle((208, 268, 272, 279), fill="#87f4ef")
    return image


class PracticeWindowResultTests(unittest.TestCase):
    def make_window(self):
        window = PracticeWindow.__new__(PracticeWindow)
        window._photo = object()
        window._phase = "authorized"
        window._mode = "teach"
        window._group = "training"
        window._index = 0
        window._model_digest = "synthetic-digest"
        window._frame_ready = True
        window._canvas_focused = True
        window._controller_after = None
        window._controller_session = None
        window._controller_value = 0.25
        window._controller_value_at = 100
        window.canvas = _Canvas()
        window.controller_button = _Button()
        window.stop_button = _Button()
        window.result_var = _Variable()
        window.status_var = _Variable()
        window._on_focus_changed = Mock()
        return window

    def test_show_result_releases_frame_and_focus_but_keeps_numeric_result(self):
        window = self.make_window()
        result = SimpleNamespace(
            success=True,
            reason="caught",
            steps=18,
            elapsed_ms=4375,
            distance=4,
            suggestion=0.5,
        )

        self.assertTrue(window.show_result(SimpleNamespace(result=result)))

        self.assertIsNone(window._photo)
        self.assertFalse(window._frame_ready)
        self.assertEqual(window.canvas.deleted, ["all"])
        self.assertFalse(window._canvas_focused)
        window._on_focus_changed.assert_called_once_with(False)
        self.assertEqual(window._phase, "complete")
        self.assertIn("success", window.result_var.value)
        self.assertIn("steps 18", window.result_var.value)
        self.assertIn("elapsed 4375 ms", window.result_var.value)
        self.assertNotIn("object at", window.result_var.value)
        self.assertIn("permission is revoked", window.status_var.value)
        self.assertEqual(window.stop_button.states, [{"state": "disabled"}])

    def test_close_is_idempotent_even_when_close_callback_reenters(self):
        window = PracticeWindow.__new__(PracticeWindow)
        window._phase = "complete"
        window._close_started = False
        window._controller_after = None
        window._controller_session = None
        window._controller_value = None
        window._controller_value_at = None
        window._canvas_focused = True
        window._on_focus_changed = Mock()
        window._stop_controller_session = PracticeWindow._stop_controller_session.__get__(
            window, PracticeWindow,
        )
        window.controller_button = _Button()
        window.canvas = _Canvas()
        window.window = SimpleNamespace(
            winfo_exists=Mock(return_value=True), destroy=Mock(),
        )
        window._on_stop = Mock()
        window._on_close = Mock(side_effect=lambda _closed: window.close())

        self.assertTrue(window.close())
        self.assertFalse(window.close())

        window._on_stop.assert_not_called()
        window._on_close.assert_called_once_with(window)
        window._on_focus_changed.assert_called_once_with(False)
        window.window.destroy.assert_called_once_with()
        self.assertEqual(window.canvas.deleted, ["all"])
        self.assertEqual(window._phase, "closed")

    def test_show_result_without_terminal_result_does_not_mutate_view(self):
        window = self.make_window()

        self.assertFalse(window.show_result(SimpleNamespace(result=None)))

        self.assertIsNotNone(window._photo)
        self.assertTrue(window._frame_ready)
        self.assertTrue(window._canvas_focused)
        self.assertEqual(window.canvas.deleted, [])
        window._on_focus_changed.assert_not_called()
        self.assertIsNone(window.result_var.value)


class PracticeRunCompletionTests(unittest.TestCase):
    def test_terminal_state_is_published_before_child_shutdown(self):
        host = _Host()
        target = object()
        previous = SimpleNamespace(started_at_ms=0, result=None)
        terminal = SimpleNamespace(
            started_at_ms=0,
            result=SimpleNamespace(success=True),
            steps=18,
            outcome=object(),
        )
        observed = []
        run = PracticeRun(
            SimpleNamespace(),
            host_launcher=lambda *_args: host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=lambda _target: None,
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda *_args: True,
            on_status=lambda _text: None,
            on_complete=lambda state: observed.append((state, host.stopped)),
            clock=lambda: 1.0,
        )
        run._phase = "authorized"
        run._authorized.set()
        run._state = previous
        run._mode = "teach"
        run._host = host
        run._target = target

        self.assertTrue(run._complete(terminal, previous=previous))

        self.assertEqual(observed, [(terminal, False)])
        self.assertTrue(host.stopped)
        self.assertIs(run.state, terminal)

    def test_run_launches_and_delivers_its_first_authorized_image_in_memory(self):
        clock_value = [100.0]
        host = _Host()
        target = object()
        frames = []
        shown = []
        completed = []
        run = PracticeRun(
            practice_session,
            host_launcher=lambda *_args: host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=lambda _target: frames.append(_practice_frame()) or frames[-1],
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda image, observation, state: (
                shown.append((image, observation, state)) or True
            ),
            on_status=lambda _text: None,
            on_complete=completed.append,
            clock=lambda: clock_value[0],
            token_factory=lambda _size: "a" * 32,
        )

        self.assertTrue(run.launch(
            mode="teach", group="training", index=0,
            source="manual_keyboard", generation=17,
            round_id=4, base_revision=0,
        ))
        for _ in range(500):
            run.poll()
            if run.phase == "ready":
                break
            time.sleep(0.001)
        self.assertEqual(run.phase, "ready")
        self.assertTrue(run.authorize_first_frame())
        clock_value[0] = 100.249
        self.assertFalse(run.request_frame())
        self.assertEqual(frames, [])
        clock_value[0] = 100.250
        self.assertTrue(run.request_frame())
        for _ in range(500):
            run.poll()
            if shown:
                break
            time.sleep(0.001)

        self.assertEqual(len(shown), 1)
        image, observation, state = shown[0]
        self.assertEqual(observation.generation, 17)
        self.assertEqual(observation.frame_id, 0)
        self.assertEqual((observation.dx, observation.dy), (-200, 255.5))
        self.assertEqual(state.next_frame_id, 0)
        self.assertEqual(state.last_observation.frame_id, 0)
        self.assertFalse(run.needs_frame)
        with self.assertRaises(ValueError):
            image.getpixel((0, 0))

        self.assertTrue(run.stop("stop"))
        self.assertEqual(len(completed), 1)
        self.assertFalse(completed[0].outcome.completed)
        self.assertEqual(completed[0].outcome.reason, "stop")
        self.assertTrue(host.stopped)


if __name__ == "__main__":
    unittest.main()
