"""Headless tests for the located action panel. OpenAI-Codex_SourceCode05."""

from pathlib import Path
from string import Formatter
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import located_action_panel as panel_ui
from shadowplayer_worker.app.located_action_review import LocatedActionResult


class _Widget:
    """Track grid, ttk state and focus without creating a Tcl interpreter."""

    def __init__(self, parent=None, **options):
        self.master = parent
        self.root = self if parent is None else parent.root
        self.options = options
        self.options.setdefault("style", "")
        self.flags = set()
        self.bindings = {}
        self.managed = False
        self.grid_options = {}
        self.grid_calls = 0
        self.focus_calls = 0
        if parent is None:
            self.focused = None
            self.grabbed = None
            self.tk = SimpleNamespace(call=self._font_call)
        else:
            self.tk = self.root.tk

    @staticmethod
    def _font_call(command, operation, font, text):
        assert (command, operation, font) == ("font", "measure", "TkDefaultFont")
        return len(text) * 8

    def bind(self, event, callback, *, add=None):
        self.bindings[event] = callback

    def resize(self, width):
        self.bindings["<Configure>"](SimpleNamespace(widget=self, width=width))

    def cget(self, option):
        return self.options.get(option, "")

    def configure(self, **options):
        self.options.update(options)

    def columnconfigure(self, *_args, **_options):
        pass

    def grid(self, **options):
        self.grid_calls += 1
        self.grid_options.update(options)
        self.managed = True

    def grid_remove(self):
        self.managed = False

    def winfo_manager(self):
        return "grid" if self.managed else ""

    def winfo_exists(self):
        return 1

    def winfo_viewable(self):
        return self.master is None or self.managed and self.master.winfo_viewable()

    def winfo_class(self):
        return "TButton"

    def winfo_reqwidth(self):
        return max(map(len, self.cget("text").split("\n"))) * 8 + 16

    def winfo_toplevel(self):
        return self.root

    def focus_displayof(self):
        return self.root.focused

    def grab_current(self):
        return self.root.grabbed

    def focus_set(self):
        self.root.focused = self
        self.focus_calls += 1

    def state(self, changes=()):
        for flag in changes:
            if flag.startswith("!"):
                self.flags.discard(flag[1:])
            else:
                self.flags.add(flag)
        return self.flags

    def invoke(self):
        if "disabled" not in self.flags:
            self.options["command"]()


class LocatedActionPanelTests(unittest.TestCase):
    def setUp(self):
        ttk = SimpleNamespace(
            Frame=_Widget, Label=_Widget, Button=_Widget,
            Style=lambda _parent: SimpleNamespace(lookup=lambda *_args: "TkDefaultFont"),
        )
        self.enterContext(patch.object(panel_ui, "ttk", ttk))
        self.root = _Widget()
        self.review = Mock(return_value=True)
        self.cancel = Mock()
        self.reveal = Mock()
        self.panel = self.make_panel()

    def make_panel(self, locale="en-US"):
        panel = panel_ui.LocatedActionPanel(
            self.root, locale=lambda: locale, on_review=self.review, on_cancel=self.cancel,
            on_reveal=self.reveal,
        )
        panel.frame.grid(row=6, column=0, sticky="ew")
        return panel

    def expand(self):
        self.panel.set_available(True)
        self.panel.toggle.invoke()

    def test_only_explicit_source_starts_and_repeated_available_preserves_review(self):
        self.panel.toggle.invoke()
        self.panel.source_buttons["keyboard"].invoke()
        self.review.assert_not_called()

        self.expand()
        self.assertEqual(tuple(self.panel.source_buttons), ("keyboard", "mouse", "controller"))
        self.assertEqual(
            self.reveal.call_args_list,
            [call(self.panel.toggle), *(call(button) for button in self.panel.source_buttons.values()),
             call(self.panel._cancel_button)],
        )
        self.review.assert_not_called()
        self.panel.source_buttons["mouse"].invoke()
        self.panel.source_buttons["keyboard"].invoke()
        self.panel.set_available(True)
        self.review.assert_called_once_with("mouse")
        self.assertIn("Reviewing", self.panel.detail.cget("text"))
        self.panel.finish(LocatedActionResult("supported", "keyboard", 2, 0.5))
        self.assertIn("Reviewing", self.panel.detail.cget("text"))
        other_window = _Widget()
        self.root.focused = other_window
        self.panel.finish(LocatedActionResult("supported", "mouse", 3, -0.625))
        self.assertIs(self.root.focused, other_window)
        self.assertEqual(
            self.panel.detail.cget("text"),
            "Mouse\nDemonstrated value: -0.625\nSupporting examples: 3",
        )
        self.panel.set_available(True)
        self.assertIn("-0.625", self.panel.detail.cget("text"))
        self.assertTrue(all("disabled" not in button.state() for button in self.panel.source_buttons.values()))
        self.cancel.assert_not_called()

    def test_failed_start_clears_result_and_accepts_only_true(self):
        self.expand()
        self.panel.source_buttons["controller"].invoke()
        self.panel.finish(LocatedActionResult("supported", "controller", 2, 0.75))

        for rejected in (False, 1, RuntimeError("private information")):
            with self.subTest(rejected=type(rejected)):
                if isinstance(rejected, Exception):
                    self.review.side_effect = rejected
                else:
                    self.review.return_value = rejected
                self.panel.source_buttons["keyboard"].invoke()
                self.assertEqual(
                    self.panel.detail.cget("text"),
                    "Keyboard\nCould not start the review. Check the current search result.",
                )
                self.assertIn("disabled", self.panel._cancel_button.state())
                self.assertNotIn("disabled", self.panel.source_buttons["keyboard"].state())
        self.cancel.assert_not_called()

    def test_release_and_programmatic_reset_hide_results_without_focusing_or_cancelling(self):
        self.expand()
        button = self.panel.source_buttons["keyboard"]
        self.root.focused = button
        button.invoke()
        self.assertIs(self.root.focused, self.panel._cancel_button)
        # OpenAI-Codex_SourceCode05: neither revocation nor re-availability owns the outer grid.
        self.panel.set_available(False)
        late_result = LocatedActionResult("supported", "keyboard", 2, 0.5)
        self.panel.finish(late_result)
        self.assertEqual(self.panel.detail.cget("text"), "")
        self.assertTrue(self.panel.frame.managed)
        self.assertFalse(self.panel.toggle.winfo_viewable())
        self.assertFalse(self.panel.detail.winfo_viewable())
        self.assertEqual(button.focus_calls + self.panel.toggle.focus_calls, 0)
        self.cancel.assert_not_called()

        self.panel.set_available(True)
        self.panel.finish(late_result)
        self.assertTrue(self.panel.toggle.winfo_viewable())
        self.assertFalse(self.panel.detail.winfo_viewable())
        self.assertEqual(self.panel.detail.cget("text"), "")
        self.assertEqual(self.panel.frame.grid_options, {"row": 6, "column": 0, "sticky": "ew"})
        self.assertEqual(self.panel.frame.grid_calls, 1)
        self.assertFalse(self.panel._body.managed)
        self.review.assert_called_once_with("keyboard")
        self.cancel.assert_not_called()
        self.panel.toggle.invoke()
        button.invoke()
        self.panel.reset()
        self.panel.finish(LocatedActionResult("supported", "keyboard", 2, 0.5))
        self.assertEqual(self.panel.detail.cget("text"), "")
        self.assertTrue(self.panel.frame.managed)
        self.assertFalse(self.panel._body.managed)
        self.assertEqual(button.focus_calls + self.panel.toggle.focus_calls, 0)
        self.cancel.assert_not_called()

    def test_layout_notifications_follow_visible_row_changes_without_moving_focus(self):
        panel = self.panel
        changes = []
        with patch.object(panel_ui, "request_review_scrollregion") as refresh:
            refresh.side_effect = lambda frame: changes.append((
                frame, panel._toolbar.managed, panel._body.managed, panel.detail.cget("text"),
            ))
            focus = _Widget(self.root)
            focus.focus_set()
            panel.set_available(True)
            panel.set_available(True)
            panel.toggle.invoke()
            panel.set_available(False)
            panel.set_available(True)
        self.assertEqual(changes, [
            (panel.frame, True, False, ""),
            (panel.frame, True, True, "Choose an input source to review."),
            (panel.frame, False, False, ""),
            (panel.frame, True, False, ""),
        ])
        self.assertIs(self.root.focused, focus)
        self.review.assert_not_called()
        self.cancel.assert_not_called()

    def test_cancel_and_user_collapse_return_focus_only_within_the_owner(self):
        self.expand()
        button = self.panel.source_buttons["controller"]
        self.root.focused = button
        button.invoke()
        self.panel._cancel_button.invoke()
        self.cancel.assert_called_once_with()
        self.assertIs(self.root.focused, button)
        self.assertEqual(self.panel.detail.cget("text"), "Controller\nReview canceled.")

        button.invoke()
        self.panel.toggle.invoke()
        self.assertEqual(self.cancel.call_count, 2)
        self.assertIs(self.root.focused, self.panel.toggle)
        self.assertFalse(self.panel._body.managed)
        self.assertEqual(self.panel.detail.cget("text"), "")

        self.panel.toggle.invoke()
        other_window = _Widget()
        self.root.focused = other_window
        self.panel.toggle.invoke()
        self.assertIs(self.root.focused, other_window)
        self.assertEqual(self.panel.toggle.focus_calls, 1)

    def test_cancel_error_keeps_review_busy_with_a_fixed_message(self):
        self.expand()
        self.panel.source_buttons["mouse"].invoke()
        self.cancel.side_effect = RuntimeError("private information")
        self.panel._cancel_button.invoke()
        self.assertEqual(self.panel.detail.cget("text"), "Mouse\nCould not cancel the review.")
        self.panel.source_buttons["controller"].invoke()
        self.review.assert_called_once_with("mouse")
        self.assertNotIn("disabled", self.panel._cancel_button.state())

        self.cancel.side_effect = None
        self.panel._cancel_button.invoke()
        self.panel.finish(LocatedActionResult("supported", "mouse", 2, 0.5))
        self.assertEqual(self.panel.detail.cget("text"), "Mouse\nReview canceled.")

    def test_reentrant_callbacks_cannot_revive_a_reset_or_accept_another_source(self):
        self.expand()

        def review(source):
            self.assertEqual(source, "keyboard")
            self.panel.source_buttons["mouse"].invoke()
            self.panel.reset()
            return True

        self.review.side_effect = review
        self.panel.source_buttons["keyboard"].invoke()
        self.review.assert_called_once_with("keyboard")
        self.panel.finish(LocatedActionResult("supported", "keyboard", 2, 0.0))
        self.assertEqual(self.panel.detail.cget("text"), "")
        self.assertFalse(self.panel._body.managed)
        self.cancel.assert_not_called()

    def test_result_statuses_separate_neutral_no_demo_and_conflict(self):
        self.expand()
        cases = (
            ("supported", 3, 0.0, "Demonstrated neutral value: 0", "Supporting examples: 3"),
            ("insufficient", 0, None, "No matching demonstration", "Supporting examples: 0"),
            ("insufficient", 1, None, "Too few matching", "Supporting examples: 1"),
            ("conflict", 4, None, "opposite directions", "Supporting examples: 4"),
            ("conflict", 0, None, "The demonstrations conflict.", "Supporting examples: 0"),
            ("unknown", 0, None, "Could not determine", "Supporting examples: 0"),
            ("stale", 0, None, "The search result changed.", None),
            ("timeout", 0, None, "Review timed out.", None),
            ("error", 0, None, "Could not complete", None),
        )
        for status, count, value, expected, expected_count in cases:
            with self.subTest(status=status, count=count):
                button = self.panel.source_buttons["keyboard"]
                button.invoke()
                self.panel.finish(LocatedActionResult(status, "keyboard", count, value))
                displayed = self.panel.detail.cget("text")
                self.assertIn(expected, displayed)
                if expected_count is not None:
                    self.assertIn(expected_count, displayed)
                if status != "supported":
                    self.assertNotIn("Demonstrated neutral value:", displayed)
                    self.assertNotIn("Demonstrated value:", displayed)

    def test_localized_templates_keep_placeholders_and_wrap_in_the_owner(self):
        for key, translations in panel_ui._TEXT.items():
            self.assertEqual(len(translations), 5, key)

            def placeholders(value):
                return sorted(field for _, field, _, _ in Formatter().parse(value) if field is not None)

            for translated in translations[1:]:
                self.assertEqual(placeholders(translated), placeholders(translations[0]), key)
            for translated in translations[2:]:
                self.assertNotEqual(translations[0], translated, key)

        for locale, expected_title, expected_neutral in (
            ("en-US", "Review taught actions", "Demonstrated neutral value: 0"),
            ("en-GB", "Review taught actions", "Demonstrated neutral value: 0"),
            ("zh-HK", "檢視已教動作", "示範的中立值：0"),
            ("zh-TW", "檢視已教動作", "示範的中立值：0"),
            ("zh-CN", "查看已教动作", "示范的中立值：0"),
        ):
            with self.subTest(locale=locale):
                self.panel = self.make_panel(locale)
                self.assertEqual(self.panel.toggle.cget("text"), expected_title)
                self.expand()
                self.panel._body.resize(140)
                self.assertEqual(self.panel.detail.cget("wraplength"), 140)
                self.panel.source_buttons["keyboard"].invoke()
                self.panel.finish(LocatedActionResult("supported", "keyboard", 2, 0.0))
                self.assertIn(expected_neutral, self.panel.detail.cget("text"))

        narrow = self.make_panel()
        narrow._toolbar.resize(120)
        self.assertIn("\n", narrow.toggle.cget("text"))
        self.assertEqual(" ".join(narrow.toggle.cget("text").split()), "Review taught actions")
        self.assertFalse(any("Escape" in name for name in narrow.frame.bindings))
