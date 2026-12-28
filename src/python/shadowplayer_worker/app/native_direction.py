"""One confirmed, selected-window direction handoff. OpenAI-Codex_DirectionGate.

The monitor owns authorization, displayed-frame identity and revocation. Call
only after consuming its single still under the monitor lock. No capture occurs
here. The gate owns the focus handoff and the fixed press/release pair.
"""

import io
import os
import re
import stat
import time
import sys

from shadowplayer_worker.app.native_monitor import _Authorization, _foreground, _same_target
from shadowplayer_worker.devices.window_action import (
    Direction,
    OutcomeStatus,
    WindowActionContext,
    WindowActionGate,
    WindowIdentitySnapshot,
)


# OpenAI-Codex_DirectionGate: fixed control lines on inherited process pipes only.
_MARKERS = {"focus": b"!sp-direction-focus-v1\n", "press": b"!sp-direction-press-v1\n"}
_GO = b"!sp-direction-go-v1\n"


def _windows_pipe_handle(fd, parent):
    # OpenAI-Codex_DirectionUnitFix: verify only the opposite endpoint's PID.
    reason = "pipe_type"
    try:
        import ctypes
        from ctypes import wintypes
        import msvcrt

        if type(fd) is not int or fd < 0:
            raise ValueError
        raw_handle = msvcrt.get_osfhandle(fd)
        if type(raw_handle) is not int or raw_handle in (-1, -2, 0):
            raise ValueError
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = wintypes.HANDLE(raw_handle)
        get_type = kernel.GetFileType
        get_type.argtypes, get_type.restype = [wintypes.HANDLE], wintypes.DWORD
        if get_type(handle) != 3:  # FILE_TYPE_PIPE
            raise ValueError

        reason = "pipe_info"
        info = kernel.GetNamedPipeInfo
        info.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.DWORD)] * 4
        info.restype = wintypes.BOOL
        flags, instances = wintypes.DWORD(), wintypes.DWORD()
        if not info(handle, ctypes.byref(flags), None, None, ctypes.byref(instances)):
            raise ValueError
        reason = "pipe_instance"
        if instances.value != 1:
            raise ValueError
        reason = "pipe_mode"
        if flags.value & ~1:  # Only PIPE_SERVER_END is allowed for a byte pipe.
            raise ValueError

        server_end = bool(flags.value & 1)
        reason = "pipe_client_pid" if server_end else "pipe_server_pid"
        query = (kernel.GetNamedPipeClientProcessId if server_end
                 else kernel.GetNamedPipeServerProcessId)
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
        query.restype = wintypes.BOOL
        pid = wintypes.ULONG()
        if not query(handle, ctypes.byref(pid)):
            raise ValueError
        reason = "pipe_parent"
        if type(parent) is not int or parent <= 0 or pid.value != parent:
            raise ValueError
    except Exception:
        # Keep diagnostics fixed and never expose handles, PIDs or OS messages.
        raise ValueError(reason) from None

def _checkpoint_pipes():
    parent = os.getppid()
    if parent <= 0 or parent == os.getpid():
        raise ValueError("A parent process is required")
    reader, writer = sys.stdin.buffer, sys.stdout.buffer
    read_fd, write_fd = reader.fileno(), writer.fileno()
    if (type(read_fd) is not int or type(write_fd) is not int
            or read_fd == write_fd or os.isatty(read_fd) or os.isatty(write_fd)):
        raise ValueError("Pipe streams are required")
    for fd in (read_fd, write_fd):
        if sys.platform == "win32":
            _windows_pipe_handle(fd, parent)
        elif sys.platform == "linux":
            # Inspect only this process's descriptor metadata, never file contents.
            if (not stat.S_ISFIFO(os.fstat(fd).st_mode)
                    or re.fullmatch(r"pipe:\[[0-9]+\]", os.readlink(f"/proc/self/fd/{fd}")) is None):
                raise ValueError("An anonymous pipe is required")
        else:
            raise ValueError("Unsupported pipe platform")
    return reader, writer, read_fd


def _pipe_pending(fd):
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        import msvcrt

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        peek = kernel.PeekNamedPipe
        peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        peek.restype = wintypes.BOOL
        available = wintypes.DWORD()
        if not peek(msvcrt.get_osfhandle(fd), None, 0, None, ctypes.byref(available), None):
            raise OSError("Pipe unavailable")
        return available.value
    import array
    import fcntl
    import termios

    available = array.array("i", [0])
    fcntl.ioctl(fd, termios.FIONREAD, available, True)
    return available[0]


def _wait_checkpoint_reply(fd):
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if _pipe_pending(fd) >= len(_GO):
            return True
        time.sleep(0.01)
    return False


def _direction_checkpoint(stage: str) -> bool:
    if type(stage) is not str or stage not in _MARKERS:
        return False
    try:
        reader, writer, fd = _checkpoint_pipes()
        marker = _MARKERS[stage]
        if writer.write(marker) != len(marker):
            return False
        writer.flush()
        if not _wait_checkpoint_reply(fd):
            return False
        # Read one complete bounded command, including a legal STOP.
        read_once = getattr(reader, "read1", None)
        if not callable(read_once):
            if type(reader) is not io.FileIO:
                return False
            read_once = reader.read
        if sys.platform == "win32":
            # The inherited read handle need not grant FILE_WRITE_ATTRIBUTES.
            if not len(_GO) <= _pipe_pending(fd) <= 48:
                return False
            reply = read_once(48)
        else:
            # Linux restores the original flags even when the single read fails.
            blocking = os.get_blocking(fd)
            os.set_blocking(fd, False)
            try:
                reply = read_once(48)
            finally:
                os.set_blocking(fd, blocking)
        return type(reply) is bytes and reply == _GO and _pipe_pending(fd) == 0
    except Exception:
        return False


def _adapter(backend):
    if sys.platform == "win32":
        from shadowplayer_worker.devices.window_action_win32 import Win32WindowActionAdapter

        return Win32WindowActionAdapter(backend)
    if sys.platform == "linux":
        from shadowplayer_worker.devices.window_action_linux import LinuxWindowActionAdapter

        return LinuxWindowActionAdapter(backend)
    raise ValueError("Unsupported platform")


def _context(authorization, frame_id, captured_at, direction, application_pid):
    if type(authorization) is not _Authorization:
        raise ValueError("A monitor authorization is required")
    if type(frame_id) is not int or not 0 < frame_id < 2**53:
        raise ValueError("Invalid frame")
    if type(direction) is not str:
        raise ValueError("Invalid direction")
    direction = Direction(direction)
    target = WindowIdentitySnapshot.from_selected_target(authorization.target)
    foreground_pid = getattr(authorization.foreground, "pid", None)
    if (type(application_pid) is not int or application_pid <= 0
            or application_pid == os.getpid() or target.pid == os.getpid()
            or type(foreground_pid) is not int
            or foreground_pid != application_pid):
        raise ValueError("The original application foreground is required")
    width, height = target.client_size
    rect = authorization.rect if authorization.rect is not None else (0, 0, width, height)
    if (type(rect) is not tuple or len(rect) != 4
            or any(type(value) is not int for value in rect)):
        raise ValueError("Invalid authorized region")
    left, top, right, bottom = rect
    if (type(authorization.width) is not int or type(authorization.height) is not int
            or (right - left, bottom - top) != (authorization.width, authorization.height)
            or not (0 <= left < right <= width and 0 <= top < bottom <= height)):
        raise ValueError("Invalid authorized region")
    if type(authorization.masks) is not tuple or len(authorization.masks) > 64:
        raise ValueError("Invalid masks")
    masks = []
    for mask in authorization.masks:
        if (type(mask) is not tuple or len(mask) != 4
                or any(type(value) is not int for value in mask)):
            raise ValueError("Invalid masks")
        x1, y1, x2, y2 = mask
        if not (0 <= x1 < x2 <= authorization.width
                and 0 <= y1 < y2 <= authorization.height):
            raise ValueError("Invalid masks")
        masks.append((left + x1, top + y1, left + x2, top + y2))
    # The monitor has already consumed this frame. This gate lives for one call.
    return WindowActionContext(
        target=target, application_pid=application_pid, source_rect=rect,
        masks=tuple(masks), scope_generation=1, frame_id=frame_id,
        direction=direction, captured_at=captured_at,
    )


class _CheckpointPort:
    def __init__(self, port, backend, authorization, current):
        self.port = port
        self.backend = backend
        self.authorization = authorization
        self.current = current
        self.focus_started = False

    def _application_is_foreground(self, pid):
        return self.port._application_is_foreground(pid)

    def _target_is_current(self, target):
        return self.port._target_is_current(target)

    def _target_scope_is_uncovered(self, target, rect):
        return self.port._target_scope_is_uncovered(target, rect)

    def _request_target_foreground(self, target):
        if self.focus_started:
            return False
        self.focus_started = True
        if (_direction_checkpoint("focus") is not True
                or self.current() is None
                or not _same_target(self.authorization.foreground, _foreground(self.backend))):
            return False
        if self.port._request_target_foreground(target) is not True:
            return False
        # The press acknowledgement is the only action commit point.
        return _direction_checkpoint("press") is True and self.current() is not None

    def _target_is_foreground(self, target):
        return self.port._target_is_foreground(target)

    def _post_direction(self, target, direction, pressed):
        return self.port._post_direction(target, direction, pressed)


def dispatch_direction(backend, authorization, *, frame_id, captured_at, direction,
                       clock, parent_pid=None, adapter_factory=None) -> str:
    """Return queue status only. Injection arguments are for synthetic tests.

    The caller must consume the still before calling and never retry this result.
    A failure after entering attempt is ambiguous and must remain unknown.
    """
    gate = request = None
    attempted = False
    try:
        if parent_pid is not None and adapter_factory is None:
            return "rejected"
        application_pid = os.getppid() if parent_pid is None else parent_pid
        context = _context(authorization, frame_id, captured_at, direction, application_pid)

        def current():
            try:
                pid = os.getppid() if parent_pid is None else parent_pid
                if pid != application_pid:
                    return None
                value = _context(authorization, frame_id, captured_at, direction, pid)
                return value if value == context else None
            except Exception:
                return None

        gate = WindowActionGate(clock=clock)
        request = gate.prepare(context)
        permit = gate.confirm(request, True)
        if permit is None:
            return "rejected"
        factory = _adapter if adapter_factory is None else adapter_factory
        port = _CheckpointPort(factory(backend), backend, authorization, current)
        attempted = True
        outcome = gate.attempt(request, permit, port, current_context=current)
        if outcome.status is OutcomeStatus.QUEUED:
            return "queued"
        if outcome.status is OutcomeStatus.REJECTED:
            return "rejected"
        return "unknown"
    except Exception:
        return "unknown" if attempted else "rejected"
    finally:
        if gate is not None and request is not None:
            gate.cancel(request)


# Signature: OpenAI-Codex_DirectionGate
