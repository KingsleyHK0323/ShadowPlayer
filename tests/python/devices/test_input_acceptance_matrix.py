"""Offline synthetic coverage for the fifteen requested input types. OpenAI-Codex."""
# OpenAI-Codex_SourceCode02

from pathlib import Path
import ctypes
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices import input_devices as devices
from shadowplayer_worker.devices.human_input import HumanInputTimeline
from shadowplayer_worker.practice import visual_play


class FakeWinMM:
    def __init__(self, reading):
        self.reading = reading
        self.calls = []

    def joy_get_num_devs(self):
        self.calls.append(("count",))
        return 1

    def joy_get_pos_ex(self, slot):
        self.calls.append(("read", slot))
        return self.reading if slot == 0 else None


class FakePointerReader:
    def __init__(self, event):
        self.event = event

    def read_pointer(self, pointer_id):
        if pointer_id != self.event.pointer_id:
            return None
        return self.event


class FakeFunction:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class FakePointerUser32:
    """Write synthetic Win32 pointer structures without loading a DLL."""

    def __init__(self, pointer_type):
        self.pointer_type = pointer_type
        self.x = 75
        self.y = 40
        self.info_requests = []
        self._pointer_info_type = devices._win32_pointer_structures(ctypes)[2]
        self.GetPointerType = FakeFunction(self._get_pointer_type)
        self.GetPointerInfo = FakeFunction(self._get_pointer_info)
        self.GetPointerPenInfo = FakeFunction(lambda *_args: 0)
        self.GetPointerTouchInfo = FakeFunction(lambda *_args: 0)
        self.ScreenToClient = FakeFunction(lambda *_args: 1)

    def _get_pointer_type(self, _pointer_id, output):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_uint32)).contents.value = self.pointer_type
        return 1

    def _get_pointer_info(self, pointer_id, output):
        self.info_requests.append(pointer_id)
        info = ctypes.cast(
            output, ctypes.POINTER(self._pointer_info_type),
        ).contents
        info.pointerType = self.pointer_type
        info.pointerId = pointer_id
        info.pointerFlags = 0x00000004
        info.hwndTarget = 123
        info.ptPixelLocation.x = self.x
        info.ptPixelLocation.y = self.y
        return 1


class FakeNativePointerReader:
    def __init__(self, pointer_type):
        self.user32 = FakePointerUser32(pointer_type)
        self.api = devices.NativeWin32PointerApi(
            user32=self.user32, ctypes_module=ctypes,
        )

    def read_pointer(self, pointer_id):
        return self.api.read_pointer(pointer_id, hwnd=123)


class InputAcceptanceMatrixTests(unittest.TestCase):
    def _record_teach_value(self, timestamp, control, source_values,
                            expected_source, expected_category, action_type):
        sources, active_sources = visual_play._control_contributor_sources(source_values)
        self.assertEqual(sources, frozenset((expected_source,)))
        history = devices.TimedControlHistory()
        history.record(
            timestamp, control, sources, active_sources=active_sources,
        )
        self.assertEqual(
            history.at_snapshot(timestamp), (control, sources, active_sources),
        )
        directions, present = visual_play._continuous_input_evidence(source_values)
        label = visual_play._teach_sample_label(
            SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False),
            control, sources, active_sources, directions, present, 0,
        )
        self.assertIsNotNone(label)
        self.assertEqual(label[1], expected_category)
        self.assertIs(type(label[0]), action_type)

    def _record_neutral(self, timestamp, source_values, expected_source):
        sources, active_sources = visual_play._control_contributor_sources(source_values)
        self.assertEqual(sources, frozenset((expected_source,)))
        self.assertEqual(active_sources, frozenset())
        history = devices.TimedControlHistory()
        history.record(timestamp, 0.0, sources, active_sources=active_sources)
        self.assertEqual(
            history.at_snapshot(timestamp), (0.0, sources, active_sources),
        )

    def _assert_pointer_path(self, native_source, selected_source, pointer_type=None):
        pointer_id = 7
        if pointer_type is None:
            reader = FakePointerReader(devices.NativePointerEvent(
                native_source, pointer_id, 75.0, 40.0, True,
            ))
        else:
            reader = FakeNativePointerReader(pointer_type)
            self.assertEqual(devices.WIN32_POINTER_TYPES[pointer_type], native_source)

        session = devices.InputDeviceSession()
        session.configure((selected_source,))
        session.poll(focused=True, paddle_x=50.0, canvas_width=100.0)
        router = devices.PointerMessageRouter(reader, session.receive_pointer)
        teach_history = devices.TimedControlHistory()

        def assert_teach_label(expected):
            timestamp = session.last_control_at
            sources, active_sources = visual_play._control_contributor_sources(session.last_control_values)
            directions, present = visual_play._record_teach_input_evidence(
                teach_history, session, timestamp, session.last_control_value,
                sources, active_sources, has_control=session.last_control_value is not None,
            )
            self.assertIs(present, expected is not None)
            control, observed_sources, observed_active = teach_history.at_snapshot(timestamp)
            self.assertEqual(observed_sources, frozenset({selected_source}) if present else frozenset())
            label = visual_play._teach_sample_label(
                SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False),
                control, observed_sources, observed_active, directions, present, directions,
            )
            self.assertEqual(label, expected)
            if label is not None:
                self.assertIs(type(label[0]), float)

        self.assertTrue(router.process(
            devices.WM_POINTERDOWN, pointer_id, focused=True,
            enabled_sources=(selected_source,),
        ))
        self.assertEqual(
            session.last_control_values, ((selected_source, 0.5),),
        )
        self._record_teach_value(
            session.last_control_at, session.last_control_value,
            session.last_control_values, selected_source, "manual_pointer", float,
        )
        assert_teach_label((0.5, "manual_pointer"))

        if pointer_type is not None:
            revision = session.pointer_revision
            with patch.object(devices.time, "monotonic", return_value=session.last_control_at):
                session.record_shared_pointer(0.0, 40.0)
            self.assertEqual(session.pointer_revision, revision)
            self.assertEqual(session.last_control_values, ((selected_source, 0.5),))

        if pointer_type is None:
            reader.event = devices.NativePointerEvent(
                native_source, pointer_id, 50.0, 40.0, True,
            )
        else:
            reader.user32.x = 50
        self.assertTrue(router.process(
            devices.WM_POINTERUPDATE, pointer_id, focused=True,
            enabled_sources=(selected_source,),
        ))
        self.assertEqual(
            session.last_control_values, ((selected_source, 0.0),),
        )
        self._record_neutral(
            session.last_control_at, session.last_control_values, selected_source,
        )
        assert_teach_label((0.0, "manual_pointer"))

        release_at = session.last_control_at + 0.01
        with patch.object(devices.time, "monotonic", return_value=release_at):
            self.assertTrue(router.process(
                devices.WM_POINTERUP, pointer_id, focused=True,
                enabled_sources=(selected_source,),
            ))
            self.assertEqual(session.last_control_values, ())
            assert_teach_label((0.0, "manual_pointer"))
            self.assertEqual(session.consume_teach_pointer_release_values(), ())
        self.assertEqual(session.last_control_sources, frozenset())
        with patch.object(devices.time, "monotonic", return_value=release_at + 0.01):
            self.assertTrue(router.process(
                devices.WM_POINTERDOWN, pointer_id, focused=True,
                enabled_sources=(selected_source,),
            ))
        with patch.object(devices.time, "monotonic", return_value=release_at + 0.02):
            self.assertFalse(router.process(
                devices.WM_POINTERUPDATE, pointer_id, focused=False,
                enabled_sources=(selected_source,),
            ))
            self.assertEqual(session.last_control_sources, frozenset())
            assert_teach_label(None)
        if pointer_type is not None:
            self.assertEqual(reader.user32.info_requests, [pointer_id] * 3)
        self.assertIsNone(session.poll(focused=False))
        self.assertIsNone(session.last_control_value)

    def _joystick_reading(self, axis=32767, buttons=0, pov=devices.POV_CENTERED):
        return devices.JoystickReading(
            (axis, 32767, 32767, 32767, 32767, 32767), buttons, pov,
        )

    def _assert_joystick_path(self, source):
        one_way = source in {
            "Accelerator pedal", "Brake pedal", "Clutch pedal", "Throttle lever",
        }
        default = devices.JoystickBinding(source)
        self.assertEqual(default.calibration.unipolar, one_way)
        binding = devices.JoystickBinding(
            source, slot=0, axis="X", calibration=default.calibration,
            left_button=0, right_button=1, use_pov=True,
        )
        api = FakeWinMM(self._joystick_reading(axis=49151))
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api),
        )
        session.configure((source,), {source: binding})

        first = session.poll(focused=True)
        self.assertIs(type(first), float)
        self.assertGreater(first, 0.0)
        self.assertEqual(session.last_control_values, ((source, first),))
        self._record_teach_value(
            session.last_control_at, first, session.last_control_values,
            source, "manual_game_controller", float,
        )

        api.reading = self._joystick_reading(axis=57343)
        second = session.poll(focused=True)
        self.assertIs(type(second), float)
        self.assertNotEqual(first, second)

        rest = 0 if one_way else 32767
        api.reading = self._joystick_reading(axis=rest, buttons=1)
        self.assertEqual(session.poll(focused=True), -1.0)
        api.reading = self._joystick_reading(axis=rest, buttons=2)
        self.assertEqual(session.poll(focused=True), 1.0)
        api.reading = self._joystick_reading(axis=rest, pov=27000)
        self.assertEqual(session.poll(focused=True), -1.0)
        api.reading = self._joystick_reading(axis=rest, pov=9000)
        self.assertEqual(session.poll(focused=True), 1.0)

        api.reading = self._joystick_reading(axis=rest)
        self.assertEqual(session.poll(focused=True), 0.0)
        self.assertEqual(session.last_control_values, ((source, 0.0),))
        self.assertNotIn(source, session.unavailable_sources)
        self._record_neutral(
            session.last_control_at, session.last_control_values, source,
        )

        api.reading = None
        self.assertEqual(session.poll(focused=True), 0.0)
        self.assertEqual(session.last_control_values, ())
        self.assertIn(source, session.unavailable_sources)
        reads_before_focus_loss = len(api.calls)
        self.assertIsNone(session.poll(focused=False))
        self.assertEqual(len(api.calls), reads_before_focus_loss)
        self.assertIsNone(session.last_control_value)

    def test_01_keyboard_timeline_records_aligned_direction_and_stops_cleanly(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.record_key("Right", True, 1.02)
        timeline.record_key("Right", False, 1.08)
        sample = timeline.sample(1.05, 10, 100)
        self.assertEqual(sample.action, 1)
        self._record_teach_value(
            1.05, sample.action, ((devices.SOURCE_KEYBOARD, sample.action),),
            devices.SOURCE_KEYBOARD, "manual_keyboard", int,
        )
        timeline.clear()
        self.assertFalse(timeline.active)

    def test_02_mouse_native_type_4_uses_the_shared_pointer_teach_path(self):
        self._assert_pointer_path(
            "mouse", devices.SOURCE_SHARED_POINTER, pointer_type=4,
        )

    def test_03_touchpad_native_type_5_uses_the_shared_pointer_teach_path(self):
        self._assert_pointer_path(
            "touchpad", devices.SOURCE_SHARED_POINTER, pointer_type=5,
        )

    def test_04_touchscreen_routes_touch_contact_and_focus_loss(self):
        self._assert_pointer_path("touch", devices.SOURCE_TOUCHSCREEN)

    def test_05_stylus_routes_pen_contact_and_focus_loss(self):
        self._assert_pointer_path("pen", devices.SOURCE_STYLUS)

    def test_06_game_controller_uses_the_winmm_teach_path(self):
        self._assert_joystick_path("Game controller")

    def test_07_steering_wheel_uses_the_winmm_teach_path(self):
        self._assert_joystick_path("Steering wheel")

    def test_08_accelerator_pedal_preserves_unipolar_float_values(self):
        self._assert_joystick_path("Accelerator pedal")

    def test_09_brake_pedal_preserves_unipolar_float_values(self):
        self._assert_joystick_path("Brake pedal")

    def test_10_clutch_pedal_preserves_unipolar_float_values(self):
        self._assert_joystick_path("Clutch pedal")

    def test_11_gear_shifter_uses_only_the_generic_horizontal_mapping(self):
        self._assert_joystick_path("Gear shifter")

    def test_12_flight_stick_uses_the_winmm_teach_path(self):
        self._assert_joystick_path("Flight stick")

    def test_13_throttle_lever_preserves_unipolar_float_values(self):
        self._assert_joystick_path("Throttle lever")

    def test_14_rudder_pedals_use_the_generic_bipolar_mapping(self):
        self._assert_joystick_path("Rudder pedals")

    def test_15_arcade_stick_uses_the_winmm_teach_path(self):
        self._assert_joystick_path("Arcade stick")


if __name__ == "__main__":
    unittest.main()
