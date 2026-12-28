"""Headless visual play checks.

OpenAI-Codex_vision; supplement inputs by OpenAI-Codex_beta_teach_inputs;
transactional controller by OpenAI-Codex_beta_controller; joystick conflict regression by OpenAI-Codex_Source_Code_01.
OpenAI-Codex_SourceCode04
OpenAI-Codex_SourceCode03
"""

import ast
import io
import sys
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from queue import Queue
from threading import Event, Thread
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app.training_ui import training_palette
from shadowplayer_worker.devices import input_devices as devices
from shadowplayer_worker.practice import visual_play as play
from shadowplayer_worker.learning.play_style import PlayStyle

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


class EmbeddedControllerTests(unittest.TestCase):
    def test_learning_guidance_distinguishes_untrained_single_class_and_ready(self):
        policy = PlayStyle()
        self.assertIn("0 of at least 12", play.imitation_policy_description(policy))
        for index in range(policy.MIN_SAMPLES):
            policy.record(index, 20, 40, 1)
        self.assertFalse(policy.train())
        self.assertIn("two different actions", play.imitation_policy_description(policy))
        policy.record(20, -20, 40, -1)
        self.assertIn("no trained model", play.imitation_policy_description(policy))
        self.assertTrue(policy.train())
        self.assertIn("Start Imitate", play.imitation_policy_description(policy))
        unavailable = SimpleNamespace(ready=False, strategy_name="Temporal imitation (unavailable)")
        self.assertIn("Temporal", play.imitation_policy_description(unavailable))
        self.assertIn("no other strategy", play.imitation_policy_description(unavailable))
        self.assertIn("whole round", play.embedded_learning_guide("Teach"))
        self.assertIn("Export selected", play.embedded_learning_guide("Teach"))
        self.assertIn("load or export", play.embedded_learning_guide("Imitation"))

    def test_embedded_learning_guides_explain_model_readiness_in_all_five_languages(self):
        # OpenAI-Codex_SourceCode01: keep the existing confirmation, score and export controls in the guide.
        from shadowplayer_worker.app.training_ui import training_text

        ready_to_export = "To export the Signal Catch model ZIP, PlayStyle must be ready."
        imitate_ready = "Imitate uses only the selected, ready strategy on the in-app canvas."
        teach = play.embedded_learning_guide("Teach")
        imitate = play.embedded_learning_guide("Imitation")
        self.assertIn("Start Teach asks before replacing samples. Scores count catches.", teach)
        self.assertIn(
            "If PlayStyle is untrained and space remains, choose Start supplementary Teach… for varied actions.",
            teach,
        )
        self.assertIn("Pending samples enter the model only after you review and confirm the whole round.", teach)
        self.assertIn("Pending samples do not change the model until confirmed.", imitate)
        self.assertLess(teach.index(ready_to_export), teach.index("Export selected…"))
        traditional_export = "PlayStyle 就緒後，才可匯出 Signal Catch 模型 ZIP。"
        traditional_imitate = "模仿只會在 App 內畫布使用已選且就緒的策略。"
        # OpenAI-Codex_SourceCode04: verify the displayed confirmation wording in each language.
        for code, export_gate, imitation_opening, teach_confirmation, imitate_confirmation in (
            ("en-US", ready_to_export, imitate_ready,
             "Pending samples enter the model only after you review and confirm the whole round.",
             "Pending samples do not change the model until confirmed."),
            ("en-GB", ready_to_export, imitate_ready,
             "Pending samples enter the model only after you review and confirm the whole round.",
             "Pending samples do not change the model until confirmed."),
            ("zh-HK", traditional_export, traditional_imitate,
             "覆核並確認整個回合後，待處理樣本才會加入模型。", "待確認樣本不會改變模型。"),
            ("zh-TW", traditional_export, traditional_imitate,
             "覆核並確認整個回合後，待處理樣本才會加入模型。", "待確認樣本不會改變模型。"),
            ("zh-CN", "PlayStyle 就绪后，才可导出 Signal Catch 模型 ZIP。",
             "模仿只会在 App 内画布使用已选且就绪的策略。",
             "复核并确认整个回合后，待处理样本才会加入模型。", "待确认样本不会改变模型。"),
        ):
            with self.subTest(language=code):
                localized_teach = training_text(teach, code)
                localized_imitate = training_text(imitate, code)
                self.assertEqual(training_text(ready_to_export, code), export_gate)
                self.assertIn(teach_confirmation, localized_teach)
                self.assertIn(imitate_confirmation, localized_imitate)
                self.assertLess(localized_teach.index(export_gate),
                                localized_teach.index(training_text("Export selected…", code)))
                self.assertTrue(localized_imitate.startswith(imitation_opening))
                self.assertTrue(localized_imitate.endswith(export_gate))

    def test_embedded_untrained_teach_summary_keeps_numeric_and_diversity_reasons(self):
        # OpenAI-Codex_SourceCode01
        header = "Round complete. The score shows catches for this round. PlayStyle is not ready."
        add_examples = (
            "Keep your samples. Choose Start supplementary Teach… to add varied actions, then review the round."
        )
        sample_limit = "The sample limit is reached. Review your samples in Learning data before recording again."
        for count, varied, reason, next_step in (
            (1, False, "PlayStyle is untrained. 1 of at least 12 examples are recorded.", add_examples),
            (11, True, "PlayStyle is untrained. 11 of at least 12 examples are recorded.", add_examples),
            (12, False, "PlayStyle needs at least two different actions.", add_examples),
            (13, True, "PlayStyle has no trained model yet.", add_examples),
            (PlayStyle.CAPACITY, False, "PlayStyle needs at least two different actions.", sample_limit),
        ):
            with self.subTest(count=count, varied=varied):
                policy = PlayStyle()
                for index in range(count):
                    policy.record(index, 20, 40, -1 if varied and index % 2 else 1)
                self.assertFalse(policy.ready)
                self.assertEqual(play.embedded_untrained_teach_summary(policy), "\n".join((
                    header, reason, next_step,
                )))

    def test_imitation_refusal_explains_support_without_fallback(self):
        for reason, message in (
                ("untrained", "not been trained"),
                ("insufficient_support", "too few nearby"),
                ("conflicting_actions", "conflicting actions")):
            with self.subTest(reason=reason):
                policy = SimpleNamespace(
                    predict_supported_with_reason=Mock(return_value=(None, reason)),
                    predict_supported=Mock(return_value=0), predict=Mock(return_value=0),
                )
                with self.assertRaisesRegex(play.UnsupportedImitationAction, message):
                    play.resolve_imitation_action(policy, 10, 20)
                policy.predict_supported_with_reason.assert_called_once_with(10, 20)
                policy.predict_supported.assert_not_called()
                policy.predict.assert_not_called()
        neutral = SimpleNamespace(predict_supported_with_reason=lambda *_: (0.0, "supported"))
        self.assertIs(type(play.resolve_imitation_action(neutral, 0, 20)), float)

    # OpenAI-Codex_SourceCode04
    def test_teach_settings_vertical_scrollbar_scales_only_unit_requests(self):
        for args, expected in (
            (("scroll", "-1", "units"), ("scroll", -24, "units")),
            (("scroll", "2", "units"), ("scroll", 48, "units")),
            (("scroll", "0", "units"), ("scroll", 0, "units")),
            (("scroll", -2, "units"), ("scroll", -48, "units")),
            (("scroll", "-1", "pages"), ("scroll", "-1", "pages")),
            (("scroll", "2", "pages"), ("scroll", "2", "pages")),
            (("moveto", "0.375"), ("moveto", "0.375")),
        ):
            with self.subTest(args=args):
                self.assertEqual(play._input_settings_vertical_scroll_args(*args), expected)

    def test_teach_settings_wires_only_the_vertical_scrollbar_through_the_adapter(self):
        tree = ast.parse(Path(play.__file__).read_text(encoding="utf-8"))
        settings = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "open_input_settings")
        targets = {"vertical_scrollbar", "horizontal_scrollbar"}
        assignments = [node for node in settings.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id in targets
                               for target in node.targets)]
        fixture = compile(ast.Module(body=assignments, type_ignores=[]), "<teach-settings-scrollbar>", "exec")
        canvas = Mock()
        ttk = SimpleNamespace(Scrollbar=Mock())
        exec(fixture, dict(
            ttk=ttk, scroll_area=object(), settings_canvas=canvas,
            _input_settings_vertical_scroll_args=play._input_settings_vertical_scroll_args,
        ))
        commands = {entry.kwargs["orient"]: entry.kwargs["command"] for entry in ttk.Scrollbar.call_args_list}
        self.assertEqual(set(commands), {"vertical", "horizontal"})
        commands["vertical"]("scroll", "-1", "units")
        canvas.yview.assert_called_once_with("scroll", -24, "units")
        commands["horizontal"]("scroll", "-1", "units")
        canvas.xview.assert_called_once_with("scroll", "-1", "units")

    # OpenAI-Codex_SourceCode01
    def _embedded_button_environment(self):
        return dict(
            tk=SimpleNamespace(Button=Mock(side_effect=lambda *args, **kwargs: Mock())),
            training_palette=training_palette,
            training_font=Mock(return_value=("Test", 11)),
            bind_training_text=lambda widget, *args, **kwargs: widget,
            bind_training_wrap=Mock(),
            root=object(),
            surface=object(),
        )

    def test_embedded_navigation_buttons_only_change_pages(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        factory = next(node for node in main.body
                       if isinstance(node, ast.FunctionDef) and node.name == "page_button")
        links = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.ListComp)
            and any(isinstance(target, ast.Name) and target.id == "links"
                    for target in node.targets)
        )
        code = compile(ast.Module(body=[factory, links], type_ignores=[]), "<navigation>", "exec")
        for mode, expected in (("Teach", ("imitate", "learning_data")),
                               ("Imitation", ("teach", "learning_data"))):
            with self.subTest(mode=mode):
                navigate = Mock()
                env = self._embedded_button_environment()
                env.update(navigation=object(), embedded_learning_links=play.embedded_learning_links,
                           embedded_mode=mode, navigate_to_page=navigate)
                exec(code, env)
                navigate.assert_not_called()
                button_calls = env["tk"].Button.call_args_list
                self.assertEqual(len(button_calls), 2)
                for button_call in button_calls:
                    self.assertIs(button_call.args[0], env["navigation"])
                    self.assertIs(button_call.kwargs["takefocus"], True)
                    button_call.kwargs["command"]()
                self.assertEqual(tuple(call.args[0] for call in navigate.call_args_list), expected)
        with self.assertRaises(ValueError):
            play.embedded_learning_links("unknown")

    def test_interrupted_teach_rows_are_delivered_once_without_training(self):
        policy = PlayStyle()
        policy.record(10.0, 12.5, 52.0, 1)
        handoff = play._TeachDemonstrationHandoff()
        handoff.begin_round()
        game = SimpleNamespace(mode="Teach")
        callback = Mock()

        self.assertTrue(handoff.publish(
            game, policy, callback, "manual_keyboard", completed=False,
        ))
        self.assertFalse(handoff.publish(
            game, policy, callback, "manual_keyboard", completed=False,
        ))
        callback.assert_called_once_with(
            policy, ((0.0, 12.5, 52.0, 1),), "manual_keyboard", completed=False,
        )
        self.assertFalse(policy.ready)
        self.assertEqual(policy.recorded_samples(), ((0.0, 12.5, 52.0, 1),))

    def test_stop_cleanup_completes_before_and_survives_notification_error(self):
        events = []

        def cleanup():
            events.append("cleanup")

        def notify():
            events.append("notify")
            raise RuntimeError("simulated UI refresh failure")

        self.assertFalse(play._cleanup_then_notify(cleanup, notify))
        self.assertEqual(events, ["cleanup", "notify"])

    def test_stop_paths_handoff_only_a_teach_round_and_start_resets_delivery(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        def calls(node):
            return [child for child in ast.walk(node) if isinstance(child, ast.Call)]

        stop_calls = calls(nested["stop"])
        self.assertTrue(any(
            isinstance(call.func, ast.Name) and call.func.id == "_cleanup_then_notify"
            for call in stop_calls
        ))
        self.assertTrue(any(
            isinstance(call.func, ast.Attribute)
            and call.func.attr == "publish"
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "teach_handoff"
            for call in stop_calls
        ))
        self.assertTrue(any(
            isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "teach_source"
                    for target in node.targets)
            and any(isinstance(child, ast.Name) and child.id == "input_source_category"
                    for child in ast.walk(node.value))
            for node in ast.walk(nested["stop"])
        ))
        start_calls = calls(nested["start"])
        self.assertTrue(any(
            isinstance(call.func, ast.Attribute)
            and call.func.attr == "begin_round"
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "teach_handoff"
            for call in start_calls
        ))
        canvas_focus_bind = next(node for node in ast.walk(main)
                                 if isinstance(node, ast.Call)
                                 and isinstance(node.func, ast.Attribute)
                                 and node.func.attr == "bind"
                                 and len(node.args) >= 2
                                 and isinstance(node.args[0], ast.Constant)
                                 and node.args[0].value == "<FocusOut>")
        self.assertTrue(any(
            isinstance(call.func, ast.Name) and call.func.id == "stop"
            for call in calls(canvas_focus_bind)
        ))
        embedded_escape = next(node for node in ast.walk(main)
                               if isinstance(node, ast.Call)
                               and isinstance(node.func, ast.Attribute)
                               and node.func.attr == "bind"
                               and len(node.args) >= 2
                               and isinstance(node.args[0], ast.Constant)
                               and node.args[0].value == "<Escape>")
        self.assertTrue(any(
            isinstance(call.func, ast.Name) and call.func.id == "stop"
            for call in calls(embedded_escape)
        ))

    def test_same_policy_instance_refreshes_availability_without_stopping(self):
        policy = PlayStyle()
        button = Mock()
        stop = Mock()
        refresh = lambda: button.configure(
            state="normal" if policy.ready else "disabled",
        )
        controller = play.EmbeddedPlayController(
            object(), "Imitation", policy, Mock(), stop, Mock(), refresh,
        )
        controller.refresh_policy_state()
        button.configure.assert_called_with(state="disabled")

        for index in range(12):
            action = -1 if index < 6 else 1
            policy.record(index / 30, action * 30, 50, action)
        self.assertTrue(policy.train())
        controller.refresh_policy_state()
        button.configure.assert_called_with(state="normal")

        policy.clear()
        controller.refresh_policy_state()
        button.configure.assert_called_with(state="disabled")
        stop.assert_not_called()

    def test_v5_multi_strategy_import_is_reserved_for_main_shell(self):
        from types import SimpleNamespace
        package = SimpleNamespace(
            package_version=5, model=PlayStyle(), temporal_model=None,
            sample_sources=("reviewed_ai_annotation",),
        )
        self.assertTrue(play.requires_strategy_aware_import(package))
        self.assertFalse(play.requires_strategy_aware_import(PlayStyle()))

        source = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        transfer = next(node for node in ast.walk(main)
                        if isinstance(node, ast.FunctionDef) and node.name == "transfer")
        calls = [node for node in ast.walk(transfer)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
        guard_line = min(node.lineno for node in calls
                         if node.func.id == "requires_strategy_aware_import")
        replacement_line = min(node.lineno for node in ast.walk(transfer)
                               if isinstance(node, ast.Assign)
                               and any(isinstance(target, ast.Name) and target.id == "policy"
                                       for target in node.targets))
        self.assertLess(guard_line, replacement_line)

    def test_policy_description_reports_actual_selected_strategy(self):
        temporal = SimpleNamespace(ready=True, strategy_name="Temporal imitation")
        unavailable = SimpleNamespace(ready=False, strategy_name="Temporal imitation (unavailable)")
        self.assertIn("Temporal imitation", play.imitation_policy_description(temporal))
        self.assertIn("no other strategy", play.imitation_policy_description(unavailable))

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

    def test_controller_round_activity_requires_strict_readable_evidence(self):
        args = (object(), "Teach", PlayStyle(), Mock(), Mock(), Mock())
        self.assertIsNone(play.EmbeddedPlayController(*args).round_active)
        self.assertIsNone(play.EmbeddedPlayController(*args, get_round_active=False).round_active)
        read_activity = Mock(side_effect=(True, False, None, 0, 1, RuntimeError("unavailable")))
        controller = play.EmbeddedPlayController(*args, get_round_active=read_activity)
        self.assertIs(controller.round_active, True)
        self.assertIs(controller.round_active, False)
        for _ in range(4):
            self.assertIsNone(controller.round_active)
        self.assertEqual(read_activity.call_count, 6)
        with self.assertRaises(AttributeError):
            controller.round_active = False

    def test_supplement_controller_is_optional_and_teach_only(self):
        supplement_start = Mock(return_value=True)
        supplement_active = Mock(return_value=True)
        current_policy = PlayStyle()
        replace_policy = Mock()
        teach = play.EmbeddedPlayController(
            object(), "Teach", current_policy, Mock(), Mock(), replace_policy,
            start_supplement=supplement_start,
            get_supplement_active=supplement_active,
        )
        self.assertTrue(teach.start_supplement(12, 4))
        supplement_start.assert_called_once_with(12, 4)
        self.assertTrue(teach.supplement_active)
        supplement_active.assert_called_once_with()
        candidate = PlayStyle()
        candidate.reset = Mock()
        self.assertFalse(teach.set_policy(candidate))
        self.assertIs(teach.policy, current_policy)
        candidate.reset.assert_not_called()
        replace_policy.assert_not_called()

        imitate_start = Mock(return_value=True)
        imitate = play.EmbeddedPlayController(
            object(), "Imitation", PlayStyle(), Mock(), Mock(), Mock(),
            start_supplement=imitate_start,
        )
        self.assertFalse(imitate.start_supplement(12, 4))
        imitate_start.assert_not_called()
        self.assertFalse(imitate.supplement_active)
        no_callback = play.EmbeddedPlayController(
            object(), "Teach", PlayStyle(), Mock(), Mock(), Mock(),
        )
        self.assertFalse(no_callback.start_supplement(12, 4))
        self.assertFalse(no_callback.supplement_active)

    def test_supplement_round_preserves_typed_actions_and_never_drops_capacity_rows(self):
        supplement = play._SupplementRound(12, 4)
        supplement.append(80.0, 12.5, 44.0, -1, "manual_keyboard")
        supplement.append(80.025, 13.0, 44.5, 0.4, "manual_pointer")
        self.assertEqual(supplement.rows[0], (0.0, 12.5, 44.0, -1))
        self.assertAlmostEqual(supplement.rows[1][0], 0.025)
        self.assertEqual(supplement.rows[1][1:], (13.0, 44.5, 0.4))
        self.assertIs(type(supplement.rows[0][3]), int)
        self.assertIs(type(supplement.rows[1][3]), float)
        self.assertEqual(supplement.sample_sources, ["manual_keyboard", "manual_pointer"])
        stopped = supplement.outcome("stop")
        self.assertEqual(stopped.reason, "stop")
        self.assertFalse(stopped.completed)
        self.assertEqual(stopped.round_id, 12)

        capacity = play._SupplementRound(13, 4)
        for index in range(capacity.CAPACITY):
            capacity.append(100.0 + index / 30, 0, 10, 0, "manual_keyboard")
        self.assertTrue(capacity.full)
        self.assertEqual(len(capacity.rows), 2048)
        self.assertEqual(len(capacity.sample_sources), 2048)
        with self.assertRaises(OverflowError):
            capacity.append(200.0, 0, 10, 0, "manual_keyboard")
        self.assertEqual(len(capacity.rows), 2048)

    def test_supplement_start_ids_actions_and_reason_mapping_are_strict(self):
        for round_id, revision in ((0, 0), (True, 0), (1, -1), (1, False)):
            with self.subTest(round_id=round_id, revision=revision), self.assertRaises(ValueError):
                play._SupplementRound(round_id, revision)
        supplement = play._SupplementRound(1, 0)
        for action in (True, 2, float("nan"), 1.01):
            with self.subTest(action=action), self.assertRaises(ValueError):
                supplement.append(1.0, 0, 10, action, "manual_keyboard")
        with self.assertRaises(ValueError):
            supplement.append(1.0, 0, 10, 0, "unknown")
        for message, reason in (
                ("complete", "stop"), ("incomplete", "stop"),
                ("user stopped", "stop"), ("Escape pressed", "escape"),
                ("Focus lost", "focus"), ("Page navigation", "page"),
                ("Window closed", "close"), ("Source unavailable", "unavailable"),
                ("Capture failed", "capture"), ("capacity reached", "capacity"),
                ("invalid input", "invalid")):
            with self.subTest(message=message):
                self.assertEqual(play._supplement_stop_reason(message), reason)

    def test_supplement_input_sources_follow_active_values_and_preserve_cancellation(self):
        sources, active = play._control_contributor_sources((
            ("Keyboard", 0), ("Mouse / touchpad pointer", 0.5),
            ("Game controller", 0),
        ))
        self.assertEqual(sources, frozenset({"Mouse / touchpad pointer"}))
        self.assertEqual(active, sources)
        self.assertEqual(play.input_source_category(sources), "manual_pointer")

        neutral, active = play._control_contributor_sources((
            ("Keyboard", 0), ("Game controller", 0),
        ))
        self.assertEqual(neutral, frozenset({"Keyboard", "Game controller"}))
        self.assertEqual(active, frozenset())
        self.assertEqual(play._supplement_source_category(neutral), "mixed")

        opposing, active = play._control_contributor_sources((
            ("Keyboard", 1), ("Mouse / touchpad pointer", -1),
        ))
        self.assertEqual(devices.combine_controls((1, -1)), 0.0)
        self.assertEqual(opposing, frozenset({"Keyboard", "Mouse / touchpad pointer"}))
        self.assertEqual(active, opposing)
        self.assertEqual(play._supplement_source_category(opposing), "mixed")

        for pointer_value in (-1.0, 0.0, 0.484375, 1.0):
            contributors, _active = play._control_contributor_sources((
                ("Keyboard", -1), ("Mouse / touchpad pointer", pointer_value),
            ))
            self.assertEqual(
                devices.combine_controls((-1, pointer_value)),
                0.0 if pointer_value == 1.0 else -1.0,
            )
            self.assertEqual(
                play._supplement_source_category(contributors),
                "mixed" if pointer_value not in (0.0,) else "manual_keyboard",
            )

        control, _active = play._control_contributor_sources((
            ("Keyboard", 1), ("Mouse / touchpad pointer", -1),
        ))
        self.assertEqual(devices.combine_controls((1, -1)), 0.0)
        self.assertEqual(control, frozenset({"Keyboard", "Mouse / touchpad pointer"}))
        self.assertEqual(play._supplement_source_category(control), "mixed")

        self.assertEqual(play._supplement_source_category({
            "Mouse / touchpad pointer", "Stylus / pen",
        }), "mixed")
        self.assertEqual(play._supplement_source_category({
            "Game controller", "Steering wheel",
        }), "mixed")

    def test_supplement_taps_only_override_confirmed_neutral_control(self):
        self.assertEqual(play._supplement_action(0.4, 1, short_press=True), 0.4)
        self.assertIs(type(play._supplement_action(None, 1)), int)
        self.assertEqual(play._supplement_action(0.0, 1), 0.0)
        self.assertEqual(play._supplement_action(0.0, 1, short_press=True), 1.0)
        self.assertEqual(play._supplement_action(0.0, 0, short_press=False), 0.0)

        history = devices.TimedControlHistory()
        history.record(1.0, 0.0, {"Keyboard", "Game controller"}, active_sources=())
        self.assertTrue(play._has_unopposed_keyboard_tap(
            [(1.1, 1.12, "Right")], 1, None, 1.2, history,
        ))
        history.record(1.11, 0.4, {"Keyboard", "Game controller"},
                       active_sources={"Game controller"})
        self.assertFalse(play._has_unopposed_keyboard_tap(
            [(1.1, 1.12, "Right")], 1, None, 1.2, history,
        ))

    def test_capture_timestamps_must_be_finite_and_inside_the_request_interval(self):
        self.assertTrue(play._capture_timestamp_is_valid(2.0, 2.01, 2.02))
        self.assertFalse(play._capture_timestamp_is_valid(2.0, 1.999, 2.02))
        self.assertFalse(play._capture_timestamp_is_valid(2.0, 2.021, 2.02))
        self.assertFalse(play._capture_timestamp_is_valid(2.0, float("nan"), 2.02))
        self.assertFalse(play._capture_timestamp_is_valid(2.0, True, 2.02))

        source = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        tick = next(node for node in ast.walk(main)
                    if isinstance(node, ast.FunctionDef) and node.name == "tick")
        self.assertIn("_capture_timestamp_is_valid", {
            node.func.id for node in ast.walk(tick)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        })

    def test_pointer_wait_has_no_round_or_frame_capture_until_a_source_is_available(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        waiting = nested["await_supplement_source"]
        calls = [node for node in ast.walk(waiting) if isinstance(node, ast.Call)]
        call_names = {
            node.func.id if isinstance(node.func, ast.Name)
            else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            for node in calls
        }
        self.assertIn("poll", call_names)
        self.assertIn("after", call_names)
        self.assertNotIn("request", call_names)
        self.assertNotIn("Round", call_names)
        self.assertNotIn("SignalCatchSession", call_names)
        self.assertTrue(any(
            isinstance(node, ast.Constant) and isinstance(node.value, str)
            and "no frame is being captured" in node.value
            for node in ast.walk(waiting)
        ))
        canvas_escape = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "bind"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "canvas"
            and node.args and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "<Escape>"
        )
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "stop"
            for node in ast.walk(canvas_escape)
        ))

    def test_supplement_path_preserves_policy_and_uses_only_its_completion_callback(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        self.assertIn("supplement_finished", {
            argument.arg for argument in main.args.kwonlyargs
        })
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        start = nested["start_supplement_round"]
        start_calls = {
            call.func.attr if isinstance(call.func, ast.Attribute)
            else call.func.id if isinstance(call.func, ast.Name) else ""
            for call in ast.walk(start) if isinstance(call, ast.Call)
        }
        self.assertNotIn("policy_changed", start_calls)
        self.assertNotIn("publish_quality", start_calls)
        self.assertFalse(any(
            isinstance(call.func, ast.Attribute) and call.func.attr == "clear"
            and isinstance(call.func.value, ast.Name) and call.func.value.id == "policy"
            for call in ast.walk(start) if isinstance(call, ast.Call)
        ))
        self.assertFalse(any(
            isinstance(call.func, ast.Attribute) and call.func.attr == "train"
            and isinstance(call.func.value, ast.Name) and call.func.value.id == "policy"
            for call in ast.walk(start) if isinstance(call, ast.Call)
        ))

        stop = nested["stop"]
        reset_guard = next(
            node for node in ast.walk(stop)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "finishing_supplement"
            and any(isinstance(operator, ast.Is) for operator in node.test.ops)
            and any(isinstance(value, ast.Constant) and value.value is None
                    for value in node.test.comparators)
        )
        reset_calls = {
            call.func.attr if isinstance(call.func, ast.Attribute)
            else call.func.id if isinstance(call.func, ast.Name) else ""
            for call in ast.walk(reset_guard) if isinstance(call, ast.Call)
        }
        self.assertIn("reset_policy", reset_calls)
        self.assertTrue(any(
            isinstance(call.func, ast.Name) and call.func.id == "getattr"
            and len(call.args) > 1 and isinstance(call.args[1], ast.Constant)
            and call.args[1].value == "reset"
            for call in ast.walk(reset_guard) if isinstance(call, ast.Call)
        ))
        cleanup_call = next(node for node in ast.walk(stop)
                            if isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Name)
                            and node.func.id == "_cleanup_then_notify")
        self.assertEqual(ast.unparse(cleanup_call.args[0]), "finish_stop")
        self.assertEqual(ast.unparse(cleanup_call.args[1]), "notify")

    def test_controller_rejects_unbounded_embedded_modes(self):
        for mode in ("Human", "Visual", "AI"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                play.EmbeddedPlayController(object(), mode, PlayStyle(), lambda _: None,
                                            lambda _reason: None, lambda _policy: None)

    def _transaction_controller(self, policy, replace_policy, *, refresh=None,
                                get_policy=None, get_supplement_active=None,
                                start=None, start_supplement=None, stop=None):
        return play.EmbeddedPlayController(
            object(), "Imitation", policy,
            start or (lambda _mode: "started"),
            stop or (lambda _reason: None),
            replace_policy,
            refresh,
            start_supplement,
            get_supplement_active,
            get_policy,
        )

    def test_transactional_replacement_commits_twice_without_resetting_candidates(self):
        class Candidate:
            def __init__(self):
                self.reset_calls = 0

            def reset(self):
                self.reset_calls += 1

        original, first, second = Candidate(), Candidate(), Candidate()
        host_policy = original
        refreshes = []

        def replace(candidate):
            nonlocal host_policy
            host_policy = candidate
            return host_policy

        controller = self._transaction_controller(
            original, replace, refresh=lambda: refreshes.append(controller.policy),
            get_policy=lambda: host_policy,
        )

        self.assertTrue(controller.replace_policy_transactionally(first))
        self.assertIs(controller.policy, first)
        self.assertIs(host_policy, first)
        self.assertTrue(controller.replace_policy_transactionally(second))
        self.assertIs(controller.policy, second)
        self.assertIs(host_policy, second)
        self.assertEqual(refreshes, [first, second])
        self.assertEqual((original.reset_calls, first.reset_calls, second.reset_calls), (0, 0, 0))

    def test_transactional_replacement_recovers_after_rejection_and_allows_retry(self):
        original, candidate = object(), object()
        host_policy = original
        rejected = False

        def replace(proposed):
            nonlocal host_policy, rejected
            if proposed is candidate and not rejected:
                rejected = True
                return False
            host_policy = proposed
            return host_policy

        controller = self._transaction_controller(
            original, replace, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)
        self.assertTrue(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, candidate)
        self.assertIs(host_policy, candidate)

    def test_transactional_replacement_restores_host_that_wrote_then_rejected(self):
        original, candidate = object(), object()
        host_policy = original
        rejected = False

        def replace(proposed):
            nonlocal host_policy, rejected
            host_policy = proposed
            if proposed is candidate and not rejected:
                rejected = True
                return False
            return host_policy

        controller = self._transaction_controller(
            original, replace, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)
        self.assertTrue(controller.replace_policy_transactionally(candidate))
        self.assertIs(host_policy, candidate)

    def test_transactional_replacement_restores_host_that_wrote_then_raised(self):
        original, candidate = object(), object()
        host_policy = original
        raised = False

        def replace(proposed):
            nonlocal host_policy, raised
            host_policy = proposed
            if proposed is candidate and not raised:
                raised = True
                raise RuntimeError("failure after host write")
            return host_policy

        controller = self._transaction_controller(
            original, replace, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)
        self.assertTrue(controller.replace_policy_transactionally(candidate))
        self.assertIs(host_policy, candidate)

    def test_transactional_replacement_restores_host_that_raised_before_write(self):
        original, candidate = object(), object()
        host_policy = original
        raised = False

        def replace(proposed):
            nonlocal host_policy, raised
            if proposed is candidate and not raised:
                raised = True
                raise RuntimeError("failure before host write")
            host_policy = proposed
            return host_policy

        controller = self._transaction_controller(
            original, replace, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)

    def test_transactional_replacement_rolls_back_when_refresh_raises(self):
        original, candidate = object(), object()
        host_policy = original
        refresh_count = 0

        def replace(proposed):
            nonlocal host_policy
            host_policy = proposed
            return host_policy

        def refresh():
            nonlocal refresh_count
            refresh_count += 1
            if refresh_count == 1:
                raise RuntimeError("refresh failed after host write")

        controller = self._transaction_controller(
            original, replace, refresh=refresh, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertEqual(refresh_count, 2)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)
        self.assertTrue(controller.start() == "started")

    def test_transactional_replacement_rolls_back_when_refresh_returns_false(self):
        original, candidate = object(), object()
        host_policy = original
        refresh_count = 0

        def replace(proposed):
            nonlocal host_policy
            host_policy = proposed
            return host_policy

        def refresh():
            nonlocal refresh_count
            refresh_count += 1
            return False if refresh_count == 1 else None

        controller = self._transaction_controller(
            original, replace, refresh=refresh, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertEqual(refresh_count, 2)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)

    def test_transactional_replacement_detects_host_change_during_success_refresh(self):
        original, candidate, drift = object(), object(), object()
        host_policy = original
        refresh_count = 0

        def replace(proposed):
            nonlocal host_policy
            host_policy = proposed
            return host_policy

        def refresh():
            nonlocal host_policy, refresh_count
            refresh_count += 1
            if refresh_count == 1:
                host_policy = drift

        controller = self._transaction_controller(
            original, replace, refresh=refresh, get_policy=lambda: host_policy,
        )

        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertEqual(refresh_count, 2)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)

    def test_transactional_replacement_fails_closed_if_restore_refresh_changes_host(self):
        original, candidate, drift = object(), object(), object()
        host_policy = original
        refresh_count = 0
        stopped = []

        def replace(proposed):
            nonlocal host_policy
            host_policy = proposed
            if proposed is candidate:
                return False
            return host_policy

        def refresh():
            nonlocal host_policy, refresh_count
            refresh_count += 1
            host_policy = drift

        controller = self._transaction_controller(
            original, replace, refresh=refresh, get_policy=lambda: host_policy,
            stop=lambda reason: stopped.append(reason),
        )

        with self.assertRaisesRegex(RuntimeError, "controller is disabled"):
            controller.replace_policy_transactionally(candidate)
        self.assertEqual(refresh_count, 2)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, drift)
        self.assertEqual(len(stopped), 1)

    def test_transactional_replacement_fails_closed_when_host_restore_is_rejected(self):
        original, candidate = object(), object()
        host_policy = original
        stopped = []
        starts = []

        def replace(proposed):
            nonlocal host_policy
            if proposed is candidate:
                host_policy = candidate
                raise RuntimeError("candidate write failed")
            return False

        controller = self._transaction_controller(
            original, replace,
            get_policy=lambda: host_policy,
            start=lambda _mode: starts.append("start"),
            start_supplement=lambda *_args: starts.append("supplement"),
            stop=lambda reason: stopped.append(reason),
        )

        with self.assertRaisesRegex(RuntimeError, "controller is disabled"):
            controller.replace_policy_transactionally(candidate)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, candidate)
        self.assertEqual(len(stopped), 1)
        with self.assertRaisesRegex(RuntimeError, "disabled"):
            controller.start()
        with self.assertRaisesRegex(RuntimeError, "disabled"):
            controller.start_supplement(1, 0)
        with self.assertRaisesRegex(RuntimeError, "disabled"):
            controller.replace_policy_transactionally(original)
        self.assertEqual(starts, [])

    def test_transactional_replacement_fails_closed_if_restore_writes_then_raises(self):
        original, candidate = object(), object()
        host_policy = original
        refresh_count = 0
        stopped = []

        def replace(proposed):
            nonlocal host_policy
            host_policy = proposed
            if proposed is original:
                raise RuntimeError("restore wrote then failed")
            return host_policy

        def refresh():
            nonlocal refresh_count
            refresh_count += 1
            if refresh_count == 1:
                raise RuntimeError("candidate refresh failed")

        controller = self._transaction_controller(
            original, replace, refresh=refresh, get_policy=lambda: host_policy,
            stop=lambda reason: stopped.append(reason),
        )

        with self.assertRaisesRegex(RuntimeError, "controller is disabled"):
            controller.replace_policy_transactionally(candidate)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)
        self.assertEqual(len(stopped), 1)

    def test_transactional_replacement_fails_closed_if_restore_writes_then_rejects(self):
        original, candidate = object(), object()
        host_policy = original
        refresh_count = 0
        stopped = []

        def replace(proposed):
            nonlocal host_policy
            host_policy = proposed
            if proposed is candidate:
                return host_policy
            return False

        def refresh():
            nonlocal refresh_count
            refresh_count += 1
            if refresh_count == 1:
                raise RuntimeError("candidate refresh failed")

        controller = self._transaction_controller(
            original, replace, refresh=refresh, get_policy=lambda: host_policy,
            stop=lambda reason: stopped.append(reason),
        )

        with self.assertRaisesRegex(RuntimeError, "controller is disabled"):
            controller.replace_policy_transactionally(candidate)
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)
        self.assertEqual(len(stopped), 1)

    def test_transactional_replacement_rejects_supplement_and_reentrancy(self):
        original, candidate, nested_candidate = object(), object(), object()
        host_policy = original
        calls = []
        controller = None

        def replace(proposed):
            nonlocal host_policy
            calls.append(proposed)
            if proposed is candidate:
                self.assertFalse(controller.replace_policy_transactionally(nested_candidate))
                host_policy = proposed
            return host_policy

        active_controller = self._transaction_controller(
            original, lambda proposed: calls.append(proposed) or proposed,
            get_policy=lambda: original,
            get_supplement_active=lambda: True,
        )
        self.assertFalse(active_controller.replace_policy_transactionally(candidate))
        self.assertEqual(calls, [])

        controller = self._transaction_controller(
            original, replace, get_policy=lambda: host_policy,
        )
        self.assertTrue(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, candidate)
        self.assertEqual(calls, [candidate])

    def test_transactional_replacement_without_getter_requires_restore_identity(self):
        original, candidate = object(), object()
        host_policy = original
        rejected = False

        def replace(proposed):
            nonlocal host_policy, rejected
            host_policy = proposed
            if proposed is candidate and not rejected:
                rejected = True
                return False
            return host_policy

        controller = self._transaction_controller(original, replace)
        self.assertFalse(controller.replace_policy_transactionally(candidate))
        self.assertIs(controller.policy, original)
        self.assertIs(host_policy, original)

    def test_embedded_controls_cannot_restart_a_failed_policy_controller(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        page_assignments = {
            node.targets[0].id: node for node in ast.walk(main)
            if isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("selected_label", "embedded_start_button")
            and not (isinstance(node.value, ast.Constant) and node.value.value is None)
        }
        ui_nodes = [
            nested["page_button"], nested["start_embedded_play"],
            nested["refresh_embedded_start_button"], page_assignments["selected_label"],
            page_assignments["embedded_start_button"],
        ]
        env = self._embedded_button_environment()
        policy = PlayStyle()
        status = Mock()
        env.update(controls=object(), embedded_mode="Teach", policy=policy,
                   guidance_status=None, status=status)
        exec(compile(ast.Module(body=ui_nodes, type_ignores=[]), "<start button>", "exec"), env)
        start, stop, supplement = Mock(return_value=True), Mock(), Mock()
        controller = play.EmbeddedPlayController(
            env["surface"], "Teach", policy, start, stop, Mock(return_value=False),
            env["refresh_embedded_start_button"], supplement, get_policy=lambda: policy,
        )
        env["controller"] = controller
        button = env["embedded_start_button"]
        button_call = env["tk"].Button.call_args
        self.assertEqual(button_call.kwargs["text"], "Start Teach")
        self.assertIs(button_call.kwargs["takefocus"], True)
        command = button_call.kwargs["command"]
        controller.refresh_policy_state()
        button.configure.assert_called_with(state="normal")
        self.assertIs(command(), True)
        start.assert_called_once_with("Teach")
        start.reset_mock()

        with self.assertRaisesRegex(RuntimeError, "controller is disabled"):
            controller.replace_policy_transactionally(PlayStyle())
        stop.assert_called_once()
        button.configure.assert_called_with(state="disabled")
        self.assertIs(command(), False)
        status.set.assert_called_once_with(
            "This controller is disabled because its policy could not be restored safely.",
        )
        button.configure.assert_called_with(state="disabled")
        start.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "disabled"):
            controller.start_supplement(1, 0)
        supplement.assert_not_called()

        supplement_start = nested["start_supplement_round"]
        self.assertIn("_require_policy_controller_usable", {
            node.attr for node in ast.walk(supplement_start)
            if isinstance(node, ast.Attribute)
        })

    def test_teach_quality_is_published_on_capture_and_reset_without_gui(self):
        source_path = Path(play.__file__).resolve()
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        def call_names(node):
            return {
                child.func.id if isinstance(child.func, ast.Name)
                else child.func.attr if isinstance(child.func, ast.Attribute) else ""
                for child in ast.walk(node) if isinstance(child, ast.Call)
            }

        self.assertIn("quality_changed", {arg.arg for arg in main.args.kwonlyargs})
        self.assertIn("publish_quality", call_names(nested["tick"]))
        self.assertIn("quality_summary", {
            node.attr for node in ast.walk(nested["tick"]) if isinstance(node, ast.Attribute)
        })
        self.assertNotIn("publish_quality", call_names(nested["start"]))
        self.assertIn("activate", call_names(nested["start"]))
        self.assertIn("clear", call_names(nested["stop"]))
        self.assertNotIn("publish_quality", call_names(nested["stop"]))
        self.assertIn("format_quality_summary", call_names(nested["publish_quality"]))
        start_calls = call_names(nested["start"])
        self.assertIn("askokcancel", start_calls)
        def clears_policy(node):
            return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "policy"
                    and node.func.attr == "clear")

        self.assertFalse(any(clears_policy(node) for node in ast.walk(nested["start"])))
        tick_nodes = tuple(ast.walk(nested["tick"]))
        advance = next(node for node in tick_nodes
                       if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                       and node.func.id == "_advance_teach_step")
        reset = next(node for node in tick_nodes if clears_policy(node))
        self.assertLess(advance.lineno, reset.lineno)

        transfer = nested["transfer"]
        transfer_load = min(node.lineno for node in ast.walk(transfer)
                            if isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Name)
                            and node.func.id == "load_package")
        transfer_prompt = min(node.lineno for node in ast.walk(transfer)
                              if isinstance(node, ast.Call)
                              and isinstance(node.func, ast.Attribute)
                              and node.func.attr == "askokcancel"
                              and node.lineno > transfer_load)
        transfer_replace = min(node.lineno for node in ast.walk(transfer)
                               if isinstance(node, ast.Assign)
                               and any(isinstance(target, ast.Name) and target.id == "policy"
                                       for target in node.targets)
                               and isinstance(node.value, ast.Name)
                               and node.value.id == "candidate")
        self.assertLess(transfer_load, transfer_prompt)
        self.assertLess(transfer_prompt, transfer_replace)



class TeachCommitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Exercise the real callbacks with a synthetic clock, canvas and device backend.
        source = Path(play.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = (
            "canvas_has_focus", "current_continuous_values", "current_teach_state",
            "current_teach_control", "sync_teach_input", "publish_quality", "stop",
            "tick", "start", "begin_supplement_capture", "await_supplement_source",
            "start_supplement_round", "notify_teach_round_started", "record_supplement_key", "key_down", "key_up",
            "get_round_active", "notify_activity_changed",
        )
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        factory = ast.parse(
            "def bind():\n"
            "    game = pending = session = capture_requested_at = supplement_round = None\n"
            "    latest_device_control = input_diagnostic = None\n"
            "    previous = last_device_poll_at = 0.0\n"
            "    notifying_activity = False\n"
        ).body[0]
        factory.body.extend(callbacks[name] for name in names)
        factory.body.extend(ast.parse(
            "return SimpleNamespace(start=start, tick=tick, stop=stop, game=lambda: game,\n"
            "                       start_supplement=start_supplement_round,\n"
            "                       get_round_active=get_round_active,\n"
            "                       key_down=key_down, key_up=key_up)"
        ).body)
        cls.code = compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])),
                           "<teach-commit>", "exec")

    def _make_teach(self, sources, *, joystick=None, consent=True, policy=None, standalone=False):
        from shadowplayer_worker.devices.human_input import HumanInputTimeline, format_quality_summary

        clock = SimpleNamespace(now=1.0)
        canvas = Mock()
        canvas.winfo_id.return_value = 1
        canvas.winfo_width.return_value = play.WIDTH
        canvas.winfo_height.return_value = play.HEIGHT
        root = Mock()
        root.focus_get.return_value = None
        root.after.return_value = "teach-timer"
        canvas.focus_set.side_effect = lambda: setattr(root.focus_get, "return_value", canvas)
        capture = Mock()
        capture.generation = 1
        capture.busy = False
        capture.request.return_value = True
        backend = Mock(slot_label="synthetic slot")
        backend.poll.return_value = ({}, {0: "disconnected"}) if joystick is None else (
            {0: devices.JoystickReading((joystick,) * 6, 0)}, {0: "connected"},
        )
        inputs = devices.InputDeviceSession(joystick_backend=backend)
        inputs.configure(sources)
        if policy is None:
            policy = PlayStyle()
            for index in range(policy.MIN_SAMPLES):
                direction = -1 if index % 2 == 0 else 1
                policy.record(index / 30, direction * 35, 120, direction)
            self.assertTrue(policy.train())
        timeline = HumanInputTimeline()
        policy.teach_quality = dict(timeline.quality_summary, observations=policy.MIN_SAMPLES,
                                    direction_labels=policy.MIN_SAMPLES)
        old_data = (policy.recorded_samples(), policy.trained_samples() if policy.ready else None,
                    policy.teach_quality.copy())
        observer = Mock(active=True)
        observer.observe.side_effect = lambda _image, at: SimpleNamespace(captured_at=at, dx=20, dy=120)
        env = dict(
            vars(play), SimpleNamespace=SimpleNamespace, root=root, canvas=canvas,
            sys=SimpleNamespace(platform="linux", stderr=io.StringIO()),
            time=SimpleNamespace(monotonic=lambda: clock.now),
            embedded_mode=None if standalone else "Teach",
            standalone=standalone, controller=None, messagebox=Mock(), policy=policy,
            policy_changed=Mock(), quality_changed=Mock(), demonstration_changed=Mock(),
            supplement_finished=Mock(), round_stopped=None, quality_status=Mock(),
            on_teach_round_started=Mock(), on_activity_changed=Mock(),
            status=Mock(), input_status=Mock(), results=Mock(), scores={}, draw=Mock(), print=Mock(),
            keys=set(), keyboard_keys=set(), tk=SimpleNamespace(TclError=RuntimeError),
            training_text=lambda message: message, format_quality_summary=format_quality_summary,
            input_timeline=timeline, timed_controls=devices.TimedControlHistory(),
            input_session=inputs, SOURCE_KEYBOARD=devices.SOURCE_KEYBOARD,
            combine_controls=devices.combine_controls, teach_handoff=play._TeachDemonstrationHandoff(),
            SignalCatchSession=lambda: observer, capture_worker=capture, canvas_capture=Mock(),
        )
        env["messagebox"].askokcancel.return_value = consent
        exec(self.code, env)
        return env["bind"](), env, clock, backend, old_data

    @staticmethod
    def _start(driver, *, supplement=False):
        pillow = ModuleType("PIL")
        pillow.ImageChops = object()
        with patch.dict(sys.modules, {"PIL": pillow}):
            if supplement:
                driver.start_supplement(1, 0)
            else:
                driver.start("Teach")

    @staticmethod
    def _frame(driver, env, clock, *, request, captured, received):
        worker = env["capture_worker"]
        clock.now = request
        worker.poll.return_value = None
        driver.tick()
        clock.now = received
        worker.poll.return_value = (worker.generation, object(), captured, None)
        driver.tick()

    def _assert_original_demonstration(self, env, old_data):
        policy = env["policy"]
        trained = policy.trained_samples() if policy.ready else None
        self.assertEqual((policy.recorded_samples(), trained, policy.teach_quality), old_data)
        env["policy_changed"].assert_not_called()
        env["quality_changed"].assert_not_called()
        env["demonstration_changed"].assert_not_called()

    def test_started_teach_canvas_is_bound_to_the_exact_round_even_with_existing_focus(self):
        # OpenAI-Codex_SourceCode01: cover ordinary, recording and waiting supplement starts.
        for supplement, source in (
            (False, devices.SOURCE_KEYBOARD), (True, devices.SOURCE_KEYBOARD),
            (True, devices.SOURCE_SHARED_POINTER),
        ):
            with self.subTest(supplement=supplement, source=source):
                driver, env, _clock, _backend, old_data = self._make_teach((source,))
                canvas = env["canvas"]
                env["root"].focus_get.return_value = canvas
                started = env["on_teach_round_started"]
                self._start(driver, supplement=supplement)
                started.assert_called_once()
                reported_board, first_current = started.call_args.args
                self.assertIs(reported_board, canvas)
                self.assertIs(first_current(), True)
                if source == devices.SOURCE_SHARED_POINTER:
                    self.assertIsNone(driver.game())
                else:
                    self.assertIsNotNone(driver.game())
                env["capture_worker"].request.assert_not_called()

                driver.stop("Stopped")
                self.assertIs(first_current(), False)
                self.assertIs(env["root"].focus_get(), canvas)
                self._start(driver, supplement=supplement)
                self.assertEqual(started.call_count, 2)
                reported_board, second_current = started.call_args.args
                self.assertIs(reported_board, canvas)
                self.assertIs(first_current(), False)
                self.assertIs(second_current(), True)
                self._assert_original_demonstration(env, old_data)

    # OpenAI-Codex_SourceCode04: exercise the actual round callbacks without Tk or device reads.
    def test_round_activity_reports_prepared_rounds_and_waiting_supplements(self):
        for supplement, source in (
            (False, devices.SOURCE_KEYBOARD), (True, devices.SOURCE_KEYBOARD),
            (True, devices.SOURCE_SHARED_POINTER),
        ):
            with self.subTest(supplement=supplement, source=source):
                driver, env, _clock, _backend, old_data = self._make_teach((source,))
                controller = play.EmbeddedPlayController(
                    object(), "Teach", env["policy"], driver.start, driver.stop, Mock(),
                    get_round_active=driver.get_round_active,
                )
                states = []

                def observe():
                    states.append((
                        controller.round_active,
                        env["root"].after.call_count,
                        env["root"].after_cancel.call_args,
                        env["input_session"].active,
                        env["supplement_finished"].call_count,
                    ))

                env["on_activity_changed"].side_effect = observe
                self.assertIs(controller.round_active, False)
                self._start(driver, supplement=supplement)
                self.assertIs(controller.round_active, True)
                self.assertEqual(len(states), 1)
                self.assertEqual(states[0][:3], (True, 1, None))
                if source == devices.SOURCE_SHARED_POINTER:
                    self.assertIsNone(driver.game())
                controller.stop()
                self.assertIs(controller.round_active, False)
                controller.stop()
                self.assertEqual(len(states), 2)
                self.assertEqual(states[1][:2], (False, 1))
                self.assertEqual(states[1][2].args, ("teach-timer",))
                self.assertIs(states[1][3], False)
                self.assertEqual(states[1][4], int(supplement))
                self.assertEqual(env["on_activity_changed"].call_count, 2)
                self._assert_original_demonstration(env, old_data)

    def test_activity_notification_cannot_reenter_round_operations_or_prevent_stop(self):
        driver, env, _clock, _backend, old_data = self._make_teach((devices.SOURCE_KEYBOARD,))
        attempts = []

        def observer():
            attempts.append((driver.get_round_active(), driver.start("Teach"),
                             driver.start_supplement(2, 0), driver.stop("Nested stop")))
            raise RuntimeError("refresh failed")

        env["on_activity_changed"].side_effect = observer
        self._start(driver)
        self.assertIs(driver.get_round_active(), True)
        driver.stop("Stopped")
        self.assertIs(driver.get_round_active(), False)
        self.assertEqual(attempts, [(True, False, False, False), (False, False, False, False)])
        env["root"].after_cancel.assert_called_once_with("teach-timer")
        self._assert_original_demonstration(env, old_data)

    def test_failed_round_scheduling_publishes_idle_after_cleanup(self):
        for supplement, source in (
            (False, devices.SOURCE_KEYBOARD), (True, devices.SOURCE_KEYBOARD),
            (True, devices.SOURCE_SHARED_POINTER),
        ):
            with self.subTest(supplement=supplement, source=source):
                driver, env, _clock, _backend, old_data = self._make_teach((source,))
                states = []
                env["root"].after.side_effect = RuntimeError("scheduling failed")
                env["on_activity_changed"].side_effect = lambda: states.append(
                    (driver.get_round_active(), env["input_session"].active),
                )
                if supplement:
                    self._start(driver, supplement=True)
                else:
                    with self.assertRaisesRegex(RuntimeError, "scheduling failed"):
                        self._start(driver)
                self.assertEqual(states, [(False, False)])
                self.assertIsNone(driver.game())
                env["on_teach_round_started"].assert_not_called()
                env["capture_worker"].request.assert_not_called()
                self._assert_original_demonstration(env, old_data)

    def test_cancelled_teach_start_does_not_schedule_canvas_reveal(self):
        driver, env, _clock, _backend, old_data = self._make_teach((devices.SOURCE_KEYBOARD,), consent=False)
        self._start(driver)
        env["on_teach_round_started"].assert_not_called()
        env["on_activity_changed"].assert_not_called()
        self.assertIs(driver.get_round_active(), False)
        self.assertIsNone(driver.game())
        self._assert_original_demonstration(env, old_data)

    def test_teach_replacement_copy_keeps_cancel_default_and_the_old_ready_text(self):
        untrained_template = (
            "When this Teach round records its first sample, it will replace all {0} in-memory samples. "
            "You cannot export this untrained model as a learning ZIP. Cancel to keep your samples."
        )
        ready_prompt = (
            "When this Teach round records its first sample, it will replace the current "
            "12 in-memory samples and model. Export the learning ZIP first if you want to keep them."
        )
        for standalone, ready, consent in (
            (False, False, False), (True, False, False), (False, False, True), (False, True, False),
        ):
            with self.subTest(standalone=standalone, ready=ready, consent=consent):
                policy = None
                if not ready:
                    policy = PlayStyle()
                    policy.record(0, -30, 120, -1)
                driver, env, clock, _backend, old_data = self._make_teach(
                    (devices.SOURCE_KEYBOARD,), consent=consent, policy=policy, standalone=standalone,
                )
                env["training_text"] = Mock(side_effect=lambda message: message)
                self._start(driver)
                env["messagebox"].askokcancel.assert_called_once_with(
                    "Replace Signal Catch demonstration", ready_prompt if ready else untrained_template.format(1),
                    parent=env["root"], default="cancel",
                )
                if standalone:
                    env["training_text"].assert_not_called()
                elif not ready:
                    env["training_text"].assert_called_with(untrained_template)
                self._assert_original_demonstration(env, old_data)
                if not consent:
                    self.assertIsNone(driver.game())
                    env["root"].after.assert_not_called()
                    continue
                right = SimpleNamespace(keysym="Right")
                clock.now = 1.010
                driver.key_down(right)
                clock.now = 1.020
                driver.key_up(right)
                self._frame(driver, env, clock, request=1.035, captured=1.045, received=1.050)
                self.assertEqual([row[3] for row in policy.recorded_samples()], [1])
                self.assertFalse(policy.ready)
                env["policy_changed"].assert_called_once_with(policy, "teach_reset")

    def test_empty_teach_starts_without_a_replacement_prompt(self):
        driver, env, _clock, _backend, old_data = self._make_teach(
            (devices.SOURCE_KEYBOARD,), consent=False, policy=PlayStyle(),
        )
        self._start(driver)
        self.assertIsNotNone(driver.game())
        env["messagebox"].askokcancel.assert_not_called()
        self._assert_original_demonstration(env, old_data)

    def test_completed_single_sample_teach_uses_local_guidance_only_when_installed(self):
        for has_supplement in (False, True):
            with self.subTest(has_supplement=has_supplement):
                policy = PlayStyle()
                driver, env, clock, _backend, _old_data = self._make_teach(
                    (devices.SOURCE_KEYBOARD,), policy=policy,
                )
                if not has_supplement:
                    env["supplement_finished"] = None
                self._start(driver)
                game = driver.game()
                game.drops = len(play.COURSE) - 1
                game.y = play.PAD_Y - play.RADIUS
                right = SimpleNamespace(keysym="Right")
                clock.now = 1.010
                driver.key_down(right)
                clock.now = 1.020
                driver.key_up(right)
                self._frame(driver, env, clock, request=1.035, captured=1.045, received=1.050)
                self.assertIsNone(driver.game())
                self.assertEqual(policy.sample_count, 1)
                self.assertFalse(policy.ready)
                status = env["status"].set.call_args.args[0]
                self.assertNotIn("Return to Teach", status)
                self.assertEqual(status.splitlines()[:2], [
                    "Round complete. The score shows catches for this round. PlayStyle is not ready.",
                    "PlayStyle is untrained. 1 of at least 12 examples are recorded.",
                ])
                self.assertEqual(len(status.splitlines()), 3 if has_supplement else 2)
                self.assertEqual("Start supplementary Teach…" in status, has_supplement)
                env["demonstration_changed"].assert_called_once()
                self.assertIs(env["demonstration_changed"].call_args.kwargs["completed"], True)

    def test_no_available_input_or_no_consent_preserves_the_original_demonstration(self):
        for sources, consent, focused, should_poll in (
            ((), True, True, False),
            (("Game controller",), False, True, False),
            (("Game controller",), True, False, False),
            (("Game controller",), True, True, True),
            (("Game controller", "Steering wheel"), True, True, True),
        ):
            with self.subTest(sources=sources, consent=consent, focused=focused):
                driver, env, clock, backend, old_data = self._make_teach(sources, consent=consent)
                self._start(driver)
                self._assert_original_demonstration(env, old_data)
                confirmation = env["messagebox"].askokcancel
                if sources:
                    confirmation.assert_called_once()
                    self.assertEqual(confirmation.call_args.kwargs,
                                     {"parent": env["root"], "default": "cancel"})
                else:
                    confirmation.assert_not_called()
                if not consent:
                    env["canvas"].focus_set.assert_not_called()
                    env["status"].set.assert_called_with(
                        "Teach round cancelled. The current demonstration and model were kept."
                    )
                if sources and consent:
                    if not focused:
                        env["root"].focus_get.return_value = None
                    clock.now = 1.035
                    driver.tick()
                else:
                    self.assertIsNone(driver.game())
                if should_poll:
                    backend.poll.assert_called_once()
                    self.assertEqual(backend.poll.call_args.kwargs, {"enabled": True, "focused": True})
                    self.assertIn("every selected input source is unavailable",
                                  env["status"].set.call_args.args[0])
                else:
                    backend.poll.assert_not_called()
                env["capture_worker"].request.assert_not_called()
                self._assert_original_demonstration(env, old_data)
                self.assertIsNone(driver.game())

    def test_round_with_no_observed_pointer_action_does_not_retrain_the_old_model(self):
        driver, env, clock, backend, old_data = self._make_teach((devices.SOURCE_SHARED_POINTER,))
        self._start(driver)
        game = driver.game()
        game.drops = len(play.COURSE) - 1
        game.y = play.PAD_Y - play.RADIUS
        self._frame(driver, env, clock, request=1.035, captured=1.045, received=1.050)
        self.assertEqual(game.drops, len(play.COURSE))
        self.assertIsNone(driver.game())
        env["status"].set.assert_called_with(
            "Round complete. The score shows catches for this round. "
            "No validated demonstration was recorded. The current model was kept.",
        )
        backend.poll.assert_not_called()
        self._assert_original_demonstration(env, old_data)

    def test_first_applied_short_tap_replaces_the_model_with_only_real_keyboard_rows(self):
        driver, env, clock, backend, old_data = self._make_teach(("Keyboard", "Game controller"))
        self._start(driver)
        self._assert_original_demonstration(env, old_data)
        right = SimpleNamespace(keysym="Right")
        clock.now = 1.010
        driver.key_down(right)
        clock.now = 1.020
        driver.key_up(right)
        self._frame(driver, env, clock, request=1.035, captured=1.045, received=1.050)
        self.assertGreater(driver.game().x, play.WIDTH / 2)
        env["policy_changed"].assert_called_once_with(env["policy"], "teach_reset")
        self._frame(driver, env, clock, request=1.075, captured=1.085, received=1.100)
        driver.stop("Stopped")
        rows = env["policy"].recorded_samples()
        self.assertEqual([row[3] for row in rows], [1, 0])
        self.assertIs(type(rows[1][3]), int)
        env["demonstration_changed"].assert_called_once()
        self.assertEqual(env["demonstration_changed"].call_args.args[1], rows)
        self.assertEqual(env["demonstration_changed"].call_args.kwargs["sample_sources"], ("manual_keyboard",) * 2)
        self.assertIs(env["demonstration_changed"].call_args.kwargs["completed"], False)
        self.assertFalse(env["policy"].ready)
        self.assertTrue(backend.poll.called)

    def test_first_advance_exception_keeps_the_original_demonstration(self):
        driver, env, clock, _backend, old_data = self._make_teach(("Keyboard",))
        self._start(driver)
        advance = Mock(side_effect=ValueError("synthetic step rejected"))
        driver.game().advance = advance
        self._frame(driver, env, clock, request=1.035, captured=1.045, received=1.050)
        advance.assert_called_once()
        self.assertEqual(advance.call_args.args[0], 0)
        self.assertIs(type(advance.call_args.args[0]), int)
        self.assertIsNone(driver.game())
        self._assert_original_demonstration(env, old_data)

    def test_expired_or_rejected_steps_do_not_add_rows_to_either_teach_route(self):
        for supplement in (False, True):
            for late in (False, True):
                with self.subTest(supplement=supplement, late=late):
                    driver, env, clock, backend, old_data = self._make_teach(
                        ("Game controller",), joystick=32767,
                    )
                    self._start(driver, supplement=supplement)
                    self._frame(driver, env, clock, request=1.035, captured=1.045, received=1.050)
                    game = driver.game()
                    self.assertGreater(game.seconds, 0)
                    self.assertEqual(game.x, play.WIDTH / 2)
                    advance = Mock(side_effect=ValueError("synthetic step rejected"))
                    game.advance = advance
                    backend.poll.return_value = (
                        {0: devices.JoystickReading((65535,) * 6, 0)}, {0: "connected"},
                    )
                    self._frame(driver, env, clock, request=1.075, captured=1.085,
                                received=1.155 if late else 1.100)
                    self.assertIsNone(driver.game())
                    if late:
                        advance.assert_not_called()
                    else:
                        advance.assert_called_once()
                        self.assertEqual(advance.call_args.args[0], 1.0)
                    if supplement:
                        env["supplement_finished"].assert_called_once()
                        outcome = env["supplement_finished"].call_args.args[0]
                        self.assertFalse(outcome.completed)
                        self.assertEqual(outcome.reason, "capture" if late else "invalid")
                        self.assertEqual(outcome.sample_sources, ("manual_game_controller",))
                        rows = outcome.rows
                        self._assert_original_demonstration(env, old_data)
                    else:
                        env["demonstration_changed"].assert_called_once()
                        self.assertIs(env["demonstration_changed"].call_args.kwargs["completed"], False)
                        rows = env["demonstration_changed"].call_args.args[1]
                        self.assertEqual(rows, env["policy"].recorded_samples())
                        self.assertEqual(env["demonstration_changed"].call_args.kwargs["sample_sources"],
                                         ("manual_game_controller",))
                        env["supplement_finished"].assert_not_called()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0][3], 0.0)
                    self.assertIs(type(rows[0][3]), float)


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

    def test_marker_bounds_match_observation_and_signal_review(self):
        # OpenAI-Codex
        from shadowplayer_worker.perception.scope_reading import verify_signal_review_evidence
        from types import SimpleNamespace

        with self.frame(120, 100, 240) as image:
            signal, paddle = play.marker_bounds(image)
            self.assertEqual(signal, (111, 91, 130, 110))
            self.assertEqual(paddle, (208, 268, 272, 279))
            self.assertEqual(play.observe(image),
                             ((111 + 130 - 208 - 272) / 2, (268 + 279 - 91 - 110) / 2))
            def event(name, box, order):
                x0, y0, x1, y1 = box
                return SimpleNamespace(name=name, meaning="Visible marker", confidence=.75,
                                       bounds=(x0 / 480, y0 / 300, (x1 - x0) / 480,
                                               (y1 - y0) / 300), order=order)
            evidence = verify_signal_review_evidence(
                (), (event("signal", signal, 0), event("paddle", paddle, 1)),
                signal_box=signal, paddle_box=paddle,
                source_size=(480, 300), png_size=(480, 300),
            )
            self.assertTrue(evidence.sufficient)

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

    def test_imitation_requires_support_but_preserves_explicit_zero(self):
        class FixedPolicy:
            def __init__(self, action):
                self.action = action

            def predict(self, _dx, _dy):
                return self.action

        self.assertEqual(play.resolve_imitation_action(FixedPolicy(0), 0, 10), 0)
        self.assertEqual(play.resolve_imitation_action(FixedPolicy(0.0), 0, 10), 0.0)
        with self.assertRaisesRegex(play.UnsupportedImitationAction, "no supported action"):
            play.resolve_imitation_action(FixedPolicy(None), 0, 10)

    def test_imitation_uses_supported_prediction_for_continuous_models(self):
        policy = PlayStyle()
        for index, action in enumerate([-1.0, 1.0] * 6):
            policy.record(index / 30, 10, 44, action)
        self.assertTrue(policy.train())
        self.assertEqual(policy.predict(10, 44), 0.0)
        with self.assertRaisesRegex(play.UnsupportedImitationAction, "Unknown is not treated"):
            play.resolve_imitation_action(policy, 10, 44)

        smooth = PlayStyle()
        for index, action in enumerate([0.1, 0.2, 0.3, 0.4, 0.5, 0.6] * 2):
            smooth.record(index / 30, 10 + index % 2, 44, action)
        self.assertTrue(smooth.train())
        self.assertIsInstance(play.resolve_imitation_action(smooth, 10, 44), float)

    def test_temporal_imitation_requires_ordered_observations_and_resets_between_runs(self):
        class TemporalPolicy:
            def __init__(self):
                self.calls = []
                self.reset_count = 0

            def observe(self, timestamp, dx, dy):
                self.calls.append((timestamp, dx, dy))
                return 1 if len(self.calls) == 1 else None

            def reset(self):
                self.calls.clear()
                self.reset_count += 1

        policy = TemporalPolicy()
        with self.assertRaisesRegex(play.UnsupportedImitationAction, "requires sequential observations"):
            play.resolve_imitation_action(policy, 5, 10)
        self.assertEqual(policy.calls, [])
        self.assertEqual(play.resolve_imitation_action(policy, 5, 10, 1.25), 1)
        self.assertEqual(policy.calls, [(1.25, 5, 10)])
        with self.assertRaisesRegex(play.UnsupportedImitationAction, "Unknown is not treated"):
            play.resolve_imitation_action(policy, 5, 10, 1.3)

        policy.reset()
        self.assertEqual(policy.reset_count, 1)
        self.assertEqual(play.resolve_imitation_action(policy, 5, 10, 8.0), 1)

    def test_teach_input_provenance_is_category_only(self):
        self.assertEqual(play.input_source_category({"Keyboard"}), "manual_keyboard")
        self.assertEqual(play.input_source_category({"Mouse / touchpad pointer"}), "manual_pointer")
        self.assertEqual(play.input_source_category({"Rudder pedals"}), "manual_game_controller")
        self.assertEqual(play.input_source_category({"Keyboard", "Stylus / pen"}), "mixed")
        self.assertEqual(play.input_source_category(set()), "unknown")
        self.assertEqual(play.input_source_category({"private device name"}), "unknown")

    def test_standalone_export_reviews_and_saves_the_same_package_preview(self):
        source_path = Path(play.__file__).resolve()
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        transfer = next(node for node in ast.walk(main)
                        if isinstance(node, ast.FunctionDef) and node.name == "transfer")
        calls = sorted(
            (node for node in ast.walk(transfer) if isinstance(node, ast.Call)),
            key=lambda node: node.lineno,
        )
        prepare = next(node for node in calls
                       if isinstance(node.func, ast.Name)
                       and node.func.id == "prepare_package_preview")
        confirm = next(node for node in calls
                       if isinstance(node.func, ast.Attribute)
                       and node.func.attr == "askokcancel")
        save = next(node for node in calls
                    if isinstance(node.func, ast.Name)
                    and node.func.id == "save_package_preview")
        self.assertLess(prepare.lineno, confirm.lineno)
        self.assertLess(confirm.lineno, save.lineno)
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "format_package_preview"
            for node in ast.walk(confirm)
        ))
        self.assertIsInstance(save.args[0], ast.Name)
        self.assertEqual(save.args[0].id, "plan")
        preview_call = next(node for node in calls
                            if isinstance(node.func, ast.Name)
                            and node.func.id == "prepare_package_preview")
        keywords = {item.arg: item.value for item in preview_call.keywords}
        self.assertEqual(ast.literal_eval(keywords["source_category"]), "unknown")
        self.assertEqual(ast.literal_eval(keywords["consent_scope"]), "this_local_export_only")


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
    def test_injected_canvas_capture_receives_the_owned_widget_and_exact_size(self):
        calls = []

        class Frame:
            size = (480, 300)

            def close(self):
                self.closed = True

        frame = Frame()
        frame.closed = False

        def capture(canvas_xid, expected_size):
            calls.append((canvas_xid, expected_size))
            return frame

        worker = play.CanvasCaptureWorker(capture=capture)
        self.addCleanup(worker.close)
        self.assertTrue(worker.request(919, (480, 300)))
        deadline = time.monotonic() + 1
        result = None
        while result is None and time.monotonic() < deadline:
            result = worker.poll()
            if result is None:
                time.sleep(0.005)

        self.assertIsNotNone(result)
        self.assertEqual(calls, [(919, (480, 300))])
        self.assertEqual(result[0], worker.generation)
        self.assertIs(result[1], frame)
        self.assertIsNone(result[3])
        worker._close_frame(result[1])
        self.assertTrue(frame.closed)
        worker.invalidate()

    def test_injected_canvas_capture_rejects_and_closes_a_size_mismatch(self):
        closed = Event()

        class Frame:
            size = (479, 300)

            def close(self):
                closed.set()

        worker = play.CanvasCaptureWorker(capture=lambda _xid, _size: Frame())
        self.addCleanup(worker.close)
        self.assertTrue(worker.request(920, (480, 300)))
        deadline = time.monotonic() + 1
        result = None
        while result is None and time.monotonic() < deadline:
            result = worker.poll()
            if result is None:
                time.sleep(0.005)

        self.assertIsNotNone(result)
        self.assertIsNone(result[1])
        self.assertIn("Canvas capture size did not match", result[3])
        self.assertTrue(closed.wait(1))
        worker.invalidate()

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
        self.addCleanup(worker.close)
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
        self.addCleanup(worker.close)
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


    def test_close_wakes_idle_worker_and_rejects_further_requests(self):
        class Results(Queue):
            def __init__(self):
                super().__init__(maxsize=1)
                self.ready = Event()

            def put_nowait(self, item):
                super().put_nowait(item)
                self.ready.set()

        worker = play.CanvasCaptureWorker(lambda _handle: None)
        worker._results = Results()
        self.addCleanup(worker.close)
        self.assertTrue(worker.request(1))
        self.assertTrue(worker._results.ready.wait(1))
        thread = worker._thread
        worker.close()
        generation = worker.generation
        worker.close()
        self.assertEqual(worker.generation, generation)
        self.assertFalse(worker.request(2))
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertIsNone(worker.poll())

    def test_close_discards_a_full_request_queue_without_capturing(self):
        pending = []
        capture = Mock()

        class DeferredThread:
            def __init__(self, *, target, daemon):
                pending.append(target)

            def start(self):
                pass

        worker = play.CanvasCaptureWorker(capture)
        self.addCleanup(worker.close)
        with patch.object(play, "Thread", DeferredThread):
            self.assertTrue(worker.request(1))
            self.assertTrue(worker._requests.full())
            worker.close()
        thread = Thread(target=pending[0], daemon=True)
        thread.start()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        capture.assert_not_called()
        self.assertFalse(worker.request(2))
        self.assertIsNone(worker.poll())

    def test_close_during_capture_releases_the_late_frame_once(self):
        started, release = Event(), Event()

        class Frame:
            closes = 0

            def close(self):
                self.closes += 1

        frame = Frame()

        def capture(_handle):
            started.set()
            if not release.wait(2):
                raise TimeoutError("Synthetic capture was not released")
            return frame

        worker = play.CanvasCaptureWorker(capture)
        self.addCleanup(worker.close)
        self.addCleanup(release.set)
        self.assertTrue(worker.request(1))
        self.assertTrue(started.wait(1))
        thread = worker._thread
        worker.close()
        worker.close()
        self.assertTrue(thread.is_alive())
        self.assertFalse(worker.request(2))
        release.set()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(frame.closes, 1)
        self.assertIsNone(worker.poll())

    def test_invalidate_drains_results_and_allows_a_new_round(self):
        class Results(Queue):
            def __init__(self):
                super().__init__(maxsize=1)
                self.ready = Event()

            def put_nowait(self, item):
                super().put_nowait(item)
                self.ready.set()

        class Frame:
            closes = 0

            def close(self):
                self.closes += 1

        frames = []

        def capture(_handle):
            frame = Frame()
            frames.append(frame)
            return frame

        worker = play.CanvasCaptureWorker(capture)
        results = Results()
        worker._results = results
        self.addCleanup(worker.close)
        self.assertTrue(worker.request(1))
        self.assertTrue(results.ready.wait(1))
        first_thread = worker._thread
        worker.invalidate()
        first_thread.join(1)
        self.assertFalse(first_thread.is_alive())
        self.assertEqual(frames[0].closes, 1)
        self.assertIsNone(worker.poll())
        results.ready.clear()
        self.assertTrue(worker.request(2))
        self.assertTrue(results.ready.wait(1))
        result = worker.poll()
        self.assertIs(result[1], frames[1])
        self.assertIsNone(result[3])
        worker._close_frame(result[1])
        second_thread = worker._thread
        worker.close()
        second_thread.join(1)
        self.assertFalse(second_thread.is_alive())
        self.assertEqual([frame.closes for frame in frames], [1, 1])

    def test_canvas_destroy_closes_only_the_owned_capture(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callback = next(node for node in main.body
                        if isinstance(node, ast.FunctionDef) and node.name == "close_canvas_capture")
        bindings = [node for node in main.body if isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Attribute)
                    and node.value.func.attr == "bind"
                    and isinstance(node.value.func.value, ast.Name)
                    and node.value.func.value.id == "canvas"]
        self.assertTrue(any(
            len(node.value.args) >= 2
            and isinstance(node.value.args[0], ast.Constant)
            and node.value.args[0].value == "<Destroy>"
            and isinstance(node.value.args[1], ast.Name)
            and node.value.args[1].id == callback.name for node in bindings
        ))
        canvas, worker = object(), Mock()
        scope = {"canvas": canvas, "capture_worker": worker}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[callback], type_ignores=[])),
                     "<canvas-destroy>", "exec"), scope)
        scope[callback.name](SimpleNamespace(widget=object()))
        worker.close.assert_not_called()
        scope[callback.name](SimpleNamespace(widget=canvas))
        worker.close.assert_called_once_with()


    def test_discard_cleanup_is_unlocked_and_idempotent(self):
        # OpenAI-Codex_SourceCode03: cleanup failures cannot retain or reclose frames.
        for operation in ("invalidate", "close"):
            with self.subTest(operation=operation):
                worker = play.CanvasCaptureWorker(lambda _handle: None)
                self.addCleanup(worker.close)
                acquired = []

                class Frame:
                    def close(self):
                        locked = worker._lock.acquire(blocking=False)
                        acquired.append(locked)
                        if locked:
                            worker._lock.release()
                        raise ValueError("private synthetic detail")

                worker._results.put_nowait((worker.generation, Frame(), 0, None))
                output = io.StringIO()
                with redirect_stderr(output):
                    getattr(worker, operation)()
                    worker.close()
                    worker.close()
                self.assertEqual(acquired, [True])
                self.assertEqual(output.getvalue(), "Signal Catch frame cleanup failed.\n")
                self.assertFalse(worker.request(1))
                self.assertIsNone(worker.poll())

    def test_window_close_preserves_stop_failure_after_frame_cleanup_error(self):
        source = Path(play.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callback = next(node for node in main.body
                        if isinstance(node, ast.FunctionDef) and node.name == "close")
        failure = RuntimeError("synthetic stop failure")
        stop, root = Mock(side_effect=failure), Mock()
        worker = play.CanvasCaptureWorker(lambda _handle: None)
        self.addCleanup(worker.close)
        frame = Mock()
        frame.close.side_effect = ValueError("private synthetic detail")
        worker._results.put_nowait((worker.generation, frame, 0, None))
        scope = {"stop": stop, "capture_worker": worker, "standalone": True, "root": root}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[callback], type_ignores=[])),
                     "<window-close>", "exec"), scope)
        output = io.StringIO()
        with redirect_stderr(output), self.assertRaises(RuntimeError) as raised:
            scope["close"]()
        self.assertIs(raised.exception, failure)
        root.destroy.assert_called_once_with()
        stop.assert_called_once_with("Window closed", supplement_reason="close")
        worker.close()
        frame.close.assert_called_once_with()
        self.assertEqual(output.getvalue(), "Signal Catch frame cleanup failed.\n")


class TeachLabelEvidenceTests(unittest.TestCase):
    def test_advance_receives_aligned_action_once_for_all_teach_routes(self):
        from shadowplayer_worker.devices.human_input import HumanInputTimeline
        for route in ("standalone", "ordinary", "supplement"):
            for label, captured, expected in (((1, "manual_keyboard"), 0.0, 1),
                                              ((-0.5, "manual_pointer"), 0.75, -0.5),
                                              ((0.0, "manual_pointer"), 1.0, 0.0),
                                              (None, -0.25, -0.25), (None, None, 0)):
                with self.subTest(route=route, label=label):
                    game = Mock()
                    play._advance_teach_step(game, label, captured, 0.025)
                    game.advance.assert_called_once_with(expected, 0.025)
                    self.assertIs(type(game.advance.call_args.args[0]), type(expected))
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.sample(1.0, 0, 100)
        timeline.record_key("Right", True, 1.01)
        timeline.record_key("Right", False, 1.02)
        game = Mock()
        for timestamp in (1.03, 1.05):
            aligned = timeline.sample(timestamp, 0, 100)
            label = play._teach_sample_label(aligned, None, ("Keyboard",), (), 0, False, 0)
            play._advance_teach_step(game, label, None, 0.025)
        self.assertEqual([call.args[0] for call in game.advance.call_args_list], [1, 0])
        tree = ast.parse(Path(play.__file__).read_text(encoding="utf-8"))
        tick = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == "tick")
        self.assertTrue(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                            and node.func.id == "_advance_teach_step" for node in ast.walk(tick)))

    def test_touch_conflict_skips_labels_for_both_teach_routes(self):
        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)
        for combined in (0.0, 0.5, -0.5):
            with self.subTest(combined=combined):
                directions, present = play._continuous_input_evidence(
                    ((devices.SOURCE_TOUCHSCREEN, combined),), pointer_conflict=True)
                self.assertEqual(directions, 3)
                self.assertIsNone(play._teach_sample_label(
                    aligned, combined, (devices.SOURCE_TOUCHSCREEN,),
                    (devices.SOURCE_TOUCHSCREEN,), directions, present, 0, True))
        source = devices.SOURCE_TOUCHSCREEN
        idle = play._selected_continuous_values((), (source,), (), active=True, has_control=True)
        self.assertEqual(idle, ())
        self.assertEqual(play._teach_sample_label(
            aligned, 0.0, (source,), (), 0, True, 0), (0.0, "manual_pointer"))
        self.assertEqual(play._selected_continuous_values(
            (), (source,), (source,), active=True, has_control=True), ())

    def test_unobserved_pointer_does_not_become_controller_neutral(self):
        source = "Game controller"

        class FakeWinMM:
            def joy_get_num_devs(self):
                return 1

            def joy_get_pos_ex(self, slot):
                return (devices.JoystickReading((32767,) * 6, 0)
                        if slot == 0 else None)

        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(FakeWinMM()),
        )
        session.configure(
            {source, devices.SOURCE_TOUCHSCREEN},
            {source: devices.JoystickBinding(
                source, axis="X", left_button=None, right_button=None, use_pov=False,
            )},
        )
        control = session.poll(focused=True)
        values = play._selected_continuous_values(
            session.last_control_values, session.enabled_sources,
            session.unavailable_sources, active=session.active,
            has_control=control is not None,
        )
        self.assertEqual(values, ((source, 0.0),))
        sources, active = play._control_contributor_sources(values)
        directions, present = play._continuous_input_evidence(values)
        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)
        self.assertEqual(
            play._teach_sample_label(
                aligned, control, sources, active, directions, present, 0,
            ),
            (0.0, "manual_game_controller"),
        )
        session.stop()

    # OpenAI-Codex_SourceCode04
    def test_teach_canvas_motion_and_leave_are_inert_without_an_active_shared_source(self):
        tree = ast.parse(Path(play.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"record_canvas_motion", "cancel_canvas_shared_pointer"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        binding = next(
            node for node in main.body if isinstance(node, ast.If)
            and any(isinstance(child, ast.Constant) and child.value == "<Motion>" for child in ast.walk(node))
        )
        fixture = compile(ast.Module(body=[*callbacks, binding], type_ignores=[]),
                          "<teach-canvas-shared-pointer-guard>", "exec")
        for state in (
            {"active": False},  # An inactive callback must not even read the source selection.
            {"active": True, "enabled_sources": frozenset((devices.SOURCE_KEYBOARD,))},
        ):
            with self.subTest(active=state["active"]):
                session = SimpleNamespace(**state)  # No input methods or sampling fields are available.
                canvas = Mock()
                inside_canvas = Mock(side_effect=AssertionError("Unexpected focus or canvas geometry check"))
                sync_pointer = Mock(side_effect=AssertionError("Unexpected Teach evidence update"))
                exec(fixture, dict(
                    canvas=canvas, input_session=session, embedded_mode="Teach",
                    SOURCE_SHARED_POINTER=devices.SOURCE_SHARED_POINTER,
                    shared_pointer_is_inside_canvas=inside_canvas, sync_pointer_change=sync_pointer,
                ))
                handlers = {registered.args[0]: registered.args[1] for registered in canvas.bind.call_args_list}
                self.assertEqual(set(handlers), {"<Motion>", "<Leave>"})
                canvas.reset_mock()
                for handler in handlers.values():
                    self.assertIsNone(handler(object()))  # No pointer coordinates are available.
                self.assertEqual(vars(session), state)
                self.assertEqual(canvas.mock_calls, [])
                inside_canvas.assert_not_called()
                sync_pointer.assert_not_called()

    def test_teach_canvas_leave_clears_shared_evidence_until_new_in_bounds_motion(self):
        tree = ast.parse(Path(play.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {
            "canvas_has_focus", "current_continuous_values", "current_teach_state", "sync_teach_input",
            "sync_pointer_change", "shared_pointer_is_inside_canvas", "cancel_canvas_shared_pointer",
            "receive_supplement_pointer", "record_canvas_motion",
        }
        callbacks = [node for node in main.body
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        binding = next(
            node for node in main.body if isinstance(node, ast.If)
            and any(isinstance(child, ast.Constant) and child.value == "<Motion>" for child in ast.walk(node))
        )
        wrapper = ast.parse("def attach_callbacks():\n    latest_device_control = None").body[0]
        wrapper.body.extend((*callbacks, binding, *ast.parse("return receive_supplement_pointer").body))
        fixture = compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])),
                          "<teach-canvas-pointer>", "exec")

        shared = devices.SOURCE_SHARED_POINTER
        canvas = Mock()
        canvas.winfo_width.return_value = 470
        canvas.winfo_height.return_value = 290
        root = Mock()
        root.focus_get.return_value = canvas
        session = devices.InputDeviceSession()
        session.configure({shared})
        history = devices.TimedControlHistory()
        env = dict(vars(play), root=root, canvas=canvas, input_session=session, timed_controls=history,
                   game=SimpleNamespace(mode="Teach"), keys=set(), embedded_mode="Teach",
                   PointerInput=devices.PointerInput, SOURCE_KEYBOARD=devices.SOURCE_KEYBOARD,
                   combine_controls=devices.combine_controls)
        exec(fixture, env)
        native_pointer = env["attach_callbacks"]()
        handlers = {registered.args[0]: registered.args[1] for registered in canvas.bind.call_args_list}
        self.assertEqual(set(handlers), {"<Motion>", "<Leave>"})

        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)

        def label_at(timestamp):
            control, sources, active = history.at_snapshot(timestamp)
            directions, present, start, overlap = history.teach_evidence_between(timestamp, timestamp)
            return play._teach_sample_label(aligned, control, sources, active, directions, present, start, overlap)

        with patch.object(devices.time, "monotonic", return_value=10.0) as clock:
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            handlers["<Motion>"](SimpleNamespace(x=360, y=150))
            self.assertEqual(label_at(10.0), (0.5, "manual_pointer"))

            clock.return_value = 10.01
            handlers["<Leave>"](SimpleNamespace(x=470, y=150))
            self.assertIs(root.focus_get(), canvas)
            self.assertTrue(session.active)
            self.assertEqual(history.at_snapshot(10.01)[1:], (frozenset(), frozenset()))
            self.assertIsNone(label_at(10.01))
            self.assertEqual(label_at(10.0), (0.5, "manual_pointer"))

            clock.return_value = 10.02
            for x, y in ((470, 150), (-1, 150), (360, 290), (360, -1)):
                with self.subTest(x=x, y=y):
                    handlers["<Motion>"](SimpleNamespace(x=x, y=y))
                    self.assertEqual(session.last_control_values, ())
                    self.assertIsNone(label_at(10.02))
            native_pointer(devices.PointerInput("touchpad", 9, 470, 150, True, phase="update"))
            self.assertEqual(session.last_control_values, ())
            self.assertIsNone(label_at(10.02))

            clock.return_value = 10.03
            handlers["<Motion>"](SimpleNamespace(x=120, y=150))
            self.assertEqual(label_at(10.03), (-0.5, "manual_pointer"))

            clock.return_value = 10.04
            root.focus_get.return_value = None
            count = history.count
            handlers["<Motion>"](SimpleNamespace(x=360, y=150))
            self.assertEqual(session.last_control_values, ())
            self.assertEqual(history.count, count)

            clock.return_value = 10.05
            root.focus_get.return_value = canvas
            session.configure({shared, devices.SOURCE_KEYBOARD})
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            env["keys"].add("Right")
            aligned.action = 1
            handlers["<Motion>"](SimpleNamespace(x=360, y=150))
            clock.return_value = 10.06
            handlers["<Leave>"](SimpleNamespace(x=470, y=150))
            self.assertEqual(history.at_snapshot(10.06)[1], {devices.SOURCE_KEYBOARD})
            self.assertEqual(label_at(10.06), (1, "manual_keyboard"))
        session.stop()

    def test_pointer_zero_label_requires_observation_or_normal_release(self):
        source = devices.SOURCE_TOUCHSCREEN

        class InertWinMM:
            def joy_get_num_devs(self):
                return 0

        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(InertWinMM()),
        )
        session.configure({source})
        self.assertEqual(
            session.poll(focused=True, paddle_x=240, canvas_width=480), 0.0,
        )
        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)

        values = play._selected_continuous_values(
            session.last_control_values, session.enabled_sources,
            session.unavailable_sources, active=session.active, has_control=True,
        )
        directions, present = play._continuous_input_evidence(values)
        sources, active = play._control_contributor_sources(values)
        self.assertEqual(values, ())
        self.assertFalse(present)
        self.assertIsNone(play._teach_sample_label(
            aligned, session.last_control_value, sources, active,
            directions, present, 0,
        ))

        session.receive_pointer(
            devices.PointerInput("touch", 7, 240, 80, True, phase="down")
        )
        session.receive_pointer(
            devices.PointerInput("touch", 7, 240, 80, False, phase="up")
        )
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.last_control_sources, frozenset())
        release_values = session.consume_teach_pointer_release_values()
        values = play._selected_continuous_values(
            session.last_control_values + release_values, session.enabled_sources,
            session.unavailable_sources, active=session.active,
            has_control=session.last_control_value is not None,
        )
        directions, present = play._continuous_input_evidence(values)
        sources, active = play._control_contributor_sources(values)
        self.assertEqual(values, ((source, 0.0),))
        self.assertTrue(present)
        self.assertEqual(play._teach_sample_label(
            aligned, session.last_control_value, sources, active,
            directions, present, 0,
        ), (0.0, "manual_pointer"))
        self.assertEqual(session.consume_teach_pointer_release_values(), ())
        session.stop()

    def test_teach_records_one_shot_pointer_release_separately(self):
        from unittest.mock import patch

        source = devices.SOURCE_TOUCHSCREEN
        session = devices.InputDeviceSession()
        session.configure({source})
        session.poll(focused=True, paddle_x=240, canvas_width=480)
        with patch.object(devices.time, "monotonic", return_value=5.0):
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, True, phase="down")
            )
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, False, phase="up")
            )
        self.assertEqual(session.last_control_values, ())
        history = devices.TimedControlHistory()
        with patch.object(devices.time, "monotonic", return_value=5.01):
            directions, present = play._record_teach_input_evidence(
                history, session, 5.01, 0.0, (), (), has_control=True,
            )
        self.assertEqual((directions, present), (0, True))
        sample = history.at_snapshot(5.01)
        self.assertEqual(sample, (0.0, frozenset((source,)), frozenset()))
        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)
        self.assertEqual(
            play._teach_sample_label(
                aligned, sample[0], sample[1], sample[2], directions, present, 0,
            ),
            (0.0, "manual_pointer"),
        )

        with patch.object(devices.time, "monotonic", return_value=5.02):
            directions, present = play._record_teach_input_evidence(
                history, session, 5.02, 0.0, (), (), has_control=True,
            )
        self.assertEqual((directions, present), (0, False))
        self.assertEqual(history.at_snapshot(5.02), (0.0, frozenset(), frozenset()))
        self.assertIsNone(play._teach_sample_label(
            aligned, 0.0, (), (), directions, present, 0,
        ))
        session.stop()

    def test_joystick_conflict_survives_interval_return_to_neutral(self):
        source = "Game controller"

        class FakeWinMM:
            def __init__(self):
                self.reading = devices.JoystickReading((32767,) * 6, 0b11)

            def joy_get_num_devs(self):
                return 1

            def joy_get_pos_ex(self, slot):
                return self.reading if slot == 0 else None

        api = FakeWinMM()
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api),
        )
        session.configure(
            {source},
            {source: devices.JoystickBinding(
                source, axis=None, left_button=0, right_button=1, use_pov=False,
            )},
        )
        history = devices.TimedControlHistory()
        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)

        def record_snapshot(target, timestamp):
            control = session.last_control_value
            sources, active = play._control_contributor_sources(
                session.last_control_values,
            )
            evidence = play._record_teach_input_evidence(
                target, session, timestamp, control, sources, active,
                has_control=control is not None,
            )
            return control, sources, active, evidence

        conflicted = session.poll(focused=True)
        self.assertEqual(conflicted, 0.0)
        self.assertIs(type(conflicted), float)
        self.assertTrue(session.last_joystick_conflict)
        _control, _sources, _active, first_evidence = record_snapshot(history, 1.0)
        self.assertEqual(first_evidence, (3, True))

        api.reading = devices.JoystickReading((32767,) * 6, 0)
        recentered = session.poll(focused=True)
        self.assertEqual(recentered, 0.0)
        self.assertIs(type(recentered), float)
        self.assertFalse(session.last_joystick_conflict)
        control, sources, active, evidence = record_snapshot(history, 1.05)
        self.assertEqual(evidence, (0, True))

        control, sources, active = history.at_snapshot(1.05)
        directions, present, start, overlap = history.teach_evidence_between(0.99, 1.05)
        self.assertEqual(directions, 3)
        self.assertTrue(present)
        self.assertTrue(overlap)
        self.assertIsNone(play._teach_sample_label(
            aligned, control, sources, active, directions, present, start, overlap,
        ))

        neutral_history = devices.TimedControlHistory()
        record_snapshot(neutral_history, 2.0)
        control, sources, active = neutral_history.at_snapshot(2.0)
        directions, present, start, overlap = neutral_history.teach_evidence_between(1.9, 2.0)
        label = play._teach_sample_label(
            aligned, control, sources, active, directions, present, start, overlap,
        )
        self.assertEqual(label, (0.0, "manual_game_controller"))
        self.assertIs(type(label[0]), float)

        self.assertIsNone(session.poll(focused=False))
        self.assertFalse(session.last_joystick_conflict)
        self.assertEqual(session.last_control_values, ())

        source_text = Path(play.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source_text)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        sync = nested["sync_teach_input"]
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_record_teach_input_evidence"
            for node in ast.walk(sync)
        ))
        tick = nested["tick"]
        focus_guard = next(
            node for node in ast.walk(tick)
            if isinstance(node, ast.If)
            and any(isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Attribute)
                    and child.func.attr == "focus_get"
                    for child in ast.walk(node.test))
            and any(isinstance(child, ast.Constant)
                    and isinstance(child.value, str)
                    and "Paused on focus loss" in child.value
                    for child in ast.walk(node))
        )
        sync_line = min(
            node.lineno for node in ast.walk(tick)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "sync_teach_input"
        )
        self.assertLess(focus_guard.lineno, sync_line)

    def test_observation_capacity_includes_skipped_intervals(self):
        supplement = play._SupplementRound(1, 0)
        handoff = play._TeachDemonstrationHandoff()
        for i in range(2048):
            if i == 1024:
                supplement.omit_observation()
                handoff.observe(None)
            else:
                supplement.append(i * 0.025, i % 10, 100, 0, "manual_keyboard")
                handoff.observe("manual_keyboard")
        self.assertTrue(supplement.full and handoff.full)
        self.assertEqual(supplement.segment_starts, [0, 1024])
        self.assertEqual(handoff.segment_starts, [0, 1024])
        with self.assertRaises(OverflowError):
            supplement.omit_observation()
        with self.assertRaises(OverflowError):
            handoff.observe(None)

    def test_one_analog_source_keeps_reversals_and_zero_as_float(self):
        timeline = __import__("shadowplayer_worker.devices.human_input", fromlist=["HumanInputTimeline"]).HumanInputTimeline()
        timeline.activate()
        history = devices.TimedControlHistory()
        source = devices.SOURCE_SHARED_POINTER
        labels = []
        for timestamp, value in ((1, -0.5), (2, 0.75), (3, 0.0)):
            mask, present = play._continuous_input_evidence(((source, value),))
            history.record(timestamp, value, (source,),
                           active_sources=(source,) if value else (),
                           continuous_directions=mask, continuous_present=present)
            control, sources, active = history.at_snapshot(timestamp)
            directions, present, start, overlap = history.teach_evidence_between(
                timeline.last_sample_at, timestamp)
            aligned = timeline.sample(timestamp, 0, 100)
            labels.append(play._teach_sample_label(
                aligned, control, sources, active, directions, present, start, overlap))
        self.assertEqual([item[0] for item in labels], [-0.5, 0.75, 0.0])
        self.assertTrue(all(type(item[0]) is float for item in labels))

    def test_simultaneous_and_mixed_conflicts_are_not_labels(self):
        aligned = SimpleNamespace(action=1, ambiguous_short_press_interval_skipped=False)
        self.assertIsNone(play._teach_sample_label(
            aligned, 0.5, ("Keyboard", "Game controller"), ("Keyboard", "Game controller"),
            1, True, 0, False))
        aligned.action = 0
        self.assertIsNone(play._teach_sample_label(
            aligned, 0.0, ("Game controller", "Steering wheel"), (),
            3, True, 0, True))
        self.assertEqual(play._teach_sample_label(
            aligned, None, ("Keyboard",), (), 0, False, 0), (0, "manual_keyboard"))
        aligned.ambiguous_short_press_interval_skipped = True
        self.assertIsNone(play._teach_sample_label(
            aligned, None, ("Keyboard",), (), 0, False, 0))

    def test_supplement_gaps_keep_indices_and_clear(self):
        supplement = play._SupplementRound(1, 0)
        supplement.omit_observation()
        supplement.append(10, 0, 100, 0, "manual_keyboard")
        supplement.omit_observation()
        supplement.omit_observation()
        supplement.append(10.04, 1, 100, 0.5, "manual_pointer")
        result = supplement.outcome("complete")
        self.assertEqual((result.omitted_count, result.segment_starts), (3, (0, 1)))
        self.assertEqual(len(result.rows), len(result.sample_sources))
        self.assertAlmostEqual(result.rows[1][0], 0.04)
        self.assertEqual(result.quality, ())
        supplement.clear()
        self.assertEqual((supplement.omitted_count, supplement.segment_starts), (0, []))

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_Observed41
# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04
