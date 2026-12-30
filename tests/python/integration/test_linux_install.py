"""Regress the installed Linux verifier with an in-memory X11 display."""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode04
# OpenAI-Codex_linux_identity_qa
# OpenAI-Codex_LinuxTestBI

from array import array
from collections import deque
import importlib.util
import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import ANY, MagicMock, Mock, call, patch


_spec = importlib.util.spec_from_file_location(
    "installed_linux_verifier_for_tests", Path(__file__).with_name("verify_linux_install.py"),
)
verifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verifier)

X = SimpleNamespace(
    AnyPropertyType=0, IsViewable=2, InputOutput=1, CurrentTime=0, NoEventMask=0,
    ConfigureNotify=22, StructureNotifyMask=1 << 17,
)
Xatom = SimpleNamespace(WINDOW=33, CARDINAL=6, STRING=31, ATOM=4)
ATOMS = {
    "_NET_SUPPORTING_WM_CHECK": 101,
    "_NET_CLIENT_LIST": 102,
    "_NET_WM_PID": 103,
    "_NET_WM_NAME": 104,
    "UTF8_STRING": 105,
    "WM_PROTOCOLS": 106,
    "WM_DELETE_WINDOW": 107,
}
CLIENT_LIST = ATOMS["_NET_CLIENT_LIST"]


def window_list(*ids):
    return SimpleNamespace(
        property_type=Xatom.WINDOW, format=32, bytes_after=0, value=array("I", ids),
    )


# OpenAI-Codex_SourceCode04
class HomeClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def monotonic_ns(self):
        return int(self.now * 1_000_000_000)

    def sleep(self, duration):
        self.now += duration


def configure_notification(window_id, width, height=800, *, synthetic=False):
    return SimpleNamespace(
        type=X.ConfigureNotify, send_event=synthetic, window=SimpleNamespace(id=window_id),
        width=width, height=height,
    )


class InstalledLinuxWindowTests(unittest.TestCase):
    def setUp(self):
        # The low-level Display on an Xlib resource has no intern_atom method.
        self.root = SimpleNamespace(display=object(), get_full_property=Mock())
        self.connection = SimpleNamespace(
            screen=lambda: SimpleNamespace(root=self.root),
            intern_atom=Mock(side_effect=ATOMS.__getitem__),
            sync=Mock(),
            create_resource_object=Mock(),
            flush=Mock(),
        )
        # Supply the protocol error type even when python-xlib is not installed.
        xlib = ModuleType("Xlib")
        xlib.__path__ = []
        errors = ModuleType("Xlib.error")
        errors.BadWindow = type("BadWindow", (Exception,), {})
        xlib.error = errors
        self.bad_window = errors.BadWindow
        modules = patch.dict(sys.modules, {"Xlib": xlib, "Xlib.error": errors})
        modules.start()
        self.addCleanup(modules.stop)

    def test_connection_interns_client_list_on_high_level_display(self):
        xlib = ModuleType("Xlib")
        xlib.__path__ = []
        xlib.X, xlib.Xatom = X, Xatom
        xlib.display = SimpleNamespace(Display=lambda: self.connection)
        protocol = ModuleType("Xlib.protocol")
        protocol.event = object()
        self.root.get_full_property.side_effect = [window_list(801), window_list(901)]
        with patch.dict(sys.modules, {"Xlib": xlib, "Xlib.protocol": protocol}):
            self.assertEqual(verifier._x11_connection(), (
                self.connection, self.root, X, Xatom, protocol.event, CLIENT_LIST,
            ))
        self.connection.intern_atom.assert_has_calls([
            call("_NET_SUPPORTING_WM_CHECK"), call("_NET_CLIENT_LIST"),
        ])
        self.root.get_full_property.assert_has_calls([
            call(ATOMS["_NET_SUPPORTING_WM_CHECK"], X.AnyPropertyType),
            call(CLIENT_LIST, Xatom.WINDOW),
        ])

    def test_client_list_decodes_nonempty_and_real_empty_windows(self):
        for expected in ((901, 902), ()):
            with self.subTest(expected=expected):
                self.root.get_full_property.return_value = window_list(*expected)
                self.assertEqual(verifier._client_window_ids(self.root, CLIENT_LIST, Xatom), expected)
        self.root.get_full_property.assert_called_with(CLIENT_LIST, Xatom.WINDOW)

    def test_missing_or_malformed_list_does_not_prove_removal(self):
        bad_fields = (
            {"property_type": Xatom.CARDINAL}, {"format": 16}, {"bytes_after": 4},
            {"value": b""}, {"value": array("i", [901])}, {"value": array("I", [0])},
            {"value": array("I", [901, 901])},
        )
        replies = [None, *(SimpleNamespace(**(vars(window_list()) | fields))
                           for fields in bad_fields)]
        for reply in replies:
            with self.subTest(reply=reply):
                self.root.get_full_property.return_value = reply
                with self.assertRaisesRegex(verifier.AcceptanceFailure, "^x11_client_list_invalid$"):
                    verifier._wait_window_removed(
                        self.root, 901, Xatom, client_list_atom=CLIENT_LIST,
                        code="gui_window_persisted",
                    )

    def test_failed_property_read_does_not_prove_removal(self):
        self.root.get_full_property.side_effect = RuntimeError("synthetic read failure")
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^x11_client_list_read$"):
            verifier._wait_window_removed(
                self.root, 901, Xatom, client_list_atom=CLIENT_LIST,
                code="practice_window_persisted",
            )

    def test_removal_wait_times_out_while_owned_window_is_still_listed(self):
        self.root.get_full_property.return_value = window_list(901)
        clock = SimpleNamespace(monotonic=Mock(side_effect=[0.0, 0.0, 3.0]), sleep=Mock())
        with patch.object(verifier, "time", clock):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^practice_window_persisted$"):
                verifier._wait_window_removed(
                    self.root, 901, Xatom, client_list_atom=CLIENT_LIST,
                    code="practice_window_persisted",
                )
        self.root.get_full_property.assert_called_once_with(CLIENT_LIST, Xatom.WINDOW)
        clock.sleep.assert_called_once_with(0.05)

    def test_practice_window_lookup_requires_the_exact_reported_client(self):
        self.root.get_full_property.return_value = window_list(901)
        self.assertIsNone(verifier._find_owned_visible_window(
            self.connection, self.root, 777, X=X, Xatom=Xatom, client_list_atom=CLIENT_LIST,
            expected_window_id=902,
        ))
        self.connection.create_resource_object.assert_not_called()

    def test_gui_closes_only_its_owned_visible_client_and_requires_valid_removal(self):
        process = Mock(pid=777)
        process.poll.return_value = None
        properties = {
            (ATOMS["_NET_WM_PID"], Xatom.CARDINAL): SimpleNamespace(
                value=array("I", [777]), property_type=Xatom.CARDINAL, format=32, bytes_after=0,
            ),
            (ATOMS["_NET_WM_NAME"], ATOMS["UTF8_STRING"]): SimpleNamespace(
                value=verifier.EXPECTED_NOTICE_TITLE.encode("utf-8"),
            ),
            (ATOMS["WM_PROTOCOLS"], Xatom.ATOM): SimpleNamespace(
                value=array("I", [ATOMS["WM_DELETE_WINDOW"]]),
            ),
        }
        window = Mock()
        window.get_full_property.side_effect = lambda atom, kind: properties[(atom, kind)]
        window.get_wm_class.return_value = ("shadowPlayer", "Shadowplayer")
        window.get_attributes.return_value = SimpleNamespace(map_state=X.IsViewable)
        other = Mock()
        other.get_full_property.return_value = SimpleNamespace(value=array("I", [778]))
        self.connection.create_resource_object.side_effect = lambda kind, xid: {
            900: other, 901: window,
        }[xid]
        self.root.get_full_property.side_effect = [window_list(900, 901), window_list(), window_list()]
        xevent = SimpleNamespace(ClientMessage=Mock())
        trace = Mock()

        def exit_after_wm_delete(*_args, **_kwargs):
            process.poll.return_value = 0

        window.send_event.side_effect = exit_after_wm_delete
        with (
            patch.object(verifier.subprocess, "Popen", return_value=process),
            patch.object(verifier, "_require_running_image") as identity,
            patch.object(verifier, "_require_no_first_run_settings") as settings,
            patch.object(verifier, "_wait_stable_home_layout", return_value=(window, ((100, 100), b"notice"))),
        ):
            trace.attach_mock(identity, "identity")
            trace.attach_mock(window.send_event, "send")
            verifier._check_gui_window(
                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                root=self.root, X=X, Xatom=Xatom, xevent=xevent, client_list_atom=CLIENT_LIST,
            )

        self.assertEqual(settings.call_args_list, [call({}), call({})])
        # Revalidate on discovery, before returning the client, and before closing.
        self.assertEqual(identity.call_args_list, [call(process, (1,))] * 3)
        self.assertEqual(trace.mock_calls, [call.identity(process, (1,))] * 3 + [
            call.send(xevent.ClientMessage.return_value, event_mask=X.NoEventMask,
                      propagate=False, onerror=ANY),
        ])
        other.send_event.assert_not_called()
        xevent.ClientMessage.assert_called_once_with(
            window=window, client_type=ATOMS["WM_PROTOCOLS"],
            data=(32, [ATOMS["WM_DELETE_WINDOW"], X.CurrentTime, 0, 0, 0]),
        )
        window.send_event.assert_called_once_with(
            xevent.ClientMessage.return_value, event_mask=X.NoEventMask, propagate=False,
            onerror=ANY,
        )
        self.connection.sync.assert_called_once_with()
        process.kill.assert_not_called()
        self.assertEqual(self.root.get_full_property.call_args_list, [call(CLIENT_LIST, Xatom.WINDOW)] * 3)

    # OpenAI-Codex_LinuxTestBI: Only the verified closing notice may disappear.
    def test_notice_close_accepts_verified_window_disappearance(self):
        process = Mock(pid=777)
        process.poll.side_effect = [None, 0, 0, 0]
        window = Mock()
        window.get_full_property.side_effect = [
            SimpleNamespace(value=verifier.EXPECTED_NOTICE_TITLE.encode("utf-8")),
            SimpleNamespace(value=verifier.EXPECTED_NOTICE_TITLE.encode("utf-8")),
            self.bad_window(),
        ]
        self.root.get_full_property.return_value = window_list()
        with (
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_require_running_image") as identity,
            patch.object(verifier, "_require_no_first_run_settings") as settings,
            patch.object(verifier, "_installed_clients", side_effect=[
                [(901, window)], [(901, window)], [],
            ]),
            patch.object(verifier, "_wait_stable_home_layout", return_value=(window, ((100, 100), b"notice"))),
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "time", HomeClock()),
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            verifier._check_gui_window(
                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
            )
        self.assertEqual(identity.call_count, 3)
        self.assertEqual(settings.call_args_list, [call({}), call({})])
        close.assert_called_once_with(self.connection, window, X=X, Xatom=Xatom, xevent=None)
        self.root.get_full_property.assert_called_once_with(CLIENT_LIST, Xatom.WINDOW)
        stop.assert_not_called()

    def test_notice_close_rejects_other_window_and_unexpected_errors(self):
        for candidate_id, error, expected in (
            (902, self.bad_window(), "first_run_unexpected_window"),
            (901, RuntimeError("synthetic"), None),
        ):
            with self.subTest(candidate_id=candidate_id):
                process = Mock(pid=777)
                process.poll.return_value = None
                window = Mock()
                window.get_full_property.side_effect = error
                with (
                    patch.object(verifier, "_start_installed_app", return_value=process),
                    patch.object(verifier, "_require_running_image"),
                    patch.object(verifier, "_require_no_first_run_settings"),
                    patch.object(verifier, "_wait_installed_client", return_value=(901, window)),
                    patch.object(verifier, "_wait_stable_home_layout", return_value=(window, ((100, 100), b"notice"))),
                    patch.object(verifier, "_installed_clients", return_value=[(candidate_id, window)]),
                    patch.object(verifier, "_request_close") as close,
                    patch.object(verifier, "_stop_direct_process") as stop,
                ):
                    if expected is None:
                        with self.assertRaisesRegex(RuntimeError, "^synthetic$"):
                            verifier._check_gui_window(
                                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                                root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                            )
                    else:
                        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^" + expected + "$"):
                            verifier._check_gui_window(
                                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                                root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                            )
                    close.assert_called_once()
                    stop.assert_called_once_with(process)
                if candidate_id != 901:
                    window.get_full_property.assert_not_called()

    def test_window_disappearance_outside_close_is_rejected(self):
        window = Mock()
        window.get_full_property.side_effect = self.bad_window()
        with (
            patch.object(verifier, "_require_running_image"),
            patch.object(verifier, "_installed_clients", return_value=[(901, window)]),
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_changed$"):
                verifier._wait_installed_client(
                    Mock(pid=777), (1,), self.connection, self.root, X=X, Xatom=Xatom,
                    client_list_atom=CLIENT_LIST, title=verifier.EXPECTED_HOME_TITLE,
                )
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_changed$"):
                verifier._read_home(
                    Mock(pid=777), (1,), self.connection, self.root, 901,
                    X=X, Xatom=Xatom, client_list_atom=CLIENT_LIST,
                )

    def test_gui_identity_mismatch_before_close_does_not_send_a_close(self):
        process = Mock(pid=777)
        process.poll.return_value = None
        window = Mock()
        failure = verifier.AcceptanceFailure("gui_image_identity")
        with (
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_require_no_first_run_settings"),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)),
            patch.object(verifier, "_require_running_image", side_effect=failure) as identity,
            patch.object(verifier, "_wait_stable_home_layout") as layout,
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_image_identity$"):
                verifier._check_gui_window(
                    Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                    root=self.root, X=X, Xatom=Xatom, xevent=SimpleNamespace(ClientMessage=Mock()),
                    client_list_atom=CLIENT_LIST,
                )
        identity.assert_called_once_with(process, (1,))
        layout.assert_not_called()
        close.assert_not_called()
        window.send_event.assert_not_called()
        stop.assert_called_once_with(process)


    def test_notice_cancellation_rejects_an_owned_main_window(self):
        process = Mock(pid=777)
        process.poll.return_value = None
        notice, home = Mock(), Mock()
        with (
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, notice)),
            patch.object(verifier, "_require_running_image"),
            patch.object(verifier, "_require_no_first_run_settings"),
            patch.object(verifier, "_wait_stable_home_layout", return_value=(notice, ((100, 100), b"notice"))),
            patch.object(verifier, "_installed_clients", return_value=[(902, home)]),
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^first_run_unexpected_window$"):
                verifier._check_gui_window(
                    Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                    root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                )
            close.assert_called_once_with(self.connection, notice, X=X, Xatom=Xatom, xevent=None)
            stop.assert_called_once_with(process)

    def test_returning_client_rejects_ambiguous_titles_and_wrong_images(self):
        process = Mock(pid=777)
        process.poll.return_value = None
        window = Mock()
        window.get_wm_class.return_value = ("shadowPlayer", "Shadowplayer")
        window.get_full_property.return_value = SimpleNamespace(value=b"ShadowPlayer Practice")
        with (
            patch.object(verifier, "_require_running_image"),
            patch.object(verifier, "_installed_clients") as clients,
        ):
            clients.return_value = [(901, window), (902, Mock())]
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_ambiguous$"):
                verifier._wait_installed_client(
                    process, (1,), self.connection, self.root, X=X, Xatom=Xatom,
                    client_list_atom=CLIENT_LIST, title=verifier.EXPECTED_HOME_TITLE,
                )
            clients.return_value = [(901, window)]
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_title$"):
                verifier._wait_installed_client(
                    process, (1,), self.connection, self.root, X=X, Xatom=Xatom,
                    client_list_atom=CLIENT_LIST, title=verifier.EXPECTED_HOME_TITLE,
                )
        with patch.object(Path, "stat", return_value=SimpleNamespace(
                st_mode=0o100700, st_nlink=1, st_dev=1, st_ino=3, st_size=9,
                st_mtime_ns=11, st_ctime_ns=12)):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_image_identity$"):
                verifier._require_running_image(process, (1, 2, 9, 11, 12))
        window.configure.assert_not_called()
        window.send_event.assert_not_called()

    # OpenAI-Codex_linux_title_o
    def _wait_synthetic_client(self, clients, titles, *, title=verifier.EXPECTED_HOME_TITLE,
                               allow_notice_transition=False, image_check=None):
        process = Mock(pid=777)
        with (
            patch.object(verifier, "time", HomeClock()),
            patch.object(verifier, "_require_running_image", side_effect=image_check) as identity,
            patch.object(verifier, "_installed_clients", side_effect=clients),
            patch.object(verifier, "_window_title", side_effect=titles),
        ):
            result = verifier._wait_installed_client(
                process, (1,), self.connection, self.root, X=X, Xatom=Xatom,
                client_list_atom=CLIENT_LIST, title=title,
                allow_notice_transition=allow_notice_transition,
            )
        return result, identity

    def test_returning_notice_to_home_requires_same_client_and_exact_final_title(self):
        window = Mock()
        notice, home = verifier.EXPECTED_NOTICE_TITLE, verifier.EXPECTED_HOME_TITLE
        result, identity = self._wait_synthetic_client(
            [[(901, window)]] * 3, [notice, notice, home, home], allow_notice_transition=True,
        )
        self.assertEqual(result, (901, window))
        self.assertEqual(identity.call_count, 4)
        direct, _ = self._wait_synthetic_client(
            [[(901, window)]], [home, home], allow_notice_transition=True,
        )
        self.assertEqual(direct, (901, window))
        first_run, _ = self._wait_synthetic_client(
            [[(901, window)]], [notice, notice], title=notice,
        )
        self.assertEqual(first_run, (901, window))

    def test_notice_transition_never_accepts_other_titles_or_first_run_home(self):
        window = Mock()
        notice, home = verifier.EXPECTED_NOTICE_TITLE, verifier.EXPECTED_HOME_TITLE
        for observed, allowed in (
            ("ShadowPlayer Practice", True),
            ("ShadowPlayer Snapshot v1.1.1 — Reset terms, privacy and data use", True),
            ("", True),
            (notice, False),
        ):
            with self.subTest(observed=observed, allowed=allowed):
                with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_title$"):
                    self._wait_synthetic_client([[(901, window)]], [observed],
                                               allow_notice_transition=allowed)
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_title$"):
            self._wait_synthetic_client([[(901, window)]], [home], title=notice)
        # A second title read must still match the final exact title.
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_title$"):
            self._wait_synthetic_client([[(901, window)]], [home, notice],
                                       allow_notice_transition=True)

    def test_notice_transition_rejects_changed_missing_ambiguous_and_unverified_clients(self):
        window, other = Mock(), Mock()
        notice = verifier.EXPECTED_NOTICE_TITLE
        for following, code in (
            ([(902, other)], "gui_window_changed"),
            ([], "gui_window_changed"),
            ([(901, window), (902, other)], "gui_window_ambiguous"),
        ):
            with self.subTest(code=code, count=len(following)):
                with self.assertRaisesRegex(verifier.AcceptanceFailure, "^" + code + "$"):
                    self._wait_synthetic_client([[(901, window)], following], [notice],
                                               allow_notice_transition=True)
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_image_identity$"):
            self._wait_synthetic_client(
                [[(901, window)]], [notice], allow_notice_transition=True,
                image_check=[None, verifier.AcceptanceFailure("gui_image_identity")],
            )
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_title$"):
            self._wait_synthetic_client([[(901, window)]] * 2, [notice, "ShadowPlayer Practice"],
                                       allow_notice_transition=True)
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_window_title_unavailable$"):
            self._wait_synthetic_client([[(901, window)]] * 2, [notice, None],
                                       allow_notice_transition=True)

    def test_installed_client_timeout_has_fixed_non_sensitive_categories(self):
        process, window = Mock(pid=777), Mock()
        for clients, title, code in (
            ([], None, "owned_window_timeout"),
            ([(901, window)], None, "gui_window_title_unavailable"),
            ([(901, window)], verifier.EXPECTED_NOTICE_TITLE, "gui_home_notice_timeout"),
        ):
            with self.subTest(code=code):
                with (
                    patch.object(verifier, "time", HomeClock()),
                    patch.object(verifier, "_require_running_image"),
                    patch.object(verifier, "_installed_clients", return_value=clients),
                    patch.object(verifier, "_window_title", return_value=title),
                ):
                    with self.assertRaisesRegex(verifier.AcceptanceFailure, "^" + code + "$"):
                        verifier._wait_installed_client(
                            process, (1,), self.connection, self.root, X=X, Xatom=Xatom,
                            client_list_atom=CLIENT_LIST, title=verifier.EXPECTED_HOME_TITLE,
                            allow_notice_transition=True,
                        )

    def test_surface_signature_rejects_empty_or_uniform_clients(self):
        width, height = 128, 96
        solid = bytes((20, 20, 20, 0)) * (width * height)
        self.assertIsNone(verifier._surface_signature(solid, width, height, 24, 0))
        pixels = bytearray(solid)
        for y in range(height):
            for x in range(width):
                offset = (y * width + x) * 4
                pixels[offset:offset + 3] = bytes((x // 32, y // 24, 50))
        signature = verifier._surface_signature(bytes(pixels), width, height, 24, 0)
        self.assertEqual(len(signature), 32)
        pixels[0:4] = b"xxxx"  # Outside the sampled points.
        self.assertEqual(verifier._surface_signature(bytes(pixels), width, height, 24, 0), signature)
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_format$"):
            verifier._surface_signature(solid[:-1], width, height, 24, 0)
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_format$"):
            verifier._surface_signature(solid, width, height, 16, 0)

    def test_surface_layout_and_rgb_ignore_unused_byte(self):
        # OpenAI-Codex_LinuxSurfaceO: exercise known X11 layouts without a display.
        visual = SimpleNamespace(visual_id=7, visual_class=4, red_mask=0xff0000,
                                 green_mask=0xff00, blue_mask=0xff)
        for depth in (24, 32):
            for order in (0, 1):
                with self.subTest(depth=depth, order=order):
                    fmt = SimpleNamespace(depth=depth, bits_per_pixel=32, scanline_pad=32)
                    screen = SimpleNamespace(root=SimpleNamespace(id=1), allowed_depths=[
                        SimpleNamespace(depth=depth, visuals=[visual])])
                    info = SimpleNamespace(image_byte_order=order, pixmap_formats=[fmt], roots=[screen])
                    self.assertEqual(verifier._surface_layout(info, 1, 7, depth), order)
                    self.assertEqual(verifier._surface_layout(info, 1, SimpleNamespace(id=7), depth), order)
                    self.assertEqual(verifier._surface_visual_id(SimpleNamespace(id=7)),
                                     verifier._surface_visual_id(7))
                    self.assertNotEqual(verifier._surface_visual_id(SimpleNamespace(id=8)),
                                        verifier._surface_visual_id(7))
                    for invalid in (None, 0, True, SimpleNamespace(id="7")):
                        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_visual$"):
                            verifier._surface_visual_id(invalid)
                    pixels = bytearray()
                    for y in range(96):
                        for x in range(128):
                            rgb = bytes((x // 32, y // 24, 50))
                            pixels.extend(rgb[::-1] + b"\x00" if order == 0 else b"\x00" + rgb)
                    signature = verifier._surface_signature(bytes(pixels), 128, 96, depth, order)
                    self.assertIsNotNone(signature)
                    for offset in range(3 if order == 0 else 0, len(pixels), 4):
                        pixels[offset] = 255
                    self.assertEqual(verifier._surface_signature(bytes(pixels), 128, 96, depth, order), signature)
                    self.assertIsNone(verifier._surface_signature(bytes((0, 0, 0, 255) if order == 0 else (255, 0, 0, 0)) * (128 * 96), 128, 96, depth, order))
                    with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_visual$"):
                        verifier._surface_layout(info, 2, 7, depth)
                    with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_visual$"):
                        verifier._surface_layout(info, 1, 8, depth)
                    fmt.bits_per_pixel = 24
                    with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_format$"):
                        verifier._surface_layout(info, 1, 7, depth)
        with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_surface_format$"):
            verifier._surface_layout(info, 1, 7, 16)

    def test_surface_never_reads_obscured_or_unverified_clients(self):
        window = Mock(id=901)
        window.get_attributes.return_value = SimpleNamespace(map_state=X.IsViewable, win_class=X.InputOutput)
        window.get_full_property.return_value = SimpleNamespace(value=array("I", [1]))
        window.get_geometry.return_value = SimpleNamespace(width=128, height=96)
        self.connection.display = SimpleNamespace(info=SimpleNamespace(image_byte_order=0))
        self.connection.grab_server = Mock()
        self.connection.ungrab_server = Mock()
        self.connection.intern_atom = Mock(side_effect=lambda name: ATOMS.get(name, 108))
        self.root.get_full_property.return_value = SimpleNamespace(value=array("I", [901]))
        for pid_ok, unobscured in ((False, True), (True, False)):
            with (
                self.subTest(pid_ok=pid_ok, unobscured=unobscured),
                patch.object(verifier, "_client_window_ids", return_value=(901,)),
                patch.object(verifier, "_pid_for_window", return_value=777 if pid_ok else 778),
                patch.object(verifier, "_require_app_client"),
                patch.object(verifier, "_client_unobscured", return_value=unobscured),
            ):
                self.assertIsNone(verifier._client_surface(
                    self.connection, self.root, window, 777, verifier.EXPECTED_HOME_TITLE,
                    X=X, Xatom=Xatom, client_list_atom=CLIENT_LIST,
                ))
        window.get_image.assert_not_called()
        self.assertEqual(self.connection.ungrab_server.call_count, 2)

    def test_surface_clipping_and_stacking_are_checked_without_reading_siblings(self):
        def node(identifier, x, y, width, height, children=(), parent=None):
            return SimpleNamespace(
                id=identifier, get_geometry=lambda: SimpleNamespace(
                    x=x, y=y, width=width, height=height, border_width=0,
                ),
                get_attributes=lambda: SimpleNamespace(map_state=X.IsViewable, win_class=X.InputOutput),
                query_tree=lambda: SimpleNamespace(children=children, parent=parent),
            )
        root = node(1, 0, 0, 1000, 800)
        frame = node(2, 10, 10, 220, 120, parent=root)
        client = node(3, 5, 5, 200, 100, parent=frame)
        overlay = node(4, 20, 20, 50, 50)
        root.query_tree = lambda: SimpleNamespace(children=(frame,))
        frame.query_tree = lambda: SimpleNamespace(children=(client,), parent=root)
        self.assertTrue(verifier._client_unobscured(client, root, X=X))
        root.query_tree = lambda: SimpleNamespace(children=(frame, overlay))
        self.assertFalse(verifier._client_unobscured(client, root, X=X))
        root.query_tree = lambda: SimpleNamespace(children=(overlay, frame))
        self.assertTrue(verifier._client_unobscured(client, root, X=X))
        clipped = node(5, 80, 5, 200, 100, parent=frame)
        frame.query_tree = lambda: SimpleNamespace(children=(clipped,), parent=root)
        self.assertFalse(verifier._client_unobscured(clipped, root, X=X))

    def test_home_closes_only_after_two_surface_repaint_responses(self):
        process, window = Mock(pid=777), Mock()
        process.poll.side_effect = [0]
        first = b"original surface"
        smaller = b"resized surface"
        original = (window, ((1400, 800), first))
        narrow = (window, ((1240, 800), smaller))
        layouts = [
            (window, ((1400, 800), smaller)), original, original,
            (window, ((1240, 800), first)), narrow, narrow,
            (window, ((1400, 800), smaller)), original, original,
            original,
        ]
        events = deque([configure_notification(901, 1240)])
        self.connection.pending_events = Mock(side_effect=lambda: len(events))
        self.connection.next_event = Mock(side_effect=events.popleft)
        window.configure.side_effect = lambda *, width, onerror: events.extend((
            configure_notification(902, width),
            configure_notification(901, width, synthetic=True),
            configure_notification(901, width),
        ))
        with (
            patch.object(verifier, "time", HomeClock()),
            patch.object(verifier, "_installed_home_resources", return_value=(4096, 20)) as resources,
            patch.object(verifier, "_installed_home_idle_sample", return_value=(3000, 0, 4096, 4096)) as idle,
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)) as wait,
            patch.object(verifier, "_read_home", side_effect=layouts) as read_home,
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_wait_for_exit") as exited,
            patch.object(verifier, "_wait_window_removed") as removed,
            patch.object(verifier, "_installed_clients", return_value=[]),
        ):
            sample = verifier._check_installed_home(
                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
            )
        resources.assert_called_once_with(process, (1,))
        idle.assert_called_once_with(process, (1,))
        self.assertEqual(sample[1:3], (4096, 20))
        self.assertIsNotNone(sample[0])
        self.assertIsNotNone(sample[3])
        self.assertEqual(wait.call_args.kwargs["title"], "ShadowPlayer")
        self.assertIs(wait.call_args.kwargs["allow_notice_transition"], True)
        self.assertEqual(window.configure.call_args_list, [
            call(width=1240, onerror=ANY), call(width=1400, onerror=ANY),
        ])
        window.change_attributes.assert_called_once_with(event_mask=X.StructureNotifyMask, onerror=ANY)
        self.assertEqual(read_home.call_count, len(layouts))
        self.assertEqual(self.connection.next_event.call_count, 7)
        close.assert_called_once_with(self.connection, window, X=X, Xatom=Xatom, xevent=None)
        exited.assert_called_once_with(process, code="home_stop", timeout=5.0)
        removed.assert_called_once_with(
            self.root, 901, Xatom, client_list_atom=CLIENT_LIST, code="home_window_persisted",
        )

    def test_async_window_protocol_error_is_handled_without_raw_stderr(self):
        # Deliver the error during sync, after the asynchronous request returns.
        for code in ("home_resize_request", "window_close_send"):
            with self.subTest(code=code):
                request = Mock()
                stderr = io.StringIO()
                handled = []

                def deliver_error():
                    callback = request.call_args.kwargs["onerror"]
                    handled.append(callback(RuntimeError("synthetic private protocol detail"), None))

                with (
                    redirect_stderr(stderr),
                    patch.object(self.connection, "sync", side_effect=deliver_error) as sync,
                ):
                    with self.assertRaisesRegex(verifier.AcceptanceFailure, f"^{code}$"):
                        verifier._checked_window_request(self.connection, request, code)
                request.assert_called_once()
                sync.assert_called_once_with()
                self.assertEqual(handled, [1])
                self.assertEqual(stderr.getvalue(), "")

    # OpenAI-Codex_SourceCode02: no real wait or process is used by these checks.
    def test_idle_sample_interval_and_unavailable_metrics(self):
        process, image = Mock(pid=777), (1,)
        for times, readings, expected in (
            ((0, 3_000_000_000), ((4096, 20), (8192, 27)), (3000, 7, 4096, 8192)),
            ((10, 9), ((4096, 20), (8192, 27)), (None, None, 4096, 8192)),
            ((0, 3_000_000_000), ((None, 20), (8192, 19)), (3000, None, None, 8192)),
            ((None, None), ((None, None), (None, None)), (None, None, None, None)),
        ):
            with self.subTest(times=times, readings=readings):
                clock, pause, resources = Mock(side_effect=times), Mock(), Mock(side_effect=readings)
                with patch.object(verifier, "_require_running_image") as identity:
                    sample = verifier._installed_home_idle_sample(
                        process, image, clock=clock, pause=pause, resources=resources,
                    )
                self.assertEqual(sample, expected)
                pause.assert_called_once_with(3.0)
                self.assertEqual(resources.call_args_list, [call(process, image), call(process, image)])
                self.assertEqual(identity.call_args_list, [call(process, image)] * 3)
        self.assertEqual(
            verifier._installed_home_idle_sample_line((None, None, None, 8192)),
            "INSTALLED_HOME_IDLE_SAMPLE elapsed_ms=unavailable cpu_delta_ms=unavailable "
            "rss_start_bytes=unavailable rss_end_bytes=8192",
        )

    def test_idle_sample_rejects_changed_source(self):
        process, image = Mock(pid=777), (1,)
        resources, pause = Mock(return_value=(4096, 20)), Mock()
        with patch.object(verifier, "_require_running_image",
                          side_effect=[None, verifier.AcceptanceFailure("gui_image_identity")]):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^gui_image_identity$"):
                verifier._installed_home_idle_sample(
                    process, image, clock=Mock(side_effect=(0, 3_000_000_000)),
                    pause=pause, resources=resources,
                )
        resources.assert_called_once_with(process, image)
        pause.assert_called_once_with(3.0)



    # OpenAI-Codex_SourceCode04
    def test_home_resources_are_bounded_and_use_kernel_units(self):
        process = Mock(pid=777)
        image = (1,)
        fields = [b"S"] + [b"0"] * 21
        fields[11], fields[12], fields[21] = b"13", b"7", b"3"
        raw = b"777 (name with ) spaces) " + b" ".join(fields)
        stream = MagicMock()
        stream.__enter__.return_value = stream
        stream.read.return_value = raw
        with (
            patch.object(verifier, "_require_running_image") as identity,
            patch("builtins.open", return_value=stream) as opened,
            patch.object(verifier.os, "sysconf", create=True, side_effect=lambda name: {
                "SC_CLK_TCK": 100, "SC_PAGE_SIZE": 4096,
            }[name]),
        ):
            self.assertEqual(verifier._installed_home_resources(process, image), (12288, 200))
        opened.assert_called_once_with(Path("/proc/777/stat"), "rb")
        stream.read.assert_called_once_with(verifier.MAX_HOME_STAT_BYTES + 1)
        self.assertEqual(identity.call_args_list, [call(process, image), call(process, image)])

    # OpenAI-Codex_SourceCode04
    def test_home_resources_reject_unverified_or_oversized_data(self):
        process = Mock(pid=777)
        image = (1,)
        fields = [b"S"] + [b"0"] * 21
        valid = b"777 (app) " + b" ".join(fields)
        for raw in (
            b"778 (app) " + b" ".join(fields),
            b"777 (app) Z " + b" ".join(fields[1:]),
            b"777 (app) S",
            valid + b" " * verifier.MAX_HOME_STAT_BYTES,
        ):
            with self.subTest(raw_size=len(raw)):
                with (
                    patch.object(verifier, "_require_running_image"),
                    patch("builtins.open", return_value=io.BytesIO(raw)),
                    patch.object(verifier.os, "sysconf", create=True) as units,
                ):
                    self.assertEqual(verifier._installed_home_resources(process, image), (None, None))
                    units.assert_not_called()
        with (
            patch.object(verifier, "_require_running_image",
                         side_effect=[None, verifier.AcceptanceFailure("gui_image_identity")]),
            patch("builtins.open", return_value=io.BytesIO(valid)),
        ):
            self.assertEqual(verifier._installed_home_resources(process, image), (None, None))
        with (
            patch.object(verifier, "_require_running_image", side_effect=verifier.AcceptanceFailure("gone")),
            patch("builtins.open") as opened,
        ):
            self.assertEqual(verifier._installed_home_resources(process, image), (None, None))
            opened.assert_not_called()

    # OpenAI-Codex_SourceCode04
    def test_home_resources_allow_individually_unavailable_metrics(self):
        fields = [b"S"] + [b"0"] * 21
        fields[11], fields[12], fields[21] = b"5", b"2", b"4"
        raw = b"777 (app) " + b" ".join(fields)

        def units(name):
            if name == "SC_CLK_TCK":
                raise OSError("unavailable")
            return 4096

        with (
            patch.object(verifier, "_require_running_image"),
            patch("builtins.open", return_value=io.BytesIO(raw)),
            patch.object(verifier.os, "sysconf", create=True, side_effect=units),
        ):
            self.assertEqual(verifier._installed_home_resources(Mock(pid=777), (1,)), (16384, None))
        self.assertEqual(
            verifier._installed_home_sample_line((12, 16384, None, None)),
            "INSTALLED_HOME_SAMPLE startup_ms=12 rss_bytes=16384 cpu_ms=unavailable close_ms=unavailable",
        )
        self.assertIsNone(verifier._sample_elapsed_ms(10, 9))
        self.assertIsNone(verifier._sample_elapsed_ms(None, 10))

    # OpenAI-Codex_SourceCode04
    def test_home_outer_resize_alone_does_not_prove_surface_response(self):
        process, window = Mock(pid=777), Mock()
        process.poll.return_value = None
        leaves = b"unchanged surface"
        events = deque()
        self.connection.pending_events = Mock(side_effect=lambda: len(events))
        self.connection.next_event = Mock(side_effect=events.popleft)
        window.configure.side_effect = lambda *, width, onerror: events.append(configure_notification(901, width))

        clock = HomeClock()
        image = (1,)
        widths = []

        def layout(process, image, connection, root, window_id, *, X, Xatom, client_list_atom, region):
            width = window.configure.call_args.kwargs["width"] if window.configure.called else 1400
            widths.append(width)
            return window, ((width, 800), leaves)

        with (
            patch.object(verifier, "time", clock),
            patch.object(verifier, "_installed_home_resources", return_value=(None, None)),
            # OpenAI-Codex_SourceCode02: keep this resize test on its own clock.
            patch.object(verifier, "_installed_home_idle_sample", return_value=(3000, None, None, None)),
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)),
            patch.object(verifier, "_read_home", autospec=True, side_effect=layout) as read_home,
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_resize_no_surface_response$"):
                verifier._check_installed_home(
                    Path("ShadowPlayer"), environment={}, image=image, connection=self.connection,
                    root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                )

        window.configure.assert_called_once_with(width=1240, onerror=ANY)
        self.connection.next_event.assert_called_once_with()
        self.assertEqual(widths[:2], [1400, 1400])
        self.assertTrue(widths[2:])
        self.assertTrue(all(width == 1240 for width in widths[2:]))
        self.assertEqual(read_home.call_args_list[:2], [
            call(process, image, self.connection, self.root, 901, X=X, Xatom=Xatom,
                 client_list_atom=CLIENT_LIST, region=None),
        ] * 2)
        self.assertEqual(read_home.call_args_list[2:], [
            call(process, image, self.connection, self.root, 901, X=X, Xatom=Xatom,
                 client_list_atom=CLIENT_LIST, region=(1240, 800)),
        ] * (len(widths) - 2))
        self.assertAlmostEqual(clock.now, 6.1)
        close.assert_not_called()
        stop.assert_called_once_with(process)


    def test_resize_rejects_stale_synthetic_and_foreign_notifications(self):
        window = Mock()
        before = b"before"
        after = b"after"
        # Even a matching real event from before the request must not count.
        events = deque([configure_notification(901, 1240)])
        self.connection.pending_events = Mock(side_effect=lambda: len(events))
        self.connection.next_event = Mock(side_effect=events.popleft)
        window.configure.side_effect = lambda *, width, onerror: events.extend((
            configure_notification(902, width),
            configure_notification(901, width, synthetic=True),
            configure_notification(901, width, height=799),
        ))
        with patch.object(verifier, "time", HomeClock()):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_resize_not_observed$"):
                verifier._resize_home(
                    self.connection, lambda: (window, ((1240, 800), after)),
                    901, window, (1240, 800), before, X=X,
                )
        window.configure.assert_called_once_with(width=1240, onerror=ANY)
        self.assertEqual(self.connection.next_event.call_count, 4)

    def test_one_transient_surface_change_does_not_prove_resize_response(self):
        window = Mock()
        before = b"before"
        after = b"after"
        observations = [(window, ((1240, 800), after))]
        events = deque()
        self.connection.pending_events = Mock(side_effect=lambda: len(events))
        self.connection.next_event = Mock(side_effect=events.popleft)
        window.configure.side_effect = lambda *, width, onerror: events.append(configure_notification(901, width))

        def layout():
            return observations.pop() if observations else (window, ((1240, 800), before))

        with patch.object(verifier, "time", HomeClock()):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_resize_no_surface_response$"):
                verifier._resize_home(self.connection, layout, 901, window, (1240, 800), before, X=X)
        window.configure.assert_called_once_with(width=1240, onerror=ANY)

    def test_empty_home_never_receives_a_resize_or_a_close_request(self):
        process, window = Mock(pid=777), Mock()
        process.poll.return_value = None
        with (
            patch.object(verifier, "time", HomeClock()),
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)),
            patch.object(verifier, "_read_home", return_value=(window, None)),
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_empty_content$"):
                verifier._check_installed_home(
                    Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                    root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                )
            window.configure.assert_not_called()
            window.change_attributes.assert_not_called()
            close.assert_not_called()
            stop.assert_called_once_with(process)


class InstalledLinuxProfileTests(unittest.TestCase):
    """Keep the two startup cases and original fixture independent. OpenAI-Codex_SourceCode05."""

    def test_seed_rejects_existing_profile_data_without_opening_any_file(self):
        entries = MagicMock()
        entries.__enter__.return_value = iter((SimpleNamespace(name="already-present"),))
        documents = {name: {} for name in verifier.PROFILE_FILENAMES}
        with (
            patch.object(verifier, "_private_profile_directory", return_value=True),
            patch.object(verifier.os, "scandir", return_value=entries),
            patch.object(verifier.os, "open") as write,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^returning_settings_not_empty$"):
                verifier._seed_returning_settings(Path("profile"), documents)
            write.assert_not_called()

    def test_first_run_requires_both_settings_to_stay_absent(self):
        for name in verifier.PROFILE_FILENAMES:
            with (
                self.subTest(name=name),
                patch.object(verifier, "_profile_settings", return_value=Path("settings")),
                patch.object(Path, "lstat", autospec=True) as stat_path,
            ):
                def details(path):
                    if path.name == name:
                        return object()
                    raise FileNotFoundError
                stat_path.side_effect = details
                with self.assertRaisesRegex(verifier.AcceptanceFailure, "^first_run_settings_written$"):
                    verifier._require_no_first_run_settings({})

    # OpenAI-Codex_SourceCode04
    def test_home_sample_is_printed_only_after_all_checks_succeed(self):
        executable = Path(__file__)
        connection = Mock()
        profile = {"HOME": "synthetic-profile"}
        settings = Path("profile") / "config" / "ShadowPlayer"
        for failure in (False, True):
            with self.subTest(failure=failure):
                stdout, stderr = io.StringIO(), io.StringIO()
                with (
                    patch.dict(verifier.os.environ, {"RUNNER_TEMP": "hosted-temp"}),
                    patch.object(verifier, "_preflight",
                                 return_value=(executable, executable, None, "commit", ":42", profile)),
                    patch.object(verifier, "_fixture_document", return_value="fixture"),
                    patch.object(verifier, "_image_identity", return_value=(1,)),
                    patch.object(verifier, "_require_no_first_run_settings"),
                    patch.object(verifier, "_expect_self_check"),
                    patch.object(verifier, "_x11_connection",
                                 return_value=(connection, object(), X, Xatom, None, CLIENT_LIST)),
                    patch.object(verifier, "_check_gui_window"),
                    patch.object(verifier, "_check_practice_child"),
                    patch.object(verifier, "_new_returning_profile",
                                 return_value=(profile, settings, verifier.PROFILE_FILENAMES, ("original",))),
                    patch.object(verifier, "_check_installed_home", return_value=(12, 4096, None, 7, (3000, 0, 4096, 4096))),
                    patch.object(verifier, "_returning_settings_snapshot",
                                 return_value=("changed",) if failure else ("original",)),
                    redirect_stdout(stdout),
                    redirect_stderr(stderr),
                ):
                    self.assertEqual(verifier.main(["--executable", str(executable)]), int(failure))
                if failure:
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertNotIn("INSTALLED_HOME_SAMPLE", stderr.getvalue())
                else:
                    self.assertEqual(stdout.getvalue().splitlines(), [
                        "LINUX_INSTALLED_HOME_OK",
                        "INSTALLED_HOME_SAMPLE startup_ms=12 rss_bytes=4096 cpu_ms=unavailable close_ms=7",
                        "INSTALLED_HOME_IDLE_SAMPLE elapsed_ms=3000 cpu_delta_ms=0 rss_start_bytes=4096 rss_end_bytes=4096",
                        "LINUX_INSTALL_QA_OK",
                    ])
                    self.assertEqual(stderr.getvalue(), "")

    def test_changed_returning_settings_prevent_the_success_marker(self):
        executable = Path(__file__).resolve()
        connection = Mock()
        returning = {"HOME": "returning-fixture"}
        first = {"HOME": "first-run-fixture"}
        settings = Path("profile") / "config" / "ShadowPlayer"
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.dict(verifier.os.environ, {"RUNNER_TEMP": "hosted-temp"}),
            patch.object(verifier, "_preflight", return_value=(executable, executable, None, "commit", ":42", first)),
            patch.object(verifier, "_fixture_document", return_value="original-learning-fixture"),
            patch.object(verifier, "_image_identity", return_value=(1,)),
            patch.object(verifier, "_require_no_first_run_settings"),
            patch.object(verifier, "_expect_self_check"),
            patch.object(verifier, "_x11_connection", return_value=(connection, object(), X, Xatom, None, CLIENT_LIST)),
            patch.object(verifier, "_check_gui_window") as notice,
            patch.object(verifier, "_check_practice_child"),
            patch.object(verifier, "_new_returning_profile",
                         return_value=(returning, settings, verifier.PROFILE_FILENAMES, ("original",))),
            patch.object(verifier, "_check_installed_home") as home,
            patch.object(verifier, "_returning_settings_snapshot", return_value=("changed",)),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            self.assertEqual(verifier.main(["--executable", str(executable)]), 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertNotIn("INSTALLED_HOME_SAMPLE", stderr.getvalue())
        self.assertEqual(stderr.getvalue(), "LINUX_INSTALL_QA_FAIL:returning_settings_changed\n")
        self.assertIs(notice.call_args.kwargs["environment"], first)
        self.assertIs(home.call_args.kwargs["environment"], returning)
        self.assertEqual(notice.call_args.args, home.call_args.args)
        connection.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
