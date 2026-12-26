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
        guide.review.configure.assert_called_with(text=monitor_ui.text("review", "zh-TW"))
        guide.update("zh-TW", mode="selected_window", running=True, retained=True,
                     has_windows=True, selected=True)
        guide.review.pack_forget.assert_called_once()
        guide.update("zh-TW", mode="selected_window", running=True, retained=True,
                     has_windows=True, selected=True)
        guide.review.pack_forget.assert_called_once()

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
