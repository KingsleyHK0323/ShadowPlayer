"""Platform-native local file-drop bridge for the learning-data tree. OpenAI-Codex."""

from __future__ import annotations

import ntpath
from pathlib import Path
import sys

from shadowplayer_worker.privacy.linux_storage import require_local_path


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
    if platform.startswith("linux"):
        require_local_path(path)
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
        resolved = str(path.resolve(strict=False))
        key = ntpath.normcase(resolved) if platform == "win32" else resolved
        if key in seen:
            continue
        seen.add(key)
        normalized.append(path)
    if not normalized:
        raise ValueError("Drop one or more files or folders")
    return tuple(normalized)


class NativeFileDropTarget:
    """Attach the platform's local file-drop bridge to a Tk widget."""

    def __init__(self, widget, on_paths, *, on_error=None, platform=None, api=None,
                 linux_api=None):
        self.widget = widget
        self.on_paths = on_paths
        self.on_error = on_error
        self.platform = platform or sys.platform
        self.api = api
        self.linux_api = linux_api
        self._linux_after = None
        self._linux_disabled = False
        self.hwnd = None
        self.available = False
        self._destroyed = False
        if self.platform == "win32":
            widget.bind("<Map>", self._on_map, add="+")
            widget.bind("<Destroy>", self._on_destroy, add="+")
        elif self.platform.startswith("linux"):
            widget.bind("<Map>", self._on_map, add="+")
            widget.bind("<Configure>", self._on_configure, add="+")
            widget.bind("<Destroy>", self._on_destroy, add="+")
            try:
                if widget.winfo_ismapped():
                    self._on_map()
            except Exception:
                pass
        elif self.on_error is not None:
            self.on_error("Windows Explorer drop is unavailable here; use Import file or Import folder.")

    def _on_map(self, _event=None):
        if self._destroyed:
            return
        if self.platform.startswith("linux"):
            self._start_linux()
            return
        if self.hwnd is not None or self.platform != "win32":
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

    def _start_linux(self):
        if self._destroyed or self._linux_disabled:
            return
        if self.linux_api is not None:
            if self._linux_after is None:
                self.available = True
                self._poll_linux()
            return
        try:
            from shadowplayer_worker.workspace.linux_xdnd import LinuxXdndTarget

            self.linux_api = LinuxXdndTarget(self.widget, self.dispatch, self.report_error)
            self.available = True
            self._poll_linux()
        except Exception:
            self.linux_api = None
            self.available = False
            self._linux_disabled = True
            if self.on_error is not None:
                self.on_error("Local X11 file drop is unavailable; use Import file or Import folder.")

    def _on_configure(self, _event=None):
        if self._destroyed or self.linux_api is None:
            return
        try:
            self.linux_api.configure()
        except Exception:
            self._disable_linux()

    def _poll_linux(self):
        if self._destroyed or self.linux_api is None:
            return
        self._linux_after = None
        try:
            self.linux_api.poll()
            self._linux_after = self.widget.after(25, self._poll_linux)
        except Exception:
            self._disable_linux()

    def _disable_linux(self):
        api, self.linux_api = self.linux_api, None
        self._linux_disabled = True
        self.available = False
        if self._linux_after is not None:
            try:
                self.widget.after_cancel(self._linux_after)
            except Exception:
                pass
            self._linux_after = None
        if api is not None:
            try:
                api.close()
            except Exception:
                pass
        if self.on_error is not None:
            self.on_error("Local X11 file drop stopped; manual import remains available.")

    def _on_destroy(self, event):
        if getattr(event, "widget", None) is self.widget:
            self._destroyed = True
            self.detach()

    def dispatch(self, paths):
        try:
            result = self.on_paths(normalize_drop_paths(paths, platform=self.platform))
            return result is not False
        except Exception as error:
            if self.on_error is not None:
                if self.platform.startswith("linux"):
                    self.on_error("Drop rejected; no workspace files were changed.")
                else:
                    self.on_error(f"Drop rejected; no workspace files were changed. {error}")
            return False

    def report_error(self, error):
        if self.on_error is not None:
            self.on_error(f"Drop rejected; no workspace files were changed. {error}")


# Signature: OpenAI-Codex_LinuxData

    def detach(self):
        if self._linux_after is not None:
            try:
                self.widget.after_cancel(self._linux_after)
            except Exception:
                pass
            self._linux_after = None
        if self.linux_api is not None:
            api, self.linux_api = self.linux_api, None
            try:
                api.close()
            except Exception:
                pass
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
# Signature: OpenAI-Codex_LinuxCore
