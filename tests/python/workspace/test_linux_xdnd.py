"""Synthetic Xdnd protocol and lifecycle checks. OpenAI-Codex_LinuxData."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.workspace import linux_xdnd
from shadowplayer_worker.workspace import learning_workspace_drop


class _Wire:
    def __init__(self):
        self.messages = []
        self.conversions = []
        self.paths = []
        self.errors = []
        self.accept = True

    def send(self, recipient, kind, data):
        self.messages.append((recipient, kind, tuple(data)))

    def convert(self, selection, target, property_atom, timestamp):
        self.conversions.append((selection, target, property_atom, timestamp))

    def dispatch(self, paths):
        self.paths.append(tuple(paths))
        return self.accept


class XdndProtocolTests(unittest.TestCase):
    def setUp(self):
        self.wire = _Wire()
        self.protocol = linux_xdnd._XdndProtocol(
            target_window=90, xdnd_status=10, xdnd_finished=11,
            xdnd_selection=12, uri_list_atom=13, copy_action_atom=14,
            send_message=self.wire.send, convert_selection=self.wire.convert,
            dispatch_paths=self.wire.dispatch, report_error=self.wire.errors.append,
        )

    def test_copy_drop_reads_only_xdnd_selection_and_dispatches_local_uris(self):
        self.assertTrue(self.protocol.enter(42, 5, (13,)))
        self.assertTrue(self.protocol.position(42, 14))
        self.assertEqual(self.wire.messages[-1], (42, 10, (90, 1, 0, 0, 14)))
        self.assertTrue(self.protocol.drop(42, 77))
        self.assertEqual(self.wire.conversions, [(12, 13, 12, 77)])
        payload = b"# local selection\r\nfile:///tmp/learning%20one.zip\r\n"
        self.assertTrue(self.protocol.selection_notify(12, 13, 12, payload))
        self.assertEqual(self.wire.paths, [(PurePosixPath("/tmp/learning one.zip"),)])
        self.assertEqual(self.wire.messages[-1], (42, 11, (90, 1, 14, 0, 0)))

    def test_clipboard_types_remote_uris_and_stale_sources_are_rejected(self):
        self.assertFalse(self.protocol.enter(42, 2, (13,)))
        self.assertFalse(self.protocol.enter(42, 5, (91,)))
        self.assertFalse(self.protocol.position(42, 14))
        self.assertFalse(self.protocol.drop(42, 77))
        self.assertEqual(self.wire.conversions, [])

        self.assertTrue(self.protocol.enter(42, 5, (13,)))
        self.assertFalse(self.protocol.position(43, 14))
        self.assertFalse(self.protocol.position(42, 15))
        self.assertFalse(self.protocol.drop(42, 77))
        self.assertEqual(self.wire.conversions, [])

        self.assertTrue(self.protocol.position(42, 14))
        self.assertTrue(self.protocol.drop(42, 77))
        self.assertFalse(self.protocol.selection_notify(
            12, 13, 12, b"file://remote.invalid/tmp/secret.zip\r\n",
        ))
        self.assertEqual(self.wire.paths, [])
        self.assertTrue(self.wire.errors)
        self.assertEqual(self.wire.messages[-1], (42, 11, (90, 0, 0, 0, 0)))

    def test_explicit_import_cancellation_is_reported_as_not_accepted(self):
        self.wire.accept = False
        self.assertTrue(self.protocol.enter(42, 5, (13,)))
        self.assertTrue(self.protocol.position(42, 14))
        self.assertTrue(self.protocol.drop(42, 77))
        self.assertFalse(self.protocol.selection_notify(
            12, 13, 12, b"file:///tmp/learning.zip\r\n",
        ))
        self.assertEqual(self.wire.messages[-1], (42, 11, (90, 0, 0, 0, 0)))

    def test_move_proposal_is_changed_to_copy_only_when_source_offers_copy(self):
        self.assertTrue(self.protocol.enter(42, 5, (13,), (14,)))
        self.assertTrue(self.protocol.position(42, 15))
        self.assertEqual(self.wire.messages[-1], (42, 10, (90, 1, 0, 0, 14)))
        self.assertTrue(self.protocol.drop(42, 77))
        self.assertTrue(self.protocol.selection_notify(
            12, 13, 12, b"file:///tmp/copied.zip\r\n",
        ))

        self.assertTrue(self.protocol.enter(42, 5, (13,)))
        self.assertFalse(self.protocol.position(42, 15))
        self.assertFalse(self.protocol.drop(42, 77))

    def test_uri_parser_bounds_and_rejects_nonlocal_or_malformed_data(self):
        for payload in (
            b"https://example.invalid/archive.zip\r\n",
            b"file://remote.invalid/tmp/archive.zip\r\n",
            b"file:relative.zip\r\n",
            b"file:///tmp/bad%2.zip\r\n",
            b"file:///tmp/archive.zip?query=1\r\n",
            b"file:///tmp/archive.zip\x00\r\n",
            b"x" * (linux_xdnd._MAX_URI_LIST_BYTES + 1),
        ):
            with self.subTest(payload=payload[:32]), self.assertRaises(ValueError):
                linux_xdnd.file_uri_list_to_paths(payload)
        many = b"".join(b"file:///tmp/item.zip\r\n" for _ in range(linux_xdnd._MAX_URI_COUNT + 1))
        with self.assertRaisesRegex(ValueError, "too many paths"):
            linux_xdnd.file_uri_list_to_paths(many)

    def test_client_message_requires_an_exact_bounded_32_bit_payload(self):
        event = SimpleNamespace(data=(32, [1, 2, 3, 4, 5]))
        self.assertEqual(linux_xdnd.LinuxXdndTarget._data32(event), (1, 2, 3, 4, 5))
        for data in ((8, b"bad"), (32, [1, 2, 3, 4]), (32, [1, 2, 3, 4, True]), (32, [1, 2, 3, 4, -1])):
            with self.subTest(data=data):
                self.assertIsNone(linux_xdnd.LinuxXdndTarget._data32(SimpleNamespace(data=data)))


class _FakeWidget:
    def __init__(self):
        self.bindings = []
        self.callbacks = {}
        self.cancelled = []
        self.width = 300
        self.height = 160
        self.mapped = False

    def bind(self, event, callback, add=None):
        self.bindings.append((event, add))

    def after(self, delay, callback):
        token = f"after-{len(self.callbacks) + 1}"
        self.callbacks[token] = (delay, callback)
        return token

    def after_cancel(self, token):
        self.cancelled.append(token)
        self.callbacks.pop(token, None)

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height

    def winfo_ismapped(self):
        return self.mapped


class _FakeLinuxApi:
    def __init__(self):
        self.polls = 0
        self.configures = 0
        self.closed = 0

    def poll(self):
        self.polls += 1

    def configure(self):
        self.configures += 1

    def close(self):
        self.closed += 1


class _FailingBackend:
    window_id = 90

    def __init__(self):
        self.closed = 0

    def intern_atom(self, _name):
        raise OSError("synthetic X11 atom failure")

    def close(self):
        self.closed += 1


class _FakeXdndBackend:
    window_id = 90

    def __init__(self):
        self.names = {}
        self.closed = 0

    def intern_atom(self, name):
        self.names.setdefault(name, len(self.names) + 10)
        return self.names[name]

    def advertise(self, *_args):
        pass

    def configure(self, *_args):
        pass

    def send_message(self, *_args):
        pass

    def convert_selection(self, *_args):
        pass

    def close(self):
        self.closed += 1


class XdndLifecycleTests(unittest.TestCase):
    def test_partial_target_setup_closes_backend(self):
        backend = _FailingBackend()
        with self.assertRaisesRegex(OSError, "synthetic X11 atom failure"):
            linux_xdnd.LinuxXdndTarget(_FakeWidget(), lambda _paths: True, backend=backend)
        self.assertEqual(backend.closed, 1)

    def test_native_dispatch_uses_posix_path_only_on_linux(self):
        received = []
        target = linux_xdnd.LinuxXdndTarget(
            _FakeWidget(), lambda paths: received.append(paths) or True,
            backend=_FakeXdndBackend(),
        )
        uri_atom = target._atoms["text/uri-list"]
        target._state.enter(42, 5, (uri_atom,))
        self.assertTrue(target._state.position(42, target._atoms["XdndActionCopy"]))
        self.assertTrue(target._state.drop(42, 77))
        self.assertTrue(target._state.selection_notify(
            target._atoms["XdndSelection"], uri_atom, target._atoms["XdndSelection"],
            b"file:///tmp/learning%20one.zip\r\n",
        ))
        expected = Path if sys.platform.startswith("linux") else PurePosixPath
        self.assertIsInstance(received[0][0], expected)
        self.assertEqual(received[0][0].as_posix(), "/tmp/learning one.zip")


class NativeDropLifecycleTests(unittest.TestCase):
    def test_linux_target_is_lazy_bounded_and_closes_on_widget_destroy(self):
        widget = _FakeWidget()
        api = _FakeLinuxApi()
        errors = []
        target = learning_workspace_drop.NativeFileDropTarget(
            widget, lambda _paths: None, on_error=errors.append,
            platform="linux", linux_api=api,
        )
        self.assertEqual([event for event, _add in widget.bindings], ["<Map>", "<Configure>", "<Destroy>"])
        self.assertFalse(target.available)
        target._on_map()
        self.assertTrue(target.available)
        self.assertEqual(api.polls, 1)
        self.assertIn(25, [delay for delay, _callback in widget.callbacks.values()])
        target._on_configure()
        self.assertEqual(api.configures, 1)
        after_id = target._linux_after
        target._on_destroy(SimpleNamespace(widget=widget))
        self.assertTrue(target._destroyed)
        self.assertFalse(target.available)
        self.assertEqual(api.closed, 1)
        self.assertIn(after_id, widget.cancelled)

    def test_already_mapped_linux_widget_attaches_drop_target_immediately(self):
        widget = _FakeWidget()
        widget.mapped = True
        api = _FakeLinuxApi()
        target = learning_workspace_drop.NativeFileDropTarget(
            widget, lambda _paths: None, platform="linux", linux_api=api,
        )
        self.assertTrue(target.available)
        self.assertEqual(api.polls, 1)
        self.assertIsNotNone(target._linux_after)
        target.detach()
        self.assertEqual(api.closed, 1)

    def test_linux_drop_dispatch_still_requires_an_absolute_path(self):
        widget = _FakeWidget()
        api = _FakeLinuxApi()
        dispatched = []
        errors = []
        target = learning_workspace_drop.NativeFileDropTarget(
            widget, dispatched.append, on_error=errors.append,
            platform="linux", linux_api=api,
        )
        self.assertFalse(target.dispatch(("relative.zip",)))
        self.assertEqual(dispatched, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("Drop rejected", errors[0])

    def test_linux_drop_error_does_not_expose_path_or_exception_text(self):
        widget = _FakeWidget()
        api = _FakeLinuxApi()
        errors = []
        private_path = str(Path.cwd() / "synthetic-private-path.zip")

        def fail_after_validation(_paths):
            raise OSError(f"cannot open {private_path}")

        target = learning_workspace_drop.NativeFileDropTarget(
            widget, fail_after_validation, on_error=errors.append,
            platform="linux", linux_api=api,
        )
        with patch.object(learning_workspace_drop, "require_local_path"):
            self.assertFalse(target.dispatch((private_path,)))

        self.assertEqual(errors, ["Drop rejected; no workspace files were changed."])


# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore
