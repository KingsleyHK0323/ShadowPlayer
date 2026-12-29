"""Offline input adapter checks with synthetic device responses. OpenAI-Codex_beta_teach_inputs."""
# OpenAI-Codex_Source_Code_03
# Signature: OpenAI-Codex_SourceCode05
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_WinInputAQ

import ast
import ctypes
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.devices import input_devices as devices
from shadowplayer_worker.devices import linux_inputs as linux_devices
from shadowplayer_worker.devices.human_input import HumanInputTimeline
from shadowplayer_worker.learning.learning_package import load_package, save_package
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.practice.visual_play import Round


class FakeWinMM:
    def __init__(self, readings=None, count=16):
        self.readings = dict(readings or {})
        self.count = count
        self.calls = []

    def joy_get_num_devs(self):
        self.calls.append(("count",))
        return self.count

    def joy_get_pos_ex(self, slot):
        self.calls.append(("read", slot))
        return self.readings.get(slot)


class FakePointerApi:
    def __init__(self, events=None):
        self.events = dict(events or {})

    def read_pointer(self, pointer_id, _hwnd=None):
        return self.events.get(pointer_id)


class FakeBridge:
    def __init__(self):
        self.installs = []
        self.uninstalls = 0

    def install(self, hwnd, enabled_sources):
        self.installs.append((hwnd, enabled_sources))
        return "synthetic canvas pointer bridge"

    def uninstall(self):
        self.uninstalls += 1


class FakeCtypes:
    def __init__(self):
        self._last_error = 0
        self.WINFUNCTYPE = ctypes.CFUNCTYPE

    def __getattr__(self, name):
        return getattr(ctypes, name)

    def set_last_error(self, error):
        self._last_error = error

    def get_last_error(self):
        return self._last_error


class FakeFunction:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class SyntheticWinMM:
    def __init__(self):
        self.calls = []
        self.capabilities = {}
        self.positions = {}
        self.after_read = None
        self.joyGetNumDevs = FakeFunction(self._get_count)
        self.joyGetDevCapsW = FakeFunction(self._get_caps)
        self.joyGetPosEx = FakeFunction(self._get_pos)

    def _get_count(self):
        self.calls.append(("count",))
        return 4

    def _get_caps(self, slot, buffer, size):
        self.calls.append(("caps", slot, size))
        fields = self.capabilities.get(slot)
        if fields is None:
            return 165  # JOYERR_PARMS
        for field, value in fields.items():
            setattr(buffer._obj, field, value)
        return 0

    def _get_pos(self, slot, buffer):
        info = buffer._obj
        self.calls.append(("read", slot, info.dwSize, info.dwFlags))
        fields = self.positions.get(slot)
        if fields is None:
            return 167  # JOYERR_UNPLUGGED
        for field, value in fields.items():
            setattr(info, field, value)
        if self.after_read is not None:
            self.after_read(slot)
        return 0

    def add_slot(self, slot, **caps):
        self.capabilities[slot] = {
            **{f"w{axis}max": 65535 for axis in "XYZRUV"},
            "wMaxAxes": 6, "wNumAxes": 2, "wMaxButtons": 32, **caps,
        }
        self.positions[slot] = {"dwXpos": 32767, "dwYpos": 32767}

    def make_api(self):
        with (patch.object(devices.sys, "platform", "win32"),
              patch.object(ctypes, "WinDLL", return_value=self, create=True)):
            return devices.WinMMJoystickApi()


class FakeUser32:
    def __init__(self, ctypes_module):
        self.ctypes = ctypes_module
        self.procedure = 0x1000
        self.previous_at_set = None
        self.fail_set = False
        self.raise_after_set = False
        self.events = []
        self.pointer_type = 3
        self.reported_pointer_type = None
        self.pointer_id_offset = 0
        self.pointer_flags = 0x00000004
        self.screen_point = (130, 90)
        self.pressure = 512
        self.register_calls = []
        self.GetPointerType = FakeFunction(self.get_pointer_type)
        self.GetPointerInfo = FakeFunction(self.get_pointer_info)
        self.GetPointerPenInfo = FakeFunction(self.get_pen_info)
        self.GetPointerTouchInfo = FakeFunction(lambda _pointer_id, _output: 0)
        self.ScreenToClient = FakeFunction(self.screen_to_client)
        self.RegisterTouchpadCapableWindow = FakeFunction(self.register_touchpad)
        self.GetWindowLongPtrW = FakeFunction(self.get_window_long)
        self.SetWindowLongPtrW = FakeFunction(self.set_window_long)
        self.CallWindowProcW = FakeFunction(self.call_window_proc)

    def get_pointer_type(self, _pointer_id, output):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_uint32)).contents.value = self.pointer_type
        return 1

    def get_pointer_info(self, pointer_id, output):
        point_type, _, info_type, _, _ = devices._win32_pointer_structures(ctypes)
        info = ctypes.cast(output, ctypes.POINTER(info_type)).contents
        info.pointerType = self.pointer_type if self.reported_pointer_type is None else self.reported_pointer_type
        info.pointerId = pointer_id + self.pointer_id_offset
        info.pointerFlags = self.pointer_flags
        info.hwndTarget = 99
        info.ptPixelLocation = point_type(*self.screen_point)
        return 1

    def get_pen_info(self, _pointer_id, output):
        _, _, info_type, pen_type, _ = devices._win32_pointer_structures(ctypes)
        pen = ctypes.cast(output, ctypes.POINTER(pen_type)).contents
        pen.pointerInfo = info_type()
        pen.penMask = 0x00000001
        pen.pressure = self.pressure
        return 1

    def screen_to_client(self, hwnd, point):
        value = ctypes.cast(point, ctypes.POINTER(devices._win32_pointer_structures(ctypes)[0])).contents
        value.x -= 40
        value.y -= 10
        self.events.append(("screen-to-client", hwnd))
        return 1

    def register_touchpad(self, hwnd, enabled):
        self.register_calls.append((hwnd, enabled))
        return 1

    def get_window_long(self, _hwnd, _index):
        return self.procedure

    def set_window_long(self, _hwnd, _index, new_value):
        current = self.previous_at_set if self.previous_at_set is not None else self.procedure
        if self.fail_set:
            self.ctypes.set_last_error(5)
            return 0
        installed = new_value.value if isinstance(new_value, ctypes.c_void_p) else new_value
        self.events.append(("set", current, installed))
        self.procedure = installed
        self.ctypes.set_last_error(0)
        if self.raise_after_set:
            raise OSError("synthetic post-install interruption")
        return current

    def call_window_proc(self, previous, _hwnd, message, _wparam, _lparam):
        self.events.append(("previous", previous, message))
        return 71


class FakeCanvasApi:
    def __init__(self):
        self.register_calls = []
        self.restore_ok = False
        self.install_error = False
        self.previous = 0x2468
        self.events = {}
        self.previous_calls = []

    def register_touchpad_window(self, hwnd, enabled):
        self.register_calls.append((hwnd, enabled))
        return True

    def install_canvas_subclass(self, _hwnd, callback):
        if self.install_error:
            raise OSError("synthetic install failure")
        self.callback = callback
        return self.previous, object()

    def restore_canvas_subclass(self, hwnd, previous, callback):
        self.restore_args = (hwnd, previous, callback)
        return self.restore_ok

    def call_previous(self, previous, hwnd, message, wparam, lparam):
        self.previous_calls.append((previous, hwnd, message, wparam, lparam))
        return 99

    def read_pointer(self, pointer_id, _hwnd=None):
        return self.events.get(pointer_id)


class InputDeviceTests(unittest.TestCase):
    def test_supported_sources_and_explicit_exclusions(self):
        self.assertEqual(set(devices.SUPPORTED_SOURCES), {
            "Keyboard", "Mouse / touchpad pointer", "Touchscreen", "Stylus / pen",
            "Game controller", "Steering wheel", "Accelerator pedal", "Brake pedal",
            "Clutch pedal", "Gear shifter", "Flight stick", "Throttle lever",
            "Rudder pedals", "Arcade stick",
        })
        for excluded in ("Gyroscope", "Head tracking", "Eye tracking", "Voice commands",
                         "Accessibility switch"):
            with self.subTest(excluded=excluded), self.assertRaises(ValueError):
                devices.validate_sources({excluded})
        self.assertEqual(devices.WIN32_POINTER_TYPES, {
            2: "touch", 3: "pen", 4: "mouse", 5: "touchpad",
        })

    def test_axis_calibration_keeps_continuous_values_and_validates_ranges(self):
        calibration = devices.AxisCalibration(100, 1100, 3100, 0.10, False)
        self.assertEqual(calibration.apply(100), -1.0)
        self.assertEqual(calibration.apply(1100), 0.0)
        self.assertEqual(calibration.apply(3100), 1.0)
        self.assertAlmostEqual(calibration.apply(2100), 0.4444444444444445)
        inverted = devices.AxisCalibration(0, 32767, 65535, 0, True)
        self.assertAlmostEqual(inverted.apply(49151), -0.5)
        for args in ((5, 5, 9, 0.1, False), (0, 1, 65536, 0, False),
                     (0, 10, 20, float("nan"), False), (0, 10, 20, 1, False)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                devices.AxisCalibration(*args)
        with self.assertRaises(ValueError):
            calibration.apply(70000)

    def test_unipolar_pedals_can_calibrate_rest_at_minimum_or_maximum(self):
        self.assertTrue(devices.JoystickBinding("Accelerator pedal").calibration.unipolar)
        self.assertTrue(devices.JoystickBinding("Brake pedal").calibration.unipolar)
        self.assertTrue(devices.JoystickBinding("Clutch pedal").calibration.unipolar)
        self.assertFalse(devices.JoystickBinding("Rudder pedals").calibration.unipolar)
        minimum_rest = devices.AxisCalibration(0, 32767, 65535, 0.05, False, True, False)
        maximum_rest = devices.AxisCalibration(0, 32767, 65535, 0.05, False, True, True)
        self.assertEqual(minimum_rest.apply(0), 0.0)
        self.assertEqual(minimum_rest.apply(3276), 0.0)
        self.assertEqual(minimum_rest.apply(65535), 1.0)
        self.assertEqual(maximum_rest.apply(65535), 0.0)
        self.assertEqual(maximum_rest.apply(0), 1.0)
        with self.assertRaises(ValueError):
            devices.AxisCalibration(0, 32767, 65535, 0.05, False, False, True)

    def test_buttons_hat_and_axis_feed_the_horizontal_practice_control(self):
        binding = devices.JoystickBinding(
            "Steering wheel", axis="X",
            calibration=devices.AxisCalibration(0, 32767, 65535, 0.0),
            left_button=0, right_button=1, use_pov=True,
        )
        reading = devices.JoystickReading((49151, 32767, 32767, 32767, 32767, 32767), 0)
        self.assertAlmostEqual(devices.map_joystick_reading(binding, reading), 0.5)
        left_button = devices.JoystickReading((32767,) * 6, 1)
        self.assertEqual(devices.map_joystick_reading(binding, left_button), -1.0)
        conflict = devices.JoystickReading((32767,) * 6, 3)
        self.assertEqual(devices.map_joystick_reading(binding, conflict), 0.0)
        right_hat = devices.JoystickReading((32767,) * 6, 0, 9000)
        left_hat = devices.JoystickReading((32767,) * 6, 0, 27000)
        self.assertEqual(devices.map_joystick_reading(binding, right_hat), 1.0)
        self.assertEqual(devices.map_joystick_reading(binding, left_hat), -1.0)
        centered = devices.JoystickReading((32767,) * 6, 0, devices.POV_CENTERED)
        self.assertEqual(devices.map_joystick_reading(binding, centered), 0.0)

    def test_joystick_conflict_reports_opposing_components_without_changing_values(self):
        neutral_axes = (32767, 32767, 32767, 32767, 32767, 32767)
        calibration = devices.AxisCalibration(0, 32767, 65535, 0.0)
        cases = (
            (
                devices.JoystickBinding(
                    "Game controller", axis=None, left_button=0, right_button=1,
                    use_pov=False,
                ),
                devices.JoystickReading(neutral_axes, 0b11),
                0.0,
            ),
            (
                devices.JoystickBinding(
                    "Game controller", axis="X", calibration=calibration,
                    left_button=None, right_button=1, use_pov=False,
                ),
                devices.JoystickReading((16383,) + neutral_axes[1:], 0b10),
                1.0,
            ),
            (
                devices.JoystickBinding(
                    "Game controller", axis="X", calibration=calibration,
                    left_button=None, right_button=None, use_pov=True,
                ),
                devices.JoystickReading((49151,) + neutral_axes[1:], 0, 27000),
                -1.0,
            ),
        )
        for binding, reading, expected in cases:
            with self.subTest(binding=binding, reading=reading):
                api = FakeWinMM({0: reading}, count=1)
                session = devices.InputDeviceSession(
                    joystick_backend=devices.WinMMJoystickBackend(api),
                )
                session.configure(
                    {"Game controller"}, {"Game controller": binding},
                )
                self.assertFalse(session.last_joystick_conflict)
                self.assertEqual(devices.map_joystick_reading(binding, reading), expected)
                self.assertEqual(session.poll(focused=True), expected)
                self.assertTrue(session.last_joystick_conflict)

    def test_joystick_conflict_spans_selected_bindings_and_survives_pointer_refresh(self):
        api = FakeWinMM({
            0: devices.JoystickReading((16383, 32767, 32767, 32767, 32767, 32767), 0),
            1: devices.JoystickReading((49151, 32767, 32767, 32767, 32767, 32767), 0),
        }, count=2)
        calibration = devices.AxisCalibration(0, 32767, 65535, 0.0)
        bindings = {
            source: devices.JoystickBinding(
                source, slot=slot, axis="X", calibration=calibration,
                left_button=None, right_button=None, use_pov=False,
            )
            for source, slot in (("Game controller", 0), ("Steering wheel", 1))
        }
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api),
        )
        session.configure(
            {"Game controller", "Steering wheel", devices.SOURCE_TOUCHSCREEN},
            bindings,
        )
        session.poll(focused=True, paddle_x=50.0, canvas_width=100.0)
        self.assertTrue(session.last_joystick_conflict)
        session.receive_pointer(devices.PointerInput("touch", 7, 75.0, 40.0, True))
        self.assertTrue(session.last_joystick_conflict)

    def test_joystick_conflict_clears_on_new_reading_disconnect_disable_and_stop(self):
        conflict = devices.JoystickReading((32767,) * 6, 0b11)
        neutral = devices.JoystickReading((32767,) * 6, 0)
        api = FakeWinMM({0: conflict}, count=1)
        binding = devices.JoystickBinding(
            "Game controller", axis=None, left_button=0, right_button=1,
            use_pov=False,
        )
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api),
        )
        session.configure({"Game controller"}, {"Game controller": binding})
        session.poll(focused=True)
        self.assertTrue(session.last_joystick_conflict)

        api.readings[0] = neutral
        session.poll(focused=True)
        self.assertFalse(session.last_joystick_conflict)
        api.readings[0] = conflict
        session.poll(focused=True)
        self.assertTrue(session.last_joystick_conflict)
        api.readings[0] = None
        session.poll(focused=True)
        self.assertFalse(session.last_joystick_conflict)

        api.readings[0] = conflict
        session.poll(focused=True)
        self.assertTrue(session.last_joystick_conflict)
        session.configure(())
        self.assertFalse(session.last_joystick_conflict)

        session.configure({"Game controller"}, {"Game controller": binding})
        session.poll(focused=True)
        self.assertTrue(session.last_joystick_conflict)
        self.assertIsNone(session.poll(focused=False))
        self.assertFalse(session.last_joystick_conflict)
        session.stop()
        self.assertFalse(session.last_joystick_conflict)

    def test_backend_never_queries_when_not_explicitly_enabled_and_focused(self):
        api = FakeWinMM({0: devices.JoystickReading((32767,) * 6, 0)}, count=1)
        backend = devices.WinMMJoystickBackend(api)
        self.assertEqual(backend.poll((0,), enabled=False, focused=True), ({}, {}))
        self.assertEqual(backend.poll((0,), enabled=True, focused=False), ({}, {}))
        self.assertEqual(api.calls, [])
        readings, status = backend.poll((0,), enabled=True, focused=True)
        self.assertEqual(status, {0: "connected"})
        self.assertEqual(readings[0].axes[0], 32767)
        self.assertEqual(api.calls, [("count",), ("read", 0)])

    def test_session_combines_selected_slots_and_clears_disconnected_or_stopped_input(self):
        left = devices.JoystickReading((24575, 32767, 32767, 32767, 32767, 32767), 0)
        right = devices.JoystickReading((57343, 32767, 32767, 32767, 32767, 32767), 0)
        api = FakeWinMM({0: left, 1: right}, count=2)
        bridge = FakeBridge()
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api), pointer_bridge=bridge,
        )
        bindings = {
            "Game controller": devices.JoystickBinding(
                "Game controller", slot=0, axis="X", left_button=None, right_button=None,
                use_pov=False, calibration=devices.AxisCalibration(0, 32767, 65535, 0),
            ),
            "Steering wheel": devices.JoystickBinding(
                "Steering wheel", slot=1, axis="X", left_button=None, right_button=None,
                use_pov=False, calibration=devices.AxisCalibration(0, 32767, 65535, 0),
            ),
        }
        session.configure({"Keyboard", "Game controller", "Steering wheel"}, bindings)
        self.assertIsNone(session.poll(focused=False, canvas_handle=77))
        self.assertEqual(api.calls, [])
        combined = session.poll(focused=True, canvas_handle=77)
        self.assertGreater(combined, 0)
        self.assertEqual(session.status["Steering wheel"], "connected · WinMM slot 1")
        self.assertEqual([call for call in api.calls if call[0] == "read"],
                         [("read", 0), ("read", 1)])
        api.readings[1] = None
        disconnected = session.poll(focused=True, canvas_handle=77)
        self.assertLess(disconnected, 0)
        self.assertEqual(session.status["Steering wheel"], "disconnected · WinMM slot 1")
        api.readings[0] = None
        self.assertEqual(session.poll(focused=True, canvas_handle=77), 0.0)
        session.stop()
        self.assertFalse(session.active)
        self.assertIsNone(session.poll(focused=False, canvas_handle=77))

    def test_linux_slot_reports_one_backend_label_for_each_selected_source(self):
        class SyntheticSlot:
            reading = devices.JoystickReading(
                (32767,) * 6, 0, axis_available=(True, True, False, False, False, False),
                observed_buttons=frozenset(), pov_available=False,
            )
            closed = False

            def poll(self):
                return self.reading

            def close(self):
                self.closed = True

        class SyntheticJoystickApi:
            def __init__(self, slot_device):
                self.slot_device = slot_device
                self.opened = []

            def open_slot(self, slot):
                self.opened.append(slot)
                return self.slot_device

        slot_device = SyntheticSlot()
        api = SyntheticJoystickApi(slot_device)
        session = devices.InputDeviceSession(
            joystick_backend=linux_devices.LinuxJoystickBackend(api=api),
        )
        controller, wheel = "Game controller", "Steering wheel"
        sources = {controller, wheel}
        session.configure(sources, {
            controller: devices.JoystickBinding(controller, slot=2, axis="X", use_pov=False),
            wheel: devices.JoystickBinding(wheel, slot=2, axis="Y", use_pov=False),
        })
        self.assertIsNone(session.poll(focused=False))
        self.assertEqual(api.opened, [])

        session.poll(focused=True)
        self.assertEqual(api.opened, [2])
        self.assertEqual(session.status, dict.fromkeys(sources, "connected · Linux joystick slot 2"))
        self.assertEqual(dict(session.last_control_values), dict.fromkeys(sources, 0.0))
        self.assertEqual(session.unavailable_sources, frozenset())

        slot_device.reading = None
        session.poll(focused=True)
        self.assertEqual(session.status, dict.fromkeys(sources, "disconnected · Linux joystick slot 2"))
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.unavailable_sources, frozenset(sources))

        self.assertIsNone(session.poll(focused=False))
        self.assertTrue(slot_device.closed)
        self.assertEqual(session.status, dict.fromkeys(sources, "stopped"))

    # OpenAI-Codex_SourceCode04
    def test_missing_y_axis_reports_partial_availability_and_retains_the_mapped_button(self):
        source = "Game controller"
        binding = devices.JoystickBinding(
            source, axis="Y", left_button=None, right_button=1, use_pov=False,
        )
        for backend_name, slot_label in (("winmm", "WinMM slot"), ("linux", "Linux joystick slot")):
            with self.subTest(backend=backend_name):
                winmm_api = FakeWinMM()
                linux_slot = Mock()
                linux_api = Mock()
                linux_api.open_slot.return_value = linux_slot
                backend = (devices.WinMMJoystickBackend(winmm_api) if backend_name == "winmm"
                           else linux_devices.LinuxJoystickBackend(api=linux_api))
                session = devices.InputDeviceSession(joystick_backend=backend)
                session.configure((source,), {source: binding})
                self.addCleanup(session.stop)

                for buttons, expected in ((0, 0.0), (2, 1.0), (0, 0.0)):
                    reading = devices.JoystickReading(
                        (32767, 0, 32767, 32767, 32767, 32767), buttons,
                        axis_available=(True, False, False, False, False, False),
                        observed_buttons=frozenset((1,)), pov_available=False,
                    )
                    winmm_api.readings[0] = reading
                    linux_slot.poll.return_value = reading
                    self.assertEqual(session.poll(focused=True), expected)
                    self.assertEqual(session.last_control_values, ((source, expected),))
                    self.assertEqual(session.unavailable_sources, frozenset())
                    self.assertEqual(session.status[source],
                                     f"connected (selected axis unavailable) · {slot_label} 0")
                    self.assertFalse(session.last_joystick_conflict)

    def test_linux_axis_limit_distinguishes_available_and_unmapped_sources(self):
        limit = "six-axis limit; extra axes unavailable"
        reading = devices.JoystickReading(
            (65535, 32767, 32767, 32767, 32767, 32767), 0,
            axis_available=(True, False, False, False, False, False),
            observed_buttons=frozenset((1,)), pov_available=False,
        )
        backend = Mock(slot_label="Linux joystick slot")
        backend.poll.return_value = {2: reading}, {2: f"connected ({limit})"}
        session = devices.InputDeviceSession(joystick_backend=backend)
        controller, wheel, rudder = "Game controller", "Steering wheel", "Rudder pedals"
        session.configure((controller, wheel, rudder), {
            controller: devices.JoystickBinding(controller, slot=2, axis="X",
                                                left_button=None, right_button=None, use_pov=False),
            wheel: devices.JoystickBinding(wheel, slot=2, axis="Y",
                                           left_button=None, right_button=None, use_pov=False),
            rudder: devices.JoystickBinding(rudder, slot=2, axis="Z",
                                            left_button=None, right_button=1, use_pov=False),
        })

        self.assertEqual(session.poll(focused=True), 1.0)
        self.assertEqual(session.unavailable_sources, frozenset((wheel,)))
        self.assertEqual(dict(session.last_control_values), {controller: 1.0, rudder: 0.0})
        self.assertEqual(session.status, {
            controller: f"connected ({limit}) · Linux joystick slot 2",
            wheel: f"unavailable (no controls mapped; {limit}) · Linux joystick slot 2",
            rudder: f"connected (selected axis unavailable; {limit}) · Linux joystick slot 2",
        })

    def test_mouse_and_touchpad_use_one_canvas_pointer_status(self):
        shared = devices.SOURCE_SHARED_POINTER
        for source in ("mouse", "touchpad"):
            with self.subTest(source=source):
                api = FakeWinMM()
                session = devices.InputDeviceSession(
                    joystick_backend=devices.WinMMJoystickBackend(api),
                )
                session.configure({shared})
                session.poll(focused=True, paddle_x=240, canvas_width=480)
                self.assertEqual(session.status, {
                    "pointer": "Mouse and touchpad share one pointer path on the focused canvas.",
                })
                self.assertEqual(session.last_control_values, ())
                session.receive_pointer(devices.PointerInput(source, 1, 360, 150, True, phase="down"))
                self.assertEqual(session.last_control_sources, frozenset({shared}))
                self.assertGreater(session.last_control_value, 0.0)
                self.assertIsNone(session.poll(focused=False))
                self.assertEqual(session.last_control_values, ())
                self.assertEqual(session.status, {"pointer": "stopped"})
                self.assertEqual(api.calls, [])

    def test_controller_availability_distinguishes_disconnect_from_explicit_neutral(self):
        disconnected_api = FakeWinMM({0: None}, count=1)
        disconnected = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(disconnected_api),
        )
        disconnected.configure({"Game controller"})
        self.assertEqual(disconnected.poll(focused=True), 0.0)
        self.assertTrue(disconnected.only_selected_joystick_sources_unavailable)
        self.assertEqual(disconnected.unavailable_sources, frozenset({"Game controller"}))

        neutral_api = FakeWinMM({
            0: devices.JoystickReading((32767,) * 6, 0),
        }, count=1)
        neutral = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(neutral_api),
        )
        neutral.configure({"Game controller"})
        self.assertEqual(neutral.poll(focused=True), 0.0)
        self.assertFalse(neutral.only_selected_joystick_sources_unavailable)
        self.assertEqual(neutral.unavailable_sources, frozenset())

        mixed = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(FakeWinMM({0: None}, count=1)),
        )
        mixed.configure({devices.SOURCE_KEYBOARD, "Game controller"})
        self.assertEqual(mixed.poll(focused=True), 0.0)
        self.assertFalse(mixed.only_selected_joystick_sources_unavailable)

    def test_controller_oserror_is_reported_as_unavailable_without_status_parsing(self):
        class FailingWinMM(FakeWinMM):
            def joy_get_pos_ex(self, slot):
                self.calls.append(("read", slot))
                raise OSError("synthetic failure")

        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(FailingWinMM(count=1)),
        )
        session.configure({"Game controller"})
        self.assertEqual(session.poll(focused=True), 0.0)
        self.assertTrue(session.only_selected_joystick_sources_unavailable)
        self.assertTrue(session.selected_sources_are_unavailable)
        self.assertEqual(session.unavailable_sources, frozenset({"Game controller"}))

    # OpenAI-Codex_SourceCode04
    def test_waiting_pointer_status_follows_drain_and_fresh_contact_without_neutral_evidence(self):
        from shadowplayer_worker.practice.visual_play import _record_teach_input_evidence, _teach_sample_label

        touch, pen = devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS
        bridge = FakeBridge()
        session = devices.InputDeviceSession(pointer_bridge=bridge)
        session.configure({touch, pen})
        bridge.waiting_pointer_sources = frozenset()
        pending = frozenset((touch, pen))
        contact = None

        def drain():
            bridge.waiting_pointer_sources = pending
            if contact is not None:
                session.receive_pointer(contact)

        bridge.drain = drain
        session.poll(focused=True, canvas_handle=123, paddle_x=240, canvas_width=480)
        self.assertEqual(session.status["touchscreen"], devices.TOUCHSCREEN_RECONNECT_STATUS)
        self.assertEqual(session.status["stylus"], devices.PEN_RECONNECT_STATUS)
        self.assertEqual(session.unavailable_sources, frozenset())
        self.assertFalse(session.selected_sources_are_unavailable)
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.last_control_sources, frozenset())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())
        history = devices.TimedControlHistory()
        directions, present = _record_teach_input_evidence(
            history, session, session.last_control_at, session.last_control_value,
            session.last_control_sources, (), has_control=True,
        )
        self.assertEqual((directions, present), (0, False))
        control, sources, active = history.at_snapshot(session.last_control_at)
        aligned = Mock(action=0, ambiguous_short_press_interval_skipped=False)
        self.assertIsNone(_teach_sample_label(aligned, control, sources, active, directions, present, 0))

        pending = frozenset((touch,))
        contact = devices.PointerInput("pen", 9, 120, 80, True, phase="down")
        self.assertEqual(session.poll(
            focused=True, canvas_handle=123, paddle_x=240, canvas_width=480,
        ), -0.5)
        self.assertEqual(session.status["touchscreen"], devices.TOUCHSCREEN_RECONNECT_STATUS)
        self.assertEqual(session.status["stylus"], "Stylus input is limited to the focused canvas.")
        self.assertEqual(session.last_control_values, ((pen, -0.5),))
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

        self.assertIsNone(session.poll(focused=False))
        self.assertEqual((session.status["touchscreen"], session.status["stylus"]), ("stopped", "stopped"))
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

    def test_waiting_pointer_status_ignores_unknown_unselected_and_unavailable_sources(self):
        touch = devices.SOURCE_TOUCHSCREEN
        bridge = FakeBridge()
        bridge.drain = Mock()
        session = devices.InputDeviceSession(pointer_bridge=bridge)
        session.configure({touch})
        normal = "Touchscreen input is limited to the focused canvas."
        session.poll(focused=True, canvas_handle=123)
        self.assertEqual(session.status["touchscreen"], normal)

        for value in (
            None, touch, {touch}, frozenset((devices.SOURCE_STYLUS, "unknown", 4, devices.SOURCE_KEYBOARD)),
        ):
            with self.subTest(value=value):
                bridge.waiting_pointer_sources = value
                session.poll(focused=True, canvas_handle=123)
                self.assertEqual(session.status["touchscreen"], normal)
                self.assertNotIn("stylus", session.status)
                self.assertEqual(session.unavailable_sources, frozenset())
                self.assertEqual(session.last_control_values, ())

        bridge.waiting_pointer_sources = frozenset((touch, devices.SOURCE_STYLUS, "unknown"))
        session.poll(focused=True, canvas_handle=123)
        self.assertEqual(session.status["touchscreen"], devices.TOUCHSCREEN_RECONNECT_STATUS)
        self.assertNotIn("stylus", session.status)
        bridge.unavailable_sources = frozenset((touch,))
        session.poll(focused=True, canvas_handle=123)
        self.assertEqual(session.status["touchscreen"], normal)
        self.assertTrue(session.selected_sources_are_unavailable)
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())
        session.stop()

    def test_partial_pointer_unavailability_preserves_only_the_healthy_release(self):
        touch, pen = devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS
        for kind, source, missing_kind, missing in (
            ("touch", touch, "pen", pen), ("pen", pen, "touch", touch),
        ):
            with self.subTest(source=source), patch.object(devices.time, "monotonic", return_value=5.0):
                bridge = FakeBridge()
                session = devices.InputDeviceSession(joystick_backend=Mock(), pointer_bridge=bridge)
                session.configure((touch, pen))
                self.addCleanup(session.stop)
                session.poll(focused=True, canvas_handle=123, paddle_x=240, canvas_width=480)
                session.receive_pointer(devices.PointerInput(kind, 1, 360, 150, True, phase="down"))
                session.receive_pointer(devices.PointerInput(kind, 1, 360, 150, False, phase="up"))

                bridge.unavailable_sources = frozenset((missing,))
                session.poll(focused=True, canvas_handle=123, paddle_x=240, canvas_width=480)
                session.receive_pointer(devices.PointerInput(missing_kind, 2, 120, 150, True, phase="down"))
                self.assertEqual(session.last_control_values, ())
                self.assertEqual(session.consume_teach_pointer_release_values(), ((source, 0.0),))
                self.assertEqual(session.consume_teach_pointer_release_values(), ())

                session.receive_pointer(devices.PointerInput(kind, 1, 360, 150, True, phase="down"))
                session.receive_pointer(devices.PointerInput(kind, 1, 360, 150, False, phase="up"))
                bridge.unavailable_sources = frozenset((touch, pen))
                session.poll(focused=True, canvas_handle=123, paddle_x=240, canvas_width=480)
                self.assertEqual(session.consume_teach_pointer_release_values(), ())
                self.assertTrue(session.selected_sources_are_unavailable)

    def test_pointer_initialization_failure_is_structured_but_shared_pointer_falls_back(self):
        class FailingBridge(FakeBridge):
            def install(self, hwnd, enabled_sources):
                self.installs.append((hwnd, enabled_sources))
                raise OSError("synthetic bridge failure")

        for source in ("Touchscreen", "Stylus / pen"):
            with self.subTest(source=source):
                session = devices.InputDeviceSession(pointer_bridge=FailingBridge())
                session.configure({source})
                session.poll(focused=True, canvas_handle=77)
                self.assertEqual(session.unavailable_sources, frozenset({source}))
                self.assertTrue(session.selected_sources_are_unavailable)
        shared = devices.InputDeviceSession(pointer_bridge=FailingBridge())
        shared.configure({devices.SOURCE_SHARED_POINTER})
        self.assertEqual(shared.poll(focused=True, canvas_handle=77), 0.0)
        self.assertEqual(shared.unavailable_sources, frozenset())
        self.assertFalse(shared.selected_sources_are_unavailable)
        self.assertEqual(
            shared.status["pointer"],
            "unavailable (OSError). The native pointer bridge is inactive.",
        )

        mixed = devices.InputDeviceSession(pointer_bridge=FailingBridge())
        mixed.configure({"Touchscreen", devices.SOURCE_KEYBOARD})
        mixed.poll(focused=True, canvas_handle=77)
        self.assertEqual(mixed.unavailable_sources, frozenset({"Touchscreen"}))
        self.assertFalse(mixed.selected_sources_are_unavailable)

    def test_pointer_initialization_failure_survives_later_polls_until_stop(self):
        api = FakeWinMM({
            0: devices.JoystickReading((32767,) * 6, 0),
        }, count=1)
        class FailingBridge(FakeBridge):
            def install(self, hwnd, enabled_sources):
                raise RuntimeError("synthetic bridge failure")

        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api),
            pointer_bridge=FailingBridge(),
        )
        session.configure({"Stylus / pen", "Game controller"})
        session.poll(focused=True, canvas_handle=77)
        self.assertEqual(session.unavailable_sources, frozenset({"Stylus / pen"}))
        self.assertFalse(session.selected_sources_are_unavailable)
        api.readings[0] = None
        session.poll(focused=True, canvas_handle=77)
        self.assertEqual(session.unavailable_sources,
                         frozenset({"Stylus / pen", "Game controller"}))
        self.assertTrue(session.selected_sources_are_unavailable)
        session.stop()
        self.assertEqual(session.unavailable_sources, frozenset())

    def test_teach_consumer_rejects_empty_sources_and_all_selected_input_loss(self):
        path = Path(__import__("shadowplayer_worker.practice.visual_play", fromlist=["__file__"]).__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main) if isinstance(node, ast.FunctionDef)}
        tick = ast.unparse(nested["tick"])
        self.assertIn("if not input_session.enabled_sources", tick)
        self.assertIn("input_session.selected_sources_are_unavailable", tick)
        self.assertLess(tick.index("if not input_session.enabled_sources"), tick.index("input_session.poll"))
        self.assertLess(tick.index("input_session.selected_sources_are_unavailable"), tick.index("sync_teach_input"))
        self.assertIn("if not selected", ast.unparse(nested["open_input_settings"]))

    def test_source_and_control_validation_rejects_corrupt_native_values(self):
        with self.assertRaises(ValueError):
            devices.validate_sources(["Keyboard", "Gyroscope"])
        with self.assertRaises(ValueError):
            devices.combine_controls((float("nan"),))
        with self.assertRaises(ValueError):
            devices.combine_controls((1.01,))
        with self.assertRaises(ValueError):
            devices.JoystickBinding("Game controller", slot=16)
        with self.assertRaises(ValueError):
            devices.JoystickReading((0, 0, 0, 0, 0, 65536), 0)
        with self.assertRaises(ValueError):
            devices.PointerInput("pen", 1, 4, 2, True, pressure=1.01)
        with self.assertRaises(ValueError):
            devices.PointerInput("touch", 1, float("inf"), 2, True)

    def test_timed_control_history_aligns_old_frames_before_later_release(self):
        history = devices.TimedControlHistory()
        self.assertTrue(history.record(1.0, -0.75))
        self.assertFalse(history.record(1.01, -0.75))
        self.assertTrue(history.record(1.08, 0.0))
        self.assertEqual(history.at(1.04), -0.75)
        self.assertEqual(history.at(1.08), 0.0)
        self.assertEqual(history.at(1.09), 0.0)
        with self.assertRaises(ValueError):
            history.record(1.07, 0.25)

    def test_timed_control_history_preserves_source_only_changes_and_active_intervals(self):
        history = devices.TimedControlHistory()
        self.assertTrue(history.record(1.0, 0.0, {devices.SOURCE_KEYBOARD},
                                       active_sources=()))
        self.assertTrue(history.record(1.1, 0.0, {"Game controller"},
                                       active_sources=()))
        self.assertEqual(history.count, 2)
        self.assertEqual(history.at_snapshot(1.05), (0.0, frozenset({devices.SOURCE_KEYBOARD}), frozenset()))
        self.assertEqual(history.at_snapshot(1.1), (0.0, frozenset({"Game controller"}), frozenset()))

        history.record(1.2, 0.5, {"Game controller"}, active_sources={"Game controller"})
        history.record(1.3, 0.0, {devices.SOURCE_KEYBOARD, "Game controller"}, active_sources=())
        self.assertEqual(
            history.active_sources_between(1.15, 1.25), frozenset({"Game controller"}),
        )
        self.assertEqual(history.active_sources_between(1.3, 1.4), frozenset())
        with self.assertRaises(ValueError):
            history.record(1.4, 0.0, {"Private device name"})
        with self.assertRaises(ValueError):
            history.record(1.4, 0.0, {devices.SOURCE_KEYBOARD},
                           active_sources={"Game controller"})

    def test_pointer_router_is_canvas_selected_contact_only_and_releases_on_capture_loss(self):
        received = []
        api = FakePointerApi({
            7: devices.NativePointerEvent("pen", 7, 181.25, 90.5, True, 0.3333),
            8: devices.NativePointerEvent("touch", 8, 300.75, 100.25, True, None),
        })
        router = devices.PointerMessageRouter(api, received.append)
        self.assertFalse(router.process(devices.WM_POINTERDOWN, 7, focused=False,
                                        enabled_sources={"Stylus / pen"}))
        self.assertEqual(received, [])
        self.assertFalse(router.process(devices.WM_POINTERDOWN, 7, focused=True,
                                        enabled_sources={"Touchscreen"}))
        self.assertTrue(router.process(devices.WM_POINTERDOWN, 7, focused=True,
                                       enabled_sources={"Stylus / pen"}))
        self.assertAlmostEqual(received[-1].x, 181.25)
        self.assertAlmostEqual(received[-1].pressure, 0.3333)
        accumulator = devices.PointerAccumulator()
        accumulator.update(received[-1])
        self.assertAlmostEqual(accumulator.control(240, 480), -0.0815890625)
        self.assertTrue(router.process(devices.WM_POINTERDOWN, 8, focused=True,
                                       enabled_sources={"Stylus / pen", "Touchscreen"}))
        self.assertEqual(accumulator.active_count, 1)
        for event in received[-1:]:
            accumulator.update(event)
        self.assertFalse(router.process(devices.WM_POINTERUPDATE, 8, focused=False,
                                         enabled_sources={"Stylus / pen", "Touchscreen"}))
        self.assertEqual(received[-1].phase, "cancel")
        self.assertEqual(router._active, {})
        router.process(devices.WM_POINTERCAPTURECHANGED, 0, focused=True,
                       enabled_sources={"Stylus / pen", "Touchscreen"})
        self.assertEqual(router._active, {})
        accumulator.clear()
        self.assertEqual(accumulator.active_count, 0)

    def test_injected_router_keeps_single_event_delivery_when_multiple_contacts_clear(self):
        received = []
        selected = {devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS}
        api = FakePointerApi({
            7: devices.NativePointerEvent("touch", 7, 360, 80, True),
            8: devices.NativePointerEvent("pen", 8, 120, 80, True),
        })
        router = devices.PointerMessageRouter(api, received.append)
        for pointer_id in api.events:
            self.assertTrue(router.process(devices.WM_POINTERDOWN, pointer_id,
                                           focused=True, enabled_sources=selected))
        self.assertTrue(router.process(devices.WM_POINTERCAPTURECHANGED, 0,
                                       focused=True, enabled_sources=selected))
        self.assertEqual(received[2:], [
            devices.PointerInput("touch", 7, 0, 0, False, phase="cancel"),
            devices.PointerInput("pen", 8, 0, 0, False, phase="cancel"),
        ])
        self.assertEqual(router._active, {})

    def test_win32_bridge_withdraws_multiple_contacts_without_recording_a_partial_state(self):
        shared, touch, pen = (
            devices.SOURCE_SHARED_POINTER, devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS,
        )
        selected = {shared, touch, pen}
        for failure in ("capture-changed", "read-error"):
            with self.subTest(failure=failure):
                api = FakeCanvasApi()
                api.restore_ok = True
                session = devices.InputDeviceSession()
                published = []

                def receive(event):
                    revision = session.pointer_revision
                    session.receive_pointer(event)
                    if session.pointer_revision != revision:
                        published.append(session.last_control_values)

                session.pointer_bridge = devices.Win32CanvasPointerBridge(
                    receive, lambda: True, lambda: selected, api=api,
                )
                self.addCleanup(session.stop)
                session.configure(selected)
                api.events.update({
                    7: devices.NativePointerEvent("touch", 7, 360, 80, True),
                    8: devices.NativePointerEvent("pen", 8, 120, 80, True),
                    9: devices.NativePointerEvent("touchpad", 9, 300, 80, True),
                })
                with patch.object(devices.time, "monotonic", return_value=10.0) as clock:
                    session.poll(focused=True, canvas_handle=700, paddle_x=240, canvas_width=480)
                    for pointer_id in api.events:
                        self.assertEqual(api.callback(700, devices.WM_POINTERDOWN, pointer_id, 0), 0)
                    clock.return_value = 10.40
                    session.record_shared_pointer(480, 80)
                    self.assertEqual(session.pointers.active_count, 4)
                    self.assertTrue(session.last_pointer_conflict)
                    previous_revision = session.pointer_revision
                    published.clear()

                    clock.return_value = 10.41
                    if failure == "capture-changed":
                        self.assertEqual(api.callback(700, devices.WM_POINTERCAPTURECHANGED, 7, 0), 0)
                    else:
                        with patch.object(api, "read_pointer", side_effect=OSError("synthetic failure")):
                            self.assertEqual(api.callback(700, devices.WM_POINTERUPDATE, 7, 0), 99)
                    self.assertEqual(published, [((shared, 1.0),)])
                    self.assertEqual(session.pointer_revision, previous_revision + 1)
                    self.assertEqual(session.pointers.active_count, 1)
                    self.assertFalse(session.last_pointer_conflict)
                    self.assertEqual(session.consume_teach_pointer_release_values(), ())

                    # A withdrawn contact cannot emit a late release. Genuine mouse motion still works.
                    self.assertEqual(api.callback(700, devices.WM_POINTERUP, 7, 0), 99)
                    self.assertEqual(published, [((shared, 1.0),)])
                    clock.return_value = 10.42
                    session.record_shared_pointer(0, 80)
                    self.assertEqual(session.last_control_values, ((shared, -1.0),))
                session.stop()

    def test_win32_bridge_cancels_invalid_reads_or_rebound_ids_without_a_release(self):
        touch, pen = devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS
        selected = {touch, pen}
        invalid_samples = (
            None,
            devices.NativePointerEvent("touch", 70, 360, 80, True),
            devices.NativePointerEvent("pen", 7, 360, 80, True),
            devices.NativePointerEvent("touch", 7, 360, 80, False),
            devices.NativePointerEvent("touch", 7, float("nan"), 80, True),
        )
        for sample in invalid_samples:
            with self.subTest(sample=sample):
                api = FakeCanvasApi()
                api.restore_ok = True
                session = devices.InputDeviceSession()
                session.pointer_bridge = devices.Win32CanvasPointerBridge(
                    session.receive_pointer, lambda: True, lambda: selected, api=api,
                )
                self.addCleanup(session.stop)
                session.configure(selected)
                with patch.object(devices.time, "monotonic", return_value=5.0):
                    session.poll(focused=True, canvas_handle=700, paddle_x=240, canvas_width=480)
                    api.events[7] = devices.NativePointerEvent("touch", 7, 360, 80, True)
                    api.events[8] = devices.NativePointerEvent("pen", 8, 120, 80, True)
                    self.assertEqual(api.callback(700, devices.WM_POINTERDOWN, 7, 0), 0)
                    self.assertEqual(api.callback(700, devices.WM_POINTERDOWN, 8, 0), 0)
                    self.assertEqual(dict(session.last_control_values), {touch: 0.5, pen: -0.5})
                    previous_revision = session.pointer_revision

                    api.events[7] = sample
                    self.assertEqual(api.callback(700, devices.WM_POINTERUPDATE, 7, 0), 99)
                    self.assertEqual(session.pointer_revision, previous_revision + 1)
                    self.assertEqual(session.last_control_values, ((pen, -0.5),))
                    self.assertEqual(session.consume_teach_pointer_release_values(), ())
                    self.assertEqual(api.callback(700, devices.WM_POINTERUP, 7, 0), 99)
                    self.assertEqual(session.pointer_revision, previous_revision + 1)
                    self.assertEqual(session.consume_teach_pointer_release_values(), ())

                    self.assertEqual(api.callback(700, devices.WM_POINTERUP, 8, 0), 0)
                    self.assertEqual(session.last_control_values, ())
                    self.assertEqual(session.consume_teach_pointer_release_values(), ((pen, 0.0),))

                    api.events[7] = devices.NativePointerEvent("pen", 7, 360, 80, True)
                    self.assertEqual(api.callback(700, devices.WM_POINTERDOWN, 7, 0), 0)
                    self.assertEqual(session.last_control_values, ((pen, 0.5),))
                session.stop()

    def test_pointer_info_abi_has_four_point_fields_before_time_and_pressure(self):
        point, rect, info, pen, touch = devices._win32_pointer_structures(ctypes)
        pointer_size = ctypes.sizeof(ctypes.c_void_p)
        point_base = 16 + 2 * pointer_size
        self.assertEqual(ctypes.sizeof(point), 8)
        self.assertEqual(info.ptPixelLocation.offset, point_base)
        self.assertEqual(info.ptHimetricLocation.offset, point_base + 8)
        self.assertEqual(info.ptPixelLocationRaw.offset, point_base + 16)
        self.assertEqual(info.ptHimetricLocationRaw.offset, point_base + 24)
        self.assertEqual(info.dwTime.offset, point_base + 32)
        self.assertGreater(info.dwKeyStates.offset, info.dwTime.offset)
        self.assertGreater(info.PerformanceCount.offset, info.dwKeyStates.offset)
        self.assertGreater(info.ButtonChangeType.offset, info.PerformanceCount.offset)
        self.assertEqual(pen.pointerInfo.offset, 0)
        self.assertEqual(pen.pressure.offset, ctypes.sizeof(info) + 8)
        self.assertEqual(touch.pointerInfo.offset, 0)
        self.assertEqual(touch.rcContactRaw.offset, ctypes.sizeof(info) + 8 + ctypes.sizeof(rect))
        if pointer_size == 8:
            self.assertEqual(ctypes.sizeof(info), 96)

    def test_native_pointer_api_uses_fake_dll_and_touchpad_enable_disable_signature(self):
        ctypes_module = FakeCtypes()
        user32 = FakeUser32(ctypes_module)
        api = devices.NativeWin32PointerApi(user32=user32, ctypes_module=ctypes_module)
        self.assertTrue(api.register_touchpad_window(123, True))
        self.assertTrue(api.register_touchpad_window(123, False))
        self.assertEqual(user32.register_calls, [(123, 1), (123, 0)])
        self.assertEqual(len(user32.RegisterTouchpadCapableWindow.argtypes), 2)
        event = api.read_pointer(5, hwnd=123)
        self.assertEqual((event.source, event.pointer_id, event.contact), ("pen", 5, True))
        self.assertEqual((event.x, event.y), (90.0, 80.0))
        self.assertEqual(event.pressure, 0.5)
        self.assertIn(("screen-to-client", 123), user32.events)

    def test_native_pointer_api_rejects_inconsistent_or_cancelled_records(self):
        ctypes_module = FakeCtypes()
        user32 = FakeUser32(ctypes_module)
        api = devices.NativeWin32PointerApi(user32=user32, ctypes_module=ctypes_module)
        for field, invalid_value in (
            ("pointer_id_offset", 1), ("reported_pointer_type", 2), ("pointer_flags", 0x8004),
        ):
            with self.subTest(field=field), patch.object(user32, field, invalid_value):
                self.assertIsNone(api.read_pointer(5, hwnd=123))
                self.assertEqual(user32.events, [])
        self.assertEqual(api.read_pointer(5, hwnd=123).pointer_id, 5)

    def test_subclass_chains_actual_replaced_proc_and_preserves_later_subclass(self):
        ctypes_module = FakeCtypes()
        user32 = FakeUser32(ctypes_module)
        user32.previous_at_set = 0x2000
        api = devices.NativeWin32PointerApi(user32=user32, ctypes_module=ctypes_module)
        previous, callback = api.install_canvas_subclass(123, lambda *_args: 0)
        self.assertEqual(previous, 0x2000)
        callback_address = ctypes.cast(callback, ctypes.c_void_p).value
        self.assertEqual(user32.procedure, callback_address)
        self.assertTrue(api.restore_canvas_subclass(123, previous, callback))
        self.assertEqual(user32.procedure, previous)

        previous, callback = api.install_canvas_subclass(123, lambda *_args: 0)
        callback_address = ctypes.cast(callback, ctypes.c_void_p).value
        user32.procedure = 0x3000  # A later subclass now sits above this one.
        set_calls_before = len([event for event in user32.events if event[0] == "set"])
        self.assertFalse(api.restore_canvas_subclass(123, previous, callback))
        self.assertEqual(user32.procedure, 0x3000)
        set_calls_after = len([event for event in user32.events if event[0] == "set"])
        self.assertEqual(set_calls_after, set_calls_before)
        self.assertNotEqual(callback_address, user32.procedure)

    def test_native_subclass_install_failure_raises_without_losing_original_proc(self):
        ctypes_module = FakeCtypes()
        user32 = FakeUser32(ctypes_module)
        user32.fail_set = True
        api = devices.NativeWin32PointerApi(user32=user32, ctypes_module=ctypes_module)
        with self.assertRaises(OSError):
            api.install_canvas_subclass(123, lambda *_args: 0)
        self.assertEqual(user32.procedure, 0x1000)
        self.assertIsNone(getattr(api, "_callback_ref", None))

    def test_post_install_exception_retains_callback_and_chain_target_for_cleanup(self):
        ctypes_module = FakeCtypes()
        user32 = FakeUser32(ctypes_module)
        user32.raise_after_set = True
        api = devices.NativeWin32PointerApi(user32=user32, ctypes_module=ctypes_module)
        previous, callback = api.install_canvas_subclass(123, lambda *_args: 0)
        self.assertEqual(previous, 0x1000)
        self.assertEqual(user32.procedure, ctypes.cast(callback, ctypes.c_void_p).value)
        self.assertIs(api._callback_ref, callback)
        user32.raise_after_set = False
        self.assertTrue(api.restore_canvas_subclass(123, previous, callback))
        self.assertEqual(user32.procedure, 0x1000)

    def test_pointer_bridge_disables_callbacks_and_retries_failed_restore(self):
        api = FakeCanvasApi()
        focus_reads = []
        selected = {"Mouse / touchpad pointer", "Stylus / pen"}
        received = []
        bridge = devices.Win32CanvasPointerBridge(
            received.append, lambda: focus_reads.append(True) or True,
            lambda: selected, api=api,
        )
        bridge.install(700, selected)
        self.assertEqual(api.register_calls, [(700, True)])
        self.assertEqual(bridge._wndproc(700, 0x000F, 0, 0), 99)
        self.assertEqual(focus_reads, [])
        api.events[4] = devices.NativePointerEvent("pen", 4, 100.0, 80.0, True, 0.5)
        self.assertEqual(bridge._wndproc(700, devices.WM_POINTERDOWN, 4, 0), 0)
        self.assertEqual(len(focus_reads), 1)
        self.assertEqual(received[-1].pressure, 0.5)
        self.assertFalse(bridge.uninstall())
        self.assertTrue(bridge.attached)
        self.assertIsNotNone(bridge._callback)
        self.assertFalse(bridge._enabled)
        calls_before = len(focus_reads)
        self.assertEqual(bridge._wndproc(700, 0x000F, 0, 0), 99)
        self.assertEqual(len(focus_reads), calls_before)
        api.restore_ok = True
        self.assertTrue(bridge.uninstall())
        self.assertFalse(bridge.attached)
        self.assertEqual(api.register_calls, [(700, True), (700, False)])

    def test_pointer_source_snapshot_does_not_change_existing_opposing_control_semantics(self):
        pointers = devices.PointerAccumulator()
        pointers.update(devices.PointerInput("mouse", 1, 360, 80, True))
        pointers.update(devices.PointerInput("pen", 2, 120, 80, True, 1.0))
        self.assertEqual(pointers.controls_by_source(240, 480), {
            "mouse": 0.5,
            "pen": -0.5,
        })
        self.assertEqual(pointers.control(240, 480), 0.0)

    def test_pointer_bridge_interrupted_install_disables_same_canvas(self):
        api = FakeCanvasApi()
        api.install_error = True
        bridge = devices.Win32CanvasPointerBridge(lambda _event: None, lambda: True,
                                                 lambda: {"Mouse / touchpad pointer"}, api=api)
        with self.assertRaises(OSError):
            bridge.install(701, {"Mouse / touchpad pointer"})
        self.assertEqual(api.register_calls, [(701, True), (701, False)])
        self.assertFalse(bridge.attached)
        self.assertIsNone(bridge._callback)

    def test_session_pointer_settings_are_volatile_and_stop_releases_pointer_state(self):
        bridge = FakeBridge()
        session = devices.InputDeviceSession(pointer_bridge=bridge)
        session.configure({"Keyboard", "Mouse / touchpad pointer", "Touchscreen"})
        session.poll(focused=True, canvas_handle=123, paddle_x=240, canvas_width=480)
        self.assertEqual(len(bridge.installs), 1)
        session.record_shared_pointer(380.0, 80.0)
        self.assertEqual(session.pointers.active_count, 1)
        session.receive_pointer(devices.PointerInput("touch", 4, 400.0, 80.0, True, phase="down"))
        self.assertEqual(session.pointers.active_count, 1)
        session.record_shared_pointer(50.0, 80.0)
        self.assertEqual(session.pointers.active_count, 1)
        self.assertGreater(session.poll(focused=True, paddle_x=240, canvas_width=480), 0)
        session.stop()
        self.assertEqual(session.pointers.active_count, 0)
        self.assertEqual(bridge.uninstalls, 1)
        self.assertFalse(session.active)

    def test_session_records_current_pointer_value_and_source_changes_without_identity(self):
        bridge = FakeBridge()
        session = devices.InputDeviceSession(pointer_bridge=bridge)
        session.configure({devices.SOURCE_SHARED_POINTER})
        self.assertEqual(session.poll(
            focused=True, canvas_handle=123, paddle_x=240, canvas_width=480,
        ), 0.0)
        self.assertEqual(session.last_control_values, ())
        initial_revision = session.pointer_revision
        session.record_shared_pointer(360.0, 80.0)
        self.assertEqual(session.pointer_revision, initial_revision + 1)
        self.assertEqual(session.last_control_value, 0.5)
        self.assertEqual(session.last_control_values, ((devices.SOURCE_SHARED_POINTER, 0.5),))
        session.record_shared_pointer(240.0, 80.0)
        self.assertEqual(session.last_control_value, 0.0)
        self.assertEqual(session.last_control_values, ((devices.SOURCE_SHARED_POINTER, 0.0),))
        session.stop()
        self.assertEqual(session.last_control_values, ())
        self.assertIsNone(session.last_control_value)

    # OpenAI-Codex_SourceCode04
    def test_cancel_shared_pointer_keeps_observed_touch_and_controller_values(self):
        shared, touch, controller = devices.SOURCE_SHARED_POINTER, devices.SOURCE_TOUCHSCREEN, "Game controller"
        api = FakeWinMM({0: devices.JoystickReading((32767,) * 6, devices.POV_CENTERED)})
        session = devices.InputDeviceSession(joystick_backend=devices.WinMMJoystickBackend(api))
        session.configure(
            {shared, touch, controller},
            {controller: devices.JoystickBinding(
                controller, axis="X", left_button=None, right_button=None, use_pov=False,
            )},
        )
        with patch.object(devices.time, "monotonic", return_value=10.0) as clock:
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            session.receive_pointer(devices.PointerInput("touch", 7, 300, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("touchpad", 8, 360, 80, True, phase="down"))
            clock.return_value = 10.5
            session.record_shared_pointer(420, 80)
            self.assertEqual(session.pointers.active_count, 3)
            self.assertEqual(session.last_control_sources, {shared, touch, controller})
            previous_revision = session.pointer_revision

            clock.return_value = 10.6
            session.cancel_shared_pointer()
            self.assertEqual(session.pointer_revision, previous_revision + 1)
            self.assertEqual(session.last_control_at, 10.6)
            self.assertEqual(session.pointers.active_count, 1)
            self.assertEqual(session.last_control_sources, {touch, controller})
            self.assertEqual(dict(session.last_control_values), {touch: 0.25, controller: 0.0})
            self.assertEqual(session.last_control_value, 0.25)
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

            session.receive_pointer(devices.PointerInput("touchpad", 8, 360, 80, False, phase="up"))
            self.assertEqual(session.consume_teach_pointer_release_values(), ())
            self.assertEqual(dict(session.last_control_values), {touch: 0.25, controller: 0.0})
        session.stop()

    def test_cancel_shared_pointer_invalidates_only_its_pending_release(self):
        shared, pen = devices.SOURCE_SHARED_POINTER, devices.SOURCE_STYLUS
        for native, source, expected in (("touchpad", shared, ()), ("pen", pen, ((pen, 0.0),))):
            with self.subTest(native=native), patch.object(devices.time, "monotonic", return_value=8.0):
                session = devices.InputDeviceSession()
                session.configure({shared, pen})
                session.poll(focused=True)
                session.receive_pointer(devices.PointerInput(native, 7, 100, 80, True, phase="down"))
                session.receive_pointer(devices.PointerInput(native, 7, 100, 80, False, phase="up"))
                self.assertEqual(session._teach_pointer_release, (source, 8.0))

                session.cancel_shared_pointer()
                self.assertEqual(session.consume_teach_pointer_release_values(), expected)
                self.assertEqual(session.last_control_values, ())
                session.stop()

    def test_neutral_connected_controller_is_a_valid_source_and_disconnect_is_not(self):
        api = FakeWinMM({0: devices.JoystickReading((32767,) * 6, devices.POV_CENTERED)})
        session = devices.InputDeviceSession(joystick_backend=devices.WinMMJoystickBackend(api))
        binding = devices.JoystickBinding(
            "Game controller", axis="X", left_button=None, right_button=None,
            use_pov=False,
        )
        session.configure({"Game controller"}, {"Game controller": binding})
        self.assertEqual(session.poll(focused=True), 0.0)
        self.assertEqual(session.last_control_values, (("Game controller", 0.0),))
        api.readings.clear()
        self.assertEqual(session.poll(focused=True), 0.0)
        self.assertEqual(session.last_control_values, ())
        self.assertTrue(session.selected_sources_are_unavailable)

    def test_connected_joystick_without_mapping_is_unavailable_not_neutral(self):
        source = "Game controller"
        api = FakeWinMM({0: devices.JoystickReading((32767,) * 6, devices.POV_CENTERED)})
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api),
            pointer_bridge=FakeBridge(),
        )
        binding = devices.JoystickBinding(
            source, axis=None, left_button=None, right_button=None, use_pov=False,
        )
        session.configure(
            {source, devices.SOURCE_TOUCHSCREEN},
            {source: binding},
        )
        self.assertEqual(session.poll(focused=True, paddle_x=240, canvas_width=480), 0.0)
        self.assertEqual(session.last_control_values, ())
        self.assertIn(source, session.unavailable_sources)
        self.assertIn("unavailable (no controls mapped)", session.status[source])
        self.assertFalse(session.selected_sources_are_unavailable)

        session.receive_pointer(
            devices.PointerInput("touch", 21, 240, 80, True, phase="down")
        )
        self.assertEqual(
            session.last_control_values, ((devices.SOURCE_TOUCHSCREEN, 0.0),),
        )
        self.assertNotIn(source, session.last_control_sources)
        session.stop()

    def test_linux_reading_distinguishes_unobserved_controls_from_neutral(self):
        source = "Game controller"
        neutral_axes = (32767,) * 6
        no_controls = devices.JoystickReading(
            neutral_axes, 0, devices.POV_CENTERED,
            axis_available=(False,) * 6,
            observed_buttons=frozenset(), pov_available=False,
        )
        axis_binding = devices.JoystickBinding(
            source, axis="X", left_button=None, right_button=None, use_pov=False,
        )
        self.assertFalse(devices._joystick_mapping_available(axis_binding, no_controls))
        self.assertEqual(devices._joystick_reading_components(axis_binding, no_controls), ())

        observed_neutral_axis = devices.JoystickReading(
            neutral_axes, 0, devices.POV_CENTERED,
            axis_available=(True, False, False, False, False, False),
            observed_buttons=frozenset(), pov_available=False,
        )
        self.assertTrue(devices._joystick_mapping_available(axis_binding, observed_neutral_axis))
        self.assertEqual(
            devices._joystick_reading_components(axis_binding, observed_neutral_axis),
            (0.0,),
        )

        button_binding = devices.JoystickBinding(
            source, axis=None, left_button=0, right_button=None, use_pov=False,
        )
        observed_release = devices.JoystickReading(
            neutral_axes, 0, devices.POV_CENTERED,
            axis_available=(False,) * 6,
            observed_buttons=frozenset((0,)), pov_available=False,
        )
        self.assertTrue(devices._joystick_mapping_available(button_binding, observed_release))
        self.assertEqual(
            devices._joystick_reading_components(button_binding, observed_release), (),
        )

    def test_linux_axis_and_hat_conversion_preserve_shared_control_scale(self):
        self.assertEqual(linux_devices._linux_axis_to_winmm(-32768), 0)
        self.assertEqual(linux_devices._linux_axis_to_winmm(0), 32767)
        self.assertEqual(linux_devices._linux_axis_to_winmm(32767), 65535)
        self.assertEqual(linux_devices._hat_to_pov(0, -1), 0)
        self.assertEqual(linux_devices._hat_to_pov(1, 0), 9000)
        self.assertEqual(linux_devices._hat_to_pov(0, 0), devices.POV_CENTERED)

    def test_pointer_contact_release_refreshes_sources_at_the_event_time(self):
        from unittest.mock import patch

        api = FakeWinMM({0: devices.JoystickReading((32767,) * 6, devices.POV_CENTERED)})
        session = devices.InputDeviceSession(joystick_backend=devices.WinMMJoystickBackend(api))
        controller = devices.JoystickBinding(
            "Game controller", axis="X", left_button=None, right_button=None,
            use_pov=False,
        )
        session.configure(
            {devices.SOURCE_TOUCHSCREEN, "Game controller"},
            {"Game controller": controller},
        )
        with patch.object(devices.time, "monotonic", return_value=1.0):
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            down = devices.PointerInput("touch", 7, 360, 80, True, phase="down")
            session.receive_pointer(down)
            self.assertIn(devices.SOURCE_TOUCHSCREEN, session.last_control_sources)
            self.assertEqual(session.last_control_value, 0.5)
            release_revision = session.pointer_revision
            session.receive_pointer(
                devices.PointerInput("touch", 7, 360, 80, False, phase="up")
            )
        self.assertEqual(session.pointer_revision, release_revision + 1)
        self.assertEqual(session.last_control_sources, frozenset(("Game controller",)))
        self.assertEqual(session.last_control_values, (("Game controller", 0.0),))
        self.assertEqual(session.last_control_value, 0.0)
        self.assertGreater(session.last_control_at, 0.0)
        with patch.object(devices.time, "monotonic", return_value=1.01):
            self.assertEqual(
                session.consume_teach_pointer_release_values(1.01),
                ((devices.SOURCE_TOUCHSCREEN, 0.0),),
            )
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

    def test_pointer_zero_requires_observation_and_normal_release_only(self):
        from unittest.mock import patch

        session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        session.configure({
            devices.SOURCE_SHARED_POINTER,
            devices.SOURCE_TOUCHSCREEN,
            devices.SOURCE_STYLUS,
        })
        with patch.object(devices.time, "monotonic", return_value=1.0):
            self.assertEqual(session.poll(focused=True, paddle_x=240, canvas_width=480), 0.0)
            self.assertEqual(session.last_control_values, ())
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, True, phase="down")
            )
            self.assertEqual(session.last_control_values, ((devices.SOURCE_TOUCHSCREEN, 0.0),))
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, False, phase="up")
            )
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.last_control_sources, frozenset())
        with patch.object(devices.time, "monotonic", return_value=1.01):
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            release = session.consume_teach_pointer_release_values(1.01)
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(
            release, ((devices.SOURCE_TOUCHSCREEN, 0.0),),
        )
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

        session.receive_pointer(
            devices.PointerInput("touch", 8, 360, 80, True, phase="down")
        )
        self.assertEqual(session.last_control_values, ((devices.SOURCE_TOUCHSCREEN, 0.5),))
        session.receive_pointer(
            devices.PointerInput("touch", 8, 360, 80, False, phase="cancel")
        )
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

        session.receive_pointer(
            devices.PointerInput("pen", 9, 120, 80, True, phase="down")
        )
        self.assertEqual(session.last_control_values, ((devices.SOURCE_STYLUS, -0.5),))
        session.receive_pointer(
            devices.PointerInput("pen", 9, 120, 80, False, phase="leave")
        )
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

        with patch.object(devices.time, "monotonic", return_value=4.0):
            session.receive_pointer(
                devices.PointerInput("touch", 10, 240, 80, True, phase="down")
            )
            self.assertEqual(
                session.last_control_values,
                ((devices.SOURCE_TOUCHSCREEN, 0.0),),
            )
            session.receive_pointer(
                devices.PointerInput("touch", 10, 240, 80, False, phase="up")
            )
            self.assertEqual(session.last_control_values, ())
            self.assertEqual(session.last_control_sources, frozenset())
            self.assertIsNone(session.poll(focused=False))
            self.assertEqual(session.consume_teach_pointer_release_values(), ())
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

        session.configure({devices.SOURCE_STYLUS})
        session.poll(focused=True, paddle_x=240, canvas_width=480)
        with patch.object(devices.time, "monotonic", return_value=5.0):
            session.receive_pointer(
                devices.PointerInput("pen", 11, 240, 80, True, phase="down")
            )
            self.assertEqual(
                session.last_control_values,
                ((devices.SOURCE_STYLUS, 0.0),),
            )
            session.receive_pointer(
                devices.PointerInput("pen", 11, 240, 80, False, phase="up")
            )
            self.assertEqual(session.last_control_values, ())
            self.assertEqual(session.last_control_sources, frozenset())
            session.configure({devices.SOURCE_STYLUS})
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            self.assertEqual(
                session.consume_teach_pointer_release_values(5.0), (),
            )
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

    def test_teach_pointer_release_requires_matching_contact_and_expires(self):
        from unittest.mock import patch

        source = devices.SOURCE_TOUCHSCREEN
        session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        session.configure({source})
        session.poll(focused=True, paddle_x=240, canvas_width=480)

        with patch.object(devices.time, "monotonic", return_value=1.0):
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, True, phase="down")
            )
            session.receive_pointer(
                devices.PointerInput("touch", 8, 240, 80, False, phase="up")
            )
        self.assertEqual(session.consume_teach_pointer_release_values(), ())

        with patch.object(devices.time, "monotonic", return_value=2.0):
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, False, phase="up")
            )
        with patch.object(devices.time, "monotonic", return_value=2.01):
            self.assertEqual(session.consume_teach_pointer_release_values(1.99), ())
            session.receive_pointer(
                devices.PointerInput("touch", 9, 360, 80, True, phase="down")
            )
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

        with patch.object(devices.time, "monotonic", return_value=3.0):
            session.receive_pointer(
                devices.PointerInput("touch", 9, 360, 80, False, phase="up")
            )
        with patch.object(devices.time, "monotonic", return_value=3.101):
            self.assertEqual(session.consume_teach_pointer_release_values(), ())
        session.stop()

    def test_pointer_release_is_cleared_by_cancel_and_leave(self):
        from unittest.mock import patch

        source = devices.SOURCE_TOUCHSCREEN
        for phase in ("cancel", "leave"):
            with self.subTest(phase=phase):
                session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
                session.configure({source})
                with patch.object(devices.time, "monotonic", return_value=6.0):
                    session.poll(focused=True, paddle_x=240, canvas_width=480)
                    session.receive_pointer(
                        devices.PointerInput("touch", 7, 240, 80, True, phase="down")
                    )
                    session.receive_pointer(
                        devices.PointerInput("touch", 7, 240, 80, False, phase="up")
                    )
                    session.receive_pointer(
                        devices.PointerInput("touch", 8, 240, 80, False, phase=phase)
                    )
                self.assertEqual(session.consume_teach_pointer_release_values(), ())
                session.stop()

    def test_native_pointer_cancel_preserves_shared_mouse_and_other_contacts(self):
        shared, touch, pen = (
            devices.SOURCE_SHARED_POINTER, devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS,
        )
        session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        session.configure({shared, touch, pen})
        with patch.object(devices.time, "monotonic", return_value=10.0) as clock:
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            session.receive_pointer(devices.PointerInput("touch", 7, 360, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("touch", 8, 300, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("pen", 9, 180, 80, True, phase="down"))
            clock.return_value = 10.20
            session.record_shared_pointer(480, 80)
            self.assertNotIn(shared, session.last_control_sources)

            clock.return_value = 10.40
            session.record_shared_pointer(480, 80)
            self.assertEqual(dict(session.last_control_values), {shared: 1.0, touch: 0.5, pen: -0.25})
            previous_revision = session.pointer_revision

            clock.return_value = 10.41
            session.receive_pointer(devices.PointerInput("touch", 7, 360, 80, False, phase="cancel"))
            self.assertEqual(session.pointer_revision, previous_revision + 1)
            self.assertEqual(dict(session.last_control_values), {shared: 1.0, touch: 0.25, pen: -0.25})
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

            clock.return_value = 10.42
            session.record_shared_pointer(0, 80)
            self.assertEqual(dict(session.last_control_values), {shared: -1.0, touch: 0.25, pen: -0.25})
            self.assertEqual(session.last_control_value, -1.0)

            clock.return_value = 10.43
            session.receive_pointer(devices.PointerInput("touch", 8, 300, 80, False, phase="up"))
            self.assertEqual(dict(session.last_control_values), {pen: -0.25})
            self.assertEqual(session.consume_teach_pointer_release_values(), ((touch, 0.0),))
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

            clock.return_value = 10.50
            session.record_shared_pointer(480, 80)
            self.assertNotIn(shared, session.last_control_sources)

    def test_unmatched_cancel_keeps_other_source_release_and_creates_no_sample(self):
        touch, pen = devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS
        session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        session.configure({touch, pen})
        with patch.object(devices.time, "monotonic", return_value=3.0) as clock:
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            session.receive_pointer(devices.PointerInput("pen", 9, 120, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("pen", 9, 120, 80, False, phase="up"))
            previous_revision = session.pointer_revision
            clock.return_value = 3.01
            session.receive_pointer(devices.PointerInput("touch", 9, 360, 80, False, phase="cancel"))
            self.assertEqual(session.pointer_revision, previous_revision)
            self.assertEqual(session.last_control_at, 3.0)
            self.assertEqual(session.last_control_values, ())
            self.assertEqual(session.consume_teach_pointer_release_values(), ((pen, 0.0),))
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

    def test_typed_cancel_batch_refreshes_only_after_all_matching_contacts_are_removed(self):
        shared, touch, pen = (
            devices.SOURCE_SHARED_POINTER, devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS,
        )
        session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        session.configure({shared, touch, pen})
        with patch.object(devices.time, "monotonic", return_value=10.0) as clock:
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            session.receive_pointer(devices.PointerInput("touch", 7, 360, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("touch", 8, 300, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("pen", 7, 180, 80, True, phase="down"))
            clock.return_value = 10.40
            session.record_shared_pointer(480, 80)
            self.assertEqual(dict(session.last_control_values), {shared: 1.0, touch: 0.5, pen: -0.25})
            self.assertTrue(session.last_pointer_conflict)
            previous_revision = session.pointer_revision

            clock.return_value = 10.41
            with patch.object(session, "_refresh_pointer_snapshot",
                              wraps=session._refresh_pointer_snapshot) as refresh:
                session.receive_pointer((
                    devices.PointerInput("touch", 7, 0, 0, False, phase="cancel"),
                    devices.PointerInput("pen", 7, 0, 0, False, phase="cancel"),
                    devices.PointerInput("pen", 99, 0, 0, False, phase="cancel"),
                ))
                refresh.assert_called_once_with(10.41)

            self.assertEqual(session.pointer_revision, previous_revision + 1)
            self.assertEqual(session.pointers.active_count, 2)
            self.assertEqual(dict(session.last_control_values), {shared: 1.0, touch: 0.25})
            self.assertFalse(session.last_pointer_conflict)
            self.assertEqual(session.last_control_at, 10.41)
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

            clock.return_value = 10.42
            session.record_shared_pointer(0, 80)
            self.assertEqual(dict(session.last_control_values), {shared: -1.0, touch: 0.25})
            clock.return_value = 10.43
            session.receive_pointer(devices.PointerInput("touch", 8, 300, 80, False, phase="up"))
            self.assertEqual(session.consume_teach_pointer_release_values(), ((touch, 0.0),))

    def test_invalid_typed_cancel_batch_has_no_side_effects_and_valid_limit_is_inclusive(self):
        touch, pen = devices.SOURCE_TOUCHSCREEN, devices.SOURCE_STYLUS
        session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        session.configure({touch, pen})
        matching = devices.PointerInput("touch", 7, 0, 0, False, phase="cancel")
        absent = tuple(
            devices.PointerInput("touch", pointer_id, 0, 0, False, phase="cancel")
            for pointer_id in range(100, 612)
        )
        invalid_batches = (
            (), (matching,), (matching, *absent), (matching, matching), (matching, object()),
            (matching, devices.PointerInput("pen", 8, 0, 0, False, phase="up")),
            (matching, devices.PointerInput("pen", 8, 0, 0, True, phase="cancel")),
            (matching, devices.PointerInput("mouse", 8, 0, 0, False, phase="cancel")),
            (matching, devices.PointerInput("touchpad", 8, 0, 0, False, phase="cancel")),
        )
        with patch.object(devices.time, "monotonic", return_value=5.0) as clock:
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            session.receive_pointer(devices.PointerInput("touch", 7, 360, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("pen", 8, 180, 80, True, phase="down"))
            session.receive_pointer(devices.PointerInput("pen", 8, 180, 80, False, phase="up"))
            previous_revision = session.pointer_revision

            clock.return_value = 5.05
            for index, batch in enumerate(invalid_batches):
                with self.subTest(batch=index):
                    session.receive_pointer(batch)
                    self.assertEqual(session.pointer_revision, previous_revision)
                    self.assertEqual(session.last_control_at, 5.0)
                    self.assertEqual(session.last_control_values, ((touch, 0.5),))
                    self.assertEqual(session.pointers.active_count, 1)
            session.receive_pointer(absent)
            self.assertEqual(session.pointer_revision, previous_revision)
            self.assertEqual(session.last_control_values, ((touch, 0.5),))

            session.receive_pointer((matching, *absent[:-1]))
            self.assertEqual(session.pointer_revision, previous_revision + 1)
            self.assertEqual(session.pointers.active_count, 0)
            self.assertEqual(session.last_control_values, ())
            self.assertEqual(session.last_control_sources, frozenset())
            self.assertEqual(session.consume_teach_pointer_release_values(), ((pen, 0.0),))
            self.assertEqual(session.consume_teach_pointer_release_values(), ())

    def test_controller_change_invalidates_pending_pointer_release(self):
        from unittest.mock import patch

        source = devices.SOURCE_TOUCHSCREEN
        api = FakeWinMM({0: devices.JoystickReading((32767,) * 6, 0)})
        session = devices.InputDeviceSession(
            joystick_backend=devices.WinMMJoystickBackend(api), pointer_bridge=FakeBridge(),
        )
        binding = devices.JoystickBinding(
            "Game controller", axis="X", left_button=None, right_button=None,
            use_pov=False,
        )
        session.configure({source, "Game controller"}, {"Game controller": binding})
        with patch.object(devices.time, "monotonic", return_value=4.0):
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, True, phase="down")
            )
            session.receive_pointer(
                devices.PointerInput("touch", 7, 240, 80, False, phase="up")
            )
        self.assertEqual(session.last_control_sources, frozenset(("Game controller",)))
        api.readings[0] = devices.JoystickReading((50000, 32767, 32767, 32767, 32767, 32767), 0)
        with patch.object(devices.time, "monotonic", return_value=4.01):
            session.poll(focused=True, paddle_x=240, canvas_width=480)
            changed_controller_values = session.last_control_values
        self.assertEqual(len(changed_controller_values), 1)
        self.assertEqual(changed_controller_values[0][0], "Game controller")
        self.assertGreater(changed_controller_values[0][1], 0.0)
        with patch.object(devices.time, "monotonic", return_value=4.02):
            self.assertEqual(session.consume_teach_pointer_release_values(4.02), ())
        session.stop()

    def test_continuous_control_is_recorded_trained_and_round_trips_as_package_v3(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        api = FakeWinMM()
        session = devices.InputDeviceSession(joystick_backend=devices.WinMMJoystickBackend(api))
        binding = devices.JoystickBinding(
            "Game controller", axis="X", left_button=None, right_button=None,
            use_pov=False, calibration=devices.AxisCalibration(0, 32767, 65535, 0.05),
        )
        session.configure({"Game controller"}, {"Game controller": binding})
        policy = PlayStyle()
        for index in range(24):
            group = index // 12
            dx = -36 + index % 3 if group == 0 else 36 + index % 3
            raw_axis = 18000 + index % 3 * 200 if group == 0 else 48000 + index % 3 * 200
            api.readings[0] = devices.JoystickReading(
                (raw_axis, 32767, 32767, 32767, 32767, 32767), 0,
            )
            control = session.poll(focused=True, canvas_handle=505,
                                   paddle_x=240, canvas_width=480)
            aligned = timeline.sample(1.0 + index * 0.025, dx, 120.125, control=control)
            self.assertEqual(aligned.action, 0)
            self.assertAlmostEqual(aligned.control, control)
            policy.record(aligned.timestamp, aligned.dx, aligned.dy,
                          aligned.control if aligned.control is not None else aligned.action)
        pointer_session = devices.InputDeviceSession(pointer_bridge=FakeBridge())
        pointer_session.configure({"Stylus / pen"})
        pointer_session.poll(focused=True, canvas_handle=505, paddle_x=240, canvas_width=480)
        pointer_session.receive_pointer(
            devices.PointerInput("pen", 8, 300.5, 82.25, True, 0.72, phase="down")
        )
        pointer_control = pointer_session.poll(focused=True, paddle_x=240, canvas_width=480)
        pointer_sample = timeline.sample(1.7, 42.125, 140.5, control=pointer_control)
        policy.record(pointer_sample.timestamp, pointer_sample.dx, pointer_sample.dy,
                      pointer_sample.control)
        self.assertEqual(timeline.quality_summary["direction_labels"], 25)
        self.assertTrue(policy.train())
        probes = (-35, 37)
        prediction = tuple(policy.predict(dx, 120.125) for dx in probes)
        self.assertTrue(all(type(value) is float for value in prediction))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-continuous.zip"
            save_package(policy, path, quality=timeline.quality_summary)
            import zipfile
            with zipfile.ZipFile(path) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                samples = json.loads(archive.read("samples.json"))
            self.assertEqual(manifest["version"], 3)
            self.assertTrue(any(type(row[3]) is float for row in samples))
            restored = load_package(path)
            self.assertEqual(restored.trained_samples(), policy.trained_samples())
            self.assertEqual(restored.teach_quality, timeline.quality_summary)
            self.assertEqual(tuple(restored.predict(dx, 120.125) for dx in probes), prediction)
        session.stop()
        pointer_session.stop()

    def test_continuous_game_control_scales_speed_and_rejects_invalid_values(self):
        round_ = Round("Teach")
        round_.advance(0.5, 0.1)
        self.assertEqual(round_.x, 258.0)
        with self.assertRaises(ValueError):
            round_.advance(float("nan"), 0.1)
        with self.assertRaises(ValueError):
            round_.advance(True, 0.1)
        with self.assertRaises(ValueError):
            PlayStyle().record(0, 0, 0, 10 ** 400)

    def test_legacy_v1_and_v2_manifests_reject_forged_float_actions(self):
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 16,
            "direction_labels": 16,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        for version, invalid_actions in (
                (1, (0.0, -0.45, 0.45)),
                (2, (0.0, -0.45, 0.45))):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                actions = [invalid_actions[index % len(invalid_actions)] for index in range(16)]
                rows = [[index * 0.02, -30.0 if index % 2 else 30.0,
                         120.0, actions[index]] for index in range(16)]
                payload = json.dumps(rows, allow_nan=False, separators=(",", ":")).encode("ascii")
                manifest = {
                    "version": version,
                    "algorithm": "signal-catch-knn-v1",
                    "columns": ["elapsed_seconds", "dx", "dy", "action"],
                    "count": len(rows),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
                if version == 2:
                    manifest["teach_quality"] = quality
                package_data = io.BytesIO()
                with ZipFile(package_data, "w") as archive:
                    archive.writestr(ZipInfo("manifest.json"), json.dumps(
                        manifest, allow_nan=False, separators=(",", ":")).encode("ascii"))
                    archive.writestr(ZipInfo("samples.json"), payload)
                path = Path(directory) / f"forged-v{version}.zip"
                path.write_bytes(package_data.getvalue())
                with self.assertRaisesRegex(ValueError, "Legacy packages require discrete"):
                    load_package(path)

    def test_teach_ui_polls_only_inside_focused_embedded_teach(self):
        path = Path(__import__("shadowplayer_worker.practice.visual_play", fromlist=["__file__"]).__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main) if isinstance(node, ast.FunctionDef)}
        tick = nested["tick"]
        text = ast.unparse(tick)
        self.assertIn("embedded_mode == 'Teach' and game.mode == 'Teach'", text)
        self.assertIn("input_session.poll", text)
        self.assertIn("input_session.selected_sources_are_unavailable", text)
        self.assertLess(text.index("input_session.selected_sources_are_unavailable"),
                        text.index("sync_teach_input"))
        self.assertIn("root.focus_get() is not canvas", text)
        self.assertIn("timed_controls.at_snapshot(observation.captured_at)", text)
        self.assertIn("input_session.stop()", ast.unparse(nested["stop"]))
        self.assertIn("open_input_settings", ast.unparse(main))
        self.assertIn("record_shared_pointer", ast.unparse(main))
        forbidden = {"joyGetPosEx", "SetCursorPos", "SendInput", "keybd_event"}
        calls = {node.func.id if isinstance(node.func, ast.Name) else
                 node.func.attr if isinstance(node.func, ast.Attribute) else ""
                 for node in ast.walk(main) if isinstance(node, ast.Call)}
        self.assertFalse(calls.intersection(forbidden))


class WinMMCapabilityTests(unittest.TestCase):
    def setUp(self):
        self.winmm = SyntheticWinMM()
        self.winmm.add_slot(2)
        self.api = self.winmm.make_api()
        self.backend = devices.WinMMJoystickBackend(api=self.api)

    def _poll_slots(self, *slots):
        return self.backend.poll(slots, enabled=True, focused=True)

    def _axis_session(self, **axes):
        session = devices.InputDeviceSession(joystick_backend=self.backend)
        bindings = {
            source: devices.JoystickBinding(
                source, slot=2, axis=axis, left_button=None, right_button=None, use_pov=False,
            )
            for source, axis in axes.items()
        }
        session.configure(bindings.keys(), bindings)
        return session

    def test_native_abi_and_probes_are_limited_to_the_focused_selected_slot(self):
        caps = self.api._caps_type
        self.assertEqual(self.winmm.joyGetDevCapsW.argtypes, [
            ctypes.c_size_t, ctypes.POINTER(caps), ctypes.c_uint,
        ])
        self.assertIs(self.winmm.joyGetDevCapsW.restype, ctypes.c_uint)
        self.assertEqual(self.winmm.joyGetPosEx.argtypes, [
            ctypes.c_uint, ctypes.POINTER(self.api._info_type),
        ])
        self.assertEqual(ctypes.sizeof(caps), 728)
        self.assertEqual(
            [caps.wXmin.offset, caps.wNumButtons.offset, caps.wRmin.offset,
             caps.wCaps.offset, caps.wNumAxes.offset, caps.wMaxButtons.offset],
            [68, 92, 104, 128, 136, 140],
        )

        backend = devices.WinMMJoystickBackend()
        with patch.object(devices, "WinMMJoystickApi", return_value=self.api) as create_api:
            self.assertEqual(backend.poll([2], enabled=False, focused=True), ({}, {}))
            self.assertEqual(backend.poll([2], enabled=True, focused=False), ({}, {}))
            self.assertEqual(backend.poll([], enabled=True, focused=True), ({}, {}))
            create_api.assert_not_called()
            self.assertEqual(self.winmm.calls, [])

            readings, statuses = backend.poll([2, 2], enabled=True, focused=True)
            create_api.assert_called_once_with()
        self.assertEqual(statuses, {2: "connected"})
        self.assertEqual(readings[2].axis_available, (True, True, False, False, False, False))
        self.assertEqual(self.winmm.calls, [
            ("count",), ("caps", 2, 728), ("read", 2, 52, 0xFF), ("caps", 2, 728),
        ])

    def test_missing_pedal_axis_does_not_label_a_real_wheel_neutral_as_pedal_input(self):
        wheel, pedal = "Steering wheel", "Accelerator pedal"
        session = self._axis_session(**{wheel: "X", pedal: "Z"})
        self.winmm.positions[2].update(dwZpos=0, dwButtons=1, dwPOV=9000)

        self.assertEqual(session.poll(focused=True), 0.0)
        self.assertEqual(dict(session.last_control_values), {wheel: 0.0})
        self.assertEqual(session.last_control_sources, frozenset({wheel}))
        self.assertEqual(session.unavailable_sources, frozenset({pedal}))

        self.winmm.positions[2]["dwXpos"] = 65535
        self.assertEqual(session.poll(focused=True), 1.0)
        self.assertEqual(dict(session.last_control_values), {wheel: 1.0})
        self.assertEqual(session.unavailable_sources, frozenset({pedal}))

        pedal_only = self._axis_session(**{pedal: "Z"})
        pedal_only.poll(focused=True)
        self.assertEqual(pedal_only.last_control_values, ())
        self.assertEqual(pedal_only.last_control_sources, frozenset())
        self.assertEqual(pedal_only.unavailable_sources, frozenset({pedal}))

    def test_advertised_high_axes_buttons_and_pov_keep_observed_values(self):
        self.winmm.capabilities[2].update(wNumAxes=5, wCaps=0x001E, wNumButtons=2)
        self.winmm.positions[2].update(
            dwZpos=0xFFFFFFFF, dwRpos=65535, dwUpos=32767, dwVpos=0,
            dwButtons=0x80000001, dwPOV=9000,
        )
        readings, _ = self._poll_slots(2)
        reading = readings[2]
        self.assertEqual(reading.axis_available, (True, True, False, True, True, True))
        self.assertEqual(reading.axes, (32767, 32767, 0, 65535, 32767, 0))
        self.assertEqual(reading.observed_buttons, frozenset({0, 1}))
        self.assertEqual(reading.buttons, 1)
        self.assertTrue(reading.pov_available)
        self.assertEqual(reading.pov, 9000)
        brake = "Brake pedal"
        session = self._axis_session(**{brake: "V"})
        session.poll(focused=True)
        self.assertEqual(dict(session.last_control_values), {brake: 0.0})

        self.winmm.positions[2].update(dwButtons=0, dwPOV=0xFFFFFFFF)
        readings, _ = self._poll_slots(2)
        self.assertEqual(readings[2].buttons, 0)
        self.assertEqual(readings[2].observed_buttons, frozenset({0, 1}))
        self.assertTrue(readings[2].pov_available)
        self.assertEqual(readings[2].pov, devices.POV_CENTERED)

    def test_ambiguous_standard_axis_does_not_hide_known_buttons(self):
        self.winmm.capabilities[2].update(wNumAxes=1, wNumButtons=1)
        self.winmm.positions[2].update(dwButtons=5, dwPOV=9000)
        readings, _ = self._poll_slots(2)
        self.assertEqual(readings[2].axis_available, (False,) * 6)
        self.assertEqual(readings[2].observed_buttons, frozenset({0}))
        self.assertEqual(readings[2].buttons, 1)
        self.assertFalse(readings[2].pov_available)
        self.assertEqual(readings[2].pov, devices.POV_CENTERED)

        self.winmm.capabilities[2]["wXmax"] = 0
        readings, _ = self._poll_slots(2)
        self.assertEqual(readings[2].axis_available, (False, True, False, False, False, False))

    def test_identified_poll_checks_product_and_capabilities_without_reading_names(self):
        self.winmm.capabilities[2].update(wMid=1, wPid=2)
        readings, states, identities = self.backend.poll_identified({2: None}, enabled=True, focused=True)
        identity = identities[2]
        self.assertTrue(devices.valid_winmm_identity(identity))
        self.assertEqual(identity[:4], [1, 2, 0, 0])
        self.assertIsNotNone(readings[2])
        self.assertEqual(states[2], "connected")

        # A different product with identical controls must not supply a sample.
        self.winmm.capabilities[2]["wPid"] = 3
        self.winmm.calls.clear()
        readings, states, identities = self.backend.poll_identified({2: identity}, enabled=True, focused=True)
        self.assertIsNone(readings[2])
        self.assertEqual(identities, {})
        self.assertFalse(any(call[0] == "read" for call in self.winmm.calls))
        # An explicit new binding can establish the new product.
        _, _, identities = self.backend.poll_identified({2: None}, enabled=True, focused=True)
        self.assertEqual(identities[2][:2], [1, 3])

    def test_identified_poll_rejects_mid_read_change_unknown_and_invalid_identity(self):
        self.winmm.capabilities[2].update(wMid=1, wPid=2)
        _, _, initial = self.backend.poll_identified({2: None}, enabled=True, focused=True)
        self.winmm.after_read = lambda slot: self.winmm.capabilities[slot].update(wPid=3)
        readings, _, identities = self.backend.poll_identified({2: initial[2]}, enabled=True, focused=True)
        self.assertIsNone(readings[2])
        self.assertEqual(identities, {})
        self.winmm.after_read = None
        self.winmm.capabilities[2]["wMid"] = 0
        self.winmm.calls.clear()
        self.assertIsNone(self.backend.poll_identified({2: None}, enabled=True, focused=True)[0][2])
        self.assertFalse(any(call[0] == "read" for call in self.winmm.calls))
        for invalid in ([], [True] * 16, [1, 2, 33, 0] + [-1] * 12):
            self.assertFalse(devices.valid_winmm_identity(invalid))
            with self.assertRaises(ValueError):
                self.backend.poll_identified({2: invalid}, enabled=True, focused=True)
        self.winmm.calls.clear()
        self.assertEqual(self.backend.poll_identified({2: None}, enabled=True, focused=False), ({}, {}, {}))
        self.assertEqual(self.winmm.calls, [])

    def test_identical_product_and_capabilities_are_not_a_physical_identity(self):
        self.winmm.capabilities[2].update(wMid=1, wPid=2)
        _, _, first = self.backend.poll_identified({2: None}, enabled=True, focused=True)
        self.winmm.add_slot(2, wMid=1, wPid=2)
        _, _, second = self.backend.poll_identified({2: first[2]}, enabled=True, focused=True)
        self.assertEqual(first, second)

    def test_hotplug_capability_change_rejects_the_sample_then_recovers_without_the_pedal(self):
        wheel, pedal = "Steering wheel", "Accelerator pedal"
        session = self._axis_session(**{wheel: "X", pedal: "Z"})
        self.winmm.capabilities[2].update(wNumAxes=3, wCaps=1)
        self.winmm.positions[2]["dwZpos"] = 65535
        session.poll(focused=True)
        self.assertEqual(dict(session.last_control_values), {wheel: 0.0, pedal: 1.0})

        self.winmm.after_read = lambda slot: self.winmm.capabilities[slot].update(wNumAxes=2, wCaps=0)
        session.poll(focused=True)
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.unavailable_sources, frozenset({wheel, pedal}))

        self.winmm.after_read = None
        session.poll(focused=True)
        self.assertEqual(dict(session.last_control_values), {wheel: 0.0})
        self.assertEqual(session.unavailable_sources, frozenset({pedal}))

    def test_bad_capabilities_or_position_disconnect_only_the_affected_slot(self):
        self.winmm.add_slot(1)
        cases = (
            ("capabilities failure", None, {}),
            ("position failure", {}, None),
            ("invalid counts", {"wNumAxes": 7}, {}),
            ("invalid button count", {"wMaxButtons": 1, "wNumButtons": 2}, {}),
            ("invalid advertised axis", {"wNumAxes": 3, "wCaps": 1, "wZmax": 0}, {}),
            ("out-of-range position", {"wXmin": 100}, {"dwXpos": 99}),
            ("invalid advertised hat", {"wCaps": 0x0010}, {"dwPOV": 36000}),
        )
        for name, caps, position in cases:
            with self.subTest(name=name):
                self.winmm.add_slot(2, **(caps or {}))
                if caps is None:
                    self.winmm.capabilities.pop(2)
                if position is None:
                    self.winmm.positions.pop(2)
                else:
                    self.winmm.positions[2].update(position)
                readings, statuses = self._poll_slots(1, 2)
                self.assertEqual(statuses, {1: "connected", 2: "disconnected"})
                self.assertIsInstance(readings[1], devices.JoystickReading)
                self.assertIsNone(readings[2])


class TeachControlEvidenceTests(unittest.TestCase):
    def test_touch_conflict_survives_combining_and_clears_on_release(self):
        from unittest.mock import patch
        for right, expected in ((25, 0.0), (40, 0.8)):
            with self.subTest(right=right), patch.object(devices.time, "monotonic", return_value=1.0):
                session = devices.InputDeviceSession()
                session.configure((devices.SOURCE_TOUCHSCREEN,))
                session.poll(focused=True, paddle_x=50, canvas_width=100)
                session.receive_pointer(devices.PointerInput("touch", 1, 25, 10, True))
                session.receive_pointer(devices.PointerInput("touch", 2, 50 + right, 10, True))
                self.assertTrue(session.last_pointer_conflict)
                self.assertAlmostEqual(session.last_control_value, expected)
                self.assertAlmostEqual(session.poll(focused=True, paddle_x=50, canvas_width=100), expected)
                self.assertTrue(session.last_pointer_conflict)
                session.receive_pointer(devices.PointerInput("touch", 1, 0, 0, False, phase="up"))
                self.assertFalse(session.last_pointer_conflict)
                session.receive_pointer(devices.PointerInput("touch", 3, 60, 10, True))
                self.assertFalse(session.last_pointer_conflict)
                session.receive_pointer(devices.PointerInput("touch", 4, 20, 10, True, pressure=0.0))
                self.assertFalse(session.last_pointer_conflict)
                session.stop()
                self.assertFalse(session.last_pointer_conflict)

    def test_single_source_reversal_is_not_simultaneous_conflict(self):
        history = devices.TimedControlHistory()
        source = devices.SOURCE_SHARED_POINTER
        for timestamp, value in ((1, -0.5), (2, 0.75), (3, 0.0)):
            mask, present = __import__(
                "shadowplayer_worker.practice.visual_play", fromlist=["_continuous_input_evidence"]
            )._continuous_input_evidence(((source, value),))
            history.record(timestamp, value, (source,),
                           active_sources=(source,) if value else (),
                           continuous_directions=mask, continuous_present=present)
        self.assertEqual(history.teach_evidence_between(1, 2), (3, True, 1, False))
        self.assertEqual(history.teach_evidence_between(2, 3), (2, True, 2, False))
        self.assertEqual(history.at_snapshot(2), (0.75, frozenset((source,)), frozenset((source,))))
        history.record(4, 0.0, (source, "Game controller"), active_sources=(source, "Game controller"),
                       continuous_directions=3, continuous_present=True)
        self.assertTrue(history.teach_evidence_between(3, 4)[3])
        for mask, present in ((True, True), (4, True), (1, False), (0, 1)):
            with self.subTest(mask=mask, present=present), self.assertRaises(ValueError):
                history.record(5, 0, (source,), continuous_directions=mask,
                               continuous_present=present)

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_Observed41
# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04
