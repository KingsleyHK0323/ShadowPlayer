"""Headless checks of the joystick diagnostic controls and permission boundaries."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import joystick_check_ui
from shadowplayer_worker.devices.input_devices import JoystickBinding, JoystickReading
from shadowplayer_worker.devices.joystick_check import describe_reading


class JoystickCheckPanelTests(unittest.TestCase):
    def fake_panel(self):
        panel = joystick_check_ui.JoystickCheckPanel.__new__(joystick_check_ui.JoystickCheckPanel)
        panel.frame = Mock()
        panel.frame.winfo_viewable.return_value = True
        panel.frame.after.return_value = "check-timer"
        panel.frame.after_idle.return_value = "check-reveal"
        panel._reveal_after = None
        panel._dialog = Mock()
        panel._dialog.focus_displayof.return_value = SimpleNamespace(master=panel.frame)
        panel._dialog.grab_current.return_value = panel._dialog
        panel._is_current = Mock(return_value=True)
        panel._selected_sources = Mock(return_value={"Game controller", "Keyboard"})
        panel._read_binding = Mock(return_value=JoystickBinding("Game controller", slot=3))
        panel._selector_sources = ("Game controller",)
        panel.source = Mock()
        panel.source.current.return_value = 0
        panel.start_button = Mock()
        panel.stop_button = Mock()
        panel.status = Mock()
        panel.reading = Mock()
        panel._code = lambda: "en-US"
        panel._run = panel._timer = panel._active_source = None
        panel._status_key = "idle"
        panel._displayed_at = None
        panel._clock = Mock(return_value=1.0)
        panel._traces = []
        return panel

    def test_only_selected_joystick_can_start_with_focus_and_current_dialog(self):
        panel = self.fake_panel()
        with patch.object(joystick_check_ui, "JoystickCheck") as construct:
            panel.source.current.return_value = -1
            panel.start()
            construct.assert_not_called()

            panel.source.current.return_value = 0
            panel._is_current.return_value = False
            panel.start()
            construct.assert_not_called()

            panel._is_current.return_value = True
            panel._dialog.focus_displayof.return_value = None
            panel.start()
            construct.assert_not_called()

            panel._dialog.focus_displayof.return_value = SimpleNamespace(master=panel.frame)
            panel._selected_sources.return_value = {"Keyboard"}
            panel.start()
            construct.assert_not_called()

    def test_explicit_start_only_requests_selected_binding_and_clears_on_focus_loss(self):
        panel = self.fake_panel()
        run = Mock(expired=False)
        run.start.return_value = True
        binding = panel._read_binding.return_value
        sample = describe_reading(binding, JoystickReading((32767,) * 6, 0, axis_available=(True,) * 6))
        run.take_result.side_effect = (None, ("reading", sample))
        with patch.object(joystick_check_ui, "JoystickCheck", return_value=run) as construct:
            panel.start()
            construct.assert_called_once_with(binding, joystick_check_ui.make_joystick_check_backend)
            panel._read_binding.assert_called_once_with("Game controller")
            run.start.assert_called_once_with()
            run.request_reading.assert_called_once_with()
            delay, callback = panel.frame.after.call_args.args
            self.assertGreaterEqual(delay, 100)
            callback()
            self.assertIn("Slot 3", panel.reading.configure.call_args.kwargs["text"])

            panel._dialog.focus_displayof.side_effect = KeyError("native selector popup")
            panel._focus_changed()
            self.assertFalse(panel.active)
            run.stop.assert_called_once_with()
            self.assertEqual([call.args for call in panel.frame.after_cancel.call_args_list],
                             [("check-timer",), ("check-reveal",)])
            panel.reading.configure.assert_called_with(text="")
            callback()
            panel.frame.after_idle.call_args.args[0]()
            self.assertEqual(run.request_reading.call_count, 2)

    def test_panel_width_follows_viewport_and_holder_height_follows_panel(self):
        panel = self.fake_panel()
        panel._viewport = Mock()
        panel._holder = Mock()
        panel._holder.winfo_width.return_value = 1500  # Wide joystick mapping table.
        panel._holder.cget.side_effect = ("1", "235")
        panel._layout_width = None

        for width in (260, 260, 720, 720):
            panel._viewport.winfo_width.return_value = width
            panel._fit_frame_width()
        self.assertEqual([call.kwargs for call in panel.frame.place_configure.call_args_list],
                         [{"width": 260}, {"width": 720}])
        panel._holder.winfo_width.assert_not_called()

        event = SimpleNamespace(widget=panel.frame, height=235)
        panel._fit_holder_height(event)
        panel._fit_holder_height(event)
        panel._holder.configure.assert_called_once_with(height=235)

    # OpenAI-Codex_SourceCode04: drive the one-shot idle callback registered by Start.
    def test_start_reveals_stop_and_first_line_once_in_a_narrow_viewport(self):
        panel = self.fake_panel()
        panel._viewport = viewport = Mock()
        panel._reading_line_height = lambda: 20
        viewport.bbox.return_value = (0, 0, 1400, 600)
        viewport.winfo_width.return_value = 220
        viewport.winfo_height.return_value = 120
        viewport.winfo_rootx.return_value = 200
        viewport.winfo_rooty.return_value = 100
        origin = {"left": 120, "top": 40}
        viewport.canvasx.side_effect = lambda x: x + origin["left"]
        viewport.canvasy.side_effect = lambda y: y + origin["top"]
        viewport.xview_moveto.side_effect = lambda fraction: origin.update(left=1400 * fraction)
        viewport.yview_moveto.side_effect = lambda fraction: origin.update(top=600 * fraction)
        panel.frame.winfo_width.return_value = 220
        panel.frame.winfo_rootx.side_effect = lambda: 200 - origin["left"]
        panel.stop_button.winfo_rooty.side_effect = lambda: 100 + 140 - origin["top"]
        panel.reading.winfo_rooty.side_effect = lambda: 100 + 190 - origin["top"]
        run = Mock(expired=False)
        run.start.return_value = True
        binding = panel._read_binding.return_value
        sample = describe_reading(binding, JoystickReading((32767,) * 6, 0, axis_available=(True,) * 6))
        run.take_result.side_effect = (None, ("reading", sample))

        with patch.object(joystick_check_ui, "JoystickCheck", return_value=run):
            panel.start()
        viewport.xview_moveto.assert_not_called()
        viewport.yview_moveto.assert_not_called()
        reveal, = panel.frame.after_idle.call_args.args
        reveal()
        viewport.xview_moveto.assert_called_once_with(0.0)
        viewport.yview_moveto.assert_called_once_with(90 / 600)
        self.assertIsNone(panel._reveal_after)
        self.assertLessEqual(origin["left"], 0)
        self.assertGreaterEqual(origin["left"] + viewport.winfo_width(), 220)
        self.assertLessEqual(origin["top"], 140)
        self.assertGreaterEqual(origin["top"] + viewport.winfo_height(), 210)
        panel.stop_button.focus_set.assert_called_once_with()

        # Tk has consumed the idle callback. The next reading must respect manual scrolling.
        origin.update(left=120, top=40)
        delay, poll = panel.frame.after.call_args.args
        self.assertGreaterEqual(delay, 100)
        poll()
        self.assertIn("Slot 3", panel.reading.configure.call_args.kwargs["text"])
        self.assertEqual(origin, {"left": 120, "top": 40})
        panel.frame.after_idle.assert_called_once_with(reveal)
        viewport.xview_moveto.assert_called_once()
        viewport.yview_moveto.assert_called_once()
        panel.stop_button.focus_set.assert_called_once_with()

    def test_reveal_geometry_leaves_the_wide_view_unchanged_and_prioritizes_stop_if_too_short(self):
        reveal = joystick_check_ui._reveal_origin
        self.assertEqual(reveal(0, 700, 0, 720), 0)
        self.assertEqual(reveal(140, 210, 20, 200), 20)
        self.assertEqual(reveal(140, 210, 120, 50), 140)

    def test_mutating_a_draft_stops_the_run_without_restart(self):
        panel = self.fake_panel()
        run = Mock(expired=False)
        run.start.return_value = True
        run.take_result.return_value = None
        variable = Mock()
        variable.trace_add.return_value = "draft-trace"
        panel.watch((variable,))
        with patch.object(joystick_check_ui, "JoystickCheck", return_value=run):
            panel.start()
            _, notify_change = variable.trace_add.call_args.args
            notify_change()
            self.assertFalse(panel.active)
            run.stop.assert_called_once_with()
            panel.reading.configure.assert_called_with(text="")
        panel._destroyed(SimpleNamespace(widget=panel.frame))
        variable.trace_remove.assert_called_once_with("write", "draft-trace")

    def test_timeout_and_disconnect_clear_visible_readings(self):
        for expired, result, message in (
            (True, None, "The 15-second test ended."),
            (False, ("unavailable", None), "The slot is unavailable or disconnected."),
        ):
            with self.subTest(expired=expired):
                panel = self.fake_panel()
                run = Mock(expired=expired)
                run.take_result.return_value = result
                panel._run = run
                panel._tick(run)
                self.assertFalse(panel.active)
                run.stop.assert_called_once_with()
                panel.reading.configure.assert_called_with(text="")
                panel.status.configure.assert_called_with(text=message)
                panel.frame.after.assert_not_called()

    def test_stalled_read_does_not_leave_a_stale_value_visible(self):
        panel = self.fake_panel()
        panel._displayed_at = 1.0
        panel._clock.return_value = 1.21
        run = Mock(expired=False)
        run.take_result.return_value = None
        panel._run = run
        panel._active_source = "Game controller"
        panel._tick(run)
        panel.reading.configure.assert_called_once_with(text="")
        self.assertIsNone(panel._displayed_at)
        self.assertTrue(panel.active)

    def test_locale_renders_unknown_button_and_confirmed_zero_distinctly(self):
        binding = JoystickBinding("Game controller")
        sample = describe_reading(binding, JoystickReading((32767,) * 6, 0, axis_available=(True,) * 6))
        for code, unknown in (
            ("en-US", "Unknown"), ("en-GB", "Unknown"), ("zh-HK", "未知"),
            ("zh-TW", "未知"), ("zh-CN", "未知"),
        ):
            with self.subTest(code=code):
                text = joystick_check_ui.format_joystick_check(binding.source, sample, code)
                self.assertIn(unknown, text)
                self.assertIn("32767 →", text)
                self.assertTrue(any(line.endswith(" 0") for line in text.splitlines()))


# Signature: OpenAI-Codex_SourceCode04
