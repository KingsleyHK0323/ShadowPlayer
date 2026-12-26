"""Regress the installed Linux verifier with an in-memory X11 display."""

# OpenAI-Codex_SourceCode01

from array import array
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

X = SimpleNamespace(AnyPropertyType=0, IsViewable=2, InputOutput=1, CurrentTime=0, NoEventMask=0)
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

        def exit_after_wm_delete(*_args, **_kwargs):
            process.poll.return_value = 0

        window.send_event.side_effect = exit_after_wm_delete
        with (
            patch.object(verifier.subprocess, "Popen", return_value=process),
            patch.object(verifier, "_require_running_image") as identity,
            patch.object(verifier, "_require_no_first_run_settings") as settings,
        ):
            verifier._check_gui_window(
                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                root=self.root, X=X, Xatom=Xatom, xevent=xevent, client_list_atom=CLIENT_LIST,
            )

        self.assertEqual(settings.call_args_list, [call({}), call({})])
        self.assertEqual(identity.call_args_list, [call(process, (1,)), call(process, (1,))])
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

    def test_notice_cancellation_rejects_an_owned_main_window(self):
        process = Mock(pid=777)
        process.poll.return_value = None
        notice, home = Mock(), Mock()
        with (
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, notice)),
            patch.object(verifier, "_require_running_image"),
            patch.object(verifier, "_require_no_first_run_settings"),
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

    def test_layout_counts_only_visible_in_bounds_leaf_controls(self):
        def node(window_id, rect, *, children=(), mapped=True, window_class=1):
            left, top, width, height = rect
            return SimpleNamespace(
                id=window_id,
                get_geometry=lambda: SimpleNamespace(x=left, y=top, width=width, height=height, border_width=0),
                get_attributes=lambda: SimpleNamespace(
                    map_state=X.IsViewable if mapped else 0, win_class=window_class,
                ),
                query_tree=lambda: SimpleNamespace(children=children),
            )

        label = node(3, (10, 20, 20, 12))
        button = node(4, (40, 30, 28, 16))
        hidden = node(5, (20, 20, 40, 40), mapped=False)
        outside = node(6, (200, 20, 40, 40))
        input_only = node(7, (10, 10, 40, 40), window_class=2)
        inner = node(2, (3, 4, 100, 100), children=(label, button, hidden, outside, input_only))
        client = node(1, (0, 0, 200, 100), children=(inner,))
        self.assertEqual(verifier._home_layout(client, X=X), (200, {
            3: (13, 24, 20, 12), 4: (43, 34, 28, 16),
        }))
        self.assertEqual(verifier._home_layout(node(1, (0, 0, 200, 100)), X=X), (200, {}))

    def test_home_closes_only_after_two_control_layout_responses(self):
        process, window = Mock(pid=777), Mock()
        process.poll.side_effect = [0]
        first = {19: (20, 100, 80, 20), 20: (100, 100, 80, 20)}
        smaller = {19: (20, 100, 50, 20), 20: (70, 100, 50, 20)}
        layouts = [(window, (1400, first)), (window, (1240, smaller)),
                   (window, (1400, first)), (window, (1400, first))]
        with (
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)) as wait,
            patch.object(verifier, "_read_home", side_effect=layouts) as read_home,
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_wait_for_exit") as exited,
            patch.object(verifier, "_wait_window_removed") as removed,
            patch.object(verifier, "_installed_clients", return_value=[]),
        ):
            verifier._check_installed_home(
                Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
            )
        self.assertEqual(wait.call_args.kwargs["title"], "ShadowPlayer")
        self.assertEqual(window.configure.call_args_list, [
            call(width=1240, onerror=ANY), call(width=1400, onerror=ANY),
        ])
        self.assertEqual(read_home.call_count, 4)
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

    def test_home_outer_resize_alone_does_not_prove_control_response(self):
        process, window = Mock(pid=777), Mock()
        process.poll.return_value = None
        leaves = {19: (20, 100, 80, 20), 20: (100, 100, 80, 20)}
        clock = SimpleNamespace(monotonic=Mock(side_effect=[0.0, 1.0, 1.0, 7.0]), sleep=Mock())
        with (
            patch.object(verifier, "time", clock),
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)),
            patch.object(verifier, "_read_home", side_effect=[(window, (1400, leaves)), (window, (1240, leaves))]),
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_resize_no_control_response$"):
                verifier._check_installed_home(
                    Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                    root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                )
            close.assert_not_called()
            stop.assert_called_once_with(process)


    def test_empty_home_never_receives_a_resize_or_a_close_request(self):
        process, window = Mock(pid=777), Mock()
        process.poll.return_value = None
        clock = SimpleNamespace(monotonic=Mock(side_effect=[0.0, 5.0]), sleep=Mock())
        with (
            patch.object(verifier, "time", clock),
            patch.object(verifier, "_start_installed_app", return_value=process),
            patch.object(verifier, "_wait_installed_client", return_value=(901, window)),
            patch.object(verifier, "_read_home", return_value=(window, (1400, {}))),
            patch.object(verifier, "_request_close") as close,
            patch.object(verifier, "_stop_direct_process") as stop,
        ):
            with self.assertRaisesRegex(verifier.AcceptanceFailure, "^home_empty_content$"):
                verifier._check_installed_home(
                    Path("ShadowPlayer"), environment={}, image=(1,), connection=self.connection,
                    root=self.root, X=X, Xatom=Xatom, xevent=None, client_list_atom=CLIENT_LIST,
                )
            window.configure.assert_not_called()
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
        self.assertEqual(stderr.getvalue(), "LINUX_INSTALL_QA_FAIL:returning_settings_changed\n")
        self.assertIs(notice.call_args.kwargs["environment"], first)
        self.assertIs(home.call_args.kwargs["environment"], returning)
        self.assertEqual(notice.call_args.args, home.call_args.args)
        connection.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
