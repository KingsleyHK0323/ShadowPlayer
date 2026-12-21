"""Mouse example callback regressions. OpenAI-Codex."""

import ast
import copy
import inspect
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import scope_preview as scope_module
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject
from shadowplayer_worker.teaching.visual_teaching_session import validate_confirmed_label

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipIf(Image is None, "Synthetic image checks require Pillow")
class MouseExampleCallbackTests(unittest.TestCase):
    """Exercise the production callback bodies with synthetic UI dependencies."""

    def _main_tree(self):
        tree = ast.parse(inspect.getsource(scope_module.main))
        return next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )

    def _install_callbacks(self, state):
        names = (
            "visual_alignment_scope",
            "bind_visual_alignment_frame",
            "_visual_keyboard_value",
            "visual_keyboard_focus_is_ready",
            "focus_visual_keyboard_preview",
            "visual_key_press",
            "update_mouse_record_controls",
            "clear_mouse_record_evidence",
            "capture_visual_example",
        )
        main = self._main_tree()
        callbacks = {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef) and node.name in names
        }
        self.assertEqual(set(callbacks), set(names))
        def standalone(name):
            node = callbacks[name]
            node.body = [
                ast.copy_location(ast.Global(names=child.names), child)
                if isinstance(child, ast.Nonlocal) else child
                for child in node.body
            ]
            return node

        module = ast.fix_missing_locations(ast.Module(
            body=[standalone(name) for name in names], type_ignores=[]))
        exec(compile(module, "<synthetic mouse teaching callbacks>", "exec"), state)
        return main

    def _button_commands(self, main, state):
        commands = {}
        for node in ast.walk(main):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if (not isinstance(node.func.value, ast.Name)
                    or node.func.value.id != "ttk" or node.func.attr != "Button"
                    or not node.args or not isinstance(node.args[0], ast.Name)):
                continue
            row_name = node.args[0].id
            text_node = next((item.value for item in node.keywords if item.arg == "text"), None)
            command_node = next((item.value for item in node.keywords if item.arg == "command"), None)
            if not isinstance(text_node, ast.Constant) or type(text_node.value) is not str:
                continue
            if not isinstance(command_node, ast.Lambda):
                continue
            if (row_name == "visual_mouse_record_row"
                    or (row_name == "visual_toolbar_record_row"
                        and text_node.value in ("Record shown example", "Focus preview"))):
                expression = ast.Expression(body=copy.deepcopy(command_node))
                ast.fix_missing_locations(expression)
                commands[text_node.value] = eval(
                    compile(expression, "<production visual record button>", "eval"), state
                )
        return commands

    def _fixture(self, *, source="mouse", scope_mode="selected_window", bind_frame=True, selected_inputs=None):
        selected_inputs = (source,) if selected_inputs is None else tuple(selected_inputs)
        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(
            scope_mode=scope_mode,
            source_generation=1,
            selected_inputs=selected_inputs,
            scope_authorized=True,
            explicit_teach_consent=True,
            focused=True,
        )
        token = object()
        ticket = project.begin_action_alignment(
            source,
            scope_token=token,
            source_generation=1,
            now_ms=1000,
            scope_current=True,
            focused=True,
        )
        clock = [1.010]
        context = dict(
            project=project,
            ticket=ticket,
            token=token,
            source=source,
            generation=1,
            mode=scope_mode,
            selection=project.region_selection,
            inputs=frozenset(selected_inputs),
            target_identity=id(None),
            source_rect=(0, 0, 80, 60),
            source_size=(80, 60),
            masks=(),
            origin=1.0,
            origin_ms=1000,
            frame_id=None,
            captured=None,
        )
        frame = Image.new("RGB", (80, 60), "blue")
        frame.putdata([
            (240, 210, 150) if (x // 8 + y // 8) % 2 else (20, 35, 60)
            for y in range(60) for x in range(80)
        ])
        self.addCleanup(frame.close)
        consent = [True]
        selected_source = [source]
        enabled_sources = [frozenset(selected_inputs)]
        scope_current = [True]
        buttons = {name: Mock() for name in ("Left", "Stop 0", "Right")}
        record_button = Mock()
        keyboard_focus_button = Mock()
        focus_target = [None]
        canvas = Mock()
        canvas.focus_set.side_effect = lambda: focus_target.__setitem__(0, canvas)
        root = SimpleNamespace(focus_get=lambda: focus_target[0])
        status = Mock()
        visual_project_status = SimpleNamespace(set=Mock())
        stop_visual_teaching = Mock()
        state = dict(
            visual_project=project,
            visual_alignment_context=context,
            visual_scope_generation=1,
            visual_scope_mode=scope_mode,
            visual_scope_time_origin=1.0,
            visual_frame_id=1,
            visual_frame_captured_at_ms=10,
            visual_frame_ledger=None,
            visual_region_frame_id=(1 if scope_mode == "one_shot_region" else None),
            visual_record_button=record_button,
            visual_keyboard_focus_button=keyboard_focus_button,
            visual_project_status=visual_project_status,
            visual_keyboard_focus=True,
            visual_pressed_keys=set(),
            active_page="monitor",
            canvas=canvas,
            root=root,
            visual_teach_consent=SimpleNamespace(get=lambda: consent[0]),
            vision_masks=(),
            visual_label_text=SimpleNamespace(get=lambda: "confirmed target"),
            frame=frame,
            target=None,
            source_rect=(0, 0, 80, 60),
            source_size=(80, 60),
            visual_mouse_left_button=buttons["Left"],
            visual_mouse_stop_button=buttons["Stop 0"],
            visual_mouse_right_button=buttons["Right"],
            visual_region_status=SimpleNamespace(set=Mock()),
            _visual_action_source_token=lambda: selected_source[0],
            _visual_enabled_sources=lambda: enabled_sources[0],
            _visual_scope_is_current=lambda: scope_current[0],
            _visual_scope_or_clear=lambda **_kwargs: True,
            monotonic=lambda: clock[0],
            relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
            _contains_configured_secret=lambda *_args: False,
            current_configured_secrets=lambda: (),
            validate_confirmed_label=validate_confirmed_label,
            stop_active_teach_supplement=Mock(return_value=True),
            stop_visual_teaching=stop_visual_teaching,
            clear_visual_alignment=Mock(),
            refresh_visual_controller_sample=Mock(return_value=True),
            invalidate_teach_round_state=Mock(),
            render_visual_examples=Mock(),
            status=status,
        )
        main = self._install_callbacks(state)
        if bind_frame:
            self.assertTrue(state["bind_visual_alignment_frame"]())
        clock[0] = 1.011
        return SimpleNamespace(
            project=project,
            state=state,
            context=context,
            clock=clock,
            consent=consent,
            selected_source=selected_source,
            enabled_sources=enabled_sources,
            scope_current=scope_current,
            buttons=buttons,
            record_button=record_button,
            keyboard_focus_button=keyboard_focus_button,
            canvas=canvas,
            stop_visual_teaching=stop_visual_teaching,
            commands=self._button_commands(main, state),
        )

    def test_real_mouse_buttons_record_exact_actions_once_on_the_bound_frame(self):
        expected = {"Left": -1.0, "Stop 0": 0.0, "Right": 1.0}
        for label, action in expected.items():
            with self.subTest(label=label):
                fixture = self._fixture()
                self.assertEqual(
                    set(fixture.commands), set(expected) | {"Record shown example", "Focus preview"},
                )
                fixture.state["update_mouse_record_controls"]()
                self.assertEqual(
                    fixture.record_button.configure.call_args.kwargs["state"], "normal",
                )
                for button in fixture.buttons.values():
                    self.assertEqual(button.configure.call_args.kwargs["state"], "normal")

                fixture.commands[label]()
                self.assertEqual(len(fixture.project.examples), 1)
                row = fixture.project.examples[0]
                self.assertEqual((row.action, row.input_source), (action, "mouse"))
                self.assertEqual(fixture.context.get("mouse_action_attempted_frame_id"), 1)
                self.assertEqual(fixture.state["invalidate_teach_round_state"].call_count, 1)
                for button in fixture.buttons.values():
                    self.assertEqual(button.configure.call_args.kwargs["state"], "disabled")

                fixture.commands[label]()
                self.assertEqual(len(fixture.project.examples), 1)

    def test_one_shot_mouse_recording_requires_its_selected_frame(self):
        fixture = self._fixture(scope_mode="one_shot_region")
        fixture.state["update_mouse_record_controls"]()
        fixture.commands["Stop 0"]()
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual((fixture.project.examples[0].action,
                          fixture.project.examples[0].input_source), (0.0, "mouse"))
        fixture.stop_visual_teaching.assert_called_once()

        stale = self._fixture(scope_mode="one_shot_region")
        stale.state["visual_region_frame_id"] = 2
        stale.state["update_mouse_record_controls"]()
        for button in stale.buttons.values():
            self.assertEqual(button.configure.call_args.kwargs["state"], "disabled")
        stale.commands["Left"]()
        self.assertEqual(len(stale.project.examples), 0)
        self.assertNotEqual(stale.context.get("mouse_action_attempted_frame_id"), 1)

    def test_mouse_callback_rejects_wrong_type_source_revocation_and_stale_scope(self):
        for value in (1, True, "1", 2.0):
            with self.subTest(invalid_action=value):
                fixture = self._fixture()
                fixture.state["capture_visual_example"](mouse_action=value)
                self.assertEqual(len(fixture.project.examples), 0)
                self.assertIsNone(fixture.context.get("mouse_action_attempted_frame_id"))

        source_changed = self._fixture()
        source_changed.selected_source[0] = "keyboard"
        source_changed.enabled_sources[0] = frozenset(("keyboard",))
        source_changed.commands["Left"]()
        self.assertEqual(len(source_changed.project.examples), 0)
        self.assertIsNone(source_changed.context.get("mouse_action_attempted_frame_id"))

        revoked = self._fixture()
        revoked.consent[0] = False
        revoked.commands["Left"]()
        self.assertEqual(len(revoked.project.examples), 0)
        self.assertIsNone(revoked.context.get("mouse_action_attempted_frame_id"))

        stale = self._fixture()
        stale.scope_current[0] = False
        stale.commands["Left"]()
        self.assertEqual(len(stale.project.examples), 0)
        self.assertIsNone(stale.context.get("mouse_action_attempted_frame_id"))

        expired = self._fixture()
        expired.clock[0] = 1.600
        expired.commands["Left"]()
        self.assertEqual(expired.project.examples, ())

    def test_rejected_mouse_action_does_not_clear_keyboard_frame_evidence(self):
        fixture = self._fixture(source="keyboard", scope_mode="one_shot_region")
        fixture.state["visual_key_press"](SimpleNamespace(keysym="Left"))
        fixture.selected_source[0] = "mouse"
        fixture.enabled_sources[0] = frozenset(("keyboard", "mouse"))
        fixture.commands["Left"]()
        result = fixture.project.action_alignment.consume(
            fixture.context["ticket"],
            frame_id=1,
            captured_at_ms=fixture.context["captured"],
            frame_elapsed_ms=10,
            source_generation=1,
            scope_token=fixture.context["token"],
            now_ms=1012,
            scope_current=True,
            focused=True,
        )
        self.assertEqual(result, (-1.0, "keyboard"))
        self.assertEqual(len(fixture.project.examples), 0)

    def test_legacy_record_button_keeps_no_action_call_contract(self):
        fixture = self._fixture()
        fixture.state["update_mouse_record_controls"]()
        self.assertEqual(
            fixture.record_button.configure.call_args.kwargs["state"], "normal",
        )
        fixture.commands["Record shown example"]()
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual((fixture.project.examples[0].action,
                          fixture.project.examples[0].input_source), (None, "no_action"))
        self.assertIsNone(fixture.context.get("mouse_action_attempted_frame_id"))

    def test_record_shown_button_starts_disabled_in_the_production_toolbar(self):
        main = self._main_tree()
        button = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "ttk"
            and node.func.attr == "Button"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "visual_toolbar_record_row"
            and any(
                keyword.arg == "text"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value == "Record shown example"
                for keyword in node.keywords
            )
        )
        state = next(keyword.value for keyword in button.keywords if keyword.arg == "state")
        self.assertEqual(ast.literal_eval(state), "disabled")

    def test_record_shown_button_disables_when_teaching_permission_or_scope_is_invalid(self):
        for source in ("keyboard", "mouse", "controller"):
            with self.subTest(source=source):
                pending_frame = self._fixture(source=source, bind_frame=False)
                pending_frame.state["update_mouse_record_controls"]()
                self.assertEqual(
                    pending_frame.record_button.configure.call_args.kwargs["state"], "disabled",
                )
                self.assertTrue(pending_frame.state["bind_visual_alignment_frame"]())
                pending_frame.state["update_mouse_record_controls"]()
                self.assertEqual(
                    pending_frame.record_button.configure.call_args.kwargs["state"], "normal",
                )

        baseline = self._fixture(source="keyboard")
        baseline.state["update_mouse_record_controls"]()
        self.assertEqual(
            baseline.record_button.configure.call_args.kwargs["state"], "normal",
        )
        baseline.commands["Record shown example"]()
        self.assertEqual(len(baseline.project.examples), 1)
        self.assertEqual(
            (baseline.project.examples[0].action, baseline.project.examples[0].input_source),
            (None, "no_action"),
        )

        revoked = self._fixture()
        revoked.consent[0] = False
        revoked.state["update_mouse_record_controls"]()
        self.assertEqual(
            revoked.record_button.configure.call_args.kwargs["state"], "disabled",
        )

        unfocused = self._fixture()
        unfocused.scope_current[0] = False
        unfocused.state["update_mouse_record_controls"]()
        self.assertEqual(
            unfocused.record_button.configure.call_args.kwargs["state"], "disabled",
        )

        missing_frame = self._fixture()
        missing_frame.state["frame"] = None
        missing_frame.state["update_mouse_record_controls"]()
        self.assertEqual(
            missing_frame.record_button.configure.call_args.kwargs["state"], "disabled",
        )

        stopped = self._fixture()
        stopped.project.pause(source_generation=1, scope_current=True, focused=True)
        stopped.state["update_mouse_record_controls"]()
        self.assertEqual(
            stopped.record_button.configure.call_args.kwargs["state"], "disabled",
        )

        stale_one_shot = self._fixture(scope_mode="one_shot_region")
        stale_one_shot.state["visual_region_frame_id"] = 2
        stale_one_shot.state["update_mouse_record_controls"]()
        self.assertEqual(
            stale_one_shot.record_button.configure.call_args.kwargs["state"], "disabled",
        )

    def test_keyboard_focus_and_mouse_controls_are_mutually_exclusive_in_mixed_mode(self):
        selected_inputs = ("keyboard", "mouse")
        mouse = self._fixture(source="mouse", selected_inputs=selected_inputs)
        self.assertIsNotNone(mouse.state["visual_alignment_scope"]())
        mouse.state["update_mouse_record_controls"]()
        self.assertEqual(
            mouse.keyboard_focus_button.configure.call_args.kwargs["state"], "disabled",
        )
        self.assertEqual(mouse.record_button.configure.call_args.kwargs["state"], "normal")
        self.assertEqual(set(mouse.buttons), {"Left", "Stop 0", "Right"})
        for button in mouse.buttons.values():
            self.assertEqual(button.configure.call_args.kwargs["state"], "normal")
        self.assertIn("Focus preview", mouse.commands)

        keyboard = self._fixture(source="keyboard", selected_inputs=selected_inputs)
        self.assertIsNotNone(keyboard.state["visual_alignment_scope"]())
        keyboard.state["visual_keyboard_focus"] = False
        keyboard.state["update_mouse_record_controls"]()
        self.assertEqual(
            keyboard.keyboard_focus_button.configure.call_args.kwargs["state"], "normal",
        )
        self.assertEqual(keyboard.record_button.configure.call_args.kwargs["state"], "normal")
        for button in keyboard.buttons.values():
            self.assertEqual(button.configure.call_args.kwargs["state"], "disabled")
        self.assertIn("Focus preview", keyboard.commands)

        for invalid_state in ("revoked", "stale-frame", "stale-one-shot"):
            with self.subTest(invalid_state=invalid_state):
                stale = self._fixture(
                    source="keyboard",
                    scope_mode=("one_shot_region" if invalid_state == "stale-one-shot"
                                else "selected_window"),
                    selected_inputs=selected_inputs,
                )
                stale.state["update_mouse_record_controls"]()
                self.assertEqual(
                    stale.keyboard_focus_button.configure.call_args.kwargs["state"], "normal",
                )
                if invalid_state == "revoked":
                    stale.consent[0] = False
                elif invalid_state == "stale-frame":
                    stale.state["visual_frame_id"] = 2
                else:
                    stale.state["visual_region_frame_id"] = 2
                stale.state["update_mouse_record_controls"]()
                self.assertEqual(
                    stale.keyboard_focus_button.configure.call_args.kwargs["state"], "disabled",
                )

    def test_in_place_frame_change_after_scope_check_never_marks_or_records_new_frame(self):
        fixture = self._fixture()
        replacement = Image.new("RGB", (80, 60), "red")
        self.addCleanup(replacement.close)

        def switch_context_frame(**_kwargs):
            fixture.context["frame_id"] = 2
            fixture.state["visual_frame_id"] = 2
            fixture.state["visual_frame_captured_at_ms"] = 20
            fixture.state["frame"] = replacement
            return True

        fixture.state["_visual_scope_or_clear"] = switch_context_frame
        fixture.commands["Record shown example"]()
        self.assertEqual(len(fixture.project.examples), 0)
        self.assertNotEqual(fixture.context.get("mouse_action_attempted_frame_id"), 2)
        fixture.stop_visual_teaching.assert_called_once()


if __name__ == "__main__":
    unittest.main()
