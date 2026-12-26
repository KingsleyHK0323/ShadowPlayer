"""Synthetic contract checks for canvas-scoped Linux XI2 input."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.devices.input_devices import SOURCE_STYLUS, SOURCE_TOUCHSCREEN
from shadowplayer_worker.devices.linux_xi2 import (
    LinuxXI2CanvasApi,
    _decode_xi2_pointer_event,
    _device_source,
    _validated_canvas_window,
)


class FakeWindow:
    def __init__(self, window_id, *, parent=None, map_state=2, size=(480, 300),
                 wm_class=None, pid=None):
        self.id = window_id
        self.parent = parent
        self.map_state = map_state
        self.size = size
        self.wm_class = wm_class
        self.pid = pid

    def get_attributes(self):
        return SimpleNamespace(map_state=self.map_state)

    def get_geometry(self):
        return SimpleNamespace(width=self.size[0], height=self.size[1])

    def query_tree(self):
        parent = self.parent if self.parent is not None else self
        return SimpleNamespace(parent=parent)

    def get_wm_class(self):
        return self.wm_class

    def get_full_property(self, _atom, _property_type):
        if self.pid is None:
            return None
        return SimpleNamespace(property_type=6, format=32, value=(self.pid,))


class FakeDisplay:
    def __init__(self, root, canvas):
        self.windows = {root.id: root, canvas.id: canvas}
        parent = canvas.parent
        if parent is not None:
            self.windows[parent.id] = parent

    def create_resource_object(self, kind, window_id):
        if kind != "window" or window_id not in self.windows:
            raise ValueError("unexpected drawable")
        return self.windows[window_id]

    def intern_atom(self, name, only_if_exists=False):
        return 7 if name == "_NET_WM_PID" and only_if_exists else 0


class DeviceClassificationTests(unittest.TestCase):
    def test_only_unambiguous_selected_typed_device_names_are_accepted(self):
        selected = frozenset((SOURCE_TOUCHSCREEN, SOURCE_STYLUS))
        self.assertEqual(_device_source("USB Touchscreen", selected), SOURCE_TOUCHSCREEN)
        self.assertEqual(_device_source(b"Wacom Pen", selected), SOURCE_STYLUS)
        for name in ("USB Mouse", "Touchpad", "Pen Touch Screen", b"\xff"):
            with self.subTest(name=name):
                self.assertIsNone(_device_source(name, selected))

    def test_touch_and_stylus_events_are_typed_and_canvas_bounded(self):
        xi = SimpleNamespace(
            XI_TouchBegin=18, XI_TouchUpdate=19, XI_TouchEnd=20,
            XI_ButtonPress=4, XI_ButtonRelease=5, XI_Motion=6, XI_Leave=8,
        )
        touch = SimpleNamespace(
            sourceid=7, detail=9, evtype=xi.XI_TouchBegin,
            event=SimpleNamespace(id=300), event_x=24.5, event_y=90.0,
        )
        active_stylus = set()
        event = _decode_xi2_pointer_event(
            touch, {7: SOURCE_TOUCHSCREEN}, active_stylus, 480, 300, xi,
        )
        self.assertEqual((event.source, event.x, event.y, event.phase),
                         ("touch", 24.5, 90.0, "down"))
        self.assertTrue(event.contact)
        self.assertIsNone(_decode_xi2_pointer_event(
            SimpleNamespace(**{**touch.__dict__, "event_x": 480.0}),
            {7: SOURCE_TOUCHSCREEN}, active_stylus, 480, 300, xi,
        ))

        pen_down = SimpleNamespace(
            sourceid=8, detail=1, evtype=xi.XI_ButtonPress,
            event=SimpleNamespace(id=300), event_x=12.0, event_y=14.0,
        )
        pen_up = SimpleNamespace(
            sourceid=8, detail=1, evtype=xi.XI_ButtonRelease,
            event=SimpleNamespace(id=300), event_x=13.0, event_y=15.0,
        )
        down = _decode_xi2_pointer_event(
            pen_down, {8: SOURCE_STYLUS}, active_stylus, 480, 300, xi,
        )
        up = _decode_xi2_pointer_event(
            pen_up, {8: SOURCE_STYLUS}, active_stylus, 480, 300, xi,
        )
        self.assertEqual((down.source, down.phase, down.contact), ("pen", "down", True))
        self.assertEqual((up.source, up.phase, up.contact), ("pen", "up", False))
        self.assertEqual(active_stylus, set())
        self.assertIsNone(_decode_xi2_pointer_event(
            touch, {7: "touch"}, active_stylus, 480, 300, xi,
        ))
        self.assertIsNone(_decode_xi2_pointer_event(
            pen_down, {8: SOURCE_TOUCHSCREEN}, active_stylus, 480, 300, xi,
        ))


class RegisteredCanvasTests(unittest.TestCase):
    def test_canvas_requires_exact_tk_class_not_instance_name(self):
        for class_name in ("Shadowplayer", "ShadowPlayer"):
            with self.subTest(class_name=class_name):
                canvas = _validated_canvas_window(
                    self._display(wm_class=("shadowplayer", class_name)),
                    SimpleNamespace(IsViewable=2), SimpleNamespace(CARDINAL=6),
                    100, 300, (480, 300),
                )
                self.assertEqual(canvas.id, 300)
        for class_name in ("shadowplayer", "SHADOWPLAYER", " Shadowplayer", "Shadowplayer "):
            with self.subTest(class_name=class_name), self.assertRaises(OSError):
                _validated_canvas_window(
                    self._display(wm_class=("Shadowplayer", class_name)),
                    SimpleNamespace(IsViewable=2), SimpleNamespace(CARDINAL=6),
                    100, 300, (480, 300),
                )

    def _display(self, *, pid=None, wm_class=("shadowplayer", "ShadowPlayer"),
                 root_map=2, canvas_map=2, size=(480, 300), parent_id=100):
        root = FakeWindow(100, map_state=root_map, wm_class=wm_class,
                          pid=os.getpid() if pid is None else pid)
        canvas = FakeWindow(300, parent=root if parent_id == 100 else FakeWindow(parent_id),
                            map_state=canvas_map, size=size)
        return FakeDisplay(root, canvas)

    def test_accepts_only_registered_visible_canvas_under_expected_root(self):
        display = self._display()
        canvas = _validated_canvas_window(
            display, SimpleNamespace(IsViewable=2), SimpleNamespace(CARDINAL=6),
            100, 300, (480, 300),
        )
        self.assertEqual(canvas.id, 300)

    def test_resolves_registered_wm_client_above_tk_root_xid(self):
        client = FakeWindow(100, map_state=2, wm_class=("shadowplayer", "ShadowPlayer"),
                            pid=os.getpid())
        tk_root = FakeWindow(101, parent=client, map_state=2, size=(480, 300))
        canvas = FakeWindow(300, parent=tk_root, map_state=2, size=(480, 300))
        display = FakeDisplay(client, canvas)
        display.windows[101] = tk_root
        verified = _validated_canvas_window(
            display, SimpleNamespace(IsViewable=2), SimpleNamespace(CARDINAL=6),
            101, 300, (480, 300),
        )
        self.assertEqual(verified.id, 300)

    def test_rejects_foreign_pid_class_nonviewable_and_resized_canvas(self):
        cases = (
            {"pid": os.getpid() + 1},
            {"wm_class": ("other", "OtherApp")},
            {"root_map": 0},
            {"canvas_map": 0},
            {"size": (479, 300)},
            {"parent_id": 101},
        )
        for options in cases:
            with self.subTest(options=options), self.assertRaises(OSError):
                _validated_canvas_window(
                    self._display(**options), SimpleNamespace(IsViewable=2),
                    SimpleNamespace(CARDINAL=6), 100, 300, (480, 300),
                )

    def test_public_api_constructor_is_lazy_and_requires_explicit_root(self):
        with self.assertRaises(ValueError):
            LinuxXI2CanvasApi(expected_root_xid=True)
        api = LinuxXI2CanvasApi(expected_root_xid=100)
        self.assertEqual(api._expected_root_xid, 100)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_LinuxInputs
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04

# Signature: OpenAI-Codex_DualFix03_SC01
