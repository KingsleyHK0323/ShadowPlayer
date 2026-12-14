"""Offline synthetic checks for bounded local image summaries. OpenAI-Codex_beta_reading."""

from dataclasses import FrozenInstanceError, fields
from io import BytesIO
from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.scope_reading import (
    FrameSummary,
    MAX_IMAGE_BYTES,
    PreparedImage,
    RegionChange,
    ScopeMaskIntersectionError,
    ScopeReadingVerification,
    prepare_masked_png,
    summarize_frame_changes,
    verify_scope_reading,
)

try:
    from PIL import Image, PngImagePlugin
except ImportError:
    Image = PngImagePlugin = None


@unittest.skipIf(Image is None, "Pixel checks require Pillow")
class ScopeReadingTests(unittest.TestCase):
    def prepare(self, image, **kwargs):
        return prepare_masked_png(image, mask_applied=True, **kwargs)

    @staticmethod
    def text(text, bounds=(.1, .1, .2, .2), confidence=.9, value=None):
        return SimpleNamespace(
            text=text, language="en", confidence=confidence, bounds=bounds, value=value,
        )

    @staticmethod
    def event(name="status", meaning="visible status", bounds=(.1, .1, .2, .2),
              confidence=.9, order=0):
        return SimpleNamespace(
            name=name, meaning=meaning, confidence=confidence, bounds=bounds, order=order,
        )

    def test_empty_masks_preserve_the_unmasked_png_payload(self):
        image = Image.new("RGB", (11, 7), "#123456")
        implicit = self.prepare(image)
        explicit = self.prepare(image, masks=())
        self.assertEqual(explicit, implicit)
        image.close()

    def test_masks_are_applied_before_resize_and_reprojected_after_resize(self):
        image = Image.new("RGB", (128, 80), "white")
        rng = random.Random(20261214)
        image.putdata([
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(128 * 80)
        ])
        image.paste("red", (32, 16, 96, 64))
        original = image.tobytes()
        prepared = self.prepare(image, masks=((32, 16, 96, 64),), max_bytes=2048)
        self.assertTrue(prepared.resized)
        self.assertLessEqual(len(prepared.png_bytes), 2048)
        self.assertEqual(image.tobytes(), original)
        with Image.open(BytesIO(prepared.png_bytes)) as output:
            x0 = 32 * output.width // 128
            y0 = 16 * output.height // 80
            x1 = (96 * output.width + 127) // 128
            y1 = (64 * output.height + 79) // 80
            for y in range(y0, y1):
                for x in range(x0, x1):
                    self.assertEqual(output.getpixel((x, y)), (0, 0, 0, 255))
            self.assertNotEqual(output.getpixel((0, 0)), (0, 0, 0, 255))
        image.close()

    def test_rejects_invalid_fully_masked_and_resize_fully_masked_regions(self):
        image = Image.new("RGB", (8, 5), "white")
        for mask in ((0, 0, 0, 1), (-1, 0, 2, 2), (0, 0, 9, 5), (False, 0, 1, 1)):
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                self.prepare(image, masks=(mask,))
        with self.assertRaisesRegex(ValueError, "fully masked"):
            self.prepare(image, masks=((0, 0, 8, 5),))
        image.close()

        noisy = Image.new("RGB", (128, 128))
        rng = random.Random(12)
        noisy.putdata([
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(128 * 128)
        ])
        with self.assertRaisesRegex(ValueError, "fully masked"):
            self.prepare(noisy, masks=((0, 0, 127, 128),), max_bytes=128)
        noisy.close()

    def test_scope_boxes_project_to_both_sizes_and_use_half_open_outer_rounding(self):
        row = self.text("Score", bounds=(.1, .2, .2, .1), value=0)
        result = verify_scope_reading(
            (row,), (), source_size=(480, 300), png_size=(240, 150),
            masks=((144, 60, 160, 90),),
        )
        observation = result.observations[0]
        self.assertEqual(observation.source_box, (48, 60, 144, 90))
        self.assertEqual(observation.png_box, (24, 30, 72, 45))
        self.assertTrue(observation.adoptable)
        self.assertTrue(result.evidence_sufficient)

        subpixel_overlap = self.text("Score", bounds=(.1, .2, .2003125, .1))
        with self.assertRaises(ScopeMaskIntersectionError) as raised:
            verify_scope_reading(
                (subpixel_overlap,), (), source_size=(480, 300), png_size=(240, 150),
                masks=((144, 60, 160, 90),),
            )
        self.assertNotIn("Score", str(raised.exception))

    def test_scope_union_areas_account_for_overlapping_masks_and_observations(self):
        rows = (self.text("A", bounds=(.5, .5, .2, .2), value=0),)
        events = (self.event(bounds=(.6, .5, .2, .2)),)
        result = verify_scope_reading(
            rows, events, source_size=(10, 10), png_size=(5, 5),
            masks=((0, 0, 2, 2), (1, 1, 3, 3)),
        )
        self.assertEqual(result.mask_union_area_px, 7)
        self.assertEqual(result.visible_area_px, 93)
        self.assertEqual(result.observation_union_area_px, 6)
        self.assertEqual(result.unobserved_visible_area_px, 87)
        self.assertEqual(result.png_mask_union_area_px, 4)
        self.assertEqual(result.png_visible_area_px, 21)
        self.assertEqual(result.png_observation_union_area_px, 4)
        self.assertEqual(result.png_unobserved_visible_area_px, 17)
        self.assertEqual(tuple(item.kind for item in result.observations), ("text", "event"))
        with self.assertRaises(FrozenInstanceError):
            result.evidence_sufficient = False
        self.assertIsInstance(result, ScopeReadingVerification)

    def test_mask_intersection_in_any_resolution_rejects_the_entire_reply(self):
        rows = (self.text("Visible", bounds=(.1, .1, .3, .3)),)
        with self.assertRaises(ScopeMaskIntersectionError):
            verify_scope_reading(
                rows, (), source_size=(10, 10), png_size=(5, 5),
                masks=((2, 2, 3, 3),),
            )
        with self.assertRaisesRegex(ValueError, "fully masked"):
            verify_scope_reading(
                (), (), source_size=(4, 4), png_size=(1, 1),
                masks=((0, 0, 1, 4), (1, 0, 4, 4)),
            )

    def test_confidence_blank_content_and_zero_are_handled_explicitly(self):
        rows = (
            self.text("0", confidence=.75, value=0),
            self.text("\u200b", confidence=.99),
            self.text("Low", confidence=.749),
        )
        events = (self.event(name="\u200b", meaning="status", order=0),)
        result = verify_scope_reading(
            rows, events, source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(result.evidence_threshold, .75)
        self.assertTrue(result.observations[0].adoptable)
        self.assertIn("blank-content", result.observations[1].reasons)
        self.assertIn("low-confidence", result.observations[2].reasons)
        self.assertIn("blank-content", result.observations[3].reasons)
        self.assertTrue(result.evidence_sufficient)

        only_low = verify_scope_reading(
            (self.text("Low", confidence=.74),), (),
            source_size=(20, 20), png_size=(20, 20),
        )
        self.assertFalse(only_low.evidence_sufficient)

        invisible_values = (
            "\ufe0f", "\u034f", "\u2800", "\u3164", "\u115f", "\u1160", "\u17b4",
        )
        for invisible in invisible_values:
            with self.subTest(invisible=ord(invisible)):
                only_invisible = verify_scope_reading(
                    (self.text(invisible, confidence=.99),), (),
                    source_size=(20, 20), png_size=(20, 20),
                )
                self.assertFalse(only_invisible.observations[0].adoptable)
                self.assertIn("blank-content", only_invisible.observations[0].reasons)
                self.assertFalse(only_invisible.evidence_sufficient)

        visible_sequences = ("❤️", "Cafe\u0301", "繁體中文", "ภาษาไทย", "हिन्दी")
        for visible in visible_sequences:
            with self.subTest(visible=visible):
                result = verify_scope_reading(
                    (self.text(visible, confidence=.99),), (),
                    source_size=(20, 20), png_size=(20, 20),
                )
                self.assertTrue(result.observations[0].adoptable)

    def test_numeric_conflicts_require_same_normalized_field_and_near_same_position(self):
        same_bounds = (.1, .1, .2, .2)
        rows = (
            self.text("Score", bounds=same_bounds, value=12),
            self.text(" score ", bounds=same_bounds, value=12.0),
            self.text("SCORE", bounds=same_bounds, value="12"),
            self.text("Score", bounds=same_bounds, value=13),
            self.text("Lives", bounds=same_bounds, value=1),
        )
        result = verify_scope_reading(
            rows, (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(
            {(item.first_text_index, item.second_text_index) for item in result.conflicts},
            {(0, 3), (1, 3), (2, 3)},
        )
        self.assertFalse(result.evidence_sufficient)
        self.assertFalse(result.observations[0].adoptable)
        self.assertTrue(result.observations[4].adoptable)

        huge = verify_scope_reading(
            (
                self.text("Count", bounds=same_bounds, value=9007199254740993),
                self.text("count", bounds=same_bounds, value=9007199254740992),
            ), (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(len(huge.conflicts), 1)

        slight_overlap = verify_scope_reading(
            (
                self.text("Score", bounds=(.1, .1, .2, .2), value=12),
                self.text("score", bounds=(.12, .1, .2, .2), value=13),
            ), (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(slight_overlap.conflicts, ())

        normalized_labels = verify_scope_reading(
            (
                self.text("SCORE\tNOW", bounds=same_bounds, value=1),
                self.text("score now", bounds=same_bounds, value=2),
                self.text("Cafe\u0301", bounds=same_bounds, value=3),
                self.text("CAFÉ", bounds=same_bounds, value=4),
                self.text("SCOR\u200bE NOW", bounds=same_bounds, value=5),
                self.text("SCORE NOW", bounds=same_bounds, value=6),
            ), (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(
            {(item.first_text_index, item.second_text_index)
             for item in normalized_labels.conflicts},
            {(0, 1), (0, 4), (0, 5), (1, 4), (1, 5), (2, 3), (4, 5)},
        )

    def test_invalid_scope_shapes_fail_without_echoing_response_text(self):
        secret = "synthetic-private-text"
        with self.assertRaises(ValueError) as raised:
            verify_scope_reading(
                (self.text(secret, bounds=(.9, .9, .2, .2)),), (),
                source_size=(10, 10), png_size=(10, 10),
            )
        self.assertNotIn(secret, str(raised.exception))
        with self.assertRaises(ValueError):
            verify_scope_reading((), (), source_size=(0, 10), png_size=(10, 10))
        with self.assertRaises(ValueError):
            verify_scope_reading((), (), source_size=(10, 10), png_size=(10, 10),
                                 masks=((0, 0, 2, 2),) * 65)

    def test_png_preparation_requires_mask_attestation(self):
        image = Image.new("RGB", (4, 3), "#123456")
        with self.assertRaises(PermissionError):
            prepare_masked_png(image, mask_applied=False)
        prepared = self.prepare(image)
        self.assertLessEqual(len(prepared.png_bytes), MAX_IMAGE_BYTES)
        image.close()

    def test_rejects_missing_and_zero_dimension_images(self):
        with self.assertRaisesRegex(ValueError, "image frame"):
            self.prepare(None)
        empty = Image.new("RGB", (1, 1))
        empty._size = (0, 0)
        with self.assertRaisesRegex(ValueError, "non-zero"):
            self.prepare(empty)
        empty.close()

    def test_rejects_dimension_and_pixel_limits(self):
        image = Image.new("RGB", (4, 2), "black")
        with self.assertRaisesRegex(ValueError, "maximum dimension"):
            self.prepare(image, max_dimension=3)
        with self.assertRaisesRegex(ValueError, "maximum pixel count"):
            self.prepare(image, max_pixels=7)
        image.close()

    def test_png_payload_is_bounded_and_downscaled_without_stretching(self):
        image = Image.new("RGB", (128, 80))
        rng = random.Random(20261213)
        image.putdata([
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(128 * 80)
        ])
        original = image.tobytes()
        prepared = self.prepare(image, max_bytes=2048)
        self.assertLessEqual(len(prepared.png_bytes), 2048)
        self.assertTrue(prepared.resized)
        self.assertEqual((prepared.source_width, prepared.source_height), (128, 80))
        self.assertAlmostEqual(prepared.width / prepared.height, 128 / 80, delta=.02)
        self.assertEqual(image.tobytes(), original)
        image.close()

    def test_rejects_png_budget_smaller_than_minimum_encoding(self):
        image = Image.new("RGB", (1, 1), "black")
        with self.assertRaisesRegex(ValueError, "cannot fit"):
            self.prepare(image, max_bytes=1)
        image.close()

    def test_png_strips_metadata_and_transparent_hidden_rgb(self):
        source = Image.new("RGBA", (3, 2), (10, 20, 30, 255))
        source.putpixel((0, 0), (255, 1, 200, 0))
        exif = Image.Exif()
        exif[270] = "synthetic private description"
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "synthetic private text")
        encoded = BytesIO()
        source.save(
            encoded, format="PNG", exif=exif, icc_profile=b"synthetic-profile",
            pnginfo=info,
        )
        opened = Image.open(BytesIO(encoded.getvalue()))
        self.assertTrue({"exif", "icc_profile", "Comment"}.issubset(opened.info))
        prepared = self.prepare(opened)
        sanitized = Image.open(BytesIO(prepared.png_bytes))
        self.assertEqual(sanitized.info, {})
        self.assertEqual(sanitized.getexif(), {})
        self.assertEqual(sanitized.getpixel((0, 0)), (0, 0, 0, 0))
        sanitized.close()
        opened.close()
        source.close()

    def test_first_frame_is_unbaselined_not_reported_as_static(self):
        frame = Image.new("RGB", (13, 7), "white")
        summary = summarize_frame_changes(None, frame)
        self.assertEqual(summary, FrameSummary(13, 7, False, 7, 8, None, None, ()))
        frame.close()

    def test_rejects_changed_dimensions_between_frames(self):
        before = Image.new("RGB", (8, 6), "black")
        after = Image.new("RGB", (9, 6), "black")
        with self.assertRaisesRegex(ValueError, "dimensions must match"):
            summarize_frame_changes(before, after)
        before.close()
        after.close()

    def test_local_sentinel_change_reports_only_its_grid_cell(self):
        before = Image.new("RGB", (16, 16), "black")
        after = before.copy()
        for y in range(4, 6):
            for x in range(8, 10):
                after.putpixel((x, y), (255, 255, 255))
        summary = summarize_frame_changes(
            before, after, grid_rows=4, grid_columns=4, threshold=0,
        )
        self.assertEqual(summary.baseline_available, True)
        self.assertAlmostEqual(summary.changed_ratio, 4 / 256)
        self.assertAlmostEqual(summary.mean_intensity, 4 / 256)
        self.assertEqual(len(summary.regions), 1)
        region = summary.regions[0]
        self.assertEqual(region, RegionChange(1, 2, 8, 4, 12, 8, .25, .25))
        self.assertEqual(
            {field.name for field in fields(FrameSummary)},
            {"width", "height", "baseline_available", "grid_rows", "grid_columns",
             "changed_ratio", "mean_intensity", "regions"},
        )
        self.assertEqual(
            {field.name for field in fields(RegionChange)},
            {"row", "column", "x0", "y0", "x1", "y1", "changed_ratio", "mean_intensity"},
        )
        before.close()
        after.close()

    def test_edge_cells_cover_non_divisible_multiple_resolutions(self):
        before = Image.new("RGB", (37, 19), "black")
        after = before.copy()
        after.putpixel((36, 18), (255, 255, 255))
        summary = summarize_frame_changes(
            before, after, grid_rows=3, grid_columns=4, threshold=0,
        )
        self.assertEqual(
            summary.regions,
            (RegionChange(2, 3, 27, 12, 37, 19, 1 / 70, 1 / 70),),
        )
        self.assertAlmostEqual(summary.changed_ratio, 1 / (37 * 19))
        before.close()
        after.close()

    def test_transparent_hidden_rgb_does_not_count_as_a_visible_change(self):
        before = Image.new("RGBA", (3, 2), (0, 0, 0, 0))
        after = before.copy()
        before.putpixel((1, 1), (255, 0, 0, 0))
        after.putpixel((1, 1), (0, 255, 255, 0))
        summary = summarize_frame_changes(before, after, grid_rows=2, grid_columns=3)
        self.assertEqual(summary.changed_ratio, 0.0)
        self.assertEqual(summary.mean_intensity, 0.0)
        self.assertEqual(summary.regions, ())
        before.close()
        after.close()

    def test_changed_output_has_no_paths_or_pixel_payload(self):
        before = Image.new("RGB", (2, 2), "black")
        after = Image.new("RGB", (2, 2), "white")
        summary = summarize_frame_changes(before, after, grid_rows=1, grid_columns=1)
        serialized_fields = repr(summary)
        self.assertNotIn("sentinel", serialized_fields)
        self.assertNotIn("path", serialized_fields.lower())
        self.assertNotIn("png_bytes", serialized_fields)
        before.close()
        after.close()


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_beta_vision_bounds
