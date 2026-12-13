"""Windows Explorer file-drop bridge for the learning-data tree. OpenAI-Codex."""

from __future__ import annotations

import ntpath
from pathlib import Path
import sys


def _reject_nonlocal_prefix(raw: str) -> None:
    windows_path = raw.replace("/", "\\")
    if (windows_path.startswith("\\\\") or windows_path.startswith("\\??\\")
            or windows_path.casefold().startswith("\\device\\")):
        raise ValueError("Only local drive paths can be dropped; UNC and device paths are blocked")


def _is_remote_drive(raw: str, platform: str) -> bool:
    if platform != "win32":
        return False
    drive, _tail = ntpath.splitdrive(raw)
    if not drive:
        return True
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetDriveTypeW.argtypes = (ctypes.c_wchar_p,)
    kernel32.GetDriveTypeW.restype = ctypes.c_uint
    return kernel32.GetDriveTypeW(drive + "\\") == 4


def ensure_local_drop_path(raw, *, platform=None, remote_drive_check=None) -> str:
    """Reject remote and device paths before constructing or resolving a Path."""
    platform = platform or sys.platform
    remote_drive_check = remote_drive_check or _is_remote_drive
    if not isinstance(raw, (str, Path)):
        raise ValueError("The dropped path value is not supported")
    raw_text = str(raw)
    _reject_nonlocal_prefix(raw_text)
    if remote_drive_check(raw_text, platform):
        raise ValueError("Mapped network drives are blocked; choose a local drive path")
    path = Path(raw_text)
    if not path.is_absolute():
        raise ValueError("Dropped paths must be absolute local paths")
    return raw_text


def normalize_drop_paths(paths, *, platform=None, remote_drive_check=None) -> tuple[Path, ...]:
    """Accept only distinct absolute paths supplied by a native file drop."""
    platform = platform or sys.platform
    remote_drive_check = remote_drive_check or _is_remote_drive
    normalized = []
    seen = set()
    for raw in paths:
        if not isinstance(raw, (str, Path)):
            raise ValueError("The drop contained an unsupported path value")
        raw_text = ensure_local_drop_path(
            raw, platform=platform, remote_drive_check=remote_drive_check,
        )
        path = Path(raw_text)
        key = str(path.resolve(strict=False)).casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(path)
    if not normalized:
        raise ValueError("Drop one or more files or folders")
    return tuple(normalized)


class NativeFileDropTarget:
    """Attach WM_DROPFILES to a Tk widget without third-party packages."""

    def __init__(self, widget, on_paths, *, on_error=None, platform=None, api=None):
        self.widget = widget
        self.on_paths = on_paths
        self.on_error = on_error
        self.platform = platform or sys.platform
        self.api = api
        self.hwnd = None
        self.available = False
        self._destroyed = False
        if self.platform == "win32":
            widget.bind("<Map>", self._on_map, add="+")
            widget.bind("<Destroy>", self._on_destroy, add="+")
        elif self.on_error is not None:
            self.on_error("Windows Explorer drop is unavailable here; use Import file or Import folder.")

    def _on_map(self, _event=None):
        if self._destroyed or self.hwnd is not None or self.platform != "win32":
            return
        try:
            if self.api is None:
                self.api = _WindowsDropApi()
            self.hwnd = int(self.widget.winfo_id())
            self.api.register(self.hwnd, self.dispatch, self.report_error)
            self.available = True
        except Exception as error:
            self.hwnd = None
            self.available = False
            if self.on_error is not None:
                self.on_error(f"Explorer drop could not be enabled; manual import remains available. {error}")

    def _on_destroy(self, event):
        if getattr(event, "widget", None) is self.widget:
            self._destroyed = True
            self.detach()

    def dispatch(self, paths):
        try:
            self.on_paths(normalize_drop_paths(paths, platform=self.platform))
        except Exception as error:
            if self.on_error is not None:
                self.on_error(f"Drop rejected; no workspace files were changed. {error}")

    def report_error(self, error):
        if self.on_error is not None:
            self.on_error(f"Drop rejected; no workspace files were changed. {error}")

    def detach(self):
        if self.hwnd is not None and self.api is not None:
            self.api.unregister(self.hwnd)
        self.hwnd = None
        self.available = False


class _WindowsDropApi:
    """Small ctypes wrapper around the shell's legacy HDROP message contract."""

    WM_DROPFILES = 0x0233
    SUBCLASS_ID = 0x53504C59

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows Explorer drop is only available on Windows")
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        self.wintypes = wintypes
        self.shell = ctypes.WinDLL("shell32", use_last_error=True)
        self.comctl = ctypes.WinDLL("comctl32", use_last_error=True)
        self.shell.DragAcceptFiles.argtypes = (wintypes.HWND, wintypes.BOOL)
        self.shell.DragAcceptFiles.restype = None
        self.shell.DragQueryFileW.argtypes = (
            wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT,
        )
        self.shell.DragQueryFileW.restype = wintypes.UINT
        self.shell.DragFinish.argtypes = (wintypes.HANDLE,)
        self.shell.DragFinish.restype = None
        self.comctl.SetWindowSubclass.argtypes = (
            wintypes.HWND, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t,
        )
        self.comctl.SetWindowSubclass.restype = wintypes.BOOL
        self.comctl.RemoveWindowSubclass.argtypes = (
            wintypes.HWND, ctypes.c_void_p, ctypes.c_size_t,
        )
        self.comctl.RemoveWindowSubclass.restype = wintypes.BOOL
        self.comctl.DefSubclassProc.argtypes = (
            wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
        )
        self.comctl.DefSubclassProc.restype = ctypes.c_ssize_t
        self._callbacks = {}

    def register(self, hwnd, dispatch, on_error=None):
        ctypes = self.ctypes
        wintypes = self.wintypes
        callback_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
            ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_size_t, ctypes.c_size_t,
        )

        def procedure(window, message, wparam, lparam, subclass_id, _reference):
            if message == self.WM_DROPFILES:
                drop_handle = wintypes.HANDLE(wparam)
                try:
                    count = self.shell.DragQueryFileW(drop_handle, 0xFFFFFFFF, None, 0)
                    paths = []
                    for index in range(count):
                        length = self.shell.DragQueryFileW(drop_handle, index, None, 0)
                        buffer = ctypes.create_unicode_buffer(length + 1)
                        self.shell.DragQueryFileW(drop_handle, index, buffer, length + 1)
                        paths.append(buffer.value)
                    dispatch(paths)
                except Exception as error:
                    if on_error is not None:
                        on_error(error)
                finally:
                    self.shell.DragFinish(drop_handle)
                return 0
            return self.comctl.DefSubclassProc(window, message, wparam, lparam)

        callback = callback_type(procedure)
        if not self.comctl.SetWindowSubclass(hwnd, callback, self.SUBCLASS_ID, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        self.shell.DragAcceptFiles(hwnd, True)
        self._callbacks[hwnd] = callback

    def unregister(self, hwnd):
        callback = self._callbacks.pop(hwnd, None)
        if callback is None:
            return
        self.shell.DragAcceptFiles(hwnd, False)
        self.comctl.RemoveWindowSubclass(hwnd, callback, self.SUBCLASS_ID)
