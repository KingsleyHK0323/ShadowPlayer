"""Regress the installed Linux verifier with an in-memory X11 display."""

# OpenAI-Codex_SourceCode01

from array import array
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch


_spec = importlib.util.spec_from_file_location(
    "installed_linux_verifier_for_tests", Path(__file__).with_name("verify_linux_install.py"),
)
verifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verifier)

X = SimpleNamespace(AnyPropertyType=0, IsViewable=2, CurrentTime=0, NoEventMask=0)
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
            (ATOMS["_NET_WM_PID"], Xatom.CARDINAL): SimpleNamespace(value=array("I", [777])),
            (ATOMS["_NET_WM_NAME"], ATOMS["UTF8_STRING"]): SimpleNamespace(
                value=" — ".join(verifier.EXPECTED_NOTICE_TITLE_PARTS).encode("utf-8"),
            ),
            (ATOMS["WM_PROTOCOLS"], Xatom.ATOM): SimpleNamespace(
                value=array("I", [ATOMS["WM_DELETE_WINDOW"]]),
            ),
        }
        window = Mock()
        window.get_full_property.side_effect = lambda atom, kind: properties[(atom, kind)]
        window.get_attributes.return_value = SimpleNamespace(map_state=X.IsViewable)
        other = Mock()
        other.get_full_property.return_value = SimpleNamespace(value=array("I", [778]))
        self.connection.create_resource_object.side_effect = lambda kind, xid: {
            900: other, 901: window,
        }[xid]
        self.root.get_full_property.side_effect = [window_list(900, 901), window_list()]
        xevent = SimpleNamespace(ClientMessage=Mock())

        def exit_after_wm_delete(*, timeout):
            window.send_event.assert_called_once()
            process.poll.return_value = 0
            return 0

        process.wait.side_effect = exit_after_wm_delete
        with patch.object(verifier.subprocess, "Popen", return_value=process):
            verifier._check_gui_window(
                Path("ShadowPlayer"), environment={}, connection=self.connection,
                root=self.root, X=X, Xatom=Xatom, xevent=xevent, client_list_atom=CLIENT_LIST,
            )

        other.send_event.assert_not_called()
        xevent.ClientMessage.assert_called_once_with(
            window=window, client_type=ATOMS["WM_PROTOCOLS"],
            data=(32, [ATOMS["WM_DELETE_WINDOW"], X.CurrentTime, 0, 0, 0]),
        )
        window.send_event.assert_called_once_with(
            xevent.ClientMessage.return_value, event_mask=X.NoEventMask, propagate=False,
        )
        self.connection.flush.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=5.0)
        self.assertEqual(self.root.get_full_property.call_args_list, [
            call(CLIENT_LIST, Xatom.WINDOW), call(CLIENT_LIST, Xatom.WINDOW),
        ])


if __name__ == "__main__":
    unittest.main()
