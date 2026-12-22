"""Fake-widget tests for the local digit-strip panel. OpenAI-Codex_Source_Code_03."""

from collections import deque
from dataclasses import dataclass
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import digit_strip_ui
from shadowplayer_worker.app import display_language
from shadowplayer_worker.devices.window_geometry import (
    MonitorGeometry, make_window_geometry,
)


class FakeWidget:
    def __init__(self, parent=None, **options):
        self.parent = parent
        self.options = dict(options)
        self.children = []
        self.bindings = {}
        self.packed = False
        self.value = options.get("text", "")
        self.values = tuple(options.get("values", ()))
        self.index = -1
        if parent is not None and hasattr(parent, "children"):
            parent.children.append(self)

    def pack(self, **_options):
        self.packed = True

    def pack_forget(self):
        self.packed = False

    def configure(self, **options):
        self.options.update(options)
        if "values" in options:
            self.values = tuple(options["values"])

    config = configure

    def cget(self, key):
        if key == "text" and self.options.get("textvariable") is not None:
            return self.options["textvariable"].get()
        return self.options.get(key)

    def bind(self, sequence, callback, add=None):
        self.bindings.setdefault(sequence, []).append(callback)
        return str(len(self.bindings[sequence]))

    def event(self, sequence):
        for callback in tuple(self.bindings.get(sequence, ())):
            callback(None)

    def current(self, index=None):
        if index is None:
            return self.index
        if type(index) is not int or index < 0 or index >= len(self.values):
            raise AssertionError("Fake combo rejects an invalid current index")
        self.index = index
        self.value = self.values[index]
        return self.index

    def set(self, value):
        self.value = value
        self.index = self.values.index(value) if value in self.values else -1

    def get(self):
        textvariable = self.options.get("textvariable")
        if textvariable is not None:
            return textvariable.get()
        return self.value

    def delete(self, _first, _last=None):
        textvariable = self.options.get("textvariable")
        if textvariable is not None:
            textvariable.set("")
        else:
            self.value = ""

    def insert(self, _index, value):
        textvariable = self.options.get("textvariable")
        if textvariable is not None:
            textvariable.set(str(value))
        else:
            self.value = str(value)

    def invoke(self):
        if self.options.get("state", "normal") == "disabled":
            return None
        command = self.options.get("command")
        return command() if callable(command) else None


class FakeImage:
    def __init__(self, size=(64, 32), mode="RGB"):
        self.size = size
        self.mode = mode


class FakeStringVar:
    def __init__(self, *, master=None, value=""):
        self.master = master
        self._value = value
        self._traces = {}
        self._next_trace = 0

    def set(self, value):
        self._value = value
        for callback in tuple(self._traces.values()):
            callback("", "", "write")

    def get(self):
        return self._value

    def trace_add(self, mode, callback):
        if mode != "write":
            raise AssertionError("FakeStringVar only supports write traces")
        self._next_trace += 1
        trace_id = str(self._next_trace)
        self._traces[trace_id] = callback
        return trace_id

    def trace_remove(self, mode, trace_id):
        if mode != "write":
            raise AssertionError("FakeStringVar only supports write traces")
        self._traces.pop(trace_id, None)


@dataclass(frozen=True)
class FakeReading:
    status: str
    value: str | None
    cells: tuple[str, ...]


def _window_geometry(*, size=(640, 480), origin=(50, 60), dpi=96,
                     handle=11, bounds=(0, 0, 1920, 1080), topology=None):
    if topology is None:
        topology = (MonitorGeometry(handle, bounds, True),)
    end = (origin[0] + size[0], origin[1] + size[1])
    return make_window_geometry(
        size, origin, end, dpi, handle, bounds, topology,
    )


class DigitStripPanelTests(unittest.TestCase):
    def setUp(self):
        self.reader_instances = []
        self.readings = deque()

        class FakeReader:
            def __init__(reader):
                reader.clear_count = 0
                reader.confirm_calls = []
                reader.read_calls = []
                reader.undo_calls = []
                reader.confirmed_samples = []
                reader.on_confirm = None
                reader.on_read = None
                reader.on_undo = None
                self.reader_instances.append(reader)

            def clear(reader):
                reader.clear_count += 1
                reader.confirmed_samples.clear()

            def confirm(reader, image, region, digits, **options):
                reader.confirm_calls.append((
                    id(image), region, digits, dict(options),
                ))
                reader.confirmed_samples.append((options["frame_id"], digits))
                if reader.on_confirm is not None:
                    reader.on_confirm()

            def confirmed_frame_ids(reader):
                return tuple(frame_id for frame_id, _digits in reader.confirmed_samples)

            def confirmed_frame_counts(reader):
                counts = [0] * 10
                for _frame_id, digits in reader.confirmed_samples:
                    for digit in set(digits):
                        counts[int(digit)] += 1
                return tuple(counts)

            def undo_last_confirmation(reader, expected_frame_id):
                reader.undo_calls.append(expected_frame_id)
                if reader.on_undo is not None:
                    reader.on_undo()
                if (type(expected_frame_id) is not int or not reader.confirmed_samples
                        or reader.confirmed_samples[-1][0] != expected_frame_id):
                    raise digit_strip_ui.DigitStripError("frame")
                reader.confirmed_samples.pop()

            def read(reader, image, region, **options):
                reader.read_calls.append((id(image), region, dict(options)))
                if reader.on_read is not None:
                    reader.on_read()
                return self.readings.popleft()

        self.reader_patch = patch.object(digit_strip_ui, "DigitStripReader", FakeReader)
        self.unresolved_calls = []

        def unresolved_cells(reading, *, direction):
            self.unresolved_calls.append((reading, direction))
            count = len(reading.cells)
            unknown = []
            conflicting = []
            for index, cell in enumerate(reading.cells):
                position = count - index if direction == "right_to_left" else index + 1
                if cell == "?":
                    unknown.append(position)
                elif cell == "!":
                    conflicting.append(position)
            return tuple(sorted(unknown)), tuple(sorted(conflicting))

        self.unresolved_patch = patch.object(
            digit_strip_ui, "unresolved_cell_positions", side_effect=unresolved_cells,
        )
        self.ttk_patch = patch.object(
            digit_strip_ui, "ttk",
            SimpleNamespace(
                Frame=FakeWidget, Button=FakeWidget, Label=FakeWidget,
                Entry=FakeWidget, Combobox=FakeWidget,
            ),
        )
        self.tk_patch = patch.object(
            digit_strip_ui, "tk", SimpleNamespace(StringVar=FakeStringVar),
        )
        self.reader_patch.start()
        self.unresolved_patch.start()
        self.ttk_patch.start()
        self.tk_patch.start()
        self.language_current_patch = patch.object(
            display_language, "current", return_value="en-US",
        )
        self.language_text_patch = patch.object(
            display_language, "text", side_effect=lambda value, _code=None: value,
        )
        self.language_current_patch.start()
        self.language_text_patch.start()
        self.addCleanup(self.language_text_patch.stop)
        self.addCleanup(self.language_current_patch.stop)
        self.addCleanup(self.tk_patch.stop)
        self.addCleanup(self.ttk_patch.stop)
        self.addCleanup(self.reader_patch.stop)
        self.addCleanup(self.unresolved_patch.stop)

    def make_panel(self, frame=None, begin_result=True, *, with_cancel=True,
                   cancel_raises=False):
        self.current = frame or digit_strip_ui.DigitFrame(
            ("selected", 1, "monitor", 17), 1, 1000, FakeImage(), (),
        )
        self.provider_calls = []
        self.begin_calls = []
        self.cancel_calls = []
        self.provider_hook = None

        def context_provider():
            self.provider_calls.append(self.current)
            if self.provider_hook is not None:
                hook = self.provider_hook
                self.provider_hook = None
                hook()
            return self.current

        def begin_selection():
            self.begin_calls.append(True)
            return begin_result

        def cancel_selection():
            self.cancel_calls.append(True)
            if cancel_raises:
                raise RuntimeError("synthetic selection cancellation failure")

        options = {
            "context_provider": context_provider,
            "begin_selection": begin_selection,
        }
        if with_cancel:
            options["cancel_selection"] = cancel_selection
        panel = digit_strip_ui.DigitStripPanel(FakeWidget(), **options)
        return panel

    @staticmethod
    def frame(frame_id, captured_at_ms, scope_key=("selected", 1, "monitor", 17),
              masks=(), image=None):
        return digit_strip_ui.DigitFrame(
            scope_key, frame_id, captured_at_ms, image or FakeImage(), masks,
        )

    def open_panel(self, panel):
        panel.toggle_button.invoke()

    def select_region(self, panel, region=(0, 0, 32, 16)):
        self.assertTrue(panel.select_button.invoke())
        self.assertTrue(panel.use_region(region))

    @staticmethod
    def choose_settings(panel, count=4, direction_index=0, labels=None):
        if labels is not None:
            panel.count_choice.configure(values=labels[0])
            panel.direction_choice.configure(values=labels[1])
        panel.count_choice.current(count - 1)
        panel.count_choice.event("<<ComboboxSelected>>")
        panel.direction_choice.current(direction_index)
        panel.direction_choice.event("<<ComboboxSelected>>")

    @staticmethod
    def enter_digits(panel, digits):
        panel.digits_entry.delete(0, "end")
        panel.digits_entry.insert(0, digits)

    def add_sample(self, panel, frame, digits):
        self.current = frame
        panel.frame_changed()
        self.enter_digits(panel, digits)
        self.assertTrue(panel.sample_button.invoke())

    def test_panel_starts_collapsed_and_never_reads_a_frame_implicitly(self):
        panel = self.make_panel()
        self.assertFalse(panel.body.packed)
        self.assertEqual(self.provider_calls, [])
        self.assertIsNone(panel._region)
        self.assertIsNone(panel._selected_settings())
        self.assertEqual(panel.sample_button.cget("state"), "disabled")
        panel.toggle_button.invoke()
        self.assertTrue(panel.body.packed)
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(self.begin_calls, [])

    def test_dynamic_labels_use_source_variables_and_direction_refresh_keeps_index(self):
        # OpenAI-Codex_SourceCode03: refresh labels through the widget that owns the hook.
        panel = self.make_panel()
        self.assertIs(panel.toggle_button.cget("textvariable"), panel._toggle_text)
        self.assertIs(panel.region_label.cget("textvariable"), panel._region_text)
        self.assertIs(panel.status_label.cget("textvariable"), panel._status_text_var)
        self.assertIs(panel.result_label.cget("textvariable"), panel._result_text_var)
        self.assertIs(
            panel.confirmed_counts_value.cget("textvariable"),
            panel._confirmed_counts_text,
        )
        self.assertEqual(panel.undo_button.cget("text"), "Undo last sample")
        self.assertEqual(
            panel.confirmed_counts_label.cget("text"), "Confirmed frames per digit",
        )
        self.assertEqual(
            panel.counts_note_label.cget("text"),
            "Counts do not guarantee a match. Each digit needs matching samples from two different frames.",
        )
        self.assertEqual(
            panel.unknown_positions_label.cget("text"), "Unknown cells from left",
        )
        self.assertEqual(
            panel.conflicting_positions_label.cget("text"), "Conflicting cells from left",
        )
        self.assertEqual(panel.explanation_label.cget("wraplength"), 580)
        self.assertEqual(panel.status_label.cget("wraplength"), 580)
        self.assertEqual(panel.result_label.cget("wraplength"), 580)
        self.assertIs(panel.sample_button.parent, panel.input_row)
        for button in (panel.read_button, panel.compare_button, panel.clear_button):
            self.assertIs(button.parent, panel.action_row)
        self.assertEqual(panel.toggle_button.cget("text"), "Read digit strip locally")
        self.open_panel(panel)
        self.assertEqual(panel.toggle_button.cget("text"), "Hide digit strip")
        panel._set_status("Resume then pause on another frame before reading.")
        panel._set_result("Read 0007.")
        self.assertEqual(
            panel.status_label.cget("text"),
            "Resume then pause on another frame before reading.",
        )
        self.assertEqual(panel.result_label.cget("text"), "Read 0007.")
        self.assertEqual(
            panel.explanation_label.cget("textvariable").get(),
            "Choose a fixed, equal-width digit strip in the current paused, masked frame. "
            "Bounds include x0/y0 and exclude x1/y1. "
            "This is not general OCR. No image is saved or sent.",
        )

        translations = {
            "Left to right": "由左至右",
            "Right to left": "由右至左",
        }
        with patch.object(
                display_language, "text",
                side_effect=lambda value, _code=None: translations.get(value, value)):
            panel.direction_choice._shadowplayer_refresh_choice_labels("zh-HK")
            self.assertEqual(panel.direction_choice.values, ("由左至右", "由右至左"))
            panel.count_choice.current(3)
            panel.count_choice.event("<<ComboboxSelected>>")
            panel.direction_choice.current(1)
            panel.direction_choice.event("<<ComboboxSelected>>")
            panel.direction_choice._shadowplayer_refresh_choice_labels("zh-TW")
            self.assertEqual(panel.direction_choice.current(), 1)
            self.assertEqual(panel._selected_settings(), (4, "right_to_left"))
            self.assertEqual(panel.direction_choice.get(), "由右至左")

    def test_confirm_and_read_use_one_matching_scope_and_strictly_new_frames(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel, count=4, direction_index=0)

        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.assertEqual(panel.read_button.cget("state"), "disabled")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        self.assertEqual(panel.read_button.cget("state"), "normal")
        reader = self.reader_instances[-1]
        self.assertEqual([call[3]["frame_id"] for call in reader.confirm_calls], [1, 2])
        self.assertEqual(reader.confirm_calls[0][3]["direction"], "left_to_right")
        self.assertEqual(reader.confirm_calls[0][3]["count"], 4)
        self.assertEqual(reader.confirm_calls[0][3]["masks"], ())

        self.current = self.frame(3, 1150)
        panel.frame_changed()
        self.enter_digits(panel, "0005")
        self.assertTrue(panel.sample_button.invoke())
        self.assertEqual(panel._sample_frame_ids, (2, 3))
        self.assertEqual(
            panel.status_label.cget("text"),
            "At least two samples confirmed. Resume then pause on another frame before reading.",
        )

        self.current = self.frame(3, 1150)
        panel.frame_changed()
        self.enter_digits(panel, "0005")
        self.assertFalse(panel.sample_button.invoke())
        self.assertEqual([call[3]["frame_id"] for call in reader.confirm_calls], [1, 2, 3])

        self.readings.extend((
            FakeReading("known", "0005", tuple("0005")),
            FakeReading("known", "0012", tuple("0012")),
        ))
        self.current = self.frame(4, 1200)
        self.assertTrue(panel.read_button.invoke())
        self.assertEqual(
            panel.result_label.cget("text"),
            "Read 0005. Resume then pause on another frame to compare.",
        )
        panel.frame_changed()
        self.current = self.frame(5, 1300)
        self.assertTrue(panel.read_button.invoke())
        self.assertEqual(
            panel.result_label.cget("text"),
            "Read 0012. Choose Compare values to see the change.",
        )
        self.assertEqual(panel.compare_button.cget("state"), "normal")
        self.assertTrue(panel.compare_button.invoke())
        self.assertEqual(
            panel.result_label.cget("text"),
            "Value change: 0012 − 0005 = +0007",
        )
        self.assertEqual([call[2]["frame_id"] for call in reader.read_calls], [4, 5])

    def test_ascii_input_and_translated_direction_labels_keep_internal_values(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(
            panel, count=4, direction_index=1,
            labels=(tuple("digits " + str(n) for n in range(1, 9)), ("右至左", "左至右")),
        )
        self.enter_digits(panel, "０００５")
        self.assertFalse(panel.sample_button.invoke())
        self.assertEqual(self.reader_instances[-1].confirm_calls, [])
        self.enter_digits(panel, "0005")
        self.assertTrue(panel.sample_button.invoke())
        call = self.reader_instances[-1].confirm_calls[-1]
        self.assertEqual(call[3]["count"], 4)
        self.assertEqual(call[3]["direction"], "right_to_left")

    def test_unknown_read_clears_previous_value_and_comparison(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        self.readings.append(FakeReading("known", "0005", tuple("0005")))
        self.current = self.frame(3, 1200)
        self.assertTrue(panel.read_button.invoke())
        self.assertTrue(panel.result_label.cget("text"))
        self.readings.append(FakeReading("unknown", None, ("?", "?", "?", "?")))
        self.current = self.frame(4, 1300)
        panel.frame_changed()
        self.assertFalse(panel.read_button.invoke())
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertEqual(panel.compare_button.cget("state"), "disabled")

    def test_unresolved_cells_are_shown_as_left_positions_and_cleared_on_frame_change(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel, direction_index=1)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reading = FakeReading("conflict", None, ("?", "!", "0", "?"))
        self.readings.append(reading)
        self.current = self.frame(3, 1200)

        self.assertFalse(panel.read_button.invoke())
        self.assertEqual(self.unresolved_calls, [(reading, "right_to_left")])
        self.assertEqual(panel._unknown_positions_text.get(), "1, 4")
        self.assertEqual(panel._conflicting_positions_text.get(), "3")
        self.assertTrue(panel.unknown_positions_row.packed)
        self.assertTrue(panel.conflicting_positions_row.packed)
        self.assertEqual(
            panel.status_label.cget("text"),
            "Digit samples conflict. Undo a mistaken sample or clear and teach this region again.",
        )

        panel.frame_changed()
        self.assertEqual(panel._unknown_positions_text.get(), "")
        self.assertEqual(panel._conflicting_positions_text.get(), "")
        self.assertFalse(panel.unknown_positions_row.packed)
        self.assertFalse(panel.conflicting_positions_row.packed)

    def test_undo_last_sample_clears_readings_and_keeps_read_frame_high_water(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        self.assertEqual(panel._confirmed_counts_text.get(), "0×2 · 5×2")

        self.readings.extend((
            FakeReading("known", "0005", tuple("0005")),
            FakeReading("known", "0012", tuple("0012")),
        ))
        self.current = self.frame(3, 1200)
        self.assertTrue(panel.read_digits())
        panel.frame_changed()
        self.current = self.frame(4, 1300)
        self.assertTrue(panel.read_digits())
        self.assertIsNotNone(panel._comparison)
        self.assertTrue(panel.result_label.cget("text"))
        self.enter_digits(panel, "0012")

        reader = self.reader_instances[-1]
        self.assertEqual(panel.undo_button.cget("state"), "normal")
        self.assertTrue(panel.undo_button.invoke())
        self.assertEqual(reader.confirmed_frame_ids(), (1,))
        self.assertEqual(panel._sample_frame_ids, (1,))
        self.assertEqual(panel._sample_frame_id, 1)
        self.assertEqual(panel._confirmed_counts_text.get(), "0×1 · 5×1")
        self.assertEqual(panel.digits_entry.get(), "")
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertIsNone(panel._comparison)
        self.assertIsNone(panel._latest_reading)
        self.assertEqual(panel._last_activity_frame_id, 4)
        self.assertEqual(
            panel.status_label.cget("text"),
            "Last sample removed. Resume and pause on a newer frame.",
        )

        confirm_calls = len(reader.confirm_calls)
        self.current = self.frame(2, 1100)
        self.enter_digits(panel, "0005")
        self.assertFalse(panel.confirm_sample())
        self.assertEqual(len(reader.confirm_calls), confirm_calls)
        self.current = self.frame(4, 1300)
        self.assertFalse(panel.confirm_sample())
        self.assertEqual(len(reader.confirm_calls), confirm_calls)
        self.current = self.frame(5, 1400)
        self.assertTrue(panel.confirm_sample())
        self.assertEqual(reader.confirmed_frame_ids(), (1, 5))

    def test_undo_rejects_dirty_coordinates_and_lost_scope_without_core_undo(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reader = self.reader_instances[-1]

        panel._coordinate_vars[0].set("1")
        self.assertEqual(panel.undo_button.cget("state"), "disabled")
        self.assertFalse(panel.undo_last_sample())
        self.assertEqual(reader.undo_calls, [])
        self.assertEqual(reader.confirmed_frame_ids(), (1, 2))
        self.assertEqual(reader.confirmed_samples, [(1, "0005"), (2, "0005")])
        panel._coordinate_vars[0].set("0")

        self.current = self.frame(3, 1200, scope_key=("different", 1, "monitor", 17))
        self.assertFalse(panel.undo_last_sample())
        self.assertEqual(reader.undo_calls, [])
        self.assertEqual(reader.confirmed_samples, [])
        self.assertEqual(panel._sample_frame_ids, ())

        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reader = self.reader_instances[-1]
        self.current = None
        self.assertFalse(panel.undo_last_sample())
        self.assertEqual(reader.undo_calls, [])
        self.assertEqual(reader.confirmed_samples, [])

    def test_reentrant_invalidation_during_undo_cannot_republish_old_state(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reader = self.reader_instances[-1]
        reader.on_undo = panel.invalidate

        self.assertFalse(panel.undo_last_sample())
        self.assertEqual(reader.undo_calls, [2])
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertEqual(panel._confirmed_counts_text.get(), "")
        self.assertEqual(panel.result_label.cget("text"), "")

    def test_coordinate_change_from_final_undo_context_cannot_keep_old_state(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reader = self.reader_instances[-1]
        reader.on_undo = lambda: setattr(
            self, "provider_hook",
            lambda: panel._coordinate_vars[0].set("1"),
        )

        self.assertFalse(panel.undo_last_sample())
        self.assertEqual(reader.undo_calls, [2])
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertEqual(panel._confirmed_counts_text.get(), "")
        self.assertIsNone(panel._comparison)
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertEqual(
            panel.status_label.cget("text"),
            "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
        )

    def test_frame_change_during_undo_cannot_leave_core_and_ui_counts_out_of_sync(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reader = self.reader_instances[-1]
        reader.on_undo = panel.frame_changed

        self.assertFalse(panel.undo_last_sample())
        self.assertEqual(reader.confirmed_samples, [])
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertEqual(panel._sample_frame_id, None)
        self.assertEqual(panel._confirmed_counts_text.get(), "")
        self.assertEqual(panel.undo_button.cget("state"), "disabled")

    def test_region_change_and_settings_change_discard_reader_state(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        old_reader = self.reader_instances[-1]
        panel.count_choice.current(4)
        panel.count_choice.event("<<ComboboxSelected>>")
        self.assertGreater(old_reader.clear_count, 0)
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertEqual(panel.compare_button.cget("state"), "disabled")
        self.current = self.frame(2, 1100)
        panel.select_button.invoke()
        self.assertTrue(panel.use_region((0, 0, 40, 16)))
        self.assertEqual(panel._sample_frame_ids, ())
        self.add_sample(panel, self.frame(3, 1200), "00005")
        self.assertEqual(panel._sample_frame_ids, (3,))
        self.assertEqual(panel.read_button.cget("state"), "disabled")

    def test_setting_change_and_manual_region_apply_cancel_pending_selection(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.choose_settings(panel, count=1)
        self.assertTrue(panel.select_button.invoke())
        panel.count_choice.current(1)
        panel.count_choice.event("<<ComboboxSelected>>")
        self.assertIsNone(panel._selection_stamp)
        self.assertEqual(self.cancel_calls, [True])

        self.assertTrue(panel.select_button.invoke())
        for entry, value in zip(panel.coordinate_entries, ("0", "0", "16", "16")):
            entry.delete(0, "end")
            entry.insert(0, value)
        self.assertTrue(panel.apply_region())
        self.assertEqual(panel._region, (0, 0, 16, 16))
        self.assertIsNone(panel._selection_stamp)
        self.assertEqual(self.cancel_calls, [True, True])

    def test_apply_region_rejects_overlong_ascii_coordinates_without_conversion(self):
        panel = self.make_panel()
        self.open_panel(panel)
        values = ("9" * 5000, "0", "16", "16")
        for entry, value in zip(panel.coordinate_entries, values):
            entry.insert(0, value)
        self.assertFalse(panel.apply_region())
        self.assertEqual(
            panel.status_label.cget("text"),
            "Enter four non-negative ASCII pixel coordinates.",
        )

    def test_coordinate_edits_clear_results_disable_actions_and_restore_samples(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        self.readings.extend((
            FakeReading("known", "0005", tuple("0005")),
            FakeReading("known", "0012", tuple("0012")),
        ))
        self.current = self.frame(3, 1200)
        self.assertTrue(panel.read_button.invoke())
        panel.frame_changed()
        self.current = self.frame(4, 1300)
        self.assertTrue(panel.read_button.invoke())
        self.assertTrue(panel.compare_button.invoke())
        self.assertTrue(panel.result_label.cget("text"))

        provider_calls = len(self.provider_calls)
        panel._coordinate_vars[0].set("1")
        self.assertEqual(
            panel.status_label.cget("text"),
            "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
        )
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertIsNone(panel._comparison)
        self.assertEqual(panel.digits_entry.get(), "")
        self.assertEqual(panel._sample_frame_ids, (1, 2))
        self.assertEqual(panel.sample_button.cget("state"), "disabled")
        self.assertEqual(panel.read_button.cget("state"), "disabled")
        self.assertEqual(panel.compare_button.cget("state"), "disabled")
        self.assertEqual(panel.select_button.cget("state"), "normal")
        self.assertEqual(panel.apply_region_button.cget("state"), "normal")
        self.assertEqual(panel.clear_button.cget("state"), "normal")
        self.assertFalse(panel.confirm_sample())
        self.assertFalse(panel.read_digits())
        self.assertFalse(panel.compare_values())
        self.assertEqual(len(self.provider_calls), provider_calls)

        panel._coordinate_vars[0].set("0")
        self.assertEqual(panel._sample_frame_ids, (1, 2))
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertIsNone(panel._comparison)
        self.assertEqual(
            panel.status_label.cget("text"),
            "At least two samples confirmed. Resume then pause on another frame before reading.",
        )
        self.assertEqual(panel.read_button.cget("state"), "normal")

    def test_apply_region_requires_four_coordinate_values_before_provider_access(self):
        panel = self.make_panel()
        self.open_panel(panel)
        panel.coordinate_entries = []
        panel._coordinate_vars = ()
        provider_calls = len(self.provider_calls)

        self.assertFalse(panel.apply_region())
        self.assertEqual(len(self.provider_calls), provider_calls)
        self.assertIsNone(panel._region)

    def test_blank_invalid_and_overlong_coordinate_edits_fail_closed(self):
        for value in ("", "x", "9" * 5000):
            with self.subTest(value_length=len(value), value=value[:1]):
                panel = self.make_panel()
                self.open_panel(panel)
                self.select_region(panel)
                self.choose_settings(panel)
                self.enter_digits(panel, "0005")
                provider_calls = len(self.provider_calls)
                panel._coordinate_vars[0].set(value)
                self.assertEqual(panel.sample_button.cget("state"), "disabled")
                self.assertEqual(panel.read_button.cget("state"), "disabled")
                self.assertEqual(panel.compare_button.cget("state"), "disabled")
                self.assertEqual(panel.digits_entry.get(), "")
                self.assertEqual(
                    panel.status_label.cget("text"),
                    "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
                )
                self.assertFalse(panel.confirm_sample())
                self.assertFalse(panel.read_digits())
                self.assertFalse(panel.compare_values())
                self.assertEqual(len(self.provider_calls), provider_calls)

    def test_coordinate_change_during_confirmation_cannot_keep_a_sample(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.enter_digits(panel, "0005")
        reader = self.reader_instances[-1]
        reader.on_confirm = lambda: panel._coordinate_vars[0].set("1")

        self.assertFalse(panel.confirm_sample())
        self.assertEqual(len(reader.confirm_calls), 1)
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertEqual(panel.digits_entry.get(), "")
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertEqual(panel.read_button.cget("state"), "disabled")
        self.assertEqual(
            panel.status_label.cget("text"),
            "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
        )

    def test_coordinate_change_during_read_cannot_keep_a_result(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        reader = self.reader_instances[-1]
        reader.on_read = lambda: panel._coordinate_vars[0].set("1")
        self.readings.append(FakeReading("known", "0005", tuple("0005")))
        self.current = self.frame(3, 1200)

        self.assertFalse(panel.read_digits())
        self.assertEqual(len(reader.read_calls), 1)
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertIsNone(panel._latest_reading)
        self.assertIsNone(panel._comparison)
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertEqual(
            panel.status_label.cget("text"),
            "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
        )

    def test_final_context_callback_coordinate_change_discards_confirm_and_read(self):
        confirm_panel = self.make_panel()
        self.open_panel(confirm_panel)
        self.select_region(confirm_panel)
        self.choose_settings(confirm_panel)
        self.enter_digits(confirm_panel, "0005")
        confirm_reader = self.reader_instances[-1]
        confirm_reader.on_confirm = lambda: setattr(
            self, "provider_hook",
            lambda: confirm_panel._coordinate_vars[0].set("1"),
        )
        self.assertFalse(confirm_panel.confirm_sample())
        self.assertEqual(confirm_panel._sample_frame_ids, ())
        self.assertEqual(confirm_panel.result_label.cget("text"), "")

        read_panel = self.make_panel()
        self.open_panel(read_panel)
        self.select_region(read_panel)
        self.choose_settings(read_panel)
        self.add_sample(read_panel, self.frame(1, 1000), "0005")
        self.add_sample(read_panel, self.frame(2, 1100), "0005")
        self.readings.append(FakeReading("known", "0005", tuple("0005")))
        self.current = self.frame(3, 1200)
        read_reader = self.reader_instances[-1]
        read_reader.on_read = lambda: setattr(
            self, "provider_hook",
            lambda: read_panel._coordinate_vars[0].set("1"),
        )
        self.assertFalse(read_panel.read_digits())
        self.assertEqual(read_panel._sample_frame_ids, ())
        self.assertIsNone(read_panel._latest_reading)
        self.assertIsNone(read_panel._comparison)
        self.assertEqual(read_panel.result_label.cget("text"), "")

    def test_coordinate_change_from_final_context_callback_cannot_republish_comparison(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000), "0005")
        self.add_sample(panel, self.frame(2, 1100), "0005")
        self.readings.extend((
            FakeReading("known", "0005", tuple("0005")),
            FakeReading("known", "0012", tuple("0012")),
        ))
        self.current = self.frame(3, 1200)
        self.assertTrue(panel.read_button.invoke())
        panel.frame_changed()
        self.current = self.frame(4, 1300)
        self.assertTrue(panel.read_button.invoke())
        self.assertIsNotNone(panel._comparison)

        calls = [0]

        def change_on_final_context_check():
            calls[0] += 1
            if calls[0] == 1:
                self.provider_hook = change_on_final_context_check
            elif calls[0] == 2:
                panel._coordinate_vars[0].set("1")

        self.provider_hook = change_on_final_context_check
        self.assertFalse(panel.compare_values())
        self.assertEqual(calls[0], 2)
        self.assertIsNone(panel._comparison)
        self.assertEqual(panel.result_label.cget("text"), "")
        self.assertEqual(panel.compare_button.cget("state"), "disabled")
        self.assertEqual(
            panel.status_label.cget("text"),
            "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
        )

    def test_compare_clears_old_result_when_current_frame_id_or_time_changes(self):
        def prepare_comparison():
            panel = self.make_panel()
            self.open_panel(panel)
            self.select_region(panel)
            self.choose_settings(panel)
            self.add_sample(panel, self.frame(1, 1000), "0005")
            self.add_sample(panel, self.frame(2, 1100), "0005")
            self.readings.extend((
                FakeReading("known", "0005", tuple("0005")),
                FakeReading("known", "0012", tuple("0012")),
            ))
            self.current = self.frame(3, 1200)
            self.assertTrue(panel.read_button.invoke())
            panel.frame_changed()
            self.current = self.frame(4, 1300)
            self.assertTrue(panel.read_button.invoke())
            self.assertTrue(panel.result_label.cget("text"))
            self.assertEqual(panel.compare_button.cget("state"), "normal")
            return panel

        changed_id_panel = prepare_comparison()
        self.current = self.frame(5, 1400)
        self.assertFalse(changed_id_panel.compare_button.invoke())
        self.assertEqual(changed_id_panel.result_label.cget("text"), "")
        self.assertEqual(changed_id_panel.compare_button.cget("state"), "disabled")
        self.assertEqual(changed_id_panel._sample_frame_ids, (1, 2))

        changed_time_panel = prepare_comparison()
        self.current = self.frame(4, 1301)
        self.assertFalse(changed_time_panel.compare_button.invoke())
        self.assertEqual(changed_time_panel.result_label.cget("text"), "")
        self.assertEqual(changed_time_panel.compare_button.cget("state"), "disabled")
        self.assertEqual(changed_time_panel._sample_frame_ids, (1, 2))

    def test_stale_selection_callback_cannot_apply_after_frame_change(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.assertTrue(panel.select_button.invoke())
        panel.frame_changed()
        self.current = self.frame(2, 1100)
        self.assertFalse(panel.use_region((0, 0, 32, 16)))
        self.assertIsNone(panel._region)
        self.assertIsNone(panel._selection_stamp)

    def test_clear_collapse_and_frame_change_cancel_only_pending_selection(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.assertTrue(panel.select_button.invoke())
        provider_count = len(self.provider_calls)
        panel.clear()
        self.assertIsNone(panel._selection_stamp)
        self.assertEqual(self.cancel_calls, [True])
        self.assertEqual(len(self.provider_calls), provider_count)

        self.assertFalse(panel.use_region((0, 0, 32, 16)))
        self.assertEqual(self.cancel_calls, [True])
        self.assertTrue(panel.select_button.invoke())
        provider_count = len(self.provider_calls)
        panel.toggle_button.invoke()
        self.assertFalse(panel._expanded)
        self.assertEqual(self.cancel_calls, [True, True])
        self.assertEqual(len(self.provider_calls), provider_count)

        panel.toggle_button.invoke()
        self.current = self.frame(2, 1100)
        self.assertTrue(panel.select_button.invoke())
        provider_count = len(self.provider_calls)
        panel.frame_changed()
        self.assertIsNone(panel._selection_stamp)
        self.assertEqual(self.cancel_calls, [True, True, True])
        self.assertEqual(len(self.provider_calls), provider_count)

        self.assertFalse(panel.use_region((0, 0, 32, 16)))
        self.assertEqual(self.cancel_calls, [True, True, True])
        self.assertTrue(panel.select_button.invoke())
        self.assertTrue(panel.use_region((0, 0, 32, 16)))
        self.assertEqual(self.cancel_calls, [True, True, True])

    def test_cancellation_error_does_not_block_local_invalidation_and_is_optional(self):
        panel = self.make_panel(cancel_raises=True)
        self.open_panel(panel)
        self.assertTrue(panel.select_button.invoke())
        panel.invalidate()
        self.assertIsNone(panel._selection_stamp)
        self.assertIsNone(panel._region)
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertEqual(self.cancel_calls, [True])

        legacy_panel = self.make_panel(with_cancel=False)
        self.open_panel(legacy_panel)
        self.assertTrue(legacy_panel.select_button.invoke())
        legacy_panel.invalidate()
        self.assertIsNone(legacy_panel._selection_stamp)
        self.assertIsNone(legacy_panel._region)

    def test_mask_intersection_and_unsupported_geometry_are_rejected(self):
        frame = self.frame(1, 1000, masks=((15, 2, 18, 10),))
        panel = self.make_panel(frame)
        self.open_panel(panel)
        self.assertTrue(panel.select_button.invoke())
        self.assertFalse(panel.use_region((0, 0, 32, 16)))
        self.assertIsNone(panel._region)

        panel = self.make_panel(self.frame(2, 1100, image=FakeImage(mode="L")))
        self.open_panel(panel)
        self.assertFalse(panel.select_button.invoke())
        self.assertIsNone(panel._region)

    def test_invalidate_and_frame_changed_never_call_the_provider(self):
        panel = self.make_panel()
        self.open_panel(panel)
        self.select_region(panel)
        calls_before = len(self.provider_calls)
        panel.frame_changed()
        self.assertEqual(len(self.provider_calls), calls_before)
        panel.invalidate()
        self.assertEqual(len(self.provider_calls), calls_before)
        self.assertIsNone(panel._region)
        self.assertEqual(panel.digits_entry.get(), "")

    def test_explicit_geometry_encoding_covers_all_fields_and_rejects_unknown_objects(self):
        # OpenAI-Codex_SourceCode03: use a valid topology for the secondary-monitor fixture.
        base_monitor = MonitorGeometry(11, (0, 0, 1920, 1080), True)
        second_monitor = MonitorGeometry(12, (1920, 0, 3840, 1080), False)
        base_window = _window_geometry()
        base = digit_strip_ui._pack_scope_value((base_monitor, base_window))
        monitors = (
            MonitorGeometry(12, (0, 0, 1920, 1080), True),
            MonitorGeometry(11, (0, 1, 1920, 1080), True),
            MonitorGeometry(11, (0, 0, 1920, 1080), False),
        )
        for monitor in monitors:
            with self.subTest(monitor=monitor):
                self.assertNotEqual(
                    base,
                    digit_strip_ui._pack_scope_value((monitor, base_window)),
                )
        window_variants = (
            _window_geometry(size=(639, 480)),
            _window_geometry(origin=(51, 60)),
            _window_geometry(dpi=120),
            _window_geometry(
                origin=(1950, 60), handle=12, bounds=(1920, 0, 3840, 1080),
                topology=(base_monitor, second_monitor),
            ),
            _window_geometry(bounds=(0, 0, 1921, 1080)),
            _window_geometry(topology=(base_monitor, second_monitor)),
        )
        for window in window_variants:
            with self.subTest(window=window):
                self.assertNotEqual(
                    base,
                    digit_strip_ui._pack_scope_value((base_monitor, window)),
                )

        class UnknownScope:
            def __repr__(self):
                return "private-window-title"

        with self.assertRaises(ValueError) as caught:
            digit_strip_ui._pack_scope_value((UnknownScope(),))
        self.assertEqual(str(caught.exception), "unsupported scope value")
        self.assertNotIn("private-window-title", str(caught.exception))

    def test_geometry_scope_change_discards_the_reader_and_samples(self):
        monitor = MonitorGeometry(11, (0, 0, 1920, 1080), True)
        first_window = _window_geometry()
        first_scope = (first_window, monitor, 4, "monitor", 73)
        panel = self.make_panel(self.frame(1, 1000, scope_key=first_scope))
        self.open_panel(panel)
        self.select_region(panel)
        self.choose_settings(panel)
        self.add_sample(panel, self.frame(1, 1000, scope_key=first_scope), "0005")
        self.add_sample(panel, self.frame(2, 1100, scope_key=first_scope), "0005")
        reader = self.reader_instances[-1]
        changed_window = _window_geometry(dpi=120)
        self.current = self.frame(
            3, 1200, scope_key=(changed_window, monitor, 4, "monitor", 73),
        )
        self.assertFalse(panel.read_button.invoke())
        self.assertIsNone(panel._region)
        self.assertEqual(panel._sample_frame_ids, ())
        self.assertGreater(reader.clear_count, 0)


# OpenAI-Codex_Source_Code_03
# OpenAI-Codex_SourceCode03
