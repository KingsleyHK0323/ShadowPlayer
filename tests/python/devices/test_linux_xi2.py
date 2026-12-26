"""Synthetic contract checks for canvas-scoped Linux XI2 input."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices.input_devices import SOURCE_STYLUS, SOURCE_TOUCHSCREEN
from shadowplayer_worker.devices.linux_xi2 import (
    LinuxXI2CanvasApi,
    NoSelectedXI2Device,
    _LinuxXI2CanvasStream,
    _decode_xi2_pointer_event,
    _device_source,
    _negotiate_xi2,
    _register_xi2_events,
    _selected_xi2_devices,
    _validated_canvas_window,
)


class FakeWindow:
    def __init__(self, window_id, *, parent=None, map_state=2, size=(480, 300),
                 wm_class=None, pid=None, override_redirect=False):
        self.id = window_id
        self.parent = parent
        self.map_state = map_state
        self.size = size
        self.wm_class = wm_class
        self.pid = pid
        self.override_redirect = override_redirect

    def get_attributes(self):
        return SimpleNamespace(map_state=self.map_state, override_redirect=self.override_redirect)

    def get_geometry(self):
        return SimpleNamespace(width=self.size[0], height=self.size[1])

    def query_tree(self):
        return SimpleNamespace(parent=self.parent)

    def get_wm_class(self):
        return self.wm_class

    def get_full_property(self, _atom, _property_type):
        if self.pid is None:
            return None
        return SimpleNamespace(property_type=6, format=32, value=(self.pid,))


class FakeDisplay:
    def __init__(self, windows, root):
        self.windows = {window.id: window for window in windows}
        self.root = root

    def screen(self):
        return SimpleNamespace(root=self.root)

    def create_resource_object(self, kind, window_id):
        if kind != "window" or window_id not in self.windows:
            raise ValueError("unexpected drawable")
        return self.windows[window_id]

    def intern_atom(self, name, only_if_exists=False):
        return 7 if name == "_NET_WM_PID" and only_if_exists else 0


XI = SimpleNamespace(
    extname="XInputExtension", MasterPointer=1, SlavePointer=3, FloatingSlave=5,
    ButtonPress=4, ButtonRelease=5, Motion=6, Leave=8, DeviceEventData=object(),
)


def device(device_id, name, use, attachment=0, enabled=True):
    return SimpleNamespace(deviceid=device_id, name=name, use=use,
                           attachment=attachment, enabled=enabled)


def envelope(event_type, *, source=7, device_id=2, detail=9, x=24.5, y=90.0,
             window=300, flags=0, mode=0, opcode=131, synthetic=False):
    data = SimpleNamespace(sourceid=source, deviceid=device_id, detail=detail,
                           event=SimpleNamespace(id=window), event_x=x, event_y=y,
                           flags=flags, mode=mode)
    return SimpleNamespace(type=35, extension=opcode, send_event=synthetic,
                           evtype=event_type, data=data)


class DeviceClassificationTests(unittest.TestCase):
    def test_only_unambiguous_selected_typed_device_names_are_accepted(self):
        selected = frozenset((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        self.assertEqual(_device_source("USB Touchscreen", selected), SOURCE_TOUCHSCREEN)
        self.assertEqual(_device_source(b"Wacom Pen", selected), SOURCE_STYLUS)
        for name in ("USB Mouse", "Touchpad", "Pen Touch Screen", b"\xff"):
            with self.subTest(name=name):
                self.assertIsNone(_device_source(name, selected))
        self.assertIsNone(_device_source("USB Touchscreen", frozenset((SOURCE_STYLUS,))))

    def test_enabled_devices_require_valid_unique_identity_and_master(self):
        selected = frozenset((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        master = device(2, "Virtual master", XI.MasterPointer)
        touch = device(7, "USB Touchscreen", XI.SlavePointer, 2)
        pen = device(8, "Wacom Pen", XI.FloatingSlave)
        self.assertEqual(_selected_xi2_devices([master, touch, pen], selected, XI), {
            7: (SOURCE_TOUCHSCREEN, frozenset((7, 2))),
            8: (SOURCE_STYLUS, frozenset((8,))),
        })
        self.assertEqual(_selected_xi2_devices([touch], selected, XI), {})
        self.assertEqual(_selected_xi2_devices(
            [device(2, "master", XI.MasterPointer, enabled=False), touch], selected, XI,
        ), {})
        self.assertEqual(_selected_xi2_devices(
            [device(8, "Wacom Pen", XI.FloatingSlave, enabled=False)], selected, XI,
        ), {})
        with self.assertRaises(OSError):
            _selected_xi2_devices([master, master], selected, XI)
        with self.assertRaises(OSError):
            _selected_xi2_devices([device(0, "USB Touchscreen", XI.SlavePointer)], selected, XI)
        with self.assertRaises(OSError):
            _selected_xi2_devices([device(7, "USB Touchscreen", XI.SlavePointer, 2,
                                          enabled=None)], selected, XI)

    def test_version_and_event_registration_use_xlib_033_interfaces(self):
        display = Mock()
        display.has_extension.return_value = True
        display.display.get_extension_major.return_value = 131
        xinput = SimpleNamespace(**vars(XI))
        xinput.XIQueryVersion = Mock(return_value=SimpleNamespace(major_version=2, minor_version=2))
        opcode, version = _negotiate_xi2(display, xinput, require_touch=True)
        self.assertEqual((opcode, version), (131, (2, 2)))
        xinput.XIQueryVersion.assert_called_once_with(
            display=display.display, opcode=131, major_version=2, minor_version=2,
        )
        with patch("shadowplayer_worker.devices.linux_xi2._leave_event_data", return_value="leave"):
            _register_xi2_events(display, xinput, opcode)
        self.assertEqual(display.ge_add_event_data.call_args_list, [
            call(131, 4, XI.DeviceEventData), call(131, 5, XI.DeviceEventData),
            call(131, 6, XI.DeviceEventData), call(131, 18, XI.DeviceEventData),
            call(131, 19, XI.DeviceEventData), call(131, 20, XI.DeviceEventData),
            call(131, 8, "leave"),
        ])
        xinput.XIQueryVersion.return_value.minor_version = 1
        with self.assertRaises(OSError):
            _negotiate_xi2(display, xinput, require_touch=True)
        self.assertEqual(_negotiate_xi2(display, xinput, require_touch=False), (131, (2, 1)))
        display.has_extension.return_value = False
        with self.assertRaises(OSError):
            _negotiate_xi2(display, xinput, require_touch=True)

    def test_touch_and_stylus_events_are_typed_and_canvas_bounded(self):
        bindings = {7: (SOURCE_TOUCHSCREEN, frozenset((7, 2))),
                    8: (SOURCE_STYLUS, frozenset((8, 2)))}
        stylus, touches = set(), set()

        def decode(event):
            return _decode_xi2_pointer_event(
                event, bindings, stylus, touches, 480, 300, XI, opcode=131, canvas_xid=300,
            )

        down = decode(envelope(18))
        self.assertEqual((down.source, down.x, down.y, down.phase, down.contact),
                         ("touch", 24.5, 90.0, "down", True))
        self.assertIsNone(decode(envelope(18)))
        update = decode(envelope(19, x=40.0))
        self.assertEqual((update.pointer_id, update.phase), (down.pointer_id, "update"))
        end = decode(envelope(20))
        self.assertEqual((end.pointer_id, end.phase, end.contact), (down.pointer_id, "up", False))
        self.assertIsNone(decode(envelope(19)))
        decode(envelope(18))
        cancelled = decode(envelope(19, flags=1 << 16))
        self.assertEqual((cancelled.phase, cancelled.contact), ("cancel", False))
        self.assertFalse(touches)

        pen_down = decode(envelope(4, source=8, detail=1))
        pen_move = decode(envelope(6, source=8, detail=0))
        pen_up = decode(envelope(5, source=8, detail=1))
        self.assertEqual((pen_down.source, pen_down.phase, pen_down.contact), ("pen", "down", True))
        self.assertEqual((pen_move.phase, pen_up.phase, pen_up.contact), ("update", "up", False))
        decode(envelope(4, source=8, detail=1))
        leave = decode(envelope(8, source=8, detail=0))
        self.assertEqual((leave.phase, leave.contact), ("leave", False))
        self.assertFalse(stylus)

        for invalid in (envelope(18, x=480), envelope(18, y=-1),
                        envelope(18, source=9), envelope(18, device_id=99),
                        envelope(18, window=301), envelope(18, opcode=132),
                        envelope(18, synthetic=True), envelope(4, source=7),
                        envelope(18, source=8), envelope(4, source=8, detail=1, flags=1 << 16)):
            with self.subTest(invalid=invalid):
                self.assertIsNone(decode(invalid))
        bindings[7] = ("touch", frozenset((7, 2)))
        self.assertIsNone(decode(envelope(18)))
        bindings[7] = (SOURCE_TOUCHSCREEN, frozenset((7, 2)))
        decode(envelope(18))
        with self.assertRaises(OSError):
            decode(envelope(19, x=480))


class RegisteredCanvasTests(unittest.TestCase):
    def _display(self, *, pid=None, class_name="ShadowPlayer", root_map=2,
                 canvas_map=2, size=(480, 300), depth=0, override=False):
        root = FakeWindow(1)
        client = FakeWindow(100, parent=root, map_state=root_map,
                            wm_class=("shadowplayer", class_name),
                            pid=os.getpid() if pid is None else pid)
        tk_root = FakeWindow(101, parent=client)
        windows = [root, client, tk_root]
        parent = tk_root
        for i in range(depth):
            parent = FakeWindow(400 + i, parent=parent)
            windows.append(parent)
        canvas = FakeWindow(300, parent=parent, map_state=canvas_map, size=size,
                            override_redirect=override)
        windows.append(canvas)
        return FakeDisplay(windows, root)

    def _verify(self, display, root_id=101):
        return _validated_canvas_window(display, SimpleNamespace(IsViewable=2),
                                        SimpleNamespace(CARDINAL=6), root_id, 300, (480, 300))

    def test_accepts_registered_visible_canvas_including_deep_tk_hierarchy(self):
        for class_name in ("Shadowplayer", "ShadowPlayer"):
            for depth in (0, 15):
                with self.subTest(class_name=class_name, depth=depth):
                    self.assertEqual(self._verify(self._display(class_name=class_name, depth=depth)).id, 300)

    def test_accepts_the_registered_window_as_the_explicit_root(self):
        self.assertEqual(self._verify(self._display(), root_id=100).id, 300)

    def test_rejects_foreign_pid_class_nonviewable_and_resized_canvas(self):
        for options in ({"pid": os.getpid() + 1}, {"class_name": "SHADOWPLAYER"},
                        {"class_name": "shadowplayer"}, {"class_name": " Shadowplayer"},
                        {"class_name": "Shadowplayer "}, {"root_map": 0},
                        {"canvas_map": 0}, {"size": (479, 300)}, {"override": True}):
            with self.subTest(options=options), self.assertRaises(OSError):
                self._verify(self._display(**options))
        with self.assertRaises(OSError):
            self._verify(self._display(), root_id=999)
        cyclic = self._display()
        cyclic.windows[101].parent = cyclic.windows[300]
        with self.assertRaises(OSError):
            self._verify(cyclic)

    def test_public_api_constructor_is_lazy_and_requires_explicit_root(self):
        with self.assertRaises(ValueError):
            LinuxXI2CanvasApi(expected_root_xid=True)
        api = LinuxXI2CanvasApi(expected_root_xid=100)
        self.assertEqual(api._expected_root_xid, 100)

    def test_stream_uses_canvas_only_masks_and_does_not_hide_protocol_failure(self):
        xinput = SimpleNamespace(**vars(XI), AllDevices=0)
        display = Mock()
        canvas = Mock()
        modules = {
            "Xlib": SimpleNamespace(X=object(), Xatom=object(),
                                    display=SimpleNamespace(Display=lambda: display)),
            "Xlib.ext": SimpleNamespace(xinput=xinput),
        }
        master = device(2, "Virtual master", XI.MasterPointer)
        touch = device(7, "USB Touchscreen", XI.SlavePointer, 2)
        pen = device(8, "Wacom Pen", XI.SlavePointer, 2)
        selected = frozenset((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        module = "shadowplayer_worker.devices.linux_xi2"
        with (patch.dict(sys.modules, modules),
              patch(module + "._negotiate_xi2", return_value=(131, (2, 2))),
              patch(module + "._register_xi2_events"),
              patch(module + "._validated_canvas_window", return_value=canvas)):
            display.xinput_query_device.return_value = SimpleNamespace(devices=[master, touch, pen])
            stream = _LinuxXI2CanvasStream(101, 300, selected)
            stream.close()
            canvas.xinput_select_events.assert_called_once_with([
                (7, (1 << 18) | (1 << 19) | (1 << 20)),
                (8, (1 << 4) | (1 << 5) | (1 << 6) | (1 << 8)),
            ])
            display.xinput_query_device.assert_called_once_with(xinput.AllDevices)
            display.xinput_query_device.return_value = SimpleNamespace(devices=[master])
            with self.assertRaises(NoSelectedXI2Device):
                _LinuxXI2CanvasStream(101, 300, selected)
            display.xinput_query_device.return_value = SimpleNamespace(devices=[])
            with self.assertRaises(OSError) as failure:
                _LinuxXI2CanvasStream(101, 300, selected)
            self.assertNotIsInstance(failure.exception, NoSelectedXI2Device)
            display.xinput_query_device.return_value = SimpleNamespace(devices=[master])
            display.sync.side_effect = lambda: display.set_error_handler.call_args.args[0](None, None)
            with self.assertRaises(OSError) as failure:
                _LinuxXI2CanvasStream(101, 300, selected)
            self.assertNotIsInstance(failure.exception, NoSelectedXI2Device)

    def test_read_rechecks_only_the_bound_device_and_its_master(self):
        stream = _LinuxXI2CanvasStream.__new__(_LinuxXI2CanvasStream)
        stream._display = Mock()
        stream._display.pending_events.return_value = 1
        stream._display.next_event.return_value = envelope(18)
        touch = device(7, "USB Touchscreen", XI.SlavePointer, 2)
        master = device(2, "Virtual master", XI.MasterPointer)
        stream._display.xinput_query_device.side_effect = [
            SimpleNamespace(devices=[touch]), SimpleNamespace(devices=[master]),
        ]
        stream._expected_root_xid, stream._canvas_xid = 101, 300
        stream._size, stream._X, stream._Xatom = (480, 300), None, None
        stream._xinput, stream._opcode = XI, 131
        stream._selected_sources = frozenset((SOURCE_TOUCHSCREEN,))
        stream._bindings = {7: (SOURCE_TOUCHSCREEN, frozenset((7, 2)))}
        stream._active_stylus, stream._active_touches, stream._errors = set(), set(), []
        with patch("shadowplayer_worker.devices.linux_xi2._validated_canvas_window"):
            self.assertEqual(stream.read(0.01).phase, "down")
        self.assertEqual(stream._display.xinput_query_device.call_args_list, [call(7), call(2)])
        stream._display.xinput_query_device.side_effect = [
            SimpleNamespace(devices=[device(7, "USB Mouse", XI.SlavePointer, 2)]),
            SimpleNamespace(devices=[master]),
        ]
        with patch("shadowplayer_worker.devices.linux_xi2._validated_canvas_window"):
            with self.assertRaises(OSError):
                stream.read(0.01)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_DualFix03_SC01
# Signature: OpenAI-Codex_DualFix05_SC04XI2
