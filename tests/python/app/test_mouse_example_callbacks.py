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
from shadowplayer_worker.teaching.visual_teaching_runtime import (
    VisualTeachingProject, preview_click_strength,
)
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
            "visual_mouse_click_ready",
            "visual_mouse_click_label_is_valid",
            "visual_mouse_click_binding_is_current",
            "visual_mouse_click_press_is_current",
            "cancel_visual_mouse_click",
            "toggle_visual_mouse_click",
            "begin_visual_mouse_click",
            "drag_visual_mouse_click",
            "finish_visual_mouse_click",
            "begin", "drag", "finish",
            "update_mouse_record_controls",
            "clear_mouse_record_evidence",
            "capture_visual_example", "record_visual_mouse_strength",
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
            if row_name == "visual_mouse_click_row":
                if not isinstance(command_node, ast.Lambda):
                    continue
                expression = ast.Expression(body=copy.deepcopy(command_node))
                ast.fix_missing_locations(expression)
                command = eval(
                    compile(expression, "<production visual record button>", "eval"), state
                )
                commands["Record next preview click"] = command
                commands["Cancel preview click"] = command
                continue
            if not isinstance(text_node, ast.Constant) or type(text_node.value) is not str:
                continue
            if not isinstance(command_node, ast.Lambda):
                continue
            if (row_name == "visual_mouse_record_row"
                    or (row_name == "visual_toolbar_record_row"
                        and text_node.value in ("Record shown example", "Focus preview"))
                    or (row_name == "visual_mouse_strength_row"
                        and text_node.value == "Record strength")):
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

        class FakePhoto:
            def __init__(self, width=80, height=60):
                self.width_value = width
                self.height_value = height

            def width(self):
                return self.width_value

            def height(self):
                return self.height_value

        photo = FakePhoto()
        consent = [True]
        label_value = ["confirmed target"]
        selected_source = [source]
        enabled_sources = [frozenset(selected_inputs)]
        scope_current = [True]
        buttons = {name: Mock() for name in ("Left", "Stop 0", "Right")}
        record_button = Mock()
        keyboard_focus_button = Mock()
        focus_target = [None]
        strength_value = [0]
        strength_get_raises = [False]
        click_text_value = ["Record next preview click"]
        click_text_get = Mock(side_effect=lambda: click_text_value[0])
        click_text_set = Mock(side_effect=lambda value: click_text_value.__setitem__(0, value))
        click_text = SimpleNamespace(get=click_text_get, set=click_text_set)
        click_button = Mock()

        class FakeIntVar:
            def get(self):
                return strength_value[0]

            def set(self, value):
                strength_value[0] = value

        class FakeScale:
            def __init__(self):
                self.options = {}

            def get(self):
                if strength_get_raises[0]:
                    raise RuntimeError("synthetic scale read failure")
                return strength_value[0]

            def configure(self, **values):
                self.options.update(values)

        strength_var = FakeIntVar()
        strength_scale = FakeScale()
        strength_button = Mock()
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
            # OpenAI-Codex_SourceCode03: keep the extracted callbacks on the production copy.
            _VISUAL_KEYBOARD_RECORDING_HINT=scope_module._VISUAL_KEYBOARD_RECORDING_HINT,
            _VISUAL_KEYBOARD_RECORDING_STATUS=scope_module._VISUAL_KEYBOARD_RECORDING_STATUS,
            visual_keyboard_focus=True,
            visual_pressed_keys=set(),
            active_page="monitor",
            canvas=canvas,
            root=root,
            photo=photo,
            visual_frame_captured_at_monotonic=1.010,
            visual_region_generation=1,
            visual_region_mode=False,
            crop_mode=False,
            mask_mode=False,
            bar_measurement_mode=False,
            digit_strip_selection_mode=False,
            preview_running=False,
            start=None,
            narrow_gesture_snapshot=None,
            retained_scope_snapshot=lambda: ("retained",),
            invalidate_analysis=Mock(),
            tk=SimpleNamespace(TclError=RuntimeError),
            preview_click_strength=preview_click_strength,
            visual_teach_consent=SimpleNamespace(get=lambda: consent[0]),
            vision_masks=(),
            visual_label_text=SimpleNamespace(get=lambda: label_value[0]),
            frame=frame,
            target=None,
            source_rect=(0, 0, 80, 60),
            source_size=(80, 60),
            visual_mouse_left_button=buttons["Left"],
            visual_mouse_stop_button=buttons["Stop 0"],
            visual_mouse_right_button=buttons["Right"],
            visual_mouse_strength_var=strength_var,
            visual_mouse_strength_scale=strength_scale,
            visual_mouse_strength_button=strength_button,
            visual_mouse_click_binding=None,
            visual_mouse_click_press=None,
            visual_mouse_click_consumed_frame_id=None,
            visual_mouse_click_button=click_button,
            visual_mouse_click_text=click_text,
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
            label_value=label_value,
            photo=photo,
            buttons=buttons,
            record_button=record_button,
            keyboard_focus_button=keyboard_focus_button,
            canvas=canvas,
            strength_value=strength_value,
            strength_get_raises=strength_get_raises,
            click_text_value=click_text_value,
            click_text_get=click_text_get,
            click_button=click_button,
            strength_var=strength_var,
            strength_scale=strength_scale,
            strength_button=strength_button,
            stop_visual_teaching=stop_visual_teaching,
            commands=self._button_commands(main, state),
        )

    def test_real_mouse_buttons_record_exact_actions_once_on_the_bound_frame(self):
        expected = {"Left": -1.0, "Stop 0": 0.0, "Right": 1.0}
        for label, action in expected.items():
            with self.subTest(label=label):
                fixture = self._fixture()
                self.assertEqual(
                    set(fixture.commands),
                    set(expected) | {
                        "Record shown example", "Focus preview", "Record strength",
                        "Record next preview click", "Cancel preview click",
                    },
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
                self.assertEqual(fixture.strength_button.configure.call_args.kwargs["state"], "disabled")
                self.assertEqual(fixture.strength_scale.options["state"], "disabled")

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

    def test_legacy_mouse_and_label_records_discard_unconfirmed_strength(self):
        cases = (
            ("Left", -1.0, "mouse", -1.0),
            ("Stop 0", 0.0, "mouse", 0.0),
            ("Right", 1.0, "mouse", 1.0),
            ("Record shown example", None, "no_action", None),
        )
        for label, expected_action, expected_source, expected_mouse_action in cases:
            with self.subTest(label=label):
                fixture = self._fixture()
                fixture.strength_var.set(65)
                calls = []
                original_capture = fixture.project.capture_aligned

                def capture_spy(frame, **values):
                    calls.append(dict(values))
                    return original_capture(frame, **values)

                fixture.project.capture_aligned = capture_spy
                fixture.commands[label]()

                self.assertEqual(len(fixture.project.examples), 1)
                row = fixture.project.examples[0]
                self.assertEqual((row.action, row.input_source),
                                 (expected_action, expected_source))
                self.assertNotIn("mouse_strength_percent", calls[0])
                if expected_mouse_action is None:
                    self.assertNotIn("mouse_action", calls[0])
                else:
                    self.assertEqual(calls[0]["mouse_action"], expected_mouse_action)
                self.assertEqual(fixture.strength_var.get(), 0)
                self.assertEqual(fixture.strength_scale.get(), 0)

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
        baseline.state["visual_project_status"].set.assert_called_once_with(
            scope_module._VISUAL_KEYBOARD_RECORDING_STATUS.format(1),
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
        self.assertEqual(mouse.strength_button.configure.call_args.kwargs["state"], "normal")
        self.assertEqual(mouse.strength_scale.options["state"], "normal")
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
        self.assertEqual(keyboard.strength_button.configure.call_args.kwargs["state"], "disabled")
        self.assertEqual(keyboard.strength_scale.options["state"], "disabled")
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

    # MouseStrength_08 callback regressions. OpenAI-Codex_SourceCode02.
    def test_strength_adjustment_is_read_only_and_explicit_click_records_signed_percentages(self):
        for percent in (-35, 0, 65):
            with self.subTest(percent=percent):
                fixture = self._fixture()
                self.assertIn("Record strength", fixture.commands)
                self.assertEqual(fixture.strength_var.get(), 0)
                fixture.strength_var.set(percent)
                fixture.state["update_mouse_record_controls"]()
                self.assertEqual(fixture.strength_scale.options["state"], "normal")
                self.assertEqual(fixture.strength_button.configure.call_args.kwargs["state"], "normal")
                self.assertEqual(len(fixture.project.examples), 0)
                self.assertIsNone(fixture.context.get("mouse_action_attempted_frame_id"))

                calls = []
                original_capture = fixture.project.capture_aligned

                def capture_spy(frame, **values):
                    calls.append(dict(values))
                    return original_capture(frame, **values)

                fixture.project.capture_aligned = capture_spy
                fixture.commands["Record strength"]()
                self.assertEqual(len(fixture.project.examples), 1)
                row = fixture.project.examples[0]
                self.assertEqual((row.action, row.input_source), (percent / 100.0, "mouse"))
                self.assertIs(type(row.action), float)
                self.assertEqual(calls[0]["mouse_strength_percent"], percent)
                self.assertNotIn("mouse_action", calls[0])
                for button in fixture.buttons.values():
                    self.assertEqual(button.configure.call_args.kwargs["state"], "disabled")
                self.assertEqual(fixture.strength_button.configure.call_args.kwargs["state"], "disabled")
                self.assertEqual(fixture.strength_scale.options["state"], "disabled")
                self.assertEqual(fixture.strength_var.get(), 0)
                self.assertEqual(fixture.strength_scale.get(), 0)
                messages = [call.args[0] for call in fixture.state["status"].set.call_args_list
                            if call.args]
                expected_messages = {
                    f"Recorded mouse strength of {percent}%. No source image was saved.",
                    f"Recorded mouse strength of +{percent}%. No source image was saved.",
                }
                self.assertTrue(expected_messages.intersection(messages), messages)
                fixture.commands["Record strength"]()
                self.assertEqual(len(fixture.project.examples), 1)

    def test_strength_rejects_non_integer_out_of_range_and_unreadable_scale_values(self):
        for value in (True, 1.5, "45", None, -101, 101):
            with self.subTest(value=value):
                fixture = self._fixture()
                fixture.strength_var.set(value)
                fixture.commands["Record strength"]()
                self.assertEqual(len(fixture.project.examples), 0)
                self.assertIsNone(fixture.context.get("mouse_action_attempted_frame_id"))
                messages = [call.args[0] for call in fixture.state["status"].set.call_args_list
                            if call.args]
                self.assertIn(
                    "Choose a whole number from -100 to +100 for mouse strength.",
                    messages,
                )

        unreadable = self._fixture()
        unreadable.strength_get_raises[0] = True
        unreadable.commands["Record strength"]()
        self.assertEqual(len(unreadable.project.examples), 0)
        self.assertIsNone(unreadable.context.get("mouse_action_attempted_frame_id"))
        messages = [call.args[0] for call in unreadable.state["status"].set.call_args_list
                    if call.args]
        self.assertIn(
            "Choose a whole number from -100 to +100 for mouse strength.", messages,
        )

    def test_unconfirmed_strength_survives_continuous_frame_change_and_binds_new_frame(self):
        fixture = self._fixture(scope_mode="selected_window")
        fixture.strength_var.set(45)
        first_frame = fixture.state["frame"]
        next_frame = Image.new("RGB", (80, 60), "green")
        next_frame.putdata([
            (20, 35, 60) if (x // 8 + y // 8) % 2 else (240, 210, 150)
            for y in range(60) for x in range(80)
        ])
        self.addCleanup(next_frame.close)
        fixture.state["frame"] = next_frame
        fixture.state["visual_frame_id"] = 2
        fixture.state["visual_frame_captured_at_ms"] = 20
        fixture.clock[0] = 1.020
        self.assertTrue(fixture.state["bind_visual_alignment_frame"]())
        fixture.state["update_mouse_record_controls"]()
        self.assertEqual(fixture.strength_var.get(), 45)
        self.assertEqual(len(fixture.project.examples), 0)

        calls = []
        captured_frames = []
        original_capture = fixture.project.capture_aligned

        def capture_spy(frame, **values):
            calls.append(dict(values))
            captured_frames.append(frame)
            return original_capture(frame, **values)

        fixture.project.capture_aligned = capture_spy
        fixture.commands["Record strength"]()
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual(len(captured_frames), 1)
        self.assertIs(captured_frames[0], next_frame)
        self.assertIsNot(captured_frames[0], first_frame)
        self.assertEqual((fixture.project.examples[0].action,
                          fixture.project.examples[0].input_source), (0.45, "mouse"))
        self.assertEqual(calls[0]["frame_id"], 2)
        self.assertEqual(calls[0]["frame_timestamp_ms"], 20)
        self.assertEqual(calls[0]["mouse_strength_percent"], 45)
        self.assertNotIn("mouse_action", calls[0])
        self.assertEqual(fixture.strength_var.get(), 0)

    def test_low_contrast_frame_rejects_strength_and_resets_unconfirmed_value(self):
        fixture = self._fixture(scope_mode="selected_window")
        fixture.strength_var.set(45)
        low_contrast_frame = Image.new("RGB", (80, 60), "green")
        self.addCleanup(low_contrast_frame.close)
        fixture.state["frame"] = low_contrast_frame
        fixture.state["visual_frame_id"] = 2
        fixture.state["visual_frame_captured_at_ms"] = 20
        fixture.clock[0] = 1.020
        self.assertTrue(fixture.state["bind_visual_alignment_frame"]())
        fixture.state["update_mouse_record_controls"]()

        fixture.commands["Record strength"]()

        self.assertEqual(fixture.project.examples, ())
        messages = [call.args[0] for call in fixture.state["status"].set.call_args_list
                    if call.args]
        self.assertIn(
            "No visual example was recorded; the existing rows were kept. "
            "The selected region contains too little visual information",
            messages,
        )
        self.assertEqual(fixture.strength_var.get(), 0)
        self.assertEqual(fixture.strength_scale.get(), 0)

    def test_strength_requires_mouse_consent_current_scope_and_non_one_shot_retry(self):
        for invalid in ("keyboard", "revoked", "stale", "stale-one-shot"):
            with self.subTest(invalid=invalid):
                fixture = self._fixture(
                    source=("keyboard" if invalid == "keyboard" else "mouse"),
                    scope_mode=("one_shot_region" if invalid == "stale-one-shot"
                                else "selected_window"),
                )
                fixture.strength_var.set(-35)
                if invalid == "keyboard":
                    fixture.state["update_mouse_record_controls"]()
                    self.assertEqual(fixture.strength_button.configure.call_args.kwargs["state"], "disabled")
                elif invalid == "revoked":
                    fixture.consent[0] = False
                elif invalid == "stale":
                    fixture.scope_current[0] = False
                else:
                    fixture.state["visual_region_frame_id"] = 2
                fixture.state["update_mouse_record_controls"]()
                self.assertEqual(fixture.strength_button.configure.call_args.kwargs["state"], "disabled")
                self.assertEqual(fixture.strength_scale.options["state"], "disabled")
                fixture.commands["Record strength"]()
                self.assertEqual(len(fixture.project.examples), 0)
                self.assertIsNone(fixture.context.get("mouse_action_attempted_frame_id"))

    def test_one_shot_strength_stops_after_one_explicit_record(self):
        fixture = self._fixture(scope_mode="one_shot_region")
        fixture.strength_var.set(0)
        fixture.commands["Record strength"]()
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual((fixture.project.examples[0].action,
                          fixture.project.examples[0].input_source), (0.0, "mouse"))
        fixture.stop_visual_teaching.assert_called_once()
        self.assertEqual(fixture.strength_var.get(), 0)
        self.assertEqual(
            set(fixture.commands),
            {
                "Left", "Stop 0", "Right", "Record shown example", "Focus preview",
                "Record strength", "Record next preview click", "Cancel preview click",
            },
        )
        messages = [call.args[0] for call in fixture.state["status"].set.call_args_list
                    if call.args]
        self.assertIn(
            "Recorded mouse strength of 0% and stopped. Select a new image to continue.",
            messages,
        )

    # PreviewClick_10 callback regressions. OpenAI-Codex_SourceCode02.
    def _preview_click_event(self, fixture, x, y):
        return SimpleNamespace(widget=fixture.canvas, x=x, y=y)

    def _arm_preview_click(self, fixture):
        self.assertTrue(fixture.commands["Record next preview click"]())
        fixture.canvas.focus_set()

    def test_preview_click_button_refreshes_state_and_reads_its_text_variable(self):
        fixture = self._fixture(scope_mode="selected_window")
        button = fixture.click_button
        self.assertEqual(fixture.click_text_value[0], "Record next preview click")
        button.configure.reset_mock()
        fixture.click_text_get.reset_mock()
        fixture.state["update_mouse_record_controls"]()
        self.assertTrue(fixture.click_text_get.called)
        self.assertEqual(button.configure.call_args.kwargs["state"], "normal")

        self.assertTrue(fixture.commands["Record next preview click"]())
        fixture.canvas.focus_set()
        self.assertEqual(fixture.click_text_value[0], "Cancel preview click")
        button.configure.reset_mock()
        fixture.click_text_get.reset_mock()
        fixture.state["update_mouse_record_controls"]()
        self.assertEqual(fixture.click_text_value[0], "Cancel preview click")
        self.assertTrue(fixture.click_text_get.called)
        self.assertEqual(button.configure.call_args.kwargs["state"], "normal")

        event = self._preview_click_event(fixture, 40, 20)
        self.assertEqual(fixture.state["begin"](event), "break")
        self.assertEqual(fixture.state["finish"](event), "break")
        self.assertEqual(len(fixture.project.examples), 1)
        button.configure.reset_mock()
        fixture.click_text_get.reset_mock()
        fixture.state["update_mouse_record_controls"]()
        self.assertEqual(fixture.click_text_value[0], "Record next preview click")
        self.assertTrue(fixture.click_text_get.called)
        self.assertEqual(button.configure.call_args.kwargs["state"], "disabled")

    def test_preview_click_records_only_strength_once_on_the_current_frame(self):
        for x, percent in ((4, -100), (40, 0), (75, 100)):
            with self.subTest(x=x, percent=percent):
                fixture = self._fixture(scope_mode="selected_window")
                frame = fixture.state["frame"]
                captures = []
                original_capture = fixture.project.capture_aligned

                def capture_spy(captured_frame, **values):
                    captures.append((captured_frame, dict(values)))
                    return original_capture(captured_frame, **values)

                fixture.project.capture_aligned = capture_spy
                self._arm_preview_click(fixture)
                self.assertEqual(
                    fixture.state["visual_mouse_click_text"].set.call_args.args[0],
                    "Cancel preview click",
                )
                event = self._preview_click_event(fixture, x, 20)
                self.assertEqual(fixture.state["begin"](event), "break")
                press = fixture.state["visual_mouse_click_press"]
                self.assertTrue(press["valid"])
                self.assertNotIn("x", press)
                self.assertNotIn("y", press)
                self.assertNotIn("point", press)
                self.assertEqual(fixture.state["finish"](event), "break")

                self.assertEqual(len(fixture.project.examples), 1)
                self.assertEqual(
                    (fixture.project.examples[0].action,
                     fixture.project.examples[0].input_source),
                    (percent / 100.0, "mouse"),
                )
                self.assertEqual(len(captures), 1)
                self.assertIs(captures[0][0], frame)
                self.assertEqual(captures[0][1]["mouse_strength_percent"], percent)
                self.assertNotIn("mouse_action", captures[0][1])
                self.assertFalse(
                    {"x", "y", "point", "cursor", "path"} & set(captures[0][1])
                )
                self.assertIsNone(fixture.state["visual_mouse_click_press"])
                self.assertIsNone(fixture.state["visual_mouse_click_binding"])
                self.assertFalse(fixture.commands["Record next preview click"]())
                self.assertEqual(len(fixture.project.examples), 1)

    def test_preview_click_stays_armed_until_a_fresh_continuous_frame_is_clicked(self):
        fixture = self._fixture(scope_mode="selected_window")
        first_frame = fixture.state["frame"]
        next_frame = Image.new("RGB", (80, 60), "blue")
        next_frame.putdata([
            (20, 35, 60) if (x // 8 + y // 8) % 2 else (240, 210, 150)
            for y in range(60) for x in range(80)
        ])
        self.addCleanup(next_frame.close)
        captures = []
        original_capture = fixture.project.capture_aligned

        def capture_spy(captured_frame, **values):
            captures.append((captured_frame, dict(values)))
            return original_capture(captured_frame, **values)

        fixture.project.capture_aligned = capture_spy
        self._arm_preview_click(fixture)
        fixture.state["frame"] = next_frame
        fixture.state["photo"] = fixture.photo.__class__()
        fixture.state["visual_frame_id"] = 2
        fixture.state["visual_frame_captured_at_ms"] = 20
        fixture.state["visual_frame_captured_at_monotonic"] = 1.020
        fixture.clock[0] = 1.020
        self.assertTrue(fixture.state["bind_visual_alignment_frame"]())
        fixture.state["update_mouse_record_controls"]()
        self.assertIsNotNone(fixture.state["visual_mouse_click_binding"])
        self.assertEqual(len(fixture.project.examples), 0)

        event = self._preview_click_event(fixture, 75, 20)
        self.assertEqual(fixture.state["begin"](event), "break")
        self.assertEqual(fixture.state["finish"](event), "break")
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertIs(captures[0][0], next_frame)
        self.assertIsNot(captures[0][0], first_frame)
        self.assertEqual(captures[0][1]["frame_id"], 2)
        self.assertEqual(captures[0][1]["frame_timestamp_ms"], 20)
        self.assertEqual(captures[0][1]["mouse_strength_percent"], 100)
        self.assertEqual(
            (fixture.project.examples[0].action, fixture.project.examples[0].input_source),
            (1.0, "mouse"),
        )

    def test_preview_click_rejects_missing_focus_repeat_press_drag_and_outside(self):
        unfocused = self._fixture(scope_mode="selected_window")
        self.assertTrue(unfocused.commands["Record next preview click"]())
        event = self._preview_click_event(unfocused, 40, 20)
        self.assertEqual(unfocused.state["begin"](event), "break")
        self.assertEqual(unfocused.state["finish"](event), "break")
        self.assertEqual(unfocused.project.examples, ())
        self.assertIn(
            "Click not recorded. Use a fresh frame and click once inside the teaching box.",
            [call.args[0] for call in unfocused.state["status"].set.call_args_list if call.args],
        )

        repeated = self._fixture(scope_mode="selected_window")
        self._arm_preview_click(repeated)
        event = self._preview_click_event(repeated, 40, 20)
        self.assertEqual(repeated.state["begin"](event), "break")
        self.assertTrue(repeated.state["visual_mouse_click_press"]["valid"])
        self.assertEqual(repeated.state["begin"](event), "break")
        self.assertFalse(repeated.state["visual_mouse_click_press"]["valid"])
        self.assertEqual(repeated.state["finish"](event), "break")
        self.assertEqual(repeated.project.examples, ())
        self.assertFalse(repeated.commands["Record next preview click"]())
        self.assertEqual(repeated.project.examples, ())

        dragged = self._fixture(scope_mode="selected_window")
        self._arm_preview_click(dragged)
        event = self._preview_click_event(dragged, 40, 20)
        self.assertEqual(dragged.state["begin"](event), "break")
        self.assertEqual(
            dragged.state["drag"](self._preview_click_event(dragged, 41, 20)),
            "break",
        )
        self.assertEqual(dragged.state["finish"](event), "break")
        self.assertEqual(dragged.project.examples, ())

        outside = self._fixture(scope_mode="selected_window")
        self._arm_preview_click(outside)
        event = self._preview_click_event(outside, 3, 20)
        self.assertEqual(outside.state["begin"](event), "break")
        self.assertEqual(outside.state["finish"](event), "break")
        self.assertEqual(outside.project.examples, ())

    def test_preview_click_rejects_scope_changes_and_masked_regions(self):
        for changed in (
                "focus", "focus-none", "focus-error", "consent", "source", "label",
                "mask", "frame", "photo", "display-size", "generation"):
            with self.subTest(changed=changed):
                fixture = self._fixture(scope_mode="selected_window")
                self._arm_preview_click(fixture)
                event = self._preview_click_event(fixture, 40, 20)
                self.assertEqual(fixture.state["begin"](event), "break")
                if changed == "focus":
                    fixture.state["root"].focus_get = lambda: object()
                elif changed == "focus-none":
                    fixture.state["root"].focus_get = lambda: None
                elif changed == "focus-error":
                    def stale_focus_name():
                        raise KeyError("synthetic invalid focus name")
                    fixture.state["root"].focus_get = stale_focus_name
                elif changed == "consent":
                    fixture.consent[0] = False
                elif changed == "source":
                    fixture.selected_source[0] = "keyboard"
                elif changed == "label":
                    fixture.label_value[0] = "replacement label"
                elif changed == "mask":
                    fixture.state["vision_masks"] = ((10, 10, 12, 12),)
                elif changed == "frame":
                    fixture.state["visual_frame_id"] = 2
                elif changed == "photo":
                    fixture.state["photo"] = SimpleNamespace(
                        width=lambda: 80, height=lambda: 60,
                    )
                elif changed == "display-size":
                    fixture.photo.width_value = 81
                else:
                    fixture.state["visual_scope_generation"] = 2
                self.assertEqual(fixture.state["finish"](event), "break")
                self.assertEqual(fixture.project.examples, ())
                self.assertIsNone(fixture.state["visual_mouse_click_binding"])

        masked = self._fixture(scope_mode="selected_window")
        masks = ((10, 10, 12, 12),)
        masked.state["vision_masks"] = masks
        masked.context["masks"] = masks
        self._arm_preview_click(masked)
        event = self._preview_click_event(masked, 10, 10)
        self.assertEqual(masked.state["begin"](event), "break")
        self.assertEqual(masked.state["finish"](event), "break")
        self.assertEqual(masked.project.examples, ())

    def test_cancelled_preview_click_leaves_unarmed_selection_gesture_unchanged(self):
        fixture = self._fixture(scope_mode="selected_window")
        self._arm_preview_click(fixture)
        self.assertIs(fixture.commands["Cancel preview click"](), False)
        self.assertIsNone(fixture.state["visual_mouse_click_binding"])
        self.assertIsNone(fixture.state["visual_mouse_click_press"])
        self.assertEqual(
            fixture.state["visual_mouse_click_text"].set.call_args.args[0],
            "Record next preview click",
        )
        event = self._preview_click_event(fixture, 22, 18)
        self.assertIsNone(fixture.state["begin"](event))
        self.assertEqual(fixture.state["start"], (22, 18))
        self.assertTrue(fixture.state["invalidate_analysis"].called)
        self.assertEqual(fixture.project.examples, ())

if __name__ == "__main__":
    unittest.main()
# Signature: OpenAI-Codex_SourceCode01
