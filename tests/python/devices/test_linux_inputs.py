"""Synthetic checks for Linux input adapters. OpenAI-Codex_LinuxInputs."""

from __future__ import annotations

from collections import deque
import sys
import time
import unittest
from pathlib import Path
from threading import Event, get_ident
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices import input_devices
from shadowplayer_worker.devices.linux_inputs import (
    LinuxCanvasPointerBridge,
    LinuxJoystickBackend,
    _LinuxJoystickDevice,
    _JS_EVENT_AXIS,
    _map_linux_axis_codes,
)
from shadowplayer_worker.devices.linux_xi2 import XI2DeviceLost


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
    def _wait_for_bridge_state(self, bridge: LinuxCanvasPointerBridge, condition) -> bool:
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            with bridge._lock:
                if condition():
                    return True
            time.sleep(0.001)
        return False

    def _wait_for_queue(self, bridge: LinuxCanvasPointerBridge) -> bool:
        return self._wait_for_bridge_state(bridge, lambda: bool(bridge._events))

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
            self.assertTrue(stream.closed.wait(1))
            focused["value"] = True
            self.assertEqual(bridge.drain(), 0)
            self.assertEqual([item.phase for item in received], ["down", "cancel"])
        finally:
            self.assertTrue(bridge.uninstall())

    def test_device_loss_discards_queued_motion_and_cancels_only_its_contacts(self):
        first = input_devices.PointerInput("touch", (7 << 32) | 9, 21, 32, True, phase="down")
        second = input_devices.PointerInput("touch", (7 << 32) | 10, 22, 33, True, phase="down")
        healthy_touch = input_devices.PointerInput("touch", (9 << 32) | 11, 25, 36, True, phase="down")
        healthy_pen = input_devices.PointerInput("pen", 8, 80, 92, True, phase="down")
        stream = FakePointerStream((first, second, healthy_touch, healthy_pen))
        selected = frozenset((input_devices.SOURCE_TOUCHSCREEN, input_devices.SOURCE_STYLUS))
        received = []
        bridge = LinuxCanvasPointerBridge(received.append, lambda: True, lambda: selected,
                                          api=FakePointerApi(stream=stream))
        try:
            bridge.install(823, selected)
            self.assertTrue(self._wait_for_bridge_state(bridge, lambda: len(bridge._events) == 4))
            self.assertEqual(bridge.drain(), 4)
            self.assertEqual(received, [first, second, healthy_touch, healthy_pen])

            stale = input_devices.PointerInput("touch", first.pointer_id, 400, 32, True)
            fresh = input_devices.PointerInput("pen", healthy_pen.pointer_id, 81, 92, True)
            stream.events.extend((stale, XI2DeviceLost("touch", 7), fresh))
            self.assertTrue(self._wait_for_bridge_state(
                bridge, lambda: ("touch", 7) in bridge._lost_devices and bool(bridge._events),
            ))
            self.assertEqual(bridge.drain(), 1)
            self.assertEqual(received[4], (
                input_devices.PointerInput("touch", first.pointer_id, 0, 0, False, phase="cancel"),
                input_devices.PointerInput("touch", second.pointer_id, 0, 0, False, phase="cancel"),
            ))
            self.assertIs(received[-1], fresh)
            self.assertEqual(bridge.unavailable_sources, frozenset())
            with bridge._lock:
                self.assertEqual(bridge._active, {("touch", healthy_touch.pointer_id), ("pen", 8)})
            self.assertEqual(bridge.drain(), 0)
            self.assertEqual(len(received), 6)
        finally:
            self.assertTrue(bridge.uninstall())

    def test_blocked_reader_revokes_last_contact_without_waiting_for_x_reply(self):
        event = input_devices.PointerInput("pen", 8, 14, 18, True, phase="down")
        reply_started, release_reply = Event(), Event()

        class BlockedStream(FakePointerStream):
            def read(self, timeout):
                if self.events:
                    return super().read(timeout)
                reply_started.set()
                release_reply.wait(1)
                return None

        stream = BlockedStream((event,))
        selected = frozenset((input_devices.SOURCE_STYLUS,))
        received = []
        clock = [10.0]
        bridge = LinuxCanvasPointerBridge(received.append, lambda: True, lambda: selected,
                                          api=FakePointerApi(stream=stream))
        with patch("shadowplayer_worker.devices.linux_inputs.monotonic", side_effect=lambda: clock[0]):
            try:
                bridge.install(824, selected)
                self.assertTrue(reply_started.wait(1))
                self.assertEqual(bridge.drain(), 1)
                clock[0] = 10.75
                self.assertEqual(bridge.drain(), 0)
                self.assertFalse(release_reply.is_set())
                self.assertEqual([item.phase for item in received], ["down", "cancel"])
                self.assertFalse(received[-1].contact)
                self.assertEqual(bridge.unavailable_sources, selected)
            finally:
                release_reply.set()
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
# Signature: OpenAI-Codex_SourceCode03
