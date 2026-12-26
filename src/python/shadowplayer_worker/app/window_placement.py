"""Plan desktop window placement without changing a window or reading its contents."""
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_SourceCode04

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import sys


Rect = tuple[int, int, int, int]
Size = tuple[int, int]
_MIN_COORD = -(1 << 31)
_MAX_COORD = (1 << 31) - 1
# Keep the established Settings clearance when fitting against the usable area.
_HORIZONTAL_CLEARANCE = 40
_VERTICAL_CLEARANCE = 60
_MONITOR_DEFAULTTONEAREST = 2
_PER_MONITOR_AWARE = 2
# Tk's resizable transient uses WS_POPUP | WS_CLIPSIBLINGS | WS_CAPTION | WS_SYSMENU | WS_THICKFRAME.
_SETTINGS_FRAME_STYLE = 0x84CC0000


@dataclass(frozen=True)
class WindowPlacement:
    """One centered window geometry in the caller's desktop coordinate space."""

    x: int
    y: int
    width: int
    height: int


def _screen_integer(value):
    return type(value) is int and _MIN_COORD <= value <= _MAX_COORD


def _valid_rect(rect):
    return (type(rect) is tuple and len(rect) == 4 and all(map(_screen_integer, rect))
            and rect[0] < rect[2] and rect[1] < rect[3])


def _valid_size(size):
    return (type(size) is tuple and len(size) == 2
            and all(_screen_integer(value) and value > 0 for value in size))


def _intersection_area(first, second):
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return max(0, width) * max(0, height)


def _contains_rect(area, rect):
    return (area[0] <= rect[0] and area[1] <= rect[1]
            and rect[2] <= area[2] and rect[3] <= area[3])


def tk_client_rect(root) -> Rect | None:
    """Read an already mapped Tk client rectangle without pumping Tk events."""
    try:
        if not root.winfo_ismapped():
            return None
        left, top = root.winfo_rootx(), root.winfo_rooty()
        width, height = root.winfo_width(), root.winfo_height()
    except Exception:
        # A startup or destroyed Tcl window has no usable placement reference.
        return None
    if (not all(map(_screen_integer, (left, top, width, height)))
            or min(width, height) <= 1):
        return None
    rect = (left, top, left + width, top + height)
    return rect if _valid_rect(rect) else None


def choose_work_area(window_rect: Rect, work_areas: tuple[Rect, ...] | list[Rect]) -> Rect | None:
    """Choose greatest client overlap, then center containment, then input order."""
    if (not _valid_rect(window_rect) or type(work_areas) not in (tuple, list)
            or not work_areas or not all(map(_valid_rect, work_areas))):
        return None
    center_x = window_rect[0] + window_rect[2]
    center_y = window_rect[1] + window_rect[3]
    best_area = None
    best_score = (0, False)
    for area in work_areas:
        left, top, right, bottom = area
        overlap = _intersection_area(window_rect, area)
        contains_center = 2 * left <= center_x < 2 * right and 2 * top <= center_y < 2 * bottom
        score = (overlap, contains_center)
        if overlap and score > best_score:
            best_area, best_score = area, score
    return best_area


def center_in_work_area(
    work_area: Rect, preferred_size: Size, *, minimum_size: Size = (320, 320),
) -> WindowPlacement | None:
    """Fit the requested client size with Settings clearance, then center it."""
    if not (_valid_rect(work_area) and _valid_size(preferred_size) and _valid_size(minimum_size)):
        return None
    left, top, right, bottom = work_area
    span_width, span_height = right - left, bottom - top
    available_width = span_width - _HORIZONTAL_CLEARANCE
    available_height = span_height - _VERTICAL_CLEARANCE
    if available_width < minimum_size[0] or available_height < minimum_size[1]:
        return None
    width = min(max(preferred_size[0], minimum_size[0]), available_width, _MAX_COORD)
    height = min(max(preferred_size[1], minimum_size[1]), available_height, _MAX_COORD)
    return WindowPlacement(left + (span_width - width) // 2,
                           top + (span_height - height) // 2, width, height)


def tk_geometry(
    placement: WindowPlacement, *, root=None, verified_windows_area: Rect | None = None,
) -> str | None:
    """Format Tk offsets, including signed absolute offsets on verified Win32 Tk 8.6.

    Pass the result of windows_work_area(root) for a placement on a negative axis.
    Retain the normal fallback if this helper returns None or Tk rejects the string.
    """
    if (type(placement) is not WindowPlacement
            or not _valid_size((placement.width, placement.height))
            or not _screen_integer(placement.x) or not _screen_integer(placement.y)):
        return None
    rect = (placement.x, placement.y, placement.x + placement.width, placement.y + placement.height)
    if not _valid_rect(rect):
        return None
    if min(placement.x, placement.y) < 0:
        if (sys.platform != "win32" or root is None or not _valid_rect(verified_windows_area)
                or not _contains_rect(verified_windows_area, rect)):
            return None
        try:
            if root.tk.call("tk", "windowingsystem") != "win32":
                return None
            version = str(root.tk.call("package", "provide", "Tk"))
        except Exception:
            return None
        if re.fullmatch(r"8\.6(?:\.[0-9]+)?", version) is None:
            return None
    # Win32 Tk 8.6 parses a signed integer after the absolute-position '+' prefix.
    return f"{placement.width}x{placement.height}+{placement.x}+{placement.y}"


class _Win32WorkAreaApi:
    """Use only read-only Win32 calls for the application's supplied HWND."""

    def __init__(self, user32=None):
        import ctypes as ct

        class Point(ct.Structure):
            _fields_ = (("x", ct.c_int32), ("y", ct.c_int32))

        class RectStruct(ct.Structure):
            _fields_ = tuple((name, ct.c_int32) for name in ("left", "top", "right", "bottom"))

        class MonitorInfo(ct.Structure):
            _fields_ = (("size", ct.c_uint32), ("monitor", RectStruct),
                        ("work", RectStruct), ("flags", ct.c_uint32))

        native = user32 if user32 is not None else ct.WinDLL("user32", use_last_error=True)
        handle = ct.c_void_p
        signatures = (
            ("GetWindowThreadProcessId", ct.c_uint32, (handle, ct.POINTER(ct.c_uint32))),
            ("GetThreadDpiAwarenessContext", handle, ()),
            ("GetWindowDpiAwarenessContext", handle, (handle,)),
            ("GetAwarenessFromDpiAwarenessContext", ct.c_int, (handle,)),
            ("GetClientRect", ct.c_int, (handle, ct.POINTER(RectStruct))),
            ("ClientToScreen", ct.c_int, (handle, ct.POINTER(Point))),
            ("MonitorFromWindow", handle, (handle, ct.c_uint32)),
            ("GetMonitorInfoW", ct.c_int, (handle, ct.POINTER(MonitorInfo))),
        )
        for name, result, arguments in signatures:
            function = getattr(native, name)
            function.restype = result
            function.argtypes = list(arguments)
        self._native = native
        self._ct = ct
        self._point_type = Point
        self._rect_type = RectStruct
        self._monitor_info_type = MonitorInfo

    def read(self, hwnd):
        """Read the native client, monitor, and work rectangles in one DPI context."""
        native = self._native
        ct = self._ct
        owner = ct.c_uint32()
        if (not native.GetWindowThreadProcessId(hwnd, ct.byref(owner))
                or owner.value != os.getpid()):
            return None

        thread_context = native.GetThreadDpiAwarenessContext()
        window_context = native.GetWindowDpiAwarenessContext(hwnd)
        if (not thread_context or not window_context
                or native.GetAwarenessFromDpiAwarenessContext(thread_context) != _PER_MONITOR_AWARE
                or native.GetAwarenessFromDpiAwarenessContext(window_context) != _PER_MONITOR_AWARE):
            return None

        client = self._rect_type()
        if not native.GetClientRect(hwnd, ct.byref(client)):
            return None
        first = self._point_type(client.left, client.top)
        last = self._point_type(client.right, client.bottom)
        if not native.ClientToScreen(hwnd, ct.byref(first)) or not native.ClientToScreen(hwnd, ct.byref(last)):
            return None

        monitor = native.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
        info = self._monitor_info_type()
        info.size = ct.sizeof(info)
        if not monitor or not native.GetMonitorInfoW(monitor, ct.byref(info)):
            return None
        if native.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST) != monitor:
            return None

        return ((first.x, first.y, last.x, last.y),
                (info.monitor.left, info.monitor.top, info.monitor.right, info.monitor.bottom),
                (info.work.left, info.work.top, info.work.right, info.work.bottom))

    def settings_frame_size(self, hwnd) -> Size | None:
        """Estimate the Settings frame at the verified owner's current monitor DPI."""
        native, ct = self._native, self._ct
        owner = ct.c_uint32()
        if not native.GetWindowThreadProcessId(hwnd, ct.byref(owner)) or owner.value != os.getpid():
            return None
        get_dpi = native.GetDpiForWindow
        get_dpi.restype, get_dpi.argtypes = ct.c_uint32, [ct.c_void_p]
        adjust = native.AdjustWindowRectExForDpi
        adjust.restype = ct.c_int
        adjust.argtypes = [ct.POINTER(self._rect_type), ct.c_uint32, ct.c_int, ct.c_uint32, ct.c_uint32]

        dpi = get_dpi(hwnd)
        if not dpi:
            return None
        sample = 320
        rect = self._rect_type(0, 0, sample, sample)
        if not adjust(ct.byref(rect), _SETTINGS_FRAME_STYLE, 0, 0, dpi) or get_dpi(hwnd) != dpi:
            return None
        if not (rect.left <= 0 and rect.top < 0 and rect.right >= sample and rect.bottom >= sample):
            return None
        frame = (rect.right - rect.left - sample, rect.bottom - rect.top - sample)
        return frame if _valid_size(frame) else None


def _read_windows_work_area(root, api=None):
    """Keep the verified rectangle, client snapshot and reader together."""
    if api is None and sys.platform != "win32":
        return None
    before = tk_client_rect(root)
    if before is None:
        return None
    try:
        hwnd = root.winfo_id()
        if type(hwnd) is not int or not 0 < hwnd < 1 << 64:
            return None
        reader = api if api is not None else _Win32WorkAreaApi()
        result = reader.read(hwnd)
        if type(result) is not tuple or len(result) != 3:
            return None
        if root.winfo_id() != hwnd or tk_client_rect(root) != before:
            return None
    except Exception:
        # The HWND or native APIs may be unavailable as the window is mapped or moved.
        return None

    client, monitor, work = result
    if (not all(map(_valid_rect, result)) or client != before
            or not _intersection_area(client, monitor) or not _contains_rect(monitor, work)):
        return None
    return work, before, hwnd, reader


def windows_work_area(root, *, api=None) -> Rect | None:
    """Return a verified Win32 work rectangle in the same units as the Tk client.

    An injected reader implements read(hwnd) and returns (client, monitor, work)
    or None. An unavailable or changing snapshot leaves placement to the caller.
    """
    snapshot = _read_windows_work_area(root, api)
    return None if snapshot is None else snapshot[0]


def _windows_settings_work_area(root):
    snapshot = _read_windows_work_area(root)
    if snapshot is None:
        return None
    work_area, client, hwnd, reader = snapshot
    frame = reader.settings_frame_size(hwnd)
    if not _valid_size(frame) or root.winfo_id() != hwnd or tk_client_rect(root) != client:
        return None
    return work_area, frame


def _apply_dialog_geometry(dialog, geometry, width, height):
    try:
        dialog.geometry(geometry)
        dialog.minsize(min(320, width), min(320, height))
    except Exception:
        return False
    return True


def _has_mapped_transient_owner(root, dialog):
    try:
        tk = root.tk
        return (
            root is not dialog
            and tk is not None
            and dialog.tk is tk
            and root.winfo_ismapped() == 1
            and str(dialog.transient()) == str(root)
        )
    except Exception:
        # Tk can no longer verify the relationship if either window was destroyed.
        return False


def configure_settings_dialog(root, dialog, *, linux_api=None) -> None:
    """Place Settings using the verified work area or size it for the fallback."""
    from shadowplayer_worker.privacy.privacy_notice import notice_dialog_geometry

    work_area = None
    frame_width, frame_height = 0, 0
    try:
        if sys.platform == "win32":
            placement_area = _windows_settings_work_area(root)
            if placement_area is not None:
                work_area, (frame_width, frame_height) = placement_area
        elif sys.platform == "linux" and linux_api is not None:
            from .linux_work_area import settings_work_area

            work_area = settings_work_area(root, linux_api)
    except Exception:
        # Platform geometry is optional. A missing or failed provider uses the fallback.
        pass

    has_work_area = _valid_rect(work_area)
    if has_work_area:
        width = work_area[2] - work_area[0]
        height = work_area[3] - work_area[1]
        if width >= 320 and height >= 320:
            preferred_size = notice_dialog_geometry(width, height)[:2]
            # Tk's offsets position the outer frame while its size describes the client.
            client_area = (work_area[0], work_area[1],
                           work_area[2] - frame_width, work_area[3] - frame_height)
            bounds = center_in_work_area(client_area, preferred_size)
            if bounds is not None:
                windows_area = work_area if sys.platform == "win32" else None
                geometry = tk_geometry(bounds, root=root, verified_windows_area=windows_area)
                if geometry is not None and _apply_dialog_geometry(dialog, geometry, bounds.width, bounds.height):
                    return

    try:
        screen = (dialog.winfo_screenwidth(), dialog.winfo_screenheight())
    except Exception:
        return
    if not _valid_size(screen):
        return
    screen_width, screen_height = screen
    if min(screen) >= 320:
        width, height, left, top = notice_dialog_geometry(*screen)
    else:
        # On a tiny display, retain scrolling and let Tk place the dialog if no clearance fits.
        width = min(1024, screen_width - _HORIZONTAL_CLEARANCE)
        height = min(820, screen_height - _VERTICAL_CLEARANCE)
        if min(width, height) <= 1:
            return
        left, top = (screen_width - width) // 2, (screen_height - height) // 2
    geometry = f"{width}x{height}"
    # Without verified coordinates, let the window manager place an owned transient.
    if (has_work_area or sys.platform not in ("win32", "linux")
            or not _has_mapped_transient_owner(root, dialog)):
        geometry += f"+{left}+{top}"
    _apply_dialog_geometry(dialog, geometry, width, height)
