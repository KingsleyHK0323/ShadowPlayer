"""Offline checks for Game Monitor guidance and capture confirmation.

OpenAI-Codex_SourceCode01
"""

import ast
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import monitor_ui


# Signature: OpenAI-Codex_SourceCode05


class MonitorPresentationTests(unittest.TestCase):
    def test_scope_states_do_not_imply_capture_for_unknown_combinations(self):
        cases = (
            (None, False, False, "none"),
            ("selected_window", True, True, "live"),
            ("selected_window", False, True, "paused"),
            ("one_shot_region", False, True, "region"),
            ("one_shot_region", True, True, "unknown"),
            ("selected_window", False, False, "unknown"),
            (None, False, True, "unknown"),
            ("other", False, False, "unknown"),
        )
        for mode, running, retained, expected in cases:
            with self.subTest(mode=mode, running=running, retained=retained):
                self.assertEqual(
                    monitor_ui.guide_state(mode=mode, running=running, retained=retained),
                    expected,
                )

    def test_badges_match_verified_scope_states(self):
        cases = (
            (None, False, False, "badge_stopped"),
            ("selected_window", True, True, "badge_live"),
            ("selected_window", False, True, "badge_paused"),
            ("one_shot_region", False, True, "badge_region"),
            ("one_shot_region", True, True, "badge_unknown"),
            ("selected_window", False, False, "badge_unknown"),
        )
        for mode, running, retained, expected in cases:
            with self.subTest(mode=mode, running=running, retained=retained):
                key = monitor_ui.badge_key(mode=mode, running=running, retained=retained)
                self.assertEqual(key, expected)
                for code in monitor_ui._CODES:
                    self.assertTrue(monitor_ui.text(key, code))


    # OpenAI-Codex_SourceCode04
    def test_no_scope_badge_says_capture_is_unauthorized_in_five_languages(self):
        key = monitor_ui.badge_key(mode=None, running=False, retained=False)
        self.assertEqual(key, "badge_stopped")
        expected = (
            "●  No capture authorized", "●  No capture authorised",
            "●  未授權擷取", "●  未授權擷取", "●  未授权捕获",
        )
        for code, label in zip(monitor_ui._CODES, expected):
            with self.subTest(code=code):
                self.assertEqual(monitor_ui.text(key, code), label)

    def test_all_languages_have_copy_and_matching_prompt_fields(self):
        from string import Formatter

        formatter = Formatter()
        for key, translations in monitor_ui._COPY.items():
            self.assertEqual(len(translations), len(monitor_ui._CODES), key)
            fields = [
                sorted(field for _, field, _, _ in formatter.parse(value) if field is not None)
                for value in translations
            ]
            self.assertTrue(all(value == fields[0] for value in fields), key)
            for code in monitor_ui._CODES:
                self.assertTrue(monitor_ui.text(key, code, "Window", 42))

    # OpenAI-Codex_SourceCode05: local capture does not authorize AI requests.
    def test_vision_consent_hint_has_optional_masks_and_separate_confirmation_in_five_languages(self):
        from shadowplayer_worker.app import display_language as language
        from shadowplayer_worker.providers import AI_ASSIST_AVAILABLE

        self.assertIs(AI_ASSIST_AVAILABLE, False)
        cases = (
            (
                "en-US",
                "AI assist · Coming soon",
                "Review the retained frame locally. Masks are optional. AI assist is unavailable. No local or cloud model requests are sent.",
                "AI assist is unavailable. No local or cloud model requests are sent.",
            ),
            (
                "en-GB",
                "AI assist · Coming soon",
                "Review the retained frame locally. Masks are optional. AI assist is unavailable. No local or cloud model requests are sent.",
                "AI assist is unavailable. No local or cloud model requests are sent.",
            ),
            (
                "zh-HK",
                "AI 輔助 · 即將推出",
                "請在本機檢視保留的畫格。遮罩為選用。AI 輔助尚未開放，不會傳送本機或雲端模型要求。",
                "AI 輔助尚未開放，不會傳送本機或雲端模型要求。",
            ),
            (
                "zh-TW",
                "AI 輔助 · 即將推出",
                "請在本機檢視保留的影格。遮罩為選用。AI 輔助尚未開放，不會傳送本機或雲端模型請求。",
                "AI 輔助尚未開放，不會傳送本機或雲端模型請求。",
            ),
            (
                "zh-CN",
                "AI 辅助 · 即将推出",
                "请在本地检查保留的画面。遮罩为可选。AI 辅助暂未开放，不会发送本地或云端模型请求。",
                "AI 辅助暂未开放，不会发送本地或云端模型请求。",
            ),
        )
        for code, label, hint, status in cases:
            with self.subTest(code=code):
                self.assertEqual(language.text("AI assist · Coming soon", code), label)
                self.assertEqual(monitor_ui.text("vision_consent_hint", code), hint)
                self.assertEqual(monitor_ui.text("ai", code), status)
                self.assertTrue(hint.endswith(status))

    # OpenAI-Codex_SourceCode05: capture confirmations remain separate and default to cancel.
    def test_capture_confirmations_are_independent_in_five_languages(self):
        parent = object()
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            for decision in (False, True):
                with self.subTest(code=code, decision=decision):
                    window_box = Mock(spec=["askokcancel"])
                    region_box = Mock(spec=["askokcancel"])
                    window_box.askokcancel.return_value = decision
                    region_box.askokcancel.return_value = decision
                    self.assertIs(monitor_ui.confirm_window(
                        window_box, parent, "Sample window", 42, code), decision)
                    region_box.askokcancel.assert_not_called()
                    self.assertIs(monitor_ui.confirm_region(region_box, parent, code), decision)
                    window_box.askokcancel.assert_called_once_with(
                        monitor_ui.text("window_title", code),
                        monitor_ui.text("window_prompt", code, "Sample window", 42),
                        parent=parent, default="cancel", icon="warning",
                    )
                    region_box.askokcancel.assert_called_once_with(
                        monitor_ui.text("region_title", code),
                        monitor_ui.text("region_prompt", code),
                        parent=parent, default="cancel", icon="warning",
                    )

    def test_window_confirmation_is_bounded_and_defaults_to_cancel(self):
        box = Mock()
        parent = object()
        box.askokcancel.return_value = False
        self.assertFalse(monitor_ui.confirm_window(box, parent, " Test\nWindow " + "x" * 100, 42, "en-US"))
        args, kwargs = box.askokcancel.call_args
        self.assertIn("Test Window", args[1])
        self.assertIn("PID 42", args[1])
        self.assertNotIn("\nWindow", args[1])
        self.assertEqual(kwargs["default"], "cancel")
        self.assertIs(kwargs["parent"], parent)
        box.reset_mock()
        for title, pid in ((None, 42), ("", 42), ("Window", True), ("Window", 0)):
            self.assertFalse(monitor_ui.confirm_window(box, parent, title, pid, "en-US"))
        box.askokcancel.assert_not_called()

    def test_region_confirmation_is_independent_and_cancelled_by_default(self):
        box = Mock()
        box.askokcancel.return_value = None
        self.assertFalse(monitor_ui.confirm_region(box, object(), "zh-HK"))
        self.assertEqual(box.askokcancel.call_args.kwargs["default"], "cancel")
        box.askokcancel.return_value = True
        self.assertTrue(monitor_ui.confirm_region(box, object(), "zh-TW"))

    def test_guide_exposes_only_the_relevant_repair_action(self):
        ttk = SimpleNamespace(**{
            name: Mock(side_effect=lambda *a, **k: Mock())
            for name in ("LabelFrame", "Label", "Button")
        })
        guide = monitor_ui.MonitorGuide(
            ttk, object(), "en-US", choose_window=Mock(),
            refresh_windows=Mock(), review_window=Mock(),
        )
        for widget in guide.focus_widgets:
            widget.reset_mock()
        guide.update("zh-HK", mode=None, running=False, retained=False,
                     has_windows=True, selected=True)
        guide.review.pack.assert_called_once()
        guide.choose.pack.assert_not_called()
        guide.refresh.pack.assert_not_called()
        for widget in guide.focus_widgets:
            widget.reset_mock()
        guide.update("en-US", mode="one_shot_region", running=False, retained=True,
                     has_windows=True, selected=True)
        for widget in guide.focus_widgets:
            widget.pack.assert_not_called()
        guide.update("en-US", mode=None, running=False, retained=False,
                     has_windows=True, selected=False)
        guide.status.configure.assert_called_with(text=monitor_ui.text("revoked", "en-US"))

    def test_guide_keeps_focused_action_packed_until_state_changes(self):
        ttk = SimpleNamespace(**{
            name: Mock(side_effect=lambda *a, **k: Mock())
            for name in ("LabelFrame", "Label", "Button")
        })
        guide = monitor_ui.MonitorGuide(
            ttk, object(), "en-US", choose_window=Mock(),
            refresh_windows=Mock(), review_window=Mock(),
        )
        guide.update("en-US", mode=None, running=False, retained=False,
                     has_windows=True, selected=True)
        for widget in guide.focus_widgets:
            widget.reset_mock()
        guide.update("zh-TW", mode=None, running=False, retained=False,
                     has_windows=True, selected=True)
        for widget in guide.focus_widgets:
            widget.pack.assert_not_called()
            widget.pack_forget.assert_not_called()
            widget.focus_set.assert_not_called()
        guide.review.configure.assert_called_with(text=monitor_ui.text("review", "zh-TW"))
        guide.update("zh-TW", mode="selected_window", running=True, retained=True,
                     has_windows=True, selected=True)
        guide.review.pack_forget.assert_called_once()
        guide.update("zh-TW", mode="selected_window", running=True, retained=True,
                     has_windows=True, selected=True)
        guide.review.pack_forget.assert_called_once()

    # OpenAI-Codex_SourceCode04
    def _focus_guide(self):
        ttk = SimpleNamespace(**{
            name: Mock(side_effect=lambda *a, **k: Mock())
            for name in ("LabelFrame", "Label", "Button")
        })
        callbacks = {name: Mock() for name in ("choose_window", "refresh_windows", "review_window")}
        guide = monitor_ui.MonitorGuide(ttk, object(), "en-US", **callbacks)
        self.addCleanup(self._assert_no_guide_actions_invoked, guide, callbacks)
        return guide

    def _assert_no_guide_actions_invoked(self, guide, callbacks):
        for callback in callbacks.values():
            callback.assert_not_called()
        for widget in guide.focus_widgets:
            widget.invoke.assert_not_called()

    def test_keyboard_focus_follows_refresh_choose_and_review(self):
        guide = self._focus_guide()
        guide.frame.grab_current.return_value = None
        for previous, replacement, selected in (
            (guide.refresh, guide.choose, False), (guide.choose, guide.review, True),
        ):
            with self.subTest(selected=selected):
                previous.winfo_viewable.return_value = 1
                guide.frame.focus_displayof.return_value = previous

                def move_focus():
                    # The replacement has been packed but the old button still owns focus.
                    replacement.pack.assert_called_once()
                    previous.pack_forget.assert_not_called()
                    guide.frame.focus_displayof.return_value = replacement

                replacement.focus_set.side_effect = move_focus
                guide.update("en-US", mode=None, running=False, retained=False,
                             has_windows=True, selected=selected)
                replacement.focus_set.assert_called_once_with()
                previous.pack_forget.assert_called_once_with()
                self.assertIs(guide.frame.focus_displayof(), replacement)

    def test_capture_failure_moves_focused_review_to_refresh_and_clears_without_running_actions(self):
        guide = self._focus_guide()
        guide.frame.grab_current.return_value = None
        scope = dict(mode=None, running=False, retained=False, has_windows=True, selected=True)
        guide.update("en-US", **scope)
        guide.review.winfo_viewable.return_value = 1
        guide.frame.focus_displayof.return_value = guide.review
        guide.refresh.reset_mock()

        guide.update("en-US", recovery="capture_failed", **scope)
        guide.status.configure.assert_called_with(
            text="This window could not be captured. Refresh the window list or choose another window.",
        )
        self.assertIs(guide._shown_widget, guide.refresh)
        guide.refresh.pack.assert_called_once()
        guide.refresh.focus_set.assert_called_once_with()
        guide.review.pack_forget.assert_called_once_with()

        for code, expected in (
            ("en-GB", "Refresh the window list"),
            ("zh-HK", "重新整理視窗清單"),
            ("zh-TW", "選取其他視窗"),
            ("zh-CN", "刷新窗口列表"),
        ):
            with self.subTest(code=code):
                guide.update(code, recovery="capture_failed", **scope)
                copy = monitor_ui.text("capture_failed", code)
                self.assertIn(expected, copy)
                guide.status.configure.assert_called_with(text=copy)
        guide.refresh.pack.assert_called_once()
        guide.refresh.focus_set.assert_called_once_with()

        guide.update("en-US", mode=None, running=False, retained=False,
                     has_windows=True, selected=False)
        guide.status.configure.assert_called_with(text=monitor_ui.text("none", "en-US"))
        self.assertIs(guide._shown_widget, guide.choose)
        guide.refresh.pack_forget.assert_called_once_with()
        guide.update("en-US", recovery=None, **scope)
        self.assertIs(guide._shown_widget, guide.review)
        guide.status.configure.assert_called_with(text=monitor_ui.text("none", "en-US"))

    def test_capture_recovery_requires_a_selected_unretained_idle_source_and_a_fixed_reason(self):
        for mode, running, retained, has_windows, selected, expected in (
            ("selected_window", True, True, True, True, "live"),
            ("selected_window", False, True, True, True, "paused"),
            ("selected_window", False, False, True, True, "unknown"),
            ("one_shot_region", False, True, True, True, "region"),
            (None, True, False, True, True, "unknown"),
            (None, False, True, True, True, "unknown"),
            (None, False, False, False, False, "none"),
            (None, False, False, True, False, "none"),
        ):
            with self.subTest(mode=mode, running=running, retained=retained, selected=selected):
                guide = self._focus_guide()
                guide.update("en-US", mode=mode, running=running, retained=retained,
                             has_windows=has_windows, selected=selected, recovery="capture_failed")
                guide.status.configure.assert_called_with(text=monitor_ui.text(expected, "en-US"))
                if expected != "none":
                    self.assertIsNone(guide._shown_widget)
        guide = self._focus_guide()
        for reason in (None, True, "unrecognized reason", {"reason": "capture_failed"}):
            with self.subTest(reason=reason):
                guide.update("en-US", mode=None, running=False, retained=False,
                             has_windows=True, selected=True, recovery=reason)
                guide.status.configure.assert_called_with(text=monitor_ui.text("none", "en-US"))
                self.assertIs(guide._shown_widget, guide.review)

    def test_background_modal_and_changed_focus_do_not_handoff(self):
        for condition in ("no_focus", "another_widget", "hidden_page", "modal_focus", "modal_grab",
                          "focus_changes_during_copy", "focus_changes_during_pack", "page_changes_during_pack",
                          "modal_opens_during_pack", "focus_gained_during_pack", "focus_query_unavailable"):
            with self.subTest(condition=condition):
                guide = self._focus_guide()
                previous, replacement = guide.refresh, guide.choose
                previous.winfo_viewable.return_value = 1
                guide.frame.grab_current.return_value = None
                guide.frame.focus_displayof.return_value = previous
                other = object()

                def move_away(*_args, **_kwargs):
                    guide.frame.focus_displayof.return_value = other

                def hide_page(*_args, **_kwargs):
                    previous.winfo_viewable.return_value = 0

                if condition == "no_focus":
                    guide.frame.focus_displayof.return_value = None
                elif condition in ("another_widget", "modal_focus"):
                    guide.frame.focus_displayof.return_value = other
                elif condition == "hidden_page":
                    hide_page()
                elif condition == "modal_grab":
                    guide.frame.grab_current.return_value = other
                elif condition == "focus_changes_during_copy":
                    guide.status.configure.side_effect = move_away
                elif condition == "focus_changes_during_pack":
                    replacement.pack.side_effect = move_away
                elif condition == "page_changes_during_pack":
                    replacement.pack.side_effect = hide_page
                elif condition == "modal_opens_during_pack":
                    replacement.pack.side_effect = lambda **_kwargs: setattr(
                        guide.frame.grab_current, "return_value", other,
                    )
                elif condition == "focus_gained_during_pack":
                    guide.frame.focus_displayof.return_value = None
                    replacement.pack.side_effect = lambda **_kwargs: setattr(
                        guide.frame.focus_displayof, "return_value", previous,
                    )
                else:
                    guide.frame.focus_displayof.side_effect = KeyError("stale Tk peer")

                guide.update("en-US", mode=None, running=False, retained=False,
                             has_windows=True, selected=False)
                previous.pack_forget.assert_called_once_with()
                replacement.pack.assert_called_once()
                for widget in guide.focus_widgets:
                    widget.focus_set.assert_not_called()

    def test_empty_target_list_and_authorized_scope_do_not_handoff(self):
        guide = self._focus_guide()
        guide.frame.grab_current.return_value = None
        guide.update("en-US", mode=None, running=False, retained=False, has_windows=True, selected=True)
        guide.review.winfo_viewable.return_value = 1
        guide.frame.focus_displayof.return_value = guide.review
        guide.update("en-US", mode=None, running=False, retained=False, has_windows=False, selected=False)
        guide.review.pack_forget.assert_called_once_with()
        self.assertIs(guide._shown_widget, guide.refresh)

        guide.refresh.winfo_viewable.return_value = 1
        guide.frame.focus_displayof.return_value = guide.refresh
        guide.update("en-US", mode="selected_window", running=True, retained=True,
                     has_windows=True, selected=True)
        self.assertIsNone(guide._shown_widget)
        for widget in guide.focus_widgets:
            widget.focus_set.assert_not_called()

    def test_advanced_section_only_expands_presentation(self):
        ttk = SimpleNamespace(**{
            name: Mock(side_effect=lambda *a, **k: Mock())
            for name in ("Frame", "Button", "Label")
        })
        section = monitor_ui.CollapsibleSection(ttk, object(), "en-US")
        self.assertFalse(section.open)
        section.body.pack.assert_not_called()
        section._toggle()
        self.assertTrue(section.open)
        section.body.pack.assert_called_once()
        section.refresh("zh-CN")
        section.toggle.configure.assert_called_with(text=monitor_ui.text("tools_close", "zh-CN"))
        section._toggle()
        self.assertFalse(section.open)
        section.body.pack_forget.assert_called_once()


# OpenAI-Codex_SourceCode03
class _RoundedCanvas:
    """Model Tk 8.6 moveto, nearest-increment rounding, and confinement."""

    def __init__(self, origin, size, region, increments, inset=0):
        self.origin = list(origin)
        self.size = size
        self.region = region
        self.increments = increments
        self.inset = inset
        self.mapped = True
        self.moves = []
        self.options = {
            "scrollregion": " ".join(map(str, region)),
            "highlightthickness": str(inset),
            "borderwidth": "0",
            "xscrollincrement": str(increments[0]),
            "yscrollincrement": str(increments[1]),
        }
        self.tk = SimpleNamespace(splitlist=str.split)

    def cget(self, option):
        return self.options[option]

    def winfo_pixels(self, value):
        return int(value)

    def winfo_ismapped(self):
        return self.mapped

    def winfo_width(self):
        return self.size[0]

    def winfo_height(self):
        return self.size[1]

    def winfo_rootx(self):
        return -960

    def winfo_rooty(self):
        return 43

    def canvasx(self, x):
        return float(self.origin[0] - self.inset + x)

    def canvasy(self, y):
        return float(self.origin[1] - self.inset + y)

    def _moveto(self, axis, fraction):
        left, right = self.region[axis], self.region[axis + 2]
        visible_size = self.size[axis] - 2 * self.inset
        increment = self.increments[axis]
        position = left + int(fraction * (right - left) + 0.5)
        if increment:
            if position >= self.inset:
                position = ((position + increment // 2) // increment) * increment
            else:
                position = -int((-position + increment // 2) / increment) * increment
        if position < left and position + visible_size < right:
            shift = min(left - position, right - position - visible_size)
            position += shift - shift % max(1, increment)
        elif position > left and position + visible_size > right:
            shift = min(position - left, position + visible_size - right)
            position -= shift - shift % max(1, increment)
        self.origin[axis] = position
        self.moves.append(axis)

    def xview_moveto(self, fraction):
        self._moveto(0, fraction)

    def yview_moveto(self, fraction):
        self._moveto(1, fraction)


class MonitorFocusRevealTests(unittest.TestCase):
    def _reveal(self, canvas, bounds, *, mapped=True):
        x, y, width, height = bounds
        widget = SimpleNamespace(
            bind=Mock(), winfo_ismapped=lambda: mapped,
            winfo_width=lambda: width, winfo_height=lambda: height,
            winfo_rootx=lambda: canvas.winfo_rootx() + x - canvas.canvasx(0),
            winfo_rooty=lambda: canvas.winfo_rooty() + y - canvas.canvasy(0),
        )
        monitor_ui.bind_reveal(widget, canvas)
        (event, callback), options = widget.bind.call_args
        self.assertEqual((event, options), ("<FocusIn>", {"add": "+"}))
        callback(SimpleNamespace(widget=widget))

    def test_reveals_from_both_directions_with_tk_rounding(self):
        cases = (
            ((0, 0), (902, 365, 120, 61), (480, 288), [0, 1]),
            ((1008, 480), (902, 365, 120, 61), (888, 360), [0, 1]),
            ((888, 360), (902, 365, 120, 61), (888, 360), []),
            ((0, 0), (0, 0, 560, 160), (0, 0), []),
        )
        for origin, bounds, expected, moves in cases:
            with self.subTest(origin=origin, bounds=bounds):
                canvas = _RoundedCanvas(origin, (560, 160), (0, 0, 1500, 900), (24, 24))
                self._reveal(canvas, bounds)
                self.assertEqual(tuple(canvas.origin), expected)
                self.assertEqual(canvas.moves, moves)
                x, y, width, height = bounds
                self.assertLessEqual(canvas.origin[0], x)
                self.assertGreaterEqual(canvas.origin[0] + 560, x + width)
                self.assertLessEqual(canvas.origin[1], y)
                self.assertGreaterEqual(canvas.origin[1] + 160, y + height)

    def test_maximizes_visibility_when_full_reveal_is_impossible(self):
        oversized = _RoundedCanvas((0, 0), (560, 160), (0, 0, 1800, 900), (24, 24))
        bounds = (902, 365, 600, 200)
        self._reveal(oversized, bounds)
        self.assertEqual(tuple(oversized.origin), (912, 384))
        self._reveal(oversized, bounds)
        self.assertEqual(oversized.moves, [0, 1])

        # A 555-pixel button nominally fits, but neither neighboring origin
        # fits its full rectangle. Prefer nine clipped pixels over ten.
        grid_limited = _RoundedCanvas((912, 0), (560, 160), (0, 0, 1500, 900), (24, 24))
        self._reveal(grid_limited, (902, 30, 555, 20))
        self.assertEqual(tuple(grid_limited.origin), (888, 0))
        self.assertEqual(grid_limited.moves, [0])

    def test_reaches_non_aligned_scrollregion_edges(self):
        canvas = _RoundedCanvas((24, 0), (560, 160), (5, 0, 1500, 900), (24, 24))
        self._reveal(canvas, (5, 30, 20, 20))
        self.assertEqual(tuple(canvas.origin), (0, 0))
        self._reveal(canvas, (1480, 30, 20, 20))
        self.assertEqual(tuple(canvas.origin), (960, 0))
        self.assertGreaterEqual(canvas.origin[0] + 560, 1500)
        self.assertEqual(canvas.moves, [0, 0])

    def test_uses_interior_dimensions_and_the_configured_increment_per_axis(self):
        canvas = _RoundedCanvas((0, 0), (206, 166), (0, 0, 1500, 900), (24, 0), inset=3)
        self._reveal(canvas, (208, 177, 50, 22))
        self.assertEqual(tuple(canvas.origin), (72, 39))
        self.assertEqual(canvas.moves, [0, 1])

    def test_skips_unmapped_or_invalid_geometry_without_writing_scroll_state(self):
        for condition in ("widget_unmapped", "canvas_unmapped", "empty_region", "tiny_view", "destroyed"):
            with self.subTest(condition=condition):
                canvas = _RoundedCanvas((0, 0), (560, 160), (0, 0, 1500, 900), (24, 24))
                if condition == "canvas_unmapped":
                    canvas.mapped = False
                elif condition == "empty_region":
                    canvas.options["scrollregion"] = ""
                elif condition == "tiny_view":
                    canvas.size = (1, 160)
                elif condition == "destroyed":
                    canvas.cget = Mock(side_effect=RuntimeError("stale widget"))
                self._reveal(canvas, (902, 365, 120, 61), mapped=condition != "widget_unmapped")
                self.assertEqual(canvas.moves, [])


# OpenAI-Codex_SourceCode05
class MonitorReviewScrollRegionTests(unittest.TestCase):
    def setUp(self):
        self.queue = {}
        self.bounds = (0, 0, 240, 420)
        self.canvas = Mock()
        self.canvas.coords.return_value = (0, 0)
        self.canvas.winfo_exists.return_value = 1
        self.canvas.winfo_pixels.side_effect = int
        self.canvas.tk.splitlist.side_effect = tuple
        self.canvas.cget.side_effect = lambda _key: self.bounds
        self.canvas.configure.side_effect = lambda *, scrollregion: setattr(self, "bounds", scrollregion)
        self.canvas.yview.return_value = (0.35, 0.85)
        self.canvas.itemcget.side_effect = lambda _item, key: {
            "width": "240", "height": "0", "window": str(self.body),
        }[key]
        self.canvas.after_idle.side_effect = self.queue_idle
        self.canvas.after_cancel.side_effect = self.queue.pop
        self.body = Mock()
        self.body.winfo_exists.return_value = 1
        self.body.winfo_reqheight.return_value = 420
        self.body.winfo_viewable.return_value = 0
        self.body.winfo_height.return_value = 420  # No Configure while off-screen.
        self.panel = SimpleNamespace(master=SimpleNamespace(master=self.body))
        self.request = monitor_ui.bind_review_scrollregion(self.canvas, self.body, 7)
        self.run_idle()

    def queue_idle(self, callback):
        token = object()
        self.queue[token] = callback
        return token

    def run_idle(self):
        token = next(iter(self.queue))
        self.queue.pop(token)()

    def test_offscreen_shrink_uses_the_late_request_and_coalesces_layout_notifications(self):
        monitor_ui.request_review_scrollregion(self.panel)
        monitor_ui.request_review_scrollregion(self.panel)
        self.assertEqual(len(self.queue), 1)
        self.run_idle()  # The parent still requests the old extent on the first turn.
        self.canvas.configure.assert_not_called()
        self.body.winfo_reqheight.return_value = 220
        self.run_idle()
        self.canvas.configure.assert_called_once_with(scrollregion=(0, 0, 240, 220))
        self.assertEqual(self.bounds, (0, 0, 240, 220))
        for _ in range(3):
            self.run_idle()
        self.assertFalse(self.queue)
        self.body.winfo_height.assert_not_called()
        self.canvas.yview_moveto.assert_not_called()
        self.canvas.xview_moveto.assert_not_called()
        self.canvas.focus_set.assert_not_called()

    def test_only_a_view_already_at_the_bottom_keeps_its_trailing_edge(self):
        self.canvas.yview.side_effect = [(0.5, 1.0), (0.4, 0.8)]
        self.body.winfo_reqheight.return_value = 480
        self.request()
        self.run_idle()
        self.canvas.configure.assert_called_once_with(scrollregion=(0, 0, 240, 480))
        self.canvas.yview_moveto.assert_called_once_with(1.0)

    def test_removing_owned_content_cancels_the_pending_work_and_late_callback(self):
        monitor_ui.request_review_scrollregion(self.panel)
        token, late = next(iter(self.queue.items()))
        destroy = next(call.args[1] for call in self.body.bind.call_args_list if call.args[0] == "<Destroy>")
        destroy(SimpleNamespace(widget=self.body))
        self.canvas.after_cancel.assert_called_once_with(token)
        self.assertFalse(self.queue)
        late()
        monitor_ui.request_review_scrollregion(self.panel)
        self.assertFalse(self.queue)
        self.canvas.configure.assert_not_called()


class ScopeConfirmationCallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = (Path(__file__).resolve().parents[3] / "src" / "python" /
                "shadowplayer_worker" / "app" / "scope_preview.py")
        tree = ast.parse(path.read_text(encoding="utf-8"))
        cls.functions = {}
        for name in ("confirm_monitor_window", "confirm_monitor_region"):
            nodes = [node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef) and node.name == name]
            if len(nodes) != 1:
                raise AssertionError("Expected one monitor confirmation callback")
            cls.functions[name] = compile(
                ast.Module(body=nodes, type_ignores=[]), "<monitor callback>", "exec",
            )

    def _context(self):
        selected = SimpleNamespace(title="Synthetic window", pid=42)
        box = Mock()
        box.askokcancel.return_value = True
        picker = Mock()
        picker.current.return_value = 0
        return {
            "monitor_ui": monitor_ui, "messagebox": box, "root": object(),
            "language": SimpleNamespace(current=lambda: "en-US"),
            "active_page": "monitor", "ui_test_screen2": False,
            "picker": picker, "items": [selected], "visual_scope_generation": 7,
            "status": Mock(), "allow": Mock(), "region": Mock(),
            "sys": SimpleNamespace(platform="linux"),
            "api": SimpleNamespace(region_available=Mock(return_value=True)),
            "target": None, "source_label": None, "visual_scope_mode": None,
        }

    def _callback(self, name, context):
        exec(self.functions[name], context)
        return context[name]

    def test_window_requires_confirmation_and_current_selection(self):
        for outcome in ("confirmed", "cancelled", "changed", "replaced", "page"):
            with self.subTest(outcome=outcome):
                context = self._context()

                def decide(*_args, **_kwargs):
                    if outcome == "changed":
                        context["visual_scope_generation"] += 1
                    elif outcome == "replaced":
                        context["items"][0] = SimpleNamespace(title="Synthetic window", pid=42)
                    elif outcome == "page":
                        context["active_page"] = "home"
                    return outcome != "cancelled"

                context["messagebox"].askokcancel.side_effect = decide
                self._callback("confirm_monitor_window", context)()
                self.assertEqual(context["allow"].call_count, int(outcome == "confirmed"))

    def test_region_rechecks_scope_and_rejects_unavailable_backend(self):
        for outcome in ("confirmed", "cancelled", "changed", "unavailable"):
            with self.subTest(outcome=outcome):
                context = self._context()
                if outcome == "unavailable":
                    context["api"].region_available.return_value = False

                def decide(*_args, **_kwargs):
                    if outcome == "changed":
                        context["visual_scope_generation"] += 1
                    return outcome != "cancelled"

                context["messagebox"].askokcancel.side_effect = decide
                self._callback("confirm_monitor_region", context)()
                self.assertEqual(context["region"].call_count, int(outcome == "confirmed"))
                if outcome == "unavailable":
                    context["messagebox"].askokcancel.assert_not_called()
                    context["messagebox"].showinfo.assert_called_once()


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_SourceCode01
