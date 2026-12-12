"""Retain a bounded Windows preview and inspect Signal Catch pixels locally.

Analysis reads only the selected 480x300 preview and an optional local ZIP model.
OpenAI-Codex_source_code
"""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
from datetime import datetime
import os
from queue import Empty, Queue
import sys
from threading import Thread

ANALYSIS_SIZE = (480, 300)


@dataclass(frozen=True)
class AnalysisResult:
    source: str
    source_rect: tuple[int, int, int, int]
    source_size: tuple[int, int]
    dx: float
    dy: float
    visual_action: int
    model_action: int | None
    model_source: str | None
    model_samples: int | None


def fixed_crop(frame, origin):
    """Crop exactly one Signal Catch canvas without expanding the request."""
    if getattr(frame, "size", None) is None:
        raise ValueError("No retained preview")
    if (not isinstance(origin, (tuple, list)) or len(origin) != 2
            or any(type(value) is not int for value in origin)):
        raise ValueError("Choose an integer crop origin")
    x, y = origin
    width, height = frame.size
    crop_width, crop_height = ANALYSIS_SIZE
    if x < 0 or y < 0 or x + crop_width > width or y + crop_height > height:
        raise ValueError("The full 480x300 crop must fit inside the retained preview")
    return frame.crop((x, y, x + crop_width, y + crop_height))


def preview_point(point, displayed_size, source_size):
    """Map a displayed preview click to its exact source pixel, rounding inward."""
    if (not isinstance(point, (tuple, list)) or len(point) != 2
            or any(type(value) is not int for value in point)):
        raise ValueError("Choose a preview point")
    if (len(displayed_size) != 2 or len(source_size) != 2
            or min(*displayed_size, *source_size) <= 0):
        raise ValueError("Invalid preview dimensions")
    x, y = point
    shown_width, shown_height = displayed_size
    source_width, source_height = source_size
    if not 0 <= x < shown_width or not 0 <= y < shown_height:
        raise ValueError("Choose a point inside the preview")
    # Nearest source pixel keeps common crop offsets reachable on thumbnails.
    return ((2 * x * source_width + shown_width) // (2 * shown_width),
            (2 * y * source_height + shown_height) // (2 * shown_height))


def load_local_learning_package(path):
    """Load one bounded ZIP package from a local drive; reject network paths."""
    candidate = os.fspath(path)
    if (not isinstance(candidate, str) or not candidate.strip()
            or candidate.startswith(("\\\\", "//"))
            or os.path.splitext(candidate)[1].lower() != ".zip"):
        raise ValueError("Choose a local Signal Catch ZIP package")
    if os.name == "nt":
        drive = os.path.splitdrive(os.path.abspath(candidate))[0]
        if not drive:
            raise ValueError("Choose a local drive path")
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        get_drive_type = kernel.GetDriveTypeW
        get_drive_type.argtypes = [wt.LPCWSTR]
        get_drive_type.restype = wt.UINT
        if get_drive_type(drive + "\\") == 4:  # DRIVE_REMOTE
            raise ValueError("Network locations are not supported")
    if __package__:
        from .learning_package import load_package
    else:
        from learning_package import load_package
    return load_package(candidate)


def analyze_retained_scope(frame, api, target, source, source_rect, source_size,
                           model=None, model_source=None):
    """Analyze only a retained 480x300 crop, checking its source window twice."""
    if getattr(frame, "size", None) != ANALYSIS_SIZE:
        raise ValueError("Select an exact 480x300 crop before analysis")
    if (not isinstance(source_rect, (tuple, list)) or len(source_rect) != 4
            or any(type(value) is not int for value in source_rect)):
        raise ValueError("Invalid retained scope bounds")
    if (not isinstance(source_size, (tuple, list)) or len(source_size) != 2
            or any(type(value) is not int for value in source_size)):
        raise ValueError("Invalid source dimensions")
    left, top, right, bottom = source_rect
    if (left < 0 or top < 0 or right > source_size[0] or bottom > source_size[1]
            or (right - left, bottom - top) != ANALYSIS_SIZE):
        raise ValueError("The retained scope changed")
    if not isinstance(source, str) or not source:
        raise ValueError("Missing scope provenance")
    if target is not None and (api is None or api.identify(target.handle) != target):
        raise ValueError("Window changed. Select it again.")
    if model is not None:
        if not getattr(model, "ready", False) or not isinstance(model_source, str) or not model_source:
            raise ValueError("The local learning package is not ready")

    if __package__:
        from .visual_play import observe, choose_action
    else:
        from visual_play import observe, choose_action
    dx, dy = observe(frame)
    if target is not None and api.identify(target.handle) != target:
        raise ValueError("Window changed during analysis")
    visual_action = choose_action(dx)
    model_action = model.predict(dx, dy) if model is not None else None
    if model_action is not None and (type(model_action) is not int or model_action not in (-1, 0, 1)):
        raise ValueError("The local model returned an invalid action")
    return AnalysisResult(
        source=source,
        source_rect=tuple(source_rect),
        source_size=tuple(source_size),
        dx=dx,
        dy=dy,
        visual_action=visual_action,
        model_action=model_action,
        model_source=model_source,
        model_samples=getattr(model, "sample_count", None) if model is not None else None,
    )


class AnalysisSession:
    """Keep one result tied to the current retained preview generation."""

    def __init__(self):
        self._generation = 0
        self.result = None

    @property
    def generation(self):
        return self._generation

    def invalidate(self):
        self._generation += 1
        self.result = None

    def analyze(self, *args, **kwargs):
        self.result = None
        generation = self._generation
        result = analyze_retained_scope(*args, **kwargs)
        if generation != self._generation:
            raise ValueError("The retained scope changed during analysis")
        self.result = result
        return result


def action_name(action):
    return {-1: "Left", 0: "Stay", 1: "Right"}.get(action, "No prediction")


def format_analysis(result):
    """Format observation and model provenance without implying live control."""
    left, top, right, bottom = result.source_rect
    lines = [
        f"Scope: {result.source}",
        (f"Source pixels: ({left}, {top})–({right}, {bottom}) of "
         f"{result.source_size[0]}×{result.source_size[1]}; retained image 480×300."),
        f"Pixel observation: dx={result.dx:.1f}, dy={result.dy:.1f}",
        f"Visual rule (choose_action): {action_name(result.visual_action)}",
    ]
    if result.model_source is None:
        lines.append("PlayStyle prediction: no local package loaded.")
    else:
        lines.append(
            f"PlayStyle prediction: {action_name(result.model_action)} from local ZIP "
            f"{result.model_source} ({result.model_samples} samples)."
        )
    lines.append("Source: this retained image only; no game state or input automation.")
    return "\n".join(lines)


@dataclass(frozen=True)
class Target:
    handle: int
    pid: int
    thread: int
    title: str
    kind: str
    size: tuple[int, int]


def selection(start, end, preview, source):
    """Map a reverse or forward drag inward to whole, authorized source pixels."""
    result = []
    for a, b, shown, actual in zip(start, end, preview, source, strict=True):
        if min(shown, actual) <= 0:
            raise ValueError("Invalid dimensions")
        low, high = sorted((a, b))
        first = (max(0, low) * actual + shown - 1) // shown
        last = min(high, shown) * actual // shown
        if first >= last:
            raise ValueError("Drag a larger rectangle")
        result.append((first, last))
    (x, right), (y, bottom) = result
    return x, y, right, bottom


class Windows:
    """Render only the authorized HWND into a bounded memory bitmap."""

    def __init__(self):
        user = ct.WinDLL("user32", use_last_error=True)
        gdi = ct.WinDLL("gdi32", use_last_error=True)
        self.callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        handle, integer, ptr = wt.HANDLE, ct.c_int, ct.c_void_p

        def bind(lib, name, result, *args):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, args
            setattr(self, name, fn)

        bind(user, "EnumWindows", wt.BOOL, self.callback, wt.LPARAM)
        for name in ("IsWindowVisible", "IsIconic", "IsHungAppWindow"):
            bind(user, name, wt.BOOL, handle)
        for name in ("GetShellWindow", "GetDesktopWindow"):
            bind(user, name, handle)
        for name in ("GetWindowTextW", "GetClassNameW"):
            bind(user, name, integer, handle, wt.LPWSTR, integer)
        bind(user, "GetWindowThreadProcessId", wt.DWORD, handle, ct.POINTER(wt.DWORD))
        bind(user, "GetClientRect", wt.BOOL, handle, ct.POINTER(wt.RECT))
        bind(user, "PrintWindow", wt.BOOL, handle, handle, wt.UINT)
        bind(gdi, "CreateCompatibleDC", handle, handle)
        bind(gdi, "CreateDIBSection", handle, handle, ptr, wt.UINT, ptr, handle, wt.DWORD)
        bind(gdi, "SelectObject", handle, handle, handle)
        bind(gdi, "DeleteObject", wt.BOOL, handle)
        bind(gdi, "DeleteDC", wt.BOOL, handle)
        bind(gdi, "GdiFlush", wt.BOOL)

    def identify(self, hwnd):
        if not hwnd or hwnd in (self.GetDesktopWindow(), self.GetShellWindow()):
            return None
        if not self.IsWindowVisible(hwnd) or self.IsIconic(hwnd) or self.IsHungAppWindow(hwnd):
            return None
        pid, rect = wt.DWORD(), wt.RECT()
        thread = self.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        if not thread or pid.value in (0, os.getpid()) or not self.GetClientRect(hwnd, ct.byref(rect)):
            return None
        name, kind = ct.create_unicode_buffer(512), ct.create_unicode_buffer(256)
        if not 0 < self.GetWindowTextW(hwnd, name, len(name)) < len(name) - 1:
            return None
        if not self.GetClassNameW(hwnd, kind, len(kind)) or kind.value in (
                "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return None
        if min(rect.right, rect.bottom) <= 0 or rect.right * rect.bottom > 16_777_216:
            return None
        return Target(hwnd, pid.value, thread, name.value, kind.value, (rect.right, rect.bottom))

    def targets(self):
        found = []

        @self.callback
        def collect(hwnd, unused):
            item = self.identify(hwnd)
            if item:
                found.append(item)
            return True

        if not self.EnumWindows(collect, 0):
            raise OSError("Window enumeration failed")
        return found

    def render(self, hwnd, size):
        from PIL import Image
        import struct

        w, h = size
        header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        dc = self.CreateCompatibleDC(None)
        if not dc:
            raise OSError("Cannot allocate capture surface")
        bitmap = old = None
        try:
            pixels = ct.c_void_p()
            bitmap = self.CreateDIBSection(dc, header, 0, ct.byref(pixels), None, 0)
            if not bitmap or not pixels.value:
                raise OSError("Cannot allocate bitmap")
            old = self.SelectObject(dc, bitmap)
            if not old or old == ct.c_void_p(-1).value:
                raise OSError("Cannot select bitmap")
            # PW_CLIENTONLY | PW_RENDERFULLCONTENT. Never fall back to desktop capture.
            if not self.PrintWindow(hwnd, dc, 3) or not self.GdiFlush():
                raise OSError("This window does not support preview")
            return Image.frombytes("RGB", size, ct.string_at(pixels, w * h * 4), "raw", "BGRX")
        finally:
            if old:
                self.SelectObject(dc, old)
            self.DeleteDC(dc)
            if bitmap:
                self.DeleteObject(bitmap)


def snapshot(api, target):
    """A fresh button press authorizes exactly one client-area preview."""
    if not target or not target.handle or api.identify(target.handle) != target:
        raise ValueError("Window changed. Select it again.")
    frame = api.render(target.handle, target.size)
    try:
        if api.identify(target.handle) != target or frame.size != target.size:
            raise ValueError("Window changed during capture")
    except Exception:
        frame.close()
        raise
    return frame


def main():
    if sys.platform != "win32":
        raise SystemExit("Scope preview requires Windows")
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog, filedialog
    from PIL import ImageTk, Image
    if __package__:
        from .ai_assist import (
            MultimodalClient, ProviderConfig, ProviderError, ReviewLedger,
            PROVIDER_LABELS, add_accepted_action_label, payload_preview, provider_defaults,
        )
        from .play_style import PlayStyle
        from .learning_package import save_package
    else:
        from ai_assist import (
            MultimodalClient, ProviderConfig, ProviderError, ReviewLedger,
            PROVIDER_LABELS, add_accepted_action_label, payload_preview, provider_defaults,
        )
        from play_style import PlayStyle
        from learning_package import save_package

    user = ct.WinDLL("user32")
    dpi = getattr(user, "SetThreadDpiAwarenessContext", None)
    region_enabled = bool(dpi and dpi(ct.c_void_p(-4)))
    api = Windows()
    root = tk.Tk()
    root.title("ShadowPlayer  /  Scope preview and analysis")
    box = ttk.Frame(root, padding=14)
    box.pack()
    ttk.Label(box, text="Choose a window. Allow takes one local snapshot of its entire client area.").pack(anchor="w")
    ttk.Label(box, text="Drag to keep a smaller area, or select one exact 480x300 Signal Catch crop.").pack(anchor="w")
    ttk.Label(box, text="Analysis uses only the retained preview and an optional local ZIP; it never sends game input.").pack(anchor="w")
    ttk.Label(box, text="AI review is off by default. A configured model receives one selected crop only after per-request consent.").pack(anchor="w")
    picker = ttk.Combobox(box, state="readonly", width=68)
    picker.pack(fill="x", pady=8)
    toolbar = ttk.Frame(box)
    toolbar.pack(fill="x")
    toolbar_top = ttk.Frame(toolbar)
    toolbar_top.pack(fill="x")
    toolbar_bottom = ttk.Frame(toolbar)
    toolbar_bottom.pack(fill="x")
    ai_toolbar = ttk.Frame(box)
    ai_toolbar.pack(fill="x", pady=(2, 0))
    ai_toolbar_top = ttk.Frame(ai_toolbar)
    ai_toolbar_top.pack(fill="x")
    ai_toolbar_bottom = ttk.Frame(ai_toolbar)
    ai_toolbar_bottom.pack(fill="x")
    canvas = tk.Canvas(box, width=640, height=360, bg="#101c28", highlightthickness=0)
    canvas.pack(pady=10)
    offsets = ttk.Frame(box)
    offsets.pack(fill="x")
    ttk.Label(offsets, text="Exact crop origin in current preview (pixels):").pack(side="left")
    offset_x = tk.StringVar(value="0")
    offset_y = tk.StringVar(value="0")
    offset_x_box = ttk.Spinbox(offsets, from_=0, to=0, width=6, textvariable=offset_x)
    offset_x_box.pack(side="left", padx=(6, 2))
    offset_y_box = ttk.Spinbox(offsets, from_=0, to=0, width=6, textvariable=offset_y)
    offset_y_box.pack(side="left", padx=2)
    status = tk.StringVar(value="Choose a window to begin.")
    ttk.Label(box, textvariable=status).pack(anchor="w")
    analysis_text = tk.StringVar(value="")
    ttk.Label(box, textvariable=analysis_text, justify="left", wraplength=640).pack(anchor="w", pady=(6, 0))
    ai_text = tk.StringVar(value="")
    ttk.Label(box, textvariable=ai_text, justify="left", wraplength=640).pack(anchor="w", pady=(6, 0))
    ai_config_label = tk.StringVar(value="AI model: not configured (offline by default)")
    ttk.Label(box, textvariable=ai_config_label).pack(anchor="w", pady=(4, 0))
    items = []
    target = frame = photo = start = None
    source_label = source_rect = source_size = None
    frame_timestamp = None
    crop_mode = False
    model = model_source = None
    session = AnalysisSession()
    ai_config = None
    ai_inspection = ai_observation = None
    ai_reviewed = False
    ai_reviews = ReviewLedger()
    ai_results = Queue(maxsize=1)
    ai_worker_busy = False
    ai_worker_token = None
    ai_worker_after = None
    ai_inspect_button = ai_accept_button = ai_reject_button = None
    ai_save_reviews_button = ai_export_policy_button = None

    def update_ai_buttons():
        if ai_inspect_button is not None:
            ai_inspect_button.configure(state=("normal" if frame is not None and not ai_worker_busy else "disabled"))
        suggestion = getattr(ai_inspection, "suggestion", None)
        actionable = suggestion is not None and suggestion.action is not None and not ai_reviewed
        for button in (ai_accept_button, ai_reject_button):
            if button is not None:
                button.configure(state="normal" if actionable else "disabled")
        if ai_save_reviews_button is not None:
            ai_save_reviews_button.configure(state="normal" if ai_reviews.records else "disabled")
        if ai_export_policy_button is not None:
            ai_export_policy_button.configure(state="normal" if model is not None and model.ready else "disabled")

    def invalidate_analysis():
        nonlocal ai_inspection, ai_observation, ai_reviewed
        session.invalidate()
        analysis_text.set("")
        ai_inspection = ai_observation = None
        ai_reviewed = False
        if ai_worker_busy:
            ai_text.set("Scope or model configuration changed. Any already confirmed request may finish, but its response will be discarded.")
        else:
            ai_text.set("")
        update_ai_buttons()

    def clear(message="Preview cleared"):
        nonlocal target, frame, photo, start, source_label, source_rect, source_size, crop_mode, frame_timestamp
        canvas.delete("all")
        if frame is not None:
            frame.close()
        target = frame = photo = start = None
        source_label = source_rect = source_size = None
        frame_timestamp = None
        crop_mode = False
        invalidate_analysis()
        status.set(message)

    def refresh():
        clear("Choose a window to begin.")
        picker.set("")
        items.clear()
        try:
            items.extend(api.targets())
        except OSError as error:
            status.set(str(error))
        picker["values"] = [f"{t.title}  •  PID {t.pid}  •  {t.handle:#x}" for t in items]

    def show():
        nonlocal photo
        canvas.delete("all")
        with frame.copy() as small:
            small.thumbnail((640, 360), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(small)
        canvas.create_image(0, 0, anchor="nw", image=photo)
        max_x = max(0, frame.width - ANALYSIS_SIZE[0])
        max_y = max(0, frame.height - ANALYSIS_SIZE[1])
        enabled = frame.width >= ANALYSIS_SIZE[0] and frame.height >= ANALYSIS_SIZE[1]
        offset_x_box.configure(to=max_x, state="normal" if enabled else "disabled")
        offset_y_box.configure(to=max_y, state="normal" if enabled else "disabled")
        try:
            if int(offset_x.get()) > max_x:
                offset_x.set(str(max_x))
            if int(offset_y.get()) > max_y:
                offset_y.set(str(max_y))
        except ValueError:
            offset_x.set("0")
            offset_y.set("0")

    def allow():
        nonlocal frame, target, source_label, source_rect, source_size, frame_timestamp
        clear()
        index = picker.current()
        if not 0 <= index < len(items):
            status.set("Select a window first.")
            return
        try:
            target = items[index]
            frame = snapshot(api, target)
            frame_timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
            source_label = f"Window {target.title!r}, PID {target.pid}, client area"
            source_rect = (0, 0, target.size[0], target.size[1])
            source_size = target.size
            show()
            status.set("One retained snapshot. Select a crop; then review it before analysis.")
        except (OSError, ValueError, MemoryError) as error:
            clear(str(error))

    def select_crop_at(origin):
        nonlocal frame, source_rect, crop_mode
        if frame is None or source_rect is None:
            status.set("Retain a preview before selecting a crop.")
            return
        try:
            if target is not None and api.identify(target.handle) != target:
                clear("Window changed. Select it again.")
                return
            cropped = fixed_crop(frame, origin)
            if target is not None and api.identify(target.handle) != target:
                cropped.close()
                clear("Window changed. Select it again.")
                return
            invalidate_analysis()
            left, top, _, _ = source_rect
            source_rect = (left + origin[0], top + origin[1],
                           left + origin[0] + ANALYSIS_SIZE[0],
                           top + origin[1] + ANALYSIS_SIZE[1])
            previous = frame
            frame = cropped
            previous.close()
            crop_mode = False
            show()
            status.set("Exact 480x300 crop selected and shown. Press Analyze Signal Catch to inspect it.")
        except (OSError, ValueError, MemoryError) as error:
            status.set(str(error))

    def begin(event):
        nonlocal start, crop_mode
        if frame is None or photo is None or not (0 <= event.x < photo.width() and 0 <= event.y < photo.height()):
            return
        if crop_mode:
            try:
                origin = preview_point((event.x, event.y), (photo.width(), photo.height()), frame.size)
                offset_x.set(str(origin[0]))
                offset_y.set(str(origin[1]))
                select_crop_at(origin)
            except (OSError, ValueError, MemoryError) as error:
                status.set(str(error) + " Click another upper-left point or clear the preview.")
            return
        invalidate_analysis()
        start = event.x, event.y

    def drag(event):
        if crop_mode and frame is not None and photo is not None:
            canvas.delete("outline")
            try:
                origin = preview_point((event.x, event.y), (photo.width(), photo.height()), frame.size)
                valid = (origin[0] + ANALYSIS_SIZE[0] <= frame.width
                         and origin[1] + ANALYSIS_SIZE[1] <= frame.height)
                color = "#87f4ef" if valid else "#ff756c"
                width = ANALYSIS_SIZE[0] * photo.width() / frame.width
                height = ANALYSIS_SIZE[1] * photo.height() / frame.height
                canvas.create_rectangle(event.x, event.y, event.x + width, event.y + height,
                                        outline=color, width=2, tags="outline")
            except ValueError:
                pass
            return
        if start:
            canvas.delete("outline")
            canvas.create_rectangle(*start, event.x, event.y, outline="#87f4ef", width=2, tags="outline")

    def finish(event):
        nonlocal frame, start, source_rect
        if not start:
            return
        first, start = start, None
        canvas.delete("outline")
        try:
            if target is not None and api.identify(target.handle) != target:
                clear("Window changed. Select it again.")
                return
            area = selection(first, (event.x, event.y), (photo.width(), photo.height()), frame.size)
            cropped = frame.crop(area)
            if target is not None and api.identify(target.handle) != target:
                cropped.close()
                clear("Window changed. Select it again.")
                return
            left, top, _, _ = source_rect
            new_rect = (left + area[0], top + area[1], left + area[2], top + area[3])
            frame.close()
            frame = cropped
            source_rect = new_rect
            show()
            status.set(f"Kept source pixels {source_rect}. Select an exact 480x300 crop before analysis.")
        except (ValueError, MemoryError) as error:
            status.set(str(error))

    def select_fixed_crop():
        nonlocal crop_mode, start
        if frame is None or photo is None:
            status.set("Retain a preview before selecting a crop.")
            return
        if frame.width < ANALYSIS_SIZE[0] or frame.height < ANALYSIS_SIZE[1]:
            status.set("The retained preview is smaller than 480x300 pixels.")
            return
        invalidate_analysis()
        start = None
        crop_mode = True
        canvas.delete("outline")
        status.set("Click the box's upper-left corner, or enter exact x/y offsets below.")

    def select_crop_offsets():
        try:
            if not offset_x.get().isdigit() or not offset_y.get().isdigit():
                raise ValueError("Crop offsets must be nonnegative integers")
            select_crop_at((int(offset_x.get()), int(offset_y.get())))
        except ValueError as error:
            status.set(str(error))

    def analyze():
        if frame is None or source_rect is None or source_size is None or source_label is None:
            invalidate_analysis()
            status.set("Retain a preview and select a crop first.")
            return
        try:
            result = session.analyze(
                frame, api, target, source_label, source_rect, source_size,
                model=model if model is not None and model.ready else None,
                model_source=model_source if model is not None and model.ready else None,
            )
            analysis_text.set(format_analysis(result))
            status.set("Analysis used the retained image only; no game input was sent.")
        except (OSError, ValueError, MemoryError) as error:
            analysis_text.set("")
            if target is not None and "Window changed" in str(error):
                clear("Window changed. Select it again.")
            else:
                session.result = None
                status.set(str(error))

    def load_model():
        nonlocal model, model_source
        from tkinter import filedialog
        from pathlib import Path

        path = filedialog.askopenfilename(
            parent=root, title="Load local Signal Catch ZIP",
            filetypes=[("Signal Catch ZIP", "*.zip")],
        )
        if not path:
            return
        invalidate_analysis()
        model = model_source = None
        try:
            model = load_local_learning_package(path)
            model_source = str(Path(path).resolve())
            status.set(f"Loaded local PlayStyle package ({model.sample_count} samples).")
        except (OSError, ValueError, MemoryError, RuntimeError):
            model = model_source = None
            status.set("Local ZIP was rejected; no learning package is active.")
        update_ai_buttons()

    def configure_ai():
        nonlocal ai_config
        dialog = tk.Toplevel(root)
        dialog.title("Configure AI provider")
        dialog.transient(root)
        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        ttk.Label(
            panel,
            text="Text sends numeric dx/dy only. Vision sends the selected crop after per-request consent. Model support varies.",
            wraplength=540,
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        initial_provider = ai_config.provider if ai_config else "ollama_local"
        provider = tk.StringVar(value=PROVIDER_LABELS[initial_provider])
        provider_ids = {label: key for key, label in PROVIDER_LABELS.items()}

        def selected_provider():
            return provider_ids.get(provider.get(), "")

        default_mode, default_endpoint = provider_defaults(initial_provider)
        mode = tk.StringVar(value=ai_config.mode if ai_config else default_mode)
        endpoint = tk.StringVar(value=ai_config.endpoint if ai_config else default_endpoint)
        model_name = tk.StringVar(value=ai_config.model if ai_config else "")
        api_key = tk.StringVar(value=ai_config.api_key if ai_config else "")
        modality = tk.StringVar(value=ai_config.modality if ai_config else "text")
        ttk.Label(panel, text="Provider").grid(row=1, column=0, sticky="w", pady=(8, 2))
        provider_box = ttk.Combobox(
            panel, textvariable=provider, values=tuple(PROVIDER_LABELS.values()),
            state="readonly", width=48,
        )
        provider_box.grid(row=1, column=1, sticky="ew", pady=(8, 2))
        ttk.Label(panel, text="Connection mode").grid(row=2, column=0, sticky="w", pady=2)
        mode_box = ttk.Combobox(panel, textvariable=mode, values=("local", "cloud"), state="readonly", width=48)
        mode_box.grid(row=2, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Request mode").grid(row=3, column=0, sticky="w", pady=2)
        modality_box = ttk.Combobox(
            panel, textvariable=modality, values=("text", "vision"), state="readonly", width=48,
        )
        modality_box.grid(row=3, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Endpoint").grid(row=4, column=0, sticky="w", pady=2)
        ttk.Entry(panel, textvariable=endpoint, width=52).grid(row=4, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="Model").grid(row=5, column=0, sticky="w", pady=2)
        ttk.Entry(panel, textvariable=model_name).grid(row=5, column=1, sticky="ew", pady=2)
        ttk.Label(panel, text="API key (session only)").grid(row=6, column=0, sticky="w", pady=2)
        key_entry = ttk.Entry(panel, textvariable=api_key, show="•")
        key_entry.grid(row=6, column=1, sticky="ew", pady=2)
        panel.columnconfigure(1, weight=1)
        last_provider = [initial_provider]
        last_mode = [mode.get()]
        last_modality = [modality.get()]
        last_endpoint = [endpoint.get()]

        def endpoint_changed(*_args):
            nonlocal ai_config
            selected = endpoint.get()
            if selected != last_endpoint[0]:
                last_endpoint[0] = selected
                api_key.set("")
                ai_config = None
                ai_config_label.set("AI model: not configured (offline by default)")
                invalidate_analysis()
                ai_text.set("")
                status.set("Endpoint changed. The previous API key and AI result were cleared.")

        def update_fields(_event=None):
            provider_id = selected_provider()
            if provider_id != "custom":
                mode.set(provider_defaults(provider_id)[0])
            mode_box.configure(state="readonly" if provider_id == "custom" else "disabled")
            vision_allowed = provider_id != "deepseek"
            modality_box.configure(values=("text", "vision") if vision_allowed else ("text",))
            if not vision_allowed:
                modality.set("text")
            cloud = mode.get() == "cloud"
            key_entry.configure(state="normal" if cloud else "disabled")

        def provider_changed(_event=None):
            nonlocal ai_config
            selected = selected_provider()
            if selected != last_provider[0]:
                last_provider[0] = selected
                new_mode, default_url = provider_defaults(selected)
                mode.set(new_mode)
                endpoint.set(default_url)
                model_name.set("")
                api_key.set("")
                modality.set("text")
                last_mode[0] = new_mode
                last_modality[0] = "text"
                ai_config = None
                ai_config_label.set("AI model: not configured (offline by default)")
                invalidate_analysis()
                ai_text.set("")
                status.set("Provider changed. The previous API key and AI result were cleared.")
            update_fields()

        def mode_changed(_event=None):
            nonlocal ai_config
            selected = mode.get()
            if selected_provider() == "custom" and selected != last_mode[0]:
                last_mode[0] = selected
                api_key.set("")
                ai_config = None
                ai_config_label.set("AI model: not configured (offline by default)")
                invalidate_analysis()
                ai_text.set("")
                status.set("Connection mode changed. The previous key and AI result were cleared.")
            update_fields()

        def modality_changed(_event=None):
            selected = modality.get()
            if selected != last_modality[0]:
                last_modality[0] = selected
                invalidate_analysis()
                ai_text.set("")
                status.set("Request mode changed. The previous AI result was cleared.")

        def save_config():
            nonlocal ai_config
            candidate = ProviderConfig(
                mode.get(), endpoint.get().strip(), model_name.get().strip(),
                api_key.get() if mode.get() == "cloud" else "",
                selected_provider(), modality.get(),
            )
            try:
                candidate.validate()
            except ProviderError as error:
                messagebox.showerror("Invalid model configuration", str(error), parent=dialog)
                return
            invalidate_analysis()
            ai_config = candidate
            ai_config_label.set(
                f"AI model: {PROVIDER_LABELS[candidate.provider]} · {candidate.model} · "
                f"{candidate.modality} (session only; no connection yet)"
            )
            status.set("AI endpoint configured in memory. No model request has been sent.")
            dialog.destroy()

        provider_box.bind("<<ComboboxSelected>>", provider_changed)
        mode_box.bind("<<ComboboxSelected>>", mode_changed)
        modality_box.bind("<<ComboboxSelected>>", modality_changed)
        endpoint.trace_add("write", endpoint_changed)
        update_fields()
        ttk.Button(panel, text="Keep in memory", command=save_config).grid(row=7, column=1, sticky="e", pady=(10, 0))
        dialog.bind("<Escape>", lambda _event: dialog.destroy())

    def render_ai_result(result):
        lines = []
        lines.append(f"Source frame captured around {frame_timestamp or 'unknown local time'}.")
        if result.modality == "text":
            lines.append(
                "Text-only numeric review: no image was sent. OCR, visible text, and UI-event "
                "recognition were not requested or performed."
            )
        elif result.text:
            lines.append("OCR / visible text:")
            for row in result.text:
                value = f" = {row.value}" if row.value is not None else ""
                bounds = f" @ {row.bounds}" if row.bounds is not None else ""
                lines.append(f"• {row.text} [{row.language}, {row.confidence:.2f}]{value}{bounds}")
        else:
            lines.append("OCR / visible text: no text returned.")
        for event in result.events:
            lines.append(
                f"UI event #{event.order + 1}: {event.name} — {event.meaning} "
                f"({event.confidence:.2f}, {event.bounds})"
            )
        if result.suggestion is None:
            lines.append("Action suggestion: none.")
        elif result.suggestion.action is None:
            lines.append(f"Action suggestion: unknown ({result.suggestion.confidence:.2f}).")
        else:
            lines.append(
                f"Action suggestion: {result.suggestion.action.title()} "
                f"({result.suggestion.confidence:.2f}) — {result.suggestion.reason}"
            )
        lines.append("No suggested action was executed. Review or reject it below.")
        ai_text.set("\n".join(lines))
        update_ai_buttons()

    def poll_ai():
        nonlocal ai_worker_busy, ai_worker_after, ai_inspection, ai_observation, ai_reviewed
        ai_worker_after = None
        try:
            token, result, observation, error_text = ai_results.get_nowait()
        except Empty:
            if ai_worker_busy:
                ai_worker_after = root.after(100, poll_ai)
            return
        ai_worker_busy = False
        update_ai_buttons()
        if token != session.generation:
            return
        if error_text:
            ai_text.set("AI request failed closed: " + error_text)
            status.set("No suggestion was applied. Check configuration and the selected image.")
            return
        ai_inspection, ai_observation = result, observation
        ai_reviewed = False
        render_ai_result(result)
        status.set("One model response is ready for review. No game action was executed.")

    def inspect_with_ai():
        nonlocal ai_worker_busy, ai_worker_token, ai_worker_after, ai_inspection, ai_observation, ai_reviewed
        if ai_config is None:
            status.set("Configure a local or cloud model first. No request was sent.")
            return
        if frame is None or source_rect is None or source_size is None or source_label is None:
            status.set("Retain an image and select an exact 480x300 crop first.")
            return
        if ai_worker_busy:
            status.set("Wait for the current one-shot AI request to finish.")
            return
        token = session.generation
        image_png = None
        try:
            ai_config.validate()
            if target is not None and api.identify(target.handle) != target:
                raise ValueError("Window changed. Select it again.")
            observation = analyze_retained_scope(
                frame, api, target, source_label, source_rect, source_size,
            )
            context = {"dx": observation.dx, "dy": observation.dy}
            if ai_config.modality == "vision":
                import io
                image_buffer = io.BytesIO()
                frame.save(image_buffer, format="PNG")
                image_png = image_buffer.getvalue()
                image_buffer.close()
            preview = payload_preview(image_png, context, ai_config.modality)
        except (OSError, ValueError, MemoryError) as error:
            status.set(str(error))
            return

        provider_label = PROVIDER_LABELS[ai_config.provider]
        if ai_config.modality == "vision":
            details = (
                f"Send one {preview['image_size']} PNG crop ({preview['image_bytes']} bytes, "
                f"SHA-256 {preview['image_sha256']}) to {provider_label} at {ai_config.endpoint} "
                f"using model {ai_config.model}?\n\n"
                f"Source: {source_label}; rectangle: {source_rect}; "
                f"numeric context: dx={observation.dx:.1f}, dy={observation.dy:.1f}.\n\n"
                "The request includes exactly the selected crop plus numeric dx/dy offsets. "
                "No full desktop or input history is included. The provider/model must support image input. "
                "A cloud key is sent only in the provider's authentication header; it is not saved to a "
                "file, log, or ZIP. There is no automatic fallback. The screenshot preview remains visible."
            )
        else:
            details = (
                f"Send only this numeric JSON to {provider_label} at {ai_config.endpoint} "
                f"using model {ai_config.model}?\n\n"
                f"{{\"dx\": {observation.dx:.1f}, \"dy\": {observation.dy:.1f}}}\n\n"
                "No image, pixels, OCR text, UI events, or input history will be sent. "
                "This text-only request does not perform OCR or visual game-UI recognition. "
                "A cloud key is sent only in the provider's authentication header; it is not saved to a "
                "file, log, or ZIP. There is no automatic fallback."
            )
        if ai_config.mode == "cloud":
            details += "\n\nThis cloud request may incur provider charges; verify the provider's current pricing before sending."
        if not messagebox.askokcancel("Confirm one AI request", details, parent=root):
            status.set("AI request cancelled. No image was sent.")
            return

        if token != session.generation or frame is None:
            status.set("The selected scope changed during confirmation. No image was sent.")
            return
        if target is not None and api.identify(target.handle) != target:
            invalidate_analysis()
            status.set("Window changed during confirmation. No image was sent.")
            return

        context = {"dx": observation.dx, "dy": observation.dy}
        configuration = ai_config
        ai_inspection = ai_observation = None
        ai_reviewed = False
        ai_text.set("One explicitly confirmed model request is in progress…")
        ai_worker_busy = True
        ai_worker_token = token
        update_ai_buttons()

        def request_once():
            try:
                result = MultimodalClient(configuration).inspect(
                    image_png, context, confirmed=True,
                )
                entry = (token, result, (observation.dx, observation.dy), None)
            except Exception as error:
                detail = str(error) if isinstance(error, (ProviderError, PermissionError)) else "provider request did not complete"
                entry = (token, None, None, f"{type(error).__name__}: {detail}")
            try:
                ai_results.put_nowait(entry)
            except Exception:
                pass

        try:
            Thread(target=request_once, daemon=True).start()
        except RuntimeError:
            ai_worker_busy = False
            ai_text.set("AI request could not be started. No suggestion was applied.")
            update_ai_buttons()
            return
        ai_worker_after = root.after(100, poll_ai)

    def review_ai(accepted):
        nonlocal model, model_source, ai_reviewed
        if ai_reviewed:
            status.set("This suggestion was already reviewed.")
            return
        if ai_inspection is None or ai_inspection.suggestion is None or ai_inspection.suggestion.action is None:
            status.set("There is no confident action suggestion to review.")
            return
        reason = simpledialog.askstring(
            "Review AI suggestion",
            "State why you accept (required) or reject (optional); up to 500 characters.",
            parent=root,
        )
        if reason is None:
            return
        reason = reason.strip()
        if len(reason) > 500:
            status.set("Review reason must be 500 characters or fewer.")
            return
        if accepted and not reason:
            status.set("Enter a reason before accepting the suggestion.")
            return
        try:
            if accepted:
                if model is None:
                    model = PlayStyle()
                trained = add_accepted_action_label(
                    model, ai_inspection.suggestion, ai_observation[0], ai_observation[1],
                    accepted=True,
                )
                model_source = "AI-assisted in-memory update; export to persist"
                session.result = None
                analysis_text.set("")
                if trained:
                    status.set(f"Accepted one labeled sample; local model now has {model.sample_count} samples.")
                else:
                    status.set(f"Accepted one label ({model.sample_count} collected); more varied labels are needed to train.")
            else:
                status.set("Suggestion rejected. The model and training samples were not changed.")
            ai_reviews.record(
                ai_inspection.suggestion, accepted, reason,
                ai_config.mode if ai_config else "local",
                ai_config.model if ai_config else "unknown",
                ai_config.provider if ai_config else "custom",
            )
            ai_reviewed = True
            update_ai_buttons()
        except (OSError, ValueError, RuntimeError) as error:
            status.set("Review could not be applied: " + str(error))

    def export_policy():
        nonlocal model_source
        from pathlib import Path
        if model is None or not model.ready:
            status.set("Accept enough varied labels or load a trained model first.")
            return
        path = filedialog.asksaveasfilename(
            parent=root, title="Export AI-assisted learning ZIP",
            filetypes=[("Signal Catch ZIP", "*.zip")], defaultextension=".zip",
            confirmoverwrite=False,
        )
        if not path:
            return
        try:
            save_package(model, Path(path))
            model_source = str(Path(path).resolve())
            status.set(f"Saved a new local learning ZIP with {model.sample_count} samples.")
            update_ai_buttons()
        except FileExistsError:
            status.set("That file already exists. Choose a new name.")
        except (OSError, ValueError, RuntimeError):
            status.set("Learning ZIP export failed; the current model remains in memory.")

    def export_reviews():
        from pathlib import Path
        if ai_config is None or not ai_reviews.records:
            status.set("There are no AI review decisions to export.")
            return
        path = filedialog.asksaveasfilename(
            parent=root, title="Export AI review log", filetypes=[("JSON", "*.json")],
            defaultextension=".json", confirmoverwrite=False,
        )
        if not path:
            return
        try:
            ai_reviews.save(path)
            status.set("Saved a new AI review log without screenshots or credentials.")
        except FileExistsError:
            status.set("That file already exists. Choose a new name.")
        except (OSError, ValueError, RuntimeError):
            status.set("AI review-log export failed; the in-memory review remains available.")

    def check():
        if target and api.identify(target.handle) != target:
            clear("Window changed. Select it again.")
        root.after(250, check)

    def region():
        if __package__:
            from .region_preview import select_region
        else:
            from region_preview import select_region

        def receive(image, area):
            nonlocal frame, target, source_label, source_rect, source_size, crop_mode, frame_timestamp
            frame = image
            frame_timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
            target = None
            source_label = "Primary display selection"
            source_rect = area
            source_size = (root.winfo_screenwidth(), root.winfo_screenheight())
            crop_mode = False
            show()
            status.set(f"Primary display {area}. Select a 480x300 crop, then analyze the retained image.")

        clear()
        picker.set("")
        select_region(root, api, receive, status)

    if region_enabled:
        ttk.Button(toolbar_top, text="Select screen area", command=region).pack(side="left", padx=4)
        ttk.Label(box, text="Screen area includes any windows visible inside the rectangle.").pack()
    for label, command in (("Refresh list", refresh), ("Allow one snapshot", allow),
                           ("Select 480x300 crop", select_fixed_crop),
                           ("Analyze Signal Catch", analyze)):
        ttk.Button(toolbar_top, text=label, command=command).pack(side="left", padx=4)
    for label, command in (("Apply x/y crop", select_crop_offsets),
                           ("Load local learning ZIP…", load_model), ("Clear (Esc)", clear)):
        ttk.Button(toolbar_bottom, text=label, command=command).pack(side="left", padx=4)
    ttk.Button(ai_toolbar_top, text="Configure AI…", command=configure_ai).pack(side="left", padx=4)
    ai_inspect_button = ttk.Button(ai_toolbar_top, text="AI review selected scope…", command=inspect_with_ai)
    ai_inspect_button.pack(side="left", padx=4)
    ai_accept_button = ttk.Button(ai_toolbar_bottom, text="Accept as training label…", command=lambda: review_ai(True), state="disabled")
    ai_accept_button.pack(side="left", padx=4)
    ai_reject_button = ttk.Button(ai_toolbar_bottom, text="Reject suggestion…", command=lambda: review_ai(False), state="disabled")
    ai_reject_button.pack(side="left", padx=4)
    ai_export_policy_button = ttk.Button(ai_toolbar_bottom, text="Export learning ZIP…", command=export_policy, state="disabled")
    ai_export_policy_button.pack(side="left", padx=4)
    ai_save_reviews_button = ttk.Button(ai_toolbar_bottom, text="Export AI review log…", command=export_reviews, state="disabled")
    ai_save_reviews_button.pack(side="left", padx=4)
    update_ai_buttons()
    picker.bind("<<ComboboxSelected>>", lambda _: clear("Press Allow to preview this window."))
    canvas.bind("<ButtonPress-1>", begin)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", finish)
    canvas.bind("<Motion>", drag)
    root.bind("<Escape>", lambda _: clear())
    refresh()
    check()
    root.mainloop()


if __name__ == "__main__":
    main()
