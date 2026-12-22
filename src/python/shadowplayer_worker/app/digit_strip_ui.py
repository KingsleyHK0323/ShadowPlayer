"""Explicit local teaching and reading controls for a fixed digit strip.

This panel borrows the currently authorized paused image only while a command
is running. It does not capture, persist, export, transmit, or control input.
OpenAI-Codex_Source_Code_03
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import secrets
import tkinter as tk
import weakref

from tkinter import ttk

from shadowplayer_worker.app import display_language
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, WindowGeometry
from shadowplayer_worker.perception.digit_strip import (
    DigitStripError, DigitStripReader, unresolved_cell_positions,
)


_DIRECTION_VALUES = ("left_to_right", "right_to_left")
_DIRECTION_LABELS = ("Left to right", "Right to left")
_COUNT_LABELS = tuple(str(value) for value in range(1, 9))
_MAX_IMAGE_EDGE = 4096
_MAX_IMAGE_PIXELS = 16_777_216
_MIN_CELL_EDGE = 8
_MAX_CELL_EDGE = 128
_MAX_REGION_PIXELS = 131_072
_MAX_COORDINATE_DIGITS = 4
_COORDINATES_CHANGED = (
    "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples."
)


@dataclass(frozen=True, slots=True)
class DigitFrame:
    """A borrowed frame supplied only for the duration of a UI operation."""

    scope_key: tuple
    frame_id: int
    captured_at_ms: int
    image: object
    masks: tuple[tuple[int, int, int, int], ...]


@dataclass(frozen=True, slots=True)
class _FrameStamp:
    scope_fingerprint: bytes
    frame_id: int
    captured_at_ms: int
    image_ref: object
    image_size: tuple[int, int]
    image_mode: str


@dataclass(frozen=True, slots=True)
class _ReadingMark:
    value: str
    frame_id: int
    captured_at_ms: int
    scope_fingerprint: bytes


def _pack_scope_value(value) -> bytes:
    """Encode only supported primitive scope values for a keyed digest."""
    if type(value) is MonitorGeometry:
        return b"m" + _pack_scope_value((
            value.handle, value.bounds, value.primary,
        ))
    if type(value) is WindowGeometry:
        return b"w" + _pack_scope_value((
            value.client_size, value.client_origin, value.client_end,
            value.dpi, value.monitor_handle, value.monitor_bounds, value.topology,
        ))
    if value is None:
        return b"n"
    if type(value) is bool:
        return b"b1" if value else b"b0"
    if type(value) is int:
        raw = str(value).encode("ascii")
        return b"i" + len(raw).to_bytes(4, "big") + raw
    if type(value) is str:
        raw = value.encode("utf-8", "strict")
        return b"s" + len(raw).to_bytes(4, "big") + raw
    if type(value) is bytes:
        return b"y" + len(value).to_bytes(4, "big") + value
    if type(value) is tuple:
        parts = tuple(_pack_scope_value(item) for item in value)
        return b"t" + len(parts).to_bytes(4, "big") + b"".join(
            len(part).to_bytes(4, "big") + part for part in parts
        )
    raise ValueError("unsupported scope value")


def _valid_rect(rectangle) -> bool:
    return (
        type(rectangle) is tuple
        and len(rectangle) == 4
        and all(type(value) is int for value in rectangle)
        and rectangle[0] < rectangle[2]
        and rectangle[1] < rectangle[3]
    )


def _rectangles_intersect(left, right) -> bool:
    return (
        left[0] < right[2]
        and right[0] < left[2]
        and left[1] < right[3]
        and right[1] < left[3]
    )


def _reading_mark(reading, scope_fingerprint, frame_id, captured_at_ms, count):
    status = getattr(reading, "status", None)
    value = getattr(reading, "value", None)
    cells = getattr(reading, "cells", None)
    if (status != "known" or type(value) is not str or len(value) != count
            or not value.isascii() or not value.isdigit()
            or type(cells) is not tuple or len(cells) != len(value)
            or any(type(cell) is not str or len(cell) != 1
                   or not cell.isascii() or not cell.isdigit() for cell in cells)
            or "".join(cells) != value):
        return None
    return _ReadingMark(value, frame_id, captured_at_ms, scope_fingerprint)


class DigitStripPanel:
    """A collapsed, explicit digit-strip teaching panel for a parent frame."""

    def __init__(self, parent, *, context_provider, begin_selection, cancel_selection=None):
        if (not callable(context_provider) or not callable(begin_selection)
                or (cancel_selection is not None and not callable(cancel_selection))):
            raise TypeError("digit-strip callbacks must be callable")
        self._context_provider = context_provider
        self._begin_selection = begin_selection
        self._cancel_selection = cancel_selection
        self._scope_salt = secrets.token_bytes(32)
        self._scope_fingerprint = None
        self._generation = 0
        self._busy = False
        self._expanded = False
        self._region = None
        self._settings = None
        self._sample_frame_id = None
        self._sample_frame_ids = ()
        self._last_activity_frame_id = None
        self._baseline_reading = None
        self._latest_reading = None
        self._comparison = None
        self._selection_stamp = None
        self._coordinate_syncing = False
        self._coordinate_revision = 0
        self._reader = DigitStripReader()
        self._toggle_text = tk.StringVar(master=parent, value="Read digit strip locally")
        self._explanation_text = tk.StringVar(
            master=parent,
            value=("Choose a fixed, equal-width digit strip in the current paused, masked frame. "
                   "Bounds include x0/y0 and exclude x1/y1. "
                   "This is not general OCR. No image is saved or sent."),
        )
        self._region_text = tk.StringVar(master=parent, value="Region: not selected")
        self._result_text_var = tk.StringVar(master=parent, value="")
        self._confirmed_counts_text = tk.StringVar(master=parent, value="")
        self._unknown_positions_text = tk.StringVar(master=parent, value="")
        self._conflicting_positions_text = tk.StringVar(master=parent, value="")
        self._status_text_var = tk.StringVar(
            master=parent,
            value="Select a region in the paused preview before teaching or reading.",
        )

        self.frame = ttk.Frame(parent)
        self.frame.pack(fill="x")
        self.toggle_button = ttk.Button(
            self.frame, textvariable=self._toggle_text, command=self.toggle,
        )
        self.toggle_button.pack(fill="x", anchor="w")
        self.body = ttk.Frame(self.frame)
        self.body.pack_forget()

        self.explanation_label = ttk.Label(
            self.body,
            textvariable=self._explanation_text,
            wraplength=580, justify="left",
        )
        self.explanation_label.pack(anchor="w", fill="x", pady=(2, 4))

        self.selection_row = ttk.Frame(self.body)
        self.selection_row.pack(fill="x", anchor="w")
        self.select_button = ttk.Button(
            self.selection_row, text="Select digit region…", command=self.select_region,
        )
        self.select_button.pack(side="left", padx=(0, 5))
        self.region_label = ttk.Label(
            self.selection_row, textvariable=self._region_text,
        )
        self.region_label.pack(side="left", anchor="w")

        self.coordinate_row = ttk.Frame(self.body)
        self.coordinate_row.pack(fill="x", anchor="w", pady=(3, 2))
        self.coordinate_entries = []
        self._coordinate_vars = []
        for label_text in ("x0", "y0", "x1", "y1"):
            ttk.Label(self.coordinate_row, text=label_text).pack(side="left", padx=(2, 1))
            coordinate_var = tk.StringVar(master=parent, value="")
            entry = ttk.Entry(
                self.coordinate_row, width=7, textvariable=coordinate_var,
            )
            entry.pack(side="left", padx=(0, 4))
            self.coordinate_entries.append(entry)
            self._coordinate_vars.append(coordinate_var)
            coordinate_var.trace_add("write", self._coordinate_fields_changed)
        self.apply_region_button = ttk.Button(
            self.coordinate_row, text="Apply region", command=self.apply_region,
        )
        self.apply_region_button.pack(side="left", padx=2)

        self.settings_row = ttk.Frame(self.body)
        self.settings_row.pack(fill="x", anchor="w", pady=(3, 2))
        ttk.Label(self.settings_row, text="Cells").pack(side="left", padx=(2, 3))
        self.count_choice = ttk.Combobox(
            self.settings_row, values=_COUNT_LABELS, state="readonly", width=4,
        )
        self.count_choice.pack(side="left", padx=(0, 9))
        self.count_choice.set("")
        self.count_choice.bind("<<ComboboxSelected>>", self._settings_changed, add="+")
        ttk.Label(self.settings_row, text="Direction").pack(side="left", padx=(0, 3))
        self.direction_choice = ttk.Combobox(
            self.settings_row, values=_DIRECTION_LABELS, state="readonly", width=18,
        )
        self.direction_choice.pack(side="left", padx=(0, 4))
        self.direction_choice.set("")
        self.direction_choice.bind("<<ComboboxSelected>>", self._settings_changed, add="+")
        self.direction_choice._shadowplayer_refresh_choice_labels = (
            self._refresh_direction_labels
        )
        self._refresh_direction_labels(display_language.current())

        self.input_row = ttk.Frame(self.body)
        self.input_row.pack(fill="x", anchor="w", pady=(3, 2))
        ttk.Label(self.input_row, text="Digits (ASCII)").pack(side="left", padx=(2, 3))
        self.digits_entry = ttk.Entry(self.input_row, width=12)
        self.digits_entry.pack(side="left", padx=(0, 5))
        self.sample_button = ttk.Button(
            self.input_row, text="Confirm sample", command=self.confirm_sample,
        )
        self.sample_button.pack(side="left", padx=2)
        self.action_row = ttk.Frame(self.body)
        self.action_row.pack(fill="x", anchor="w", pady=(2, 2))
        self.read_button = ttk.Button(
            self.action_row, text="Read digits", command=self.read_digits,
        )
        self.read_button.pack(side="left", padx=2)
        self.compare_button = ttk.Button(
            self.action_row, text="Compare values", command=self.compare_values,
        )
        self.compare_button.pack(side="left", padx=2)
        self.clear_button = ttk.Button(
            self.action_row, text="Clear", command=self.clear,
        )
        self.clear_button.pack(side="left", padx=2)

        self.summary_row = ttk.Frame(self.body)
        self.summary_row.pack(fill="x", anchor="w", pady=(2, 1))
        self.undo_button = ttk.Button(
            self.summary_row, text="Undo last sample", command=self.undo_last_sample,
        )
        self.undo_button.pack(side="left", padx=(2, 7))
        self.confirmed_counts_label = ttk.Label(
            self.summary_row, text="Confirmed frames per digit",
        )
        self.confirmed_counts_label.pack(side="left", anchor="w")
        self.confirmed_counts_value = ttk.Label(
            self.body, textvariable=self._confirmed_counts_text,
            wraplength=580, justify="left",
        )
        self.confirmed_counts_value.pack(anchor="w", fill="x", padx=(2, 0))
        self.counts_note_label = ttk.Label(
            self.body,
            text=("Counts do not guarantee a match. Each digit needs matching samples "
                  "from two different frames."),
            wraplength=580, justify="left",
        )
        self.counts_note_label.pack(anchor="w", fill="x", padx=(2, 0), pady=(0, 2))

        self.unknown_positions_row = ttk.Frame(self.body)
        self.unknown_positions_label = ttk.Label(
            self.unknown_positions_row, text="Unknown cells from left",
        )
        self.unknown_positions_label.pack(side="left", padx=(2, 4))
        self.unknown_positions_value = ttk.Label(
            self.unknown_positions_row, textvariable=self._unknown_positions_text,
        )
        self.unknown_positions_value.pack(side="left", anchor="w")
        self.unknown_positions_row.pack_forget()
        self._unknown_positions_visible = False

        self.conflicting_positions_row = ttk.Frame(self.body)
        self.conflicting_positions_label = ttk.Label(
            self.conflicting_positions_row, text="Conflicting cells from left",
        )
        self.conflicting_positions_label.pack(side="left", padx=(2, 4))
        self.conflicting_positions_value = ttk.Label(
            self.conflicting_positions_row, textvariable=self._conflicting_positions_text,
        )
        self.conflicting_positions_value.pack(side="left", anchor="w")
        self.conflicting_positions_row.pack_forget()
        self._conflicting_positions_visible = False

        self.result_label = ttk.Label(
            self.body, textvariable=self._result_text_var,
            wraplength=580, justify="left",
        )
        self.result_label.pack(anchor="w", fill="x", pady=(3, 1))
        self.status_label = ttk.Label(
            self.body,
            textvariable=self._status_text_var,
            wraplength=580, justify="left",
        )
        self.status_label.pack(anchor="w", fill="x", pady=(2, 4))
        self._refresh_confirmation_summary()
        self._update_controls()

    def toggle(self):
        if self._expanded:
            self.invalidate()
            self._expanded = False
            self.body.pack_forget()
            self._toggle_text.set("Read digit strip locally")
        else:
            self._expanded = True
            self.body.pack(fill="x", anchor="w")
            self._toggle_text.set("Hide digit strip")
            self._set_status("Select a region in the paused preview before teaching or reading.")

    def select_region(self):
        if self._busy or not self._expanded:
            return False
        context, stamp = self._current_context()
        if context is None:
            self.invalidate()
            self._set_status("The current paused frame is unavailable.")
            return False
        self._selection_stamp = stamp
        try:
            started = self._begin_selection() is True
        except Exception:
            started = False
        if not started and self._selection_stamp is stamp:
            self._selection_stamp = None
            self._set_status("Region selection was cancelled.")
        return started

    def use_region(self, region) -> bool:
        if self._busy or not self._expanded:
            return False
        context, stamp = self._current_context()
        if context is None:
            self.invalidate()
            self._set_status("The current paused frame is unavailable.")
            return False
        selection_stamp = self._selection_stamp
        self._selection_stamp = None
        if selection_stamp is None:
            self._set_status("Start region selection before applying a selected region.")
            return False
        if not self._same_stamp(selection_stamp, context, stamp):
            self.invalidate()
            self._set_status("The frame changed during region selection. Select the region again.")
            return False
        settings = self._selected_settings()
        count = settings[0] if settings is not None else None
        if not self._region_fits(region, context, count):
            self.invalidate()
            self._set_status("Use a valid pixel region with 8–128 px cells and an 8–128 px height.")
            return False
        if any(_rectangles_intersect(region, mask) for mask in context.masks):
            self.invalidate()
            self._set_status("The selected region overlaps a masked area.")
            return False
        self._set_region(region, stamp.scope_fingerprint)
        ticket = self._generation
        if not self._context_is_same(context, stamp, ticket):
            return False
        return True

    def apply_region(self):
        values = self._coordinate_values()
        if (len(values) != 4
                or any(
                    type(value) is not str or not value or not value.isascii()
                    or not value.isdigit() or len(value) > _MAX_COORDINATE_DIGITS
                    for value in values
                )):
            self._set_status("Enter four non-negative ASCII pixel coordinates.")
            return False
        coordinate_revision = self._coordinate_revision
        region = tuple(int(value) for value in values)
        context, stamp = self._current_context()
        if coordinate_revision != self._coordinate_revision:
            self._require_applied_coordinates()
            return False
        if context is None:
            self.invalidate()
            self._set_status("The current paused frame is unavailable.")
            return False
        settings = self._selected_settings()
        count = settings[0] if settings is not None else None
        if not self._region_fits(region, context, count):
            self.invalidate()
            self._set_status("Use a valid pixel region with 8–128 px cells and an 8–128 px height.")
            return False
        if any(_rectangles_intersect(region, mask) for mask in context.masks):
            self.invalidate()
            self._set_status("The selected region overlaps a masked area.")
            return False
        self._set_region(region, stamp.scope_fingerprint)
        ticket = self._generation
        return self._context_is_same(context, stamp, ticket)

    def confirm_sample(self):
        if self._busy:
            return False
        if not self._require_applied_coordinates():
            return False
        coordinate_revision = self._coordinate_revision
        context, stamp = self._ready_context()
        if context is None or coordinate_revision != self._coordinate_revision:
            return False
        settings = self._selected_settings()
        if settings is None:
            self._set_status("Choose the cell count and direction explicitly.")
            return False
        count, direction = settings
        self._adopt_settings(settings)
        if (self._last_activity_frame_id is not None
                and context.frame_id <= self._last_activity_frame_id):
            self._set_status("Resume then pause on a newer frame before confirming a sample.")
            return False
        if not self._region_fits(self._region, context, count):
            self._set_status("The region width must divide evenly into supported cells.")
            return False
        digits = self.digits_entry.get()
        if (type(digits) is not str or len(digits) != count
                or not digits.isascii() or not digits.isdigit()):
            self._set_status("Enter exactly {0} ASCII digits, one for each cell.".format(count))
            return False
        self._clear_unresolved_cells()
        ticket = self._generation
        self._busy = True
        self._update_controls()
        error = None
        unexpected_failure = False
        try:
            self._reader.confirm(
                context.image, self._region, digits,
                count=count, direction=direction, frame_id=context.frame_id,
                masks=context.masks,
            )
        except DigitStripError as exc:
            error = exc
        except Exception:
            unexpected_failure = True
        if coordinate_revision != self._coordinate_revision:
            self._busy = False
            self._reset_learning()
            self._show_coordinate_status()
            self._update_controls()
            return False
        current = self._context_is_same(context, stamp, ticket)
        self._busy = False
        if self._abort_coordinate_operation(coordinate_revision):
            return False
        if not current:
            self._update_controls()
            return False
        if error is not None:
            self._set_error(error)
            self._update_controls()
            return False
        if unexpected_failure:
            activity_frame_id = self._last_activity_frame_id
            self._reset_learning()
            self._last_activity_frame_id = context.frame_id
            if type(activity_frame_id) is int:
                self._last_activity_frame_id = max(activity_frame_id, context.frame_id)
            self._set_status("The sample could not be confirmed. No result was kept.")
            self._update_controls()
            return False
        if (not self._sync_confirmation_state()
                or self._sample_frame_id != context.frame_id):
            activity_frame_id = self._last_activity_frame_id
            self._reset_learning()
            self._last_activity_frame_id = context.frame_id
            if type(activity_frame_id) is int:
                self._last_activity_frame_id = max(activity_frame_id, context.frame_id)
            self._set_status("The sample could not be confirmed. No result was kept.")
            self._update_controls()
            return False
        self._last_activity_frame_id = context.frame_id
        self._clear_readings()
        self.digits_entry.delete(0, "end")
        if len(self._sample_frame_ids) < 2:
            self._set_status("One sample confirmed in memory. Confirm a second, newer frame.")
        else:
            self._set_status(
                "At least two samples confirmed. Resume then pause on another frame before reading."
            )
        self._update_controls()
        if not self._context_is_same(context, stamp, ticket):
            self._abort_coordinate_operation(coordinate_revision)
            return False
        return True

    def undo_last_sample(self):
        """Remove only the currently verified newest in-memory confirmation."""
        if self._busy or not self._require_applied_coordinates():
            return False
        settings = self._selected_settings()
        if settings is None:
            self._set_status("Choose the cell count and direction explicitly.")
            self._update_controls()
            return False
        if settings != self._settings:
            self._adopt_settings(settings)
            self._set_status("Cell count or direction changed. Confirm samples again.")
            self._update_controls()
            return False
        coordinate_revision = self._coordinate_revision
        context, stamp = self._ready_context()
        if context is None or coordinate_revision != self._coordinate_revision:
            return False
        snapshot = self._confirmation_snapshot()
        if snapshot is None:
            self._set_status("Resume then pause on a newer frame before this operation.")
            self._update_controls()
            return False
        confirmed_ids, _counts = snapshot
        if (not confirmed_ids or self._sample_frame_id != confirmed_ids[-1]
                or (self._last_activity_frame_id is not None
                    and context.frame_id < self._last_activity_frame_id)):
            self._set_status("Resume then pause on a newer frame before this operation.")
            self._update_controls()
            return False

        reader = self._reader
        expected_frame_id = confirmed_ids[-1]
        activity_high_water = self._last_activity_frame_id
        if type(activity_high_water) is not int or context.frame_id > activity_high_water:
            activity_high_water = context.frame_id
        ticket = self._generation
        self._busy = True
        self._update_controls()
        error = None
        unexpected_failure = False
        try:
            reader.undo_last_confirmation(expected_frame_id)
        except DigitStripError as exc:
            error = exc
        except Exception:
            unexpected_failure = True

        if coordinate_revision != self._coordinate_revision:
            self._busy = False
            if self._reader is reader:
                self._reset_learning()
                self._last_activity_frame_id = activity_high_water
            self._show_coordinate_status()
            self._update_controls()
            return False
        if self._generation != ticket or self._reader is not reader:
            self._busy = False
            if self._reader is reader:
                self._reset_learning()
                self._last_activity_frame_id = activity_high_water
            self._update_controls()
            return False

        current = self._context_is_same(context, stamp, ticket)
        self._busy = False
        if (coordinate_revision != self._coordinate_revision
                or self._generation != ticket or self._reader is not reader):
            if self._reader is reader and coordinate_revision != self._coordinate_revision:
                self._reset_learning()
                self._last_activity_frame_id = activity_high_water
                self._show_coordinate_status()
            elif self._reader is reader and self._generation != ticket:
                self._reset_learning()
                self._last_activity_frame_id = activity_high_water
            self._update_controls()
            return False
        if not current:
            self._update_controls()
            return False
        if error is not None:
            self._set_error(error)
            self._update_controls()
            return False
        if unexpected_failure:
            self._reset_learning()
            self._last_activity_frame_id = activity_high_water
            self._set_status("The sample could not be confirmed. No result was kept.")
            self._update_controls()
            return False

        after = self._confirmation_snapshot()
        if after is None or after[0] != confirmed_ids[:-1]:
            self._reset_learning()
            self._last_activity_frame_id = activity_high_water
            self._set_status("The sample could not be confirmed. No result was kept.")
            self._update_controls()
            return False
        remaining_ids, counts = after
        self._sample_frame_ids = remaining_ids[-2:]
        self._sample_frame_id = remaining_ids[-1] if remaining_ids else None
        self._set_confirmation_counts(counts)
        self._clear_readings()
        self.digits_entry.delete(0, "end")
        self._last_activity_frame_id = activity_high_water
        self._set_status("Last sample removed. Resume and pause on a newer frame.")
        self._update_controls()
        if not self._context_is_same(context, stamp, ticket):
            return False
        return True

    def read_digits(self):
        if self._busy:
            return False
        if not self._require_applied_coordinates():
            return False
        coordinate_revision = self._coordinate_revision
        settings = self._selected_settings()
        if settings is None:
            self._set_status("Choose the cell count and direction explicitly.")
            return False
        count, direction = settings
        self._adopt_settings(settings)
        context, stamp = self._ready_context()
        if context is None or coordinate_revision != self._coordinate_revision:
            return False
        snapshot = self._confirmation_snapshot()
        confirmed_ids = snapshot[0] if snapshot is not None else ()
        if (len(confirmed_ids) < 2 or self._sample_frame_id != confirmed_ids[-1]):
            self._set_status("Confirm samples from two newer frames before reading.")
            return False
        if not self._region_fits(self._region, context, count):
            self._set_status("The region width must divide evenly into supported cells.")
            return False
        previous = self._latest_reading or self._baseline_reading
        minimum_frame = max(
            value for value in (self._sample_frame_id, self._last_activity_frame_id)
            if type(value) is int
        ) if any(type(value) is int for value in (self._sample_frame_id, self._last_activity_frame_id)) else None
        if minimum_frame is not None and context.frame_id <= minimum_frame:
            self._set_status("Resume then pause on another frame before reading.")
            return False
        if previous is not None and (
                context.frame_id <= previous.frame_id
                or context.captured_at_ms <= previous.captured_at_ms):
            self._set_status("Resume then pause on a later frame before comparing values.")
            return False
        self._clear_unresolved_cells()
        ticket = self._generation
        self._busy = True
        self._update_controls()
        reading = None
        error = None
        try:
            reading = self._reader.read(
                context.image, self._region,
                count=count, direction=direction, frame_id=context.frame_id,
                masks=context.masks,
            )
        except DigitStripError as exc:
            error = exc
        except Exception:
            self._set_status("The digits could not be read from this frame.")
        if coordinate_revision != self._coordinate_revision:
            self._busy = False
            self._reset_learning()
            self._show_coordinate_status()
            self._update_controls()
            return False
        current = self._context_is_same(context, stamp, ticket)
        self._busy = False
        if self._abort_coordinate_operation(coordinate_revision):
            return False
        if not current:
            self._update_controls()
            return False
        if error is not None:
            self._set_error(error)
            self._update_controls()
            return False
        if reading is None:
            self._update_controls()
            return False
        self._last_activity_frame_id = context.frame_id
        mark = _reading_mark(
            reading, stamp.scope_fingerprint, context.frame_id, context.captured_at_ms, count,
        )
        if mark is None:
            status = getattr(reading, "status", None)
            self._clear_readings()
            if status == "conflict":
                self._set_status(
                    "Digit samples conflict. Undo a mistaken sample or clear and teach this region again."
                )
            else:
                self._set_status("One or more digits are unknown. Confirm more samples before comparing.")
            self._show_unresolved_cells(reading, direction)
            self._update_controls()
            self._context_is_same(context, stamp, ticket)
            self._abort_coordinate_operation(coordinate_revision)
            return False
        if (self._baseline_reading is not None
                and self._baseline_reading.scope_fingerprint != mark.scope_fingerprint):
            self.invalidate()
            self._set_status("The reading scope changed. Confirm samples again.")
            return False
        if self._latest_reading is not None:
            self._baseline_reading = self._latest_reading
        elif self._baseline_reading is not None and (
                mark.frame_id <= self._baseline_reading.frame_id
                or mark.captured_at_ms <= self._baseline_reading.captured_at_ms):
            self._set_status("Resume then pause on a later frame before comparing values.")
            self._update_controls()
            return False
        self._latest_reading = mark
        self._comparison = (
            (self._baseline_reading, self._latest_reading)
            if self._baseline_reading is not None else None
        )
        if self._comparison is not None:
            result = "Read {0}. Choose Compare values to see the change."
        else:
            result = "Read {0}. Resume then pause on another frame to compare."
        self._set_result(result.format(mark.value))
        self._set_status("The value is a local reading, not general OCR or an event history.")
        self._update_controls()
        if not self._context_is_same(context, stamp, ticket):
            self._abort_coordinate_operation(coordinate_revision)
            return False
        return True

    def compare_values(self):
        if not self._require_applied_coordinates():
            return False
        if self._busy or self._comparison is None:
            return False
        coordinate_revision = self._coordinate_revision
        comparison = self._comparison
        first, second = comparison
        ticket = self._generation
        context, stamp = self._current_context()
        if (coordinate_revision != self._coordinate_revision
                or self._comparison is not comparison or self._generation != ticket):
            return False
        if (context is None or stamp.scope_fingerprint != first.scope_fingerprint
                or first.scope_fingerprint != second.scope_fingerprint):
            self.invalidate()
            self._set_status("The reading scope changed. Read a new frame after confirming samples.")
            return False
        if (context.frame_id != second.frame_id
                or context.captured_at_ms != second.captured_at_ms):
            self.frame_changed()
            return False
        difference = int(second.value) - int(first.value)
        digits = len(first.value)
        signed_difference = f"{difference:+0{digits + 1}d}"
        result = "Value change: {0} − {1} = {2}".format(
            second.value, first.value, signed_difference,
        )
        if not self._context_is_same(context, stamp, ticket):
            return False
        self._set_result(result)
        self._set_status("Both values were read from separate, newer frames in this scope.")
        if not self._context_is_same(context, stamp, ticket):
            return False
        return True

    def frame_changed(self):
        """Clear frame-local UI state without asking for another image."""
        changed = self._busy
        if self._cancel_pending_selection():
            changed = True
        if self._digits_value():
            self.digits_entry.delete(0, "end")
            changed = True
        if self._latest_reading is not None:
            self._baseline_reading = self._latest_reading
            self._latest_reading = None
            changed = True
        if self._comparison is not None:
            self._comparison = None
            changed = True
        if self._result_text():
            self._set_result("")
            changed = True
        if self._clear_unresolved_cells():
            changed = True
        if changed:
            self._generation += 1
            self._set_status("Resume then pause on another frame to compare.")
        self._update_controls()

    def invalidate(self):
        """Immediately discard all panel state without consulting the provider."""
        self._generation += 1
        self._cancel_pending_selection()
        try:
            self._reader.clear()
        except Exception:
            pass
        self._scope_fingerprint = None
        self._region = None
        self._settings = None
        self._sample_frame_id = None
        self._sample_frame_ids = ()
        self._last_activity_frame_id = None
        self._clear_readings()
        self._selection_stamp = None
        self._coordinate_syncing = True
        try:
            coordinate_vars = getattr(self, "_coordinate_vars", ())
            if coordinate_vars:
                for coordinate_var in coordinate_vars:
                    coordinate_var.set("")
            else:
                for entry in getattr(self, "coordinate_entries", ()):
                    entry.delete(0, "end")
        finally:
            self._coordinate_syncing = False
        if hasattr(self, "digits_entry"):
            self.digits_entry.delete(0, "end")
        if hasattr(self, "count_choice"):
            self.count_choice.set("")
            self.direction_choice.set("")
        if hasattr(self, "region_label"):
            self._region_text.set("Region: not selected")
        self._set_confirmation_counts(())
        self._update_controls()

    def _cancel_pending_selection(self):
        """Drop the local ticket before best-effort cancellation of its gesture."""
        if self._selection_stamp is None:
            return False
        self._selection_stamp = None
        if self._cancel_selection is not None:
            try:
                self._cancel_selection()
            except Exception:
                pass
        return True

    def clear(self):
        self.invalidate()
        self._set_status("Digit samples, region, and readings were cleared from memory.")

    def _selected_settings(self):
        try:
            count_index = self.count_choice.current()
            direction_index = self.direction_choice.current()
        except Exception:
            return None
        if (type(count_index) is not int or not 0 <= count_index < 8
                or type(direction_index) is not int
                or not 0 <= direction_index < len(_DIRECTION_VALUES)):
            return None
        return count_index + 1, _DIRECTION_VALUES[direction_index]

    def _refresh_direction_labels(self, code):
        """Translate visible choices while retaining their stable index values."""
        try:
            selected_index = self.direction_choice.current()
            labels = tuple(display_language.text(label, code) for label in _DIRECTION_LABELS)
            self.direction_choice.configure(values=labels)
            if type(selected_index) is int and 0 <= selected_index < len(labels):
                self.direction_choice.current(selected_index)
            else:
                self.direction_choice.set("")
        except Exception:
            return

    def _settings_changed(self, _event=None):
        settings = self._selected_settings()
        if settings != self._settings:
            self._reset_learning()
            self._settings = settings
            self._set_status("Cell count or direction changed. Confirm samples again.")
        self._update_controls()

    def _adopt_settings(self, settings):
        if settings != self._settings:
            self._reset_learning()
            self._settings = settings

    def _reset_learning(self):
        self._generation += 1
        self._cancel_pending_selection()
        try:
            self._reader.clear()
        except Exception:
            pass
        self._reader = DigitStripReader()
        self._sample_frame_id = None
        self._sample_frame_ids = ()
        self._last_activity_frame_id = None
        self._clear_readings()
        self._set_confirmation_counts(())
        self.digits_entry.delete(0, "end")

    def _clear_readings(self):
        self._baseline_reading = None
        self._latest_reading = None
        self._comparison = None
        self._set_result("")
        self._clear_unresolved_cells()

    def _confirmation_snapshot(self):
        """Read and validate the core's in-memory confirmation summary."""
        try:
            frame_ids = self._reader.confirmed_frame_ids()
            counts = self._reader.confirmed_frame_counts()
        except Exception:
            return None
        if (type(frame_ids) is not tuple
                or any(type(value) is not int or value <= 0 for value in frame_ids)
                or any(left >= right for left, right in zip(frame_ids, frame_ids[1:]))
                or type(counts) is not tuple or len(counts) != 10
                or any(type(value) is not int or value < 0 or value > len(frame_ids)
                       for value in counts)):
            return None
        return frame_ids, counts

    def _set_confirmation_counts(self, counts):
        text = " · ".join(
            "{0}×{1}".format(digit, value)
            for digit, value in enumerate(counts) if value
        )
        if hasattr(self, "_confirmed_counts_text"):
            self._confirmed_counts_text.set(text)

    def _sync_confirmation_state(self):
        snapshot = self._confirmation_snapshot()
        if snapshot is None:
            return False
        frame_ids, counts = snapshot
        self._sample_frame_ids = frame_ids[-2:]
        self._sample_frame_id = frame_ids[-1] if frame_ids else None
        self._set_confirmation_counts(counts)
        return True

    def _refresh_confirmation_summary(self):
        snapshot = self._confirmation_snapshot()
        self._set_confirmation_counts(snapshot[1] if snapshot is not None else ())

    def _clear_unresolved_cells(self):
        unknown = getattr(self, "_unknown_positions_text", None)
        conflicting = getattr(self, "_conflicting_positions_text", None)
        had_values = False
        for variable in (unknown, conflicting):
            if variable is None:
                continue
            try:
                had_values = had_values or bool(variable.get())
                variable.set("")
            except Exception:
                pass
        for row_name, visible_name in (
                ("unknown_positions_row", "_unknown_positions_visible"),
                ("conflicting_positions_row", "_conflicting_positions_visible")):
            row = getattr(self, row_name, None)
            if getattr(self, visible_name, False):
                try:
                    row.pack_forget()
                except Exception:
                    pass
                setattr(self, visible_name, False)
                had_values = True
        return had_values

    def _show_unresolved_cells(self, reading, direction):
        self._clear_unresolved_cells()
        try:
            unknown, conflicting = unresolved_cell_positions(reading, direction=direction)
            cells = reading.cells
        except Exception:
            return False
        if (type(cells) is not tuple
                or type(unknown) is not tuple or type(conflicting) is not tuple):
            return False
        for positions in (unknown, conflicting):
            if (any(type(position) is not int or not 1 <= position <= len(cells)
                    for position in positions)
                    or any(left >= right for left, right in zip(positions, positions[1:]))):
                return False
        if set(unknown).intersection(conflicting):
            return False
        self._unknown_positions_text.set(", ".join(str(value) for value in unknown))
        self._conflicting_positions_text.set(", ".join(str(value) for value in conflicting))
        if unknown:
            self.unknown_positions_row.pack(fill="x", anchor="w", pady=(1, 0))
            self._unknown_positions_visible = True
        if conflicting:
            self.conflicting_positions_row.pack(fill="x", anchor="w", pady=(1, 0))
            self._conflicting_positions_visible = True
        return bool(unknown or conflicting)

    def _coordinate_values(self):
        coordinate_vars = getattr(self, "_coordinate_vars", ())
        if coordinate_vars:
            try:
                return tuple(variable.get() for variable in coordinate_vars)
            except Exception:
                return ()
        try:
            return tuple(entry.get() for entry in self.coordinate_entries)
        except Exception:
            return ()

    def _coordinates_match_region(self):
        region = getattr(self, "_region", None)
        values = self._coordinate_values()
        if region is None or len(values) != 4:
            return False
        if any(type(value) is not str or not value or not value.isascii()
               or not value.isdigit() or len(value) > _MAX_COORDINATE_DIGITS
               for value in values):
            return False
        try:
            return tuple(int(value) for value in values) == tuple(region)
        except (TypeError, ValueError):
            return False

    def _show_coordinate_status(self):
        if self._coordinates_match_region():
            sample_frame_ids = getattr(self, "_sample_frame_ids", ())
            if len(sample_frame_ids) >= 2:
                message = (
                    "At least two samples confirmed. Resume then pause on another frame before reading."
                )
            elif sample_frame_ids:
                message = "One sample confirmed in memory. Confirm a second, newer frame."
            else:
                message = "Region selected. Choose cells and direction, then confirm samples."
            self._set_status(message)
        else:
            self._set_status(_COORDINATES_CHANGED)

    def _require_applied_coordinates(self):
        if self._coordinates_match_region():
            return True
        self._clear_readings()
        if hasattr(self, "digits_entry"):
            self.digits_entry.delete(0, "end")
        self._cancel_pending_selection()
        self._set_status(_COORDINATES_CHANGED)
        self._update_controls()
        return False

    def _coordinate_fields_changed(self, *_args):
        if getattr(self, "_coordinate_syncing", False):
            return
        self._coordinate_revision = getattr(self, "_coordinate_revision", 0) + 1
        self._generation = getattr(self, "_generation", 0) + 1
        self._clear_readings()
        if hasattr(self, "digits_entry"):
            self.digits_entry.delete(0, "end")
        self._cancel_pending_selection()
        self._show_coordinate_status()
        self._update_controls()

    def _abort_coordinate_operation(self, coordinate_revision):
        if coordinate_revision == getattr(self, "_coordinate_revision", 0):
            return False
        self._busy = False
        self._reset_learning()
        self._show_coordinate_status()
        self._update_controls()
        return True

    def _set_region(self, region, scope_fingerprint):
        self._reset_learning()
        self._region = region
        self._scope_fingerprint = scope_fingerprint
        self._selection_stamp = None
        self._settings = self._selected_settings()
        self._coordinate_syncing = True
        try:
            coordinate_vars = getattr(self, "_coordinate_vars", ())
            if coordinate_vars:
                for coordinate_var, value in zip(coordinate_vars, region):
                    coordinate_var.set(str(value))
            else:
                for entry, value in zip(self.coordinate_entries, region):
                    entry.delete(0, "end")
                    entry.insert(0, str(value))
        finally:
            self._coordinate_syncing = False
        self._region_text.set(
            "Region: {0}".format(self._format_region(region))
        )
        self._set_status("Region selected. Choose cells and direction, then confirm samples.")
        self._update_controls()

    def _ready_context(self):
        context, stamp = self._current_context()
        if context is None:
            self.invalidate()
            self._set_status("The current paused frame is unavailable.")
            return None, None
        if self._region is None or self._scope_fingerprint is None:
            self._set_status("Select a digit region in the paused preview first.")
            return None, None
        if stamp.scope_fingerprint != self._scope_fingerprint:
            self.invalidate()
            self._set_status("The reading scope changed. Select a region and confirm samples again.")
            return None, None
        settings = self._selected_settings()
        count = settings[0] if settings is not None else None
        if not self._region_fits(self._region, context, count):
            self.invalidate()
            self._set_status("The selected region no longer fits the current frame.")
            return None, None
        if any(_rectangles_intersect(self._region, mask) for mask in context.masks):
            self.invalidate()
            self._set_status("The selected region overlaps a masked area.")
            return None, None
        return context, stamp

    def _current_context(self):
        try:
            context = self._context_provider()
        except Exception:
            return None, None
        if context is None:
            return None, None
        if type(context) is not DigitFrame:
            return None, None
        if (type(context.scope_key) is not tuple
                or type(context.frame_id) is not int or context.frame_id <= 0
                or type(context.captured_at_ms) is not int or context.captured_at_ms < 0
                or type(context.masks) is not tuple
                or any(not _valid_rect(mask) for mask in context.masks)):
            return None, None
        image = context.image
        try:
            size = image.size
            mode = image.mode
        except Exception:
            return None, None
        if (mode not in ("RGB", "RGBA") or type(size) is not tuple or len(size) != 2
                or any(type(value) is not int for value in size)
                or not 1 <= size[0] <= _MAX_IMAGE_EDGE
                or not 1 <= size[1] <= _MAX_IMAGE_EDGE
                or size[0] * size[1] > _MAX_IMAGE_PIXELS):
            return None, None
        try:
            scope_bytes = _pack_scope_value((context.scope_key, context.masks))
            fingerprint = hashlib.blake2b(
                scope_bytes, key=self._scope_salt, digest_size=24,
            ).digest()
            image_ref = weakref.ref(image)
        except Exception:
            return None, None
        stamp = _FrameStamp(
            fingerprint, context.frame_id, context.captured_at_ms, image_ref,
            size, mode,
        )
        if self._scope_fingerprint is not None and fingerprint != self._scope_fingerprint:
            self.invalidate()
            return None, None
        return context, stamp

    @staticmethod
    def _same_stamp(stamp, context, current_stamp):
        return (
            isinstance(stamp, _FrameStamp)
            and stamp.scope_fingerprint == current_stamp.scope_fingerprint
            and stamp.frame_id == context.frame_id
            and stamp.captured_at_ms == context.captured_at_ms
            and stamp.image_ref() is context.image
            and stamp.image_size == context.image.size
            and stamp.image_mode == context.image.mode
        )

    def _context_is_same(self, context, stamp, ticket):
        if self._generation != ticket:
            return False
        current, current_stamp = self._current_context()
        if (current is None or self._generation != ticket
                or not self._same_stamp(stamp, current, current_stamp)):
            if self._generation == ticket:
                self.invalidate()
                self._set_status("The frame or scope changed. Results were cleared.")
            return False
        return True

    @staticmethod
    def _region_fits(region, context, count=None):
        if not _valid_rect(region):
            return False
        x0, y0, x1, y1 = region
        width, height = context.image.size
        if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
            return False
        region_width = x1 - x0
        region_height = y1 - y0
        if not _MIN_CELL_EDGE <= region_height <= _MAX_CELL_EDGE:
            return False
        if region_width > _MAX_CELL_EDGE * 8 or region_width < _MIN_CELL_EDGE:
            return False
        if count is not None and (
                type(count) is not int or not 1 <= count <= 8
                or region_width % count != 0
                or not _MIN_CELL_EDGE <= region_width // count <= _MAX_CELL_EDGE):
            return False
        if region_width * region_height > _MAX_REGION_PIXELS:
            return False
        return True

    @staticmethod
    def _format_region(region):
        return "({0}, {1}, {2}, {3}) px".format(*region)

    def _set_error(self, error):
        messages = {
            "region": "The selected digit region is invalid.",
            "masked": "The selected region overlaps a masked area.",
            "image": "The current paused frame is unavailable.",
            "digits": "Enter exactly one ASCII digit for each cell.",
            "frame": "Resume then pause on a newer frame before this operation.",
            "limit": "Only 1–8 cells with supported pixel dimensions are available.",
            "settings": "Cell count or direction changed. Confirm samples again.",
        }
        code = getattr(error, "code", None)
        self._set_status(messages.get(code, "The digit-strip operation was not accepted."))

    def _digits_value(self):
        try:
            return self.digits_entry.get()
        except Exception:
            return ""

    def _result_text(self):
        try:
            return self._result_text_var.get()
        except Exception:
            return ""

    def _set_result(self, text):
        self._result_text_var.set(text)

    def _set_status(self, text):
        self._status_text_var.set(text)

    def _update_controls(self):
        if not hasattr(self, "sample_button"):
            return
        selected_settings = self._selected_settings()
        settings_ready = selected_settings is not None
        settings_match = settings_ready and selected_settings == self._settings
        region_ready = self._region is not None and self._scope_fingerprint is not None
        coordinates_ready = region_ready and self._coordinates_match_region()
        state = "disabled" if self._busy else "normal"
        self.select_button.configure(state=state)
        self.apply_region_button.configure(state=state)
        enabled = (
            "normal" if not self._busy and coordinates_ready and settings_match
            else "disabled"
        )
        self.sample_button.configure(state=enabled)
        snapshot = self._confirmation_snapshot()
        confirmed_ids = snapshot[0] if snapshot is not None else ()
        has_two_confirmed_frames = (
            len(confirmed_ids) >= 2 and self._sample_frame_id == confirmed_ids[-1]
        )
        can_read = (not self._busy and coordinates_ready and settings_match
                    and has_two_confirmed_frames)
        self.read_button.configure(state="normal" if can_read else "disabled")
        self.compare_button.configure(
            state=("normal" if not self._busy and coordinates_ready
                   and self._comparison is not None else "disabled"),
        )
        can_undo = (
            not self._busy and coordinates_ready and settings_match
            and bool(confirmed_ids) and self._sample_frame_id == confirmed_ids[-1]
        )
        if hasattr(self, "undo_button"):
            self.undo_button.configure(state="normal" if can_undo else "disabled")
        self.clear_button.configure(state=state)


# OpenAI-Codex_Source_Code_03
# OpenAI-Codex_SourceCode03
# OpenAI-Codex_SourceCode01
