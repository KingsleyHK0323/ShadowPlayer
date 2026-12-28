"""Synthetic tests for the native desktop's local device boundary.

OpenAI-Codex_Inputs
OpenAI-Codex_ControlMap
"""

from dataclasses import replace
import unittest

from shadowplayer_worker.app.native_devices import NativeDevices
from shadowplayer_worker.devices.input_devices import JoystickReading


class FakeBackend:
    def __init__(self, readings=None, statuses=None):
        self.readings = readings if readings is not None else {}
        self.statuses = statuses if statuses is not None else {}
        self.calls = []
        self.closes = 0

    def poll(self, slots, *, enabled, focused):
        self.calls.append((tuple(slots), enabled, focused))
        return self.readings, self.statuses

    def close(self):
        self.closes += 1


def reading(available=None):
    return JoystickReading((0, 32767, 65535, 32767, 32767, 32767), 0,
                           axis_available=available)


def poll_params(selected=1 << 4, bindings=None, focused=True):
    return {"selected": selected, "bindings": [[4, 2, 0]] if bindings is None else bindings,
            "focused": focused}


class NativeDevicesTests(unittest.TestCase):
    def test_idle_and_unfocused_do_not_read_hardware(self):
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        self.assertEqual(backend.calls, [])
        result = devices.handle("devices_poll", poll_params(focused=False))
        self.assertIsNone(result["value"])
        self.assertEqual(result["states"], [])
        self.assertEqual(backend.calls, [])
        self.assertEqual(backend.closes, 1)
        devices.close()
        self.assertEqual(backend.closes, 1)

    def test_only_selected_bound_slots_are_read(self):
        backend = FakeBackend({2: reading(), 5: reading()}, {2: "connected", 5: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 5) | 3, [[5, 5, 2], [4, 2, 0]],
        ))
        self.assertEqual(backend.calls, [((2, 5), True, True)])
        self.assertEqual(result, {"value": 0.0, "states": [[4, "connected"], [5, "connected"]]})
        self.assertIs(type(result["value"]), float)
        devices.close()
        self.assertEqual(backend.closes, 1)

    def test_missing_binding_and_unavailable_axis_do_not_supply_partial_values(self):
        backend = FakeBackend({2: reading((False, True, True, True, True, True))}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params((1 << 4) | (1 << 5)))
        self.assertEqual(result, {"value": None, "states": [[5, "unbound"]]})
        self.assertEqual(backend.calls, [])
        backend = FakeBackend({2: reading((False, True, True, True, True, True))}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params())
        self.assertEqual(result, {"value": None, "states": [[4, "axis_unavailable"]]})
        devices.close()

    def test_test_is_one_read_and_closes_even_on_failure(self):
        backend = FakeBackend({2: reading()}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_test", {"index": 4, "slot": 2, "axis": 2, "focused": True})
        self.assertEqual(result, {"value": 1.0, "states": [[4, "connected"]]})
        self.assertEqual(backend.calls, [((2,), True, True)])
        self.assertEqual(backend.closes, 1)
        backend = FakeBackend({}, {2: "unavailable (private detail)"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_test", {"index": 4, "slot": 2, "axis": 0, "focused": True})
        self.assertEqual(result, {"value": None, "states": [[4, "unavailable"]]})
        self.assertEqual(backend.closes, 1)

    def test_rejects_unselected_duplicate_and_noninteger_bindings(self):
        for params in (
            poll_params(1 << 5),
            poll_params(1 << 4, [[4, 2, 0], [4, 2, 1]]),
            poll_params(1 << 4, [[4, True, 0]]),
            poll_params(1 << 4, [[4, 16, 0]]),
            poll_params(1 << 4, [[4, 0, 6]]),
            poll_params(True),
            {**poll_params(), "extra": 1},
        ):
            with self.subTest(params=params):
                backend = FakeBackend()
                devices = NativeDevices(backend=backend)
                with self.assertRaisesRegex(ValueError, "^invalid_device_request$"):
                    devices.handle("devices_poll", params)
                self.assertEqual(backend.calls, [])
                self.assertEqual(backend.closes, 1)

    def test_test_cannot_overlap_poll_or_read_when_unfocused(self):
        backend = FakeBackend({2: reading()}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        devices.handle("devices_poll", poll_params())
        with self.assertRaises(ValueError):
            devices.handle("devices_test", {"index": 4, "slot": 2, "axis": 0, "focused": True})
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(backend.closes, 1)
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        with self.assertRaises(ValueError):
            devices.handle("devices_test", {"index": 4, "slot": 2, "axis": 0, "focused": False})
        self.assertEqual(backend.calls, [])

    def test_explicit_pov_and_buttons_preserve_neutral_and_direction(self):
        for control, sample, expected in (
            ([4, 2, "pov"], replace(reading(), pov=4500, pov_available=True), 1.0),
            ([4, 2, "pov"], replace(reading(), pov=27000, pov_available=True), -1.0),
            ([4, 2, "pov"], replace(reading(), pov_available=True), 0.0),
            ([4, 2, "buttons", 0, 31],
             replace(reading(), buttons=1 << 31, observed_buttons=frozenset((0, 31))), 1.0),
            ([4, 2, "buttons", 0, 31],
             replace(reading(), buttons=1, observed_buttons=frozenset((0, 31))), -1.0),
            ([4, 2, "buttons", 0, 31],
             replace(reading(), observed_buttons=frozenset((0, 31))), 0.0),
        ):
            with self.subTest(control=control, expected=expected):
                backend = FakeBackend({2: sample}, {2: "connected"})
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_poll", poll_params(bindings=[control]))
                self.assertEqual(result, {"value": expected, "states": [[4, "connected"]]})
                self.assertIs(type(result["value"]), float)
                self.assertEqual(backend.calls, [((2,), True, True)])
                devices.close()

    def test_unobserved_controls_never_become_neutral_or_partial_input(self):
        for control, sample, reason in (
            ([4, 2, "pov"], replace(reading(), pov_available=False), "pov_unavailable"),
            ([4, 2, "buttons", 0, 31], reading(), "buttons_unavailable"),
            ([4, 2, "buttons", 0, 31],
             replace(reading(), observed_buttons=frozenset((0,))), "buttons_unavailable"),
        ):
            with self.subTest(control=control, reason=reason):
                backend = FakeBackend({2: sample, 5: reading()}, {2: "connected", 5: "connected"})
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_poll", poll_params(
                    (1 << 4) | (1 << 5), [control, [5, 5, 2]],
                ))
                self.assertEqual(result, {"value": None, "states": [[4, reason], [5, "connected"]]})
                devices.close()

    def test_explicit_control_test_is_focused_and_closes(self):
        for control, sample, expected in (
            ({"pov": True}, replace(reading(), pov=27000, pov_available=True), -1.0),
            ({"buttons": [3, 8]}, replace(reading(), buttons=1 << 8,
                                        observed_buttons=frozenset((3, 8))), 1.0),
        ):
            with self.subTest(control=control):
                backend = FakeBackend({2: sample}, {2: "connected"})
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_test", {
                    "index": 4, "slot": 2, "focused": True, **control,
                })
                self.assertEqual(result, {"value": expected, "states": [[4, "connected"]]})
                self.assertEqual(backend.calls, [((2,), True, True)])
                self.assertEqual(backend.closes, 1)

    def test_rejects_malformed_control_bindings_before_reading(self):
        for control in (
            [4, 2, "POV"], [4, 2, "pov", 0], [4, 2, "buttons", 0, 0],
            [4, 2, "buttons", True, 1], [4, 2, "buttons", -1, 1],
            [4, 2, "buttons", 0, 32], [4, 2, "buttons", 0], [3, 2, "pov"],
            [4, 16, "pov"], [4, 2, False],
        ):
            with self.subTest(control=control):
                backend = FakeBackend()
                devices = NativeDevices(backend=backend)
                with self.assertRaisesRegex(ValueError, "^invalid_device_request$"):
                    devices.handle("devices_poll", poll_params(bindings=[control]))
                self.assertEqual(backend.calls, [])
                self.assertEqual(backend.closes, 1)
        for control in (
            {"pov": False}, {"pov": 1}, {"buttons": [1, 1]}, {"buttons": [0, True]},
            {"buttons": [0]}, {"axis": 0, "pov": True},
        ):
            with self.subTest(control=control):
                backend = FakeBackend()
                devices = NativeDevices(backend=backend)
                with self.assertRaisesRegex(ValueError, "^invalid_device_request$"):
                    devices.handle("devices_test", {"index": 4, "slot": 2, "focused": True, **control})
                self.assertEqual(backend.calls, [])
                self.assertEqual(backend.closes, 1)

    def test_unknown_operation_does_not_read(self):
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        with self.assertRaises(ValueError):
            devices.handle("devices_unknown", {})
        self.assertEqual(backend.calls, [])


if __name__ == "__main__":
    unittest.main()
