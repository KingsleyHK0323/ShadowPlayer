"""Synthetic integration contracts for the supported input methods. OpenAI-Codex_Device41."""

import ast
import inspect
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices import input_devices as devices
from shadowplayer_worker.devices.human_input import HumanInputTimeline
from shadowplayer_worker.practice import visual_play

# Mouse and touchpad share one UI setting. The other physical types retain their
# selected category without storing a hardware identity.
PHYSICAL_METHODS = (
    ("keyboard", devices.SOURCE_KEYBOARD, "manual_keyboard"),
    ("mouse", devices.SOURCE_SHARED_POINTER, "manual_pointer"),
    ("gamepad", "Game controller", "manual_game_controller"),
    ("touch", devices.SOURCE_TOUCHSCREEN, "manual_pointer"),
    ("touchpad", devices.SOURCE_SHARED_POINTER, "manual_pointer"),
    ("stylus", devices.SOURCE_STYLUS, "manual_pointer"),
    ("steering wheel", "Steering wheel", "manual_game_controller"),
    ("accelerator", "Accelerator pedal", "manual_game_controller"),
    ("brake", "Brake pedal", "manual_game_controller"),
    ("clutch", "Clutch pedal", "manual_game_controller"),
    ("shifter", "Gear shifter", "manual_game_controller"),
    ("flight stick", "Flight stick", "manual_game_controller"),
    ("throttle", "Throttle lever", "manual_game_controller"),
    ("rudder pedals", "Rudder pedals", "manual_game_controller"),
    ("arcade stick", "Arcade stick", "manual_game_controller"),
)


class _FakeWinMMApi:
    """Return only synthetic readings through the production WinMM adapter."""

    def __init__(self):
        self.readings = {}
        self.calls = []

    def joy_get_num_devs(self):
        self.calls.append(("count",))
        return devices.MAX_WINMM_SLOTS

    def joy_get_pos_ex(self, slot):
        self.calls.append(("read", slot))
        return self.readings.get(slot)


class _FakePointerBridge:
    """Record canvas bridge lifecycle without invoking a Windows API."""

    def __init__(self):
        self.attached = False
        self.installs = []
        self.uninstalls = 0

    def install(self, canvas_handle, enabled_sources):
        self.attached = True
        self.installs.append((canvas_handle, frozenset(enabled_sources)))
        return "synthetic pointer bridge"

    def uninstall(self):
        self.attached = False
        self.uninstalls += 1
        return True


def _teach_label(source_values, control, *, pointer_conflict=False):
    sources, active_sources = visual_play._control_contributor_sources(source_values)
    directions, present = visual_play._continuous_input_evidence(
        source_values, pointer_conflict=pointer_conflict,
    )
    aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)
    return visual_play._teach_sample_label(
        aligned, control, sources, active_sources, directions, present, 0,
    )


class InputMethods41Tests(unittest.TestCase):
    def test_fifteen_physical_methods_map_to_fourteen_explicit_settings(self):
        self.assertEqual(len(PHYSICAL_METHODS), 15)
        settings = {setting for _physical, setting, _family in PHYSICAL_METHODS}
        self.assertEqual(len(settings), 14)
        self.assertEqual(settings, set(devices.SUPPORTED_SOURCES))

        for physical, setting, family in PHYSICAL_METHODS:
            with self.subTest(physical=physical):
                self.assertEqual(visual_play.input_source_category((setting,)), family)

        self.assertEqual(
            visual_play.input_source_category((devices.SOURCE_KEYBOARD, devices.SOURCE_SHARED_POINTER)),
            "mixed",
        )

    def test_keyboard_requires_an_explicit_canvas_scoped_transition(self):
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(_FakeWinMMApi()),
        )
        session.configure((devices.SOURCE_KEYBOARD,))
        self.assertTrue(session.keyboard_enabled)
        self.assertIsNone(session.poll(focused=True))

        timeline = HumanInputTimeline()
        timeline.activate()
        self.assertTrue(timeline.record_key("Right", True, 1.0))
        sample = timeline.sample(1.01, 0, 80)
        self.assertEqual(sample.action, 1)
        self.assertEqual(sample.events[0].key, "Right")
        self.assertTrue(timeline.record_key("Right", False, 1.02))
        timeline.clear()
        self.assertFalse(timeline.active)
        self.assertIsNone(session.poll(focused=False))
        self.assertFalse(session.active)

    def test_each_joystick_setting_preserves_source_and_disconnect_is_not_a_label(self):
        pedals = {"Accelerator pedal", "Brake pedal", "Clutch pedal", "Throttle lever"}
        for slot, source in enumerate(devices.JOYSTICK_SOURCES):
            with self.subTest(source=source):
                api = _FakeWinMMApi()
                backend = devices.WinMMJoystickBackend(api)
                session = devices.InputDeviceSession(joystick_backend=backend)
                calibration = devices.AxisCalibration(
                    0, 32768, 65535, 0.0, False, source in pedals,
                )
                binding = devices.JoystickBinding(
                    source, slot=slot, axis="X", calibration=calibration,
                    left_button=None, right_button=None, use_pov=False,
                )
                session.configure((source,), {source: binding})

                self.assertEqual(session.poll(focused=True), 0.0)
                self.assertTrue(session.selected_sources_are_unavailable)
                self.assertEqual(session.last_control_values, ())
                self.assertIsNone(_teach_label((), session.last_control_value))

                raw = 49152
                reading = devices.JoystickReading(
                    (raw, 32768, 32768, 32768, 32768, 32768), 0,
                    devices.POV_CENTERED,
                )
                api.readings[slot] = reading
                actual = session.poll(focused=True)
                expected = binding.calibration.apply(raw)
                self.assertAlmostEqual(actual, expected)
                self.assertEqual(session.last_control_values, ((source, expected),))
                self.assertEqual(session.last_control_sources, frozenset((source,)))
                self.assertEqual(
                    visual_play.input_source_category(session.last_control_sources),
                    "manual_game_controller",
                )
                self.assertEqual(
                    _teach_label(session.last_control_values, actual),
                    (expected, "manual_game_controller"),
                )

                calls_before_focus_loss = len(api.calls)
                self.assertIsNone(session.poll(focused=False))
                self.assertFalse(session.active)
                self.assertEqual(session.last_control_values, ())
                self.assertEqual(session.last_control_sources, frozenset())
                self.assertEqual(len(api.calls), calls_before_focus_loss)

    def test_pointer_types_share_only_the_declared_setting_and_stop_clears_state(self):
        pointer_types = (
            ("mouse", devices.SOURCE_SHARED_POINTER),
            ("touchpad", devices.SOURCE_SHARED_POINTER),
            ("touch", devices.SOURCE_TOUCHSCREEN),
            ("pen", devices.SOURCE_STYLUS),
        )
        for pointer_type, setting in pointer_types:
            with self.subTest(pointer_type=pointer_type):
                bridge = _FakePointerBridge()
                session = devices.InputDeviceSession(pointer_bridge=bridge)
                session.configure((setting,))
                self.assertEqual(
                    session.poll(focused=True, canvas_handle=41,
                                 paddle_x=240, canvas_width=480),
                    0.0,
                )
                self.assertEqual(bridge.installs, [(41, frozenset((setting,)))])
                self.assertEqual(session.last_control_values, ())

                event = devices.PointerInput(
                    pointer_type, 7, 240.0, 80.0, True,
                    pressure=1.0 if pointer_type == "pen" else None,
                    phase="down",
                )
                session.receive_pointer(event)
                self.assertEqual(session.last_control_values, ((setting, 0.0),))
                self.assertEqual(session.last_control_sources, frozenset((setting,)))
                self.assertEqual(
                    _teach_label(session.last_control_values, session.last_control_value),
                    (0.0, "manual_pointer"),
                )

                session.receive_pointer(devices.PointerInput(
                    pointer_type, 7, 240.0, 80.0, False,
                    phase="up",
                ))
                self.assertEqual(session.last_control_values, ())
                self.assertIsNone(session.poll(focused=False))
                self.assertFalse(session.active)
                self.assertFalse(bridge.attached)
                self.assertEqual(bridge.uninstalls, 1)

    def test_unselected_pointer_and_mismatched_joystick_binding_are_rejected(self):
        session = devices.InputDeviceSession(pointer_bridge=_FakePointerBridge())
        session.configure((devices.SOURCE_TOUCHSCREEN,))
        session.poll(focused=True, canvas_handle=52, paddle_x=240, canvas_width=480)
        session.receive_pointer(devices.PointerInput("pen", 1, 360.0, 80.0, True))
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.last_control_sources, frozenset())
        session.stop()
        self.assertEqual(session.pointers.active_count, 0)

        binding = devices.JoystickBinding("Steering wheel", slot=0)
        with self.assertRaises(ValueError):
            session.configure(("Game controller",), {"Game controller": binding})

    def test_unobserved_pointer_is_not_synthesized_as_a_neutral_teach_label(self):
        for setting in (
                devices.SOURCE_SHARED_POINTER,
                devices.SOURCE_TOUCHSCREEN,
                devices.SOURCE_STYLUS):
            with self.subTest(setting=setting):
                session = devices.InputDeviceSession(pointer_bridge=_FakePointerBridge())
                session.configure((setting,))
                control = session.poll(
                    focused=True, canvas_handle=63, paddle_x=240, canvas_width=480,
                )
                self.assertEqual(control, 0.0)
                self.assertEqual(session.last_control_values, ())
                values = visual_play._selected_continuous_values(
                    session.last_control_values, session.enabled_sources,
                    session.unavailable_sources, active=session.active,
                    has_control=control is not None,
                )
                self.assertEqual(values, ())
                self.assertIsNone(_teach_label(values, control))

    def test_input_settings_apply_is_explicit_and_cancel_does_not_apply(self):
        tree = ast.parse(inspect.getsource(visual_play.main))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        settings = next(node for node in ast.walk(main)
                        if isinstance(node, ast.FunctionDef)
                        and node.name == "open_input_settings")
        apply_settings = next(node for node in ast.walk(settings)
                              if isinstance(node, ast.FunctionDef)
                              and node.name == "apply_settings")
        configure_calls = [node for node in ast.walk(apply_settings)
                           if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Attribute)
                           and node.func.attr == "configure"
                           and isinstance(node.func.value, ast.Name)
                           and node.func.value.id == "input_session"]
        self.assertEqual(len(configure_calls), 1)

        buttons = [node for node in ast.walk(settings)
                   if isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Attribute)
                   and node.func.attr == "Button"]
        commands = {}
        for button in buttons:
            keywords = {keyword.arg: keyword.value for keyword in button.keywords}
            label = keywords.get("text")
            command = keywords.get("command")
            if isinstance(label, ast.Constant) and isinstance(label.value, str):
                commands[label.value] = ast.unparse(command) if command is not None else None
        self.assertEqual(commands.get("Apply"), "apply_settings")
        self.assertEqual(commands.get("Cancel"), "cancel_settings")
        cancel = next(node for node in settings.body
                      if isinstance(node, ast.FunctionDef) and node.name == commands["Cancel"])

        # OpenAI-Codex_SourceCode04: execute the callback wired to the Cancel button.
        effects = Mock()
        effects.diagnostic.active = True

        def stop(*, render):
            effects.diagnostic.active = False

        def destroy():
            self.assertFalse(effects.diagnostic.active)

        effects.diagnostic.stop.side_effect = stop
        effects.dialog.destroy.side_effect = destroy
        namespace = {
            "diagnostic": effects.diagnostic,
            "dialog": effects.dialog,
            "input_session": effects.input_session,
            "input_status": effects.input_status,
            "apply_settings": effects.apply_settings,
            "selected_sources": effects.selected_sources,
            "read_binding": effects.read_binding,
        }
        callback = ast.Module(body=[cancel], type_ignores=[])
        exec(compile(callback, visual_play.__file__, "exec"), namespace)
        namespace[commands["Cancel"]]()
        self.assertEqual(effects.mock_calls, [
            call.diagnostic.stop(render=False),
            call.dialog.destroy(),
        ])


# OpenAI-Codex_Device41
