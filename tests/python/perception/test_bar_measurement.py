"""Offline tests for explicit color-bar sampling and measurement.

OpenAI-Codex_ml_practice
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.perception.bar_measurement import (  # noqa: E402
    BarRefusal,
    Calibration,
    Measurement,
    Sample,
    calibrate,
    measure,
    sample_bar,
)


FILL = (222, 55, 36)
BACKGROUND = (17, 45, 209)
OUTSIDE = (30, 210, 60)
AMBIGUOUS = (119, 50, 122)
DIRECTIONS = (
    "left_to_right",
    "right_to_left",
    "top_to_bottom",
    "bottom_to_top",
)


def make_bar(
    direction: str = "left_to_right",
    fills: tuple[int, ...] | None = None,
    *,
    axis_length: int = 24,
    short_length: int = 4,
    origin: tuple[int, int] = (6, 7),
    mode: str = "RGB",
    ambiguous: tuple[tuple[int, int], ...] = (),
    overrides: dict[tuple[int, int], tuple[int, int, int]] | None = None,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Render a synthetic bar with a sentinel-colored surrounding field."""
    if fills is None:
        fills = (axis_length // 2,) * short_length
    if len(fills) != short_length:
        raise ValueError("One fill boundary is required per scan line")
    if direction in ("left_to_right", "right_to_left"):
        width, height = axis_length, short_length
    else:
        width, height = short_length, axis_length
    x0, y0 = origin
    region = (x0, y0, x0 + width, y0 + height)

    outside = OUTSIDE + (255,) if mode == "RGBA" else OUTSIDE
    image = Image.new(mode, (x0 + width + 8, y0 + height + 8), outside)
    pixels = image.load()
    for line in range(short_length):
        for position in range(axis_length):
            if direction == "left_to_right":
                x, y = x0 + position, y0 + line
            elif direction == "right_to_left":
                x, y = x0 + axis_length - 1 - position, y0 + line
            elif direction == "top_to_bottom":
                x, y = x0 + line, y0 + position
            else:
                x, y = x0 + line, y0 + axis_length - 1 - position

            if (line, position) in ambiguous:
                color = AMBIGUOUS
            elif overrides is not None and (line, position) in overrides:
                color = overrides[(line, position)]
            else:
                color = FILL if position < fills[line] else BACKGROUND
            pixels[x, y] = color + (255,) if mode == "RGBA" else color
    return image, region


class BarMeasurementTests(unittest.TestCase):
    def add_bar(self, *args: object, **kwargs: object) -> tuple[Image.Image, tuple[int, int, int, int]]:
        image, region = make_bar(*args, **kwargs)
        self.addCleanup(image.close)
        return image, region

    def calibration(self, direction: str = "left_to_right") -> tuple[Image.Image, tuple[int, int, int, int], Calibration]:
        image, region = self.add_bar(direction)
        result = calibrate(image, region, direction, roles_confirmed=True)
        return image, region, result

    def refusal(self, expected: str, function: object, *args: object, **kwargs: object) -> None:
        with self.assertRaises(BarRefusal) as caught:
            function(*args, **kwargs)  # type: ignore[operator]
        self.assertEqual(caught.exception.code, expected)

    def test_all_directions_and_odd_lengths_use_selected_region(self) -> None:
        for direction in DIRECTIONS:
            with self.subTest(direction=direction):
                image, region = self.add_bar(
                    direction,
                    (13,) * 5,
                    axis_length=25,
                    short_length=5,
                )
                before = image.tobytes()
                sampled = sample_bar(image, region, direction)
                calibrated = calibrate(image, region, direction, roles_confirmed=True)
                measured = measure(image, calibrated, region)
                self.assertEqual(sampled.preview.filled_pixels, 13)
                self.assertEqual(measured.filled_pixels, 13)
                self.assertEqual(measured.axis_length, 25)
                self.assertEqual(sampled.axis_length, 25)
                self.assertEqual(sampled.short_length, 5)
                self.assertEqual(sampled.fill_rgb, FILL)
                self.assertEqual(sampled.background_rgb, BACKGROUND)
                self.assertIsInstance(sampled.preview, Measurement)
                self.assertEqual(image.tobytes(), before)

    def test_records_are_immutable_numeric_and_image_free(self) -> None:
        image, region, calibrated = self.calibration()
        sampled = sample_bar(image, region, "left_to_right")
        result = measure(image, calibrated, region)
        for record in (sampled, calibrated, result):
            self.assertFalse(hasattr(record, "image"))
            self.assertFalse(hasattr(record, "pixels"))
        self.assertIsInstance(sampled, Sample)
        self.assertIsInstance(calibrated, Calibration)
        self.assertIsInstance(result, Measurement)
        with self.assertRaises(FrozenInstanceError):
            calibrated.region = (0, 0, 1, 1)  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            result.ratio = 0.0  # type: ignore[misc]

    def test_initial_sample_and_calibration_require_two_roles_and_partial_fill(self) -> None:
        for filled in (0, 24):
            with self.subTest(filled=filled):
                image, region = self.add_bar(fills=(filled,) * 4)
                with self.assertRaises(BarRefusal):
                    sample_bar(image, region, "left_to_right")
                with self.assertRaises(BarRefusal):
                    calibrate(image, region, "left_to_right", roles_confirmed=True)

    def test_roles_must_be_explicit_boolean_true(self) -> None:
        image, region = self.add_bar()
        for value in (False, 1, "true"):
            with self.subTest(value=value):
                self.refusal(
                    "color_roles_not_confirmed",
                    calibrate,
                    image,
                    region,
                    "left_to_right",
                    roles_confirmed=value,
                )

    def test_sample_and_unsealed_calibration_cannot_authorize_measurement(self) -> None:
        image, region = self.add_bar()
        sampled = sample_bar(image, region, "left_to_right")
        self.refusal("invalid_calibration", measure, image, sampled, region)
        fake = Calibration(
            "shadowplayer-explicit-bar-measurement/1",
            region,
            "left_to_right",
            24,
            4,
            FILL,
            BACKGROUND,
            True,
            sampled.preview,
        )
        self.refusal("invalid_calibration", measure, image, fake, region)

    def test_calibration_tampering_is_rejected(self) -> None:
        mutations = (
            ("region", (0, 0, 24, 4)),
            ("direction", "right_to_left"),
            ("fill_rgb", (1, 2, 3)),
            ("roles_confirmed", False),
            ("preview", Measurement(11, 24, 11 / 24, 1.0, 1.0, 0, 0)),
        )
        for field, value in mutations:
            with self.subTest(field=field):
                image, region = self.add_bar()
                calibrated = calibrate(image, region, "left_to_right", roles_confirmed=True)
                object.__setattr__(calibrated, field, value)
                self.refusal("invalid_calibration", measure, image, calibrated, region)

    def test_region_change_is_rejected_even_with_same_dimensions(self) -> None:
        image, region, calibrated = self.calibration()
        shifted = (region[0] + 1, region[1], region[2] + 1, region[3])
        self.refusal("selected_region_changed", measure, image, calibrated, shifted)

    def test_empty_and_full_frames_are_valid_after_partial_calibration(self) -> None:
        _, region, calibrated = self.calibration()
        empty, _ = self.add_bar(fills=(0,) * 4)
        full, _ = self.add_bar(fills=(24,) * 4)
        self.assertEqual(measure(empty, calibrated, region).filled_pixels, 0)
        self.assertEqual(measure(full, calibrated, region).filled_pixels, 24)

    def test_single_pixel_changes_and_ratios_are_exact(self) -> None:
        _, region, calibrated = self.calibration()
        for filled in (1, 23):
            with self.subTest(filled=filled):
                frame, _ = self.add_bar(fills=(filled,) * 4)
                measured = measure(frame, calibrated, region)
                self.assertEqual(measured.filled_pixels, filled)
                self.assertEqual(measured.ratio, filled / 24)
                self.assertEqual(measured.clear_pixel_ratio, 1.0)
                self.assertEqual(measured.consistent_line_ratio, 1.0)

    def test_endpoint_contradictions_are_not_reported_as_empty_or_full(self) -> None:
        _, region, calibrated = self.calibration()
        partial_empty = (1, 0, 0, 0)
        partial_full = (24, 24, 24, 23)
        for fills in (partial_empty, partial_full):
            with self.subTest(fills=fills):
                frame, _ = self.add_bar(fills=fills)
                self.refusal("endpoint_contradiction", measure, frame, calibrated, region)

    def test_masks_are_half_open_validated_and_adjacent_masks_are_allowed(self) -> None:
        image, region = self.add_bar()
        x0, y0, _, y1 = region
        adjacent = (x0 - 2, y0, x0, y1)
        self.assertEqual(sample_bar(image, region, "left_to_right", masks=(adjacent,)).axis_length, 24)
        self.assertEqual(
            sample_bar(image, region, "left_to_right", masks=(adjacent,) * 64).axis_length,
            24,
        )
        self.refusal(
            "mask_intersection", sample_bar, image, region, "left_to_right",
            masks=((x0 - 1, y0, x0 + 1, y1),),
        )
        self.refusal(
            "invalid_masks", sample_bar, image, region, "left_to_right",
            masks=((x0 - 2, y0, x0, y1), (0, 0, image.width + 1, 1)),
        )
        self.refusal(
            "invalid_masks", sample_bar, image, region, "left_to_right",
            masks=tuple((0, 0, 1, 1) for _ in range(65)),
        )

    def test_measure_rechecks_masks(self) -> None:
        image, region, calibrated = self.calibration()
        x0, y0, _, y1 = region
        self.refusal(
            "mask_intersection", measure, image, calibrated, region,
            masks=((x0, y0, x0 + 1, y1),),
        )

    def test_geometry_limits_and_exact_boundary_cases(self) -> None:
        minimum, region = self.add_bar(axis_length=24, short_length=4)
        self.assertEqual(sample_bar(minimum, region, "left_to_right").axis_length, 24)

        too_short, bad_region = self.add_bar(axis_length=23, short_length=4)
        self.refusal("axis_length_out_of_range", sample_bar, too_short, bad_region, "left_to_right")

        bad_ratio, bad_region = self.add_bar(axis_length=24, short_length=9)
        self.refusal("aspect_ratio_below_minimum", sample_bar, bad_ratio, bad_region, "left_to_right")

        too_wide, bad_region = self.add_bar(axis_length=387, short_length=129)
        self.refusal("short_dimension_out_of_range", sample_bar, too_wide, bad_region, "left_to_right")

        max_area, bad_region = self.add_bar(axis_length=2048, short_length=32)
        self.assertEqual(sample_bar(max_area, bad_region, "left_to_right").axis_length, 2048)

        over_area, bad_region = self.add_bar(axis_length=2048, short_length=33)
        self.refusal("region_pixel_limit_exceeded", sample_bar, over_area, bad_region, "left_to_right")

    def test_low_contrast_and_unsupported_modes_are_rejected(self) -> None:
        low_contrast, region = make_bar()
        self.addCleanup(low_contrast.close)
        for y in range(region[1], region[3]):
            for x in range(region[0], region[2]):
                local_position = x - region[0]
                low_contrast.putpixel((x, y), (60, 65, 70) if local_position < 12 else (115, 110, 105))
        self.refusal("calibration_contrast_below_minimum", sample_bar, low_contrast, region, "left_to_right")

        gray = Image.new("L", (40, 20), 128)
        self.addCleanup(gray.close)
        self.refusal("unsupported_image_mode", sample_bar, gray, (6, 7, 30, 11), "left_to_right")

    def test_unstable_endpoint_anchor_is_rejected(self) -> None:
        image, region = self.add_bar()
        for line in range(4):
            image.putpixel((region[0], region[1] + line), (250, 250, 250))
        self.refusal("calibration_endpoint_not_flat", sample_bar, image, region, "left_to_right")

    def test_transparent_rgba_pixels_are_rejected(self) -> None:
        rgb, region = make_bar()
        self.addCleanup(rgb.close)
        rgba = rgb.convert("RGBA")
        self.addCleanup(rgba.close)
        rgba.putpixel((0, 0), OUTSIDE + (0,))
        self.assertEqual(sample_bar(rgba, region, "left_to_right").preview.filled_pixels, 12)
        rgba.putpixel((region[0] + 5, region[1]), FILL + (254,))
        self.refusal("transparent_pixels", sample_bar, rgba, region, "left_to_right")

    def test_input_boxes_and_directions_are_strict(self) -> None:
        image, region = self.add_bar()
        self.refusal("invalid_direction", sample_bar, image, region, "diagonal")
        self.refusal("invalid_region", sample_bar, image, list(region), "left_to_right")
        self.refusal("invalid_region", sample_bar, image, (1, 1, 1, 5), "left_to_right")
        self.refusal("region_out_of_bounds", sample_bar, image, (0, 0, image.width + 1, 4), "left_to_right")
        self.refusal("invalid_masks", sample_bar, image, region, "left_to_right", masks=None)

    def test_nonmonotone_rows_and_large_boundary_spread_are_rejected(self) -> None:
        _, region, calibrated = self.calibration()
        nonmonotone, _ = self.add_bar(
            overrides={(0, 20): FILL},
        )
        self.refusal("non_monotone_or_reversed", measure, nonmonotone, calibrated, region)

        spread, _ = self.add_bar(fills=(12, 12, 12, 15))
        self.refusal("boundary_spread_exceeded", measure, spread, calibrated, region)

    def test_boundary_ambiguity_is_bounded_and_not_allowed_interior(self) -> None:
        _, region, calibrated = self.calibration()
        accepted, _ = self.add_bar(ambiguous=((0, 12), (0, 13)))
        self.assertEqual(measure(accepted, calibrated, region).filled_pixels, 12)

        excessive, _ = self.add_bar(ambiguous=((0, 12), (0, 13), (0, 14)))
        self.refusal("boundary_ambiguity_exceeded", measure, excessive, calibrated, region)

        interior, _ = self.add_bar(ambiguous=((0, 5),))
        self.refusal("ambiguity_away_from_boundary", measure, interior, calibrated, region)

    def test_quality_thresholds_accept_exact_ninety_and_ninety_five_percent(self) -> None:
        threshold_image, threshold_region = self.add_bar(
            fills=(15,) * 4,
            axis_length=30,
        )
        threshold_calibration = calibrate(
            threshold_image,
            threshold_region,
            "left_to_right",
            roles_confirmed=True,
        )
        clear_edge, _ = self.add_bar(
            fills=(15,) * 4,
            axis_length=30,
            ambiguous=((0, 15), (0, 16), (1, 15), (2, 15), (3, 15), (3, 16)),
        )
        clear_result = measure(clear_edge, threshold_calibration, threshold_region)
        self.assertEqual(clear_result.clear_pixel_ratio, 0.95)

        below_clear, _ = self.add_bar(
            fills=(15,) * 4,
            axis_length=30,
            ambiguous=(
                (0, 15), (0, 16), (1, 15), (1, 16),
                (2, 15), (2, 16), (3, 15),
            ),
        )
        self.refusal(
            "insufficient_clear_pixels",
            measure,
            below_clear,
            threshold_calibration,
            threshold_region,
        )

        line_region_image, line_region = self.add_bar(
            fills=(15,) * 10,
            axis_length=30,
            short_length=10,
        )
        line_calibration = calibrate(
            line_region_image,
            line_region,
            "left_to_right",
            roles_confirmed=True,
        )
        one_unclear_line, _ = self.add_bar(
            fills=(15,) * 10,
            axis_length=30,
            short_length=10,
            ambiguous=((0, 15), (0, 16), (0, 17)),
        )
        line_result = measure(one_unclear_line, line_calibration, line_region)
        self.assertEqual(line_result.consistent_line_ratio, 0.9)

    def test_temporaries_are_closed_on_success_and_crop_failure(self) -> None:
        image, region = self.add_bar(mode="RGBA")
        original_crop = Image.Image.crop
        original_getchannel = Image.Image.getchannel
        original_close = Image.Image.close
        created_crops: list[Image.Image] = []
        created_channels: list[Image.Image] = []
        closed_ids: set[int] = set()

        def tracking_crop(source: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
            result = original_crop(source, box)
            created_crops.append(result)
            return result

        def tracking_channel(source: Image.Image, channel: int | str) -> Image.Image:
            result = original_getchannel(source, channel)
            created_channels.append(result)
            return result

        def tracking_close(image_to_close: Image.Image) -> None:
            closed_ids.add(id(image_to_close))
            original_close(image_to_close)

        with patch.object(Image.Image, "crop", tracking_crop), patch.object(
            Image.Image, "getchannel", tracking_channel,
        ), patch.object(Image.Image, "close", tracking_close):
            sample_bar(image, region, "left_to_right")
        self.assertTrue(created_crops)
        self.assertTrue(created_channels)
        self.assertTrue(
            all(id(temporary) in closed_ids for temporary in (*created_crops, *created_channels)),
            repr([(temporary.mode, temporary.size, id(temporary) in closed_ids)
                  for temporary in (*created_crops, *created_channels)]),
        )

        second_image, second_region = self.add_bar()
        original_crop = Image.Image.crop
        failed_crops: list[Image.Image] = []
        call_count = 0
        closed_ids = set()

        def fail_third_crop(source: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
            nonlocal call_count
            call_count += 1
            if call_count == 3:
                raise RuntimeError("synthetic end crop failure")
            result = original_crop(source, box)
            failed_crops.append(result)
            return result

        def tracking_close(image_to_close: Image.Image) -> None:
            closed_ids.add(id(image_to_close))
            original_close(image_to_close)

        with patch.object(Image.Image, "crop", fail_third_crop), patch.object(
            Image.Image, "close", tracking_close,
        ):
            with self.assertRaisesRegex(RuntimeError, "synthetic end crop failure"):
                sample_bar(second_image, second_region, "left_to_right")
        self.assertEqual(len(failed_crops), 2)
        self.assertTrue(all(id(temporary) in closed_ids for temporary in failed_crops))

    def test_rgb_temporary_is_closed_when_direction_transform_fails(self) -> None:
        image, region = self.add_bar()
        copied: list[Image.Image] = []
        closed_ids: set[int] = set()
        original_copy = Image.Image.copy
        original_close = Image.Image.close

        def tracking_copy(source: Image.Image) -> Image.Image:
            result = original_copy(source)
            copied.append(result)
            return result

        def tracking_close(image_to_close: Image.Image) -> None:
            closed_ids.add(id(image_to_close))
            original_close(image_to_close)

        with patch.object(Image.Image, "copy", tracking_copy), patch.object(
            Image.Image, "transpose", side_effect=RuntimeError("synthetic transpose failure"),
        ), patch.object(Image.Image, "close", tracking_close):
            with self.assertRaisesRegex(RuntimeError, "synthetic transpose failure"):
                sample_bar(image, region, "right_to_left")
        self.assertEqual(len(copied), 1)
        self.assertIn(id(copied[0]), closed_ids)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
