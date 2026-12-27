"""Hosted-only Win32 receiver for a single production LEFT tap.

OpenAI-Codex_SourceCode05
"""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
import time


_HOSTED = {
    "GITHUB_ACTIONS": "true",
    "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
    "GITHUB_REF": "refs/heads/Source_Code",
    "RUNNER_ENVIRONMENT": "github-hosted",
    "SHADOWPLAYER_HOSTED_UI": "1",
}
_WINDOW_CLASS = "ShadowPlayerHostedLeftReceiver"
_WINDOW_TITLE = "ShadowPlayer Hosted Left Receiver"
_POLL_INTERVAL = 0.01
_RECEIVER_LIMIT = 14.0
_PIPE_LIMIT = 64
_LEFT = 0x25
_KEY_DOWN = 0x0100
_KEY_UP = 0x0101
_DOWN_FLAGS = 1 | (0x4B << 16) | (1 << 24)
_UP_FLAGS = _DOWN_FLAGS | (1 << 30) | (1 << 31)
_WM_CLOSE = 0x0010
_WM_QUIT = 0x0012
_WINDOW_DESTRUCTION = frozenset({0x0002, 0x0082})  # WM_DESTROY, WM_NCDESTROY
_WINDOW_LIFECYCLE = _WINDOW_DESTRUCTION | {_WM_CLOSE, _WM_QUIT}
_THREAD_MESSAGES = -1
_PM_NOREMOVE = 0
_PM_REMOVE = 1
_QUEUE_LIMIT = 128
_KEY_RANGE = (_KEY_DOWN, 0x0109)
_OTHER_INPUT_RANGES = (
    (0x00A0, 0x00AD),  # Non-client mouse input.
    (0x00FE, 0x00FF),  # Raw input and device changes.
    (0x010D, 0x010F),  # IME composition.
    (0x0119, 0x011A),  # Gestures.
    (0x0200, 0x020E),  # Client mouse input.
    (0x0240, 0x024F),  # Touch and pointer input.
    (0x0251, 0x0253),  # Pointer routing.
    (0x0286, 0x0286),  # IME character.
    (0x0290, 0x0291),  # IME keys.
    (0x02A0, 0x02A3),  # Mouse hover and leave.
    (0x0312, 0x0312),  # Hotkey.
    (0x0319, 0x0319),  # AppCommand.
)
_REGISTERED_RANGE = (0xC000, 0xFFFF)
_QUEUE_AUDIT_RANGES = (
    _KEY_RANGE, *_OTHER_INPUT_RANGES,
    *((message, message) for message in sorted(_WINDOW_LIFECYCLE)),
    _REGISTERED_RANGE,
)
_PASSIVE_NOTICES = frozenset({
    0x0000,  # WM_NULL
    0x0015,  # WM_SYSCOLORCHANGE
    0x001A,  # WM_SETTINGCHANGE
    0x001D,  # WM_FONTCHANGE
    0x001E,  # WM_TIMECHANGE
    0x007E,  # WM_DISPLAYCHANGE
    0x031A,  # WM_THEMECHANGED
    0x031E,  # WM_DWMCOMPOSITIONCHANGED
    0x0320,  # WM_DWMCOLORIZATIONCOLORCHANGED
})
# Private child exit codes. Never forward the exit number or any native error text.
_RECEIVER_EXIT_PHASES = {
    31: "child_startup",
    32: "child_stdio",
    33: "child_win32",
    34: "child_register",
    35: "child_create",
    36: "child_show",
    37: "child_queue",
    38: "child_input",
    39: "child_lifecycle",
    40: "child_protocol",
    41: "child_teardown",
    42: "child_q_hwnd",
    43: "child_q_thread",
    44: "child_q_limit",
    45: "child_q_reg",
}
_RECEIVER_PHASE_EXITS = {phase: code for code, phase in _RECEIVER_EXIT_PHASES.items()}


class DirectionProbeFailure(Exception):
    """Carry a fixed phase for the hosted verifier."""


class _PipeClosed(RuntimeError):
    """The private pipe no longer has a readable peer."""


def _require_hosted():
    if (sys.platform != "win32" or not sys.flags.isolated
            or not sys.dont_write_bytecode or len(sys.argv) != 1
            or any(os.environ.get(key) != value for key, value in _HOSTED.items())):
        raise RuntimeError("Hosted Windows direction probe is unavailable")
    checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    expected = checkout / "tests" / "python" / "integration" / "direction_probe_windows.py"
    if Path(__file__).resolve(strict=True) != expected or expected.resolve(strict=True) != expected:
        raise RuntimeError("Hosted Windows direction probe checkout is invalid")


def _bind(library, name, result, *arguments):
    call = getattr(library, name)
    call.restype, call.argtypes = result, arguments
    return call


# OpenAI-Codex_SourceCode04: launch the running base image directly to keep PID ownership exact.
def _checked_receiver_path(image_name, base_executable, base_prefix, *, drive_type, lstat):
    image = PureWindowsPath(image_name)
    expected = PureWindowsPath(base_prefix) / "python.exe"
    if (not re.fullmatch(r"[A-Za-z]:\\", image.anchor)
            or image != expected or image != PureWindowsPath(base_executable)
            or any(part.endswith((".", " ")) or any(char in part for char in ':*?"<>|\x00')
                   for part in image.parts[1:])):
        raise ValueError("The receiver interpreter is not the running base Python")
    if drive_type(image.anchor) != 3:  # DRIVE_FIXED
        raise ValueError("The receiver interpreter is not on a fixed local drive")

    for path in (image, *image.parents):
        info = lstat(path)
        expected_type = stat.S_IFREG if path == image else stat.S_IFDIR
        if (stat.S_IFMT(info.st_mode) != expected_type
                or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("The receiver interpreter path is not a plain local file")
    return str(image)


def _receiver_python():
    version = sys.version_info
    if (sys.implementation.name != "cpython" or (version.major, version.minor, version.micro) != (3, 14, 11)
            or version.releaselevel != "final" or ct.sizeof(ct.c_void_p) != 8):
        raise ValueError("The pinned receiver interpreter is unavailable")
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    current_process = _bind(kernel, "GetCurrentProcess", wt.HANDLE)
    machine_types = _bind(
        kernel, "IsWow64Process2", wt.BOOL, wt.HANDLE,
        ct.POINTER(wt.USHORT), ct.POINTER(wt.USHORT),
    )
    process_machine, native_machine = wt.USHORT(), wt.USHORT()
    if (not machine_types(current_process(), ct.byref(process_machine), ct.byref(native_machine))
            or (process_machine.value, native_machine.value) != (0, 0x8664)):  # Native AMD64.
        raise ValueError("The pinned receiver interpreter is not native x64")

    image_name = _bind(
        kernel, "GetModuleFileNameW", wt.DWORD, wt.HMODULE, wt.LPWSTR, wt.DWORD,
    )
    buffer = ct.create_unicode_buffer(32768)
    length = image_name(None, buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise ValueError("The running interpreter path is unavailable")
    drive_type = _bind(kernel, "GetDriveTypeW", wt.UINT, wt.LPCWSTR)
    return _checked_receiver_path(
        buffer.value, sys._base_executable, sys.base_prefix,
        drive_type=drive_type, lstat=lambda path: Path(path).lstat(),
    )


def _start_receiver():
    try:
        python = _receiver_python()
        receiver = str(Path(__file__).resolve(strict=True))
        environment = {name: os.environ[name] for name in (*_HOSTED, "SystemRoot", "GITHUB_WORKSPACE")}
        return subprocess.Popen(
            [python, "-I", "-B", receiver], executable=python,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            bufsize=0, text=False, shell=False, close_fds=True, env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        raise DirectionProbeFailure("child_startup") from None


def _pipe_reader():
    return _bind(
        ct.WinDLL("kernel32", use_last_error=True), "PeekNamedPipe", wt.BOOL,
        wt.HANDLE, wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD),
        ct.POINTER(wt.DWORD), ct.POINTER(wt.DWORD),
    )


class _PipeLines:
    def __init__(self, stream):
        import msvcrt

        self._stream = stream
        self._handle = msvcrt.get_osfhandle(stream.fileno())
        self._peek = _pipe_reader()
        self._buffer = bytearray()

    def poll(self):
        if b"\n" not in self._buffer:
            available = wt.DWORD()
            if not self._peek(self._handle, None, 0, None, ct.byref(available), None):
                if ct.get_last_error() in (109, 232, 233):  # Broken, closing, or disconnected pipe.
                    raise _PipeClosed()
                raise RuntimeError("Direction pipe could not be inspected")
            if available.value:
                if len(self._buffer) + available.value > _PIPE_LIMIT:
                    raise RuntimeError("Direction pipe overflow")
                chunk = os.read(self._stream.fileno(), available.value)
                if not chunk:
                    raise _PipeClosed()
                self._buffer.extend(chunk)
        end = self._buffer.find(b"\n")
        if end < 0:
            return None
        line = bytes(self._buffer[:end])
        del self._buffer[:end + 1]
        return line


def _send(stream, line):
    if stream.write(line + b"\n") != len(line) + 1:
        raise RuntimeError("Direction pipe write failed")
    stream.flush()


def _await_line(lines, deadline):
    while time.monotonic() < deadline:
        line = lines.poll()
        if line is not None:
            return line
        time.sleep(_POLL_INTERVAL)
    raise TimeoutError("Direction pipe deadline expired")


def _read_receiver(child, lines, deadline, phase, *, closed_phase=None):
    try:
        return _await_line(lines, deadline)
    except _PipeClosed:
        try:
            code = child.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise DirectionProbeFailure(phase) from None
        raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(code, closed_phase or phase)) from None


def _other_receiver_input(message):
    return any(first <= message <= last for first, last in _OTHER_INPUT_RANGES)


def _reject_outside_receiver(message):
    code = message.message
    if code in _WINDOW_LIFECYCLE:
        raise DirectionProbeFailure("child_lifecycle")
    if _KEY_RANGE[0] <= code <= _KEY_RANGE[1] or _other_receiver_input(code):
        raise DirectionProbeFailure("child_input")
    if _REGISTERED_RANGE[0] <= code <= _REGISTERED_RANGE[1]:
        raise DirectionProbeFailure("child_q_reg")
    raise DirectionProbeFailure("child_q_hwnd" if message.hwnd else "child_q_thread")


def _drain_receiver_queue(handle, peek_message, dispatch_message, check_violation):
    """Drain the receiver in queue order and audit other destinations without removing their messages."""
    remaining = _QUEUE_LIMIT

    def checked_peek(window, first, last, mode):
        nonlocal remaining
        if remaining == 0:
            raise DirectionProbeFailure("child_q_limit")
        remaining -= 1
        result = peek_message(window, first, last, mode)
        # The OS can deliver sent messages during PeekMessageW, even when no queued message matches.
        check_violation()
        if result is not None and result.message == _WM_QUIT:
            raise DirectionProbeFailure("child_lifecycle")
        return result

    while True:
        receiver_message = checked_peek(handle, 0, 0, _PM_REMOVE)
        if receiver_message is not None:
            # PeekMessageW may include child HWNDs even when given a specific HWND.
            if receiver_message.hwnd != handle:
                _reject_outside_receiver(receiver_message)
            dispatch_message(receiver_message)
            check_violation()
            continue

        thread_message = checked_peek(_THREAD_MESSAGES, 0, 0, _PM_REMOVE)
        if thread_message is not None:
            if thread_message.hwnd or thread_message.message not in _PASSIVE_NOTICES:
                _reject_outside_receiver(thread_message)
            continue

        for first, last in _QUEUE_AUDIT_RANGES:
            queued = checked_peek(None, first, last, _PM_NOREMOVE)
            if queued is None:
                continue
            if queued.hwnd != handle or not first <= queued.message <= last:
                _reject_outside_receiver(queued)
            # New receiver traffic arrived during the audit. Drain it through the unfiltered
            # receiver path so that a ranged peek cannot reorder it with other receiver messages.
            break
        else:
            return


def _receive_left(commands, output):
    user = ct.WinDLL("user32", use_last_error=True)
    # OpenAI-Codex_SourceCode04: match the parent thread's per-monitor V2 coordinates
    # before creating the owned receiver, and keep that context through teardown.
    set_dpi = _bind(user, "SetThreadDpiAwarenessContext", ct.c_void_p, ct.c_void_p)
    previous_dpi = set_dpi(ct.c_void_p(-4))
    if not previous_dpi:
        raise DirectionProbeFailure("child_win32")
    finished = False
    try:
        _receive_left_in_dpi_context(user, commands, output)
        finished = True
    finally:
        if not set_dpi(previous_dpi) and finished:
            raise DirectionProbeFailure("child_teardown")


def _receive_left_in_dpi_context(user, commands, output):
    window_proc_type = ct.WINFUNCTYPE(ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WindowClass(ct.Structure):
        _fields_ = (
            ("style", wt.UINT), ("wndproc", window_proc_type),
            ("class_extra", ct.c_int), ("window_extra", ct.c_int),
            ("instance", wt.HINSTANCE), ("icon", wt.HICON), ("cursor", wt.HANDLE),
            ("background", wt.HBRUSH), ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR),
        )

    class Message(ct.Structure):
        _fields_ = (
            ("hwnd", wt.HWND), ("message", wt.UINT), ("wParam", wt.WPARAM),
            ("lParam", wt.LPARAM), ("time", wt.DWORD), ("point", wt.POINT),
            ("private", wt.DWORD),
        )

    register = _bind(user, "RegisterClassW", wt.WORD, ct.POINTER(WindowClass))
    create = _bind(
        user, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR,
        wt.DWORD, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.HWND, wt.HMENU,
        wt.HINSTANCE, wt.LPVOID,
    )
    show = _bind(
        user, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ct.c_int, ct.c_int,
        ct.c_int, ct.c_int, wt.UINT,
    )
    destroy = _bind(user, "DestroyWindow", wt.BOOL, wt.HWND)
    foreground = _bind(user, "GetForegroundWindow", wt.HWND)
    default = _bind(
        user, "DefWindowProcW", ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
    )
    peek = _bind(user, "PeekMessageW", wt.BOOL, ct.POINTER(Message), wt.HWND,
                 wt.UINT, wt.UINT, wt.UINT)
    dispatch = _bind(user, "DispatchMessageW", ct.c_ssize_t, ct.POINTER(Message))
    in_send_message = _bind(user, "InSendMessageEx", wt.DWORD, wt.LPVOID)
    module = _bind(ct.WinDLL("kernel32", use_last_error=True), "GetModuleHandleW",
                   wt.HMODULE, wt.LPCWSTR)
    events = []
    armed = False
    violation = None
    closing = False
    queued_key = None

    @window_proc_type
    def receive(handle, message, key, flags):
        nonlocal queued_key, violation
        if _KEY_RANGE[0] <= message <= _KEY_RANGE[1]:
            current_key, queued_key = queued_key, None
            if (current_key != (handle, message, key, flags) or in_send_message(None)
                    or not armed or key != _LEFT):
                violation = violation or "child_input"
            elif (message == _KEY_DOWN and not events
                  and flags & 0xFFFFFFFF == _DOWN_FLAGS and foreground() == handle):
                events.append("down")
            elif message == _KEY_UP and events == ["down"] and flags & 0xFFFFFFFF == _UP_FLAGS:
                events.append("up")
            else:
                violation = violation or "child_input"
            return 0
        if _other_receiver_input(message):
            violation = violation or "child_input"
            return 0
        if message == _WM_CLOSE:
            violation = violation or "child_lifecycle"
            return 0
        if message in _WINDOW_DESTRUCTION and not closing:
            violation = violation or "child_lifecycle"
        return default(handle, message, key, flags)

    instance = module(None)
    window_class = WindowClass(0, receive, 0, 0, instance, None, None, 6, None, _WINDOW_CLASS)
    if not instance or not register(ct.byref(window_class)):
        raise DirectionProbeFailure("child_register")
    handle = create(
        0, _WINDOW_CLASS, _WINDOW_TITLE, 0x00C00000, 352, 96, 192, 144,
        None, None, instance, None,
    )
    if not handle:
        raise DirectionProbeFailure("child_create")

    def peek_message(window, first, last, mode):
        message = Message()
        return message if peek(ct.byref(message), window, first, last, mode) else None

    def dispatch_receiver_message(message):
        nonlocal queued_key
        if _KEY_RANGE[0] <= message.message <= _KEY_RANGE[1]:
            queued_key = (message.hwnd, message.message, message.wParam, message.lParam)
        try:
            dispatch(ct.byref(message))
        finally:
            queued_key = None

    def check_violation():
        if violation is not None:
            raise DirectionProbeFailure(violation)

    def drain_window_messages():
        _drain_receiver_queue(
            handle, peek_message, dispatch_receiver_message, check_violation,
        )

    probe_finished = False
    try:
        # Keep the real handoff to the child exclusively in the production adapter.
        # SWP_SHOWWINDOW | SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOMOVE | SWP_NOSIZE.
        if not show(handle, None, 0, 0, 0, 0, 0x57) or foreground() == handle:
            raise DirectionProbeFailure("child_show")
        drain_window_messages()
        _send(output, f"WINDOW {handle}".encode("ascii"))
        deadline = time.monotonic() + _RECEIVER_LIMIT
        finish_at = None
        while time.monotonic() < deadline:
            drain_window_messages()
            command = commands.poll()
            if command is not None:
                # Consume posted messages already queued before the pipe checkpoint.
                drain_window_messages()
                if command == b"ARM" and not armed and not events and foreground() != handle:
                    armed = True
                    _send(output, b"ARMED")
                elif command == b"CHECK" and armed and finish_at is None:
                    if not events:
                        _send(output, b"EMPTY")
                    elif events == ["down", "up"]:
                        _send(output, b"PAIR")
                    else:
                        raise DirectionProbeFailure("child_input")
                elif command == b"FINISH" and armed and events == ["down", "up"] and finish_at is None:
                    finish_at = time.monotonic() + 0.15
                else:
                    raise DirectionProbeFailure("child_protocol")
            if finish_at is not None and time.monotonic() >= finish_at:
                drain_window_messages()
                break
            time.sleep(_POLL_INTERVAL)
        else:
            raise DirectionProbeFailure("child_protocol")
        probe_finished = True
    except _PipeClosed:
        raise DirectionProbeFailure("child_protocol") from None
    finally:
        closing = True
        if not destroy(handle) and probe_finished:
            raise DirectionProbeFailure("child_teardown")
    if violation is not None:
        raise DirectionProbeFailure(violation)
    _send(output, b"DONE")


def _receiver_main():
    phase = "child_startup"
    try:
        _require_hosted()
        phase = "child_stdio"
        import msvcrt

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
        commands = _PipeLines(sys.stdin.buffer)
        output = sys.stdout.buffer
        phase = "child_win32"
        _receive_left(commands, output)
    except DirectionProbeFailure as failure:
        return _RECEIVER_PHASE_EXITS.get(failure.args[0], _RECEIVER_PHASE_EXITS[phase])
    except Exception:
        return _RECEIVER_PHASE_EXITS[phase]
    return 0


def _window_checks(api):
    user = ct.WinDLL("user32", use_last_error=True)
    get_ancestor = _bind(user, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
    get_rect = _bind(user, "GetWindowRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
    enum_proc = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    enum_windows = _bind(user, "EnumWindows", wt.BOOL, enum_proc, wt.LPARAM)

    def owner(handle):
        pid = wt.DWORD()
        thread = api.GetWindowThreadProcessId(handle, ct.byref(pid))
        if not thread or get_ancestor(handle, 2) != handle:  # GA_ROOT
            return 0
        return pid.value

    def rect(handle):
        bounds = wt.RECT()
        if not get_rect(handle, ct.byref(bounds)):
            raise RuntimeError("Window bounds unavailable")
        if bounds.left >= bounds.right or bounds.top >= bounds.bottom:
            raise RuntimeError("Window bounds are empty")
        return bounds.left, bounds.top, bounds.right, bounds.bottom

    def uncovered(handle, target_bounds):
        remaining = 256
        clear = False

        @enum_proc
        def inspect(other, _parameter):
            nonlocal remaining, clear
            remaining -= 1
            if remaining < 0:
                return False
            if other == handle:
                clear = True
                return False
            try:
                return (
                    not api.IsWindowVisible(other) or api.IsIconic(other)
                    or not _overlaps(rect(other), target_bounds)
                )
            except Exception:
                return False

        enum_windows(inspect, 0)
        return clear

    return get_ancestor, owner, rect, uncovered


def _overlaps(first, second):
    return (max(first[0], second[0]) < min(first[2], second[2])
            and max(first[1], second[1]) < min(first[3], second[3]))


def _receiver_handle(hello, child_pid, get_ancestor, owner):
    match = re.fullmatch(rb"WINDOW ([1-9][0-9]{0,19})", hello)
    if match is None:
        raise DirectionProbeFailure("handshake")
    handle = int(match[1])
    if handle > (1 << (8 * ct.sizeof(wt.HWND))) - 1:
        raise DirectionProbeFailure("identity")
    try:
        root = get_ancestor(handle, 2)  # GA_ROOT
    except (OSError, ValueError):
        raise DirectionProbeFailure("identity") from None
    if root != handle:
        raise DirectionProbeFailure("identity")
    try:
        actual_pid = owner(handle)
    except (OSError, ValueError):
        raise DirectionProbeFailure("pid_hwnd") from None
    if actual_pid != child_pid:
        raise DirectionProbeFailure("pid_hwnd")
    return handle


def _dispatch_failure_phase(failure):
    from shadowplayer_worker.devices.window_action import OutcomeCode

    code = failure.args[0] if len(failure.args) == 1 and type(failure.args[0]) is str else None
    if code == "DIRECTION_PROBE_GATE" and type(failure.outcome_code) is OutcomeCode:
        return {
            OutcomeCode.APP_NOT_FOREGROUND: "dispatch_app_focus",
            OutcomeCode.FOCUS_DENIED: "dispatch_focus_denied",
            OutcomeCode.TARGET_NOT_FOREGROUND: "dispatch_target_focus",
            OutcomeCode.REGION_OBSCURED: "visibility",
            OutcomeCode.TARGET_CHANGED: "rediscovery",
            OutcomeCode.EXPIRED: "dispatch_expired",
            OutcomeCode.CONTEXT_CHANGED: "dispatch_context",
            OutcomeCode.INVALID_CONTEXT: "dispatch_context",
            OutcomeCode.REPLAYED: "dispatch_replay",
            OutcomeCode.BUSY: "dispatch_busy",
            OutcomeCode.API_FAILED: "dispatch_api",
            OutcomeCode.PARTIAL_ACTION: "dispatch_partial",
            OutcomeCode.QUEUED_UNVERIFIED: "dispatch_unverified",
        }.get(failure.outcome_code, "dispatch")
    return {
        "DIRECTION_PROBE_OWNERSHIP": "rediscovery",
        "DIRECTION_PROBE_FOCUS": "focus",
        "DIRECTION_PROBE_VISIBILITY": "visibility",
        "DIRECTION_PROBE_EVENTS": "receipt",
        "DIRECTION_PROBE_REPLAY": "dispatch_replay",
    }.get(code, "dispatch")


def _probe_process(root, api, windows, parent, child, run_direction_probe):
    from direction_probe import DirectionProbeError
    from shadowplayer_worker.devices.window_action import WindowIdentitySnapshot
    from shadowplayer_worker.devices.window_action_win32 import Win32WindowActionAdapter

    get_ancestor, owner, rect, uncovered = windows
    phase = "child_startup"
    receipt_failure = None
    try:
        if child.stdin is None or child.stdout is None:
            raise DirectionProbeFailure(phase)
        incoming = _PipeLines(child.stdout)
        deadline = time.monotonic() + 9.0
        phase = "handshake"
        hello = _read_receiver(child, incoming, min(deadline, time.monotonic() + 5.0), phase,
                               closed_phase="child_startup")
        code = child.poll()
        if code is not None:
            raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(code, "child_startup"))
        handle = _receiver_handle(hello, child.pid, get_ancestor, owner)
        phase = "identity"
        target = WindowIdentitySnapshot.from_selected_target(api.identify(handle))
        if (target.handle != handle or target.pid != child.pid
                or target.kind != _WINDOW_CLASS or target.title != _WINDOW_TITLE):
            raise DirectionProbeFailure(phase)

        def assert_owned():
            if child.poll() is not None or owner(handle) != child.pid:
                return False
            current = api.identify(handle)
            return (current is not None
                    and WindowIdentitySnapshot.from_selected_target(current) == target
                    and child.poll() is None and owner(handle) == child.pid)

        def exchange(command, *, receipt_phase=None):
            if time.monotonic() >= deadline:
                raise TimeoutError("Direction probe deadline expired")
            _send(child.stdin, command)
            return _read_receiver(
                child, incoming, min(deadline, time.monotonic() + 1.0), receipt_phase or phase,
            )

        def read_events():
            nonlocal receipt_failure
            try:
                result = exchange(b"CHECK", receipt_phase="receipt")
            except DirectionProbeFailure as failure:
                receipt_failure = failure.args[0]
                raise
            if result == b"EMPTY":
                return ()
            if result == b"PAIR":
                return "down", "up"
            raise DirectionProbeFailure("receipt")

        phase = "focus"
        if (owner(parent) != os.getpid() or api.GetForegroundWindow() != parent
                or not root.winfo_viewable()):
            raise DirectionProbeFailure(phase)
        phase = "visibility"
        target_bounds = rect(handle)
        monitor = target.geometry.monitor_bounds
        if (not api.IsWindowVisible(handle) or api.IsIconic(handle)
                or _overlaps(rect(parent), target_bounds)
                or not (monitor[0] <= target_bounds[0] < target_bounds[2] <= monitor[2]
                        and monitor[1] <= target_bounds[1] < target_bounds[3] <= monitor[3])
                or not uncovered(handle, target_bounds)):
            raise DirectionProbeFailure(phase)
        phase = "receipt"
        if exchange(b"ARM") != b"ARMED" or read_events() != ():
            raise DirectionProbeFailure(phase)
        phase = "focus"
        if owner(parent) != os.getpid() or api.GetForegroundWindow() != parent:
            raise DirectionProbeFailure(phase)
        phase = "rediscovery"
        if assert_owned() is not True:
            raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(child.poll(), phase))
        phase = "visibility"
        if (rect(handle) != target_bounds or _overlaps(rect(parent), target_bounds)
                or not uncovered(handle, target_bounds)):
            raise DirectionProbeFailure(phase)

        phase = "dispatch"
        run_direction_probe(
            adapter=Win32WindowActionAdapter(api), target=target, child_pid=child.pid,
            assert_owned=assert_owned, read_events=read_events,
        )
        phase = "rediscovery"
        if assert_owned() is not True:
            raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(child.poll(), phase))
        phase = "receipt"
        if (api.GetForegroundWindow() != handle or read_events() != ("down", "up")
                or exchange(b"FINISH") != b"DONE"):
            raise DirectionProbeFailure(phase)
        phase = "shutdown"
        code = child.wait(timeout=1.0)
        if code != 0 or child.stdout.read(1) != b"":
            raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(code, phase))
    except DirectionProbeFailure:
        raise
    except DirectionProbeError as failure:
        diagnostic = _dispatch_failure_phase(failure)
        if diagnostic == "receipt" and receipt_failure is not None:
            diagnostic = receipt_failure
        raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(child.poll(), diagnostic)) from None
    except Exception:
        raise DirectionProbeFailure(_RECEIVER_EXIT_PHASES.get(child.poll(), phase)) from None


def _close_child(child):
    try:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=1.0)
    finally:
        try:
            if child.stdin is not None:
                child.stdin.close()
        finally:
            if child.stdout is not None:
                child.stdout.close()


def run_windows_direction_probe(run_direction_probe):
    """Run outside the existing synthetic inputs and their mock context."""
    _require_hosted()
    import tkinter as tk
    from shadowplayer_worker.app.scope_preview import Windows, thread_dpi_awareness_context

    api = Windows()
    with thread_dpi_awareness_context(api.SetThreadDpiAwarenessContext) as active:
        if not active:
            raise DirectionProbeFailure("setup")
        root = tk.Tk()
        probe_finished = False
        try:
            root.geometry("172x108+48+96")
            root.update()
            windows = _window_checks(api)
            get_ancestor, owner, _rect, _uncovered = windows
            parent = get_ancestor(root.winfo_id(), 2)
            if not parent or owner(parent) != os.getpid() or not root.winfo_viewable():
                raise DirectionProbeFailure("focus")
            root.focus_force()
            if api.GetForegroundWindow() != parent:
                raise DirectionProbeFailure("focus")
            child = _start_receiver()
            child_finished = False
            try:
                _probe_process(root, api, windows, parent, child, run_direction_probe)
                child_finished = True
            finally:
                try:
                    _close_child(child)
                except (OSError, subprocess.TimeoutExpired):
                    if child_finished:
                        raise DirectionProbeFailure("shutdown") from None
            probe_finished = True
        finally:
            try:
                root.destroy()
            except tk.TclError:
                if probe_finished:
                    raise DirectionProbeFailure("shutdown") from None


if __name__ == "__main__":
    raise SystemExit(_receiver_main())


# Signature: OpenAI-Codex_SourceCode04
