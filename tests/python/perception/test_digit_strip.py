"""Offline synthetic checks for the bounded digit-strip reader.

OpenAI-Codex_Source_Code_01
OpenAI-Codex_SourceCode05
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.perception.digit_strip import (  # noqa: E402
    DigitReading,
    DigitStripError,
    DigitStripReader,
    unresolved_cell_positions,
)


_DIGIT_GLYPHS = {
    "0": ("01110", "11011", "11011", "11011", "11011", "11011", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "11011", "00011", "00110", "01100", "11000", "11111"),
    "3": ("11110", "00011", "00011", "01110", "00011", "00011", "11110"),
    "4": ("00011", "00111", "01011", "10011", "11111", "00011", "00011"),
    "5": ("11111", "11000", "11110", "00011", "00011", "11011", "01110"),
    "6": ("00111", "01100", "11000", "11110", "11011", "11011", "01110"),
    "7": ("11111", "00011", "00110", "00110", "01100", "01100", "01100"),
    "8": ("01110", "11011", "11011", "01110", "11011", "11011", "01110"),
    "9": ("01110", "11011", "11011", "01111", "00011", "00110", "11100"),
}


def _strip(text: str, *, background: int = 238, foreground: int = 20,
           cell_width: int = 24, height: int = 32) -> Image.Image:
    image = Image.new("RGB", (cell_width * len(text), height),
                      (background, background, background))
    draw = ImageDraw.Draw(image)
    if (cell_width, height) == (24, 32):
        scale = 4
    elif (cell_width, height) == (16, 16):
        scale = 2
    else:
        raise ValueError("Synthetic digit cells must be 24x32 or 16x16 pixels")
    for index, character in enumerate(text):
        if character == " ":
            continue
        glyph = _DIGIT_GLYPHS.get(character)
        if glyph is None:
            raise ValueError("Synthetic strips support ASCII digits and spaces")
        x_origin = index * cell_width + (cell_width - 5 * scale) // 2
        y_origin = (height - 7 * scale) // 2
        for row, pattern in enumerate(glyph):
            for column, pixel in enumerate(pattern):
                if pixel == "1":
                    x = x_origin + column * scale
                    y = y_origin + row * scale
                    draw.rectangle(
                        (x, y, x + scale - 1, y + scale - 1),
                        fill=(foreground, foreground, foreground),
                    )
    return image


def _checkerboard() -> Image.Image:
    image = Image.new("RGB", (24, 32), (240, 240, 240))
    draw = ImageDraw.Draw(image)
    for row in range(4):
        for column in range(3):
            if (row + column) % 3 == 0:
                draw.rectangle(
                    (column * 8, row * 8, column * 8 + 7, row * 8 + 7),
                    fill=(12, 12, 12),
                )
    return image


class DigitStripReaderTests(unittest.TestCase):
    def test_front_zero_and_brightness_changes_need_two_frames(self):
        reader = DigitStripReader()
        first = _strip("0017", background=238, foreground=20)
        second = _strip("0017", background=224, foreground=32)
        later = _strip("0017", background=205, foreground=49)
        try:
            reader.confirm(first, (0, 0, 96, 32), "0017", count=4,
                           direction="left_to_right", frame_id=1)
            unsupported = reader.read(
                first, (0, 0, 96, 32), count=4,
                direction="left_to_right", frame_id=2,
            )
            self.assertEqual(unsupported, DigitReading("unknown", None, tuple("????")))
            reader.confirm(second, (0, 0, 96, 32), "0017", count=4,
                           direction="left_to_right", frame_id=3)
            result = reader.read(
                later, (0, 0, 96, 32), count=4,
                direction="left_to_right", frame_id=4,
            )
            self.assertEqual(result, DigitReading("known", "0017", tuple("0017")))
        finally:
            first.close()
            second.close()
            later.close()

    def test_one_frame_cannot_supply_votes_from_repeated_cells_or_retry(self):
        reader = DigitStripReader()
        first = _strip("00000000", cell_width=16, height=16)
        second = _strip("00000000", cell_width=16, height=16)
        try:
            reader.confirm(first, (0, 0, 128, 16), "00000000", count=8,
                           direction="left_to_right", frame_id=1)
            self.assertEqual(len(reader._samples["0"]), 1)
            with self.assertRaises(DigitStripError) as duplicate:
                reader.confirm(first, (0, 0, 128, 16), "00000000", count=8,
                               direction="left_to_right", frame_id=1)
            self.assertEqual(duplicate.exception.code, "frame")
            result = reader.read(
                second, (0, 0, 128, 16), count=8,
                direction="left_to_right", frame_id=2,
            )
            self.assertEqual(result.status, "unknown")
            reader.confirm(second, (0, 0, 128, 16), "00000000", count=8,
                           direction="left_to_right", frame_id=3)
            result = reader.read(
                first, (0, 0, 128, 16), count=8,
                direction="left_to_right", frame_id=4,
            )
            self.assertEqual(result, DigitReading("known", "00000000", tuple("00000000")))
        finally:
            first.close()
            second.close()

    def test_confirmed_frame_counts_deduplicate_cells_and_exclude_reads(self):
        reader = DigitStripReader()
        first = _strip("0001")
        second = _strip("2122", background=220, foreground=35)
        try:
            reader.confirm(first, (0, 0, 96, 32), "0001", count=4,
                           direction="left_to_right", frame_id=1)
            self.assertEqual(reader.confirmed_frame_counts(),
                             (1, 1, 0, 0, 0, 0, 0, 0, 0, 0))
            self.assertEqual(reader.confirmed_frame_ids(), (1,))
            reader.read(second, (0, 0, 96, 32), count=4,
                        direction="left_to_right", frame_id=2)
            self.assertEqual(reader.confirmed_frame_ids(), (1,))
            self.assertEqual(reader.confirmed_frame_counts(),
                             (1, 1, 0, 0, 0, 0, 0, 0, 0, 0))
            reader.confirm(second, (0, 0, 96, 32), "2122", count=4,
                           direction="left_to_right", frame_id=3)
            self.assertEqual(reader.confirmed_frame_counts(),
                             (1, 2, 1, 0, 0, 0, 0, 0, 0, 0))
            self.assertEqual(reader.confirmed_frame_ids(), (1, 3))
        finally:
            first.close()
            second.close()

    def test_undo_removes_only_latest_confirmation_and_preserves_high_water(self):
        reader = DigitStripReader()
        first = _strip("0010")
        second = _strip("2232", background=220, foreground=35)
        later = _strip("0101", background=210, foreground=50)
        try:
            reader.confirm(first, (0, 0, 96, 32), "0010", count=4,
                           direction="left_to_right", frame_id=1)
            reader.confirm(second, (0, 0, 96, 32), "2232", count=4,
                           direction="left_to_right", frame_id=3)
            reader.read(second, (0, 0, 96, 32), count=4,
                        direction="left_to_right", frame_id=5)
            self.assertEqual(reader.confirmed_frame_ids(), (1, 3))
            self.assertEqual(reader.confirmed_frame_counts(),
                             (1, 1, 1, 1, 0, 0, 0, 0, 0, 0))

            def snapshot():
                return (
                    reader._settings_key, reader._last_frame_id,
                    reader._confirmed_frame_count, reader._stored_feature_count,
                    tuple((digit, tuple(reader._samples[digit]))
                          for digit in "0123456789"),
                )

            unchanged = snapshot()
            for invalid_id in (None, True, 1.0, "1", 0, 1, 2, 5):
                with self.subTest(invalid_id=invalid_id):
                    with self.assertRaises(DigitStripError) as failure:
                        reader.undo_last_confirmation(invalid_id)
                    self.assertEqual(failure.exception.code, "frame")
                    self.assertEqual(snapshot(), unchanged)

            self.assertIsNone(reader.undo_last_confirmation(3))
            self.assertEqual(reader.confirmed_frame_ids(), (1,))
            self.assertEqual(reader.confirmed_frame_counts(),
                             (1, 1, 0, 0, 0, 0, 0, 0, 0, 0))
            self.assertEqual(reader._last_frame_id, 5)
            unchanged = snapshot()
            with self.assertRaises(DigitStripError) as stale:
                reader.confirm(later, (0, 0, 96, 32), "0101", count=4,
                               direction="left_to_right", frame_id=4)
            self.assertEqual(stale.exception.code, "frame")
            self.assertEqual(snapshot(), unchanged)

            reader.confirm(later, (0, 0, 96, 32), "0101", count=4,
                           direction="left_to_right", frame_id=6)
            reader.undo_last_confirmation(6)
            reader.undo_last_confirmation(1)
            self.assertEqual(reader.confirmed_frame_ids(), ())
            self.assertEqual(reader.confirmed_frame_counts(), (0,) * 10)
            self.assertIsNotNone(reader._settings_key)
            self.assertEqual(reader._last_frame_id, 6)
            unchanged = snapshot()
            with self.assertRaises(DigitStripError) as no_confirmation:
                reader.undo_last_confirmation(1)
            self.assertEqual(no_confirmation.exception.code, "frame")
            self.assertEqual(snapshot(), unchanged)
            with self.assertRaises(DigitStripError) as replay:
                reader.confirm(first, (0, 0, 96, 32), "0010", count=4,
                               direction="left_to_right", frame_id=6)
            self.assertEqual(replay.exception.code, "frame")
            reader.clear()
            self.assertEqual(reader.confirmed_frame_ids(), ())
            self.assertEqual(reader.confirmed_frame_counts(), (0,) * 10)
            self.assertIsNone(reader._settings_key)
            self.assertEqual(reader._last_frame_id, 0)
        finally:
            first.close()
            second.close()
            later.close()

    def test_undo_latest_wrong_label_recovers_same_shape_conflict(self):
        reader = DigitStripReader()
        frames = [_strip("8", background=background, foreground=foreground)
                  for background, foreground in ((238, 20), (225, 34), (210, 48), (196, 61))]
        try:
            reader.confirm(frames[0], (0, 0, 24, 32), "3", count=1,
                           direction="left_to_right", frame_id=1)
            reader.confirm(frames[1], (0, 0, 24, 32), "3", count=1,
                           direction="left_to_right", frame_id=2)
            reader.confirm(frames[2], (0, 0, 24, 32), "8", count=1,
                           direction="left_to_right", frame_id=3)
            conflict = reader.read(
                frames[3], (0, 0, 24, 32), count=1,
                direction="left_to_right", frame_id=4,
            )
            self.assertEqual(conflict, DigitReading("conflict", None, ("!",)))
            self.assertEqual(reader.confirmed_frame_counts()[3], 2)
            self.assertEqual(reader.confirmed_frame_counts()[8], 1)
            reader.undo_last_confirmation(3)
            self.assertEqual(reader.confirmed_frame_counts()[3], 2)
            self.assertEqual(reader.confirmed_frame_counts()[8], 0)
            self.assertEqual(reader.confirmed_frame_ids(), (1, 2))
            recovered = reader.read(
                frames[0], (0, 0, 24, 32), count=1,
                direction="left_to_right", frame_id=5,
            )
            self.assertEqual(recovered, DigitReading("known", "3", ("3",)))
        finally:
            for frame in frames:
                frame.close()

    def test_unresolved_cell_positions_report_physical_order_for_both_directions(self):
        reading = DigitReading("conflict", None, ("?", "1", "!", "2"))
        self.assertEqual(
            unresolved_cell_positions(reading, direction="left_to_right"),
            ((1,), (3,)),
        )
        self.assertEqual(
            unresolved_cell_positions(reading, direction="right_to_left"),
            ((4,), (2,)),
        )
        known = DigitReading("known", "012", tuple("012"))
        self.assertEqual(
            unresolved_cell_positions(known, direction="left_to_right"),
            ((), ()),
        )
        for invalid_reading, direction in ((object(), "left_to_right"),
                                           (reading, "unknown"),
                                           (reading, True)):
            with self.subTest(direction=direction):
                with self.assertRaises(DigitStripError) as failure:
                    unresolved_cell_positions(invalid_reading, direction=direction)
                self.assertEqual(failure.exception.code, "digits")

    def test_unseen_high_contrast_shape_is_unknown(self):
        reader = DigitStripReader()
        first = _strip("8")
        second = _strip("8", background=220, foreground=35)
        unseen = _checkerboard()
        try:
            reader.confirm(first, (0, 0, 24, 32), "8", count=1,
                           direction="left_to_right", frame_id=1)
            reader.confirm(second, (0, 0, 24, 32), "8", count=1,
                           direction="left_to_right", frame_id=2)
            result = reader.read(
                unseen, (0, 0, 24, 32), count=1,
                direction="left_to_right", frame_id=3,
            )
            self.assertEqual(result, DigitReading("unknown", None, ("?",)))
        finally:
            first.close()
            second.close()
            unseen.close()

    def test_same_shape_with_two_confirmed_labels_is_conflict(self):
        reader = DigitStripReader()
        frames = [_strip("8", background=background, foreground=foreground)
                  for background, foreground in ((238, 20), (225, 34), (210, 48), (196, 61))]
        try:
            for frame_id, label in enumerate(("3", "3", "8", "8"), start=1):
                reader.confirm(
                    frames[frame_id - 1], (0, 0, 24, 32), label, count=1,
                    direction="left_to_right", frame_id=frame_id,
                )
            result = reader.read(
                frames[0], (0, 0, 24, 32), count=1,
                direction="left_to_right", frame_id=5,
            )
            self.assertEqual(result, DigitReading("conflict", None, ("!",)))
        finally:
            for frame in frames:
                frame.close()

    def test_near_unseen_8_9_and_0_8_shapes_are_not_guessed(self):
        for taught, unseen in (("8", "9"), ("0", "8")):
            with self.subTest(taught=taught, unseen=unseen):
                reader = DigitStripReader()
                first = _strip(taught)
                second = _strip(taught, background=220, foreground=36)
                query = _strip(unseen)
                try:
                    reader.confirm(first, (0, 0, 24, 32), taught, count=1,
                                   direction="left_to_right", frame_id=1)
                    reader.confirm(second, (0, 0, 24, 32), taught, count=1,
                                   direction="left_to_right", frame_id=2)
                    result = reader.read(
                        query, (0, 0, 24, 32), count=1,
                        direction="left_to_right", frame_id=3,
                    )
                    self.assertEqual(result, DigitReading("unknown", None, ("?",)))
                finally:
                    first.close()
                    second.close()
                    query.close()

    def test_one_near_sample_and_a_distant_same_label_do_not_supply_two_votes(self):
        reader = DigitStripReader()
        near = _strip("8")
        distant = _strip("9", background=218, foreground=40)
        query = _strip("8", background=206, foreground=53)
        try:
            reader.confirm(near, (0, 0, 24, 32), "8", count=1,
                           direction="left_to_right", frame_id=1)
            reader.confirm(distant, (0, 0, 24, 32), "8", count=1,
                           direction="left_to_right", frame_id=2)
            result = reader.read(
                query, (0, 0, 24, 32), count=1,
                direction="left_to_right", frame_id=3,
            )
            self.assertEqual(result, DigitReading("unknown", None, ("?",)))
        finally:
            near.close()
            distant.close()
            query.close()

    def test_distant_candidate_labels_are_unknown_not_conflicting(self):
        reader = DigitStripReader()
        frames = (_strip("1"), _strip("1", background=221, foreground=35),
                  _strip("8"), _strip("8", background=214, foreground=46))
        unseen = _checkerboard()
        try:
            for frame_id, (image, label) in enumerate(
                    zip(frames, ("1", "1", "8", "8")), start=1):
                reader.confirm(
                    image, (0, 0, 24, 32), label, count=1,
                    direction="left_to_right", frame_id=frame_id,
                )
            result = reader.read(
                unseen, (0, 0, 24, 32), count=1,
                direction="left_to_right", frame_id=5,
            )
            self.assertEqual(result, DigitReading("unknown", None, ("?",)))
        finally:
            for image in frames:
                image.close()
            unseen.close()

    def test_same_label_cells_that_disagree_in_one_frame_are_rejected_atomically(self):
        reader = DigitStripReader()
        image = _strip("18")
        try:
            with self.assertRaises(DigitStripError) as failure:
                reader.confirm(
                    image, (0, 0, 48, 32), "11", count=2,
                    direction="left_to_right", frame_id=1,
                )
            self.assertEqual(failure.exception.code, "digits")
            self.assertEqual(reader._confirmed_frame_count, 0)
            self.assertEqual(reader._stored_feature_count, 0)
        finally:
            image.close()

    def test_failed_multicell_confirmation_is_atomic(self):
        reader = DigitStripReader()
        blank_second_cell = _strip("1 ")
        valid = _strip("10")
        try:
            with self.assertRaises(DigitStripError) as failure:
                reader.confirm(
                    blank_second_cell, (0, 0, 48, 32), "10", count=2,
                    direction="left_to_right", frame_id=1,
                )
            self.assertEqual(failure.exception.code, "image")
            self.assertEqual(reader._confirmed_frame_count, 0)
            self.assertEqual(reader._stored_feature_count, 0)
            reader.confirm(valid, (0, 0, 48, 32), "10", count=2,
                           direction="left_to_right", frame_id=1)
            self.assertEqual(reader._confirmed_frame_count, 1)
            self.assertEqual(reader._stored_feature_count, 2)
        finally:
            blank_second_cell.close()
            valid.close()

    def test_right_to_left_keeps_the_user_declared_order(self):
        reader = DigitStripReader()
        first = _strip("314")
        second = _strip("314", background=219, foreground=37)
        try:
            for frame_id, image in ((1, first), (2, second)):
                reader.confirm(image, (0, 0, 72, 32), "413", count=3,
                               direction="right_to_left", frame_id=frame_id)
            result = reader.read(
                first, (0, 0, 72, 32), count=3,
                direction="right_to_left", frame_id=3,
            )
            self.assertEqual(result, DigitReading("known", "413", tuple("413")))
        finally:
            first.close()
            second.close()

    def test_region_outside_pixels_do_not_change_features(self):
        reader = DigitStripReader()
        region = (20, 8, 44, 40)
        frames = []
        for background in (235, 18, 220):
            image = Image.new("RGB", (80, 50), (background,) * 3)
            glyph = _strip("6", background=238, foreground=20)
            image.paste(glyph, (20, 8))
            glyph.close()
            frames.append(image)
        try:
            reader.confirm(frames[0], region, "6", count=1,
                           direction="left_to_right", frame_id=1)
            reader.confirm(frames[1], region, "6", count=1,
                           direction="left_to_right", frame_id=2)
            result = reader.read(
                frames[2], region, count=1,
                direction="left_to_right", frame_id=3,
            )
            self.assertEqual(result.value, "6")
        finally:
            for image in frames:
                image.close()

    def test_masks_intersecting_region_are_rejected_but_edge_touch_is_allowed(self):
        glyph = _strip("4")
        image = Image.new("RGB", (32, 32), (238, 238, 238))
        image.paste(glyph, (0, 0))
        glyph.close()
        reader = DigitStripReader()
        try:
            with self.assertRaises(DigitStripError) as overlap:
                reader.confirm(
                    image, (0, 0, 24, 32), "4", count=1,
                    direction="left_to_right", frame_id=1,
                    masks=((0, 0, 1, 32),),
                )
            self.assertEqual(overlap.exception.code, "masked")
            reader.confirm(
                image, (0, 0, 24, 32), "4", count=1,
                direction="left_to_right", frame_id=1,
                masks=((24, 0, 32, 32),),
            )
            self.assertEqual(reader._confirmed_frame_count, 1)
        finally:
            image.close()

    def test_settings_frame_and_image_errors_use_fixed_codes(self):
        reader = DigitStripReader()
        image = _strip("5")
        unsupported_mode = Image.new("L", (24, 32), 255)
        translucent = Image.new("RGBA", (24, 32), (255, 255, 255, 128))
        uneven = Image.new("RGB", (25, 32), (238, 238, 238))
        try:
            for kwargs, expected in (
                    ({"count": 0, "direction": "left_to_right", "frame_id": 1}, "settings"),
                    ({"count": True, "direction": "left_to_right", "frame_id": 1}, "settings"),
                    ({"count": 1, "direction": "up", "frame_id": 1}, "settings"),
                    ({"count": 1, "direction": "left_to_right", "frame_id": True}, "frame"),
                    ({"count": 1, "direction": "left_to_right", "frame_id": 0}, "frame"),
            ):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(DigitStripError) as failure:
                        reader.confirm(image, (0, 0, 24, 32), "5", **kwargs)
                    self.assertEqual(failure.exception.code, expected)
            for candidate in (unsupported_mode, translucent):
                with self.assertRaises(DigitStripError) as failure:
                    reader.confirm(candidate, (0, 0, 24, 32), "5", count=1,
                                   direction="left_to_right", frame_id=1)
                self.assertEqual(failure.exception.code, "image")
            with self.assertRaises(DigitStripError) as invalid_digits:
                reader.confirm(image, (0, 0, 24, 32), "５", count=1,
                               direction="left_to_right", frame_id=1)
            self.assertEqual(invalid_digits.exception.code, "digits")
            with self.assertRaises(DigitStripError) as uneven_error:
                reader.confirm(uneven, (0, 0, 25, 32), "55", count=2,
                               direction="left_to_right", frame_id=1)
            self.assertEqual(uneven_error.exception.code, "region")
        finally:
            image.close()
            unsupported_mode.close()
            translucent.close()
            uneven.close()

    def test_valid_setting_changes_require_clear(self):
        reader = DigitStripReader()
        image = _strip("2")
        try:
            reader.confirm(image, (0, 0, 24, 32), "2", count=1,
                           direction="left_to_right", frame_id=1)
            with self.assertRaises(DigitStripError) as changed:
                reader.read(
                    image, (0, 0, 24, 32), count=1,
                    direction="right_to_left", frame_id=2,
                )
            self.assertEqual(changed.exception.code, "settings")
            reader.clear()
            reader.confirm(image, (0, 0, 24, 32), "2", count=1,
                           direction="left_to_right", frame_id=1)
            self.assertEqual(reader._confirmed_frame_count, 1)
        finally:
            image.close()

    def test_geometry_and_capacity_boundaries_are_refused(self):
        reader = DigitStripReader()
        valid = _strip("3")
        too_wide = Image.new("RGB", (129, 16), (255, 255, 255))
        too_short = Image.new("RGB", (24, 7), (255, 255, 255))
        too_large = Image.new("RGB", (4097, 1), (255, 255, 255))
        uneven = Image.new("RGB", (25, 32), (255, 255, 255))
        try:
            invalid_calls = (
                (too_wide, (0, 0, 129, 16), 1, "region"),
                (too_short, (0, 0, 24, 7), 1, "region"),
                (valid, (0, 0, 25, 32), 1, "region"),
                (valid, (False, 0, 24, 32), 1, "region"),
                (too_large, (0, 0, 24, 1), 1, "image"),
                (uneven, (0, 0, 25, 32), 2, "region"),
            )
            for candidate, region, count, expected in invalid_calls:
                with self.subTest(region=region, expected=expected):
                    with self.assertRaises(DigitStripError) as failure:
                        reader.confirm(
                            candidate, region, "3", count=count,
                            direction="left_to_right", frame_id=1,
                        )
                    self.assertEqual(failure.exception.code, expected)
        finally:
            valid.close()
            too_wide.close()
            too_short.close()
            too_large.close()
            uneven.close()


if __name__ == "__main__":
    unittest.main()
