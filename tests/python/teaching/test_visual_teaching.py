"""Offline synthetic tests for human-confirmed visual teaching. OpenAI-Codex_beta_scope_qa."""

from contextlib import closing, nullcontext
from dataclasses import replace
from pathlib import Path
import math
import sys
import unittest
import warnings
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.teaching.visual_teaching import (
    FEATURE_SCHEMA,
    LUMA_VALUE_COUNT,
    CHROMA_VALUE_COUNT,
    MAX_IDENTIFIER,
    MAX_BEST_TO_SECOND_RATIO,
    MAX_EXAMPLES,
    MAX_SERIALIZED_BYTES,
    MODEL_SCHEMA,
    VisualExample,
    VisualFeature,
    VisualTeachingModel,
    _feature_distance,
    _flattened_pixels,
    _shape_consistent,
    extract_masked_region_feature,
    visual_examples_from_dict,
    visual_examples_to_dict,
    visual_regions_match,
)

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None


@unittest.skipIf(Image is None, "Synthetic visual tests require Pillow")
class VisualFeatureTests(unittest.TestCase):
    REGION = (0.2, 0.1, 0.6, 0.7)

    def icon(self, color=(210, 25, 25), size=64, background=(20, 20, 20), shape="eight"):
        image = Image.new("RGB", (size, size), background)
        draw = ImageDraw.Draw(image)
        scale = size / 64
        def box(bounds):
            x0, y0, x1, y1 = bounds
            return tuple(round(value * scale) for value in (x0, y0, x1, y1))
        if shape == "eight":
            bars = (
                (13, 10, 51, 18), (10, 13, 18, 30), (46, 13, 54, 30),
                (13, 28, 51, 36), (10, 34, 18, 51), (46, 34, 54, 51),
                (13, 48, 51, 56),
            )
            for bounds in bars:
                draw.rectangle(box(bounds), fill=color)
        elif shape == "cross":
            draw.rectangle(box((10, 27, 54, 37)), fill=color)
            draw.rectangle(box((27, 10, 37, 54)), fill=color)
        elif shape == "bar":
            draw.rectangle(box((9, 15, 55, 49)), outline=color, width=max(1, round(4 * scale)))
            draw.rectangle(box((13, 19, 13 + round(34 * scale), 45)), fill=color)
        return image

    def feature(self, image):
        return extract_masked_region_feature(image, mask_applied=True)

    # OpenAI-Codex_SourceCode01
    def test_feature_preserves_pixel_order_without_deprecated_reads(self):
        dark_then_light = (32,) * 12 + (224,) * 12
        pixels = bytes(dark_then_light * 8 + dark_then_light[::-1] * 8)
        guard = (
            patch.object(Image.Image, "getdata", side_effect=AssertionError("Deprecated pixel read"))
            if hasattr(Image.Image, "get_flattened_data") else nullcontext()
        )
        with (
            closing(Image.frombytes("L", (24, 16), pixels)) as image,
            warnings.catch_warnings(record=True) as reported,
            guard,
        ):
            feature = self.feature(image)

        dark_then_light_grid = (86,) * 12 + (170,) * 12
        self.assertEqual(feature.luma_grid, dark_then_light_grid * 8 + dark_then_light_grid[::-1] * 8)
        self.assertEqual(feature.chroma_grid, (85, 85) * (CHROMA_VALUE_COUNT // 2))
        self.assertEqual(feature.mean_luminance_q255, 128)
        self.assertEqual(feature.contrast_q255, 96)
        self.assertFalse(any(issubclass(item.category, DeprecationWarning) for item in reported))

    def test_pixel_reader_keeps_the_legacy_sequence_without_copying_it(self):
        pixels = [(9, 1, 3), (0, 8, 2)]

        class LegacyImage:
            def getdata(self):
                return pixels

        self.assertIs(_flattened_pixels(LegacyImage()), pixels)

    def test_photometric_change_and_two_x_scale_keep_spatial_pattern_close(self):
        base_image = self.icon()
        bright_image = base_image.point(lambda value: min(255, round(value * 1.35)))
        scaled_image = base_image.resize((128, 128), Image.Resampling.NEAREST)
        before = base_image.tobytes()
        base = self.feature(base_image)
        bright = self.feature(bright_image)
        scaled = self.feature(scaled_image)

        self.assertLess(_feature_distance(base, bright), 0.08)
        self.assertLess(_feature_distance(base, scaled), 0.08)
        self.assertEqual(base_image.tobytes(), before)
        self.assertEqual(len(base.luma_grid), LUMA_VALUE_COUNT)
        self.assertEqual(len(base.chroma_grid), CHROMA_VALUE_COUNT)
        self.assertIsInstance(base.pillow_version, str)
        self.assertLessEqual(len(base.pillow_version), 64)
        self.assertEqual(base.aspect_ratio_milli, 1000)
        self.assertNotIn("image", repr(base.to_dict()).lower())
        base_image.close()
        bright_image.close()
        scaled_image.close()

    def test_same_shape_different_hue_remains_distinguishable(self):
        red_image = self.icon((220, 25, 25))
        blue_image = self.icon((25, 90, 220))
        red = self.feature(red_image)
        blue = self.feature(blue_image)

        self.assertGreater(_feature_distance(red, blue), 0.03)
        red_image.close()
        blue_image.close()

    def test_alpha_hidden_rgb_does_not_change_feature(self):
        visible = self.icon((190, 35, 35)).convert("RGBA")
        changed_hidden = visible.copy()
        visible.putpixel((0, 0), (255, 0, 0, 0))
        changed_hidden.putpixel((0, 0), (0, 255, 255, 0))

        self.assertEqual(self.feature(visible), self.feature(changed_hidden))
        visible.close()
        changed_hidden.close()

    def test_attestation_dimensions_brightness_and_information_are_bounded(self):
        valid = self.icon()
        with self.assertRaises(PermissionError):
            extract_masked_region_feature(valid, mask_applied=False)
        with self.assertRaises(ValueError):
            extract_masked_region_feature(valid, mask_applied=True, max_dimension=1025)
        with self.assertRaisesRegex(ValueError, "max_pixels"):
            extract_masked_region_feature(valid, mask_applied=True, max_pixels=1024)

        too_small = Image.new("RGB", (15, 64), "black")
        too_wide = Image.new("RGB", (257, 16), "black")
        uniform = Image.new("RGB", (64, 64), (120, 120, 120))
        too_dark = Image.new("RGB", (64, 64), "black")
        ImageDraw.Draw(too_dark).rectangle((10, 10, 11, 11), fill="white")
        too_bright = Image.new("RGB", (64, 64), "white")
        ImageDraw.Draw(too_bright).rectangle((10, 10, 11, 11), fill="black")
        for image in (too_small, too_wide, uniform, too_dark, too_bright):
            with self.subTest(size=image.size), self.assertRaises(ValueError):
                self.feature(image)
            image.close()
        valid.close()

    def test_feature_serialization_is_versioned_numeric_and_strict(self):
        image = self.icon()
        feature = self.feature(image)
        document = feature.to_dict()

        self.assertEqual(document["schema"], FEATURE_SCHEMA)
        self.assertEqual(VisualFeature.from_dict(document), feature)
        invalid = dict(document, unexpected="ignored fields are forbidden")
        with self.assertRaisesRegex(ValueError, "fields"):
            VisualFeature.from_dict(invalid)
        invalid = dict(document, schema="future/99")
        with self.assertRaisesRegex(ValueError, "schema"):
            VisualFeature.from_dict(invalid)
        invalid = dict(document, luma_grid=[True] + document["luma_grid"][1:])
        with self.assertRaisesRegex(ValueError, "integer"):
            VisualFeature.from_dict(invalid)
        old_version = dict(document, pillow_version="1.2.3")
        self.assertEqual(VisualFeature.from_dict(old_version).pillow_version, "1.2.3")
        invalid_version = dict(document, pillow_version="1.2.3/secret")
        with self.assertRaisesRegex(ValueError, "pillow_version"):
            VisualFeature.from_dict(invalid_version)
        image.close()


@unittest.skipIf(Image is None, "Synthetic visual tests require Pillow")
class VisualModelTests(unittest.TestCase):
    REGION = (0.2, 0.1, 0.6, 0.7)

    def icon(self, color=(210, 25, 25), shape="eight"):
        image = Image.new("RGB", (64, 64), (20, 20, 20))
        draw = ImageDraw.Draw(image)
        if shape == "eight":
            for bounds in (
                (13, 10, 51, 18), (10, 13, 18, 30), (46, 13, 54, 30),
                (13, 28, 51, 36), (10, 34, 18, 51), (46, 34, 54, 51),
                (13, 48, 51, 56),
            ):
                draw.rectangle(bounds, fill=color)
        elif shape == "cross":
            draw.rectangle((10, 27, 54, 37), fill=color)
            draw.rectangle((27, 10, 37, 54), fill=color)
        elif shape == "bar":
            draw.rectangle((9, 15, 55, 49), outline=color, width=4)
            draw.rectangle((13, 19, 47, 45), fill=color)
        return image

    def feature(self, image):
        return extract_masked_region_feature(image, mask_applied=True)

    def make_examples(self, red, blue):
        return [
            VisualExample(1, red, 1, "警告", 0, 1, 0.4, self.REGION, "keyboard"),
            VisualExample(2, red, 1, "警告", 100, 1, 0.6, self.REGION, "mouse"),
            VisualExample(3, red, 1, "警告", 200, 1, None, self.REGION, "no_action"),
            VisualExample(4, blue, 2, "安全", 0, 2, -0.7, self.REGION, "controller"),
            VisualExample(5, blue, 2, "安全", 100, 2, -0.5, self.REGION, "keyboard"),
        ]

    def test_fit_repeats_labels_across_sources_and_uses_median_action(self):
        red_image = self.icon((220, 25, 25))
        blue_image = self.icon((25, 90, 220))
        red, blue = self.feature(red_image), self.feature(blue_image)
        model = VisualTeachingModel.fit(self.make_examples(red, blue))

        prediction = model.observe(0, red)
        self.assertEqual(prediction.status, "supported")
        self.assertEqual((prediction.label_id, prediction.confirmed_label), (1, "警告"))
        self.assertAlmostEqual(prediction.action, 0.5)
        self.assertEqual(prediction.support_count, 3)
        self.assertGreater(prediction.margin, 0.03)
        self.assertEqual(prediction.normalized_region_anchor, self.REGION)
        self.assertEqual(model.observe(200, blue).confirmed_label, "安全")
        self.assertAlmostEqual(model.observe(300, blue).action, -0.6)
        red_image.close()
        blue_image.close()

    def test_reversed_and_repeated_visual_labels_report_conflict_without_action(self):
        image = self.icon()
        same = self.feature(image)
        examples = [
            VisualExample(1, same, 1, "左向", 0, 1, -0.5, self.REGION, "keyboard"),
            VisualExample(2, same, 1, "左向", 100, 1, -0.6, self.REGION, "mouse"),
            VisualExample(3, same, 2, "右向", 0, 2, 0.5, self.REGION, "controller"),
            VisualExample(4, same, 2, "右向", 100, 2, 0.6, self.REGION, "keyboard"),
        ]
        model = VisualTeachingModel.fit(examples)
        result = model.observe(0, same)
        self.assertEqual(result.status, "conflict")
        self.assertIsNone(result.label_id)
        self.assertIsNone(result.confirmed_label)
        self.assertIsNone(result.action)
        self.assertEqual(result.support_count, 2)
        self.assertEqual(result.margin, 0.0)
        image.close()

    def test_unknown_and_heavy_occlusion_never_fill_an_action(self):
        red_image = self.icon((220, 25, 25))
        blue_image = self.icon((25, 90, 220))
        cross_image = self.icon((25, 220, 70), shape="cross")
        red, blue, cross = self.feature(red_image), self.feature(blue_image), self.feature(cross_image)
        model = VisualTeachingModel.fit(self.make_examples(red, blue))

        unknown = model.observe(0, cross)
        self.assertEqual(unknown.status, "unknown")
        self.assertIsNone(unknown.action)
        self.assertIsNone(unknown.confirmed_label)

        occluded_image = self.icon((220, 25, 25))
        ImageDraw.Draw(occluded_image).rectangle((4, 4, 60, 60), fill=(20, 20, 20))
        try:
            occluded = self.feature(occluded_image)
        except ValueError:
            occluded = None
        if occluded is not None:
            occluded_result = model.observe(0, occluded)
            self.assertIn(occluded_result.status, ("unknown", "conflict"))
            self.assertIsNone(occluded_result.action)
        for image in (red_image, blue_image, cross_image, occluded_image):
            image.close()

    def test_observation_clock_reset_and_invalid_time_are_atomic(self):
        red_image = self.icon((220, 25, 25))
        blue_image = self.icon((25, 90, 220))
        red, blue = self.feature(red_image), self.feature(blue_image)
        model = VisualTeachingModel.fit(self.make_examples(red, blue))
        with self.assertRaisesRegex(ValueError, "start at"):
            model.observe(1, red)
        self.assertEqual(model.observe(0, red).status, "supported")
        with self.assertRaisesRegex(ValueError, "strictly increase"):
            model.observe(0, red)
        with self.assertRaisesRegex(ValueError, "integer from 0"):
            model.observe(-1, red)
        self.assertEqual(model.observe(5, red).status, "supported")
        model.reset()
        self.assertEqual(model.observe(0, blue).status, "supported")
        red_image.close()
        blue_image.close()

    def test_serialization_reload_and_removal_are_bounded_and_atomic(self):
        red_image = self.icon((220, 25, 25))
        blue_image = self.icon((25, 90, 220))
        red, blue = self.feature(red_image), self.feature(blue_image)
        examples = self.make_examples(red, blue)
        model = VisualTeachingModel.fit(examples)
        document = model.to_dict()
        self.assertEqual(document["schema"], MODEL_SCHEMA)
        self.assertEqual(VisualTeachingModel.from_dict(document).examples, tuple(examples))
        before = model.to_dict()
        model.observe(0, red)
        self.assertEqual(model.to_dict(), before, "runtime timestamp is not serialized")

        extra = dict(document, window_title="forbidden")
        with self.assertRaisesRegex(ValueError, "fields"):
            VisualTeachingModel.from_dict(extra)
        wrong_version = dict(document, schema="shadowplayer-visual-teaching/99")
        with self.assertRaisesRegex(ValueError, "schema"):
            VisualTeachingModel.from_dict(wrong_version)
        near_anchor_mismatch = dict(document)
        near_anchor_mismatch["normalized_region_anchor"] = list(
            document["normalized_region_anchor"]
        )
        near_anchor_mismatch["normalized_region_anchor"][0] += 1e-9
        with self.assertRaisesRegex(ValueError, "anchor"):
            VisualTeachingModel.from_dict(near_anchor_mismatch)

        removable_examples = examples[:3] + [
            VisualExample(6, red, 1, "警告", 300, 1, 0.5, self.REGION, "mouse"),
        ] + examples[3:] + [
            VisualExample(7, blue, 2, "安全", 200, 2, -0.5, self.REGION, "controller"),
        ]
        removable = VisualTeachingModel.fit(removable_examples)
        removable.remove_example(1)
        self.assertEqual(len(removable.examples), 6)
        rebased = [row for row in removable.examples if row.segment_id == 1]
        self.assertEqual([(row.example_id, row.relative_time_ms) for row in rebased],
                         [(2, 0), (3, 100), (6, 200)])
        removable.remove_example(2)
        self.assertEqual(len(removable.examples), 5)
        previous = removable.examples
        with self.assertRaisesRegex(ValueError, "needs at least two"):
            removable.remove_example(3)
        self.assertEqual(removable.examples, previous)
        with self.assertRaises(KeyError):
            removable.remove_example(999)
        red_image.close()
        blue_image.close()

    def test_partial_dataset_serialization_and_512_row_worst_case_size(self):
        image = self.icon()
        feature = self.feature(image)
        one = VisualExample(1, feature, 1, "生命值", 0, 1, None, self.REGION, "no_action")
        two = VisualExample(2, feature, 1, "生命值", 100, 1, 0.0, self.REGION, "keyboard")
        for rows in ((one,), (one, two)):
            serialized = visual_examples_to_dict(rows)
            loaded = visual_examples_from_dict(serialized)
            self.assertEqual(loaded, rows)

        maximal_feature = VisualFeature(
            tuple([255] * LUMA_VALUE_COUNT), tuple([125, 130] * (CHROMA_VALUE_COUNT // 2)),
            16_000, 250, 255, "9.9.9." + "A" * 57,
        )
        many = []
        for index in range(MAX_EXAMPLES):
            label = ("警" * 31) + chr(0x4E00 + index)
            many.append(VisualExample(
                MAX_IDENTIFIER - MAX_EXAMPLES + index + 1,
                maximal_feature, MAX_IDENTIFIER - MAX_EXAMPLES + index + 1, label,
                (index % 2) * 60_480_021, index // 2 + 1,
                -0.9999999999999999,
                (0.123456789012345, 0.234567890123456,
                 0.876543210987654, 0.987654321098765),
                "controller",
            ))
        document = visual_examples_to_dict(many)
        encoded_size = len(__import__("json").dumps(
            document, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        ).encode("utf-8"))
        ascii_size = len(__import__("json").dumps(
            document, ensure_ascii=True, separators=(",", ":"), allow_nan=False,
        ).encode("ascii"))
        self.assertLessEqual(max(encoded_size, ascii_size), MAX_SERIALIZED_BYTES)
        self.assertEqual(len(visual_examples_from_dict(document)), MAX_EXAMPLES)

        bad_anchor = dict(visual_examples_to_dict((one, two)), normalized_region_anchor=[0, 0, 1, 1])
        with self.assertRaisesRegex(ValueError, "anchor"):
            visual_examples_from_dict(bad_anchor)
        near_anchor_mismatch = visual_examples_to_dict((one, two))
        near_anchor_mismatch["normalized_region_anchor"] = list(
            near_anchor_mismatch["normalized_region_anchor"]
        )
        near_anchor_mismatch["normalized_region_anchor"][0] += 1e-9
        with self.assertRaisesRegex(ValueError, "anchor"):
            visual_examples_from_dict(near_anchor_mismatch)
        image.close()


class VisualExampleValidationTests(unittest.TestCase):
    def feature(self):
        return VisualFeature(
            tuple([128] * LUMA_VALUE_COUNT),
            tuple([85, 85] * (CHROMA_VALUE_COUNT // 2)), 1000, 128, 64,
        )

    def example(self, **changes):
        values = {
            "example_id": 1, "feature": self.feature(), "label_id": 1,
            "confirmed_label": "狀態 1", "relative_time_ms": 0, "segment_id": 1,
            "action": None, "normalized_region": (0.1, 0.1, 0.9, 0.9),
            "input_source": "no_action",
        }
        values.update(changes)
        return VisualExample(**values)

    def test_ids_labels_actions_sources_and_regions_are_strict(self):
        self.assertEqual(VisualExample.from_dict(self.example().to_dict()), self.example())
        invalid_values = (
            {"example_id": True},
            {"label_id": 0},
            {"confirmed_label": "../secret"},
            {"confirmed_label": "line\nbreak"},
            {"confirmed_label": "\u202eRTL"},
            {"confirmed_label": "😀"},
            {"action": True},
            {"action": 1.01},
            {"action": float("nan")},
            {"input_source": "gamepad-id-123"},
            {"input_source": "no_action", "action": 0.0},
            {"normalized_region": (0.8, 0.1, 0.2, 0.9)},
            {"relative_time_ms": -1},
            {"segment_id": False},
        )
        for invalid in invalid_values:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.example(**invalid)

    def test_segment_time_order_ids_position_and_cross_source_actions_remain_reviewable(self):
        f = self.feature()
        base = [
            self.example(example_id=1, confirmed_label="左", action=-0.5, input_source="keyboard"),
            self.example(example_id=2, relative_time_ms=100, confirmed_label="左", action=-0.6,
                         input_source="mouse"),
            self.example(example_id=3, label_id=2, confirmed_label="右", segment_id=2,
                         action=0.5, input_source="controller"),
            self.example(example_id=4, label_id=2, confirmed_label="右", segment_id=2,
                         relative_time_ms=100, action=0.6, input_source="keyboard"),
        ]
        VisualTeachingModel.fit(base)

        duplicate_id = list(base)
        duplicate_id[1] = self.example(example_id=1, relative_time_ms=100, confirmed_label="左",
                                       action=-0.5, input_source="keyboard")
        with self.assertRaisesRegex(ValueError, "unique"):
            VisualTeachingModel.fit(duplicate_id)
        bad_start = list(base)
        bad_start[2] = self.example(example_id=3, label_id=2, confirmed_label="右", segment_id=2,
                                    relative_time_ms=1, action=0.5, input_source="controller")
        with self.assertRaisesRegex(ValueError, "start"):
            VisualTeachingModel.fit(bad_start)
        bad_order = list(base) + [self.example(example_id=5, relative_time_ms=200,
                                               confirmed_label="左", action=-0.5,
                                               input_source="keyboard", segment_id=1)]
        with self.assertRaisesRegex(ValueError, "contiguous"):
            VisualTeachingModel.fit(bad_order)
        bad_region = list(base)
        bad_region[1] = self.example(example_id=2, relative_time_ms=100, confirmed_label="左",
                                     action=-0.5, input_source="keyboard",
                                     normalized_region=(0.3, 0.1, 0.8, 0.9))
        with self.assertRaisesRegex(ValueError, "region anchor"):
            VisualTeachingModel.fit(bad_region)
        conflict = list(base)
        conflict[1] = self.example(example_id=2, relative_time_ms=100, confirmed_label="左",
                                   action=0.6, input_source="mouse")
        self.assertEqual(VisualTeachingModel.fit(conflict).examples, tuple(conflict))
        self.assertIsInstance(f, VisualFeature)

    def test_disjoint_regions_reject_fit_and_partial_dataset_serialization(self):
        def rect(x, y, width, height):
            return (x / 1920, y / 1080,
                    (x + width) / 1920, (y + height) / 1080)

        first_region = rect(120, 144, 24, 24)
        adjacent_region = rect(144, 144, 24, 24)
        first = self.example(
            example_id=1, confirmed_label="狀態 1", label_id=1,
            relative_time_ms=0, segment_id=1, normalized_region=first_region,
        )
        adjacent = self.example(
            example_id=2, confirmed_label="狀態 1", label_id=1,
            relative_time_ms=100, segment_id=1, normalized_region=adjacent_region,
        )
        with self.assertRaisesRegex(ValueError, "region anchor"):
            visual_examples_to_dict((first, adjacent))

        rows = [
            first,
            adjacent,
            self.example(example_id=3, label_id=2, confirmed_label="狀態 2",
                         segment_id=2, normalized_region=first_region),
            self.example(example_id=4, label_id=2, confirmed_label="狀態 2",
                         relative_time_ms=100, segment_id=2,
                         normalized_region=first_region),
        ]
        with self.assertRaisesRegex(ValueError, "region anchor"):
            VisualTeachingModel.fit(rows)


class VisualRegionMatchingTests(unittest.TestCase):
    @staticmethod
    def pixel_rect(left, top, right, bottom, frame=(1920, 1080)):
        width, height = frame
        return left / width, top / height, right / width, bottom / height

    def test_nonoverlapping_and_one_pixel_overlap_do_not_match(self):
        first = self.pixel_rect(120, 144, 144, 168)
        adjacent = self.pixel_rect(144, 144, 168, 168)
        one_pixel_overlap = self.pixel_rect(143, 144, 167, 168)
        self.assertFalse(visual_regions_match(first, adjacent))
        self.assertFalse(visual_regions_match(first, one_pixel_overlap))

    def test_small_pixel_moves_and_equal_normalized_scale_match(self):
        first = self.pixel_rect(120, 144, 144, 168)
        moved_one = self.pixel_rect(121, 145, 145, 169)
        moved_two = self.pixel_rect(122, 146, 146, 170)
        scaled_frame = self.pixel_rect(240, 288, 288, 336, frame=(3840, 2160))
        self.assertTrue(visual_regions_match(first, moved_one))
        self.assertTrue(visual_regions_match(first, moved_two))
        self.assertTrue(visual_regions_match(first, scaled_frame))

    def test_relative_size_difference_and_strict_zero_tolerance(self):
        first = self.pixel_rect(120, 144, 144, 168)
        same_center_larger = self.pixel_rect(108, 132, 156, 180)
        same = self.pixel_rect(120, 144, 144, 168)
        tiny_shift = self.pixel_rect(120.0001, 144, 144.0001, 168)
        self.assertFalse(visual_regions_match(first, same_center_larger))
        self.assertTrue(visual_regions_match(first, same, tolerance=0.0))
        self.assertFalse(visual_regions_match(first, tiny_shift, tolerance=0.0))

    def test_absolute_tolerance_boundary_and_invalid_inputs(self):
        first = (0.1, 0.1, 0.7, 0.7)
        at_boundary = (0.12, 0.12, 0.72, 0.72)
        beyond_boundary = (0.120001, 0.12, 0.720001, 0.72)
        self.assertTrue(visual_regions_match(first, at_boundary))
        self.assertFalse(visual_regions_match(first, beyond_boundary))

        for x in range(81):
            first = (x / 100, 0.3, (x + 8) / 100, 0.5)
            shifted_right = ((x + 2) / 100, 0.3,
                             (x + 10) / 100, 0.5)
            with self.subTest(direction="right", x=x):
                self.assertTrue(visual_regions_match(first, shifted_right))
        for x in range(2, 83):
            first = (x / 100, 0.3, (x + 8) / 100, 0.5)
            shifted_left = ((x - 2) / 100, 0.3,
                            (x + 6) / 100, 0.5)
            with self.subTest(direction="left", x=x):
                self.assertTrue(visual_regions_match(first, shifted_left))

        invalid_tolerances = (-0.001, 0.020001, float("nan"), float("inf"), True)
        for tolerance in invalid_tolerances:
            with self.subTest(tolerance=tolerance), self.assertRaises(ValueError):
                visual_regions_match(first, first, tolerance=tolerance)
        invalid_regions = (
            (0.1, 0.1, 0.1, 0.2),
            (0.1, 0.1, 1.1, 0.9),
            (0.1, 0.1, float("nan"), 0.9),
            (0.1, 0.1, 0.9),
        )
        for region in invalid_regions:
            with self.subTest(region=region), self.assertRaises(ValueError):
                visual_regions_match(region, first)


@unittest.skipIf(Image is None, "Synthetic visual tests require Pillow")
class VisualCardModelTests(unittest.TestCase):
    REGION = (0.1, 0.1, 0.9, 0.9)
    PAIRS = (
        ("text:WAIT", "text:MOVE"),
        ("text:L 09", "text:L 10"),
        ("text:MAP", "text:PAUSE"),
        ("star", "circle"),
        ("heart", "cross"),
        ("bar:25", "bar:75"),
        ("left", "right"),
        ("door_open", "door_closed"),
    )

    def card(self, pattern, background=24, offset=(0, 0)):
        if isinstance(background, int):
            background = (background, background, background)
        image = Image.new("RGB", (112, 56), background)
        draw = ImageDraw.Draw(image)
        foreground = (236, 236, 236)
        dx, dy = offset
        if pattern.startswith("text:"):
            text = pattern.split(":", 1)[1]
            small = Image.new("RGB", (56, 28), background)
            small_draw = ImageDraw.Draw(small)
            font = ImageFont.load_default()
            bounds = small_draw.textbbox((0, 0), text, font=font)
            width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
            small_draw.text(((56 - width) // 2 - bounds[0], (28 - height) // 2 - bounds[1]),
                            text, font=font, fill=foreground)
            enlarged = small.resize((112, 56), Image.Resampling.NEAREST)
            image.close()
            image = Image.new("RGB", (112, 56), background)
            image.paste(enlarged, (dx, dy))
            small.close()
            enlarged.close()
            return image
        if pattern == "star":
            draw.regular_polygon((56 + dx, 28 + dy, 19), 5, rotation=-90, fill=foreground)
        elif pattern == "circle":
            draw.ellipse((37 + dx, 9 + dy, 75 + dx, 47 + dy), outline=foreground, width=5)
        elif pattern == "heart":
            draw.ellipse((38 + dx, 12 + dy, 57 + dx, 31 + dy), fill=foreground)
            draw.ellipse((55 + dx, 12 + dy, 74 + dx, 31 + dy), fill=foreground)
            draw.polygon(((38 + dx, 22 + dy), (74 + dx, 22 + dy),
                          (56 + dx, 47 + dy)), fill=foreground)
        elif pattern == "cross":
            draw.rectangle((52 + dx, 10 + dy, 60 + dx, 46 + dy), fill=foreground)
            draw.rectangle((39 + dx, 24 + dy, 73 + dx, 32 + dy), fill=foreground)
        elif pattern.startswith("bar:"):
            percent = int(pattern.split(":", 1)[1])
            draw.rectangle((22 + dx, 20 + dy, 90 + dx, 36 + dy), outline=foreground, width=3)
            draw.rectangle((26 + dx, 24 + dy, 26 + dx + round(60 * percent / 100), 32 + dy),
                           fill=foreground)
        elif pattern == "left":
            draw.polygon(tuple((x + dx, y + dy) for x, y in
                               ((34, 28), (66, 10), (66, 22), (82, 22),
                                (82, 34), (66, 34), (66, 46))), fill=foreground)
        elif pattern == "right":
            draw.polygon(tuple((x + dx, y + dy) for x, y in
                               ((78, 28), (46, 10), (46, 22), (30, 22),
                                (30, 34), (46, 34), (46, 46))), fill=foreground)
        elif pattern == "door_open":
            draw.rectangle((42 + dx, 8 + dy, 70 + dx, 48 + dy), outline=foreground, width=3)
            draw.polygon(((44 + dx, 12 + dy), (58 + dx, 17 + dy),
                          (58 + dx, 43 + dy), (44 + dx, 46 + dy)), fill=foreground)
        elif pattern == "door_closed":
            draw.rectangle((42 + dx, 8 + dy, 70 + dx, 48 + dy), outline=foreground, width=3)
            draw.rectangle((45 + dx, 11 + dy, 67 + dx, 45 + dy), fill=foreground)
            draw.ellipse((62 + dx, 26 + dy, 65 + dx, 29 + dy), fill=background)
        elif pattern == "triangle":
            draw.polygon(((56 + dx, 7 + dy), (92 + dx, 47 + dy),
                          (20 + dx, 47 + dy)), outline=foreground, fill=background)
        elif pattern == "checker":
            for row in range(4):
                for column in range(8):
                    if (row + column) % 2 == 0:
                        draw.rectangle((20 + column * 9 + dx, 10 + row * 9 + dy,
                                        27 + column * 9 + dx, 17 + row * 9 + dy), fill=foreground)
        return image

    @staticmethod
    def feature(image):
        return extract_masked_region_feature(image, mask_applied=True)

    def card_feature(self, pattern, background):
        image = self.card(pattern, background)
        try:
            return self.feature(image)
        finally:
            image.close()

    def make_model(self, first_pattern, second_pattern):
        first_rows = [self.card_feature(first_pattern, value) for value in (20, 28)]
        second_rows = [self.card_feature(second_pattern, value) for value in (20, 28)]
        examples = (
            VisualExample(1, first_rows[0], 1, "樣式甲", 0, 1, 0.5,
                          self.REGION, "keyboard"),
            VisualExample(2, first_rows[1], 1, "樣式甲", 100, 1, 0.6,
                          self.REGION, "mouse"),
            VisualExample(3, second_rows[0], 2, "樣式乙", 0, 2, -0.5,
                          self.REGION, "controller"),
            VisualExample(4, second_rows[1], 2, "樣式乙", 100, 2, -0.6,
                          self.REGION, "keyboard"),
        )
        return VisualTeachingModel.fit(examples)

    def test_eight_two_label_cards_and_appearance_variants_are_supported(self):
        tested = 0
        for pair_index, (first, second) in enumerate(self.PAIRS):
            model = self.make_model(first, second)
            for label_id, pattern, expected_action in (
                (1, first, 0.55), (2, second, -0.55),
            ):
                variants = (
                    ("base", 24, (0, 0), False),
                    ("bright", 44, (0, 0), False),
                    ("dark", 4, (0, 0), False),
                    ("translated one pixel", 24, (1, 0), False),
                    ("new colored background", (32, 45, 58), (0, 0), False),
                    ("two times raster scale", 24, (0, 0), True),
                )
                for name, background, offset, scaled in variants:
                    image = self.card(pattern, background, offset)
                    if scaled:
                        enlarged = image.resize((224, 112), Image.Resampling.NEAREST)
                        image.close()
                        image = enlarged
                    feature = self.feature(image)
                    image.close()
                    model.reset()
                    prediction = model.observe(0, feature)
                    with self.subTest(pair=pair_index, label=pattern, variant=name):
                        self.assertEqual(prediction.status, "supported")
                        self.assertEqual(prediction.label_id, label_id)
                        self.assertEqual(prediction.confirmed_label,
                                         "樣式甲" if label_id == 1 else "樣式乙")
                        self.assertAlmostEqual(prediction.action, expected_action)
                        self.assertGreaterEqual(prediction.margin, 0.03)
                    tested += 1
        self.assertEqual(tested, 96)

    def test_unseen_shapes_abstain_and_same_appearance_conflicts(self):
        checked_unknowns = 0
        for first, second in self.PAIRS:
            model = self.make_model(first, second)
            for unknown_pattern in ("triangle", "checker", "text:UNSEEN"):
                image = self.card(unknown_pattern, 24)
                feature = self.feature(image)
                image.close()
                model.reset()
                prediction = model.observe(0, feature)
                with self.subTest(first=first, second=second, unknown=unknown_pattern):
                    self.assertNotEqual(prediction.status, "supported")
                    self.assertIsNone(prediction.action)
                    self.assertIsNone(prediction.confirmed_label)
                checked_unknowns += 1
        self.assertEqual(checked_unknowns, 24)

    def test_operation_requires_two_direct_supported_actions_and_keeps_zero(self):
        first_image = self.card("star", 24)
        second_image = self.card("cross", 24)
        first = self.feature(first_image)
        second = self.feature(second_image)
        first_image.close()
        second_image.close()

        one_direct = [
            VisualExample(1, first, 1, "操作甲", 0, 1, 0.75, self.REGION, "keyboard"),
            VisualExample(2, first, 1, "操作甲", 100, 1, None, self.REGION, "no_action"),
            VisualExample(3, first, 1, "操作甲", 200, 1, None, self.REGION, "no_action"),
            VisualExample(4, first, 1, "操作甲", 300, 1, None, self.REGION, "no_action"),
            VisualExample(5, second, 2, "操作乙", 0, 2, None, self.REGION, "no_action"),
            VisualExample(6, second, 2, "操作乙", 100, 2, None, self.REGION, "no_action"),
        ]
        prediction = VisualTeachingModel.fit(one_direct).observe(0, first)
        self.assertEqual(prediction.status, "supported")
        self.assertEqual(prediction.support_count, 4)
        self.assertEqual(prediction.action_support_count, 1)
        self.assertIsNone(prediction.action)

        two_explicit_zeroes = list(one_direct)
        two_explicit_zeroes[0] = VisualExample(
            1, first, 1, "操作甲", 0, 1, 0.0, self.REGION, "keyboard",
        )
        two_explicit_zeroes[1] = VisualExample(
            2, first, 1, "操作甲", 100, 1, 0.0, self.REGION, "controller",
        )
        zero_prediction = VisualTeachingModel.fit(two_explicit_zeroes).observe(0, first)
        self.assertEqual(zero_prediction.status, "supported")
        self.assertEqual(zero_prediction.action_support_count, 2)
        self.assertEqual(zero_prediction.action, 0.0)

    def test_distance_ratio_abstains_even_when_margin_and_radius_pass(self):
        def feature_at_angle(angle):
            values = [128] * LUMA_VALUE_COUNT
            for base, coefficient in ((0, math.cos(angle)), (2, math.sin(angle))):
                delta = 127 * coefficient
                values[base] = round(128 + delta)
                values[base + 1] = round(128 - delta)
            return VisualFeature(
                tuple(values), tuple([85, 85] * (CHROMA_VALUE_COUNT // 2)),
                1000, 128, 64,
            )

        query = feature_at_angle(0.3)
        first = feature_at_angle(0.0)
        second = feature_at_angle(0.75)
        examples = (
            VisualExample(1, first, 1, "決策甲", 0, 1, 0.5, self.REGION, "keyboard"),
            VisualExample(2, first, 1, "決策甲", 100, 1, 0.6, self.REGION, "mouse"),
            VisualExample(3, second, 2, "決策乙", 0, 2, -0.5, self.REGION, "controller"),
            VisualExample(4, second, 2, "決策乙", 100, 2, -0.6, self.REGION, "keyboard"),
        )
        best_distance = _feature_distance(query, first)
        second_distance = _feature_distance(query, second)
        self.assertLessEqual(best_distance, 0.16)
        self.assertGreaterEqual(second_distance - best_distance, 0.03)
        self.assertGreater(best_distance / second_distance, MAX_BEST_TO_SECOND_RATIO)

        prediction = VisualTeachingModel.fit(examples).observe(0, query)
        self.assertEqual(prediction.status, "unknown")
        self.assertIsNone(prediction.action)
        self.assertIsNone(prediction.confirmed_label)

    def test_unseen_letter_is_rejected_against_teached_digits_in_both_themes(self):
        font = ImageFont.load_default(size=28)
        examples = []
        example_id = 1
        segment_id = 1

        def text_feature(text, background, foreground):
            image = Image.new("RGB", (80, 48), (background, background, background))
            ImageDraw.Draw(image).text(
                (40, 24), text, font=font, anchor="mm",
                fill=(foreground, foreground, foreground),
            )
            try:
                return self.feature(image)
            finally:
                image.close()

        for label_id in range(10):
            for light_theme in (False, True):
                for offset in (0, 8, 14):
                    if light_theme:
                        background, foreground = 214 + offset, 23 + offset
                    else:
                        background, foreground = 23 + offset, 214 + offset
                    examples.append(VisualExample(
                        example_id, text_feature(str(label_id), background, foreground),
                        label_id + 1, str(label_id), 0, segment_id, None,
                        (0.0, 0.0, 1.0, 1.0), "no_action",
                    ))
                    example_id += 1
                    segment_id += 1

        model = VisualTeachingModel.fit(examples)
        for light_theme in (False, True):
            background, foreground = (214, 23) if light_theme else (23, 214)
            query = text_feature("B", background, foreground)
            prediction = model.observe(0, query)
            self.assertEqual(prediction.status, "unknown")
            self.assertIsNone(prediction.confirmed_label)
            self.assertIsNone(prediction.action)
            self.assertGreaterEqual(prediction.support_count, 2)
            self.assertLessEqual(prediction.distance, 0.16)
            self.assertGreaterEqual(prediction.margin, 0.03)
            second_distance = prediction.distance + prediction.margin
            self.assertGreater(prediction.distance / second_distance,
                               MAX_BEST_TO_SECOND_RATIO)
            model.reset()


@unittest.skipIf(Image is None, "Synthetic visual tests require Pillow")
class ShapeConsistencyTests(unittest.TestCase):
    REGION = (0.1, 0.1, 0.9, 0.9)

    def image(self, kind, *, brightness=0, offset=(0, 0), scale=1):
        background = 30 + brightness
        foreground = 220 + brightness
        image = Image.new("RGB", (112, 56), (background, background, background))
        draw = ImageDraw.Draw(image)
        dx, dy = offset
        fill = (foreground, foreground, foreground)
        if kind.startswith("polygon:"):
            sides = int(kind.split(":", 1)[1])
            draw.regular_polygon((56 + dx, 28 + dy, 22), sides,
                                 rotation=-90, fill=fill)
        elif kind == "cross":
            draw.rectangle((52 + dx, 8 + dy, 60 + dx, 48 + dy), fill=fill)
            draw.rectangle((35 + dx, 24 + dy, 77 + dx, 32 + dy), fill=fill)
        elif kind.startswith("bar:"):
            percentage = int(kind.split(":", 1)[1])
            draw.rectangle((14 + dx, 18 + dy, 98 + dx, 38 + dy), outline=fill, width=2)
            draw.rectangle((18 + dx, 22 + dy,
                            18 + dx + round(76 * percentage / 100), 34 + dy), fill=fill)
        else:
            raise ValueError(kind)
        if scale != 1:
            enlarged = image.resize((112 * scale, 56 * scale), Image.Resampling.NEAREST)
            image.close()
            return enlarged
        return image

    def feature(self, kind, *, brightness=0, offset=(0, 0), scale=1):
        image = self.image(kind, brightness=brightness, offset=offset, scale=scale)
        try:
            return extract_masked_region_feature(image, mask_applied=True)
        finally:
            image.close()

    def model(self, first_rows, second_rows, first_label="形狀甲", second_label="形狀乙"):
        examples = []
        example_id = 1
        for label_id, label, segment_id, rows, sign in (
            (1, first_label, 1, first_rows, 1),
            (2, second_label, 2, second_rows, -1),
        ):
            for index, (feature, action, source) in enumerate(rows):
                examples.append(VisualExample(
                    example_id, feature, label_id, label, index * 100, segment_id,
                    action, self.REGION, source,
                ))
                example_id += 1
        return VisualTeachingModel.fit(examples)

    def direct_rows(self, kind, action_sign, brightnesses=(0, 8, 14)):
        rows = []
        sources = ("keyboard", "mouse", "controller")
        for index, brightness in enumerate(brightnesses):
            action = None if index == 2 else action_sign * (0.5 + index * 0.1)
            source = "no_action" if action is None else sources[index]
            rows.append((self.feature(kind, brightness=brightness), action, source))
        return rows

    def test_brightness_and_single_pixel_translation_preserve_shape(self):
        original = self.feature("polygon:7")
        bright = self.feature("polygon:7", brightness=20)
        shifted = self.feature("polygon:7", offset=(1, 0))
        shifted_two = self.feature("polygon:7", offset=(2, 0))
        scaled = self.feature("polygon:7", scale=2)
        different = self.feature("polygon:6")

        self.assertTrue(_shape_consistent(original, bright))
        self.assertTrue(_shape_consistent(original, shifted))
        self.assertTrue(_shape_consistent(original, shifted_two))
        self.assertTrue(_shape_consistent(original, scaled))
        self.assertFalse(_shape_consistent(original, different))

    def test_shape_check_handles_zero_energy_and_singular_gradients(self):
        neutral_chroma = tuple([85, 85] * (CHROMA_VALUE_COUNT // 2))
        blank = VisualFeature(
            tuple([128] * LUMA_VALUE_COUNT), neutral_chroma, 1000, 128, 64,
        )
        self.assertTrue(_shape_consistent(blank, blank))

        first_values = [128] * LUMA_VALUE_COUNT
        second_values = [128] * LUMA_VALUE_COUNT
        for row in range(16):
            for column in range(5, 10):
                first_values[row * 24 + column] = 220
            for column in range(6, 11):
                second_values[row * 24 + column] = 220
        vertical_bar = VisualFeature(tuple(first_values), neutral_chroma, 1500, 128, 64)
        shifted_vertical_bar = VisualFeature(
            tuple(second_values), neutral_chroma, 1500, 128, 64,
        )
        self.assertFalse(_shape_consistent(vertical_bar, shifted_vertical_bar))

    def test_nearby_polygon_is_unknown_even_when_original_distance_gates_pass(self):
        six_sided = self.direct_rows("polygon:6", 1)
        cross = self.direct_rows("cross", -1)
        query = self.feature("polygon:8")
        model = self.model(six_sided, cross, "六邊", "十字")

        best_distance = _feature_distance(query, six_sided[0][0])
        second_distance = _feature_distance(query, cross[0][0])
        self.assertLessEqual(best_distance, 0.16)
        self.assertGreaterEqual(second_distance - best_distance, 0.03)
        self.assertLessEqual(best_distance / second_distance, MAX_BEST_TO_SECOND_RATIO)

        prediction = model.observe(0, query)
        self.assertEqual(prediction.status, "unknown")
        self.assertEqual(prediction.support_count, 3)
        self.assertEqual(prediction.action_support_count, 0)
        self.assertLessEqual(prediction.distance, 0.16)
        self.assertGreaterEqual(prediction.margin, 0.03)
        self.assertLessEqual(
            prediction.distance / (prediction.distance + prediction.margin),
            MAX_BEST_TO_SECOND_RATIO,
        )
        self.assertIsNone(prediction.confirmed_label)
        self.assertIsNone(prediction.action)

    def test_92_percent_bar_is_not_matched_to_85_percent_bar(self):
        taught_85 = self.direct_rows("bar:85", 1)
        taught_25 = self.direct_rows("bar:25", -1)
        query = self.feature("bar:92")
        model = self.model(taught_85, taught_25, "狀態A", "狀態B")

        best_distance = _feature_distance(query, taught_85[0][0])
        second_distance = _feature_distance(query, taught_25[0][0])
        self.assertLessEqual(best_distance, 0.16)
        self.assertGreaterEqual(second_distance - best_distance, 0.03)
        self.assertLessEqual(best_distance / second_distance, MAX_BEST_TO_SECOND_RATIO)

        prediction = model.observe(0, query)
        self.assertEqual(prediction.status, "unknown")
        self.assertLessEqual(prediction.distance, 0.16)
        self.assertGreaterEqual(prediction.margin, 0.03)
        self.assertLessEqual(
            prediction.distance / (prediction.distance + prediction.margin),
            MAX_BEST_TO_SECOND_RATIO,
        )
        self.assertIsNone(prediction.confirmed_label)
        self.assertIsNone(prediction.action)

    def test_action_support_counts_only_shape_consistent_direct_examples(self):
        same_shape = [
            (self.feature("polygon:6", brightness=0), None, "no_action"),
            (self.feature("polygon:6", brightness=8), None, "no_action"),
        ]
        approximate_shape = [
            (self.feature("polygon:7", brightness=0), 0.5, "keyboard"),
            (self.feature("polygon:7", brightness=8), 0.6, "mouse"),
        ]
        unrelated = self.direct_rows("cross", -1)[:2]
        query = self.feature("polygon:6")
        prediction = self.model(same_shape + approximate_shape, unrelated).observe(0, query)

        self.assertEqual(prediction.status, "supported")
        self.assertEqual(prediction.support_count, 4)
        self.assertEqual(prediction.action_support_count, 0)
        self.assertIsNone(prediction.action)


class VisualActionSourceTests(unittest.TestCase):
    """Check explicit source support without changing the legacy model."""

    def feature(self, reverse=False):
        grid = tuple((180 if index % 4 < 2 else 40) if reverse
                     else (40 if index % 4 < 2 else 180)
                     for index in range(LUMA_VALUE_COUNT))
        return VisualFeature(grid, (85, 85) * (CHROMA_VALUE_COUNT // 2), 1000, 110, 100)

    def row(self, index, label, source, action):
        return VisualExample(index, self.feature(label == 2), label, f"Label {label}",
                             (index - 1) * 10, 1, action, (0.1, 0.2, 0.5, 0.8), source)

    def test_source_support_is_never_pooled_and_legacy_roundtrip_is_unchanged(self):
        rows = (
            self.row(1, 1, "keyboard", -0.5),
            self.row(2, 1, "controller", -0.5),
            self.row(3, 2, "mouse", 0.0),
            self.row(4, 2, "mouse", 0.0),
        )
        model = VisualTeachingModel.fit(rows)
        saved = model.to_dict()
        legacy = model.observe(0, self.feature())
        self.assertEqual((legacy.action, legacy.action_support_count), (-0.5, 2))
        model.reset()
        combined = model.observe(
            0, self.feature(), action_source="keyboard", include_combined_action=True,
        )
        self.assertEqual((combined.action, combined.action_support_count,
                          combined.action_reason, combined.combined_action),
                         (None, 1, "insufficient_source_support", -0.5))
        model.reset()
        for source in ("keyboard", "controller", "mouse", None, "no_action", "other", True, []):
            with self.subTest(source=source):
                result = model.observe(0, self.feature(), action_source=source)
                self.assertEqual(result.status, "supported")
                self.assertIsNone(result.action)
                self.assertLess(result.action_support_count, 2)
                self.assertIsNotNone(result.action_reason)
                model.reset()
        zero = model.observe(0, self.feature(True), action_source="mouse")
        self.assertEqual((zero.action, zero.action_support_count, zero.action_reason), (0.0, 2, "supported"))
        self.assertEqual(model.to_dict(), saved)
        loaded = VisualTeachingModel.from_dict(saved)
        self.assertEqual(loaded.observe(0, self.feature(), action_source="keyboard").action_reason,
                         "insufficient_source_support")

        extra = replace(rows[0], example_id=5, relative_time_ms=40, action=-1.0)
        model = VisualTeachingModel.fit(rows + (extra,))
        keyboard = model.observe(0, self.feature(), action_source="keyboard")
        self.assertEqual((keyboard.action, keyboard.action_support_count), (-0.75, 2))
        model.reset()
        controller = model.observe(0, self.feature(), action_source="controller")
        self.assertEqual((controller.action, controller.action_support_count), (None, 1))

    def test_conflicting_actions_are_refused_per_source_and_other_sources_stay_independent(self):
        rows = (
            self.row(1, 1, "keyboard", -1),
            self.row(2, 1, "keyboard", 1),
            self.row(3, 1, "controller", 0.4),
            self.row(4, 1, "controller", 0.8),
            self.row(5, 1, "mouse", 0.0),
            self.row(6, 1, "mouse", 0.0),
            self.row(7, 1, "no_action", None),
            self.row(8, 2, "no_action", None),
            self.row(9, 2, "no_action", None),
        )
        model = VisualTeachingModel.fit(rows)
        saved = model.to_dict()

        keyboard = model.observe(0, self.feature(), action_source="keyboard")
        self.assertEqual(keyboard.status, "supported")
        self.assertEqual(keyboard.action_support_count, 2)
        self.assertIsNone(keyboard.action)
        self.assertEqual(keyboard.action_reason, "conflicting_action_directions")

        model.reset()
        controller = model.observe(0, self.feature(), action_source="controller")
        self.assertAlmostEqual(controller.action, 0.6)
        self.assertEqual((controller.action_support_count, controller.action_reason),
                         (2, "supported"))

        model.reset()
        mouse = model.observe(0, self.feature(), action_source="mouse")
        self.assertEqual((mouse.action, mouse.action_support_count, mouse.action_reason),
                         (0.0, 2, "supported"))

        model.reset()
        no_action = model.observe(0, self.feature(), action_source="no_action")
        self.assertEqual((no_action.action, no_action.action_support_count,
                          no_action.action_reason), (None, 0, "source_not_selected"))

        model.reset()
        legacy = model.observe(0, self.feature())
        self.assertIsNone(legacy.action)
        self.assertEqual(legacy.action_support_count, 6)
        self.assertEqual(legacy.action_reason, "conflicting_action_directions")

        model.reset()
        combined = model.observe(
            0, self.feature(), action_source="controller", include_combined_action=True,
        )
        self.assertAlmostEqual(combined.action, 0.6)
        self.assertIsNone(combined.combined_action)
        self.assertEqual(model.to_dict(), saved)
        reloaded = VisualTeachingModel.from_dict(saved)
        self.assertEqual(
            reloaded.observe(0, self.feature(), action_source="keyboard").action_reason,
            "conflicting_action_directions",
        )

    def test_zero_and_nonzero_actions_conflict_within_one_source(self):
        rows = (
            self.row(1, 1, "keyboard", 0.0),
            self.row(2, 1, "keyboard", 1.0),
            self.row(3, 1, "controller", -0.5),
            self.row(4, 1, "controller", -0.7),
            self.row(5, 2, "no_action", None),
            self.row(6, 2, "no_action", None),
        )
        model = VisualTeachingModel.fit(rows)
        keyboard = model.observe(0, self.feature(), action_source="keyboard")
        self.assertEqual((keyboard.status, keyboard.action, keyboard.action_support_count,
                          keyboard.action_reason),
                         ("supported", None, 2, "conflicting_action_directions"))
        model.reset()
        controller = model.observe(0, self.feature(), action_source="controller")
        self.assertAlmostEqual(controller.action, -0.6)
        self.assertEqual(controller.action_support_count, 2)

        model.reset()
        legacy = model.observe(0, self.feature())
        self.assertIsNone(legacy.action)
        self.assertEqual(legacy.action_reason, "conflicting_action_directions")

    def test_unrecognized_labels_still_refuse_action(self):
        rows = (self.row(1, 1, "keyboard", -1), self.row(2, 1, "controller", -1),
                self.row(3, 2, "mouse", 0), self.row(4, 2, "mouse", 0))
        model = VisualTeachingModel.fit(rows)
        with patch("shadowplayer_worker.teaching.visual_teaching._feature_distance", return_value=1.0):
            result = model.observe(0, self.feature(), action_source="keyboard")
        self.assertIn(result.status, ("unknown", "conflict"))
        self.assertIsNone(result.action)
        self.assertIn(result.action_reason, ("label_unknown", "label_conflict"))


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_beta_scope_qa
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex
