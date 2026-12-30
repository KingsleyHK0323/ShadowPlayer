"""Synthetic checks for Linux input adapters. OpenAI-Codex_LinuxInputs.
OpenAI-Codex_LinuxIdentityBA
"""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import stat
import struct
import sys
import time
import unittest
from pathlib import Path
from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices import input_devices, linux_inputs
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


@contextmanager
def synthetic_native_joystick(axis_codes):
    events = deque()

    def ioctl(fd, request, buffer, mutate):
        if fd != 31 or mutate is not True:
            raise AssertionError("Unexpected synthetic joystick ioctl")
        if request == linux_inputs._JSIOCGAXES:
            buffer[0] = len(axis_codes)
        elif request == linux_inputs._JSIOCGBUTTONS:
            buffer[0] = 2
        elif request == linux_inputs._JSIOCGAXMAP:
            buffer[:len(axis_codes)] = axis_codes
        else:
            raise AssertionError("Unknown synthetic joystick ioctl")

    def queue_events(*records):
        events.append(b"".join(struct.pack("@IhBB", 0, *record) for record in records))

    fake_os = SimpleNamespace(
        O_RDONLY=0, O_NONBLOCK=1, O_CLOEXEC=2, O_NOFOLLOW=4,
        open=Mock(return_value=31), close=Mock(),
        fstat=Mock(return_value=SimpleNamespace(st_mode=stat.S_IFCHR)),
        read=Mock(side_effect=lambda _fd, _size: events.popleft()),
    )
    fake_select = SimpleNamespace(
        select=lambda readers, _writers, _errors, _timeout: (readers if events else [], [], []),
    )
    with (
        patch.object(linux_inputs, "sys", SimpleNamespace(platform="linux")),
        patch.object(linux_inputs, "os", fake_os),
        patch.object(linux_inputs, "select", fake_select),
        patch.dict(sys.modules, {"fcntl": SimpleNamespace(ioctl=ioctl)}),
    ):
        yield fake_os, queue_events


# OpenAI-Codex_LinuxIdentityBA: Synthetic node and descriptor identities only.
@contextmanager
def synthetic_identified_joystick():
    identity = (11, 22, 33, 44)
    state = {"node": identity, "fd": identity, "mode": stat.S_IFCHR | 0o660}

    def info(identity, mode):
        return SimpleNamespace(st_mode=mode, st_dev=identity[0], st_ino=identity[1],
                               st_rdev=identity[2], st_ctime_ns=identity[3])

    with synthetic_native_joystick(bytes((0x00,))) as (fake_os, queue):
        def lstat(path):
            if path != "/dev/input/js2":
                raise AssertionError("Unexpected synthetic node")
            return info(state["node"], state["mode"])

        def fstat(fd):
            if fd != 31:
                raise AssertionError("Unexpected synthetic descriptor")
            return info(state["fd"], stat.S_IFCHR | 0o660)

        fake_os.lstat = Mock(side_effect=lstat)
        fake_os.fstat.side_effect = fstat
        yield fake_os, queue, state, list(identity)


class FakePointerStream:
    def __init__(self, events=(), *, subscribed_sources=None) -> None:
        self.events = deque(events)
        self.subscribed_sources = subscribed_sources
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
        if self.stream.subscribed_sources is None:
            self.stream.subscribed_sources = selected_sources
        return self.stream


class LinuxJoystickBackendTests(unittest.TestCase):
    def test_linux_identity_requires_four_positive_json_integers(self):
        valid = [11, 22, 33, 44]
        self.assertTrue(linux_inputs.valid_linux_identity(valid))
        self.assertTrue(linux_inputs.valid_linux_identity([1, 1, 1, 2**63 - 1]))
        for invalid in (None, tuple(valid), [], valid[:3], valid + [1], [True, 2, 3, 4],
                        [0, 2, 3, 4], [-1, 2, 3, 4], [2**63, 2, 3, 4], [1.0, 2, 3, 4]):
            with self.subTest(identity=invalid):
                self.assertFalse(linux_inputs.valid_linux_identity(invalid))
        api = Mock()
        backend = LinuxJoystickBackend(api=api)
        for expected in ({True: None}, {16: None}, {2: [True, 2, 3, 4]}, [(2, valid)]):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                backend.poll_identified(expected, enabled=True, focused=True)
        api.open_identified_slot.assert_not_called()

    def test_identified_read_rechecks_node_and_descriptor(self):
        with synthetic_identified_joystick() as (fake_os, queue, state, identity):
            backend = LinuxJoystickBackend()
            queue((32767, 0x82, 0))
            readings, status, observed = backend.poll_identified({2: None}, enabled=True, focused=True)
            self.assertTrue(readings[2].axis_available[0])
            self.assertEqual(status, {2: "connected"})
            self.assertEqual(observed, {2: identity})
            self.assertIsNot(observed[2], identity)
            self.assertEqual(backend.poll_identified({2: identity}, enabled=False, focused=True), ({}, {}, {}))
            fake_os.close.assert_called_once_with(31)
            state["node"] = state["fd"] = (11, 23, 33, 45)
            fake_os.open.reset_mock()
            readings, status, observed = backend.poll_identified({2: identity}, enabled=True, focused=True)
            self.assertEqual(readings, {2: None})
            self.assertEqual(status, {2: "unavailable (OSError)"})
            self.assertEqual(observed, {})
            fake_os.open.assert_not_called()
            # Only an explicit new expectation may bind the replacement.
            readings, status, observed = backend.poll_identified({2: None}, enabled=True, focused=True)
            self.assertIsInstance(readings[2], input_devices.JoystickReading)
            self.assertEqual(observed, {2: [11, 23, 33, 45]})
            backend.close()

    def test_identified_open_and_read_races_fail_closed(self):
        with synthetic_identified_joystick() as (fake_os, _queue, state, identity):
            state["fd"] = (11, 99, 33, 44)
            backend = LinuxJoystickBackend()
            readings, status, observed = backend.poll_identified({2: identity}, enabled=True, focused=True)
            self.assertEqual(readings, {2: None})
            self.assertEqual(status, {2: "unavailable (OSError)"})
            self.assertEqual(observed, {})
            fake_os.read.assert_not_called()
            fake_os.close.assert_called_once_with(31)
        with synthetic_identified_joystick() as (fake_os, queue, state, identity):
            queue((123, 0x82, 0))
            read = fake_os.read.side_effect

            def replace_during_read(fd, size):
                data = read(fd, size)
                state["node"] = (11, 99, 33, 45)
                return data

            fake_os.read.side_effect = replace_during_read
            backend = LinuxJoystickBackend()
            readings, status, observed = backend.poll_identified({2: identity}, enabled=True, focused=True)
            self.assertEqual(readings, {2: None})
            self.assertEqual(status, {2: "unavailable (OSError)"})
            self.assertEqual(observed, {})
            fake_os.close.assert_called_once_with(31)
        with synthetic_identified_joystick() as (fake_os, _queue, state, identity):
            state["mode"] = stat.S_IFLNK
            readings, status, observed = LinuxJoystickBackend().poll_identified(
                {2: identity}, enabled=True, focused=True,
            )
            self.assertEqual(readings, {2: None})
            self.assertEqual(observed, {})
            fake_os.open.assert_not_called()

    def test_identified_partial_event_and_missing_api_never_fall_back(self):
        with synthetic_identified_joystick() as (fake_os, queue, _state, identity):
            queue((123, 0x82, 0))
            read = fake_os.read.side_effect
            fake_os.read.side_effect = lambda fd, size: read(fd, size)[:1]
            readings, status, observed = LinuxJoystickBackend().poll_identified(
                {2: identity}, enabled=True, focused=True,
            )
            self.assertEqual(readings, {2: None})
            self.assertEqual(status, {2: "unavailable (OSError)"})
            self.assertEqual(observed, {})
            fake_os.close.assert_called_once_with(31)
        api = SimpleNamespace(open_slot=Mock())
        readings, status, observed = LinuxJoystickBackend(api=api).poll_identified(
            {2: None}, enabled=True, focused=True,
        )
        self.assertEqual(readings, {2: None})
        self.assertEqual(status, {2: "unavailable (TypeError)"})
        self.assertEqual(observed, {})
        api.open_slot.assert_not_called()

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
        axis_numbers, hat_axes = _map_linux_axis_codes(bytes((0xFF, 0x00, 0x10, 0x11)))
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


    def test_special_axes_use_free_slots_in_fixed_priority_and_ignore_duplicate_codes(self):
        ordered = (0x06, 0x07, 0x08, 0x09, 0x0A)
        for codes in (ordered, tuple(reversed(ordered))):
            with self.subTest(codes=codes):
                mapped, hats = _map_linux_axis_codes(codes)
                self.assertEqual({codes[number]: slot for number, slot in mapped.items()},
                                 {code: slot for slot, code in enumerate(ordered)})
                self.assertEqual(hats, {})
        for code in ordered:
            with self.subTest(single_axis=code):
                self.assertEqual(_map_linux_axis_codes((0xFF, code)), ({1: 0}, {}))
        mapped, hats = _map_linux_axis_codes((0x07, 0x00, 0x10, 0x11, 0x00, 0x07, 0xFF))
        self.assertEqual(mapped, {0: 1, 1: 0})
        self.assertEqual(hats, {0x10: 2, 0x11: 3})

    def test_native_rudder_and_x_keep_conflicting_sources_distinct_and_clear_on_focus_loss(self):
        axis = _JS_EVENT_AXIS
        initial_axis = axis | linux_inputs._JS_EVENT_INIT
        button = linux_inputs._JS_EVENT_BUTTON
        with synthetic_native_joystick(bytes((0x07, 0x00, 0x10, 0x11, 0xFF))) as (fake_os, queue):
            backend = LinuxJoystickBackend()
            session = input_devices.InputDeviceSession(joystick_backend=backend)
            session.configure(("Game controller", "Rudder pedals"), {
                source: input_devices.JoystickBinding(
                    source, slot=2, axis=axis_name, left_button=None, right_button=None,
                    use_pov=False,
                )
                for source, axis_name in (("Game controller", "X"), ("Rudder pedals", "Y"))
            })
            try:
                queue((-32768, initial_axis, 0), (32767, initial_axis, 1),
                      (-32768, initial_axis, 2), (32767, initial_axis, 4),
                      (1, button | linux_inputs._JS_EVENT_INIT, 0))
                self.assertEqual(session.poll(focused=True), 0.0)
                fake_os.open.assert_called_once_with("/dev/input/js2", 7)
                self.assertEqual(dict(session.last_control_values),
                                 {"Game controller": 1.0, "Rudder pedals": -1.0})
                self.assertTrue(session.last_joystick_conflict)
                initial = backend.poll((2,), enabled=True, focused=True)[0][2]
                self.assertEqual(initial.axis_available, (True, True, False, False, False, False))
                self.assertFalse(initial.pov_available)
                self.assertEqual(initial.buttons, 1)
                self.assertEqual(initial.observed_buttons, frozenset((0,)))

                queue((0, axis, 0), (0, axis, 1), (0, axis, 3), (0, button, 0))
                self.assertEqual(session.poll(focused=True), 0.0)
                self.assertEqual(dict(session.last_control_values),
                                 {"Game controller": 0.0, "Rudder pedals": 0.0})
                self.assertFalse(session.last_joystick_conflict)
                centered = backend.poll((2,), enabled=True, focused=True)[0][2]
                self.assertTrue(centered.pov_available)
                self.assertEqual(centered.pov, 27000)
                self.assertEqual(centered.buttons, 0)

                queue((32767, axis, 0))
                self.assertEqual(session.poll(focused=True), 1.0)
                self.assertEqual(dict(session.last_control_values),
                                 {"Game controller": 0.0, "Rudder pedals": 1.0})
                self.assertIsNone(session.poll(focused=False))
                self.assertFalse(session.active)
                self.assertEqual(session.last_control_values, ())
                self.assertEqual(session.last_control_sources, frozenset())
                self.assertFalse(session.last_joystick_conflict)
                fake_os.close.assert_called_once_with(31)
            finally:
                session.stop()

    def test_native_pedal_uses_default_x_with_unipolar_calibration(self):
        source = "Accelerator pedal"
        axis = _JS_EVENT_AXIS
        with synthetic_native_joystick(bytes((0xFF, 0x09))) as (_fake_os, queue):
            session = input_devices.InputDeviceSession(joystick_backend=LinuxJoystickBackend())
            session.configure((source,))
            try:
                session.poll(focused=True)
                self.assertEqual(session.last_control_values, ())
                self.assertEqual(session.unavailable_sources, frozenset((source,)))

                queue((-32768, axis | linux_inputs._JS_EVENT_INIT, 1))
                self.assertEqual(session.poll(focused=True), 0.0)
                self.assertEqual(session.last_control_values, ((source, 0.0),))
                self.assertEqual(session.unavailable_sources, frozenset())

                queue((0, axis, 1))
                expected = ((32767 / 65535) - 0.08) / (1 - 0.08)
                self.assertAlmostEqual(session.poll(focused=True), expected)
                queue((32767, axis, 1))
                self.assertEqual(session.poll(focused=True), 1.0)
                self.assertEqual(session.last_control_values, ((source, 1.0),))
            finally:
                session.stop()

    def test_six_axis_limit_preserves_generic_axes_and_drops_unmapped_events(self):
        axis = _JS_EVENT_AXIS
        codes = bytes((0x0A, 0x07, 0x05, 0x04, 0x03, 0x02, 0x01, 0x00, 0x00, 0x06))
        with synthetic_native_joystick(codes) as (_fake_os, queue):
            backend = LinuxJoystickBackend()
            try:
                queue((32767, axis, 0), (32767, axis, 1), (32767, axis, 8), (32767, axis, 9))
                readings, statuses = backend.poll((0,), enabled=True, focused=True)
                self.assertEqual(statuses, {0: "connected (six-axis limit; extra axes unavailable)"})
                self.assertEqual(readings[0].axis_available, (False,) * 6)
                self.assertEqual(readings[0].axes, (32767,) * 6)

                queue((-32768, axis, 7), (32767, axis, 8), (32767, axis, 2))
                readings, _statuses = backend.poll((0,), enabled=True, focused=True)
                self.assertEqual(readings[0].axis_available, (True, False, False, False, False, True))
                self.assertEqual(readings[0].axes, (0, 32767, 32767, 32767, 32767, 65535))
            finally:
                backend.close()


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
            self.assertEqual(bridge.waiting_pointer_sources, frozenset())
            with bridge._lock:
                self.assertEqual(bridge._active, {("touch", healthy_touch.pointer_id), ("pen", 8)})
            self.assertEqual(bridge.drain(), 0)
            self.assertEqual(len(received), 6)

            release = input_devices.PointerInput("touch", healthy_touch.pointer_id, 25, 36, False, phase="up")
            stream.events.append(release)
            self.assertTrue(self._wait_for_queue(bridge))
            self.assertEqual(bridge.drain(), 1)
            self.assertIs(received[-1], release)
            self.assertEqual(bridge.waiting_pointer_sources, frozenset())
        finally:
            self.assertTrue(bridge.uninstall())

    # OpenAI-Codex_SourceCode04
    def test_teach_reconnect_labels_only_a_new_contact_after_reopening_the_stream(self):
        from shadowplayer_worker.practice.visual_play import (
            _continuous_input_evidence, _control_contributor_sources, _teach_sample_label,
        )

        touch = input_devices.SOURCE_TOUCHSCREEN
        selected = frozenset((touch, input_devices.SOURCE_STYLUS))
        old_stream, new_stream = FakePointerStream(), FakePointerStream()
        api = FakePointerApi(stream=old_stream)
        session = input_devices.InputDeviceSession(joystick_backend=Mock())
        bridge = LinuxCanvasPointerBridge(session.receive_pointer, lambda: True,
                                          lambda: session.enabled_sources, api=api)
        session.pointer_bridge = bridge
        session.configure(selected)
        self.addCleanup(session.stop)

        def poll_label():
            control = session.poll(focused=True, canvas_handle=825, paddle_x=240.0, canvas_width=480.0)
            sources, active = _control_contributor_sources(session.last_control_values)
            directions, present = _continuous_input_evidence(session.last_control_values)
            aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)
            return _teach_sample_label(aligned, control, sources, active, directions, present, directions)

        def queue_touch(stream, contact_id, x):
            stream.events.append(input_devices.PointerInput(
                "touch", (7 << 32) | contact_id, x, 150.0, True, phase="down",
            ))
            self.assertTrue(self._wait_for_queue(bridge))

        self.assertIsNone(poll_label())
        queue_touch(old_stream, 1, 120.0)
        self.assertEqual(poll_label(), (-0.5, "manual_pointer"))

        # The later hover proves the reader processed the loss and rejected stale reentry.
        marker = input_devices.PointerInput("pen", 8, 240.0, 150.0, False)
        old_stream.events.extend((
            XI2DeviceLost("touch", 7),
            input_devices.PointerInput("touch", (7 << 32) | 2, 360.0, 150.0, True, phase="down"),
            marker,
        ))
        self.assertTrue(self._wait_for_bridge_state(bridge, lambda: marker in bridge._events))
        self.assertIsNone(poll_label())
        self.assertEqual(session.last_control_values, ())
        self.assertEqual(session.status["touchscreen"], input_devices.TOUCHSCREEN_RECONNECT_STATUS)

        session.stop()
        self.assertTrue(old_stream.closed.is_set())
        api.stream = new_stream
        self.assertIsNone(poll_label())
        self.assertNotEqual(session.status["touchscreen"], input_devices.TOUCHSCREEN_RECONNECT_STATUS)
        queue_touch(new_stream, 2, 360.0)
        self.assertEqual(poll_label(), (0.5, "manual_pointer"))
        self.assertEqual(api.open_calls, [(825, selected), (825, selected)])

    def test_partial_xi2_subscription_keeps_only_verified_teach_input_until_new_round(self):
        from shadowplayer_worker.practice.visual_play import (
            _continuous_input_evidence, _control_contributor_sources, _teach_sample_label,
        )

        touch = input_devices.SOURCE_TOUCHSCREEN
        pen = input_devices.SOURCE_STYLUS
        selected = frozenset((touch, pen))
        touch_id = (7 << 32) | 1
        pen_id = 8
        aligned = SimpleNamespace(action=0, ambiguous_short_press_interval_skipped=False)
        for kind, pointer_id, source, missing_kind, missing_id, missing, key, notice in (
            ("touch", touch_id, touch, "pen", pen_id, pen, "stylus", input_devices.PEN_RECONNECT_STATUS),
            ("pen", pen_id, pen, "touch", touch_id, touch, "touchscreen", input_devices.TOUCHSCREEN_RECONNECT_STATUS),
        ):
            with self.subTest(source=source):
                unbound = input_devices.PointerInput(missing_kind, missing_id, 360, 150, True, phase="down")
                down = input_devices.PointerInput(kind, pointer_id, 120, 150, True, phase="down")
                old_stream = FakePointerStream(subscribed_sources=frozenset((source,)))
                read_started = Event()
                down_processed = Event()
                read = old_stream.read
                previous_event = None

                def observe_read(timeout):
                    nonlocal previous_event
                    # Each read starts after the bridge has handled the previous event.
                    if previous_event is down:
                        down_processed.set()
                    read_started.set()
                    previous_event = read(timeout)
                    return previous_event

                old_stream.read = observe_read
                api = FakePointerApi(stream=old_stream)
                session = input_devices.InputDeviceSession(joystick_backend=Mock())
                bridge = LinuxCanvasPointerBridge(session.receive_pointer, lambda: True,
                                                  lambda: session.enabled_sources, api=api)
                session.pointer_bridge = bridge
                session.configure(selected)
                geometry = dict(focused=True, canvas_handle=825, paddle_x=240, canvas_width=480)

                def teach_label():
                    control = session.poll(**geometry)
                    sources, active = _control_contributor_sources(session.last_control_values)
                    directions, present = _continuous_input_evidence(session.last_control_values)
                    return _teach_sample_label(aligned, control, sources, active, directions, present, directions)

                try:
                    # Keep the initial poll from draining the synthetic inputs before the assertions.
                    deadline = time.monotonic() + 1
                    self.assertIsNone(teach_label())
                    self.assertTrue(read_started.wait(max(0.0, deadline - time.monotonic())))
                    self.assertEqual(bridge.unavailable_sources, frozenset((missing,)))
                    old_stream.events.extend((unbound, down))
                    self.assertTrue(down_processed.wait(max(0.0, deadline - time.monotonic())))
                    with bridge._lock:
                        self.assertEqual(bridge._events, [down])
                    for _poll in range(2):
                        self.assertEqual(teach_label(), (-0.5, "manual_pointer"))
                        self.assertEqual(session.last_control_values, ((source, -0.5),))
                        self.assertEqual(session.unavailable_sources, frozenset((missing,)))
                        self.assertEqual(session.status[key], notice)
                        self.assertFalse(session.selected_sources_are_unavailable)

                    old_stream.events.append(object())
                    self.assertTrue(self._wait_for_bridge_state(bridge, lambda: bridge._failed))
                    self.assertIsNone(teach_label())
                    self.assertEqual(session.unavailable_sources, selected)
                    self.assertTrue(session.selected_sources_are_unavailable)
                    self.assertEqual(session.pointers.active_count, 0)
                    self.assertEqual(session.consume_teach_pointer_release_values(), ())

                    session.poll(focused=False)
                    self.assertTrue(old_stream.closed.is_set())
                    self.assertEqual(bridge.unavailable_sources, frozenset())
                    new_stream = FakePointerStream(subscribed_sources=selected)
                    api.stream = new_stream
                    self.assertIsNone(teach_label())
                    new_stream.events.append(unbound)
                    self.assertTrue(self._wait_for_queue(bridge))
                    self.assertEqual(teach_label(), (0.5, "manual_pointer"))
                    self.assertEqual(session.last_control_values, ((missing, 0.5),))
                    self.assertEqual(session.unavailable_sources, frozenset())
                    self.assertNotEqual(session.status[key], notice)
                    self.assertEqual(api.open_calls, [(825, selected), (825, selected)])
                finally:
                    session.stop()

    def test_invalid_subscription_fails_closed_before_reading(self):
        touch = input_devices.SOURCE_TOUCHSCREEN
        selected = frozenset((touch, input_devices.SOURCE_STYLUS))
        event = input_devices.PointerInput("touch", (7 << 32) | 1, 120, 150, True, phase="down")
        for invalid in (frozenset(), {touch}, frozenset((touch, "unknown"))):
            with self.subTest(subscription=invalid):
                stream = FakePointerStream((event,), subscribed_sources=invalid)
                received = []
                bridge = LinuxCanvasPointerBridge(
                    received.append, lambda: True, lambda: selected, api=FakePointerApi(stream=stream),
                )
                try:
                    bridge.install(827, selected)
                    self.assertTrue(stream.closed.wait(1))
                    self.assertFalse(stream.first_read.is_set())
                    self.assertEqual(bridge.drain(), 0)
                    self.assertEqual(bridge.unavailable_sources, selected)
                    self.assertEqual(received, [])
                finally:
                    self.assertTrue(bridge.uninstall())

    def test_waiting_typed_sources_recover_only_on_a_live_contact_of_the_same_type(self):
        touch = input_devices.PointerInput("touch", (7 << 32) | 1, 20, 30, True, phase="down")
        pen = input_devices.PointerInput("pen", 8, 40, 50, True, phase="down")
        stream = FakePointerStream((touch, pen))
        selected = frozenset((input_devices.SOURCE_TOUCHSCREEN, input_devices.SOURCE_STYLUS))
        received = []
        bridge = LinuxCanvasPointerBridge(received.append, lambda: True, lambda: selected,
                                          api=FakePointerApi(stream=stream))
        try:
            bridge.install(825, selected)
            self.assertTrue(self._wait_for_bridge_state(bridge, lambda: len(bridge._events) == 2))
            self.assertEqual(bridge.drain(), 2)
            self.assertEqual(bridge.waiting_pointer_sources, frozenset())

            loss = (XI2DeviceLost("touch", 7), XI2DeviceLost("pen", 8))
            stream.events.extend(loss)
            self.assertTrue(self._wait_for_bridge_state(bridge, lambda: len(bridge._lost_devices) == 2))
            self.assertEqual(bridge.drain(), 0)
            self.assertEqual(tuple(item.phase for item in received[-1]), ("cancel", "cancel"))
            self.assertEqual(bridge.waiting_pointer_sources, selected)
            self.assertEqual(bridge.unavailable_sources, frozenset())

            stale_touch = input_devices.PointerInput("touch", touch.pointer_id, 21, 30, True)
            hover = input_devices.PointerInput("pen", 10, 41, 50, False)
            stream.events.extend((stale_touch, hover))
            self.assertTrue(self._wait_for_queue(bridge))
            self.assertEqual(bridge.drain(), 1)
            self.assertIs(received[-1], hover)
            self.assertEqual(bridge.waiting_pointer_sources, selected)

            replacement_touch = (9 << 32) | 2
            for contact, phase in ((True, "down"), (False, "up")):
                stream.events.append(input_devices.PointerInput(
                    "touch", replacement_touch, 20, 30, contact, phase=phase,
                ))
                self.assertTrue(self._wait_for_queue(bridge))
                self.assertEqual(bridge.drain(), 1)
                self.assertEqual(bridge.waiting_pointer_sources, frozenset((input_devices.SOURCE_STYLUS,)))

            stream.events.extend((
                input_devices.PointerInput("pen", 10, 41, 50, True, phase="down"),
                input_devices.PointerInput("pen", 10, 41, 50, False, phase="up"),
            ))
            self.assertTrue(self._wait_for_bridge_state(bridge, lambda: len(bridge._events) == 2))
            self.assertEqual(bridge.drain(), 2)
            self.assertEqual(bridge.waiting_pointer_sources, frozenset())

            stream.events.extend((*loss, hover))
            self.assertTrue(self._wait_for_queue(bridge))
            self.assertEqual(bridge.drain(), 1)
            self.assertEqual(bridge.waiting_pointer_sources, frozenset())
        finally:
            self.assertTrue(bridge.uninstall())

    def test_waiting_typed_sources_clear_on_revocation_stop_or_new_stream_and_hide_on_failure(self):
        selected = frozenset((input_devices.SOURCE_STYLUS,))
        for reason in ("focus", "selection", "stop", "new stream", "failure"):
            with self.subTest(reason=reason):
                stream = FakePointerStream((XI2DeviceLost("pen", 8),))
                api = FakePointerApi(stream=stream)
                focused = True
                enabled = selected
                bridge = LinuxCanvasPointerBridge(
                    lambda _event: None, lambda: focused, lambda: enabled, api=api,
                )
                try:
                    bridge.install(826, selected)
                    self.assertTrue(self._wait_for_bridge_state(
                        bridge, lambda: ("pen", 8) in bridge._lost_devices,
                    ))
                    self.assertEqual(bridge.drain(), 0)
                    self.assertEqual(bridge.waiting_pointer_sources, selected)

                    if reason == "focus":
                        focused = False
                        self.assertEqual(bridge.waiting_pointer_sources, frozenset())
                        self.assertEqual(bridge.drain(), 0)
                        focused = True
                    elif reason == "selection":
                        enabled = frozenset()
                        self.assertEqual(bridge.waiting_pointer_sources, frozenset())
                        self.assertEqual(bridge.drain(), 0)
                        enabled = selected
                    elif reason == "stop":
                        self.assertTrue(bridge.uninstall())
                    elif reason == "new stream":
                        reused_pen = input_devices.PointerInput("pen", 8, 40, 50, True, phase="down")
                        api.stream = FakePointerStream((reused_pen,))
                        bridge.install(826, selected)
                        self.assertTrue(self._wait_for_queue(bridge))
                        self.assertEqual(bridge.waiting_pointer_sources, frozenset())
                        self.assertEqual(bridge.drain(), 1)
                    else:
                        stream.events.append(object())
                        self.assertTrue(self._wait_for_bridge_state(bridge, lambda: bridge._failed))
                        self.assertEqual(bridge.unavailable_sources, selected)
                    self.assertEqual(bridge.waiting_pointer_sources, frozenset())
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
# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_SourceCode01
# Signature: OpenAI-Codex_SourceCode04
