"""Offline synthetic checks for bounded local image summaries. OpenAI-Codex_beta_reading."""

from dataclasses import fields
from io import BytesIO
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.scope_reading import (
    FrameSummary,
    MAX_IMAGE_BYTES,
    PreparedImage,
    RegionChange,
    prepare_masked_png,
    summarize_frame_changes,
)

try:
    from PIL import Image, PngImagePlugin
except ImportError:
    Image = PngImagePlugin = None


@unittest.skipIf(Image is None, "Pixel checks require Pillow")
class ScopeReadingTests(unittest.TestCase):
    def prepare(self, image, **kwargs):
        return prepare_masked_png(image, mask_applied=True, **kwargs)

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
