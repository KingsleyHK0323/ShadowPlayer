"""Fail-closed Linux window adapter tests. OpenAI-Codex_LinuxCapture."""

import os
from pathlib import Path
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.devices import linux_windows
from shadowplayer_worker.devices.linux_windows import LinuxWindows
from shadowplayer_worker.devices.window_action import Direction
from shadowplayer_worker.devices.window_geometry import (
    MonitorGeometry, make_display_geometry, make_window_geometry,
)
from shadowplayer_worker.devices.linux_x11 import (
    MAX_TREE_NODES, LinuxX11Client, LinuxX11Unavailable,
)
from shadowplayer_worker.app.scope_preview import Target


# OpenAI-Codex_SourceCode05
_WAYLAND_ENVIRONMENTS = (
    {"DISPLAY": ":99", "WAYLAND_DISPLAY": "synthetic-wayland"},
    {"DISPLAY": ":99", "XDG_SESSION_TYPE": " \tWaYlAnD \t"},
    {"DISPLAY": ":99", "WAYLAND_SOCKET": "0"},
)


def _geometry():
    topology = (MonitorGeometry(1, (0, 0, 800, 600), True),)
    display = make_display_geometry((800, 600), 96, topology)
    window = make_window_geometry(
        (120, 80), (10, 20), (130, 100), 96, 1,
        (0, 0, 800, 600), topology,
    )
    return display, window


class FakeImage:
    def __init__(self, size):
        self.size = size
        self.closed = 0

    def close(self):
        self.closed += 1


class FakeClient:
    def __init__(self):
        _display, geometry = _geometry()
        self.details = {
            "handle": 21,
            "pid": 9001,
            "thread": 21,
            "title": "Synthetic target",
            "kind": "SyntheticWindow",
            "size": (120, 80),
            "geometry": geometry,
        }
        self.before_render = None
        self.image = FakeImage((120, 80))
        self.foreground = 21
        self.calls = []
        self.canvas_result = FakeImage((480, 300))
        self.primary = _display

    def window_ids(self):
        self.calls.append("window_ids")
        return (21,)

    def window_details(self, handle, *, allow_current=False):
        self.calls.append(("window_details", handle, allow_current))
        return self.details if handle == self.details["handle"] else None

    def capture_window(self, handle, size):
        self.calls.append(("capture_window", handle, size))
        return self.image

    def capture_canvas(self, handle, size):
        self.calls.append(("capture_canvas", handle, size))
        return self.canvas_result

    def foreground_window_id(self):
        self.calls.append("foreground_window_id")
        return self.foreground

    def set_input_focus(self, handle):
        self.calls.append(("set_input_focus", handle))
        self.foreground = handle
        return True

    def send_key_event(self, handle, direction, pressed):
        self.calls.append(("send_key_event", handle, direction, pressed))
        return True

    def register_application_window(self, handle):
        self.calls.append(("register_application_window", handle))
        return handle == 44

    def primary_geometry(self):
        return self.primary

    def primary_root_origin(self):
        return (0, 0)

    def primary_size(self):
        return (800, 600)

    def display_geometry(self, _handle):
        return self.primary

    def scope_uncovered(self, handle, source_rect, masks=()):
        self.calls.append(("scope_uncovered", handle, source_rect, masks))
        return True

    def close(self):
        self.calls.append("close")


class FakeTkTopLevel:
    def __init__(self, xid=44, *, top_level=True, exists=1):
        self.xid = xid
        self.exists = exists
        self.top_level = self if top_level else object()

    def winfo_exists(self):
        return self.exists

    def winfo_toplevel(self):
        return self.top_level

    def winfo_id(self):
        return self.xid


class LinuxX11ConstructorTests(unittest.TestCase):
    def _modules(self, connection):
        xlib = ModuleType("Xlib")
        xlib.__path__ = []
        xlib.X = SimpleNamespace()
        xlib.Xatom = SimpleNamespace()
        xlib.display = SimpleNamespace(Display=Mock(return_value=connection))
        extension = ModuleType("Xlib.ext")
        extension.composite = SimpleNamespace()
        extension.randr = SimpleNamespace()
        return xlib, {"Xlib": xlib, "Xlib.ext": extension}

    def test_constructor_reports_only_fixed_codes_and_closes_connections(self):
        for failure in ("dependency", "display", "resources", "extension",
                        "query", "geometry"):
            with self.subTest(failure=failure):
                connection = Mock()
                connection.screen.return_value = SimpleNamespace(root=SimpleNamespace(id=1))
                connection.has_extension.return_value = True
                xlib, modules = self._modules(connection)
                if failure == "dependency":
                    modules["Xlib"] = None
                elif failure == "display":
                    xlib.display.Display.side_effect = OSError("private detail")
                elif failure == "resources":
                    connection.screen.side_effect = OSError("private detail")
                elif failure == "extension":
                    connection.has_extension.return_value = False
                elif failure == "query":
                    geometry_error = LinuxX11Unavailable("query")
                else:
                    geometry_error = OSError("private detail")
                if failure not in ("query", "geometry", "unavailable"):
                    geometry_error = OSError("unused")
                with patch.object(sys, "platform", "linux"), patch.dict(sys.modules, modules), \
                        patch.object(LinuxX11Client, "_geometry_snapshot", side_effect=geometry_error):
                    with self.assertRaises(LinuxX11Unavailable) as caught:
                        LinuxX11Client("synthetic")
                self.assertEqual(caught.exception.code, failure)
                self.assertNotIn("private detail", str(caught.exception))
                if failure not in ("dependency", "display"):
                    connection.close.assert_called_once_with()

    def test_resource_and_query_failures_are_distinct(self):
        client = object.__new__(LinuxX11Client)
        client._closed = False
        client._randr = SimpleNamespace(Connected=0)
        with patch.object(client, "_root_request", side_effect=OSError("private detail")):
            with self.assertRaises(LinuxX11Unavailable) as caught:
                client._geometry_snapshot()
        self.assertEqual(caught.exception.code, "resources")

        def root_request(method):
            if method == "xrandr_get_screen_resources_current":
                return SimpleNamespace(config_timestamp=7, outputs=[1])
            raise OSError("private detail")

        with patch.object(client, "_root_request", side_effect=root_request):
            with self.assertRaises(LinuxX11Unavailable) as caught:
                client._geometry_snapshot()
        self.assertEqual(caught.exception.code, "query")

    def test_randr_methods_use_the_registered_receiver(self):
        client = object.__new__(LinuxX11Client)
        client._root = SimpleNamespace(xrandr_get_output_primary=Mock(return_value="root"))
        client._display = SimpleNamespace(xrandr_get_output_info=Mock(return_value="display"))
        self.assertEqual(client._root_request("xrandr_get_output_primary"), "root")
        self.assertEqual(client._display_request("xrandr_get_output_info", 1, 7), "display")
        client._display.xrandr_get_output_info.assert_called_once_with(1, 7)
        with self.assertRaises(OSError):
            client._root_request("xrandr_get_output_info", 1, 7)

    def test_facade_retains_only_a_fixed_failure_code_without_reconnecting(self):
        factory = Mock(side_effect=LinuxX11Unavailable("query"))
        api = LinuxWindows(_client_factory=factory)
        self.assertEqual(api.targets(), [])
        self.assertEqual(api.targets(), [])
        self.assertEqual(api.connection_failure(), "query")
        factory.assert_called_once_with()
        self.assertEqual(LinuxX11Unavailable("private detail").code, "unavailable")

class LinuxWindowsFacadeTests(unittest.TestCase):
    def setUp(self):
        self.clients = []

        def factory():
            client = FakeClient()
            self.clients.append(client)
            return client

        self.api = LinuxWindows(_client_factory=factory)

    def test_connection_is_lazy_and_missing_display_fails_closed(self):
        attempts = []

        def unavailable():
            attempts.append("connect")
            raise OSError("synthetic display failure")

        api = LinuxWindows(_client_factory=unavailable)
        self.assertEqual(attempts, [])
        self.assertEqual(api.targets(), [])
        self.assertIsNone(api.identify(21))
        self.assertEqual(attempts, ["connect"])

    def test_tk_registration_accepts_only_a_live_direct_toplevel(self):
        self.assertTrue(self.api.register_application_window(FakeTkTopLevel()))
        self.assertEqual(
            self.clients[0].calls,
            [("register_application_window", 44)],
        )
        self.assertFalse(self.api.register_application_window(
            FakeTkTopLevel(top_level=False),
        ))
        self.assertFalse(self.api.register_application_window(
            FakeTkTopLevel(exists=0),
        ))
        self.assertEqual(len(self.clients[0].calls), 1)

    def test_target_identity_is_rechecked_before_render_and_direction_input(self):
        target = self.api.identify(21)
        self.assertIsInstance(target, Target)
        self.assertTrue(self.api.request_foreground(target))
        self.assertTrue(self.api.send_direction_event(target, Direction.LEFT, True))
        self.assertEqual(
            self.clients[0].calls[-1],
            ("send_key_event", 21, "left", True),
        )
        self.assertFalse(self.api.send_direction_event(target, Direction.RIGHT, 1))
        self.assertFalse(self.api.send_direction_event(target, "left", False))
        self.clients[0].foreground = 22
        self.assertFalse(self.api.send_direction_event(target, Direction.RIGHT, False))
        self.assertEqual(
            [call for call in self.clients[0].calls if isinstance(call, tuple)
             and call[0] == "send_key_event"],
            [("send_key_event", 21, "left", True)],
        )

        image = self.api.render(21, (120, 80))
        self.assertIs(image, self.clients[0].image)

        stale = self.api.identify(21)
        changed_geometry = make_window_geometry(
            (120, 80), (11, 20), (131, 100), 96, 1,
            (0, 0, 800, 600), (MonitorGeometry(1, (0, 0, 800, 600), True),),
        )
        self.clients[0].details = dict(self.clients[0].details, geometry=changed_geometry)
        self.assertFalse(self.api.request_foreground(stale))

    def test_foreground_can_identify_own_app_without_selecting_or_dispatching_to_it(self):
        client = self.api._get_client()
        own = dict(client.details, handle=44, pid=os.getpid(), thread=44, title="ShadowPlayer")
        original_details = client.window_details
        client.foreground = 44

        def details(handle, *, allow_current=False):
            if handle == 44:
                return own if allow_current else None
            return original_details(handle, allow_current=allow_current)

        with patch.object(client, "window_details", side_effect=details):
            foreground = self.api.foreground_target()
            self.assertIsNotNone(foreground)
            self.assertEqual(foreground.pid, os.getpid())
            self.assertIsNone(self.api.identify(44))
            self.assertFalse(self.api.send_direction_event(foreground, Direction.LEFT, True))
        self.assertFalse(any(isinstance(call, tuple) and call[0] == "send_key_event"
                             for call in client.calls))

    def test_render_releases_pixels_on_failed_postcheck(self):
        client = self.api._get_client()
        for result in (None, dict(client.details, pid=9002), OSError("synthetic postcheck")):
            with self.subTest(result=type(result).__name__):
                client.image = FakeImage((120, 80))
                with patch.object(client, "window_details", side_effect=[client.details, result]):
                    with self.assertRaisesRegex(OSError, "could not be captured"):
                        self.api.render(21, (120, 80))
                self.assertEqual(client.image.closed, 1)

    def test_capture_canvas_requires_exact_xid_and_size_and_uses_shared_client(self):
        image = self.api.capture_canvas(88, (480, 300))
        self.assertIs(image, self.clients[0].canvas_result)
        self.assertEqual(self.clients[0].calls[-1], ("capture_canvas", 88, (480, 300)))
        self.assertIsNone(self.api.capture_canvas(88, (480, 301)))
        self.assertIsNone(self.api.capture_canvas(True, (480, 300)))
        self.assertEqual(
            len([call for call in self.clients[0].calls
                 if isinstance(call, tuple) and call[0] == "capture_canvas"]),
            1,
        )

    def test_wayland_disables_x11_primary_capture_and_unverifiable_uncover(self):
        for environment in _WAYLAND_ENVIRONMENTS:
            with (self.subTest(environment=environment), patch.object(linux_windows.sys, "platform", "linux"),
                  patch.dict(os.environ, environment, clear=True)):
                self.assertFalse(self.api.region_available())
                self.assertFalse(self.api.scope_uncovered(
                    SimpleNamespace(handle=21), (0, 0, 20, 20), (),
                ))
                with self.assertRaises(PermissionError):
                    self.api.capture_region((0, 0, 20, 20))
                self.assertEqual(self.clients, [])

    def test_native_x11_allows_the_existing_region_and_visibility_checks(self):
        rectangle = (0, 0, 20, 20)
        masks = ((0, 0, 4, 4),)
        environments = (
            {"DISPLAY": ":99"},
            {"DISPLAY": ":99", "XDG_SESSION_TYPE": " X11 ", "WAYLAND_DISPLAY": "", "WAYLAND_SOCKET": " "},
        )
        for environment in environments:
            with (self.subTest(environment=environment), patch.object(linux_windows.sys, "platform", "linux"),
                  patch.dict(os.environ, environment, clear=True)):
                self.assertTrue(self.api.region_available())
                target = self.api.identify(21)
                self.assertIsNotNone(target)
                self.assertTrue(self.api.scope_uncovered(target, rectangle, masks))
                client = self.clients[0]
                self.assertIn(("scope_uncovered", 21, rectangle, masks), client.calls)
                image = FakeImage((20, 20))
                with patch.object(client, "capture_region", return_value=image, create=True) as capture:
                    self.assertIs(self.api.capture_region(rectangle), image)
                capture.assert_called_once_with(rectangle)
                self.assertEqual(image.closed, 0)

    def test_close_prevents_reconnection_or_later_capture(self):
        self.assertEqual(self.api.targets()[0].handle, 21)
        self.api.close()
        self.assertEqual(self.api.targets(), [])
        self.assertIsNone(self.api.capture_canvas(88, (480, 300)))
        self.assertEqual(self.clients[0].calls[-1], "close")
        self.assertEqual(len(self.clients), 1)


class FakeProperty:
    def __init__(self, value, property_type, format=32):
        self.value = value
        self.property_type = property_type
        self.format = format


class FakeXWindow:
    def __init__(self, owner, xid, parent, *, size=(800, 600), title="", wm_class=(),
                 pid=None, mapped=True, override=False, position=(0, 0)):
        self.owner = owner
        self.id = xid
        self.parent_id = parent
        self.title = title
        self.wm_class = wm_class
        self.properties = {}
        self.width, self.height = size
        self.x, self.y = position
        self.mapped = mapped
        self.override = override
        self.image_data = b"synthetic pixels"
        self.image_calls = 0
        self.on_get_image = None
        if pid is not None:
            self.properties[owner.atoms["_NET_WM_PID"]] = FakeProperty(
                [pid], owner.xatom.CARDINAL,
            )
        if title:
            self.properties[owner.atoms["_NET_WM_NAME"]] = FakeProperty(
                title.encode("utf-8"), owner.atoms["UTF8_STRING"], 8,
            )

    def query_tree(self):
        parent = self.owner.windows.get(self.parent_id)
        children = tuple(
            window for window in self.owner.windows.values()
            if window.parent_id == self.id
        )
        return SimpleNamespace(parent=parent, children=children)

    def get_attributes(self):
        return SimpleNamespace(
            map_state=self.owner.x.IsViewable if self.mapped else 0,
            override_redirect=self.override,
            visual=1,
        )

    def get_geometry(self):
        return SimpleNamespace(
            x=self.x, y=self.y, width=self.width, height=self.height, depth=24,
        )

    def get_wm_class(self):
        return self.wm_class

    def get_wm_name(self):
        return self.title

    def get_full_property(self, atom, _requested_type):
        return self.properties.get(atom)

    def change_property(self, atom, property_type, format, value, *_args):
        self.properties[atom] = FakeProperty(list(value), property_type, format)

    def get_image(self, *_args):
        self.image_calls += 1
        if self.on_get_image is not None:
            self.on_get_image()
        return SimpleNamespace(data=self.image_data)


class FakeXDisplay:
    def __init__(self):
        self.x = SimpleNamespace(IsViewable=2, AnyPropertyType=0, ZPixmap=2)
        self.xatom = SimpleNamespace(CARDINAL=6, WINDOW=33, ATOM=4)
        self.composite_enabled = False
        self.atoms = {
            "_NET_WM_PID": 1,
            "_NET_WM_NAME": 2,
            "UTF8_STRING": 3,
            "_NET_CLIENT_LIST_STACKING": 4,
            "_NET_WM_WINDOW_TYPE": 5,
            "_NET_WM_WINDOW_TYPE_DESKTOP": 6,
            "_NET_WM_WINDOW_TYPE_DOCK": 7,
            "_NET_WM_WINDOW_TYPE_NORMAL": 8,
        }
        self.windows = {}
        self.sync_count = 0

    def intern_atom(self, name, only_if_exists=False):
        if name in self.atoms:
            return self.atoms[name]
        return None if only_if_exists else 99

    def create_resource_object(self, _kind, xid):
        if xid not in self.windows:
            raise OSError("synthetic missing XID")
        return self.windows[xid]

    def sync(self):
        self.sync_count += 1

    def has_extension(self, name):
        return name != "Composite" or self.composite_enabled


class FakePixmap:
    def __init__(self, size):
        self.width, self.height = size
        self.freed = 0
        self.image_data = b"synthetic backing pixels"

    def get_geometry(self):
        return SimpleNamespace(width=self.width, height=self.height)

    def get_image(self, *_args):
        return SimpleNamespace(data=self.image_data)

    def free(self):
        self.freed += 1


# OpenAI-Codex_SourceCode01
class FakeCompositeNaming:
    extname = "Composite"
    opcode = 142

    class NameWindowPixmap:
        _serial = 65_535

    def __init__(self, x11, display, window, size, *, bound=True):
        x11._composite = self
        display.composite_enabled = True
        display.x.BadMatch = 8
        display.x.BadWindow = 3
        owner = SimpleNamespace(
            get_extension_major=Mock(return_value=self.opcode),
            free_resource_id=Mock(),
        )
        window.display = display.display = owner
        self.pixmap = FakePixmap(size)
        self.pixmap.id = 900
        self.pixmap.display = owner
        self.pixmap.owner = 1
        self.pixmap.get_geometry = Mock(side_effect=self._geometry_after_sync)
        self.pixmap.free = Mock(side_effect=self._free)
        self.window = window
        self.error = None
        self.request = self.NameWindowPixmap()
        self.handled = []
        self.on_error = None
        self.name_window_pixmap = Mock(side_effect=self._name)
        display.sync = self.sync = Mock(side_effect=self._sync)
        if bound:
            window.composite_name_window_pixmap = self._bound_name

    def _bound_name(self, *, onerror):
        return self.name_window_pixmap(self.window, onerror=onerror)

    def _name(self, window, *, onerror):
        if window is not self.window:
            raise AssertionError("Composite named a different window")
        self.on_error = onerror
        return self.pixmap

    def _sync(self):
        if self.error is not None:
            self.handled.append(self.on_error(self.error, self.request))

    def _geometry_after_sync(self):
        self.sync.assert_called_once_with()
        return FakePixmap.get_geometry(self.pixmap)

    def _free(self):
        FakePixmap.free(self.pixmap)
        self.pixmap.display.free_resource_id(self.pixmap.id)

    def reject(self, code, **overrides):
        fields = {
            "code": code, "sequence_number": self.request._serial,
            "major_opcode": self.opcode, "minor_opcode": 6, "resource_id": self.window,
        }
        fields.update(overrides)
        self.error = SimpleNamespace(**fields)


def _x11_client(*, include_ewmh=True, wm_frame_matches=False, existing_pid=None,
                notice_title="ShadowPlayer Snapshot v1.1.1 — Terms, privacy and data use"):
    display = FakeXDisplay()
    root = FakeXWindow(display, 1, 0)
    frame = FakeXWindow(
        display, 9, 1,
        title=notice_title if wm_frame_matches else "",
        wm_class=("wm", "ShadowPlayer") if wm_frame_matches else (),
    )
    client = FakeXWindow(
        display, 10, 9, size=(700, 500),
        title=notice_title,
        wm_class=("shadowplayer", "ShadowPlayer"), pid=existing_pid,
    )
    tk_inner = FakeXWindow(display, 11, 10, size=(700, 500))
    canvas = FakeXWindow(display, 12, 11, size=(480, 300))
    other = FakeXWindow(display, 13, 9, size=(480, 300), position=(750, 550))
    display.windows.update({1: root, 9: frame, 10: client, 11: tk_inner, 12: canvas, 13: other})
    if include_ewmh:
        root.properties[display.atoms["_NET_CLIENT_LIST_STACKING"]] = FakeProperty(
            [10], display.xatom.WINDOW,
        )
    x11 = object.__new__(LinuxX11Client)
    x11._display = display
    x11._X = display.x
    x11._Xatom = display.xatom
    x11._root = root
    x11._root_id = 1
    x11._closed = False
    x11._registered_application_windows = set()
    return x11, display, client, canvas, other


class LinuxX11IdentityTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"DISPLAY": ":99"}, clear=True))

    def test_native_focus_uses_verified_window_and_rechecks_after_sync(self):
        # OpenAI-Codex_SourceCode03: exercise LinuxX11Client against the python-xlib 0.33 call shape.
        cases = (
            ("focused", True, ("request", "sync", "foreground")),
            ("wrong foreground", False, ("request", "sync", "foreground")),
            ("unmapped target", False, ()),
            ("same process", False, ()),
            ("request failed", False, ("request",)),
            ("sync failed", False, ("request", "sync")),
            ("protocol error", False, ("request", "sync", "error handled")),
        )
        for case, expected, expected_events in cases:
            with self.subTest(case=case):
                target_pid = os.getpid() if case == "same process" else os.getpid() + 1
                x11, display, target, _canvas, other = _x11_client(existing_pid=target_pid)
                target.mapped = case != "unmapped target"
                other.change_property(display.atoms["_NET_WM_PID"], display.xatom.CARDINAL, 32, [target_pid])
                display.x.RevertToParent = 2
                display.x.CurrentTime = 0
                geometry, _ = _geometry()
                events = []
                requests = []
                error_handlers = []

                def set_input_focus(focus, revert_to, time, onerror=None):
                    events.append("request")
                    requests.append((focus, revert_to, time))
                    error_handlers.append(onerror)
                    if case == "request failed":
                        raise OSError("synthetic focus request failure")

                def sync():
                    events.append("sync")
                    if case == "sync failed":
                        raise OSError("synthetic focus sync failure")
                    if case == "protocol error" and error_handlers[0](object(), object()) is True:
                        events.append("error handled")

                def get_input_focus():
                    events.append("foreground")
                    return SimpleNamespace(focus=other if case == "wrong foreground" else target)

                with (patch.object(x11, "_same_user_process", side_effect=lambda pid: pid == target_pid),
                      patch.object(x11, "_geometry_snapshot",
                                   return_value=(geometry, (0, 0), ((1, 0, 0, 800, 600, 0, 0),))),
                      patch.object(display, "set_input_focus", set_input_focus, create=True),
                      patch.object(display, "sync", sync),
                      patch.object(display, "get_input_focus", get_input_focus, create=True)):
                    self.assertIs(x11.set_input_focus(target.id), expected)

                self.assertEqual(events, list(expected_events))
                self.assertEqual(requests, [(target, 2, 0)] if expected_events else [])

    # OpenAI-Codex_SourceCode03: model the nested Tk scroll and frame windows.
    def _nested_canvas(self, depth):
        x11, display, client, canvas, other = _x11_client()
        self.assertTrue(x11.register_application_window(11))
        parent = 11
        for index in range(depth):
            xid = 100 + index
            display.windows[xid] = FakeXWindow(display, xid, parent)
            parent = xid
        canvas.parent_id = parent
        return x11, display, client, canvas, other

    def test_registered_nested_canvas_uses_only_its_bounded_path(self):
        x11, _display, _client, canvas, _other = self._nested_canvas(14)
        self.assertIsNone(x11._window_path_to_root(canvas.id))
        path = x11._registered_canvas_path_to_root(canvas.id)
        self.assertIsNotNone(path)
        image = FakeImage((480, 300))
        with patch.dict(os.environ, {"WAYLAND_DISPLAY": ""}), \
                patch.object(x11, "_name_window_pixmap", return_value=None), \
                patch.object(x11, "_decode_image", return_value=image):
            self.assertIs(x11.capture_canvas(canvas.id, (480, 300)), image)
        self.assertEqual(canvas.image_calls, 1)
        image.close()
        self.assertFalse(x11._stacking_uncovered(canvas.id, (0, 0, 480, 300), 480, 300))

    def test_nested_canvas_rejects_unregistered_cycles_and_excess_depth(self):
        x11, display, _client, canvas, _other = self._nested_canvas(14)
        x11._registered_application_windows.clear()
        self.assertIsNone(x11._registered_canvas_path_to_root(canvas.id))
        x11._registered_application_windows.add(10)
        display.windows[100].parent_id = canvas.id
        self.assertIsNone(x11._registered_canvas_path_to_root(canvas.id))
        deep, _display, _client, deep_canvas, _other = self._nested_canvas(48)
        self.assertIsNone(deep._registered_canvas_path_to_root(deep_canvas.id))
        self.assertIsNone(deep.capture_canvas(deep_canvas.id, (480, 300)))

    def test_nested_canvas_rejects_excess_stacking_candidates(self):
        x11, display, _client, canvas, _other = self._nested_canvas(14)
        path = x11._registered_canvas_path_to_root(canvas.id)
        root = display.windows[1]
        children = (display.windows[9],) * (MAX_TREE_NODES + 1)
        with patch.object(root, "query_tree", return_value=SimpleNamespace(children=children)):
            self.assertFalse(x11._stacking_uncovered(
                canvas.id, (0, 0, 480, 300), 480, 300, registered_canvas_path=path))

    def test_nested_canvas_checks_cover_and_reparenting(self):
        x11, display, _client, canvas, _other = self._nested_canvas(14)
        path = x11._registered_canvas_path_to_root(canvas.id)
        display.windows[300] = FakeXWindow(display, 300, canvas.parent_id, size=(40, 30))
        rect = (0, 0, 480, 300)
        self.assertFalse(x11._stacking_uncovered(
            canvas.id, rect, 480, 300, registered_canvas_path=path))
        self.assertTrue(x11._stacking_uncovered(
            canvas.id, rect, 480, 300, masks=((0, 0, 40, 30),),
            registered_canvas_path=path))
        del display.windows[300]
        image = FakeImage((480, 300))
        canvas.on_get_image = lambda: setattr(canvas, "parent_id", 11)
        with patch.dict(os.environ, {"WAYLAND_DISPLAY": ""}), \
                patch.object(x11, "_name_window_pixmap", return_value=None), \
                patch.object(x11, "_decode_image", return_value=image):
            self.assertIsNone(x11.capture_canvas(canvas.id, (480, 300)))
        self.assertEqual(image.closed, 1)
        self.assertFalse(x11._stacking_uncovered(
            canvas.id, rect, 480, 300, registered_canvas_path=path))

    def test_registration_checks_exact_tk_class_and_preserves_raw_kind(self):
        for class_name in ("Shadowplayer", "ShadowPlayer"):
            with self.subTest(class_name=class_name):
                x11, _display, client, _canvas, _other = _x11_client()
                client.wm_class = ("shadowplayer", class_name)
                self.assertTrue(x11.register_application_window(11))
                self.assertEqual(x11._window_class(client), class_name)
                self.assertEqual(x11._registered_application_windows, {10})
        for class_name in ("shadowplayer", "SHADOWPLAYER", " Shadowplayer", "Shadowplayer "):
            with self.subTest(class_name=class_name):
                x11, _display, client, _canvas, _other = _x11_client()
                client.wm_class = ("Shadowplayer", class_name)
                self.assertFalse(x11.register_application_window(11))
                self.assertEqual(x11._registered_application_windows, set())

    def test_old_snapshot_notice_is_rejected_during_registration_and_revalidation(self):
        # OpenAI-Codex_SourceCode03: the old version is a negative fixed fixture.
        old_title = "ShadowPlayer Snapshot v1.0.1 — Terms, privacy and data use"
        stale, _display, stale_client, _canvas, _other = _x11_client(notice_title=old_title)
        self.assertFalse(stale.register_application_window(11))
        self.assertEqual(stale._registration_failure, "title")
        self.assertIsNone(stale._window_pid(stale_client))

        current, display, client, _canvas, _other = _x11_client()
        self.assertTrue(current.register_application_window(11))
        self.assertTrue(current._application_window_is_current(client.id))
        client.properties[display.atoms["_NET_WM_NAME"]] = FakeProperty(
            old_title.encode("utf-8"), display.atoms["UTF8_STRING"], 8,
        )
        self.assertFalse(current._application_window_is_current(client.id))

    def test_registration_reports_only_fixed_failure_categories(self):
        x11, _display, _client, _canvas, _other = _x11_client(include_ewmh=False)
        self.assertFalse(x11.register_application_window(11))
        self.assertEqual(x11._registration_failure, "client_list")
        self.assertEqual(x11._registered_application_windows, set())

        x11, _display, _client, _canvas, _other = _x11_client(existing_pid=123456)
        self.assertFalse(x11.register_application_window(11))
        self.assertEqual(x11._registration_failure, "pid")

        x11, _display, _client, _canvas, _other = _x11_client()
        x11._window_class = lambda _window: "Other"
        self.assertFalse(x11.register_application_window(11))
        self.assertEqual(x11._registration_failure, "class")

        x11, _display, _client, _canvas, _other = _x11_client()
        x11._window_title = lambda _window: ""
        self.assertFalse(x11.register_application_window(11))
        self.assertEqual(x11._registration_failure, "title")

        x11, _display, _client, _canvas, _other = _x11_client()
        self.assertTrue(x11.register_application_window(11))
        self.assertEqual(x11._registration_failure, "none")
    def test_registration_accepts_only_the_owned_screen2_test_client(self):
        x11, display, app_client, _canvas, _other = _x11_client()
        title = "ShadowPlayer UI Test — Screen 2"
        app_client.properties[display.atoms["_NET_WM_NAME"]] = FakeProperty(
            title.encode("utf-8"), display.atoms["UTF8_STRING"], 8,
        )
        self.assertTrue(x11.register_application_window(11))
        self.assertEqual(x11._registered_application_windows, {10})
        self.assertEqual(x11._window_pid(app_client), os.getpid())

        wrong, wrong_display, wrong_client, _canvas, _other = _x11_client(existing_pid=123456)
        wrong_client.properties[wrong_display.atoms["_NET_WM_NAME"]] = FakeProperty(
            title.encode("utf-8"), wrong_display.atoms["UTF8_STRING"], 8,
        )
        self.assertFalse(wrong.register_application_window(11))
        self.assertEqual(wrong._registered_application_windows, set())

    def test_registration_walks_from_tk_id_to_its_ewmh_client_not_wm_frame(self):
        x11, display, app_client, _canvas, _other = _x11_client(wm_frame_matches=True)
        self.assertTrue(x11.register_application_window(11))
        self.assertEqual(x11._registered_application_windows, {10})
        self.assertEqual(x11._window_pid(app_client), os.getpid())
        self.assertIsNone(x11._window_pid(display.windows[9]))
        self.assertEqual(display.sync_count, 1)

    def test_registration_rejects_wrong_existing_pid_and_ambiguous_parent(self):
        wrong, _display, _app_client, _canvas, _other = _x11_client(existing_pid=123456)
        self.assertFalse(wrong.register_application_window(11))
        self.assertEqual(wrong._registered_application_windows, set())

        no_ewmh, _display, _app_client, _canvas, _other = _x11_client(include_ewmh=False)
        self.assertFalse(no_ewmh.register_application_window(11))
        self.assertEqual(no_ewmh._registered_application_windows, set())

    def test_registration_boundedly_rechecks_a_delayed_wm_client_list(self):
        x11, display, _app_client, _canvas, _other = _x11_client(include_ewmh=False)
        replies = iter((None, {10}))
        x11._net_client_ids = lambda: next(replies)
        self.assertTrue(x11.register_application_window(11))
        self.assertEqual(x11._registered_application_windows, {10})
        self.assertEqual(display.sync_count, 2)

    def test_decode_uses_python_xlib_connection_info_and_byte_order(self):
        x11 = object.__new__(LinuxX11Client)
        x11._X = SimpleNamespace(TrueColor=4, LSBFirst=0, MSBFirst=1)
        visual = SimpleNamespace(
            visual_id=1, visual_class=4, red_mask=0xFF0000,
            green_mask=0x00FF00, blue_mask=0x0000FF,
        )
        screen = SimpleNamespace(allowed_depths=[SimpleNamespace(visuals=[visual])])
        info = SimpleNamespace(
            pixmap_formats=[SimpleNamespace(depth=24, bits_per_pixel=32, scanline_pad=32)],
            image_byte_order=0,
        )
        # Match python-xlib's public Display -> protocol Display -> info shape.
        x11._display = SimpleNamespace(
            display=SimpleNamespace(info=info), screen=lambda: screen,
        )
        for order, data in ((0, b"\x03\x02\x01\x00"), (1, b"\x00\x01\x02\x03")):
            with self.subTest(order=order):
                info.image_byte_order = order
                image = x11._decode_image(data, (1, 1), 24, 1)
                try:
                    self.assertEqual(image.getpixel((0, 0)), (1, 2, 3))
                finally:
                    image.close()
        info.image_byte_order = 2
        with self.assertRaises(OSError):
            x11._decode_image(b"\x03\x02\x01\x00", (1, 1), 24, 1)
    def test_canvas_capture_requires_registered_client_ancestor_and_exact_size(self):
        x11, _display, _app_client, canvas, other = _x11_client()
        self.assertTrue(x11.register_application_window(11))
        image = FakeImage((480, 300))
        with patch.object(x11, "_decode_image", return_value=image):
            result = x11.capture_canvas(12, (480, 300))
            self.assertIs(result, image)
            self.assertIsNone(x11.capture_canvas(13, (480, 300)))
            self.assertIsNone(x11.capture_canvas(12, (480, 301)))
        self.assertEqual(canvas.get_geometry().width, 480)
        self.assertEqual(other.get_geometry().height, 300)

    def test_window_direct_capture_rejects_cover_then_accepts_after_removal(self):
        x11, _display, client, _canvas, other = _x11_client()
        details = {"size": (700, 500), "depth": 24, "visual": 1}
        other.x, other.y = 100, 100
        image = FakeImage((700, 500))
        with patch.object(x11, "window_details", return_value=details), \
                patch.object(x11, "_name_window_pixmap", return_value=None), \
                patch.object(x11, "_decode_image", return_value=image):
            with self.assertRaisesRegex(OSError, "covered or cannot be verified"):
                x11.capture_window(10, (700, 500))
            self.assertEqual(client.image_calls, 0)

            other.x, other.y = 750, 550
            self.assertIs(x11.capture_window(10, (700, 500)), image)
        self.assertEqual(client.image_calls, 1)
        self.assertEqual(image.closed, 0)

    def test_window_direct_capture_closes_pixels_when_postcheck_fails(self):
        x11, _display, client, _canvas, other = _x11_client()
        details = {"size": (700, 500), "depth": 24, "visual": 1}
        image = FakeImage((700, 500))
        client.on_get_image = lambda: (setattr(other, "x", 100), setattr(other, "y", 100))
        with patch.object(x11, "window_details", return_value=details), \
                patch.object(x11, "_name_window_pixmap", return_value=None), \
                patch.object(x11, "_decode_image", return_value=image):
            with self.assertRaisesRegex(OSError, "could not be captured"):
                x11.capture_window(10, (700, 500))
        self.assertEqual(client.image_calls, 1)
        self.assertEqual(image.closed, 1)

    def test_delayed_composite_bad_match_reclaims_only_local_xid_and_keeps_direct_capture_gates(self):
        details = {"size": (700, 500), "depth": 24, "visual": 1}
        for scenario in ("visible", "covered", "wayland"):
            with self.subTest(scenario=scenario):
                x11, display, client, _canvas, other = _x11_client()
                composite = FakeCompositeNaming(x11, display, client, details["size"])
                composite.reject(display.x.BadMatch, resource_id=0)
                image = FakeImage(details["size"])
                if scenario == "covered":
                    other.x, other.y = 100, 100
                environment = {"WAYLAND_DISPLAY": "synthetic"} if scenario == "wayland" else {}
                with (patch.dict(os.environ, environment, clear=True),
                      patch.object(x11, "window_details", return_value=details),
                      patch.object(x11, "_decode_image", return_value=image)):
                    if scenario == "visible":
                        self.assertIs(x11.capture_window(client.id, details["size"]), image)
                    else:
                        with self.assertRaises(OSError):
                            x11.capture_window(client.id, details["size"])
                composite.sync.assert_called_once_with()
                self.assertEqual(composite.handled, [True])
                composite.pixmap.display.free_resource_id.assert_called_once_with(composite.pixmap.id)
                composite.pixmap.get_geometry.assert_not_called()
                self.assertEqual(composite.pixmap.freed, 0)
                self.assertEqual(client.image_calls, 1 if scenario == "visible" else 0)
                self.assertEqual(display.windows[1].image_calls, 0)

    def test_composite_bad_window_fails_closed_and_leaves_other_errors_unhandled(self):
        details = {"size": (700, 500), "depth": 24, "visual": 1}
        for scenario in (
            "bad window", "wrong window", "wrong serial", "wrong major", "wrong minor", "wrong request", "unexpected",
        ):
            with self.subTest(scenario=scenario):
                x11, display, client, _canvas, _other = _x11_client()
                composite = FakeCompositeNaming(x11, display, client, details["size"])
                if scenario == "bad window":
                    composite.reject(display.x.BadWindow)
                elif scenario == "wrong window":
                    composite.reject(display.x.BadWindow, resource_id=99)
                elif scenario == "wrong serial":
                    composite.reject(display.x.BadMatch, sequence_number=0)
                elif scenario == "wrong major":
                    composite.reject(display.x.BadMatch, major_opcode=composite.opcode + 1)
                elif scenario == "wrong minor":
                    composite.reject(display.x.BadMatch, minor_opcode=5)
                elif scenario == "wrong request":
                    composite.reject(display.x.BadMatch)
                    composite.request = SimpleNamespace(_serial=composite.request._serial)
                else:
                    composite.reject(14)  # BadIDChoice does not prove it is safe to reuse the XID.
                with patch.object(x11, "window_details", return_value=details):
                    with self.assertRaises(OSError):
                        x11.capture_window(client.id, details["size"])
                self.assertEqual(composite.handled, [scenario == "bad window"])
                release = composite.pixmap.display.free_resource_id
                if scenario == "bad window":
                    release.assert_called_once_with(composite.pixmap.id)
                else:
                    release.assert_not_called()
                composite.pixmap.get_geometry.assert_not_called()
                self.assertEqual(composite.pixmap.freed, 0)
                self.assertEqual(client.image_calls, 0)

    def test_confirmed_composite_pixmap_is_freed_once_even_when_its_size_is_wrong(self):
        details = {"size": (700, 500), "depth": 24, "visual": 1}
        for size in (details["size"], (701, 500)):
            with self.subTest(size=size):
                x11, display, client, _canvas, _other = _x11_client()
                composite = FakeCompositeNaming(x11, display, client, size, bound=False)
                image = FakeImage(details["size"])
                with (patch.dict(os.environ, {"WAYLAND_DISPLAY": "synthetic"}, clear=True),
                      patch.object(x11, "window_details", return_value=details),
                      patch.object(x11, "_decode_image", return_value=image) as decode):
                    if size == details["size"]:
                        self.assertIs(x11.capture_window(client.id, details["size"]), image)
                        decode.assert_called_once_with(composite.pixmap.image_data, size, 24, 1)
                    else:
                        with self.assertRaises(OSError):
                            x11.capture_window(client.id, details["size"])
                        decode.assert_not_called()
                composite.name_window_pixmap.assert_called_once_with(client, onerror=composite.on_error)
                composite.pixmap.get_geometry.assert_called_once_with()
                self.assertEqual(composite.pixmap.freed, 1)
                composite.pixmap.display.free_resource_id.assert_called_once_with(composite.pixmap.id)
                self.assertEqual(client.image_calls, 0)

    def test_composite_sync_failure_does_not_query_free_or_fall_back_on_unverified_pixmap(self):
        x11, display, client, _canvas, _other = _x11_client()
        details = {"size": (700, 500), "depth": 24, "visual": 1}
        composite = FakeCompositeNaming(x11, display, client, details["size"])
        composite.sync.side_effect = OSError("synthetic sync failure")
        with patch.object(x11, "window_details", return_value=details):
            with self.assertRaises(OSError):
                x11.capture_window(client.id, details["size"])
        composite.pixmap.get_geometry.assert_not_called()
        composite.pixmap.display.free_resource_id.assert_not_called()
        self.assertEqual(composite.pixmap.freed, 0)
        self.assertEqual(client.image_calls, 0)

    def test_window_direct_capture_is_rejected_on_wayland_without_pixmap(self):
        for environment in _WAYLAND_ENVIRONMENTS:
            with self.subTest(environment=environment):
                x11, display, client, _canvas, _other = _x11_client()
                details = {"size": (700, 500), "depth": 24, "visual": 1}
                with (patch.dict(os.environ, environment, clear=True),
                      patch.object(x11, "window_details", return_value=details),
                      patch.object(x11, "_name_window_pixmap", return_value=None)):
                    with self.assertRaisesRegex(OSError, "could not be captured"):
                        x11.capture_window(10, (700, 500))
                    with self.assertRaises(PermissionError):
                        x11.capture_region((0, 0, 20, 20))
                    self.assertFalse(x11.scope_uncovered(10, (0, 0, 20, 20)))
                self.assertEqual(client.image_calls, 0)
                self.assertEqual(display.windows[1].image_calls, 0)

    def test_window_capture_uses_exact_composite_pixmap_on_wayland(self):
        for environment in _WAYLAND_ENVIRONMENTS:
            with self.subTest(environment=environment):
                x11, _display, client, _canvas, other = _x11_client()
                details = {"size": (700, 500), "depth": 24, "visual": 1}
                image = FakeImage((700, 500))
                pixmap = FakePixmap((700, 500))
                other.x, other.y = 100, 100
                with (patch.dict(os.environ, environment, clear=True),
                      patch.object(x11, "window_details", return_value=details),
                      patch.object(x11, "_name_window_pixmap", return_value=pixmap),
                      patch.object(x11, "_decode_image", return_value=image)):
                    self.assertIs(x11.capture_window(10, (700, 500)), image)
                self.assertEqual(client.image_calls, 0)
                self.assertEqual(pixmap.freed, 1)

    def test_failed_composite_capture_does_not_read_the_window_on_wayland(self):
        for environment in _WAYLAND_ENVIRONMENTS:
            with self.subTest(environment=environment):
                x11, _display, client, _canvas, _other = _x11_client()
                details = {"size": (700, 500), "depth": 24, "visual": 1}
                pixmap = FakePixmap((700, 500))
                with (patch.dict(os.environ, environment, clear=True),
                      patch.object(x11, "window_details", return_value=details),
                      patch.object(x11, "_name_window_pixmap", return_value=pixmap),
                      patch.object(x11, "_decode_image", side_effect=OSError("synthetic pixmap error"))):
                    with self.assertRaisesRegex(OSError, "could not be captured"):
                        x11.capture_window(10, (700, 500))
                self.assertEqual(client.image_calls, 0)
                self.assertEqual(pixmap.freed, 1)

    def test_canvas_direct_capture_checks_visibility_before_and_after_pixels(self):
        x11, _display, _app_client, canvas, other = _x11_client()
        self.assertTrue(x11.register_application_window(11))
        image = FakeImage((480, 300))
        with patch.object(x11, "_decode_image", return_value=image):
            other.x, other.y = 100, 100
            self.assertIsNone(x11.capture_canvas(12, (480, 300)))
            self.assertEqual(canvas.image_calls, 0)

            other.x, other.y = 750, 550
            canvas.on_get_image = lambda: (setattr(other, "x", 100), setattr(other, "y", 100))
            self.assertIsNone(x11.capture_canvas(12, (480, 300)))
        self.assertEqual(canvas.image_calls, 1)
        self.assertEqual(image.closed, 1)

    def test_canvas_direct_capture_is_rejected_on_wayland_without_pixmap(self):
        for environment in _WAYLAND_ENVIRONMENTS:
            with self.subTest(environment=environment):
                x11, _display, _app_client, canvas, _other = _x11_client()
                self.assertTrue(x11.register_application_window(11))
                with patch.dict(os.environ, environment, clear=True):
                    self.assertIsNone(x11.capture_canvas(12, (480, 300)))
                self.assertEqual(canvas.image_calls, 0)

    def test_window_type_rejects_desktop_and_dock(self):
        x11, display, app_client, _canvas, _other = _x11_client()
        type_atom = display.atoms["_NET_WM_WINDOW_TYPE"]
        for forbidden_name in (
                "_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK"):
            app_client.properties[type_atom] = FakeProperty(
                [display.atoms[forbidden_name]], display.xatom.ATOM,
            )
            self.assertTrue(x11._window_is_desktop_or_dock(app_client))

        app_client.properties[type_atom] = FakeProperty(
            [display.atoms["_NET_WM_WINDOW_TYPE_NORMAL"]], display.xatom.ATOM,
        )
        self.assertFalse(x11._window_is_desktop_or_dock(app_client))
        app_client.properties.pop(type_atom)
        self.assertFalse(x11._window_is_desktop_or_dock(app_client))

    def test_registration_stops_after_bounded_client_list_rechecks(self):
        x11, display, _app_client, _canvas, _other = _x11_client(include_ewmh=False)
        x11._net_client_ids = lambda: None
        self.assertFalse(x11.register_application_window(11))
        self.assertEqual(x11._registered_application_windows, set())
        self.assertEqual(display.sync_count, 2)

    def test_xrandr_missing_primary_uses_only_one_active_output(self):
        class GeometryClient(LinuxX11Client):
            def __init__(self, output_ids):
                self._closed = False
                self._root_id = 1
                self._randr = SimpleNamespace(Connected=0)
                self.output_ids = tuple(output_ids)

            def _root_request(self, method, *_args):
                if method == "xrandr_get_screen_resources_current":
                    return SimpleNamespace(config_timestamp=7, outputs=self.output_ids)
                if method == "xrandr_get_output_primary":
                    return SimpleNamespace(output=0)
                raise OSError("unexpected synthetic request")

            def _display_request(self, method, *args):
                output_id = args[0]
                if method == "xrandr_get_output_info":
                    return SimpleNamespace(
                        connection=0, crtc=output_id + 100,
                        mm_width=200, mm_height=150,
                    )
                if method == "xrandr_get_crtc_info":
                    index = output_id - 101
                    return SimpleNamespace(
                        x=40 + index * 800, y=20, width=800, height=600,
                    )
                raise OSError("unexpected synthetic request")

        single = GeometryClient((1,))
        geometry, origin, active = single._geometry_snapshot()
        self.assertEqual(origin, (40, 20))
        self.assertEqual(geometry.primary_size, (800, 600))
        self.assertEqual(len(active), 1)
        self.assertTrue(geometry.topology[0].primary)

        multiple = GeometryClient((1, 2))
        with self.assertRaisesRegex(OSError, "primary monitor"):
            multiple._geometry_snapshot()


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_LinuxCapture
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_DualFix03_SC01
# Signature: OpenAI-Codex_DualFix04_SC01
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01
# OpenAI-Codex_snapshot111_identity
