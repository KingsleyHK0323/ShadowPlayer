"""Adaptive, local desktop navigation for the ShadowPlayer application."""

import json
import math
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk
import unicodedata

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app import desktop_theme, navigation_icons
from shadowplayer_worker.privacy import privacy_notice

# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SourceCode02

# OpenAI-Codex_SourceCode05: Num Lock off can report keypad navigation separately.
_NAVIGATION_KEY_ALIASES = {"KP_Up": "Up", "KP_Down": "Down", "KP_Home": "Home", "KP_End": "End"}
_NAVIGATION_FOCUS_KEYS = ("Up", "Down", "Home", "End", *_NAVIGATION_KEY_ALIASES)
_TK_LOCK_MASK = 0x0002
_TK_ADDITIONAL_LOCK_MASKS = {
    "win32": 0x0008 | 0x0020,  # Tk uses Mod1 for Num Lock and Mod3 for Scroll Lock.
    "x11": 0x0010,  # The default XKB map uses Mod2 for Num Lock.
}
_BUTTON_METRIC_TEXT = "MMMMMMMMMMMMMMMM"
_SIDEBAR_PAD_X = (8, 4)
_SIDEBAR_PADDING = 8
_BRAND_ICON_GAP = 6


def window_size(requested, screen):
    """Fit the normal window to the available screen while keeping a usable minimum."""
    width, height = requested
    screen_width, screen_height = screen
    available_width = max(1, screen_width - 32)
    available_height = max(1, screen_height - 64)
    return (
        min(max(1, width), available_width),
        min(max(1, height), available_height),
    ), (min(720, available_width), min(480, available_height))


def configure_window(root, geometry, *, preserve_geometry=False):
    """Keep test placement intact and fit ordinary launches to the screen."""
    match = re.fullmatch(r"(\d+)x(\d+)(.*)", geometry)
    if match is None:
        raise ValueError("Invalid window geometry")
    size, minimum = window_size(
        (int(match[1]), int(match[2])),
        (root.winfo_screenwidth(), root.winfo_screenheight()),
    )
    root.minsize(*minimum)
    root.geometry(geometry if preserve_geometry else f"{size[0]}x{size[1]}")


def navigation_is_narrow(width, scale):
    """Collapse navigation before it crowds the page at the current display scale."""
    return width < round(900 * max(0.75, scale))


def reveal_fraction(start, end, visible_start, visible_end, extent):
    """Return a scroll fraction only when the focused item is outside the viewport."""
    if extent <= 0 or visible_end <= visible_start:
        return None
    if start >= visible_start and end <= visible_end:
        return None
    span = visible_end - visible_start
    target = start if start < visible_start or end - start > span else end - span
    return max(0.0, min(1.0, target / extent))


def wrap_display_text(source, width, measure):
    """Wrap localized labels without changing their stored source or command values."""
    if width <= 0:
        return source
    lines = []
    for paragraph in source.split("\n"):
        remaining = paragraph
        while remaining and measure(remaining) > width:
            end = 1
            while end < len(remaining) and measure(remaining[:end + 1]) <= width:
                end += 1
            space = remaining.rfind(" ", 0, end + 1)
            if space > 0:
                lines.append(remaining[:space])
                remaining = remaining[space + 1:].lstrip(" ")
            else:
                lines.append(remaining[:end])
                remaining = remaining[end:]
        lines.append(remaining)
    return "\n".join(lines)


def _descendant(widget, ancestor):
    while widget is not None:
        if widget is ancestor:
            return True
        widget = getattr(widget, "master", None)
    return False


def _reveal_on_canvas(canvas, widget):
    try:
        bounds = canvas.bbox("all")
        if not bounds or not widget.winfo_ismapped():
            return
        x = widget.winfo_rootx() - canvas.winfo_rootx() + canvas.canvasx(0)
        y = widget.winfo_rooty() - canvas.winfo_rooty() + canvas.canvasy(0)
        left, top = canvas.canvasx(0), canvas.canvasy(0)
        width, height = canvas.winfo_width(), canvas.winfo_height()
        horizontal = reveal_fraction(x, x + widget.winfo_width(), left, left + width, bounds[2])
        vertical = reveal_fraction(y, y + widget.winfo_height(), top, top + height, bounds[3])
        if horizontal is not None:
            canvas.xview_moveto(horizontal)
        if vertical is not None:
            canvas.yview_moveto(vertical)
    except (AttributeError, tk.TclError):
        pass


def _content_canvas_inset(container):
    if isinstance(container, tk.Canvas):
        return sum(container.winfo_pixels(container.cget(option))
                   for option in ("borderwidth", "highlightthickness"))
    return 0


def _content_rect_visible(widget, container):
    if not widget.winfo_viewable() or not container.winfo_viewable():
        return False
    inset = _content_canvas_inset(container)
    left = widget.winfo_rootx() - container.winfo_rootx()
    top = widget.winfo_rooty() - container.winfo_rooty()
    width, height = widget.winfo_width(), widget.winfo_height()
    return (width > 1 and height > 1
            and inset <= left <= container.winfo_width() - width - inset
            and inset <= top <= container.winfo_height() - height - inset)


def _center_content_in_canvas(canvas, widget):
    bounds = canvas.bbox("all")
    inset = _content_canvas_inset(canvas)
    width = canvas.winfo_width() - 2 * inset
    height = canvas.winfo_height() - 2 * inset
    widget_width, widget_height = widget.winfo_width(), widget.winfo_height()
    if not bounds or width < widget_width or height < widget_height:
        return False
    left, top, right, bottom = bounds
    if left >= right or top >= bottom:
        return False
    for start, size, visible, span, lower, upper, move in (
        (canvas.canvasx(widget.winfo_rootx() - canvas.winfo_rootx()),
         widget_width, canvas.canvasx(inset), width, left, right, canvas.xview_moveto),
        (canvas.canvasy(widget.winfo_rooty() - canvas.winfo_rooty()),
         widget_height, canvas.canvasy(inset), height, top, bottom, canvas.yview_moveto),
    ):
        if start < visible or start + size > visible + span:
            # Aim inside the full-visibility interval even when Tk quantizes scroll steps.
            center = start - (span - size) / 2
            move(max(0.0, min(1.0, (center - lower) / (upper - lower))))
    return True


# OpenAI-Codex_SourceCode01
class _ScrollPage:
    """Reflow to the viewport, retaining horizontal access for fixed-size canvases."""

    def __init__(self, parent, *, minimum_width=0):
        self.minimum_width = minimum_width
        self.frame = ttk.Frame(parent, style="App.TFrame")
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(self.frame, background="#101519", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)
        self.horizontal = ttk.Scrollbar(self.frame, orient="horizontal", command=self.canvas.xview)
        vertical.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=self.horizontal.set)
        self.content = ttk.Frame(self.canvas, style="App.TFrame")
        self._item = self.canvas.create_window(0, 0, anchor="nw", window=self.content)
        self._width = 0
        self._horizontal_visible = False
        self._sync_job = None
        self._destroyed = False
        self.canvas.bind("<Configure>", self._schedule, add="+")
        self.content.bind("<Configure>", self._schedule, add="+")
        self.frame.bind("<Destroy>", self._on_destroy, add="+")

    def _schedule(self, _event=None):
        if not self._destroyed and self._sync_job is None:
            self._sync_job = self.frame.after_idle(self._sync)

    def _on_destroy(self, event):
        if event.widget is not self.frame or self._destroyed:
            return
        self._destroyed = True
        job, self._sync_job = self._sync_job, None
        if job is not None:
            try:
                self.frame.after_cancel(job)
            except tk.TclError:
                pass

    def _sync(self):
        self._sync_job = None
        if self._destroyed:
            return
        try:
            viewport = max(1, self.canvas.winfo_width())
            width = max(viewport, self.minimum_width)
            if width != self._width:
                self.canvas.itemconfigure(self._item, width=width)
                self._width = width
            horizontal_needed = width > viewport
            if horizontal_needed != self._horizontal_visible:
                if horizontal_needed:
                    self.horizontal.grid(row=1, column=0, sticky="ew")
                else:
                    self.horizontal.grid_remove()
                    self.canvas.xview_moveto(0)
                self._horizontal_visible = horizontal_needed
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except tk.TclError:
            pass

    def reveal(self, widget):
        if _descendant(widget, self.content):
            _reveal_on_canvas(self.canvas, widget)


class DesktopShell:
    """Host existing pages without changing their navigation or consent callbacks."""

    def __init__(self, root, page_labels, *, on_page, on_settings, on_profile, icon=None):
        self.root = root
        self._active = None
        self._content_targets = {}
        self._content_skip_allowed = None
        self._content_move_active = False
        self._nav_visible = True
        self._nav_manually_set = False
        self._sidebar_width = None
        self._sidebar_request = None
        self._language = language.current()
        self._scroll_pages = {}
        self._hosts = {}
        self._localized = []
        self._wrap_limits = {}
        self.page_frames = {}
        self.nav_buttons = {}
        self._nav_icon_pages = {}
        self._nav_icon_size = None
        self._nav_images = {}
        self._nav_attached_images = {}
        self._nav_viewport_width = None
        self._nav_scroll_geometry = None
        self._nav_layout_scale = None
        self.shell = ttk.Frame(root, style="App.TFrame")
        self.shell.pack(fill="both", expand=True)
        self.shell.columnconfigure(1, weight=1)
        self.shell.rowconfigure(1, weight=1)
        self._shell_header = header = ttk.Frame(self.shell, style="Panel.TFrame", padding=(8, 4))
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._nav_toggle = ttk.Button(
            header, text=shell_text("Collapse navigation", self._language),
            command=self._toggle_navigation,
        )
        self._nav_toggle.grid(row=0, column=0, sticky="w")
        self._content_skip = ttk.Button(
            header, name="skip_to_content", text=shell_text("Skip to content", self._language),
            command=self._skip_to_content,
        )
        self._content_skip.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self._content_skip.state(("disabled",))
        self._content_header_stacked = False
        header.bind("<Configure>", self._layout_content_header, add="+")
        header.bind("<<ThemeChanged>>", self._layout_content_header, add="+")
        self.sidebar = ttk.Frame(self.shell, style="Panel.TFrame", padding=_SIDEBAR_PADDING, width=1)
        self.sidebar.grid(row=1, column=0, sticky="nsew", padx=_SIDEBAR_PAD_X, pady=8)
        # The sidebar's capped request owns its width. Its children fill the space it receives.
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(1, weight=1)
        self._brand = ttk.Frame(self.sidebar, style="Panel.TFrame")
        self._brand.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self._brand_icon = None
        if icon is not None:
            self._brand_icon = ttk.Label(self._brand, image=icon)
            self._brand_icon.grid(row=0, column=0, sticky="w", padx=(0, _BRAND_ICON_GAP))
        self._brand_label = ttk.Label(self._brand, text="SHADOWPLAYER", style="Section.TLabel")
        self._brand_label.grid(row=0, column=1, sticky="w")
        self._brand.bind("<Configure>", lambda event: self._fit_sidebar_brand(event.width), add="+")
        nav_area = ttk.Frame(self.sidebar, style="Panel.TFrame")
        nav_area.grid(row=1, column=0, sticky="nsew")
        nav_area.rowconfigure(0, weight=1)
        nav_area.columnconfigure(0, weight=1)
        self._nav_canvas = tk.Canvas(nav_area, background="#101519", highlightthickness=0, width=160)
        self._nav_canvas.grid(row=0, column=0, sticky="nsew")
        self._nav_bar = ttk.Scrollbar(nav_area, orient="vertical", command=self._nav_canvas.yview)
        self._nav_bar.grid(row=0, column=1, sticky="ns")
        self._nav_canvas.configure(yscrollcommand=self._nav_bar.set)
        self._nav_content = ttk.Frame(self._nav_canvas, style="Panel.TFrame")
        self._nav_item = self._nav_canvas.create_window(0, 0, anchor="nw", window=self._nav_content)
        self._nav_content.bind("<Configure>", self._sync_navigation_scroll, add="+")
        self._nav_canvas.bind("<Configure>", self._resize_navigation_viewport, add="+")
        self._nav_canvas.bind(
            "<Map>",
            lambda event: self._reflow_children(self._nav_content, event.widget.winfo_width()),
            add="+",
        )
        self._nav_content.bind("<Destroy>", self._release_navigation_icons, add="+")
        self.sidebar.bind("<<ThemeChanged>>", self._on_navigation_theme, add="+")
        for page, label in page_labels.items():
            button = ttk.Button(
                self._nav_content, text=label, width=0, command=lambda key=page: on_page(key),
            )
            button.pack(fill="x", pady=2)
            self.nav_buttons[page] = button
            for key in _NAVIGATION_FOCUS_KEYS:
                button.bind(f"<KeyPress-{key}>", self._move_navigation_focus, add="+")
            if page in navigation_icons.PATHS:
                self._nav_icon_pages[button] = page
            self.localize(button, label, self._language)
        settings_button = ttk.Button(self._nav_content, text="Settings", width=0, command=on_settings)
        settings_button.pack(fill="x", pady=(8, 2))
        self.localize(settings_button, "Settings", self._language)
        profile_caption = "KingsleyHK0323  ↗"
        profile_button = ttk.Button(self._nav_content, text=profile_caption, width=0, command=on_profile)
        profile_button.pack(fill="x", pady=2)
        self.localize(profile_button, profile_caption, self._language)
        # Measure native padding without the live caption or its minimum character width.
        # The probe is unmanaged, so changing its request cannot resize the sidebar.
        self._button_sizing_probe = ttk.Button(
            self.sidebar, text=_BUTTON_METRIC_TEXT, width=0, takefocus=False,
        )
        self.host = ttk.Frame(self.shell, style="App.TFrame")
        self.host.grid(row=1, column=1, sticky="nsew", padx=(0, 8), pady=8)
        self.host.rowconfigure(0, weight=1)
        self.host.columnconfigure(0, weight=1)
        for page in page_labels:
            if page == "monitor":
                frame = ttk.Frame(self.host, style="App.TFrame")
                self._hosts[page] = frame
                self.page_frames[page] = frame
            else:
                viewport = _ScrollPage(self.host, minimum_width=510 if page in ("teach", "imitate") else 0)
                self._scroll_pages[page] = viewport
                self._hosts[page] = viewport.frame
                self.page_frames[page] = viewport.content
        root.bind("<FocusIn>", self._on_native_focus, add="+")
        root.bind("<Configure>", self._on_configure, add="+")

    def _scale(self):
        return max(0.75, self.root.winfo_fpixels("1i") / 96.0)

    def _toggle_navigation(self):
        # OpenAI-Codex_SourceCode03: resizing must respect an explicit sidebar choice.
        self._nav_manually_set = True
        self._nav_visible = not self._nav_visible
        self._layout_navigation(self.root.winfo_width())

    def _resize_navigation(self, width):
        if width <= 1:
            return
        if not self._nav_manually_set:
            visible = not navigation_is_narrow(width, self._scale())
            if visible != self._nav_visible:
                self._nav_visible = visible
                self._layout_navigation(width)
                return
        self._resize_sidebar_column(width)

    def _resize_sidebar_column(self, available_width):
        minimum = 0
        if self._nav_visible:
            if available_width <= 1:
                return
            # Keep at least half the window for the current page, even at high DPI.
            cap = available_width // 2
            minimum = min(round(180 * self._scale()), cap)
            padx = _SIDEBAR_PAD_X if cap > 2 * sum(_SIDEBAR_PAD_X) else (0, 0)
            # These natural requests do not depend on the last canvas layout or wordmark visibility.
            scroll_width = self._nav_canvas.winfo_reqwidth() + self._nav_bar.winfo_reqwidth()
            content_width = max(scroll_width, sum(self._sidebar_brand_widths()))
            natural_width = content_width + 2 * _SIDEBAR_PADDING + sum(padx)
            frame_width = min(cap, max(minimum, natural_width)) - sum(padx)
            request = (frame_width, padx)
            if request != self._sidebar_request:
                self.sidebar.configure(width=frame_width)
                self.sidebar.grid_configure(padx=padx)
                self._sidebar_request = request
            self._fit_sidebar_brand(self._brand.winfo_width())
        if minimum != self._sidebar_width:
            self._sidebar_width = minimum
            self.shell.columnconfigure(0, minsize=minimum)

    def _sidebar_brand_widths(self):
        icon = self._brand_icon
        icon_width = icon.winfo_reqwidth() + _BRAND_ICON_GAP if icon is not None else 0
        return icon_width, self._brand_label.winfo_reqwidth()

    def _fit_sidebar_brand(self, width):
        if width <= 1:
            return
        icon_width, label_width = self._sidebar_brand_widths()
        show_icon = self._brand_icon is not None and icon_width <= width
        show_label = label_width + (icon_width if show_icon else 0) <= width
        for widget, show in ((self._brand_icon, show_icon), (self._brand_label, show_label)):
            if widget is not None and show != (widget.winfo_manager() == "grid"):
                if show:
                    widget.grid()
                else:
                    widget.grid_remove()

    def _resize_navigation_viewport(self, event):
        if event.width > 1 and event.width != self._nav_viewport_width:
            self._nav_canvas.itemconfigure(self._nav_item, width=event.width)
            self._nav_viewport_width = event.width
            self._reflow_children(self._nav_content, event.width)
        self._sync_navigation_scroll(event)

    def _on_navigation_theme(self, event):
        if event.widget is self.sidebar:
            self._resize_navigation(self.root.winfo_width())
            self._reflow_children(self._nav_content, self._nav_canvas.winfo_width())

    # OpenAI-Codex_SourceCode01
    def _release_navigation_icons(self, event):
        if event.widget is self._nav_content:
            self._nav_attached_images.clear()
            self._nav_images.clear()

    def _measure_button_padding(self, style, measure, cache, image="", image_width=0):
        key = (style, image_width)
        if key not in cache:
            probe = self._button_sizing_probe
            probe.configure(style=style, image=str(image), compound="left" if image_width else "none")
            try:
                cache[key] = max(0, probe.winfo_reqwidth() - measure(_BUTTON_METRIC_TEXT))
            finally:
                if image_width:
                    probe.configure(image="")
        return cache[key]

    def _navigation_button_padding(self, button, page, width, glyph_width, scale, measure_padding):
        size = navigation_icons.icon_size(scale)
        if size != self._nav_icon_size:
            self._nav_icon_size = size
            self._nav_images.clear()

        images = self._nav_images.get(page)
        if images is None:
            images = navigation_icons.make_navigation_images(self.root, page, size)
            self._nav_images[page] = images
        normal, disabled = images
        image_width = navigation_icons.image_width(size)
        # The probe includes the native chrome and compound image spacing at this scale.
        image_padding = max(round(36 * scale) + image_width, measure_padding(normal, image_width))
        attached = self._nav_attached_images.get(button)
        if width - image_padding < glyph_width:
            if attached:
                button.configure(image="")
                del self._nav_attached_images[button]
            return max(round(32 * scale), measure_padding())

        if images is not attached:
            button.configure(image=(str(normal), "disabled", str(disabled)), compound="left")
            self._nav_attached_images[button] = images
        return image_padding

    def _sync_navigation_scroll(self, _event):
        try:
            bounds = self._nav_canvas.bbox("all")
            viewport = (self._nav_canvas.winfo_width(), self._nav_canvas.winfo_height())
            geometry = (bounds, viewport)
            previous = self._nav_scroll_geometry
            if geometry == previous:
                return
            if previous is None or bounds != previous[0]:
                self._nav_canvas.configure(scrollregion=bounds)
            self._nav_scroll_geometry = geometry
            focused = self.root.focus_get()
            if focused is not None and _descendant(focused, self._nav_content):
                _reveal_on_canvas(self._nav_canvas, focused)
        except (KeyError, tk.TclError):
            pass

    def _refresh_navigation_caption(self):
        caption = shell_text(
            "Collapse navigation" if self._nav_visible else "Expand navigation", self._language,
        )
        if str(self._nav_toggle.cget("text")) != caption:
            self._nav_toggle.configure(text=caption)

    def _layout_navigation(self, width):
        self._refresh_navigation_caption()
        self._layout_content_header()
        if self._nav_visible:
            self.sidebar.grid()
            self.host.grid_configure(column=1, columnspan=1, padx=(0, 8))
        else:
            try:
                focused = self.root.focus_get()
                if focused is not None and _descendant(focused, self.sidebar):
                    self._nav_toggle.focus_set()
            except (KeyError, tk.TclError):
                pass
            self.sidebar.grid_remove()
            self.host.grid_configure(column=0, columnspan=2, padx=8)
        self._resize_sidebar_column(width)

    def responsive_pair(self, parent, first, second, *, footer=None):
        """Stack the Home section navigation above its content when space is limited."""
        narrow = [None]

        def resize(event):
            if event.widget is not parent:
                return
            stacked = event.width < round(680 * self._scale())
            if stacked == narrow[0]:
                return
            narrow[0] = stacked
            parent.columnconfigure(0, weight=1 if stacked else 0, minsize=0 if stacked else 160)
            parent.columnconfigure(1, weight=0 if stacked else 1, minsize=0)
            parent.rowconfigure(1, weight=0 if stacked else 1)
            parent.rowconfigure(2, weight=1 if stacked else 0)
            if footer is not None:
                footer.grid_configure(row=3 if stacked else 2)
            if stacked:
                first.grid_configure(row=1, column=0, sticky="ew", padx=0, pady=(0, 6))
                second.grid_configure(row=2, column=0, sticky="nsew", padx=0)
            else:
                first.grid_configure(row=1, column=0, sticky="nsew", padx=(0, 8), pady=0)
                second.grid_configure(row=1, column=1, sticky="nsew", padx=0)

        parent.bind("<Configure>", resize, add="+")

    def localize(self, widget, source, code):
        self._localized.append((widget, source))
        widget.configure(text=shell_text(source, code))
        return widget

    def refresh_text(self, code):
        previous_language = self._language
        self._language = code
        self._refresh_navigation_caption()
        self._content_skip.configure(text=shell_text("Skip to content", code))
        self._layout_content_header()
        parents = set()
        for widget, source in self._localized:
            try:
                parent = widget.master
                caption = shell_text(source, code)
                if str(widget.cget("text")) != caption:
                    # A synchronous reflow will refresh wrapped buttons whose translation is unchanged.
                    keep_wrapped = (
                        isinstance(widget, ttk.Button)
                        and caption == shell_text(source, previous_language)
                        and isinstance(parent, (tk.Frame, ttk.Frame, tk.Toplevel))
                        and parent.winfo_width() > 1
                    )
                    if not keep_wrapped:
                        widget.configure(text=caption)
                parents.add(parent)
            except tk.TclError:
                pass
        for parent in parents:
            try:
                self._reflow_children(parent, parent.winfo_width())
            except tk.TclError:
                pass

    def raise_page(self, page):
        host = self._hosts[page]
        if page == self._active:
            return
        if self._active is not None:
            self._hosts[self._active].grid_remove()
        host.grid(row=0, column=0, sticky="nsew")
        self._active = page
        for key, button in self.nav_buttons.items():
            style = "SelectedNav.TButton" if key == page else "TButton"
            if str(button.cget("style")) != style:
                button.configure(style=style)
        if self._nav_canvas.winfo_viewable() == 1:
            self._reflow_children(self._nav_content, self._nav_canvas.winfo_width())
        # Keep keyboard activation on navigation, including the initial page.
        focus_target = self.nav_buttons[page] if self._nav_visible else self._nav_toggle
        focus_target.focus_set()
        self.refresh_content_skip()

    def _layout_content_header(self, _event=None):
        """Keep both native captions intact when the second button needs its own row."""
        width = self._shell_header.winfo_width()
        if type(width) is not int or width <= 1:
            return
        needed = self._nav_toggle.winfo_reqwidth() + self._content_skip.winfo_reqwidth() + 6 + 16
        stacked = width < needed
        if stacked == self._content_header_stacked:
            return
        self._content_header_stacked = stacked
        if stacked:
            self._content_skip.grid_configure(row=1, column=0, columnspan=2, padx=0, pady=(4, 0))
        else:
            self._content_skip.grid_configure(row=0, column=1, columnspan=1, padx=(6, 0), pady=0)

    def register_content_target(self, page, heading, *, first_control, viewport=None):
        """Register the page's existing heading and a live resolver for its safe first control."""
        if (page not in self.page_frames or page in self._content_targets or not callable(first_control)
                or not isinstance(heading, ttk.Label) or not _descendant(heading, self.page_frames[page])
                or (viewport is not None and (
                    not isinstance(viewport, tk.Canvas)
                    or not _descendant(viewport, self.page_frames[page])
                    or not _descendant(heading, viewport)
                ))):
            raise ValueError("Invalid content focus target")
        heading.configure(style="ContentHeading.Title.TLabel", takefocus=False)
        self._content_targets[page] = (heading, first_control, viewport)
        heading.bind("<KeyPress-Tab>", self._tab_from_content_heading, add="+")

        def unregister(event):
            if event.widget is heading:
                self._content_targets.pop(page, None)
                self.refresh_content_skip()

        heading.bind("<Destroy>", unregister, add="+")
        self.refresh_content_skip()

    def set_content_skip_allowed(self, predicate):
        """Set the UI owner's read-only permission check and refresh the header button."""
        self._content_skip_allowed = predicate
        self.refresh_content_skip()

    def _can_skip_content(self, page):
        if (page is None or page != self._active or page not in self._content_targets
                or self.page_frames.keys() != self._content_targets.keys()):
            return False
        try:
            return self._content_skip_allowed is not None and self._content_skip_allowed() is True
        except Exception:
            return False

    def refresh_content_skip(self):
        """Reflect the current permission without changing focus."""
        try:
            self._content_skip.state(("!disabled",) if self._can_skip_content(self._active) else ("disabled",))
        except tk.TclError:
            pass

    def _content_focus_anchor(self):
        focused = self.root.focus_displayof()
        if (focused is None or not focused.winfo_viewable()
                or focused.winfo_toplevel() is not self.root or self.root.grab_current() is not None):
            return None
        stack = self.root.tk.splitlist(self.root.tk.call("wm", "stackorder", str(self.root)))
        return focused if tuple(map(str, stack)) == (str(self.root),) else None

    def _skip_to_content(self):
        self._move_content_focus(to_first=False)

    def _tab_from_content_heading(self, event):
        entry = self._content_targets.get(self._active)
        if entry is None or event.widget is not entry[0]:
            return None
        try:
            if self._unmodified_navigation_key(event) and self._move_content_focus(to_first=True):
                return "break"
        except tk.TclError:
            pass
        return None

    def _move_content_focus(self, *, to_first):
        if self._content_move_active:
            return False
        self._content_move_active = True
        try:
            return self._perform_content_focus(to_first=to_first)
        except Exception:
            # External widget resolvers and destroyed Tk objects cannot grant a focus move.
            return False
        finally:
            self._content_move_active = False

    def _perform_content_focus(self, *, to_first):
        page = self._active
        if not self._can_skip_content(page):
            return False
        entry = self._content_targets[page]
        heading, first_control, viewport = entry
        anchor = self._content_focus_anchor()
        if (anchor is None or (to_first and anchor is not heading)
                or (not to_first and (not self._content_skip.winfo_viewable()
                                      or self._content_skip.instate(("disabled",))))):
            return False

        page_frame = self.page_frames[page]
        destination = first_control() if to_first else heading

        def current():
            return (self._content_targets.get(page) is entry and self._can_skip_content(page)
                    and self._content_focus_anchor() is anchor)

        def valid_target():
            if (destination is None or not _descendant(destination, page_frame)
                    or (viewport is not None and not _descendant(destination, viewport))
                    or not destination.winfo_viewable() or destination.winfo_toplevel() is not self.root):
                return False
            return not to_first or (
                destination is not heading
                and str(destination.cget("takefocus")).lower() not in ("0", "false")
                and ("state" not in destination.keys() or str(destination.cget("state")) != "disabled")
                and (not isinstance(destination, ttk.Widget) or not destination.instate(("disabled",)))
            )

        if not current() or not valid_target() or not self._reveal_content_target(destination, page_frame, current):
            return False
        if (to_first and first_control() is not destination) or not valid_target() or not current():
            return False
        destination.focus_set()
        return self.root.focus_displayof() is destination

    def _reveal_content_target(self, widget, page_frame, current):
        """Reveal through the actual ancestor canvases, checking the final clipped rectangle."""
        ancestors = []
        parent = widget.master
        while parent is not None:
            ancestors.append(parent)
            if parent is self.root:
                break
            parent = parent.master
        if page_frame not in ancestors or not ancestors or ancestors[-1] is not self.root:
            return False
        for parent in ancestors:
            if not isinstance(parent, tk.Canvas) or _content_rect_visible(widget, parent):
                continue
            if not current() or not _center_content_in_canvas(parent, widget):
                return False
            # Let Tk apply this scroll's coordinates before inspecting an outer canvas.
            # Idle handlers may change the page or focus, so revalidate after each pass.
            self.root.update_idletasks()
            if not current() or not _content_rect_visible(widget, parent):
                return False
        return all(_content_rect_visible(widget, parent) for parent in ancestors)

    def _unmodified_navigation_key(self, event):
        if not event.state & ~_TK_LOCK_MASK:
            return True
        windowing_system = self.root.tk.call("tk", "windowingsystem")
        lock_mask = _TK_LOCK_MASK | _TK_ADDITIONAL_LOCK_MASKS.get(windowing_system, 0)
        return not event.state & ~lock_mask

    def _move_navigation_focus(self, event):
        """Move focus among page buttons and let the existing FocusIn handler reveal it."""
        if not self._nav_visible or event.keysym not in _NAVIGATION_FOCUS_KEYS:
            return None
        widget = event.widget
        try:
            if not self._unmodified_navigation_key(event):
                return None
            if (
                self.root.focus_get() is not widget
                or widget.winfo_toplevel() is not self.root
                or self.root.grab_current() is not None
            ):
                return None
            buttons = [
                button for button in self.nav_buttons.values()
                if button.winfo_viewable() and not button.instate(("disabled",))
            ]
            if widget not in buttons:
                return None
            canvas = self._nav_canvas
            left, top = canvas.winfo_rootx(), canvas.winfo_rooty()
            x, y = widget.winfo_rootx(), widget.winfo_rooty()
            if (
                x + widget.winfo_width() <= left or x >= left + canvas.winfo_width()
                or y + widget.winfo_height() <= top or y >= top + canvas.winfo_height()
            ):
                return None
            key = _NAVIGATION_KEY_ALIASES.get(event.keysym, event.keysym)
            if key == "Home":
                index = 0
            elif key == "End":
                index = len(buttons) - 1
            else:
                index = buttons.index(widget) + (-1 if key == "Up" else 1)
            if 0 <= index < len(buttons) and buttons[index] is not widget:
                buttons[index].focus_set()
        except (KeyError, tk.TclError):
            return None
        return "break"

    # OpenAI-Codex_SourceCode05: Tk reports FocusIn for ancestors and can deliver stale events.
    def _on_native_focus(self, event):
        try:
            focused = self.root.focus_displayof()
            if (focused is None or focused is not event.widget or focused.winfo_toplevel() is not self.root
                    or not focused.winfo_viewable() or self.root.grab_current() is not None):
                return
        except (KeyError, tk.TclError):
            return
        self._on_focus(event)

    def _on_focus(self, event):
        widget = event.widget
        if _descendant(widget, self._nav_content):
            _reveal_on_canvas(self._nav_canvas, widget)
        else:
            viewport = self._scroll_pages.get(self._active)
            if viewport is not None:
                viewport.reveal(widget)

    def _on_configure(self, event):
        widget = event.widget
        if widget is self.root or widget is self.shell:
            scale = self._scale()
            # OpenAI-Codex_SourceCode01: Tk has reported a new scale before navigation is refit.
            desktop_theme.refresh_desktop_theme_scale(self.root, scale)
            self._resize_navigation(event.width)
            if self._nav_canvas.winfo_viewable() == 1 and self._nav_layout_scale != scale:
                self._reflow_children(self._nav_content, self._nav_canvas.winfo_width())
            return
        # A canvas scroll moves its embedded frame and can emit Configure without a resize.
        if widget is not self._nav_content and _descendant(widget, self.shell):
            self._reflow_children(widget, event.width)

    def bind_responsive(self, window):
        """Wrap existing labels within a separate settings dialog."""
        window.bind("<Configure>", lambda event: self._reflow_children(event.widget, event.width), add="+")

    def _reflow_children(self, widget, width):
        if not isinstance(widget, (tk.Frame, ttk.Frame, tk.Toplevel)) or width <= 1:
            return
        try:
            navigation = widget is self._nav_content
            scale = self._scale() if navigation else None
            if navigation:
                self._nav_layout_scale = scale
            padding_cache = {}
            # OpenAI-Codex_SourceCode01: named font metrics can change between reflows.
            measured_widths = {}
            for child in widget.winfo_children():
                source = next((text for item, text in self._localized if item is child), None)
                if source is not None and isinstance(child, ttk.Button):
                    if scale is None:
                        scale = self._scale()
                    style = str(child.cget("style")) or "TButton"
                    font = ttk.Style(child).lookup(style, "font") or "TkDefaultFont"
                    font_key = str(font)

                    def measure(text):
                        key = (font_key, text)
                        if key not in measured_widths:
                            measured_widths[key] = int(child.tk.call("font", "measure", font, text))
                        return measured_widths[key]

                    def measure_padding(image="", image_width=0):
                        return self._measure_button_padding(style, measure, padding_cache, image, image_width)

                    caption = shell_text(source, self._language)
                    page = self._nav_icon_pages.get(child) if navigation else None
                    if page is None:
                        padding = max(round(32 * scale), measure_padding())
                    else:
                        glyph_width = max(
                            (measure(char) for char in set(caption) if not char.isspace()), default=1,
                        )
                        padding = self._navigation_button_padding(
                            child, page, width, glyph_width, scale, measure_padding,
                        )
                    label = wrap_display_text(caption, max(1, width - padding), measure)
                    if str(child.cget("text")) != label:
                        child.configure(text=label)
                    continue
                if not isinstance(child, (tk.Label, ttk.Label)):
                    continue
                if child not in self._wrap_limits:
                    limit = child.winfo_pixels(str(child.cget("wraplength")))
                    if limit <= 0:
                        continue
                    self._wrap_limits[child] = limit
                limit = self._wrap_limits[child]
                if scale is None:
                    scale = self._scale()
                label_width = min(limit, max(40, width - round(24 * scale)))
                if child.winfo_pixels(str(child.cget("wraplength"))) != label_width:
                    child.configure(wraplength=label_width)
        except tk.TclError:
            pass


_SHELL_TEXT = {
    "Collapse navigation": ("Collapse navigation", "收合導覽", "收合導覽", "收起导航"),
    "Expand navigation": ("Expand navigation", "展開導覽", "展開導覽", "展开导航"),
    "Skip to content": ("Skip to content", "跳至內容", "跳至內容", "跳至内容"),
    "Home": ("Home", "首頁", "首頁", "首页"),
    "Game Monitor": ("Game Monitor", "遊戲監察", "遊戲監控", "游戏监控"),
    "Teach": ("Teach", "示範教學", "示範教學", "示范教学"),
    "Imitate": ("Imitate", "模仿", "模仿", "模仿"),
    "AI assist": ("AI assist", "AI 輔助", "AI 輔助", "AI 辅助"),
    "Learning data": ("Learning data", "學習資料", "學習資料", "学习数据"),
    "Settings": ("Settings", "設定", "設定", "设置"),
    "Finish a Teach round, try the ready model in Imitate, then choose data to export in Learning data.": (
        "Finish a Teach round, try the ready model in Imitate, then choose data to export in Learning data.",
        "完成一輪示範教學，在模仿試玩已就緒的模型，再到學習資料選擇要匯出的資料。",
        "完成一輪示範教學，在模仿試用已就緒的模型，再到學習資料選擇要匯出的資料。",
        "完成一轮示范教学，在模仿中试用就绪的模型，再到学习数据选择要导出的数据。",
    ),
    "1. Teach": ("1. Teach", "1. 示範教學", "1. 示範教學", "1. 示范教学"),
    "2. Imitate": ("2. Imitate", "2. 模仿", "2. 模仿", "2. 模仿"),
    "3. Review & Export ZIP": ("3. Review & Export ZIP", "3. 審閱並匯出 ZIP", "3. 檢閱並匯出 ZIP", "3. 审阅并导出 ZIP"),
    "Complete a Teach round first. Open Teach, select Start Teach, and finish the round.": (
        "Complete a Teach round first. Open Teach, select Start Teach, and finish the round.",
        "請先完成一輪示範教學。開啟示範教學，選擇開始示範教學並完成回合。",
        "請先完成一輪示範教學。開啟示範教學，選擇開始示範教學並完成回合。",
        "请先完成一轮示范教学。打开示范教学，选择开始示范教学并完成回合。",
    ),
    "A model is ready. Open Imitate to try it, then review and export in Learning data.": (
        "A model is ready. Open Imitate to try it, then review and export in Learning data.",
        "模型已就緒。開啟模仿試玩，再到學習資料審閱及匯出。",
        "模型已就緒。開啟模仿試玩，再到學習資料檢閱及匯出。",
        "模型已就绪。打开模仿试用，再到学习数据审阅和导出。",
    ),
}


def shell_text(source, code):
    values = _SHELL_TEXT.get(source)
    index = {"en-GB": 0, "zh-HK": 1, "zh-TW": 2, "zh-CN": 3}.get(code)
    return values[index] if values is not None and index is not None else update_text(source, code)


def update_identity(label):
    """Parse the displayed program identity. This does not verify a digital signature."""
    if type(label) is not str or len(label) > 50:
        return None
    match = re.fullmatch(
        r"ShadowPlayer (?:(Snapshot) v|v)?"
        r"((?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,3}))",
        label,
    )
    if match is None:
        return None
    return match.group(2), "snapshot" if match.group(1) else "release"

_UPDATE_TEXT = {
    "Check for updates…": (
        "Check for updates…", "檢查更新…", "檢查更新…", "检查更新…",
    ),
    "Check for updates and manage automatic checks…": (
        "Check for updates and manage automatic checks…",
        "檢查更新及管理自動檢查…", "檢查更新與管理自動檢查…", "检查更新和管理自动检查…",
    ),
    "Automatic checks have not been chosen.": (
        "Automatic checks have not been chosen.", "尚未選擇自動檢查。", "尚未選擇自動檢查。", "尚未选择自动检查。",
    ),
    "Automatic checks are off.": (
        "Automatic checks are off.", "自動檢查已關閉。", "自動檢查已關閉。", "自动检查已关闭。",
    ),
    "Automatic checks are enabled.": (
        "Automatic checks are enabled.", "自動檢查已啟用。", "自動檢查已啟用。", "自动检查已启用。",
    ),
    "Automatic checks are enabled for the next launch.": (
        "Automatic checks are enabled for the next launch.", "自動檢查將於下次啟動啟用。",
        "自動檢查將於下次啟動啟用。", "自动检查将在下次启动时启用。",
    ),
    "Update preference was not saved": (
        "Update preference was not saved", "未能儲存更新偏好設定", "無法儲存更新偏好設定", "未能保存更新偏好设置",
    ),
    "Remember automatic update checks": (
        "Remember automatic update checks", "記住自動更新檢查", "記住自動更新檢查", "记住自动更新检查",
    ),
    # OpenAI-Codex_SourceCode02: make both outcomes explicit before consent.
    "Check GitHub for updates now and each time ShadowPlayer starts? Choose No to keep automatic checks off and skip this check. To check once, select “Check for updates…” on Home.": (
        "Check GitHub for updates now and each time ShadowPlayer starts? Choose No to keep automatic checks off and skip this check. To check once, select “Check for updates…” on Home.",
        "要現在及每次啟動 ShadowPlayer 時，透過 GitHub 檢查更新嗎？選擇「否」會略過本次檢查並關閉自動檢查。如只想檢查一次，請在首頁選擇「檢查更新…」。",
        "要現在及每次啟動 ShadowPlayer 時，透過 GitHub 檢查更新嗎？選擇「否」會略過本次檢查並關閉自動檢查。若只想檢查一次，請在首頁選擇「檢查更新…」。",
        "要现在及每次启动 ShadowPlayer 时通过 GitHub 检查更新吗？选择“否”会跳过本次检查并关闭自动检查。如果只想检查一次，请在首页选择“检查更新…”。",
    ),
    "Turning off automatic checks stops them now. Turning them on takes effect on the next launch.": (
        "Turning off automatic checks stops them now. Turning them on takes effect on the next launch.",
        "關閉自動檢查會立即停止檢查。開啟後將於下次啟動生效。",
        "關閉自動檢查會立即停止檢查。開啟後將於下次啟動生效。",
        "关闭自动检查会立即停止检查。开启后将在下次启动时生效。",
    ),
    "Automatic update changes take effect on the next launch.": (
        "Automatic update changes take effect on the next launch.",
        "自動更新檢查的變更將於下次啟動生效。",
        "自動更新檢查的變更將於下次啟動生效。",
        "自动更新检查的更改将在下次启动时生效。",
    ),
    "Automatic checks are disabled for this session. The previous setting may still be used after restart. Open Settings, turn off automatic checks, and select Save again. Check local preference-folder permissions if saving still fails.": (
        "Automatic checks are disabled for this session. The previous setting may still be used after restart. Open Settings, turn off automatic checks, and select Save again. Check local preference-folder permissions if saving still fails.",
        "本次工作階段已停用自動檢查。重新啟動後可能仍會使用舊設定。請在設定關閉自動檢查並再次儲存。若仍失敗，請檢查本機偏好設定資料夾的權限。",
        "本次工作階段已停用自動檢查。重新啟動後可能仍會使用舊設定。請在設定關閉自動檢查並再次儲存。若仍失敗，請檢查本機偏好設定資料夾的權限。",
        "本次会话已停用自动检查。重启后可能仍会使用旧设置。请在设置中关闭自动检查并再次保存。若仍失败，请检查本地偏好设置文件夹权限。",
    ),
    "Automatic checks could not be saved and remain disabled for this session. Open Settings and select Save again after checking local preference-folder permissions.": (
        "Automatic checks could not be saved and remain disabled for this session. Open Settings and select Save again after checking local preference-folder permissions.",
        "無法儲存自動檢查設定，本次工作階段仍停用。請檢查本機偏好設定資料夾權限後，在設定再次儲存。",
        "無法儲存自動檢查設定，本次工作階段仍停用。請檢查本機偏好設定資料夾權限後，在設定再次儲存。",
        "无法保存自动检查设置，本次会话仍停用。请检查本地偏好设置文件夹权限后，在设置中再次保存。",
    ),
    "Allow automatic update checks": (
        "Allow automatic update checks",
        "允許自動檢查更新", "允許自動檢查更新", "允许自动检查更新",
    ),
    "Automatic checks are optional. Downloads and installation require separate confirmation.": (
        "Automatic checks are optional. Downloads and installation require separate confirmation.",
        "自動檢查屬自選功能。下載及安裝須分別確認。",
        "自動檢查為選用功能。下載與安裝須分別確認。",
        "自动检查为可选功能。下载和安装需要分别确认。",
    ),
}


def update_text(source, code):
    """Translate only the fixed labels owned by the update settings controls."""
    index = {"en-GB": 0, "zh-HK": 1, "zh-TW": 2, "zh-CN": 3}.get(code)
    values = _UPDATE_TEXT.get(source)
    return values[index] if values is not None and index is not None else source


def update_permission_status(permission, active, code):
    if permission is True:
        source = "Automatic checks are enabled." if active else "Automatic checks are enabled for the next launch."
    elif permission is False:
        source = "Automatic checks are off."
    else:
        source = "Automatic checks have not been chosen."
    return update_text(source, code)


def update_failure_text(permission, code):
    if permission is False:
        source = ("Automatic checks are disabled for this session. The previous setting may still be used after restart. "
                  "Open Settings, turn off automatic checks, and select Save again. "
                  "Check local preference-folder permissions if saving still fails.")
    else:
        source = ("Automatic checks could not be saved and remain disabled for this session. "
                  "Open Settings and select Save again after checking local preference-folder permissions.")
    return update_text(source, code)


class UpdatePermissionState:
    """Keep startup authorization revocable even when local persistence fails."""

    def __init__(self, permission):
        self.permission = permission if type(permission) is bool else None
        self.active = True
        self._cancel = None

    def allowed(self):
        return self.active and self.permission is True

    def attach(self, cancel):
        if not callable(cancel):
            self.stop()
            return
        if not self.active:
            try:
                cancel()
            except Exception:
                pass
            return
        self._cancel = cancel

    def stop(self):
        self.active = False
        cancel, self._cancel = self._cancel, None
        if cancel is not None:
            try:
                cancel()
            except Exception:
                pass

    def revoke(self):
        self.permission = False
        self.stop()

    def saved(self, permission):
        if permission is not None and type(permission) is not bool:
            raise ValueError("Invalid update permission")
        if permission is False:
            self.revoke()
        else:
            self.permission = permission

    def settings_saved(self, permission):
        """Apply Settings changes without starting a new background check."""
        if permission is True and self.permission is not True:
            self.stop()
        self.saved(permission)

    def failed(self, permission):
        self.permission = False if permission is False else None
        self.stop()

    def save(self, permission, persist):
        if type(permission) is not bool:
            return False
        if permission is False:
            self.revoke()
        try:
            succeeded = persist(permission) is True
        except (OSError, ValueError, TypeError, RuntimeError):
            succeeded = False
        if succeeded:
            self.saved(permission)
        else:
            self.failed(permission)
        return succeeded


def update_permission_from_document(document, schema):
    """Accept only an explicit Boolean permission from the current preference schema."""
    if type(document) is not dict or document.get("schema") != schema:
        return None
    value = document.get("update_check_permission")
    return value if type(value) is bool else None


def _unique_preference_keys(pairs):
    document = {}
    seen = set()
    for key, value in pairs:
        normalized = unicodedata.normalize("NFC", key)
        if normalized in seen:
            raise ValueError("Duplicate preference key.")
        seen.add(normalized)
        document[key] = value
    return document


def _reject_preference_constant(_value):
    raise ValueError("Invalid JSON number in app preferences.")


def _finite_preference_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number in app preferences.")
    return number


def load_update_permission(path, schema):
    """Read the bounded preference file after the startup notice has been accepted."""
    if path is None:
        return None
    try:
        with Path(path).open("rb") as stream:
            payload = stream.read(16 * 1024 + 1)
        if len(payload) > 16 * 1024:
            return None
        document = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_unique_preference_keys,
            parse_constant=_reject_preference_constant,
            parse_float=_finite_preference_float,
        )
        return update_permission_from_document(document, schema)
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        return None


def update_platform(platform):
    """Map Python platform names to the update service contract."""
    return {"win32": "windows", "linux": "linux"}.get(platform)


def open_update_settings(parent, *, platform, language):
    """Open the manual update dialog only in response to a user action."""
    identity = update_identity(privacy_notice.PRODUCT_VERSION_LABEL)
    if identity is None:
        return None
    from shadowplayer_worker.app.update_ui import open_update_dialog
    platform = update_platform(platform)
    if platform is None:
        return None
    return open_update_dialog(
        parent, current_version=identity[0], platform=platform,
        channel=identity[1], language=language,
    )


def start_update_check(
    parent, *, platform, permission, on_permission, permission_current,
    language, can_present=None,
):
    """Delegate the startup flow to the update UI; retain its cancellation callback."""
    identity = update_identity(privacy_notice.PRODUCT_VERSION_LABEL)
    if identity is None:
        return lambda: None
    from shadowplayer_worker.app.update_ui import check_on_startup
    platform = update_platform(platform)
    if platform is None:
        return lambda: None
    presentation = {} if can_present is None else {"can_present": can_present}
    return check_on_startup(
        parent, current_version=identity[0], platform=platform, channel=identity[1],
        permission=permission, on_permission=on_permission, language=language,
        permission_current=permission_current, **presentation,
    )


# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_SC01
# Signature: OpenAI-Codex_SC01b

# Signature: OpenAI-Codex_SC01d

# Signature: OpenAI-Codex_SC01f
