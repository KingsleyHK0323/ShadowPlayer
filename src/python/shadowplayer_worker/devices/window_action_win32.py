"""Explicitly constructed Win32 adapter for selected-window direction taps.

Importing this module does not load a DLL or inspect a window. Tests and callers
may inject a Win32 call surface. The adapter never exposes arbitrary messages.
OpenAI-Codex
"""

from __future__ import annotations

import ctypes
import os
from typing import Callable

from .window_action import Direction, WindowIdentitySnapshot


_WM_NULL = 0x0000
_HWND_BROADCAST = 0xFFFF
_SMTO_BLOCK = 0x0001
_SMTO_ABORTIFHUNG = 0x0002
_SMTO_ERRORONEXIT = 0x0020
_FOREGROUND_BARRIER_MS = 200
_WM_KEYDOWN = 0x0100
_WM_KEYUP = 0x0101
_VK_AND_SCAN = {
    Direction.UP: (0x26, 0x48),
    Direction.DOWN: (0x28, 0x50),
    Direction.LEFT: (0x25, 0x4B),
    Direction.RIGHT: (0x27, 0x4D),
}
_EXTENDED_KEY_FLAG = 1 << 24
_PREVIOUS_STATE_FLAG = 1 << 30
_TRANSITION_STATE_FLAG = 1 << 31
_MAX_ENUMERATED_WINDOWS = 256


class _NativeWin32Calls:
    """Small private binding created only when the adapter is explicitly built."""

    def __init__(self, user32) -> None:
        from ctypes import wintypes

        self._user32 = user32
        self._pid_type = wintypes.DWORD
        self._rect_type = wintypes.RECT
        self._enum_type = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM,
        )
        self._bind("SetForegroundWindow", wintypes.BOOL, wintypes.HWND)
        self._bind("GetForegroundWindow", wintypes.HWND)
        self._bind(
            "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD),
        )
        self._send_message_timeout = getattr(user32, "SendMessageTimeoutW", None)
        if callable(self._send_message_timeout):
            self._bind(
                "SendMessageTimeoutW", ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
                ctypes.POINTER(ctypes.c_size_t),
            )
        self._bind("GetWindowRect", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        self._bind(
            "EnumWindows", wintypes.BOOL, self._enum_type, wintypes.LPARAM,
        )
        self._bind(
            "PostMessageW", wintypes.BOOL, wintypes.HWND, wintypes.UINT,
            wintypes.WPARAM, wintypes.LPARAM,
        )

    def _bind(self, name, result, *arguments) -> None:
        function = getattr(self._user32, name)
        function.restype = result
        function.argtypes = arguments

    def set_foreground_window(self, target: WindowIdentitySnapshot) -> bool:
        handle = target.handle
        if (not callable(self._send_message_timeout) or target.pid == os.getpid()
                or handle == _HWND_BROADCAST or not 0 < handle < 1 << (8 * ctypes.sizeof(ctypes.c_void_p))):
            return False
        if not _win32_bool(self._user32.SetForegroundWindow(handle)):
            return False
        if self._user32.GetForegroundWindow() == handle:
            return True  # The gate still rechecks the exact window, focus and scope.

        # OpenAI-Codex_SourceCode02: Cross-queue activation can finish after
        # SetForegroundWindow returns. Send only a no-op to the verified HWND.
        process_id = self._pid_type()
        thread_id = self._user32.GetWindowThreadProcessId(handle, ctypes.byref(process_id))
        if thread_id != target.thread or process_id.value != target.pid:
            return False
        message_result = ctypes.c_size_t()
        return _win32_bool(self._send_message_timeout(
            handle, _WM_NULL, 0, 0, _SMTO_BLOCK | _SMTO_ABORTIFHUNG | _SMTO_ERRORONEXIT,
            _FOREGROUND_BARRIER_MS, ctypes.byref(message_result),
        ))

    def window_rect(self, handle: int) -> tuple[int, int, int, int] | None:
        rect = self._rect_type()
        if not _win32_bool(self._user32.GetWindowRect(handle, ctypes.byref(rect))):
            return None
        values = (rect.left, rect.top, rect.right, rect.bottom)
        if any(type(value) is not int for value in values):
            return None
        if values[0] >= values[2] or values[1] >= values[3]:
            return None
        return values

    def enumerate_windows(self, visit: Callable[[int], bool], limit: int) -> tuple[bool, int]:
        count = 0
        callback_error = False

        def callback(hwnd, _lparam):
            nonlocal count, callback_error
            count += 1
            if count > limit:
                return False
            try:
                return visit(int(hwnd)) is True
            except Exception:
                callback_error = True
                return False

        native_callback = self._enum_type(callback)
        complete = _win32_bool(self._user32.EnumWindows(native_callback, 0))
        return complete and not callback_error and count <= limit, count

    def post_fixed_direction(
        self, target: WindowIdentitySnapshot, direction: Direction, pressed: bool,
    ) -> bool:
        if type(direction) is not Direction or type(pressed) is not bool:
            return False
        key_data = _VK_AND_SCAN.get(direction)
        if key_data is None:
            return False
        virtual_key, scan_code = key_data
        message = _WM_KEYDOWN if pressed else _WM_KEYUP
        flags = 1 | (scan_code << 16) | _EXTENDED_KEY_FLAG
        if not pressed:
            flags |= _PREVIOUS_STATE_FLAG | _TRANSITION_STATE_FLAG
        return _win32_bool(
            self._user32.PostMessageW(target.handle, message, virtual_key, flags)
        )


class Win32WindowActionAdapter:
    """Target-specific Win32 calls consumed by ``WindowActionGate`` only."""

    def __init__(self, selected_window_api, *, win32_calls=None) -> None:
        if selected_window_api is None:
            raise ValueError("The verified selected-window API is required")
        if win32_calls is None:
            if os.name != "nt" or not hasattr(ctypes, "WinDLL"):
                raise OSError("Win32 window actions are unavailable on this platform")
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            win32_calls = _NativeWin32Calls(user32)
        for name in (
            "set_foreground_window", "window_rect", "enumerate_windows", "post_fixed_direction",
        ):
            if not callable(getattr(win32_calls, name, None)):
                raise TypeError("The Win32 call surface is incomplete")
        self._selected_window_api = selected_window_api
        self._win32_calls = win32_calls

    def _application_is_foreground(self, application_pid: int) -> bool:
        try:
            handle = self._selected_window_api.GetForegroundWindow()
            pid = self._selected_window_api.foreground_pid()
            return type(handle) is int and handle > 0 and type(pid) is int and pid == application_pid
        except Exception:
            return False

    def _target_is_current(self, target: WindowIdentitySnapshot) -> bool:
        try:
            actual = self._selected_window_api.identify(target.handle)
            snapshot = WindowIdentitySnapshot.from_selected_target(actual)
            return snapshot == target
        except Exception:
            return False

    def _target_scope_is_uncovered(
        self,
        target: WindowIdentitySnapshot,
        source_rect: tuple[int, int, int, int],
    ) -> bool:
        if not self._target_is_current(target):
            return False
        client_left, client_top = target.geometry.client_origin
        screen_rect = (
            client_left + source_rect[0],
            client_top + source_rect[1],
            client_left + source_rect[2],
            client_top + source_rect[3],
        )
        target_seen = False
        obscured = False
        uncertain = False
        visible = getattr(self._selected_window_api, "IsWindowVisible", None)
        iconic = getattr(self._selected_window_api, "IsIconic", None)
        if not callable(visible) or not callable(iconic):
            return False
        if not self._target_is_visible(target, visible, iconic):
            return False

        def visit(handle: int) -> bool:
            nonlocal target_seen, obscured, uncertain
            if type(handle) is not int or handle <= 0:
                uncertain = True
                return False
            if handle == target.handle:
                target_seen = True
                return False
            try:
                visible_state = _as_win32_bool(visible(handle))
                iconic_state = _as_win32_bool(iconic(handle))
                if visible_state is None or iconic_state is None:
                    uncertain = True
                    return False
                if not visible_state or iconic_state:
                    return True
                rect = self._win32_calls.window_rect(handle)
            except Exception:
                uncertain = True
                return False
            if rect is None:
                uncertain = True
                return False
            if _rectangles_intersect(screen_rect, rect):
                obscured = True
                return False
            return True

        try:
            complete, count = self._win32_calls.enumerate_windows(visit, _MAX_ENUMERATED_WINDOWS)
        except Exception:
            return False
        if (type(complete) is not bool or type(count) is not int or count < 1
                or count > _MAX_ENUMERATED_WINDOWS or not target_seen):
            return False
        return not uncertain and not obscured and self._target_is_visible(target, visible, iconic)

    def _target_is_visible(self, target, visible, iconic) -> bool:
        try:
            return (
                _as_win32_bool(visible(target.handle)) is True
                and _as_win32_bool(iconic(target.handle)) is False
                and self._target_is_current(target)
            )
        except Exception:
            return False

    def _request_target_foreground(self, target: WindowIdentitySnapshot) -> bool:
        if not self._target_is_current(target):
            return False
        try:
            return self._win32_calls.set_foreground_window(target) is True
        except Exception:
            return False

    def _target_is_foreground(self, target: WindowIdentitySnapshot) -> bool:
        try:
            handle = self._selected_window_api.GetForegroundWindow()
            pid = self._selected_window_api.foreground_pid()
            return (
                type(handle) is int and handle == target.handle
                and type(pid) is int and pid == target.pid
                and self._target_is_current(target)
            )
        except Exception:
            return False

    def _post_direction(self, target: WindowIdentitySnapshot, direction: Direction, pressed: bool) -> bool:
        if type(direction) is not Direction or type(pressed) is not bool:
            return False
        if pressed and not self._target_is_foreground(target):
            return False
        if not self._target_is_current(target):
            return False
        try:
            return self._win32_calls.post_fixed_direction(target, direction, pressed) is True
        except Exception:
            return False


def _win32_bool(value) -> bool:
    return _as_win32_bool(value) is True


def _as_win32_bool(value) -> bool | None:
    if type(value) is bool:
        return value
    if type(value) is int:
        return value != 0
    return None


def _rectangles_intersect(first, second) -> bool:
    return (
        max(first[0], second[0]) < min(first[2], second[2])
        and max(first[1], second[1]) < min(first[3], second[3])
    )
