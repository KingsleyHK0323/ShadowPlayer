"""Synthetic tests for the Linux practice window backend.

These tests use fake Tk and X11 objects and never create a desktop window.

OpenAI-Codex_LinuxPractice
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SOURCE_ROOT = Path(__file__).resolve().parents[3] / "src" / "python"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from shadowplayer_worker.practice.practice_target_linux import (  # noqa: E402
    ShadowPlayerPracticeLinuxV1,
)

ROOT_XID = 0x1
INNER_XID = 0x100502
WRAPPER_XID = 0x100503
REPLACEMENT_WRAPPER_XID = 0x100504
WM_FRAME_XID = 0x200501
RESOURCE_ID_MASK = 0x000FFFFF
WINDOW_SIZE = (480, 300)


class FakeXWindow:
    def __init__(self, events, *, xid, parent, root=ROOT_XID, children=(),
                 wm_name=None, wm_class=None, existing_pid=None, viewable=False,
                 size=WINDOW_SIZE):
        self.events = events
        self.xid = xid
        self.properties = []
        self.parent = parent
        self.root = root
        self.children = tuple(children)
        self.wm_name = wm_name
        self.wm_class = wm_class
        self.pid_property = existing_pid
        self.viewable = viewable
        self.width, self.height = size

    def query_tree(self):
        self.events.append(("query_tree", self.root, self.parent))
        return SimpleNamespace(root=self.root, parent=self.parent, children=self.children)

    def get_attributes(self):
        self.events.append(("get_attributes", self.xid, self.viewable))
        return SimpleNamespace(
            map_state="IsViewable" if self.viewable else "IsUnmapped",
            override_redirect=False,
        )

    def get_geometry(self):
        return SimpleNamespace(width=self.width, height=self.height)

    def get_wm_name(self):
        self.events.append(("get_wm_name", self.wm_name))
        return self.wm_name

    def get_wm_class(self):
        self.events.append(("get_wm_class", self.wm_class))
        return self.wm_class

    def get_full_property(self, property_atom, property_type):
        self.events.append(("get_full_property", property_atom, property_type))
        if property_atom != "_NET_WM_PID" or property_type != "CARDINAL":
            raise AssertionError("unexpected X11 property query")
        return self.pid_property

    def change_property(self, property_atom, type_atom, format_bits, data, mode):
        self.events.append(("property", property_atom))
        self.properties.append((property_atom, type_atom, format_bits, list(data), mode))
        if property_atom == "_NET_WM_PID":
            self.pid_property = SimpleNamespace(
                property_type=type_atom, format=format_bits, value=tuple(data),
            )


class FakeDisplay:
    def __init__(self, events, *, layout="single", window_options=None,
                 viewable_on_deiconify=True):
        self.events = events
        self.layout = layout
        self.closed = False
        self.sync_calls = 0
        self.resource_ids = []
        self.info = SimpleNamespace(resource_id_mask=RESOURCE_ID_MASK)
        self.display = SimpleNamespace(info=self.info)
        self.windows = {}
        if layout == "single":
            self.inner = FakeXWindow(
                events, xid=INNER_XID, parent=WM_FRAME_XID,
            )
            self.wrapper = None
            self.tk_client = self.inner
            self.windows[INNER_XID] = self.inner
            self.windows[WM_FRAME_XID] = FakeXWindow(
                events, xid=WM_FRAME_XID, parent=ROOT_XID,
                children=(INNER_XID,), viewable=True,
            )
        elif layout == "wrapper":
            self.inner = FakeXWindow(
                events, xid=INNER_XID, parent=WRAPPER_XID,
            )
            self.wrapper = FakeXWindow(
                events, xid=WRAPPER_XID, parent=WM_FRAME_XID,
                children=(INNER_XID,),
            )
            self.tk_client = self.wrapper
            self.windows[INNER_XID] = self.inner
            self.windows[WRAPPER_XID] = self.wrapper
            self.windows[WM_FRAME_XID] = FakeXWindow(
                events, xid=WM_FRAME_XID, parent=ROOT_XID,
                children=(WRAPPER_XID,), viewable=True,
            )
        else:
            raise AssertionError("unexpected fake Tk layout")
        self.window = self.tk_client
        for name, value in (window_options or {}).items():
            if name == "existing_pid":
                self.tk_client.pid_property = value
            elif name == "size":
                self.tk_client.width, self.tk_client.height = value
            else:
                setattr(self.tk_client, name, value)
        self.viewable_on_deiconify = viewable_on_deiconify

    def map_tk_windows(self):
        if self.viewable_on_deiconify:
            self.inner.viewable = True
            if self.wrapper is not None:
                self.wrapper.viewable = True

    def intern_atom(self, name):
        return name

    def create_resource_object(self, kind, xid):
        if kind != "window" or xid not in self.windows:
            raise AssertionError("unexpected X11 resource")
        self.resource_ids.append(xid)
        return self.windows[xid]

    def sync(self):
        self.sync_calls += 1
        self.events.append(("sync",))

    def close(self):
        self.closed = True

    def replace_wrapper(self):
        if self.wrapper is None:
            raise AssertionError("wrapper layout required")
        self.wrapper.children = ()
        self.inner.parent = REPLACEMENT_WRAPPER_XID
        self.wrapper = FakeXWindow(
            self.events, xid=REPLACEMENT_WRAPPER_XID, parent=WM_FRAME_XID,
            children=(INNER_XID,), wm_name="ShadowPlayer Practice",
            wm_class=("shadowplayerpractice", "ShadowPlayerPracticeV1"),
            existing_pid=SimpleNamespace(
                property_type="CARDINAL", format=32, value=(os.getpid(),),
            ),
            viewable=True,
        )
        self.windows[REPLACEMENT_WRAPPER_XID] = self.wrapper
        self.tk_client = self.wrapper
        self.window = self.wrapper


class FakeRoot:
    def __init__(self, events, display):
        self.events = events
        self.display = display
        self.protocol_callbacks = {}
        self.label = None
        self.destroyed = False
        self.visible = False
        self.width = 480
        self.height = 300

    def withdraw(self):
        self.events.append(("withdraw",))

    def title(self, value):
        self.events.append(("title", value))
        self.display.tk_client.wm_name = value

    def geometry(self, value):
        self.events.append(("geometry", value))

    def resizable(self, width, height):
        self.events.append(("resizable", width, height))

    def focusmodel(self, value):
        self.events.append(("focusmodel", value))

    def protocol(self, name, callback):
        self.protocol_callbacks[name] = callback

    def update_idletasks(self):
        self.events.append(("update_idletasks",))

    def update(self):
        self.events.append(("update",))

    def winfo_id(self):
        return INNER_XID

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height

    def deiconify(self):
        self.visible = True
        self.display.map_tk_windows()
        self.events.append(("deiconify",))

    def destroy(self):
        self.destroyed = True
        self.visible = False
        self.events.append(("destroy",))


class FakeTk:
    def __init__(self, events, display):
        self.events = events
        self.display = display
        self.roots = []

    def Tk(self, *, className):
        self.events.append(("Tk", className))
        self.display.tk_client.wm_class = ("shadowplayerpractice", "Shadowplayerpracticev1")
        root = FakeRoot(self.events, self.display)
        self.roots.append(root)
        return root

    def Label(self, root, **kwargs):
        label = FakeLabel(root, kwargs, self.events)
        root.label = label
        return label


class FakeLabel:
    def __init__(self, root, options, events):
        self.root = root
        self.options = options
        self.events = events
        self.photo = options["image"]

    def pack(self, **kwargs):
        self.events.append(("pack", kwargs))

    def configure(self, **kwargs):
        self.events.append(("configure", kwargs))
        self.photo = kwargs["image"]


def make_backend(*, platform="linux", layout="single", window_options=None,
                 viewable_on_deiconify=True, monotonic=None, sleeper=None):
    events = []
    display = FakeDisplay(
        events, layout=layout, window_options=window_options,
        viewable_on_deiconify=viewable_on_deiconify,
    )
    tk = FakeTk(events, display)
    photos = []

    def photo_factory(image, *, master):
        value = SimpleNamespace(size=image.size, mode=image.mode, master=master)
        photos.append(value)
        return value

    kwargs = {}
    if monotonic is not None:
        kwargs["monotonic"] = monotonic
    if sleeper is not None:
        kwargs["sleeper"] = sleeper
    with patch("shadowplayer_worker.practice.practice_target_linux.sys.platform", platform):
        backend = ShadowPlayerPracticeLinuxV1(
            window_title="ShadowPlayer Practice",
            window_class_name="ShadowPlayerPracticeV1",
            tk_module=tk,
            photo_factory=photo_factory,
            display_factory=lambda: display,
            x_module=SimpleNamespace(PropModeReplace=0, IsViewable="IsViewable"),
            xatom_module=SimpleNamespace(CARDINAL="CARDINAL"),
            **kwargs,
        )
    return backend, tk, display, photos, events


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux backend contract")
class PracticeTargetLinuxTests(unittest.TestCase):
    def test_open_and_update_keep_fixed_geometry_and_non_input_identity(self):
        from PIL import Image

        backend, tk, display, photos, events = make_backend()
        first = Image.new("RGB", (480, 300), (1, 2, 3))
        second = Image.new("RGB", (480, 300), (4, 5, 6))
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        self.assertEqual(backend.open(first), INNER_XID)
        root = tk.roots[0]
        self.assertIn(("Tk", "ShadowPlayerPracticeV1"), events)
        self.assertIn(("title", "ShadowPlayer Practice"), events)
        self.assertIn(("geometry", "480x300"), events)
        self.assertIn(("resizable", False, False), events)
        self.assertNotIn(("overrideredirect", True), events)
        self.assertIn(("focusmodel", "passive"), events)
        self.assertEqual(display.resource_ids, [INNER_XID] * 4)
        self.assertIn(("get_wm_class", ("shadowplayerpractice", "Shadowplayerpracticev1")), events)
        self.assertIn(("get_wm_name", "ShadowPlayer Practice"), events)
        self.assertEqual(root.label.options["takefocus"], False)
        properties = {item[0]: item for item in display.window.properties}
        self.assertEqual(properties["_NET_WM_PID"][3], [os.getpid()])
        self.assertEqual(properties["_NET_WM_USER_TIME"][3], [0])
        self.assertEqual(properties["WM_HINTS"][3], [1, 0, 0, 0, 0, 0, 0, 0, 0])
        self.assertLess(events.index(("deiconify",)), events.index(("sync",)))
        self.assertEqual(display.sync_calls, 1)
        backend.update(second)
        self.assertEqual(len(photos), 2)
        self.assertIs(root.label.photo, photos[1])
        self.assertTrue(backend.pump_messages())
        backend.close()
        backend.close()
        self.assertTrue(root.destroyed)
        self.assertTrue(display.closed)

    def test_rejects_unverified_client_class_title_tree_or_existing_pid(self):
        cases = (
            ("wrong class", {
                "wm_class": ("shadowplayerpractice", "OtherClass"),
                "wm_name": "ShadowPlayer Practice", "viewable": True,
            }),
            ("wrong title", {
                "wm_class": ("shadowplayerpractice", "ShadowPlayerPracticeV1"),
                "wm_name": "Other window", "viewable": True,
            }),
            ("window is its parent", {"parent": INNER_XID, "viewable": True}),
            ("window is the root", {"root": INNER_XID, "viewable": True}),
            ("foreign process identity", {
                "wm_class": ("shadowplayerpractice", "ShadowPlayerPracticeV1"),
                "wm_name": "ShadowPlayer Practice", "viewable": True,
                "existing_pid": SimpleNamespace(
                    property_type="CARDINAL", format=32, value=(os.getpid() + 1,),
                ),
            }),
        )
        for label, options in cases:
            with self.subTest(label=label):
                backend, _tk, display, _photos, _events = make_backend(
                    window_options=options,
                )
                if label == "foreign process identity":
                    with self.assertRaises(OSError):
                        backend._mapped_client_binding(INNER_XID)
                else:
                    self.assertIsNone(backend._mapped_client_binding(INNER_XID))
                self.assertEqual(display.window.properties, [])
                backend.close()

    def test_real_backend_waits_for_open_then_closes_after_handshake(self):
        import io
        import json
        from shadowplayer_worker.practice import practice_target as target

        backend, tk, display, _photos, events = make_backend()
        request = {"v": 1, "session": "0" * 32, "seq": 0, "op": "open",
                   "group": "dry", "index": 0}
        incoming = io.BytesIO((json.dumps(request) + "\n").encode("ascii"))
        outgoing = io.BytesIO()
        self.assertTrue(backend.pump_messages())
        self.assertEqual(target.run_target_process(incoming, outgoing, window_api=backend), 0)
        reply = json.loads(outgoing.getvalue().decode("ascii"))
        self.assertEqual((reply["status"], reply["hwnd"], reply["seq"]), ("idle", INNER_XID, 0))
        self.assertTrue(tk.roots[0].destroyed)
        self.assertTrue(display.closed)
        self.assertFalse(backend.pump_messages())
        self.assertIn(("deiconify",), events)

    def test_open_failure_reports_only_a_fixed_stage_and_closes_resources(self):
        from PIL import Image

        backend, tk, display, _photos, _events = make_backend()
        image = Image.new("RGB", WINDOW_SIZE)
        self.addCleanup(image.close)
        with patch.object(tk, "Tk", side_effect=OSError("private detail")):
            with self.assertRaises(OSError) as raised:
                backend.open(image)
        self.assertEqual(backend.open_error_code(raised.exception), "window_tk_error")
        self.assertEqual(backend.open_error_code(OSError("private detail")), "window_error")
        backend.close()
        self.assertTrue(display.closed)

        backend, _tk, display, _photos, _events = make_backend()
        with patch.object(backend, "_wait_for_mapped_client", side_effect=OSError("private detail")):
            with self.assertRaises(OSError) as raised:
                backend.open(image)
        self.assertEqual(backend.open_error_code(raised.exception), "window_map_error")
        self.assertTrue(display.closed)

        import io
        import json
        from shadowplayer_worker.practice import practice_target as target

        backend, tk, display, _photos, _events = make_backend()
        incoming = io.BytesIO((json.dumps({"v": 1, "session": "0" * 32, "seq": 0,
                                          "op": "open", "group": "dry", "index": 0}) + "\n").encode("ascii"))
        outgoing = io.BytesIO()
        with patch.object(tk, "Tk", side_effect=OSError("private detail")):
            self.assertEqual(target.run_target_process(incoming, outgoing, window_api=backend), 1)
        reply = json.loads(outgoing.getvalue().decode("ascii"))
        self.assertEqual((reply["status"], reply["error"]), ("stopped", "window_tk_error"))
        self.assertTrue(display.closed)

    def test_lost_root_after_open_cannot_wait_or_reopen(self):
        from PIL import Image

        backend, tk, _display, _photos, _events = make_backend()
        image = Image.new("RGB", WINDOW_SIZE)
        self.addCleanup(image.close)
        self.assertEqual(backend.open(image), INNER_XID)
        backend._root = None
        self.assertFalse(backend.pump_messages())
        with self.assertRaises(OSError):
            backend.open(image)
        tk.roots[0].destroy()
        backend.close()

    def test_tk_class_spelling_is_exact(self):
        for class_name, accepted in (
            ("Shadowplayerpracticev1", True),
            ("ShadowPlayerPracticeV1", True),
            ("shadowplayerpracticev1", False),
            ("Shadowplayerpracticev2", False),
        ):
            with self.subTest(class_name=class_name):
                backend, _tk, display, _photos, _events = make_backend(window_options={
                    "wm_class": ("shadowplayerpractice", class_name),
                    "wm_name": "ShadowPlayer Practice", "viewable": True,
                })
                self.assertEqual(backend._has_window_identity(display.window), accepted)
                backend.close()

    def test_matching_existing_pid_is_accepted(self):
        from PIL import Image

        backend, _tk, display, _photos, _events = make_backend(
            window_options={
                "existing_pid": SimpleNamespace(
                    property_type="CARDINAL", format=32, value=(os.getpid(),),
                ),
            },
        )
        image = Image.new("RGB", (480, 300))
        self.addCleanup(image.close)
        self.assertEqual(backend.open(image), INNER_XID)
        backend.close()
        self.assertTrue(display.closed)

    def test_parent_wrapper_is_selected_and_pid_is_set_only_on_wrapper(self):
        from PIL import Image

        backend, tk, display, _photos, _events = make_backend(layout="wrapper")
        image = Image.new("RGB", WINDOW_SIZE)
        self.addCleanup(image.close)
        self.assertEqual(backend.open(image), WRAPPER_XID)
        self.assertEqual(tk.roots[0].winfo_id(), INNER_XID)
        self.assertEqual(backend._xid, WRAPPER_XID)
        self.assertFalse(any(item[0] == "_NET_WM_PID" for item in display.inner.properties))
        self.assertEqual(
            [item[3] for item in display.wrapper.properties if item[0] == "_NET_WM_PID"],
            [[os.getpid()]],
        )
        backend.close()

    def test_parent_with_other_xid_prefix_is_not_accepted_as_tk_wrapper(self):
        backend, _tk, display, _photos, _events = make_backend(layout="wrapper")
        foreign_id = 0x200503
        display.windows.pop(WRAPPER_XID)
        display.wrapper.xid = foreign_id
        display.wrapper.wm_name = "ShadowPlayer Practice"
        display.wrapper.wm_class = ("shadowplayerpractice", "ShadowPlayerPracticeV1")
        display.wrapper.viewable = True
        display.wrapper.pid_property = SimpleNamespace(
            property_type="CARDINAL", format=32, value=(os.getpid(),),
        )
        display.windows[foreign_id] = display.wrapper
        display.inner.parent = foreign_id
        display.inner.viewable = True
        self.assertIsNone(backend._mapped_client_binding(INNER_XID))
        self.assertEqual(display.window.properties, [])
        backend.close()

    def test_unmapped_or_wrong_size_window_fails_within_bounded_wait(self):
        from PIL import Image

        for label, options in (("unmapped", {}), ("wrong size", {"size": (479, 300)})):
            with self.subTest(label=label):
                clock = [0.0]

                def monotonic():
                    value = clock[0]
                    clock[0] += 0.5
                    return value

                backend, tk, display, _photos, _events = make_backend(
                    window_options=options,
                    viewable_on_deiconify=label != "unmapped",
                    monotonic=monotonic,
                    sleeper=lambda _seconds: None,
                )
                image = Image.new("RGB", WINDOW_SIZE)
                self.addCleanup(image.close)
                with self.assertRaises(OSError):
                    backend.open(image)
                self.assertEqual(tk.roots[0].winfo_id(), INNER_XID)
                self.assertFalse(any(item[0] == "_NET_WM_PID" for item in display.window.properties))
                backend.close()

    def test_replaced_parent_wrapper_invalidates_update_before_render(self):
        from PIL import Image

        backend, _tk, display, photos, _events = make_backend(layout="wrapper")
        first = Image.new("RGB", WINDOW_SIZE, (1, 2, 3))
        second = Image.new("RGB", WINDOW_SIZE, (4, 5, 6))
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        self.assertEqual(backend.open(first), WRAPPER_XID)
        self.assertEqual(len(photos), 1)
        display.replace_wrapper()
        with self.assertRaises(OSError):
            backend.update(second)
        self.assertEqual(len(photos), 1)
        backend.close()

    def test_update_rejects_unviewable_or_resized_client_before_render(self):
        from PIL import Image

        for label in ("unviewable", "resized"):
            with self.subTest(label=label):
                backend, _tk, display, photos, _events = make_backend(layout="wrapper")
                first = Image.new("RGB", WINDOW_SIZE, (1, 2, 3))
                second = Image.new("RGB", WINDOW_SIZE, (4, 5, 6))
                self.addCleanup(first.close)
                self.addCleanup(second.close)
                self.assertEqual(backend.open(first), WRAPPER_XID)
                if label == "unviewable":
                    display.wrapper.viewable = False
                else:
                    display.wrapper.width = WINDOW_SIZE[0] - 1
                with self.assertRaises(OSError):
                    backend.update(second)
                self.assertEqual(len(photos), 1)
                backend.close()

    def test_user_close_invalidates_pump_and_closes_only_owned_window(self):
        from PIL import Image

        backend, tk, display, _photos, _events = make_backend()
        image = Image.new("RGB", (480, 300))
        self.addCleanup(image.close)
        backend.open(image)
        root = tk.roots[0]
        root.protocol_callbacks["WM_DELETE_WINDOW"]()
        self.assertFalse(backend.pump_messages())
        self.assertTrue(root.destroyed)
        backend.close()
        self.assertTrue(display.closed)

    def test_invalid_frame_is_rejected_before_creating_a_window(self):
        from PIL import Image

        backend, tk, display, _photos, _events = make_backend()
        image = Image.new("RGB", (479, 300))
        self.addCleanup(image.close)
        with self.assertRaises(OSError):
            backend.open(image)
        self.assertEqual(tk.roots, [])
        backend.close()
        self.assertTrue(display.closed)

    def test_pipe_reader_is_nonblocking_bounded_and_reports_eof(self):
        backend, _tk, display, _photos, _events = make_backend()
        read_fd, write_fd = os.pipe()
        read_stream = os.fdopen(read_fd, "rb", buffering=0)
        try:
            self.assertEqual(backend.read_available(read_stream, 4), b"")
            os.write(write_fd, b"json")
            self.assertEqual(backend.read_available(read_stream, 4), b"json")
            os.close(write_fd)
            write_fd = None
            self.assertIsNone(backend.read_available(read_stream, 4))
            with self.assertRaises(OSError):
                backend.read_available(read_stream, 0)
        finally:
            read_stream.close()
            if write_fd is not None:
                os.close(write_fd)
            backend.close()
        self.assertTrue(display.closed)

    def test_platform_gate_rejects_non_linux_without_constructing_backend(self):
        events = []
        display_calls = []
        with patch("shadowplayer_worker.practice.practice_target_linux.sys.platform", "win32"):
            with self.assertRaises(OSError):
                ShadowPlayerPracticeLinuxV1(
                    window_title="ShadowPlayer Practice",
                    window_class_name="ShadowPlayerPracticeV1",
                    tk_module=FakeTk(events, FakeDisplay(events)),
                    photo_factory=lambda *_args, **_kwargs: object(),
                    display_factory=lambda: display_calls.append(True),
                    x_module=SimpleNamespace(PropModeReplace=0),
                    xatom_module=SimpleNamespace(CARDINAL="CARDINAL"),
                )
        self.assertEqual(display_calls, [])


# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
