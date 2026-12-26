"""One-shot Windows primary-display region preview. OpenAI-Codex."""

import ctypes as ct
from ctypes import wintypes as wt


def bounds(start, end, size):
    x, right = sorted((start[0], end[0]))
    y, bottom = sorted((start[1], end[1]))
    if not (0 <= x < right <= size[0] and 0 <= y < bottom <= size[1]):
        raise ValueError("Select a rectangle inside the primary display.")
    if (right - x) * (bottom - y) > 16_777_216:
        raise ValueError("Select a smaller region.")
    return x, y, right, bottom


def _same_display(api, expected, dpi_window):
    try:
        current = api.display_geometry(dpi_window)
        return api.same_display_geometry(expected, current) is True
    except Exception:
        return False


def _is_linux_x11_api(api):
    return getattr(api, "is_x11_capture_backend", None) is True


def _capture_linux_region(area, size, api, *, expected_geometry, dpi_window):
    """Capture only the selected X11 rectangle and reject geometry changes."""
    available = getattr(api, "region_available", None)
    capture_region = getattr(api, "capture_region", None)
    if not callable(available) or available() is not True or not callable(capture_region):
        raise PermissionError("X11 primary-region capture is unavailable. Select again.")
    if expected_geometry is None or type(dpi_window) is not int or dpi_window <= 0:
        raise ValueError("Display authorization is unavailable. Select again.")
    if (getattr(expected_geometry, "primary_size", None) != tuple(size)
            or api.primary_size() != tuple(size)
            or not _same_display(api, expected_geometry, dpi_window)):
        raise ValueError("Display geometry changed. Select again.")
    left, top, right, bottom = area
    image = capture_region((left, top, right, bottom))
    try:
        expected_size = (right - left, bottom - top)
        if (image is None or getattr(image, "size", None) != expected_size
                or api.primary_size() != tuple(size)
                or not _same_display(api, expected_geometry, dpi_window)):
            raise ValueError("Display geometry changed during capture. Select again.")
        result, image = image, None
        return result
    finally:
        if image is not None:
            _close_image(image, None)


def _close_image(image, callback):
    try:
        if callback is None:
            image.close()
        else:
            callback(image)
    except Exception:
        pass


def capture(area, size, api, *, expected_geometry=None, dpi_window=None,
            close_image=None):
    """Copy one confirmed primary-display region into a bounded memory buffer."""
    if _is_linux_x11_api(api):
        x, y, right, bottom = bounds(area[:2], area[2:], size)
        return _capture_linux_region(
            (x, y, right, bottom), size, api, expected_geometry=expected_geometry,
            dpi_window=dpi_window,
        )
    from PIL import Image
    import struct

    x, y, right, bottom = bounds(area[:2], area[2:], size)
    if expected_geometry is None or not dpi_window:
        raise ValueError("Display authorization is unavailable. Select again.")
    primary_size = getattr(expected_geometry, "primary_size", None)
    if (not isinstance(primary_size, tuple) or len(primary_size) != 2
            or any(type(value) is not int or value <= 0 for value in primary_size)
            or size != primary_size):
        raise ValueError("Display geometry changed. Select again.")

    def current():
        return (
            _same_display(api, expected_geometry, dpi_window)
            and (api.GetSystemMetrics(0), api.GetSystemMetrics(1)) == primary_size
        )

    if not current():
        raise ValueError("Display geometry changed. Select again.")
    w, h = right - x, bottom - y
    header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = ct.c_void_p()
    screen = api.GetDC(None)
    if not screen:
        raise OSError("Display unavailable")
    dc = bitmap = old = image = None
    try:
        dc = api.CreateCompatibleDC(screen)
        if not dc:
            raise OSError("Cannot allocate preview")
        bitmap = api.CreateDIBSection(dc, header, 0, ct.byref(pixels), None, 0)
        if not bitmap or not pixels.value:
            raise OSError("Cannot allocate pixels")
        old = api.SelectObject(dc, bitmap)
        if not old or old == ct.c_void_p(-1).value:
            raise OSError("Cannot select bitmap")
        if not current():
            raise ValueError("Display geometry changed before capture. Select again.")
        if not api.BitBlt(dc, 0, 0, w, h, screen, x, y, 0x40CC0020) or not api.GdiFlush():
            raise OSError("Cannot copy this region")
        image = Image.frombytes("RGB", (w, h), ct.string_at(pixels, w * h * 4), "raw", "BGRX")
        if not current() or image.size != (w, h):
            raise ValueError("Display geometry changed during capture. Select again.")
        result, image = image, None
        return result
    except Exception:
        if image is not None:
            _close_image(image, close_image)
        raise
    finally:
        if old and old != ct.c_void_p(-1).value:
            api.SelectObject(dc, old)
        if bitmap:
            api.DeleteObject(bitmap)
        if dc:
            api.DeleteDC(dc)
        api.ReleaseDC(None, screen)


def select_region(root, api, receive, status, *, selection_token=None,
                  is_current=None, on_finished=None, close_image=None,
                  expected_primary_size=None):
    """Select and deliver one primary-display region under a single-use token."""
    import tkinter as tk

    linux_x11 = _is_linux_x11_api(api)
    token = object() if selection_token is None else selection_token
    is_current = is_current or (lambda _token: True)
    if linux_x11:
        available = getattr(api, "region_available", None)
        if not callable(available) or available() is not True:
            message = "X11 primary-region capture is unavailable. Select a window instead."
            if on_finished is not None:
                try:
                    on_finished(token, False, message)
                except Exception:
                    pass
            elif callable(getattr(status, "set", None)):
                try:
                    status.set(message)
                except Exception:
                    pass
            return None
    phase = ["pending"]
    root_restored = [False]
    finish_notified = [False]
    overlay = panel = None
    expected_geometry = None
    size = None
    origin = (0, 0)
    start = area = None

    def authorized():
        try:
            return (is_current(token) is True
                    and (not linux_x11 or api.region_available() is True))
        except Exception:
            return False

    def restore_root_once():
        if root_restored[0]:
            return
        root_restored[0] = True
        try:
            root.deiconify()
        except Exception:
            pass

    def finish_selection(success, message, *, cancelled=False, silent=False):
        if phase[0] in ("finished", "cancelled"):
            return
        phase[0] = "cancelled" if cancelled else "finished"
        if overlay is not None:
            try:
                overlay.destroy()
            except Exception:
                pass
        restore_root_once()
        if not finish_notified[0]:
            finish_notified[0] = True
            if on_finished is not None:
                try:
                    on_finished(token, success is True, message)
                except Exception:
                    pass
            elif message and not silent and authorized():
                try:
                    status.set(message)
                except Exception:
                    pass

    def cancel(_event=None):
        if phase[0] != "pending":
            return
        finish_selection(False, "Region selection cancelled.", cancelled=True)

    try:
        root.withdraw()
        overlay = tk.Toplevel(root)
        overlay.overrideredirect(True)
        if not linux_x11:
            overlay.attributes("-topmost", True)
            overlay.attributes("-alpha", .38)
        size = api.primary_size()
        if (not isinstance(size, tuple) or len(size) != 2
                or any(type(value) is not int or value <= 0 for value in size)):
            raise ValueError("Primary display geometry is unavailable.")
        if expected_primary_size is not None and size != expected_primary_size:
            raise ValueError("Primary display dimensions changed. Select again.")
        if linux_x11:
            origin = api.primary_root_origin()
            if (type(origin) is not tuple or len(origin) != 2
                    or any(type(value) is not int for value in origin)):
                raise ValueError("Primary display geometry is unavailable.")
            overlay.geometry(f"{size[0]}x{size[1]}{origin[0]:+d}{origin[1]:+d}")
        else:
            overlay.geometry(f"{size[0]}x{size[1]}+0+0")
        overlay.wait_visibility()
        overlay_id = overlay.winfo_id()
        expected_geometry = api.display_geometry(overlay_id)
        if (expected_geometry is None
                or getattr(expected_geometry, "primary_size", None) != size
                or not _same_display(api, expected_geometry, overlay_id)):
            raise ValueError("Primary display geometry could not be verified.")
        if linux_x11:
            overlay.lift()
        else:
            overlay.attributes("-topmost", True)
            overlay.attributes("-alpha", .38)
        panel = tk.Canvas(overlay, bg="#001322", highlightthickness=0, cursor="crosshair")
        panel.pack(fill="both", expand=True)
        panel.create_text(
            24, 24, anchor="nw", fill="white", font=("Segoe UI", 15, "bold"),
            text="Drag to select • Enter to capture visible pixels once • Esc to cancel",
        )

        def begin(event):
            nonlocal start, area
            if phase[0] != "pending":
                return
            start, area = (event.x, event.y), None
            panel.delete("selection")

        def drag(event):
            if phase[0] == "pending" and start:
                panel.delete("selection")
                panel.create_rectangle(
                    *start, event.x, event.y, outline="white", width=3, tags="selection",
                )

        def selection_finished(event):
            nonlocal start, area
            if phase[0] == "pending" and start:
                drag(event)
                try:
                    area = bounds(start, (event.x, event.y), size)
                except ValueError:
                    panel.delete("selection")
                start = None

        def confirm(_event=None):
            if phase[0] != "pending":
                return
            image = None
            try:
                if not area or panel.focus_get() is not panel:
                    return
                if not authorized():
                    finish_selection(False, "Region selection expired. Select again.", silent=True)
                    return
                if ((panel.winfo_rootx(), panel.winfo_rooty()) != origin
                        or (panel.winfo_width(), panel.winfo_height()) != size
                        or not _same_display(api, expected_geometry, overlay_id)):
                    finish_selection(False, "Display geometry changed. Select again.")
                    return
                phase[0] = "confirming"
                overlay.unbind("<FocusOut>")
                overlay.withdraw()
                if not authorized() or not _same_display(api, expected_geometry, overlay_id):
                    raise PermissionError("Region selection expired or display geometry changed")
                if not linux_x11:
                    flush_result = api.DwmFlush()
                    if type(flush_result) is not int or flush_result != 0:
                        raise OSError("The display did not finish updating. Select again.")
                    if not authorized() or not _same_display(api, expected_geometry, overlay_id):
                        raise PermissionError("Region selection expired or display geometry changed")
                image = capture(
                    area, size, api, expected_geometry=expected_geometry,
                    dpi_window=overlay_id, close_image=close_image,
                )
                if (not authorized() or not _same_display(api, expected_geometry, overlay_id)
                        or image.size != (area[2] - area[0], area[3] - area[1])):
                    _close_image(image, close_image)
                    image = None
                    raise PermissionError("Region selection expired or display geometry changed")
                delivered = receive(image, area, token)
                if delivered is not True:
                    _close_image(image, close_image)
                    image = None
                    raise PermissionError("Region selection is no longer current")
                image = None
                finish_selection(True, "")
            except Exception:
                if image is not None:
                    _close_image(image, close_image)
                finish_selection(
                    False, "The authorized region could not be captured. Select it again.",
                    silent=not authorized(),
                )

        panel.bind("<ButtonPress-1>", begin)
        panel.bind("<B1-Motion>", drag)
        panel.bind("<ButtonRelease-1>", selection_finished)
        overlay.bind("<Escape>", cancel)
        overlay.bind("<Return>", confirm)
        overlay.bind("<FocusOut>", cancel)
        overlay.protocol("WM_DELETE_WINDOW", cancel)
        panel.focus_force()
    except Exception:
        finish_selection(
            False, "The primary display region could not be verified. Select again.",
            silent=not authorized(),
        )
        return None
    return cancel


# OpenAI-Codex_LinuxCapture
# Signature: OpenAI-Codex_LinuxCore
