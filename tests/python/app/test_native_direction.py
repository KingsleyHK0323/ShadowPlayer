"""Synthetic one-shot gate checks. OpenAI-Codex_DirectionGate.

No real windows, foreground changes or input are used.
"""

from dataclasses import replace
import io
from types import SimpleNamespace
import unittest
from unittest import mock

from shadowplayer_worker.app import native_direction as direction_module
from shadowplayer_worker.app.native_direction import _context, dispatch_direction
from shadowplayer_worker.app.native_monitor import _Authorization
from shadowplayer_worker.devices.window_action import Direction, WindowIdentitySnapshot
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry


def target(size=(480, 300), **changes):
    monitor = MonitorGeometry(1, (0, 0, 1920, 1080), True)
    geometry = make_window_geometry(
        size, (100, 100), (100 + size[0], 100 + size[1]), 96, 1,
        (0, 0, 1920, 1080), (monitor,),
    )
    values = dict(handle=300, pid=200, thread=201, title="Synthetic target",
                  kind="SyntheticWindow", size=size, geometry=geometry)
    values.update(changes)
    return SimpleNamespace(**values)


class FakePort:
    def __init__(self, selected):
        self.target = WindowIdentitySnapshot.from_selected_target(selected)
        self.application_foreground = True
        self.target_foreground = False
        self.focus_allowed = True
        self.uncovered = True
        self.posts = []
        self.focus_calls = 0
        self.down_result = True
        self.up_result = True
        self.after_focus = None
        self.after_down = None

    def _application_is_foreground(self, pid):
        return pid == 100 and self.application_foreground

    def _target_is_current(self, expected):
        return self.target == expected

    def _target_scope_is_uncovered(self, expected, rect):
        return self.target == expected and self.uncovered

    def _request_target_foreground(self, expected):
        self.focus_calls += 1
        if not self.focus_allowed or self.target != expected:
            return False
        self.application_foreground = False
        self.target_foreground = True
        if self.after_focus:
            self.after_focus()
        return True

    def _target_is_foreground(self, expected):
        return self.target_foreground and self.target == expected

    def _post_direction(self, expected, direction, pressed):
        self.posts.append((expected, direction, pressed))
        if pressed and self.after_down:
            self.after_down()
        return self.down_result if pressed else self.up_result


class DirectionDispatchTests(unittest.TestCase):
    def setUp(self):
        self.now = 105.0
        self.target = target()
        self.auth = _Authorization(self.target, target(pid=100, handle=101),
                                   (20, 30, 420, 280), ((5, 6, 25, 26),),
                                   400, 250, "Synthetic")
        self.foreground = self.auth.foreground
        self.backend = SimpleNamespace(foreground_target=lambda: self.foreground)
        self.real_checkpoint = direction_module._direction_checkpoint
        self.checkpoint = mock.patch.object(direction_module, "_direction_checkpoint", return_value=True).start()
        self.port = FakePort(self.target)
        self.factory = mock.Mock(return_value=self.port)
        self.addCleanup(mock.patch.stopall)
        self.getpid = mock.patch("shadowplayer_worker.app.native_direction.os.getpid",
                                 return_value=999).start()
        self.getppid = mock.patch("shadowplayer_worker.app.native_direction.os.getppid",
                                  return_value=100).start()

    def dispatch(self, **changes):
        values = dict(frame_id=12, captured_at=100.0, direction="left",
                      clock=lambda: self.now, adapter_factory=self.factory)
        values.update(changes)
        return dispatch_direction(self.backend, self.auth, **values)

    def test_one_confirmed_pair_and_client_coordinate_masks(self):
        context = _context(self.auth, 12, 100.0, "left", 100)
        self.assertEqual(context.source_rect, (20, 30, 420, 280))
        self.assertEqual(context.masks, ((25, 36, 45, 56),))
        self.assertEqual(self.dispatch(), "queued")
        # The parent is checked initially and again through the commit boundary.
        self.assertGreaterEqual(self.getppid.call_count, 2)
        self.assertTrue(all(call == mock.call() for call in self.getppid.call_args_list))
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus"), mock.call("press")])
        self.factory.assert_called_once()
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual([(direction, down) for _, direction, down in self.port.posts],
                         [(Direction.LEFT, True), (Direction.LEFT, False)])
        self.assertTrue(all(identity == context.target for identity, _, _ in self.port.posts))

    def test_invalid_identity_scope_time_and_direction_never_dispatch(self):
        for change in (
            {"frame_id": True}, {"frame_id": 0}, {"frame_id": 2**53},
            {"captured_at": 106.0}, {"captured_at": 95.0},
            {"captured_at": float("nan")}, {"direction": "space"},
            {"direction": True}, {"parent_pid": 999}, {"parent_pid": 101},
        ):
            with self.subTest(change=change):
                self.assertEqual(self.dispatch(**change), "rejected")
        self.factory.assert_not_called()
        self.assertEqual(self.port.posts, [])
        self.auth = replace(self.auth, foreground=SimpleNamespace(pid=999))
        self.assertEqual(self.dispatch(), "rejected")
        self.auth = replace(self.auth, foreground=SimpleNamespace(pid=100),
                            target=target(pid=100))
        self.assertEqual(self.dispatch(), "rejected")
        self.auth = replace(self.auth, target=target(pid=999))
        self.assertEqual(self.dispatch(), "rejected")
        self.factory.assert_not_called()

    def test_masks_and_sizes_are_checked_before_adapter(self):
        for auth in (
            replace(self.auth, width=399),
            replace(self.auth, rect=(20, 30, 481, 280)),
            replace(self.auth, masks=((0, 0, 401, 10),)),
            replace(self.auth, masks=((0, 0, 400, 250),)),
            replace(self.auth, masks=((False, 0, 2, 2),)),
        ):
            with self.subTest(auth=auth):
                self.auth = auth
                self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.port.posts, [])

    def test_focus_target_and_occlusion_fail_closed(self):
        self.port.application_foreground = False
        self.assertEqual(self.dispatch(), "rejected")
        self.port.application_foreground = True
        self.port.focus_allowed = False
        self.assertEqual(self.dispatch(), "rejected")
        self.port.focus_allowed = True
        self.port.after_focus = lambda: setattr(
            self.port, "target", WindowIdentitySnapshot.from_selected_target(target((400, 300)))
        )
        self.assertEqual(self.dispatch(), "rejected")
        self.port.target = WindowIdentitySnapshot.from_selected_target(self.target)
        self.port.application_foreground = True
        self.port.after_focus = lambda: setattr(self.port, "uncovered", False)
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.port.posts, [])

    def test_expiry_during_focus_does_not_post(self):
        self.port.after_focus = lambda: setattr(self, "now", 111.0)
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.port.posts, [])

    def test_partial_or_exception_is_unknown_without_retry(self):
        self.port.up_result = False
        self.assertEqual(self.dispatch(), "unknown")
        self.assertEqual(len(self.port.posts), 2)
        self.assertEqual(self.port.focus_calls, 1)
        self.port = FakePort(self.target)
        self.factory.return_value = self.port
        self.port.after_down = lambda: setattr(
            self.port, "target", replace(self.port.target, title="Changed")
        )
        self.assertEqual(self.dispatch(), "unknown")
        self.assertEqual(len(self.port.posts), 1)
        self.port = FakePort(self.target)
        self.factory.return_value = self.port
        def fail():
            raise RuntimeError("synthetic failure")
        self.port.after_down = fail
        self.assertEqual(self.dispatch(), "unknown")
        self.assertEqual(len(self.port.posts), 1)

    def test_rejected_down_and_factory_failure_do_not_retry(self):
        self.port.down_result = False
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(len(self.port.posts), 1)
        self.factory.side_effect = RuntimeError("synthetic failure")
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.factory.call_count, 2)

    def test_checkpoints_stop_before_focus_or_press(self):
        self.checkpoint.side_effect = lambda stage: stage != "focus"
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posts, [])
        self.checkpoint.reset_mock()
        self.checkpoint.side_effect = lambda stage: stage != "press"
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(self.port.posts, [])
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus"), mock.call("press")])

    def test_same_pid_different_foreground_is_rejected(self):
        self.checkpoint.side_effect = lambda stage: setattr(
            self, "foreground", target(pid=100, handle=102)
        ) or True
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posts, [])
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus")])

    def test_parent_change_before_focus_is_rejected(self):
        def change_parent(stage):
            if stage == "focus":
                self.getppid.return_value = 101
            return True

        self.checkpoint.side_effect = change_parent
        self.assertEqual(self.dispatch(), "rejected")
        self.assertGreaterEqual(self.getppid.call_count, 2)
        self.assertEqual(self.port.focus_calls, 0)
        self.assertEqual(self.port.posts, [])
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus")])

    def test_parent_change_at_press_is_rejected_without_retry(self):
        checks_at_press = []

        def change_parent(stage):
            if stage == "press":
                checks_at_press.append(self.getppid.call_count)
                self.getppid.return_value = 101
            return True

        self.checkpoint.side_effect = change_parent
        self.assertEqual(self.dispatch(), "rejected")
        self.assertEqual(len(checks_at_press), 1)
        self.assertGreaterEqual(checks_at_press[0], 2)
        self.assertGreater(self.getppid.call_count, checks_at_press[0])
        self.assertEqual(self.port.focus_calls, 1)
        self.assertEqual(self.port.posts, [])
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus"), mock.call("press")])
        self.factory.assert_called_once()

    def test_focused_pair_is_queued_without_retry(self):
        context = _context(self.auth, 12, 100.0, "left", 100)
        self.assertEqual(self.dispatch(), "queued")
        self.assertTrue(self.port.target_foreground)
        self.assertEqual(self.port.posts, [(context.target, Direction.LEFT, True),
                                           (context.target, Direction.LEFT, False)])
        self.assertEqual(self.port.focus_calls, 1)
        self.factory.assert_called_once()
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus"), mock.call("press")])

    def test_release_remains_paired_after_committed_focus_loss(self):
        context = _context(self.auth, 12, 100.0, "left", 100)
        self.port.after_down = lambda: setattr(self.port, "target_foreground", False)
        self.assertEqual(self.dispatch(), "unknown")
        self.assertFalse(self.port.target_foreground)
        self.assertEqual(self.port.posts, [(context.target, Direction.LEFT, True),
                                           (context.target, Direction.LEFT, False)])
        self.assertEqual(self.port.focus_calls, 1)
        self.factory.assert_called_once()
        self.assertEqual(self.checkpoint.call_args_list, [mock.call("focus"), mock.call("press")])


    def test_checkpoint_fixed_lines_and_endpoint_errors(self):
        for stage in ("focus", "press"):
            for reply in (b"!sp-direction-go-v1\n", b"!sp-direction-stop-v1\n", b"bad\n", b""):
                reader, writer = io.BytesIO(reply), io.BytesIO()
                with mock.patch.object(direction_module.sys, "platform", "linux"), \
                     mock.patch.object(direction_module, "_checkpoint_pipes", return_value=(reader, writer, 77)), \
                     mock.patch.object(direction_module, "_wait_checkpoint_reply", return_value=True), \
                     mock.patch.object(direction_module, "_pipe_pending", return_value=0), \
                     mock.patch.object(direction_module.os, "get_blocking", return_value=True), \
                     mock.patch.object(direction_module.os, "set_blocking") as blocking:
                    self.assertEqual(self.real_checkpoint(stage), reply == b"!sp-direction-go-v1\n")
                    self.assertEqual(writer.getvalue(), direction_module._MARKERS[stage])
                    self.assertEqual(blocking.call_args_list, [mock.call(77, False), mock.call(77, True)])
        with mock.patch.object(direction_module, "_checkpoint_pipes", side_effect=OSError("synthetic")):
            self.assertFalse(self.real_checkpoint("focus"))
            self.assertFalse(self.real_checkpoint("other"))
        with mock.patch.object(direction_module, "_checkpoint_pipes",
                               return_value=(io.BytesIO(), io.BytesIO(), 77)), \
             mock.patch.object(direction_module, "_wait_checkpoint_reply", return_value=False):
            self.assertFalse(self.real_checkpoint("press"))

    def test_stop_is_consumed_and_trailing_bytes_are_rejected_on_both_platforms(self):
        go = b"!sp-direction-go-v1\n"
        stop = b"!sp-direction-stop-v1\n"
        for platform in ("win32", "linux"):
            for payload, accepted in ((stop, False), (go + b"junk", False), (go, True)):
                reader, writer = io.BytesIO(payload), io.BytesIO()
                pending = [len(payload), 0] if platform == "win32" else [0]
                with self.subTest(platform=platform, payload=payload), \
                     mock.patch.object(direction_module.sys, "platform", platform), \
                     mock.patch.object(direction_module, "_checkpoint_pipes", return_value=(reader, writer, 77)), \
                     mock.patch.object(direction_module, "_wait_checkpoint_reply", return_value=True), \
                     mock.patch.object(direction_module, "_pipe_pending", side_effect=pending), \
                     mock.patch.object(direction_module.os, "get_blocking", return_value=True), \
                     mock.patch.object(direction_module.os, "set_blocking") as blocking:
                    self.assertEqual(self.real_checkpoint("focus"), accepted)
                    self.assertEqual(reader.tell(), len(payload))
                    self.assertEqual(reader.read1(48), b"")
                    self.assertEqual(writer.getvalue(), b"!sp-direction-focus-v1\n")
                    if platform == "win32":
                        blocking.assert_not_called()
                    else:
                        self.assertEqual(blocking.call_args_list, [mock.call(77, False), mock.call(77, True)])

    def test_windows_checkpoint_reads_once_without_changing_pipe_mode(self):
        class SingleRead(io.BytesIO):
            def read(self, *args):
                raise AssertionError("Buffered read must not be used.")

            def read1(self, size):
                self.assert_size = size
                return super().read1(size)

        go = b"!sp-direction-go-v1\n"
        for reply, pending, accepted in (
            (go, [len(go), 0], True),
            (go[:-1], [len(go)], False),
            (go + b"x", [len(go)], False),
            (go, [len(go) + 1], False),
            (go, [len(go), 1], False),
            (b"!sp-direction-stop-v1\n", [len(go) + 3], False),
        ):
            with self.subTest(reply=reply, pending=pending):
                reader, writer = SingleRead(reply), io.BytesIO()
                with mock.patch.object(direction_module.sys, "platform", "win32"), \
                     mock.patch.object(direction_module, "_checkpoint_pipes", return_value=(reader, writer, 77)), \
                     mock.patch.object(direction_module, "_wait_checkpoint_reply", return_value=True), \
                     mock.patch.object(direction_module, "_pipe_pending", side_effect=pending), \
                     mock.patch.object(direction_module.os, "set_blocking", side_effect=AssertionError) as blocking:
                    self.assertEqual(self.real_checkpoint("press"), accepted)
                    blocking.assert_not_called()
                    self.assertEqual(writer.getvalue(), b"!sp-direction-press-v1\n")
        reader, writer = SingleRead(go), io.BytesIO()
        with mock.patch.object(direction_module.sys, "platform", "win32"), \
             mock.patch.object(direction_module, "_checkpoint_pipes", return_value=(reader, writer, 77)), \
             mock.patch.object(direction_module, "_wait_checkpoint_reply", return_value=True), \
             mock.patch.object(direction_module, "_pipe_pending", side_effect=OSError("synthetic")), \
             mock.patch.object(direction_module.os, "set_blocking") as blocking:
            self.assertFalse(self.real_checkpoint("focus"))
            blocking.assert_not_called()

    def test_pipe_validation_rejects_tty_files_and_named_fifos(self):
        reader = SimpleNamespace(fileno=lambda: 77)
        writer = SimpleNamespace(fileno=lambda: 78)
        with mock.patch.object(direction_module.sys, "stdin", SimpleNamespace(buffer=reader)), \
             mock.patch.object(direction_module.sys, "stdout", SimpleNamespace(buffer=writer)), \
             mock.patch.object(direction_module.sys, "platform", "linux"), \
             mock.patch.object(direction_module.os, "isatty", return_value=False) as tty, \
             mock.patch.object(direction_module.os, "fstat") as info, \
             mock.patch.object(direction_module.os, "readlink") as link:
            info.return_value = SimpleNamespace(st_mode=direction_module.stat.S_IFIFO)
            link.return_value = "pipe:[123]"
            self.assertEqual(direction_module._checkpoint_pipes(), (reader, writer, 77))
            tty.return_value = True
            with self.assertRaises(ValueError):
                direction_module._checkpoint_pipes()
            tty.return_value = False
            info.return_value = SimpleNamespace(st_mode=direction_module.stat.S_IFREG)
            with self.assertRaises(ValueError):
                direction_module._checkpoint_pipes()
            info.return_value = SimpleNamespace(st_mode=direction_module.stat.S_IFIFO)
            link.return_value = "/synthetic/named-fifo"
            with self.assertRaises(ValueError):
                direction_module._checkpoint_pipes()


    def test_windows_pipe_checks_only_the_opposite_endpoint(self):
        import ctypes

        def check(flags, *, instances=1, file_type=3, handle=123, peer=100, query_ok=True,
                  info_ok=True):
            def info(_handle, flag_ptr, _out_size, _in_size, count_ptr):
                flag_ptr._obj.value = flags
                count_ptr._obj.value = instances
                return info_ok

            def peer_id(_handle, pid_ptr):
                pid_ptr._obj.value = peer
                return query_ok

            kernel = SimpleNamespace(
                GetFileType=mock.Mock(return_value=file_type),
                GetNamedPipeInfo=mock.Mock(side_effect=info),
                GetNamedPipeServerProcessId=mock.Mock(side_effect=peer_id),
                GetNamedPipeClientProcessId=mock.Mock(side_effect=peer_id),
            )
            crt = SimpleNamespace(get_osfhandle=mock.Mock(return_value=handle))
            with mock.patch.dict(direction_module.sys.modules, {"msvcrt": crt}), \
                 mock.patch.object(ctypes, "WinDLL", return_value=kernel, create=True):
                try:
                    direction_module._windows_pipe_handle(77, 100)
                except ValueError as error:
                    return kernel, str(error)
            return kernel, None

        for flags in (0, 1):
            with self.subTest(flags=flags):
                kernel, error = check(flags)
                self.assertIsNone(error)
                expected = (kernel.GetNamedPipeClientProcessId if flags == 1
                            else kernel.GetNamedPipeServerProcessId)
                other = (kernel.GetNamedPipeServerProcessId if flags == 1
                         else kernel.GetNamedPipeClientProcessId)
                expected.assert_called_once()
                other.assert_not_called()

        for flags, options, reason in (
            (0, {"handle": -1}, "pipe_type"),
            (0, {"file_type": 1}, "pipe_type"),
            (0, {"info_ok": False}, "pipe_info"),
            (0, {"instances": 2}, "pipe_instance"),
            (4, {}, "pipe_mode"),
            (5, {}, "pipe_mode"),
            (0, {"query_ok": False}, "pipe_server_pid"),
            (1, {"query_ok": False}, "pipe_client_pid"),
            (0, {"peer": 999}, "pipe_parent"),
            (1, {"peer": 999}, "pipe_parent"),
        ):
            with self.subTest(flags=flags, options=options):
                kernel, error = check(flags, **options)
                self.assertEqual(error, reason)
                if reason in ("pipe_type", "pipe_info", "pipe_instance", "pipe_mode"):
                    kernel.GetNamedPipeServerProcessId.assert_not_called()
                    kernel.GetNamedPipeClientProcessId.assert_not_called()

    def test_parent_override_cannot_select_a_real_adapter(self):
        self.assertEqual(dispatch_direction(
            object(), self.auth, frame_id=12, captured_at=100.0, direction="up",
            clock=lambda: self.now, parent_pid=100,
        ), "rejected")
        self.assertEqual(self.port.posts, [])


# Signature: OpenAI-Codex_DirectionGate
# Revision: OpenAI-Codex_DirectionUnitFix
