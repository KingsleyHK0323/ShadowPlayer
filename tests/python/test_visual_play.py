"""Headless visual play checks. OpenAI-Codex_vision; embedded integration OpenAI-Codex."""

import ast
import sys
import time
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker import visual_play as play
from shadowplayer_worker.play_style import PlayStyle

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


class EmbeddedControllerTests(unittest.TestCase):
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

    def test_controller_rejects_unbounded_embedded_modes(self):
        for mode in ("Human", "Visual", "AI"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                play.EmbeddedPlayController(object(), mode, PlayStyle(), lambda _: None,
                                            lambda _reason: None, lambda _policy: None)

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
        self.assertIn("publish_quality", call_names(nested["start"]))
        self.assertIn("activate", call_names(nested["start"]))
        self.assertIn("clear", call_names(nested["stop"]))
        self.assertNotIn("publish_quality", call_names(nested["stop"]))
        self.assertIn("format_quality_summary", call_names(nested["publish_quality"]))
        start_calls = call_names(nested["start"])
        self.assertIn("askokcancel", start_calls)
        start_prompt = min(node.lineno for node in ast.walk(nested["start"])
                           if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Attribute)
                           and node.func.attr == "askokcancel")
        start_clear = min(node.lineno for node in ast.walk(nested["start"])
                          if isinstance(node, ast.Call)
                          and isinstance(node.func, ast.Attribute)
                          and node.func.attr == "clear")
        self.assertLess(start_prompt, start_clear)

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
