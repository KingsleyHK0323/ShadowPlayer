"""Synthetic tests for the native desktop's local device boundary.

OpenAI-Codex_Inputs
OpenAI-Codex_ControlMap
OpenAI-Codex_CalibRuntime
OpenAI-Codex_SourceCode02
OpenAI-Codex_direction_matrix_qa
OpenAI-Codex_DeviceOverlapV
OpenAI-Codex_SharedButtonW
OpenAI-Codex_WinInputAQ
OpenAI-Codex_HostIdentityBA
   OpenAI-Codex_DeviceFixBB
"""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import native_devices as native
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
    @patch.object(native.sys, "platform", "linux")
    def test_identified_linux_shared_slots_and_failed_samples_are_atomic(self):
        identity = [11, 22, 33, 44]
        changed = [11, 23, 33, 44]

        class IdentifiedBackend(FakeBackend):
            def poll_identified(self, expected, *, enabled, focused):
                self.calls.append((expected.copy(), enabled, focused))
                return self.readings, self.statuses, self.observed

        backend = IdentifiedBackend({2: reading(), 3: JoystickReading((32767, 32767, 0, 32767, 32767, 32767), 0)},
                                    {2: "connected", 3: "connected"})
        backend.observed = {2: identity, 3: changed}
        devices = NativeDevices(backend=backend)
        params = {**poll_params((1 << 4) | (1 << 5) | (1 << 6),
                               [[4, 2, 0], [5, 2, 1], [6, 3, 2]]),
                  "identities": [[4, None], [5, identity], [6, changed]]}
        result = devices.handle("devices_poll", params)
        self.assertEqual(backend.calls, [({2: identity, 3: changed}, True, True)])
        self.assertEqual(result["identities"], [[4, identity], [5, identity], [6, changed]])
        self.assertEqual(result["states"], [[4, "connected"], [5, "connected"], [6, "connected"]])
        self.assertEqual(result["value"], -1.0)
        # OpenAI-Codex_DeviceFixBB: Opposing physical axes must not become neutral.
        conflict_backend = IdentifiedBackend(
            {2: reading(), 3: JoystickReading((32767,) * 6, 0)},
            {2: "connected", 3: "connected"})
        conflict_backend.observed = {2: identity, 3: changed}
        conflict = NativeDevices(backend=conflict_backend).handle("devices_poll", params)
        self.assertIsNone(conflict["value"])
        self.assertEqual(conflict["states"], [
            [4, "direction_conflict"], [5, "connected"], [6, "direction_conflict"]])
        self.assertEqual(conflict["identities"], [[4, identity], [5, identity], [6, changed]])
        self.assertEqual(conflict_backend.closes, 1)
        # A backend that reports a different or malformed identity cannot supply a value.
        for bad in (changed, [11, 22, 33, True], [11, 22, 33, 0], None,
                    [1, 2, 2, 0, 0, 65535, 0, 65535, *([-1, -1] * 4)]):
            with self.subTest(bad=bad):
                backend.observed = {2: bad, 3: changed}
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_poll", params)
                self.assertIsNone(result["value"])
                self.assertEqual(result["identities"], [])
                self.assertEqual(result["states"][:2], [[4, "unavailable"], [5, "unavailable"]])
        self.assertGreater(backend.closes, 0)

    @patch.object(native.sys, "platform", "win32")
    def test_identified_test_and_poll_use_the_same_identity_and_release(self):
        identity = [1, 2, 2, 0, 0, 65535, 0, 65535, *([-1, -1] * 4)]
        changed = identity.copy()
        changed[1] = 3

        class IdentifiedBackend(FakeBackend):
            def poll_identified(self, expected, *, enabled, focused):
                self.calls.append((expected.copy(), enabled, focused))
                return self.readings, self.statuses, {2: self.identity}

        backend = IdentifiedBackend({2: reading()}, {2: "connected"})
        backend.identity = identity
        devices = NativeDevices(backend=backend)
        test = {"index": 4, "slot": 2, "axis": 0, "focused": True,
                "identities": [[4, identity]]}
        result = devices.handle("devices_test", test)
        self.assertEqual(result, {"value": -1.0, "states": [[4, "connected"]],
                                  "identities": [[4, identity]]})
        self.assertEqual(backend.closes, 1)
        self.assertFalse(devices._polling)
        backend.identity = changed
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_test", test)
        self.assertEqual(result, {"value": None, "states": [[4, "unavailable"]], "identities": []})
        self.assertEqual(backend.calls, [({2: identity}, True, True)] * 2)
        before = len(backend.calls)
        for entries in ([], [[5, identity]], [[4, identity], [4, identity]],
                        [[4, [True] * 16]], [[4, [1, 2, 3, 4]]]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                devices.handle("devices_test", {**test, "identities": entries})
        with self.assertRaises(ValueError):
            devices.handle("devices_test", {**test, "focused": False})
        self.assertEqual(len(backend.calls), before)

    @patch.object(native.sys, "platform", "linux")
    def test_identified_unfocused_and_non_controller_never_read(self):
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        params = {**poll_params(focused=False), "identities": [[4, None]]}
        self.assertEqual(devices.handle("devices_poll", params),
                         {"value": None, "states": [], "identities": []})
        self.assertEqual(devices.handle("devices_poll", {
            **poll_params(15, []), "identities": [],
        }), {"value": None, "states": [], "identities": []})
        self.assertEqual(backend.calls, [])
    @patch.object(native.sys, "platform", "win32")
    def test_private_product_expectations_are_strict_and_never_partially_accepted(self):
        identity = [1, 2, 2, 0, 0, 65535, 0, 65535, *([-1, -1] * 4)]

        class IdentifiedBackend(FakeBackend):
            def poll_identified(self, expected, *, enabled, focused):
                self.calls.append((expected, enabled, focused))
                if any(v is not None and v != identity for v in expected.values()):
                    return {slot: None for slot in expected}, {}, {}
                return ({slot: reading() for slot in expected},
                        {slot: "connected" for slot in expected},
                        {slot: identity for slot in expected})

        backend = IdentifiedBackend()
        devices = NativeDevices(backend=backend)
        params = {**poll_params((1 << 4) | (1 << 5), [[4, 2, 0], [5, 2, 1]]),
                  "identities": [[4, None], [5, identity]]}
        result = devices.handle("devices_poll", params)
        self.assertEqual(result["identities"], [[4, identity], [5, identity]])
        self.assertEqual(backend.calls, [({2: identity}, True, True)])
        changed = identity.copy()
        changed[1] = 3
        result = devices.handle("devices_poll", {**params, "identities": [[4, changed], [5, changed]]})
        self.assertIsNone(result["value"])
        self.assertEqual(result["identities"], [])
        before = len(backend.calls)
        for entries in ([[4, identity], [4, identity]], [[4, None]],
                        [[5, identity], [4, identity]], [[4, identity], [5, [True] * 16]],
                        [[4, identity], [5, changed]]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                devices.handle("devices_poll", {**params, "identities": entries})
        self.assertEqual(len(backend.calls), before)

    def test_private_product_check_does_not_read_when_unfocused(self):
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        params = {**poll_params(focused=False), "identities": [[4, None]]}
        self.assertEqual(devices.handle("devices_poll", params),
                         {"value": None, "states": [], "identities": []})
        self.assertEqual(backend.calls, [])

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

    def _assert_selected_bound_slots(self, first_raw, second_raw, expected, status):
        sample = replace(reading(), axes=(first_raw, 32767, second_raw, 32767, 32767, 32767))
        backend = FakeBackend({2: sample, 5: sample}, {2: "connected", 5: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 5) | 3, [[5, 5, 2], [4, 2, 0]],
        ))
        self.assertEqual(backend.calls, [((2, 5), True, True)])
        self.assertEqual(result, {"value": expected, "states": [[4, status], [5, status]]})
        if expected is None:
            self.assertIsNone(result["value"])
            self.assertEqual(backend.closes, 1)
        else:
            self.assertIs(type(result["value"]), float)
            self.assertEqual(backend.closes, 0)
        devices.close()
        self.assertEqual(backend.closes, 1)

    def test_only_selected_bound_slots_are_read(self):
        for first_raw, second_raw in ((0, 65535), (65535, 0)):
            with self.subTest(first_raw=first_raw, second_raw=second_raw):
                self._assert_selected_bound_slots(first_raw, second_raw, None, "direction_conflict")

    def test_selected_bound_slots_both_neutral(self):
        self._assert_selected_bound_slots(32767, 32767, 0.0, "connected")

    def test_selected_bound_slots_same_direction(self):
        for raw, expected in ((0, -1.0), (65535, 1.0)):
            with self.subTest(raw=raw):
                self._assert_selected_bound_slots(raw, raw, expected, "connected")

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
            {"buttons": [0]}, {"axis": 0, "pov": True}, {"axis": "pov"}, {"axis": True},
        ):
            with self.subTest(control=control):
                backend = FakeBackend()
                devices = NativeDevices(backend=backend)
                with self.assertRaisesRegex(ValueError, "^invalid_device_request$"):
                    devices.handle("devices_test", {"index": 4, "slot": 2, "focused": True, **control})
                self.assertEqual(backend.calls, [])
                self.assertEqual(backend.closes, 1)

    def test_calibrated_test_and_poll_agree_for_each_source_and_axis(self):
        calibration = [1000, 30000, 61000, 10, 0, 1, 0]
        for index in range(4, 14):
            for axis in range(6):
                for raw, expected in ((0, 1.0), (1000, 1.0), (30000, 0.0),
                                      (45500, -4 / 9), (61000, -1.0), (65535, -1.0)):
                    with self.subTest(index=index, axis=axis, raw=raw):
                        axes = [32767] * 6
                        axes[axis] = raw
                        sample = replace(reading(), axes=tuple(axes))
                        backend = FakeBackend({2: sample}, {2: "connected"})
                        devices = NativeDevices(backend=backend)
                        polled = devices.handle("devices_poll", poll_params(
                            1 << index, [[index, 2, axis, *calibration]],
                        ))
                        devices.close()
                        devices = NativeDevices(backend=backend)
                        tested = devices.handle("devices_test", {
                            "index": index, "slot": 2, "axis": axis,
                            "focused": True, "calibration": calibration,
                        })
                        self.assertEqual(polled, tested)
                        self.assertEqual(polled["states"], [[index, "connected"]])
                        self.assertAlmostEqual(polled["value"], expected)
                        self.assertEqual(backend.calls, [((2,), True, True)] * 2)
                        self.assertEqual(backend.closes, 2)

    def test_unipolar_direction_zero_endpoint_and_default_sources(self):
        for index in range(4, 14):
            for raw in (0, 65535):
                with self.subTest(index=index, raw=raw):
                    sample = replace(reading(), axes=(raw,) * 6)
                    backend = FakeBackend({2: sample}, {2: "connected"})
                    devices = NativeDevices(backend=backend)
                    result = devices.handle("devices_test", {
                        "index": index, "slot": 2, "axis": 0, "focused": True,
                    })
                    expected = (0.0 if raw == 0 else 1.0) if index in (6, 7, 8, 11) else (
                        -1.0 if raw == 0 else 1.0)
                    self.assertEqual(result["value"], expected)
                    self.assertEqual(backend.closes, 1)

        for zero_at_max, raw, expected in ((0, 61000, -1.0), (1, 1000, -1.0),
                                           (0, 1000, 0.0), (1, 61000, 0.0)):
            with self.subTest(zero_at_max=zero_at_max, raw=raw):
                sample = replace(reading(), axes=(raw,) * 6)
                backend = FakeBackend({2: sample}, {2: "connected"})
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_test", {
                    "index": 6, "slot": 2, "axis": 0, "focused": True,
                    "calibration": [1000, 30000, 61000, 0, 1, 1, zero_at_max],
                })
                self.assertEqual(result["value"], expected)

    def test_bad_calibration_is_rejected_before_any_read(self):
        valid = [0, 32767, 65535, 8, 0, 0, 0]
        invalid = [
            [0, 0, 65535, 8, 0, 0, 0], [0, 65535, 65535, 8, 1, 0, 0],
            [-1, 32767, 65535, 8, 0, 0, 0], [0, 32767, 65536, 8, 0, 0, 0],
            [0, 32767, 65535, -1, 0, 0, 0], [0, 32767, 65535, 100, 0, 0, 0],
            [0, 32767, 65535, 8, 2, 0, 0], [0, 32767, 65535, 8, 0, 2, 0],
            [0, 32767, 65535, 8, 0, 0, 1], [0, 32767, 65535, 8, 1, 0, 2],
        ]
        for position in range(7):
            for value in (True, False, "1", 1.0, None):
                values = valid.copy()
                values[position] = value
                invalid.append(values)
        for calibration in invalid:
            for operation in ("devices_poll", "devices_test"):
                with self.subTest(calibration=calibration, operation=operation):
                    backend = FakeBackend()
                    devices = NativeDevices(backend=backend)
                    params = (poll_params(bindings=[[4, 2, 0, *calibration]])
                              if operation == "devices_poll" else
                              {"index": 4, "slot": 2, "axis": 0, "focused": True,
                               "calibration": calibration})
                    with self.assertRaisesRegex(ValueError, "^invalid_device_request$"):
                        devices.handle(operation, params)
                    self.assertEqual(backend.calls, [])
        for calibration in (None, (), [], valid[:-1], [*valid, 0]):
            with self.subTest(calibration=calibration):
                backend = FakeBackend()
                devices = NativeDevices(backend=backend)
                with self.assertRaises(ValueError):
                    devices.handle("devices_test", {
                        "index": 4, "slot": 2, "axis": 0, "focused": True,
                        "calibration": calibration,
                    })
                self.assertEqual(backend.calls, [])

    def test_calibration_is_axis_only_and_focus_is_required(self):
        calibration = [0, 32767, 65535, 8, 0, 0, 0]
        for operation, params in (
            ("devices_poll", poll_params(bindings=[[4, 2, "pov", *calibration]])),
            ("devices_poll", poll_params(bindings=[[4, 2, "buttons", 0, 1, *calibration]])),
            ("devices_test", {"index": 4, "slot": 2, "pov": True, "focused": True,
                              "calibration": calibration}),
            ("devices_test", {"index": 4, "slot": 2, "buttons": [0, 1], "focused": True,
                              "calibration": calibration}),
            ("devices_test", {"index": 4, "slot": 2, "axis": True, "focused": True,
                              "calibration": calibration}),
            ("devices_test", {"index": 4, "slot": 2, "axis": 0, "focused": False,
                              "calibration": calibration}),
        ):
            with self.subTest(operation=operation, params=params):
                backend = FakeBackend()
                devices = NativeDevices(backend=backend)
                with self.assertRaises(ValueError):
                    devices.handle(operation, params)
                self.assertEqual(backend.calls, [])
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            bindings=[[4, 2, 0, *calibration]], focused=False,
        ))
        self.assertEqual(result, {"value": None, "states": []})
        self.assertEqual(backend.calls, [])

    def test_independent_source_calibrations_and_opposing_controls(self):
        positive = [0, 32767, 65535, 0, 0, 0, 0]
        negative = [0, 32767, 65535, 0, 1, 1, 0]
        sample = replace(reading(), axes=(65535,) * 6)
        backend = FakeBackend({2: sample, 5: sample}, {2: "connected", 5: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 6),
            [[6, 5, 1, *negative], [4, 2, 0, *positive]],
        ))
        self.assertEqual(result, {"value": None, "states": [[4, "direction_conflict"], [6, "direction_conflict"]]})
        self.assertEqual(backend.calls, [((2, 5), True, True)])
        devices.close()
        backend.readings[5] = replace(sample, axes=(0,) * 6)
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 6),
            [[4, 2, 0, *positive], [6, 5, 1, *negative]],
        ))
        self.assertEqual(result["value"], 1.0)
        devices.close()
        backend.readings[2] = replace(sample, axes=(32767,) * 6)
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 6),
            [[4, 2, 0, *positive], [6, 5, 1, *negative]],
        ))
        self.assertEqual(result["value"], 0.0)
        devices.close()
        devices = NativeDevices(backend=backend)
        with self.assertRaises(ValueError):
            devices.handle("devices_poll", poll_params(
                1 << 4, [[4, 2, 0], [4, 2, 0, *positive]],
            ))
        self.assertEqual(len(backend.calls), 3)

    def test_shared_slot_keeps_each_source_calibration(self):
        positive = [0, 32767, 65535, 0, 0, 0, 0]
        negative = [0, 32767, 65535, 0, 1, 1, 0]
        for x, y, expected in ((49151, 65535, None), (65535, 32767, None),
                               (32767, 0, 0.0)):
            with self.subTest(x=x, y=y):
                sample = replace(reading(), axes=(x, y, 32767, 32767, 32767, 32767))
                backend = FakeBackend({2: sample}, {2: "connected"})
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_poll", poll_params(
                    (1 << 4) | (1 << 6),
                    [[4, 2, 0, *positive], [6, 2, 1, *negative]],
                ))
                states = ([[4, "direction_conflict"], [6, "direction_conflict"]]
                          if expected is None else [[4, "connected"], [6, "connected"]])
                self.assertEqual(result, {"value": expected, "states": states})
                devices.close()

    def test_buttons_conflict_before_combining_and_do_not_hide_other_slots(self):
        both = replace(reading(), buttons=(1 << 3) | (1 << 8),
                       observed_buttons=frozenset((3, 8)))
        for operation, params in (
            ("devices_test", {"index": 4, "slot": 2, "buttons": [3, 8], "focused": True}),
            ("devices_poll", poll_params(bindings=[[4, 2, "buttons", 3, 8]])),
        ):
            with self.subTest(operation=operation):
                backend = FakeBackend({2: both}, {2: "connected"})
                devices = NativeDevices(backend=backend)
                self.assertEqual(devices.handle(operation, params),
                                 {"value": None, "states": [[4, "direction_conflict"]]})
                self.assertEqual(backend.closes, 1)
                devices.close()
                self.assertEqual(backend.closes, 1)
        backend = FakeBackend({2: both, 5: reading()}, {2: "connected", 5: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 5), [[4, 2, "buttons", 3, 8], [5, 5, 2]],
        ))
        self.assertEqual(result, {"value": None,
                                  "states": [[4, "direction_conflict"], [5, "direction_conflict"]]})
        devices.close()

    def test_linux_axis_scale_matches_shared_calibration_endpoints(self):
        from shadowplayer_worker.devices.linux_inputs import _linux_axis_to_winmm

        for raw, normalized, expected in ((-32768, 0, -1.0), (0, 32767, 0.0),
                                          (32767, 65535, 1.0)):
            with self.subTest(raw=raw):
                shared = _linux_axis_to_winmm(raw)
                self.assertEqual(shared, normalized)
                sample = replace(reading(), axes=(shared,) * 6)
                backend = FakeBackend({2: sample}, {2: "connected"})
                devices = NativeDevices(backend=backend)
                result = devices.handle("devices_test", {
                    "index": 4, "slot": 2, "axis": 0, "focused": True,
                    "calibration": [0, 32767, 65535, 8, 0, 0, 0],
                })
                self.assertEqual(result["value"], expected)

    def test_duplicate_physical_controls_are_rejected_before_open(self):
        class NoOpenDevices(NativeDevices):
            def _get_backend(self):
                raise AssertionError("An invalid mapping must not open a backend")

        calibrated = [0, 32767, 65535, 8, 1, 1, 0]
        pairs = (
            ([4, 2, 0], [6, 2, 0, *calibrated]),
            ([4, 2, "pov"], [6, 2, "pov"]),
            ([4, 2, "buttons", 1, 8], [6, 2, "buttons", 1, 8]),
            ([4, 2, "buttons", 1, 8], [6, 2, "buttons", 8, 1]),
            ([4, 2, "buttons", 1, 8], [6, 2, "buttons", 1, 9]),
            ([4, 2, "buttons", 1, 8], [6, 2, "buttons", 9, 1]),
            ([4, 2, "buttons", 1, 8], [6, 2, "buttons", 8, 9]),
        )
        for first, second in pairs:
            with self.subTest(first=first, second=second):
                devices = NoOpenDevices()
                with self.assertRaises(ValueError):
                    devices.handle("devices_poll", poll_params(
                        (1 << 4) | (1 << 6), [first, second]))
                self.assertFalse(devices._polling)

    def test_distinct_controls_and_slots_can_share_a_controller(self):
        sample = JoystickReading((32767,) * 6, 0, observed_buttons=frozenset((1, 8)))
        backend = FakeBackend({2: sample, 3: sample}, {2: "connected", 3: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            sum(1 << i for i in range(4, 9)),
            [[4, 2, 0], [5, 2, 1], [6, 2, "pov"],
             [7, 2, "buttons", 1, 8], [8, 3, 0, 0, 32767, 65535, 8, 0, 0, 0]],
        ))
        self.assertEqual(result, {"value": 0.0, "states": [[i, "connected"] for i in range(4, 9)]})
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(set(backend.calls[0][0]), {2, 3})
        self.assertEqual(backend.calls[0][1:], (True, True))
        devices.close()
        self.assertEqual(backend.closes, 1)

    def test_disjoint_buttons_and_shared_buttons_on_other_slots_are_allowed(self):
        sample = JoystickReading((32767,) * 6, 0, observed_buttons=frozenset((1, 2, 8, 9)))
        backend = FakeBackend({2: sample, 3: sample}, {2: "connected", 3: "connected"})
        devices = NativeDevices(backend=backend)
        result = devices.handle("devices_poll", poll_params(
            (1 << 4) | (1 << 6) | (1 << 7),
            [[4, 2, "buttons", 1, 8], [6, 2, "buttons", 2, 9], [7, 3, "buttons", 1, 8]],
        ))
        self.assertEqual(result, {"value": 0.0, "states": [[i, "connected"] for i in (4, 6, 7)]})
        self.assertEqual(len(backend.calls), 1)
        devices.close()

    def test_shared_button_closes_existing_poll_without_reading_again(self):
        backend = FakeBackend({2: reading()}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        devices.handle("devices_poll", poll_params(bindings=[[4, 2, "buttons", 1, 8]]))
        self.assertTrue(devices._polling)
        with self.assertRaises(ValueError):
            devices.handle("devices_poll", poll_params(
                (1 << 4) | (1 << 6), [[4, 2, "buttons", 1, 8], [6, 2, "buttons", 9, 1]]))
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(backend.closes, 1)
        self.assertFalse(devices._polling)

    def test_overlap_closes_existing_poll_without_reading_again(self):
        backend = FakeBackend({2: reading()}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        devices.handle("devices_poll", poll_params())
        self.assertTrue(devices._polling)
        with self.assertRaises(ValueError):
            devices.handle("devices_poll", poll_params(
                (1 << 4) | (1 << 6), [[4, 2, 0], [6, 2, 0]]))
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(backend.closes, 1)
        self.assertFalse(devices._polling)
        devices.close()
        self.assertEqual(backend.closes, 1)

    def test_single_device_test_remains_independent_of_other_bindings(self):
        backend = FakeBackend({2: reading()}, {2: "connected"})
        devices = NativeDevices(backend=backend)
        for source in (4, 6):
            if source == 6:
                devices = NativeDevices(backend=backend)
            result = devices.handle("devices_test", {
                "index": source, "slot": 2, "axis": 0, "focused": True})
            self.assertEqual(result["states"], [[source, "connected"]])
        self.assertEqual(len(backend.calls), 2)
        self.assertEqual(backend.closes, 2)

    def test_unknown_operation_does_not_read(self):
        backend = FakeBackend()
        devices = NativeDevices(backend=backend)
        with self.assertRaises(ValueError):
            devices.handle("devices_unknown", {})
        self.assertEqual(backend.calls, [])


# OpenAI-Codex_InputPollAP: Check actual service bindings and reader calls for
# every source using synthetic readings only.
class InputPollMatrixTests(unittest.TestCase):
    sources = (
        "Game controller", "Steering wheel", "Accelerator pedal", "Brake pedal",
        "Clutch pedal", "Gear shifter", "Flight stick", "Throttle lever",
        "Rudder pedals", "Arcade stick",
    )

    def test_each_source_axis_buttons_and_pov_use_the_selected_slot(self):
        calibration = [0, 32767, 65535, 0, 0, 0, 0]
        cases = (
            ("axis", 0, 0, -1.0),
            ("axis", 0, 32767, 0.0),
            ("axis", 0, 65535, 1.0),
            ("buttons", (3, 8), 1 << 3, -1.0),
            ("buttons", (3, 8), 0, 0.0),
            ("buttons", (3, 8), 1 << 8, 1.0),
            ("pov", True, 27000, -1.0),
            ("pov", True, 65535, 0.0),
            ("pov", True, 9000, 1.0),
        )
        for index, source in enumerate(self.sources, 4):
            slot = index - 4
            for kind, control, raw, expected in cases:
                with self.subTest(source=source, index=index, kind=kind, raw=raw):
                    axis_raw = raw if kind == "axis" else 32767
                    sample = JoystickReading(
                        (axis_raw,) * 6, raw if kind == "buttons" else 0,
                        pov=raw if kind == "pov" else 65535,
                        observed_buttons=frozenset((3, 8)),
                    )
                    backend = FakeBackend({slot: sample}, {slot: "connected"})
                    devices = NativeDevices(backend=backend)
                    if kind == "axis":
                        binding = [index, slot, control, *calibration]
                        test_control = {"axis": control, "calibration": calibration}
                    elif kind == "buttons":
                        binding = [index, slot, "buttons", *control]
                        test_control = {"buttons": list(control)}
                    else:
                        binding = [index, slot, "pov"]
                        test_control = {"pov": True}
                    components = native._joystick_reading_components
                    with patch.object(native, "_joystick_reading_components", wraps=components) as mapped:
                        polled = devices.handle("devices_poll", poll_params(
                            (1 << index) | 0b1111, [binding],
                        ))
                        self.assertEqual(polled, {"value": expected, "states": [[index, "connected"]]})
                        self.assertIs(type(polled["value"]), float)
                        self.assertEqual(backend.calls, [((slot,), True, True)])
                        self.assertEqual(backend.closes, 0)
                        mapped.assert_called_once()
                        actual_binding, actual_reading = mapped.call_args.args
                        self.assertEqual((actual_binding.source, actual_binding.slot), (source, slot))
                        self.assertIs(actual_reading, sample)
                        if kind == "axis":
                            self.assertEqual(actual_binding.axis, "X")
                            self.assertEqual(actual_binding.calibration.deadzone, 0.0)
                        devices.close()
                        devices.close()
                        self.assertEqual(backend.closes, 1)

                    backend = FakeBackend({slot: sample}, {slot: "connected"})
                    devices = NativeDevices(backend=backend)
                    tested = devices.handle("devices_test", {
                        "index": index, "slot": slot, "focused": True, **test_control,
                    })
                    self.assertEqual(tested, polled)
                    self.assertEqual(backend.calls, [((slot,), True, True)])
                    self.assertEqual(backend.closes, 1)
                    self.assertFalse(devices._polling)

    def test_all_sources_selected_and_each_missing_source_blocks_partial_input(self):
        selected = sum(1 << index for index in range(4, 14)) | 0b1111
        calibration = [0, 32767, 65535, 0, 0, 0, 0]
        bindings = [[index, index - 4, 0, *calibration] for index in range(4, 14)]
        neutral = JoystickReading((32767,) * 6, 0)
        for missing in (None, *range(4, 14)):
            with self.subTest(missing=missing):
                readings = {slot: neutral for slot in range(10)}
                statuses = {slot: "connected" for slot in range(10)}
                if missing is not None:
                    statuses[missing - 4] = "unavailable"
                backend = FakeBackend(readings, statuses)
                devices = NativeDevices(backend=backend)
                with patch.object(native, "_joystick_reading_components",
                                  wraps=native._joystick_reading_components) as mapped:
                    result = devices.handle("devices_poll", poll_params(selected, bindings[::-1]))
                self.assertEqual(backend.calls, [(tuple(range(10)), True, True)])
                seen = [call.args[0].source for call in mapped.call_args_list]
                self.assertEqual(seen, [source for index, source in enumerate(self.sources, 4)
                                        if index != missing])
                self.assertEqual(result["states"], [
                    [index, "unavailable" if index == missing else "connected"]
                    for index in range(4, 14)
                ])
                if missing is None:
                    self.assertEqual(result["value"], 0.0)
                    self.assertIs(type(result["value"]), float)
                else:
                    self.assertIsNone(result["value"])
                devices.close()
                self.assertEqual(backend.closes, 1)
                self.assertFalse(devices._polling)

    def test_non_controller_selections_and_stop_do_not_open_a_reader(self):
        class NoOpenDevices(NativeDevices):
            def _get_backend(self):
                raise AssertionError("No controller reader should be opened")

        for selected in (0, 1, 2, 4, 8, 15):
            with self.subTest(selected=selected):
                devices = NoOpenDevices()
                self.assertEqual(devices.handle("devices_poll", poll_params(
                    selected, [],
                )), {"value": None, "states": []})
                self.assertFalse(devices._polling)

        backend = FakeBackend({0: JoystickReading((65535,) * 6, 0)}, {0: "connected"})
        devices = NativeDevices(backend=backend)
        self.assertEqual(devices.handle("devices_poll", poll_params(1 << 4, [[4, 0, 0]]))["value"], 1.0)
        stopped = devices.handle("devices_poll", poll_params((1 << 4) | 15, [[4, 0, 0]], focused=False))
        self.assertEqual(stopped, {"value": None, "states": []})
        self.assertEqual(backend.calls, [((0,), True, True)])
        self.assertEqual(backend.closes, 1)
        self.assertFalse(devices._polling)
        devices.close()
        self.assertEqual(backend.closes, 1)

if __name__ == "__main__":
    unittest.main()
