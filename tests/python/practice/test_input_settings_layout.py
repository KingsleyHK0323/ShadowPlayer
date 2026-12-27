"""Headless layout contracts for the Teach input settings window."""

import ast
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.practice import visual_play


class InputSettingsLayoutTests(unittest.TestCase):
    def test_window_bounds_fit_common_and_high_resolution_screens(self):
        cases = (
            ((1280, 720), (1248, 656, 16, 32)),
            ((1600, 900), (1280, 730, 160, 85)),
            ((1920, 1080), (1280, 730, 320, 175)),
        )
        for screen, expected in cases:
            with self.subTest(screen=screen):
                bounds = visual_play._input_settings_window_bounds(*screen)
                self.assertEqual(bounds, expected)
                width, height, left, top = bounds
                self.assertGreater(width, 0)
                self.assertGreater(height, 0)
                self.assertGreaterEqual(left, 0)
                self.assertGreaterEqual(top, 0)
                self.assertLessEqual(left + width, screen[0])
                self.assertLessEqual(top + height, screen[1])

    def test_screen_bounds_reject_invalid_dimensions(self):
        for dimensions in ((0, 720), (1280, 0), (-1, 720), (1280, True), (False, 720)):
            with self.subTest(dimensions=dimensions):
                with self.assertRaises(ValueError):
                    visual_play._input_settings_window_bounds(*dimensions)

    # OpenAI-Codex_SourceCode01
    def test_dialog_keeps_scrollable_settings_and_footer_separate(self):
        source_text = Path(visual_play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source_text)
        main = next(
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "main"
        )
        dialog = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef) and node.name == "open_input_settings"
        )
        source = "\n".join(source_text.splitlines()[dialog.lineno - 1:dialog.end_lineno])

        self.assertIn('orient="vertical"', source)
        self.assertIn('orient="horizontal"', source)
        self.assertIn('settings_body.bind("<Configure>"', source)
        self.assertIn('widget.bind("<FocusIn>"', source)
        self.assertIn("settings_canvas.xview_moveto", source)
        self.assertIn("settings_canvas.yview_moveto", source)
        self.assertIn("footer = ttk.Frame(content)", source)
        self.assertIn('footer.pack(side="bottom", fill="x", pady=(8, 0))', source)
        self.assertLess(
            source.index('footer.pack(side="bottom", fill="x"'),
            source.index('scroll_area.pack(fill="both", expand=True)'),
        )
        self.assertIn("button_row = ttk.Frame(footer)", source)
        button_row_pack = source.index('button_row.pack(side="bottom", anchor="e", fill="x")')
        status_pack = source.index('input_status_label.pack(fill="x", anchor="w")')
        self.assertLess(button_row_pack, status_pack)
        self.assertIn('ttk.Button(button_row, text="Apply", command=apply_settings)', source)
        self.assertIn('ttk.Button(button_row, text="Cancel", command=cancel_settings, default="active")', source)
        self.assertIn('dialog.protocol("WM_DELETE_WINDOW", cancel_settings)', source)
        self.assertIn('dialog.bind("<Escape>", escape_settings, add="+")', source)
        self.assertIn('bind_training_text(apply_button, "Apply")', source)
        self.assertIn('bind_training_text(cancel_button, "Cancel")', source)
        self.assertIn(
            "bind_training_columns(dialog, (apply_button, cancel_button), maximum=2, inset=48)",
            source,
        )
        self.assertIn("input_status_label = ttk.Label(footer,", source)
        self.assertIn(
            "bind_training_variable(input_status_label, input_status, renderer=_teach_input_status_text)",
            source,
        )
        self.assertIn("bind_training_wrap(input_status_label, dialog, inset=48)", source)
        self.assertIn('dialog.geometry(f"{width}x{height}+{left}+{top}")', source)
        self.assertIn("dialog.minsize(min(width, 760), min(height, 480))", source)
        self.assertNotIn("footer = ttk.Frame(settings_body)", source)

        # OpenAI-Codex_SourceCode04: Escape stops a running diagnostic before it can close the dialog.
        cancel_callbacks = [
            node for node in dialog.body if isinstance(node, ast.FunctionDef)
            and node.name in ("cancel_settings", "escape_settings")
        ]
        self.assertCountEqual([node.name for node in cancel_callbacks], ("cancel_settings", "escape_settings"))
        effects = Mock()
        effects.diagnostic.active = True

        def stop(**_options):
            effects.diagnostic.active = False

        effects.diagnostic.stop.side_effect = stop
        namespace = {
            "diagnostic": effects.diagnostic,
            "dialog": effects.dialog,
            "input_session": effects.input_session,
            "input_status": effects.input_status,
            "apply_settings": effects.apply_settings,
        }
        callbacks = ast.Module(body=cancel_callbacks, type_ignores=[])
        exec(compile(callbacks, visual_play.__file__, "exec"), namespace)
        escape = namespace["escape_settings"]
        self.assertEqual(escape(None), "break")
        self.assertEqual(effects.mock_calls, [call.diagnostic.stop()])
        self.assertEqual(escape(None), "break")
        self.assertEqual(effects.mock_calls, [
            call.diagnostic.stop(),
            call.diagnostic.stop(render=False),
            call.dialog.destroy(),
        ])


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_SourceCode03
