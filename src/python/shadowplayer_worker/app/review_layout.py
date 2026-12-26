"""Shared layout for read-only comparison and Teach review dialogs."""

from __future__ import annotations

import sys

from . import window_placement
from .desktop_shell import wrap_display_text


def configure_review_dialog(root, dialog, preferred_size, *, linux_api=None, owner=None):
    """Fit an owned dialog to the verified work area, or to the Tk screen."""
    area = None
    frame_width = frame_height = 0
    placement_owner = owner if owner is not None and sys.platform == "win32" else root
    try:
        if sys.platform == "win32":
            verified = window_placement._windows_settings_work_area(placement_owner)
            if verified is not None:
                area, (frame_width, frame_height) = verified
        elif sys.platform == "linux" and linux_api is not None:
            from .linux_work_area import settings_work_area

            area = settings_work_area(root, linux_api)
    except Exception:
        # Platform placement is optional, as it is for Settings.
        area = None

    if area is None:
        area = (0, 0, dialog.winfo_screenwidth(), dialog.winfo_screenheight())
        windows_area = None
    else:
        windows_area = area if sys.platform == "win32" else None
    left, top, right, bottom = area
    client_area = (left, top, right - frame_width, bottom - frame_height)
    ceiling = window_placement.center_in_work_area(
        client_area, (right - left, bottom - top), minimum_size=(1, 1),
    )
    fitted = window_placement.center_in_work_area(client_area, preferred_size, minimum_size=(1, 1))
    if ceiling is None or fitted is None:
        return
    size = f"{fitted.width}x{fitted.height}"
    geometry = window_placement.tk_geometry(
        fitted, root=placement_owner, verified_windows_area=windows_area,
    )
    dialog.maxsize(ceiling.width, ceiling.height)
    dialog.minsize(min(400, fitted.width), min(360, fitted.height))
    try:
        dialog.geometry(geometry or size)
    except Exception:
        # A Tk build may reject explicit offsets. The fitted size still applies.
        dialog.geometry(size)


def comparison_display_columns(columns, strategy_index):
    """Prioritize the selected strategy without removing or changing stored columns."""
    if strategy_index not in (0, 1, 2):
        raise ValueError("Unknown comparison strategy")
    prefix = ("play", "temporal", "rule")[strategy_index]
    first = ("row", "demonstrated", f"{prefix}_prediction", f"{prefix}_match")
    return first + tuple(column for column in columns if column not in first)


def comparison_primary_widths(viewport_width):
    """Reserve the first viewport for the primary four columns when it can fit them."""
    budget = max(180, min(680, viewport_width - 8))
    row = max(45, min(72, budget // 8))
    result = max(45, (budget - row) // 4)
    demonstrated = (budget - row - result) // 2
    return row, demonstrated, budget - row - result - demonstrated, result


def review_action_grid(groups, available, *, gap=6):
    """Place each control group in equal columns only if its longest caption fits."""
    positions = []
    row = 0
    column_count = max(map(len, groups))
    for group in groups:
        columns = len(group) if len(group) * (max(group) + gap) <= available else 1
        for index in range(len(group)):
            positions.append((row + index // columns, index % columns, column_count // columns))
        row += (len(group) + columns - 1) // columns
    return tuple(positions)


def bind_review_actions(ttk, row, groups, *, translate=str):
    """Keep actions reachable using actual Tk captions and the current font."""
    style = ttk.Style(row)
    column_count = max(map(len, groups))
    for column in range(column_count):
        row.columnconfigure(column, weight=1, uniform="review_actions")
    entries = tuple(
        (control, str(control.cget("text")) if control.winfo_class() != "TCombobox" else None)
        for group in groups for control in group
    )
    previous = None

    def reflow(event):
        nonlocal previous
        if event.widget is not row or event.width <= 1:
            return
        measurements = []
        for control, source in entries:
            requested = control.winfo_reqwidth()
            if source is None:
                measurements.append((requested, None, None, 0))
                continue
            font = style.lookup(control.cget("style") or control.winfo_class(), "font") or "TkDefaultFont"

            def measure(value, widget=control, spec=font):
                return int(widget.tk.call("font", "measure", spec, value))

            caption = translate(source)
            visible = str(control.cget("text"))
            padding = max(12, requested - max(map(measure, visible.split("\n"))))
            natural = max(map(measure, caption.split("\n"))) + padding
            measurements.append((natural, caption, measure, padding))

        widths = iter(item[0] for item in measurements)
        grouped_widths = tuple(tuple(next(widths) for _ in group) for group in groups)
        positions = review_action_grid(grouped_widths, event.width)
        for (control, _), (_, caption, measure, padding), (grid_row, column, span) in zip(
                entries, measurements, positions):
            if measure is not None:
                width = max(1, event.width * span // column_count - padding - 6)
                wrapped = wrap_display_text(caption, width, measure)
                if control.cget("text") != wrapped:
                    control.configure(text=wrapped)
            if positions != previous:
                control.grid(row=grid_row, column=column, columnspan=span, sticky="ew", padx=3, pady=2)
        previous = positions

    # The initial grid is safe even before the first geometry event.
    for index, (control, _) in enumerate(entries):
        control.grid(row=index, column=0, columnspan=column_count, sticky="ew", padx=3, pady=2)
    row.bind("<Configure>", reflow, add="+")


def bind_review_wrap(container, labels, *, inset=0):
    """Keep label copy within the actual viewport, including after a resize."""
    def reflow(event):
        if event.widget is container and event.width > inset:
            wrap = event.width - inset
            for label in labels:
                if str(label.cget("wraplength")) != str(wrap):
                    label.configure(wraplength=wrap)

    container.bind("<Configure>", reflow, add="+")


def bind_review_text_tab(text):
    """Let Tab leave a read-only Text widget in either direction."""
    def traverse(step):
        target = text.tk_focusNext() if step > 0 else text.tk_focusPrev()
        if target is not None:
            target.focus_set()
        return "break"

    text.bind("<Tab>", lambda _event: traverse(1))
    text.bind("<Shift-Tab>", lambda _event: traverse(-1))
    text.bind("<ISO_Left_Tab>", lambda _event: traverse(-1))


# Signature: OpenAI-Codex_SourceCode01
