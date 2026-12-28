"""Offline checks of the hosted direction probe contract. OpenAI-Codex_SourceCode01."""

from dataclasses import replace
from pathlib import Path, PureWindowsPath
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


INTEGRATION = Path(__file__).resolve().parent
sys.path.insert(0, str(INTEGRATION))
sys.path.insert(0, str(INTEGRATION.parents[2] / "src" / "python"))

import direction_probe as probe
import direction_probe_windows as windows_probe
from shadowplayer_worker.devices.window_action import (
    MAX_CAPTURE_AGE_SECONDS,
    Direction,
    OutcomeCode,
    WindowIdentitySnapshot,
)
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry


# OpenAI-Codex_SourceCode04: exercise launcher and HWND evidence without native calls.
class WindowsReceiverTests(unittest.TestCase):
    base_prefix = r"C:\hostedtoolcache\Python\3.14.11\x64"
    base_python = base_prefix + r"\python.exe"
    venv_python = r"C:\runner\venv\Scripts\python.exe"

    def setUp(self):
        self.drive_type = Mock(return_value=3)
        self.lstat = Mock(side_effect=self.plain_path)

    @staticmethod
    def plain_path(path):
        mode = stat.S_IFREG if path.name == "python.exe" else stat.S_IFDIR
        return SimpleNamespace(st_mode=mode, st_file_attributes=0)

    def checked_path(self, image, executable=None, prefix=None):
        return windows_probe._checked_receiver_path(
            image, self.base_python if executable is None else executable,
            self.base_prefix if prefix is None else prefix,
            drive_type=self.drive_type, lstat=self.lstat,
        )

    def test_only_the_running_base_image_on_a_fixed_local_drive_is_accepted(self):
        self.assertEqual(self.checked_path(self.base_python, self.base_python.lower()), self.base_python)
        self.drive_type.assert_called_once_with("C:\\")
        image = PureWindowsPath(self.base_python)
        self.assertEqual([entry.args[0] for entry in self.lstat.call_args_list], [image, *image.parents])

        self.drive_type.reset_mock()
        self.lstat.reset_mock()
        for image, executable, prefix in (
            (self.venv_python, self.base_python, self.base_prefix),
            (self.base_python, self.venv_python, self.base_prefix),
            (self.base_python, self.base_python, r"C:\runner\venv"),
            (r"python.exe", r"python.exe", "."),
            (r"C:python.exe", r"C:python.exe", "C:"),
            (r"\\server\share\python.exe", r"\\server\share\python.exe", r"\\server\share"),
            (r"\\?\C:\base\python.exe", r"\\?\C:\base\python.exe", r"\\?\C:\base"),
            (r"C:\alias.\python.exe", r"C:\alias.\python.exe", r"C:\alias."),
        ):
            with self.subTest(image=image), self.assertRaises(ValueError):
                self.checked_path(image, executable, prefix)
        self.drive_type.assert_not_called()
        self.lstat.assert_not_called()

        for drive_type in (0, 2, 4):
            with self.subTest(drive_type=drive_type), self.assertRaises(ValueError):
                self.drive_type.return_value = drive_type
                self.checked_path(self.base_python)
        self.lstat.assert_not_called()

    def test_directory_alias_and_non_plain_executable_are_rejected(self):
        image = PureWindowsPath(self.base_python)
        for path, mode, attributes in (
            (image, stat.S_IFDIR, 0),
            (image, stat.S_IFREG, stat.FILE_ATTRIBUTE_REPARSE_POINT),
            (image.parent, stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT),
        ):
            def fake_lstat(candidate):
                if candidate == path:
                    return SimpleNamespace(st_mode=mode, st_file_attributes=attributes)
                return self.plain_path(candidate)

            with self.subTest(path=path, attributes=attributes), self.assertRaises(ValueError):
                self.lstat.side_effect = fake_lstat
                self.checked_path(self.base_python)

    def test_wrong_interpreter_version_is_rejected_before_native_calls(self):
        version = SimpleNamespace(major=3, minor=14, micro=10, releaselevel="final")
        with (
            patch.object(windows_probe.sys, "version_info", version),
            patch.object(windows_probe.ct, "WinDLL", create=True) as native,
            self.assertRaises(ValueError),
        ):
            windows_probe._receiver_python()
        native.assert_not_called()

    def test_native_module_name_and_machine_evidence_precede_path_validation(self):
        ct, wt = windows_probe.ct, windows_probe.wt
        version = SimpleNamespace(major=3, minor=14, micro=11, releaselevel="final")

        def machine_types(process, process_machine, native_machine):
            self.assertEqual(process, 42)
            ct.cast(process_machine, ct.POINTER(wt.USHORT)).contents.value = 0
            ct.cast(native_machine, ct.POINTER(wt.USHORT)).contents.value = machine
            return True

        def module_name(handle, buffer, length):
            self.assertIsNone(handle)
            self.assertEqual(length, len(buffer))
            buffer.value = self.base_python
            return length if truncated else len(self.base_python)

        calls = {
            "GetCurrentProcess": lambda: 42,
            "IsWow64Process2": machine_types,
            "GetModuleFileNameW": module_name,
            "GetDriveTypeW": self.drive_type,
        }
        for machine, truncated, accepted in ((0x8664, False, True), (0x8664, True, False), (0xAA64, False, False)):
            with (
                self.subTest(machine=machine, truncated=truncated),
                patch.object(windows_probe.sys, "version_info", version),
                patch.object(windows_probe.sys, "_base_executable", self.base_python),
                patch.object(windows_probe.sys, "base_prefix", self.base_prefix),
                patch.object(ct, "WinDLL", create=True) as native,
                patch.object(windows_probe, "_bind", side_effect=lambda _dll, name, *_: calls[name]),
                patch.object(windows_probe, "_checked_receiver_path", return_value=self.base_python) as checked,
            ):
                if accepted:
                    self.assertEqual(windows_probe._receiver_python(), self.base_python)
                    checked.assert_called_once()
                    self.assertEqual(checked.call_args.args, (self.base_python, self.base_python, self.base_prefix))
                    self.assertIs(checked.call_args.kwargs["drive_type"], self.drive_type)
                    self.assertTrue(callable(checked.call_args.kwargs["lstat"]))
                else:
                    with self.assertRaises(ValueError):
                        windows_probe._receiver_python()
                    checked.assert_not_called()
            native.assert_called_once_with("kernel32", use_last_error=True)

    def test_receiver_launch_uses_verified_base_image_and_unchanged_isolation(self):
        required = dict(windows_probe._HOSTED, SystemRoot=r"C:\Windows", GITHUB_WORKSPACE=r"D:\checkout")
        environment = dict(required, SHADOWPLAYER_PYTHON=self.venv_python, PATH="untrusted")
        with (
            patch.dict(windows_probe.os.environ, environment, clear=True),
            patch.object(windows_probe.sys, "executable", self.venv_python),
            patch.object(windows_probe, "_receiver_python", return_value=self.base_python) as verified,
            patch.object(windows_probe.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
            patch.object(windows_probe.subprocess, "Popen") as launch,
        ):
            self.assertIs(windows_probe._start_receiver(), launch.return_value)
        verified.assert_called_once_with()
        launch.assert_called_once_with(
            [self.base_python, "-I", "-B", str((INTEGRATION / "direction_probe_windows.py").resolve())],
            executable=self.base_python, stdin=windows_probe.subprocess.PIPE,
            stdout=windows_probe.subprocess.PIPE, stderr=windows_probe.subprocess.DEVNULL,
            bufsize=0, text=False, shell=False, close_fds=True, env=required,
            creationflags=0x08000000,
        )

    def test_unverified_base_image_never_launches_or_leaks_the_failure(self):
        with (
            patch.object(windows_probe, "_receiver_python", side_effect=OSError("private interpreter path")),
            patch.object(windows_probe.subprocess, "Popen") as launch,
            self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_startup$"),
        ):
            windows_probe._start_receiver()
        launch.assert_not_called()

    def test_receiver_uses_the_parent_dpi_context_through_window_teardown(self):
        for transitions, expected_failure in (((42, 73), None), ((None,), "child_win32"),
                                              ((42, None), "child_teardown")):
            with self.subTest(transitions=transitions):
                setter = Mock(side_effect=transitions)
                commands, output, user = object(), object(), object()

                def receive(bound_user, bound_commands, bound_output):
                    self.assertEqual(setter.call_count, 1)
                    self.assertIs(bound_user, user)
                    self.assertIs(bound_commands, commands)
                    self.assertIs(bound_output, output)

                with (
                    patch.object(windows_probe.ct, "WinDLL", return_value=user, create=True),
                    patch.object(windows_probe, "_bind", return_value=setter) as bind,
                    patch.object(windows_probe, "_receive_left_in_dpi_context", side_effect=receive) as body,
                ):
                    if expected_failure is None:
                        windows_probe._receive_left(commands, output)
                    else:
                        with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, f"^{expected_failure}$"):
                            windows_probe._receive_left(commands, output)
                bind.assert_called_once_with(
                    user, "SetThreadDpiAwarenessContext", windows_probe.ct.c_void_p, windows_probe.ct.c_void_p,
                )
                self.assertEqual(setter.call_args_list[0].args[0].value, windows_probe.ct.c_void_p(-4).value)
                if transitions[0] is None:
                    body.assert_not_called()
                    self.assertEqual(setter.call_count, 1)
                else:
                    body.assert_called_once()
                    self.assertEqual(setter.call_args_list[1].args, (42,))

    def test_existing_receiver_failure_keeps_its_phase_if_dpi_restoration_fails(self):
        with (
            patch.object(windows_probe.ct, "WinDLL", create=True),
            patch.object(windows_probe, "_bind", return_value=Mock(side_effect=(42, None))),
            patch.object(windows_probe, "_receive_left_in_dpi_context",
                         side_effect=windows_probe.DirectionProbeFailure("child_input")),
            self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_input$"),
        ):
            windows_probe._receive_left(object(), object())

    @staticmethod
    def peek_queued_message(queue, window, first, last, mode):
        for index, message in enumerate(queue):
            destination_matches = (
                window is None or (message.hwnd is None if window == -1 else message.hwnd == window)
            )
            if destination_matches and (first == last == 0 or first <= message.message <= last):
                if mode == windows_probe._PM_REMOVE:
                    del queue[index]
                return message
        return None

    def test_receiver_queue_leaves_other_windows_paint_and_preserves_owned_order(self):
        paint = SimpleNamespace(hwnd=92, message=0x000F)
        thread_notice = SimpleNamespace(hwnd=None, message=0x007E)
        down = SimpleNamespace(hwnd=42, message=windows_probe._KEY_DOWN)
        owned_notice = SimpleNamespace(hwnd=42, message=0x000F)
        up = SimpleNamespace(hwnd=42, message=windows_probe._KEY_UP)
        queue = [paint, down, thread_notice, owned_notice, up]
        read = Mock(side_effect=lambda *args: self.peek_queued_message(queue, *args))
        dispatch = Mock()
        check = Mock()
        windows_probe._drain_receiver_queue(42, read, dispatch, check)
        self.assertEqual(queue, [paint])
        self.assertEqual([call.args[0] for call in dispatch.call_args_list], [down, owned_notice, up])
        self.assertEqual(check.call_count, read.call_count + 3)
        self.assertIn((42, 0, 0, windows_probe._PM_REMOVE), [call.args for call in read.call_args_list])
        self.assertIn((-1, 0, 0, windows_probe._PM_REMOVE), [call.args for call in read.call_args_list])
        self.assertTrue(all(
            mode == windows_probe._PM_NOREMOVE and first != 0
            for window, first, _last, mode in (call.args for call in read.call_args_list)
            if window is None
        ))

    def test_receiver_audit_restarts_owned_drain_when_new_messages_arrive(self):
        paint = SimpleNamespace(hwnd=42, message=0x000F)
        down = SimpleNamespace(hwnd=42, message=windows_probe._KEY_DOWN)
        up = SimpleNamespace(hwnd=42, message=windows_probe._KEY_UP)
        queue = []
        added = False

        def read(window, first, last, mode):
            nonlocal added
            if window is None and not added:
                self.assertEqual(mode, windows_probe._PM_NOREMOVE)
                queue.extend((paint, down, up))
                added = True
            return self.peek_queued_message(queue, window, first, last, mode)

        dispatch = Mock()
        windows_probe._drain_receiver_queue(42, read, dispatch, Mock())
        self.assertTrue(added)
        self.assertEqual(queue, [])
        self.assertEqual([call.args[0] for call in dispatch.call_args_list], [paint, down, up])

    def test_receiver_queue_reports_fixed_reasons_and_rejects_foreign_input_behind_paint(self):
        for hwnd, message, phase in (
            (None, 0x0400, "child_q_thread"),
            (92, 0xC123, "child_q_reg"),
            (92, windows_probe._KEY_DOWN, "child_input"),
            (None, 0x0200, "child_input"),
            (92, 0x00FF, "child_input"),
            (92, 0x0245, "child_input"),
            (92, 0x0119, "child_input"),
            (92, 0x0319, "child_input"),
            (92, 0x0002, "child_lifecycle"),
            (92, windows_probe._WM_CLOSE, "child_lifecycle"),
            (None, windows_probe._WM_QUIT, "child_lifecycle"),
        ):
            with self.subTest(hwnd=hwnd, message=message):
                paint = SimpleNamespace(hwnd=92, message=0x000F)
                invalid = SimpleNamespace(hwnd=hwnd, message=message)
                queue = [paint, invalid]
                read = Mock(side_effect=lambda *args: self.peek_queued_message(queue, *args))
                dispatch = Mock()
                with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, f"^{phase}$"):
                    windows_probe._drain_receiver_queue(42, read, dispatch, Mock())
                self.assertEqual(queue, [paint] if hwnd is None else [paint, invalid])
                dispatch.assert_not_called()

    def test_receiver_queue_rejects_wrong_hwnd_returned_by_the_owned_filter(self):
        read = Mock(return_value=SimpleNamespace(hwnd=92, message=0x0400))
        dispatch = Mock()
        with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_q_hwnd$"):
            windows_probe._drain_receiver_queue(42, read, dispatch, Mock())
        read.assert_called_once_with(42, 0, 0, windows_probe._PM_REMOVE)
        dispatch.assert_not_called()

    def test_receiver_queue_shares_its_budget_across_owned_and_thread_peeks(self):
        notice = SimpleNamespace(hwnd=None, message=0x001A)
        read = Mock(side_effect=lambda window, *_args: notice if window == -1 else None)
        dispatch = Mock()
        with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_q_limit$"):
            windows_probe._drain_receiver_queue(42, read, dispatch, Mock())
        self.assertEqual(read.call_count, 128)
        self.assertEqual([call.args[0] for call in read.call_args_list], [42, -1] * 64)
        dispatch.assert_not_called()

    def test_receiver_checks_sent_message_violations_without_queued_input(self):
        for filter_handle in (42, -1, None):
            with self.subTest(filter_handle=filter_handle):
                read = Mock(return_value=None)
                dispatch = Mock()

                def check():
                    if read.call_args.args[0] == filter_handle:
                        raise windows_probe.DirectionProbeFailure("child_input")

                with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_input$"):
                    windows_probe._drain_receiver_queue(42, read, dispatch, check)
                self.assertEqual(read.call_args.args[0], filter_handle)
                dispatch.assert_not_called()

    def test_receiver_counts_one_queued_left_pair_and_rejects_a_matching_sent_key(self):
        native = windows_probe.ct
        for sent_during in (None, "peek", "dispatch"):
            with self.subTest(sent_during=sent_during):
                queue = []
                clock = [0.0]
                foreground = [0]
                window_proc = []
                sent = [False]
                replies = []
                commands = Mock()
                commands.poll.side_effect = iter((b"ARM", b"CHECK", b"FINISH", *([None] * 32)))
                down = SimpleNamespace(hwnd=42, message=windows_probe._KEY_DOWN,
                                       wParam=windows_probe._LEFT, lParam=windows_probe._DOWN_FLAGS)
                up = SimpleNamespace(hwnd=42, message=windows_probe._KEY_UP,
                                     wParam=windows_probe._LEFT, lParam=windows_probe._UP_FLAGS)

                def register(window_class):
                    window_proc.append(window_class._obj.wndproc)
                    return 1

                def peek(target, window, first, last, mode):
                    message = self.peek_queued_message(queue, window, first, last, mode)
                    if sent_during == "peek" and message is down:
                        window_proc[0](42, down.message, down.wParam, down.lParam)
                        return False
                    if message is None:
                        return False
                    native_message = target._obj
                    native_message.hwnd = message.hwnd
                    native_message.message = message.message
                    native_message.wParam = message.wParam
                    native_message.lParam = message.lParam
                    return True

                def dispatch(target):
                    message = target._obj
                    sent[0] = sent_during == "dispatch"
                    window_proc[0](message.hwnd, message.message, message.wParam, message.lParam)
                    return 0

                def send(_output, reply):
                    replies.append(reply)
                    if reply == b"ARMED":
                        foreground[0] = 42
                        queue.extend((down, up))

                calls = {
                    "RegisterClassW": register,
                    "CreateWindowExW": Mock(return_value=42),
                    "SetWindowPos": Mock(return_value=True),
                    "DestroyWindow": Mock(return_value=True),
                    "GetForegroundWindow": lambda: foreground[0],
                    "DefWindowProcW": Mock(return_value=0),
                    "PeekMessageW": peek,
                    "DispatchMessageW": dispatch,
                    "InSendMessageEx": lambda _: int(sent[0]),
                    "GetModuleHandleW": Mock(return_value=12),
                }
                with (
                    patch.object(native, "WINFUNCTYPE", native.CFUNCTYPE, create=True),
                    patch.object(native, "WinDLL", create=True),
                    patch.object(windows_probe, "_bind", side_effect=lambda _dll, name, *_: calls[name]),
                    patch.object(windows_probe, "_send", side_effect=send),
                    patch.object(windows_probe.time, "monotonic", side_effect=lambda: clock[0]),
                    patch.object(windows_probe.time, "sleep", side_effect=lambda step: clock.__setitem__(0, clock[0] + step)),
                ):
                    if sent_during is None:
                        windows_probe._receive_left_in_dpi_context(object(), commands, object())
                        self.assertEqual(replies, [b"WINDOW 42", b"ARMED", b"PAIR", b"DONE"])
                    else:
                        with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_input$"):
                            windows_probe._receive_left_in_dpi_context(object(), commands, object())
                        self.assertEqual(replies, [b"WINDOW 42", b"ARMED"])
                calls["DestroyWindow"].assert_called_once_with(42)

    def test_receiver_queue_exit_codes_survive_parent_pipe_closure(self):
        for exit_code, phase in (
            (37, "child_queue"), (42, "child_q_hwnd"), (43, "child_q_thread"),
            (44, "child_q_limit"), (45, "child_q_reg"),
        ):
            with self.subTest(phase=phase):
                child = SimpleNamespace(wait=Mock(return_value=exit_code))
                with (
                    patch.object(windows_probe, "_await_line", side_effect=windows_probe._PipeClosed),
                    patch.object(windows_probe.time, "monotonic", return_value=1.0),
                    self.assertRaisesRegex(windows_probe.DirectionProbeFailure, f"^{phase}$"),
                ):
                    windows_probe._read_receiver(child, object(), 2.0, "receipt")
                child.wait.assert_called_once_with(timeout=1.0)

    def test_dispatch_diagnostics_only_route_fixed_gate_and_probe_reasons(self):
        for code, reason, expected in (
            ("DIRECTION_PROBE_OWNERSHIP", None, "rediscovery"),
            ("DIRECTION_PROBE_FOCUS", None, "focus"),
            ("DIRECTION_PROBE_VISIBILITY", None, "visibility"),
            ("DIRECTION_PROBE_EVENTS", None, "receipt"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.APP_NOT_FOREGROUND, "dispatch_app_focus"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.FOCUS_DENIED, "dispatch_focus_denied"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.TARGET_NOT_FOREGROUND, "dispatch_target_focus"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.TARGET_CHANGED, "rediscovery"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.REGION_OBSCURED, "visibility"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.EXPIRED, "dispatch_expired"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.CONTEXT_CHANGED, "dispatch_context"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.API_FAILED, "dispatch_api"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.PARTIAL_ACTION, "dispatch_partial"),
            ("DIRECTION_PROBE_GATE", OutcomeCode.QUEUED_UNVERIFIED, "dispatch_unverified"),
            ("DIRECTION_PROBE_REPLAY", None, "dispatch_replay"),
            ("DIRECTION_PROBE_GATE", "focus_denied", "dispatch"),
            ("private detail", None, "dispatch"),
        ):
            with self.subTest(code=code, reason=reason):
                failure = probe.DirectionProbeError(code, outcome_code=reason)
                self.assertEqual(windows_probe._dispatch_failure_phase(failure), expected)

    def test_dispatch_preserves_fixed_child_diagnostic_when_receipt_pipe_closes(self):
        from shadowplayer_worker.devices import window_action_win32

        fixture = _Fixture()
        target = fixture.target
        own_target = SimpleNamespace(
            handle=target.handle, pid=target.pid, thread=target.thread, size=target.client_size,
            title=windows_probe._WINDOW_TITLE, kind=windows_probe._WINDOW_CLASS, geometry=target.geometry,
        )
        parent_handle = 100
        api = SimpleNamespace(
            identify=lambda _: own_target, GetForegroundWindow=lambda: parent_handle,
            IsWindowVisible=lambda _: True, IsIconic=lambda _: False,
        )
        windows = (
            lambda handle, _: handle,
            lambda handle: target.pid if handle == target.handle else 78,
            lambda handle: (600, 350, 840, 530) if handle == target.handle else (0, 0, 200, 200),
            lambda *_: True,
        )
        child = SimpleNamespace(pid=target.pid, stdin=object(), stdout=object(), poll=lambda: None)

        def exercise(**kwargs):
            probe._require_events(kwargs["read_events"], ("down", "up"))

        with (
            patch.object(windows_probe.os, "getpid", return_value=78),
            patch.object(windows_probe, "_PipeLines"),
            patch.object(windows_probe, "_send") as send,
            patch.object(windows_probe, "_read_receiver", side_effect=(
                b"WINDOW 500", b"ARMED", b"EMPTY", windows_probe.DirectionProbeFailure("child_input"),
            )) as receive,
            patch.object(window_action_win32, "Win32WindowActionAdapter"),
            self.assertRaisesRegex(windows_probe.DirectionProbeFailure, "^child_input$"),
        ):
            windows_probe._probe_process(
                SimpleNamespace(winfo_viewable=lambda: True), api, windows, parent_handle, child, exercise,
            )
        self.assertEqual([call.args[1] for call in send.call_args_list], [b"ARM", b"CHECK", b"CHECK"])
        self.assertEqual(receive.call_args.args[3], "receipt")

    def test_receipt_requires_a_root_hwnd_with_exact_child_pid(self):
        for line, root, pid, failure in (
            (b"WINDOW 0500", 500, 420, "handshake"),
            (b"WINDOW 18446744073709551616", 500, 420, "identity"),
            (b"WINDOW 500", 501, 420, "identity"),
            (b"WINDOW 500", None, 420, "identity"),
            (b"WINDOW 500", 500, 421, "pid_hwnd"),
            (b"WINDOW 500", 500, 0, "pid_hwnd"),
        ):
            ancestor = Mock(return_value=root)
            owner = Mock(return_value=pid)
            with self.subTest(line=line, root=root, pid=pid):
                with self.assertRaisesRegex(windows_probe.DirectionProbeFailure, f"^{failure}$"):
                    windows_probe._receiver_handle(line, 420, ancestor, owner)
                if failure in ("handshake", "identity"):
                    owner.assert_not_called()
                else:
                    owner.assert_called_once_with(500)
        ancestor, owner = Mock(return_value=500), Mock(return_value=420)
        self.assertEqual(windows_probe._receiver_handle(b"WINDOW 500", 420, ancestor, owner), 500)
        ancestor.assert_called_once_with(500, 2)
        owner.assert_called_once_with(500)


class _Fixture:
    """A pure recording port with no dependency on a display or native adapter."""

    parent_pid = 410
    child_pid = 420

    def __init__(self):
        monitor = MonitorGeometry(1, (0, 0, 1600, 900), True)
        geometry = make_window_geometry(
            client_size=(240, 180), client_origin=(600, 350), client_end=(840, 530),
            dpi=96, monitor_handle=1, monitor_bounds=monitor.bounds, topology=(monitor,),
        )
        self.target = WindowIdentitySnapshot(
            handle=500, pid=self.child_pid, thread=520, title="Synthetic fixture",
            kind="SyntheticWindow", client_size=(240, 180), geometry=geometry,
        )
        self.identity = self.target
        self.foreground = self.parent_pid
        self.owned = True
        self.uncovered = True
        self.clock = 100.0
        self.on_focus = None
        self.on_read = None
        self.focus_requests = []
        self.posts = []
        self.observations = []

    def _application_is_foreground(self, pid):
        return self.foreground == pid

    def _target_is_current(self, target):
        return target == self.identity

    def _target_scope_is_uncovered(self, target, source_rect):
        return self.uncovered and target == self.identity and source_rect == (0, 0, 240, 180)

    def _request_target_foreground(self, target):
        self.focus_requests.append(target)
        self.foreground = target.pid
        if self.on_focus is not None:
            self.on_focus()
        return True

    def _target_is_foreground(self, target):
        return self.foreground == target.pid and target == self.identity

    def _post_direction(self, target, direction, pressed):
        self.posts.append((target, direction, pressed))
        return True

    def read_events(self):
        events = tuple("down" if pressed else "up" for _target, _direction, pressed in self.posts)
        self.observations.append((events, len(self.focus_requests)))
        return self.on_read(events) if self.on_read is not None else events

    def run(self, **overrides):
        arguments = dict(
            adapter=self, target=self.target, child_pid=self.child_pid, application_pid=self.parent_pid,
            assert_owned=lambda: self.owned, read_events=self.read_events, clock=lambda: self.clock,
        )
        arguments.update(overrides)
        return probe._exercise_direction_probe(**arguments)


class DirectionProbeTests(unittest.TestCase):
    def assert_probe_error(self, fixture, code, **overrides):
        with self.assertRaises(probe.DirectionProbeError) as caught:
            fixture.run(**overrides)
        self.assertEqual(str(caught.exception), code)

    def test_cancel_expiry_scope_change_and_replay_leave_only_one_left_pair(self):
        fixture = _Fixture()
        prepare_suggestion = probe.OneDirectionActionPanel.prepare_keyboard_suggestion

        def inspect_suggestion(panel):
            self.assertEqual(fixture.posts, [])
            self.assertEqual(fixture.focus_requests, [])
            prompt = prepare_suggestion(panel)
            self.assertIsNotNone(prompt)
            self.assertIs(prompt.direction, Direction.LEFT)
            self.assertEqual(prompt.default_button, "Cancel")
            self.assertEqual(prompt._suggestion.action_support_count, 2)
            self.assertEqual(fixture.posts, [])
            return prompt

        # OpenAI-Codex_SourceCode05: retain the real preparation and confirmation path.
        with patch.object(probe.OneDirectionActionPanel, "prepare_keyboard_suggestion",
                          autospec=True, side_effect=inspect_suggestion) as prepared:
            self.assertIsNone(fixture.run())
        prepared.assert_called_once()
        self.assertEqual(fixture.focus_requests, [fixture.target])
        self.assertEqual(fixture.posts, [
            (fixture.target, Direction.LEFT, True), (fixture.target, Direction.LEFT, False),
        ])
        # Initial state, cancelled and replayed prompt, expired prompt, changed scope,
        # the completed tap, and the same receipt after a replay of the consumed prompt.
        self.assertEqual(fixture.observations, [
            ((), 0), ((), 0), ((), 0), ((), 0), (("down", "up"), 1), (("down", "up"), 1),
        ])

    def test_insufficient_keyboard_support_never_falls_back_to_manual_left(self):
        from shadowplayer_worker.app import scope_preview

        examples, observation = probe._visual_probe_fixture()
        self.assertNotIn(observation, tuple(row.feature for row in examples))
        # Label support remains intact, but one matching action belongs to another source.
        examples = (replace(examples[0], input_source="mouse"), *examples[1:])
        fixture = _Fixture()
        convert = scope_preview.keyboard_direction_suggestion_from_prediction
        with patch.object(probe, "_visual_probe_fixture", return_value=(examples, observation)), \
             patch.object(scope_preview, "keyboard_direction_suggestion_from_prediction",
                          wraps=convert) as converted:
            self.assert_probe_error(fixture, "DIRECTION_PROBE_GATE")
        converted.assert_called_once()
        prediction = converted.call_args.args[0]
        self.assertEqual(prediction.status, "supported")
        self.assertEqual(prediction.action_support_count, 1)
        self.assertEqual(prediction.action_reason, "insufficient_source_support")
        self.assertIsNone(prediction.action)
        self.assertEqual(fixture.focus_requests, [])
        self.assertEqual(fixture.posts, [])

    def test_stale_visual_suggestion_at_confirmation_never_sends(self):
        from shadowplayer_worker.app import scope_preview

        fixture = _Fixture()
        convert = scope_preview.keyboard_direction_suggestion_from_prediction
        tokens = []

        def revoke_on_confirmation(prediction, token, current_token, source):
            if tokens:
                current_token = object()
            tokens.append(token)
            return convert(prediction, token, current_token, source)

        with patch.object(scope_preview, "keyboard_direction_suggestion_from_prediction",
                          side_effect=revoke_on_confirmation) as converted:
            with self.assertRaisesRegex(probe.DirectionProbeError, "^DIRECTION_PROBE_GATE$") as caught:
                fixture.run()
        self.assertEqual(converted.call_count, 2)
        self.assertIs(tokens[0], tokens[1])
        self.assertIs(caught.exception.outcome_code, OutcomeCode.CONTEXT_CHANGED)
        self.assertEqual(fixture.focus_requests, [])
        self.assertEqual(fixture.posts, [])

    def test_missing_extra_or_wrong_receipts_fail_without_resending(self):
        for receipt in ((), ("down",), ("up", "down"), ("down", "up", "down"), ("down", "other"), ["down", "up"]):
            with self.subTest(receipt=receipt):
                fixture = _Fixture()
                fixture.on_read = lambda events: receipt if events else ()
                self.assert_probe_error(fixture, "DIRECTION_PROBE_EVENTS")
                self.assertEqual(fixture.focus_requests, [fixture.target])
                self.assertEqual(len(fixture.posts), 2)

    def test_replay_detects_additional_receipts(self):
        fixture = _Fixture()

        def extra_after_replay(events):
            if len(fixture.observations) == 6:
                return (*events, "down", "up")
            return events

        fixture.on_read = extra_after_replay
        self.assert_probe_error(fixture, "DIRECTION_PROBE_EVENTS")
        self.assertEqual(fixture.focus_requests, [fixture.target])
        self.assertEqual(len(fixture.posts), 2)

    def test_event_timeout_is_sanitized_and_never_retries(self):
        for after_dispatch in (False, True):
            with self.subTest(after_dispatch=after_dispatch):
                fixture = _Fixture()

                def timed_read(events):
                    if bool(events) == after_dispatch:
                        raise TimeoutError("private synthetic child detail")
                    return events

                fixture.on_read = timed_read
                self.assert_probe_error(fixture, "DIRECTION_PROBE_EVENTS")
                self.assertEqual(len(fixture.focus_requests), int(after_dispatch))
                self.assertEqual(len(fixture.posts), 2 if after_dispatch else 0)

    def test_owner_or_identity_loss_before_approval_never_hands_off_focus(self):
        for changed in ("pid", "owner", "identity", "truthy"):
            with self.subTest(changed=changed):
                fixture = _Fixture()
                arguments = {}
                if changed == "pid":
                    arguments["child_pid"] = fixture.child_pid + 1
                else:
                    def lose_before_approval(events):
                        if len(fixture.observations) == 4:
                            if changed == "identity":
                                fixture.identity = replace(fixture.target, thread=fixture.target.thread + 1)
                            else:
                                fixture.owned = 1 if changed == "truthy" else False
                        return events

                    fixture.on_read = lose_before_approval
                self.assert_probe_error(fixture, "DIRECTION_PROBE_OWNERSHIP", **arguments)
                self.assertEqual(fixture.focus_requests, [])
                self.assertEqual(fixture.posts, [])

    def test_missing_foreground_or_visibility_never_sends(self):
        for field, value, code in (
            ("foreground", 999, "DIRECTION_PROBE_FOCUS"),
            ("uncovered", False, "DIRECTION_PROBE_VISIBILITY"),
        ):
            with self.subTest(field=field):
                fixture = _Fixture()
                setattr(fixture, field, value)
                self.assert_probe_error(fixture, code)
                self.assertEqual(fixture.focus_requests, [])
                self.assertEqual(fixture.posts, [])

    def test_stale_time_or_ownership_during_native_handoff_blocks_the_key(self):
        for field, value in (("clock", 100 + MAX_CAPTURE_AGE_SECONDS + 1), ("owned", False)):
            with self.subTest(field=field):
                fixture = _Fixture()
                fixture.on_focus = lambda: setattr(fixture, field, value)
                self.assert_probe_error(fixture, "DIRECTION_PROBE_GATE")
                self.assertEqual(fixture.focus_requests, [fixture.target])
                self.assertEqual(fixture.posts, [])

    def test_gate_refusal_retains_the_typed_reason_and_never_posts_a_key(self):
        for field, value, code, phase in (
            ("foreground", 999, OutcomeCode.TARGET_NOT_FOREGROUND, "dispatch_target_focus"),
            ("uncovered", False, OutcomeCode.REGION_OBSCURED, "visibility"),
        ):
            with self.subTest(field=field):
                fixture = _Fixture()
                fixture.on_focus = lambda: setattr(fixture, field, value)
                with self.assertRaisesRegex(probe.DirectionProbeError, "^DIRECTION_PROBE_GATE$") as caught:
                    fixture.run()
                self.assertIs(caught.exception.outcome_code, code)
                self.assertEqual(windows_probe._dispatch_failure_phase(caught.exception), phase)
                self.assertEqual(fixture.focus_requests, [fixture.target])
                self.assertEqual(fixture.posts, [])

    def test_public_probe_is_blocked_outside_the_existing_hosted_inputs_jobs(self):
        shared = {
            "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
            "GITHUB_REF": "refs/heads/Source_Code", "RUNNER_ENVIRONMENT": "github-hosted",
        }
        windows = dict(shared, RUNNER_OS="Windows", SHADOWPLAYER_HOSTED_UI="1")
        linux = dict(shared, RUNNER_OS="Linux", SHADOWPLAYER_HOSTED_LINUX_INPUTS="1", DISPLAY=":99")
        self.assertTrue(probe._hosted_inputs_environment("win32", windows))
        self.assertTrue(probe._hosted_inputs_environment("linux", linux))
        self.assertFalse(probe._hosted_inputs_environment("linux", dict(linux, WAYLAND_DISPLAY="wayland-0")))
        self.assertFalse(probe._hosted_inputs_environment("win32", dict(windows, RUNNER_ENVIRONMENT="self-hosted")))
        self.assertFalse(probe._hosted_inputs_environment("win32", dict(windows, GITHUB_REF="refs/heads/Website")))

        fixture = _Fixture()
        with patch.dict(probe.os.environ, {}, clear=True):
            with self.assertRaisesRegex(probe.DirectionProbeError, "^DIRECTION_PROBE_HOST$"):
                probe.run_direction_probe(
                    adapter=fixture, target=fixture.target, child_pid=fixture.child_pid,
                    assert_owned=lambda: True, read_events=fixture.read_events,
                )
        self.assertEqual(fixture.observations, [])
        self.assertEqual(fixture.posts, [])
# Signature: OpenAI-Codex_SourceCode04
