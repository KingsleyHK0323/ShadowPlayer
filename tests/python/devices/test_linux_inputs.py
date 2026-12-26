"""Synthetic checks for Linux input adapters. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

from collections import deque
import sys
import time
import unittest
from pathlib import Path
from threading import Event, get_ident

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices import input_devices
from shadowplayer_worker.devices.linux_inputs import (
    LinuxCanvasPointerBridge,
    LinuxJoystickBackend,
    _LinuxJoystickDevice,
    _JS_EVENT_AXIS,
    _map_linux_axis_codes,
)


class FakeJoystickDevice:
    def __init__(self, reading) -> None:
        self.reading = reading
        self.closed = False

    def poll(self):
        return self.reading

    def close(self):
        self.closed = True


class FakeJoystickApi:
    def __init__(self) -> None:
        self.opened = []
        self.devices = {}

    def open_slot(self, slot: int):
        self.opened.append(slot)
        device = FakeJoystickDevice(input_devices.JoystickReading(
            (32767,) * 6, 0, input_devices.POV_CENTERED,
            axis_available=(True, False, False, False, False, False),
            observed_buttons=frozenset(), pov_available=False,
        ))
        self.devices[slot] = device
        return device


class FakePointerStream:
    def __init__(self, events=()) -> None:
        self.events = deque(events)
        self.first_read = Event()
        self.closed = Event()

    def read(self, timeout: float):
        if self.events:
            self.first_read.set()
            return self.events.popleft()
        self.closed.wait(timeout)
        return None

    def close(self) -> None:
        self.closed.set()


class FakePointerApi:
    def __init__(self, stream=None, error=None) -> None:
        self.stream = stream
        self.error = error
        self.open_calls = []

    def open_canvas_pointer_stream(self, canvas_xid, selected_sources):
        self.open_calls.append((canvas_xid, selected_sources))
        if self.error is not None:
            raise self.error
        return self.stream


class LinuxJoystickBackendTests(unittest.TestCase):
    def test_opens_only_selected_slots_and_closes_on_revoke(self):
        api = FakeJoystickApi()
        backend = LinuxJoystickBackend(api=api)
        readings, status = backend.poll((2, 2, 5), enabled=True, focused=True)
        self.assertEqual(api.opened, [2, 5])
        self.assertEqual(set(readings), {2, 5})
        self.assertEqual(status, {2: "connected", 5: "connected"})
        self.assertTrue(readings[2].axis_available[0])

        self.assertEqual(backend.poll((2, 5), enabled=False, focused=True), ({}, {}))
        self.assertTrue(api.devices[2].closed)
        self.assertTrue(api.devices[5].closed)

    def test_rejects_invalid_selection_before_opening_any_slot(self):
        api = FakeJoystickApi()
        backend = LinuxJoystickBackend(api=api)
        for slots in ((True,), (-1,), (16,)):
            with self.subTest(slots=slots), self.assertRaises(ValueError):
                backend.poll(slots, enabled=True, focused=True)
        self.assertEqual(api.opened, [])

    def test_axis_event_number_mapping_preserves_axis_and_hat_positions(self):
        axis_numbers, hat_axes = _map_linux_axis_codes(bytes((0x07, 0x00, 0x10, 0x11)))
        self.assertEqual(axis_numbers, {1: 0})
        self.assertEqual(hat_axes, {0x10: 2, 0x11: 3})

        device = object.__new__(_LinuxJoystickDevice)
        device._axis_number_to_slot = axis_numbers
        device._hat_code_to_axis = hat_axes
        device._axes = [32767] * 6
        device._axis_available = [False] * 6
        device._hat_x = 0
        device._hat_y = 0
        device._observed_hat = set()
        device._buttons = 0
        device._observed_buttons = set()
        device._apply_event(32767, _JS_EVENT_AXIS, 1)
        device._apply_event(-1, _JS_EVENT_AXIS, 2)
        device._apply_event(0, _JS_EVENT_AXIS, 3)
        self.assertTrue(device._axis_available[0])
        self.assertEqual(device._hat_x, -1)
        self.assertTrue(device._pov_available())
        self.assertEqual(device._current_pov(), 27000)


class LinuxCanvasPointerBridgeTests(unittest.TestCase):
    def _wait_for_queue(self, bridge: LinuxCanvasPointerBridge) -> bool:
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            with bridge._lock:
                if bridge._events:
                    return True
            time.sleep(0.001)
        return False

    def test_reads_selected_canvas_and_dispatches_only_on_caller_thread(self):
        event = input_devices.PointerInput("touch", 7, 21, 32, True, phase="down")
        stream = FakePointerStream((event,))
        api = FakePointerApi(stream=stream)
        enabled = {"sources": frozenset((input_devices.SOURCE_TOUCHSCREEN,))}
        focused = {"value": True}
        received = []
        caller_thread = get_ident()
        bridge = LinuxCanvasPointerBridge(
            lambda item: received.append((item, get_ident())),
            lambda: focused["value"],
            lambda: enabled["sources"],
            api=api,
        )
        try:
            bridge.install(819, enabled["sources"])
            self.assertTrue(stream.first_read.wait(1))
            self.assertTrue(self._wait_for_queue(bridge))
            self.assertEqual(bridge.drain(), 1)
            self.assertEqual(api.open_calls, [(819, frozenset((input_devices.SOURCE_TOUCHSCREEN,)))])
            self.assertEqual(received, [(event, caller_thread)])
        finally:
            self.assertTrue(bridge.uninstall())

    def test_focus_loss_cancels_active_contact_and_drops_queued_events(self):
        event = input_devices.PointerInput("pen", 3, 14, 18, True, phase="down")
        stream = FakePointerStream((event,))
        enabled = {"sources": frozenset((input_devices.SOURCE_STYLUS,))}
        focused = {"value": True}
        received = []
        bridge = LinuxCanvasPointerBridge(
            received.append, lambda: focused["value"], lambda: enabled["sources"],
            api=FakePointerApi(stream=stream),
        )
        try:
            bridge.install(820, enabled["sources"])
            self.assertTrue(stream.first_read.wait(1))
            self.assertTrue(self._wait_for_queue(bridge))
            self.assertEqual(bridge.drain(), 1)
            focused["value"] = False
            self.assertEqual(bridge.drain(), 0)
            self.assertEqual([item.phase for item in received], ["down", "cancel"])
            self.assertFalse(received[-1].contact)
        finally:
            self.assertTrue(bridge.uninstall())

    def test_stream_failure_marks_selected_typed_sources_unavailable(self):
        enabled_sources = frozenset((input_devices.SOURCE_TOUCHSCREEN,))
        bridge = LinuxCanvasPointerBridge(
            lambda _event: None, lambda: True, lambda: enabled_sources,
            api=FakePointerApi(error=OSError("synthetic stream unavailable")),
        )
        try:
            bridge.install(821, enabled_sources)
            deadline = time.monotonic() + 1
            while bridge.attached and time.monotonic() < deadline:
                time.sleep(0.001)
            self.assertEqual(bridge.unavailable_sources, enabled_sources)
        finally:
            self.assertTrue(bridge.uninstall())

    def test_shared_mouse_and_touchpad_do_not_start_a_second_pointer_stream(self):
        api = FakePointerApi(stream=FakePointerStream())
        sources = frozenset((input_devices.SOURCE_SHARED_POINTER,))
        bridge = LinuxCanvasPointerBridge(lambda _event: None, lambda: True,
                                          lambda: sources, api=api)
        self.assertIn("Tk canvas", bridge.install(822, sources))
        self.assertFalse(bridge.attached)
        self.assertEqual(api.open_calls, [])


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
