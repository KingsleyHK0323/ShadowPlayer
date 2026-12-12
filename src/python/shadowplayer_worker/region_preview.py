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


def capture(area, size, api):
    """Copy only approved pixels into a region-sized buffer."""
    from PIL import Image
    import struct

    x, y, right, bottom = bounds(area[:2], area[2:], size)
    w, h = right - x, bottom - y
    user, gdi = ct.WinDLL("user32"), ct.WinDLL("gdi32")
    user.GetDC.argtypes, user.GetDC.restype = [wt.HWND], wt.HDC
    user.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    gdi.BitBlt.argtypes = [wt.HDC, ct.c_int, ct.c_int, ct.c_int, ct.c_int,
                           wt.HDC, ct.c_int, ct.c_int, wt.DWORD]
    if size != (user.GetSystemMetrics(0), user.GetSystemMetrics(1)):
        raise ValueError("Display changed. Select again.")
    header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = ct.c_void_p()
    screen = user.GetDC(None)
    if not screen:
        raise OSError("Display unavailable")
    dc = bitmap = old = None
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
        if not gdi.BitBlt(dc, 0, 0, w, h, screen, x, y, 0x40CC0020) or not api.GdiFlush():
            raise OSError("Cannot copy this region")
        return Image.frombytes("RGB", (w, h), ct.string_at(pixels, w * h * 4), "raw", "BGRX")
    finally:
        if old and old != ct.c_void_p(-1).value:
            api.SelectObject(dc, old)
        if bitmap:
            api.DeleteObject(bitmap)
        if dc:
            api.DeleteDC(dc)
        user.ReleaseDC(None, screen)


def select_region(root, api, receive, status):
    import tkinter as tk

    root.withdraw()
    overlay = tk.Toplevel(root)
    overlay.overrideredirect(True)
    overlay.attributes("-topmost", True)
    overlay.attributes("-alpha", .38)
    size = root.winfo_screenwidth(), root.winfo_screenheight()
    overlay.geometry(f"{size[0]}x{size[1]}+0+0")
    panel = tk.Canvas(overlay, bg="#001322", highlightthickness=0, cursor="crosshair")
    panel.pack(fill="both", expand=True)
    panel.create_text(24, 24, anchor="nw", fill="white", font=("Segoe UI", 15, "bold"),
                      text="Drag to select • Enter to capture visible pixels once • Esc to cancel")
    start = area = None

    def cancel(event=None):
        overlay.destroy()
        root.deiconify()
        status.set("Region selection cancelled.")

    def begin(event):
        nonlocal start, area
        start, area = (event.x, event.y), None
        panel.delete("selection")

    def drag(event):
        if start:
            panel.delete("selection")
            panel.create_rectangle(*start, event.x, event.y, outline="white", width=3, tags="selection")

    def finish(event):
        nonlocal start, area
        if start:
            drag(event)
            try:
                area = bounds(start, (event.x, event.y), size)
            except ValueError:
                panel.delete("selection")
            start = None

    def confirm(event):
        if not area or panel.focus_get() is not panel:
            return
        if (panel.winfo_rootx(), panel.winfo_rooty()) != (0, 0) or (
                panel.winfo_width(), panel.winfo_height()) != size:
            cancel()
            return
        overlay.unbind("<FocusOut>")
        overlay.destroy()
        try:
            ct.WinDLL("dwmapi").DwmFlush()
            receive(capture(area, size, api), area)
        except (OSError, ValueError, MemoryError) as error:
            status.set(str(error))
        finally:
            root.deiconify()

    panel.bind("<ButtonPress-1>", begin)
    panel.bind("<B1-Motion>", drag)
    panel.bind("<ButtonRelease-1>", finish)
    overlay.bind("<Escape>", cancel)
    overlay.bind("<Return>", confirm)
    overlay.bind("<FocusOut>", cancel)
    overlay.protocol("WM_DELETE_WINDOW", cancel)
    overlay.wait_visibility()
    panel.focus_force()
