"""Synthetic tests for local X11 Settings placement. OpenAI-Codex_SourceCode05."""

from array import array
from contextlib import ExitStack
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from shadowplayer_worker.app import linux_work_area as placement
from shadowplayer_worker.devices.linux_windows import LinuxWindows
from shadowplayer_worker.devices.linux_x11 import LinuxX11Client


class FakeSocket:
    def __init__(self, *, family=1, peer=b"\0/tmp/.X11-unix/X7"):
        self.family = family
        self.peer = peer

    def getpeername(self):
        return self.peer


def cardinal_property(*values, property_type=6, fmt=32, remaining=0):
    return SimpleNamespace(value=array("I", values), property_type=property_type,
                           format=fmt, bytes_after=remaining)


class LinuxWorkAreaTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        self.wayland = stack.enter_context(patch.object(placement, "is_wayland_session", return_value=False))
        stack.enter_context(patch.object(placement, "Socket", FakeSocket))
        stack.enter_context(patch.object(placement, "_AF_UNIX", 1))

        self.factory = Mock(side_effect=AssertionError("placement opened a new X11 client"))
        self.api = LinuxWindows(_client_factory=self.factory)
        self.lazy_client = stack.enter_context(patch.object(
            self.api, "_get_client", side_effect=AssertionError("placement used lazy acquisition"),
        ))
        self.addCleanup(self.factory.assert_not_called)
        self.addCleanup(self.lazy_client.assert_not_called)
        self.client = object.__new__(LinuxX11Client)
        self.client._closed = False
        self.api._client = self.client
        self.client._Xatom = SimpleNamespace(CARDINAL=6)
        self.client._root_id = 1
        self.client._registered_application_windows = {51}
        self.transport = FakeSocket()
        self.client._display = SimpleNamespace(
            display=SimpleNamespace(socket=self.transport),
            get_display_name=Mock(return_value="unix/:7"),
            get_default_screen=Mock(return_value=0),
            intern_atom=Mock(side_effect=lambda name, **_kwargs: name),
            xrandr_get_crtc_info=Mock(side_effect=self._crtc),
            xrandr_get_crtc_transform=Mock(return_value=SimpleNamespace(status=0, has_transforms=False)),
        )
        self.root = SimpleNamespace(
            winfo_exists=lambda: 1, winfo_ismapped=lambda: 1, winfo_id=lambda: 50,
            winfo_rootx=lambda: 1700, winfo_rooty=lambda: 100,
            winfo_width=lambda: 700, winfo_height=lambda: 600, winfo_screen=lambda: ":7.0",
            winfo_screenwidth=lambda: 3280, winfo_screenheight=lambda: 1080,
            winfo_vrootx=lambda: 0, winfo_vrooty=lambda: 0,
            winfo_vrootwidth=lambda: 3280, winfo_vrootheight=lambda: 1080,
        )
        self.root.winfo_toplevel = lambda: self.root
        self.own = SimpleNamespace(
            query_tree=Mock(return_value=SimpleNamespace(root=SimpleNamespace(id=1),
                                                         parent=SimpleNamespace(id=51))),
            get_geometry=Mock(return_value=SimpleNamespace(root=SimpleNamespace(id=1),
                                                           width=700, height=600)),
        )
        self.wrapper = SimpleNamespace(get_property=Mock(return_value=cardinal_property(os.getpid())))
        self.client._window = Mock(side_effect={50: self.own, 51: self.wrapper}.__getitem__)
        self.properties = {
            "_NET_CURRENT_DESKTOP": cardinal_property(1),
            "_NET_WORKAREA": cardinal_property(0, 0, 3280, 1080, 0, 40, 3200, 980),
            "_NET_DESKTOP_VIEWPORT": cardinal_property(0, 0, 0, 0),
        }
        self.client._root = SimpleNamespace(
            get_geometry=Mock(return_value=SimpleNamespace(width=3280, height=1080)),
            xrandr_get_screen_resources_current=Mock(
                return_value=SimpleNamespace(timestamp=13, config_timestamp=12, crtcs=[21, 22]),
            ),
            get_property=Mock(side_effect=lambda name, *_args, **_kwargs: self.properties.get(name)),
            translate_coords=Mock(return_value=SimpleNamespace(same_screen=1, x=1700, y=100)),
        )

    @staticmethod
    def _crtc(identifier, timestamp):
        if timestamp != 12:
            raise AssertionError("unverified configuration timestamp")
        rect = {21: (0, 0, 1600, 900), 22: (1600, 0, 1680, 1080)}[identifier]
        x, y, width, height = rect
        return SimpleNamespace(status=0, mode=1, outputs=[identifier + 100],
                               x=x, y=y, width=width, height=height)

    def read_area(self):
        return placement.settings_work_area(self.root, self.api)

    def test_secondary_crtc_intersects_the_current_desktop_in_root_coordinates(self):
        self.assertEqual(self.read_area(), (1600, 40, 3200, 1020))
        requests = self.client._root.get_property.call_args_list
        self.assertEqual({record.args[0] for record in requests}, set(self.properties))
        self.assertTrue(all(record.kwargs["delete"] is False for record in requests))
        self.assertEqual({record.args[3] for record in requests}, {1, 4 * placement._MAX_DESKTOPS,
                                                                  2 * placement._MAX_DESKTOPS})
        for query in self.client._display.intern_atom.call_args_list:
            self.assertIs(query.kwargs["only_if_exists"], True)
        self.assertEqual({record.args[0] for record in self.client._window.call_args_list}, {50, 51})

    def test_no_lazy_client_on_missing_busy_closed_or_wayland_session(self):
        self.api._client = None
        self.assertIsNone(self.read_area())
        self.api._client = self.client
        lock = Mock()
        lock.acquire.return_value = False
        with patch.object(self.api, "_lock", new=lock):
            self.assertIsNone(self.read_area())
        lock.acquire.assert_called_once_with(blocking=False)
        lock.release.assert_not_called()
        with patch.object(self.api, "_closed", new=True):
            self.assertIsNone(self.read_area())
        self.wayland.return_value = True
        self.assertIsNone(self.read_area())
        self.client._root.get_geometry.assert_not_called()

    # OpenAI-Codex_SourceCode01
    def test_restricted_linux_adapter_falls_back_without_dynamic_lookup(self):
        dynamic_lookups = Mock(side_effect=AssertionError("work-area lookup requested restricted state"))

        class OwnedApi:
            def __getattr__(self, name):
                return dynamic_lookups(name)

        adapter = OwnedApi()
        adapter._client = self.client
        lock = Mock()
        lock.acquire.return_value = True
        with (patch.object(placement, "LinuxWindows", OwnedApi),
              patch.object(placement, "_tk_state", wraps=placement._tk_state) as read_tk_state):
            self.assertIsNone(placement.settings_work_area(self.root, adapter))
            read_tk_state.assert_not_called()

            del adapter._client
            adapter._lock = lock
            self.assertIsNone(placement.settings_work_area(self.root, adapter))
            read_tk_state.assert_called_once_with(self.root)

        lock.acquire.assert_called_once_with(blocking=False)
        lock.release.assert_called_once_with()
        dynamic_lookups.assert_not_called()
        self.client._root.get_geometry.assert_not_called()
        self.client._window.assert_not_called()

    def test_remote_or_mismatched_screen_or_peer_is_rejected_before_x11_requests(self):
        for edge, obj, attr, replacement in (
            ("tcp", self.transport, "family", 2),
            ("other socket", self.transport, "peer", "/tmp/.X11-unix/X8"),
            ("remote name", self.client._display, "get_display_name", lambda: "localhost:7.0"),
            ("other Tk screen", self.root, "winfo_screen", lambda: ":7.1"),
        ):
            with self.subTest(edge=edge), patch.object(obj, attr, new=replacement):
                self.assertIsNone(self.read_area())
        self.client._root.get_geometry.assert_not_called()
        self.client._window.assert_not_called()

    def test_refuses_unregistered_wrapper_or_mismatched_tk_position(self):
        with patch.object(self.client, "_registered_application_windows", new={900}):
            self.assertIsNone(self.read_area())
            self.client._window.assert_called_once_with(50)
        self.wrapper.get_property.assert_not_called()
        with patch.object(self.root, "winfo_rootx", new=lambda: 1710):
            self.assertIsNone(self.read_area())
        self.client._root.xrandr_get_screen_resources_current.assert_not_called()

    def test_refuses_geometry_from_a_different_root_screen_or_pid(self):
        for changed, replacement in (
            (self.client._root.get_geometry, SimpleNamespace(width=1600, height=900)),
            (self.wrapper.get_property, cardinal_property(os.getpid() + 1)),
            (self.client._root.translate_coords, SimpleNamespace(same_screen=0, x=1700, y=100)),
        ):
            with self.subTest(value=replacement), patch.object(changed, "return_value", replacement):
                self.assertIsNone(self.read_area())
        self.client._root.xrandr_get_screen_resources_current.assert_not_called()

    def test_malformed_or_unavailable_ewmh_returns_none(self):
        for name, value in (
            ("_NET_CURRENT_DESKTOP", cardinal_property(2)),
            ("_NET_CURRENT_DESKTOP", cardinal_property(1, 2)),
            ("_NET_WORKAREA", cardinal_property(0, 0, 3280, 1080, fmt=16)),
            ("_NET_WORKAREA", cardinal_property(0, 0, 3280, 1080, remaining=16)),
            ("_NET_WORKAREA", cardinal_property(0, 0, 3280, 1080, 1600, 0, 2000, 1080)),
            ("_NET_WORKAREA", None),
            ("_NET_DESKTOP_VIEWPORT", cardinal_property(0, 0, 100, 0)),
        ):
            with self.subTest(property_name=name, reply=value), patch.dict(self.properties, {name: value}):
                self.assertIsNone(self.read_area())
        self.client._display.xrandr_get_crtc_info.assert_not_called()

    def test_changed_randr_or_desktop_is_not_reused(self):
        resources = self.client._root.xrandr_get_screen_resources_current
        resources.side_effect = [
            resources.return_value,
            SimpleNamespace(timestamp=14, config_timestamp=13, crtcs=[21, 22]),
        ]
        self.assertIsNone(self.read_area())
        resources.side_effect = None

        def workspace_changes(name, *_args, **_kwargs):
            if name == "_NET_CURRENT_DESKTOP":
                return next(desktops)
            return self.properties.get(name)

        desktops = iter((cardinal_property(1), cardinal_property(0)))
        with patch.object(self.client._root.get_property, "side_effect", new=workspace_changes):
            self.assertIsNone(self.read_area())

    def test_identity_transforms_keep_root_units_but_scaled_modes_fall_back(self):
        identity = SimpleNamespace(
            matrix11=65536, matrix12=0, matrix13=0, matrix21=0, matrix22=65536,
            matrix23=0, matrix31=0, matrix32=0, matrix33=65536,
        )
        transform = SimpleNamespace(status=0, has_transforms=True,
                                    current_transform=identity, pending_transform=identity)
        with patch.object(self.client._display.xrandr_get_crtc_transform, "return_value", transform):
            self.assertEqual(self.read_area(), (1600, 40, 3200, 1020))
            transform.pending_transform = SimpleNamespace(**(vars(identity) | {"matrix11": 81920}))
            self.assertIsNone(self.read_area())

    def test_unverifiable_transform_or_excess_crtcs_fails_closed(self):
        with patch.object(
            self.client._display.xrandr_get_crtc_transform, "return_value",
            SimpleNamespace(status=0, has_transforms=True, current_transform=SimpleNamespace()),
        ):
            self.assertIsNone(self.read_area())
        self.client._display.xrandr_get_crtc_info.reset_mock()
        with patch.object(
            self.client._root.xrandr_get_screen_resources_current, "return_value",
            SimpleNamespace(timestamp=13, config_timestamp=12, crtcs=list(range(1, placement._MAX_CRTCS + 2))),
        ):
            self.assertIsNone(self.read_area())
        self.client._display.xrandr_get_crtc_info.assert_not_called()

    def test_ambiguous_or_non_intersecting_geometry_is_not_guessed(self):
        self.assertIsNone(placement._monitor_for(
            (1500, 0, 1700, 700), {(0, 0, 1600, 900), (1600, 0, 3280, 1080)},
        ))
        with patch.dict(self.properties, {
            "_NET_WORKAREA": cardinal_property(0, 0, 3280, 1080, 0, 40, 1500, 800),
        }):
            self.assertIsNone(self.read_area())


if __name__ == "__main__":
    unittest.main()
