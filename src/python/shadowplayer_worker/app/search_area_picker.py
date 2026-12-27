"""Inline selection on a masked, retained frame. OpenAI-Codex_SourceCode02."""

from contextlib import closing
from threading import current_thread, main_thread
from tkinter import BaseWidget, Canvas, TclError, ttk

from PIL import Image, ImageDraw, ImageTk

from shadowplayer_worker.app.desktop_theme import COLORS
from shadowplayer_worker.app.monitor_ui import bind_reveal
from shadowplayer_worker.app.visual_frame_search_ui import fit_image_rect, project_half_open_rect


_PREVIEW_WIDTH = 288
_PREVIEW_HEIGHT = 160
_MIN_AREA_EDGE = 16
_CURRENT_POLL_MS = 100
_INVALID_AREA = "Choose an area at least 16 pixels wide and high, outside the masks."
_CONTROL_GAP = 4
_MAX_VIEWPORT_ANCESTORS = 12


def _valid_rect(bounds, size, minimum=1):
    if type(bounds) not in (tuple, list) or len(bounds) != 4 or any(type(edge) is not int for edge in bounds):
        return False
    left, top, right, bottom = bounds
    width, height = size
    return 0 <= left <= right - minimum and right <= width and 0 <= top <= bottom - minimum and bottom <= height


def _searchable(bounds, size, masks):
    if not _valid_rect(bounds, size, _MIN_AREA_EDGE):
        return False
    left, top, right, bottom = bounds
    return not any(
        left < mask_right and mask_left < right and top < mask_bottom and mask_top < bottom
        for mask_left, mask_top, mask_right, mask_bottom in masks
    )


def _preview_size(size, width):
    available = min(size[0], _PREVIEW_WIDTH, max(1, width))
    height = min(size[1], _PREVIEW_HEIGHT)
    left, top, right, bottom = fit_image_rect(size, (0, 0, available, height))
    return right - left, bottom - top


def _masked_thumbnail(image, size, display_size, masks):
    """Resize the approved input, then cover every outward-projected mask pixel."""
    thumbnail = image.resize(display_size, Image.Resampling.BOX)
    try:
        draw = ImageDraw.Draw(thumbnail)
        for mask in masks:
            left, top, right, bottom = project_half_open_rect(mask, size, (0, 0, *display_size))
            draw.rectangle((left, top, right - 1, bottom - 1), fill="black")
    except BaseException:
        thumbnail.close()
        raise
    return thumbnail


def _drag_bounds(start, end, display_size, frame_size):
    """Convert selected preview pixels to a reverse-safe half-open frame rectangle."""
    width, height = display_size
    x, y = end
    end_x = min(max(x, 0), width - 1)
    end_y = min(max(y, 0), height - 1)
    if start == (end_x, end_y):
        return None
    left, right = sorted((start[0], end_x))
    top, bottom = sorted((start[1], end_y))
    return project_half_open_rect((left, top, right + 1, bottom + 1), display_size, (0, 0, *frame_size))


def _coordinate_text(value):
    return value == "" or (len(value) <= 4 and value.isascii() and value.isdecimal())


def _find_scroll_canvas(widget):
    """Find the nearest Tk scroll canvas. OpenAI-Codex_SourceCode03."""
    visited = {id(widget)}
    for _ in range(_MAX_VIEWPORT_ANCESTORS):
        # Inspect the actual type so a mock's advertised __class__ cannot qualify.
        if not issubclass(type(widget), BaseWidget):
            return None
        widget = widget.master
        identity = id(widget)
        if identity in visited:
            return None
        if issubclass(type(widget), Canvas):
            return widget
        visited.add(identity)
    return None


class SearchAreaPicker:
    """Use on the Tk thread with a separate, owner-managed frame in the search panel.

    The owner supplies a masked image and retains its own authorization checks.
    Each open session can call on_search once, or on_cancel once if cancelled or stale.
    """

    def __init__(self, parent, *, translate, is_current, on_search, on_cancel):
        self._parent = parent
        self._translate = translate
        self._is_current = is_current
        self._on_search = on_search
        self._on_cancel = on_cancel
        self._view = None

    def _current(self):
        try:
            return current_thread() is main_thread() and self._is_current() is True
        except Exception:
            return False

    def open(self, masked_frame, masks):
        """Start a fresh session. The caller may close masked_frame on return."""
        if current_thread() is not main_thread():
            return False
        self.close()
        if not self._current():
            return False

        try:
            if not isinstance(masked_frame, Image.Image) or masked_frame.mode not in ("RGB", "RGBA"):
                return False
            size = masked_frame.size
            if min(size) < _MIN_AREA_EDGE or type(masks) not in (tuple, list) or len(masks) > 64:
                return False
            if not all(_valid_rect(mask, size) for mask in masks):
                return False
            frozen_masks = tuple(tuple(mask) for mask in masks)
            bounded_size = _preview_size(size, _PREVIEW_WIDTH)
            thumbnail = _masked_thumbnail(masked_frame, size, bounded_size, frozen_masks)
            view = _PickerView(self, size, frozen_masks, thumbnail)
            self._view = view
            view.show()
            if self._current() and self._view is view:
                return True
        except Exception:
            # A rejected image or failed widget setup must leave no active session.
            self.close()
            return False
        self.close()
        return False

    def close(self):
        """Release this session without invoking either callback."""
        if current_thread() is not main_thread():
            return
        view, self._view = self._view, None
        if view is not None:
            view.close()

    def _finish(self, view, bounds=None):
        if self._view is not view:
            return
        self.close()
        if bounds is None:
            self._on_cancel()
        else:
            self._on_search(bounds)


class _PickerView:
    def __init__(self, picker, size, masks, thumbnail):
        self.picker = picker
        self.size = size
        self.masks = masks
        self.thumbnail = thumbnail
        self.panel = None
        self.photo = None
        self.timer = None
        self.anchor = None
        self.display_size = None
        self.wrap_width = None
        self.actions_inline = None
        self.coordinate_columns = None

    def show(self):
        parent = self.picker._parent
        translate = self.picker._translate
        self.panel = panel = ttk.Frame(parent, style="Panel.TFrame")
        parent.columnconfigure(0, weight=1)  # This container is dedicated to the picker.
        panel.bind("<Destroy>", self._destroyed)
        panel.columnconfigure(0, weight=1)

        self.help_label = ttk.Label(
            panel, style="Muted.TLabel", justify="left", wraplength=_PREVIEW_WIDTH,
            text=translate("Drag over the preview to look here once. Your teaching area stays the same."),
        )
        self.help_label.grid(row=0, column=0, sticky="w")

        self.canvas = Canvas(
            panel, width=1, height=1, background=COLORS["field"], highlightthickness=0,
            borderwidth=0, takefocus=False,
        )
        self.canvas.grid(row=1, column=0, sticky="ew")
        self.image_item = self.canvas.create_image(0, 0, anchor="nw")
        self.outline = self.canvas.create_rectangle(0, 0, 0, 0, outline=COLORS["accent"], width=2, state="hidden")
        self.canvas.bind("<Configure>", self._resize)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._release_drag)

        self.coordinates_button = ttk.Button(panel, text=translate("Coordinates"), command=self._toggle_coordinates)
        self.coordinates_button.grid(row=2, column=0, sticky="w")
        self.details = details = ttk.Frame(panel, style="Panel.TFrame")
        validation = (details.register(_coordinate_text), "%P")
        labels, entries = [], []
        for name in ("Left", "Top", "Right", "Bottom"):
            labels.append(ttk.Label(details, style="Muted.TLabel", text=translate(name)))
            entry = ttk.Entry(details, width=5, validate="key", validatecommand=validation)
            entry.bind("<KeyRelease>", self._show_coordinates)
            entry.bind("<FocusOut>", self._show_coordinates)
            entries.append(entry)
        self.coordinate_labels = tuple(labels)
        self.entries = tuple(entries)
        self.edges_label = ttk.Label(
            details, style="Muted.TLabel", justify="left", wraplength=_PREVIEW_WIDTH,
            text=translate("Right and bottom edges are excluded. Frame size: {0} × {1}.").format(*self.size),
        )
        self.details.grid(row=3, column=0, sticky="ew")
        self.details.grid_remove()

        actions = ttk.Frame(panel, style="Panel.TFrame")
        actions.grid(row=4, column=0, sticky="ew")
        self.action_buttons = (
            ttk.Button(actions, text=translate("Search here"), style="Accent.TButton", command=self._submit),
            ttk.Button(actions, text=translate("Cancel"), command=lambda: self.picker._finish(self)),
        )
        self.warning = ttk.Label(
            panel, style="Warning.TLabel", justify="left", wraplength=_PREVIEW_WIDTH,
            text=translate(_INVALID_AREA),
        )
        self.warning.grid(row=5, column=0, sticky="w")
        self.warning.grid_remove()

        viewport = _find_scroll_canvas(parent)
        if viewport is not None:
            for control in (self.coordinates_button, *self.entries, *self.action_buttons):
                bind_reveal(control, viewport)

        # The owner may not have mapped its empty frame yet. Configure will refine the width.
        width = parent.winfo_width()
        if width <= 1:
            width = parent.master.winfo_width()
        self._render(width)
        self.timer = panel.after(_CURRENT_POLL_MS, self._poll)
        panel.grid(row=0, column=0, sticky="ew")

    def _check_current(self):
        if self.picker._view is not self:
            return False
        if self.picker._current():
            return self.picker._view is self
        self.picker._finish(self)
        return False

    def _poll(self):
        self.timer = None
        if self._check_current():
            self.timer = self.panel.after(_CURRENT_POLL_MS, self._poll)

    def _resize(self, event):
        if not self._check_current():
            return
        try:
            self._render(event.width)
            self._show_outline(self._entry_bounds())
        except (TclError, OSError, ValueError):
            self.picker._finish(self)

    # OpenAI-Codex_SourceCode05: fit existing widgets without changing their tab order.
    def _reflow_controls(self, width):
        inline_actions = sum(button.winfo_reqwidth() for button in self.action_buttons) + _CONTROL_GAP <= width
        if inline_actions != self.actions_inline:
            self.actions_inline = inline_actions
            self.action_buttons[0].master.columnconfigure(0, weight=0 if inline_actions else 1)
            for index, button in enumerate(self.action_buttons):
                row, column = (0, index) if inline_actions else (index, 0)
                gap = _CONTROL_GAP if inline_actions and index == 0 else 0
                button.grid(row=row, column=column, sticky="w", padx=(0, gap))

        pairs = tuple(zip(self.coordinate_labels, self.entries, strict=True))
        widths = tuple((label.winfo_reqwidth(), entry.winfo_reqwidth()) for label, entry in pairs)

        def pair_width(column):
            return max(label for label, _entry in column) + max(entry for _label, entry in column) + _CONTROL_GAP

        if pair_width(widths[::2]) + pair_width(widths[1::2]) + _CONTROL_GAP <= width:
            columns = 4
        elif pair_width(widths) <= width:
            columns = 2
        else:
            columns = 1
        if columns == self.coordinate_columns:
            return
        self.coordinate_columns = columns
        self.details.columnconfigure(0, weight=int(columns == 1))
        for index, (label, entry) in enumerate(pairs):
            if columns == 1:
                label.grid(row=index * 2, column=0, sticky="w", padx=0)
                entry.grid(row=index * 2 + 1, column=0, sticky="w", padx=0)
            else:
                row, pair_column = divmod(index, columns // 2)
                label.grid(row=row, column=pair_column * 2, sticky="w", padx=(0, _CONTROL_GAP))
                gap = _CONTROL_GAP if columns == 4 and pair_column == 0 else 0
                entry.grid(row=row, column=pair_column * 2 + 1, sticky="w", padx=(0, gap))
        self.edges_label.grid(row=8 // columns, column=0, columnspan=columns, sticky="w")

    def _render(self, width):
        self._reflow_controls(width)
        width = max(1, min(width, _PREVIEW_WIDTH))
        if width != self.wrap_width:
            for label in (self.help_label, self.edges_label, self.warning):
                label.configure(wraplength=width)
            self.wrap_width = width
        size = _preview_size(self.size, width)
        if size == self.display_size:
            return
        with closing(_masked_thumbnail(self.thumbnail, self.size, size, self.masks)) as image:
            photo = ImageTk.PhotoImage(image, master=self.canvas)
        self.canvas.itemconfigure(self.image_item, image=photo)
        self.photo = photo
        self.canvas.configure(height=size[1])
        self.display_size = size
        self.anchor = None

    def _entry_bounds(self):
        values = tuple(entry.get() for entry in self.entries)
        if all(value and _coordinate_text(value) for value in values):
            return tuple(int(value) for value in values)
        return None

    def _show_outline(self, bounds):
        if not _valid_rect(bounds, self.size):
            self.canvas.itemconfigure(self.outline, state="hidden")
            return
        left, top, right, bottom = project_half_open_rect(bounds, self.size, (0, 0, *self.display_size))
        self.canvas.coords(self.outline, left, top, right - 1, bottom - 1)
        self.canvas.itemconfigure(self.outline, state="normal")

    def _toggle_coordinates(self):
        if not self._check_current():
            return
        if self.details.winfo_manager():
            if self.details.focus_displayof() in self.entries:
                self.coordinates_button.focus_set()
            self.details.grid_remove()
        else:
            self.details.grid()

    def _show_coordinates(self, _event):
        if self._check_current():
            self.warning.grid_remove()
            self._show_outline(self._entry_bounds())

    def _press(self, event):
        if not self._check_current():
            return
        width, height = self.display_size
        self.anchor = (event.x, event.y) if 0 <= event.x < width and 0 <= event.y < height else None
        for entry in self.entries:
            entry.delete(0, "end")
        self.warning.grid_remove()
        self._show_outline(None)

    def _move(self, event):
        if self.anchor is not None and self._check_current():
            self._show_outline(_drag_bounds(self.anchor, (event.x, event.y), self.display_size, self.size))

    def _release_drag(self, event):
        if self.anchor is None or not self._check_current():
            return
        bounds = _drag_bounds(self.anchor, (event.x, event.y), self.display_size, self.size)
        self.anchor = None
        if bounds is not None:
            for entry, edge in zip(self.entries, bounds, strict=True):
                entry.insert(0, str(edge))
        self._show_outline(bounds)

    def _submit(self):
        if not self._check_current():
            return
        bounds = self._entry_bounds()
        if not _searchable(bounds, self.size, self.masks):
            self.warning.grid()
            return
        self.picker._finish(self, bounds)

    def _destroyed(self, event):
        if event.widget is self.panel:
            if self.picker._view is self:
                self.picker._view = None
            self._release()

    def _release(self):
        panel, self.panel = self.panel, None
        timer, self.timer = self.timer, None
        if timer is not None:
            try:
                panel.after_cancel(timer)
            except TclError:
                pass  # Tk can already have removed its timer during destruction.
        self.photo = None
        self.anchor = None
        self.thumbnail.close()
        return panel

    def close(self):
        panel = self._release()
        if panel is not None:
            try:
                panel.destroy()
            except TclError:
                pass  # The owner can destroy the containing widget first.
