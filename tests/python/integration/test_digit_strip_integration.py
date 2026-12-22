"""Synthetic integration checks for the bounded local digit-strip workflow.

OpenAI-Codex_SourceCode05
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app.digit_strip_ui import DigitFrame, DigitStripPanel
from shadowplayer_worker.perception.digit_strip import DigitStripReader


class _Entry:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def delete(self, _start, _end=None):
        self.value = ""

    def insert(self, _index, value):
        self.value = str(value)


class _Choice:
    def __init__(self, index):
        self.index = index

    def current(self):
        return self.index

    def set(self, value):
        if value == "":
            self.index = -1


class _Text:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _Button:
    def __init__(self):
        self.options = {}

    def configure(self, **options):
        self.options.update(options)


_DIGIT_GLYPHS = {
    "0": (
        "01110",
        "11011",
        "11011",
        "11011",
        "11011",
        "11011",
        "01110",
    ),
    "1": (
        "00110",
        "01110",
        "00110",
        "00110",
        "00110",
        "00110",
        "11111",
    ),
}


def _strip_image(
    text,
    *,
    cell_size=(24, 32),
    image_size=None,
    background=(238, 238, 238),
    foreground=(20, 20, 20),
):
    if cell_size == (24, 32):
        scale = 4
    elif cell_size == (16, 16):
        scale = 2
    else:
        raise ValueError("Only the fixed 24x32 and 16x16 test cells are supported.")
    cell_width, cell_height = cell_size
    if image_size is None:
        image_size = (128, cell_height)
    if image_size[0] < len(text) * cell_width or image_size[1] != cell_height:
        raise ValueError("The image must fit every complete digit cell.")

    image = Image.new("RGB", image_size, background)
    draw = ImageDraw.Draw(image)
    glyph_width = 5 * scale
    glyph_height = 7 * scale
    for index, character in enumerate(text):
        if character == " ":
            continue
        glyph = _DIGIT_GLYPHS.get(character)
        if glyph is None:
            raise ValueError("Only the fixed 0 and 1 test glyphs are supported.")
        origin_x = index * cell_width + (cell_width - glyph_width) // 2
        origin_y = (cell_height - glyph_height) // 2
        for row, pixels in enumerate(glyph):
            for column, pixel in enumerate(pixels):
                if pixel == "1":
                    left = origin_x + column * scale
                    top = origin_y + row * scale
                    draw.rectangle(
                        (left, top, left + scale - 1, top + scale - 1),
                        fill=foreground,
                    )
    return image


def _frame(images, text, frame_id, captured_at_ms, *, scope_key=("display", "primary"), masks=()):
    image = _strip_image(text)
    images.append(image)
    return DigitFrame(scope_key, frame_id, captured_at_ms, image, masks)


def _panel_for(frame):
    current = {"frame": frame}
    provider_calls = []
    panel = DigitStripPanel.__new__(DigitStripPanel)

    def context_provider():
        provider_calls.append(current["frame"])
        return current["frame"]

    panel._context_provider = context_provider
    panel._begin_selection = lambda: True
    panel._cancel_selection = None
    panel._scope_salt = b"0123456789abcdef0123456789abcdef"
    panel._scope_fingerprint = None
    panel._generation = 0
    panel._busy = False
    panel._expanded = True
    panel._region = None
    panel._settings = None
    panel._sample_frame_id = None
    panel._sample_frame_ids = ()
    panel._last_activity_frame_id = None
    panel._baseline_reading = None
    panel._latest_reading = None
    panel._comparison = None
    panel._selection_stamp = None
    panel._coordinate_syncing = False
    panel._coordinate_revision = 0
    panel._coordinate_vars = ()
    panel._reader = DigitStripReader()
    panel.digits_entry = _Entry()
    panel.count_choice = _Choice(3)
    panel.direction_choice = _Choice(0)
    panel.coordinate_entries = [
        _Entry("0"), _Entry("0"), _Entry("96"), _Entry("32"),
    ]
    panel._region_text = _Text("Region: not selected")
    panel._result_text_var = _Text()
    panel._status_text_var = _Text()
    panel.region_label = _Button()
    panel.select_button = _Button()
    panel.apply_region_button = _Button()
    panel.sample_button = _Button()
    panel.read_button = _Button()
    panel.compare_button = _Button()
    panel.clear_button = _Button()
    panel._test_provider_calls = provider_calls
    return panel, current


def _set_digits(panel, digits):
    panel.digits_entry.delete(0, "end")
    panel.digits_entry.insert(0, digits)


class DigitStripIntegrationTests(unittest.TestCase):
    def test_dirty_coordinates_reject_real_reader_calls_and_restore_applied_region(self):
        images = []
        try:
            first = _frame(images, "0011", 1, 100)
            second = _frame(images, "0011", 2, 200)
            third = _frame(images, "0011", 3, 300)
            panel, current = _panel_for(first)

            self.assertTrue(panel.apply_region())
            _set_digits(panel, "0011")
            self.assertTrue(panel.confirm_sample())
            current["frame"] = second
            _set_digits(panel, "0011")
            self.assertTrue(panel.confirm_sample())
            reader = panel._reader
            samples = panel._sample_frame_ids

            panel.coordinate_entries[0].set("1")
            panel._coordinate_fields_changed()
            self.assertEqual(panel._status_text_var.get(), (
                "Coordinates changed. Apply the region before confirming, reading or comparing digits."
            ))
            self.assertEqual(panel._result_text_var.get(), "")
            self.assertEqual(panel._sample_frame_ids, samples)
            self.assertIs(panel._reader, reader)
            calls_before = len(panel._test_provider_calls)
            self.assertFalse(panel.confirm_sample())
            self.assertFalse(panel.read_digits())
            self.assertFalse(panel.compare_values())
            self.assertEqual(len(panel._test_provider_calls), calls_before)

            panel.coordinate_entries[0].set("0")
            panel._coordinate_fields_changed()
            self.assertEqual(panel._sample_frame_ids, samples)
            self.assertEqual(panel._result_text_var.get(), "")
            current["frame"] = third
            self.assertTrue(panel.read_digits())
            self.assertEqual(panel._latest_reading.value, "0011")

            panel.coordinate_entries[0].set("32")
            panel.coordinate_entries[2].set("128")
            self.assertTrue(panel.apply_region())
            self.assertEqual(panel._region, (32, 0, 128, 32))
            self.assertEqual(panel._sample_frame_ids, ())
            self.assertIsNone(panel._latest_reading)
            self.assertEqual(panel._result_text_var.get(), "")
        finally:
            for image in images:
                image.close()

    def test_panel_reads_and_compares_leading_zero_values_from_distinct_frames(self):
        images = []
        try:
            first = _frame(images, "0011", 1, 100)
            second = _frame(images, "1100", 2, 200)
            third = _frame(images, "0011", 3, 300)
            fourth = _frame(images, "0001", 4, 400)
            panel, current = _panel_for(first)

            self.assertTrue(panel.apply_region())
            self.assertIs(type(panel._reader), DigitStripReader)
            _set_digits(panel, "0011")
            self.assertTrue(panel.confirm_sample())
            current["frame"] = second
            _set_digits(panel, "1100")
            self.assertTrue(panel.confirm_sample())
            self.assertEqual(panel._sample_frame_ids, (1, 2))

            current["frame"] = third
            self.assertTrue(panel.read_digits())
            self.assertEqual(panel._latest_reading.value, "0011")
            current["frame"] = fourth
            self.assertTrue(panel.read_digits())
            self.assertEqual(panel._comparison[0].value, "0011")
            self.assertEqual(panel._comparison[1].value, "0001")
            self.assertTrue(panel.compare_values())
            self.assertEqual(
                panel._result_text_var.get(),
                "Value change: 0001 − 0011 = -0010",
            )
        finally:
            for image in images:
                image.close()

    def test_scope_or_mask_change_clears_confirmed_samples_and_visible_reading(self):
        for change in ("scope", "mask"):
            with self.subTest(change=change):
                images = []
                try:
                    first = _frame(images, "0011", 1, 100)
                    second = _frame(images, "1100", 2, 200)
                    third = _frame(images, "0011", 3, 300)
                    panel, current = _panel_for(first)
                    self.assertTrue(panel.apply_region())
                    _set_digits(panel, "0011")
                    self.assertTrue(panel.confirm_sample())
                    current["frame"] = second
                    _set_digits(panel, "1100")
                    self.assertTrue(panel.confirm_sample())
                    current["frame"] = third
                    self.assertTrue(panel.read_digits())
                    self.assertEqual(panel._latest_reading.value, "0011")

                    scope_key = ("display", "changed") if change == "scope" else ("display", "primary")
                    masks = ((100, 0, 120, 12),) if change == "mask" else ()
                    changed = _frame(
                        images, "0011", 4, 400, scope_key=scope_key, masks=masks,
                    )
                    current["frame"] = changed
                    self.assertFalse(panel.read_digits())
                    self.assertEqual(panel._result_text_var.get(), "")
                    self.assertEqual(panel._sample_frame_ids, ())
                    self.assertIsNone(panel._region)
                    self.assertIsNone(panel._latest_reading)
                    self.assertIsNone(panel._comparison)
                finally:
                    for image in images:
                        image.close()


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex_SourceCode03
