"""Offline synthetic tests for bounded visual-label search. OpenAI-Codex_beta35_frame_search."""

from contextlib import closing, nullcontext
from pathlib import Path
import sys
import unittest
import warnings
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = ImageDraw = None

from shadowplayer_worker.teaching.visual_teaching import (
    VisualExample, VisualTeachingModel, extract_masked_region_feature,
)
from shadowplayer_worker.perception.visual_screen_review import project_region
from shadowplayer_worker.perception import visual_frame_search as _frame_search
from shadowplayer_worker.perception.visual_frame_search import search_visual_label


@unittest.skipIf(Image is None, "Synthetic visual search tests require Pillow")
class VisualFrameSearchTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01
    def test_quick_chroma_preserves_pixel_order_without_deprecated_reads(self):
        colors = ((0, 0, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255), (1, 1, 0), (20, 30, 50))
        pixels = bytes(channel for pixel in (colors + colors[::-1]) * 2 for channel in pixel)
        guard = (
            patch.object(Image.Image, "getdata", side_effect=AssertionError("Deprecated pixel read"))
            if hasattr(Image.Image, "get_flattened_data") else nullcontext()
        )
        with (
            closing(Image.frombytes("RGB", (6, 4), pixels)) as image,
            warnings.catch_warnings(record=True) as reported,
            guard,
        ):
            chroma = _frame_search._quick_chroma_grid(image, (0, 0, 6, 4))

        pairs = ((85, 85), (255, 0), (0, 255), (0, 0), (128, 127), (51, 76))
        expected = tuple(channel for pair in (pairs + pairs[::-1]) * 2 for channel in pair)
        self.assertEqual(chroma, expected)
        self.assertFalse(any(issubclass(item.category, DeprecationWarning) for item in reported))

    def icon(self, color=(220, 30, 30), size=64, kind="eight"):
        base = Image.new("RGB", (64, 64), (20, 20, 20))
        draw = ImageDraw.Draw(base)
        if kind == "eight":
            for box in ((13, 10, 51, 18), (10, 13, 18, 30), (46, 13, 54, 30),
                        (13, 28, 51, 36), (10, 34, 18, 51), (46, 34, 54, 51),
                        (13, 48, 51, 56)):
                draw.rectangle(box, fill=color)
        elif kind == "cross":
            draw.rectangle((10, 27, 54, 37), fill=color)
            draw.rectangle((27, 10, 37, 54), fill=color)
        else:
            draw.polygon((32, 6, 58, 56, 6, 56), fill=color)
        if size == 64:
            return base
        resized = base.resize((size, size), Image.Resampling.BICUBIC)
        base.close()
        return resized

    def feature(self, image):
        return extract_masked_region_feature(image, mask_applied=True)

    def model(self, anchor=(0.125, 0.125, 0.375, 0.525), *, conflicting=False, size=64):
        first, second = self.icon(size=size), self.icon(
            size=size, kind="cross", color=(25, 90, 220),
        )
        f1, f2 = self.feature(first), self.feature(second)
        first.close(); second.close()
        rows = [
            VisualExample(1, f1, 1, "warning", 0, 1, None, anchor, "no_action"),
            VisualExample(2, f1, 1, "warning", 50, 1, None, anchor, "no_action"),
            VisualExample(3, f2, 2, "safe", 0, 2, None, anchor, "no_action"),
            VisualExample(4, f2, 2, "safe", 50, 2, None, anchor, "no_action"),
        ]
        if conflicting:
            rows.extend((
                VisualExample(5, f1, 2, "safe", 0, 3, None, anchor, "no_action"),
                VisualExample(6, f1, 2, "safe", 50, 3, None, anchor, "no_action"),
            ))
        return VisualTeachingModel.fit(tuple(rows))

    def frame_with_icons(self, positions, *, size=(256, 160), icon_size=64,
                         color=(220, 30, 30), kind="eight", brightness=1.0):
        frame = Image.new("RGB", size, (20, 20, 20))
        icon = self.icon(color=color, size=icon_size, kind=kind)
        for position in positions:
            frame.paste(icon, position)
        icon.close()
        if brightness != 1.0:
            bright = frame.point(lambda value: min(255, round(value * brightness)))
            frame.close()
            return bright
        return frame

    def run_search(self, frame, model=None, **kwargs):
        budget_ms = kwargs.pop("budget_ms", 5000)
        model = model or self.model()
        original_region = kwargs.pop(
            "original_region",
            project_region(frame.size, model.normalized_region_anchor),
        )
        return search_visual_label(
            frame, (), model, 1, scope_current=True,
            original_region=original_region, budget_ms=budget_ms, **kwargs,
        )

    def test_non_grid_move_is_precise_and_does_not_mutate_input_or_model(self):
        model = self.model()
        probe_image = self.icon()
        probe = self.feature(probe_image)
        probe_image.close()
        model.reset()
        self.assertEqual(model.observe(0, probe).status, "supported")
        frame = self.frame_with_icons(((109, 53),))
        before = frame.tobytes()
        examples = model.examples
        result = self.run_search(frame, model)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.label_id, 1)
        self.assertGreaterEqual(result.support_count, 2)
        self.assertIsNotNone(result.distance)
        self.assertIsNotNone(result.margin)
        self.assertLessEqual(abs(result.region[0] - 109), 4)
        self.assertLessEqual(abs(result.region[1] - 53), 4)
        self.assertLessEqual(abs(result.region[2] - 173), 4)
        self.assertLessEqual(abs(result.region[3] - 117), 4)
        self.assertEqual(model.examples, examples)
        self.assertEqual(model.observe(100, probe).status, "supported")
        self.assertEqual(frame.tobytes(), before)
        self.assertFalse(result.coverage.every_pixel_checked)
        frame.close()

    def test_exact_original_frame_returns_exact_original_box_as_unchanged(self):
        frame = self.frame_with_icons(((32, 20),))
        result = self.run_search(frame)
        self.assertEqual(result.status, "unchanged")
        self.assertEqual(result.region, (32, 20, 96, 84))
        frame.close()

    def test_four_corners_and_adjacent_position_are_searchable(self):
        model = self.model()
        for position in ((0, 0), (192, 0), (0, 96), (192, 96), (36, 20)):
            frame = self.frame_with_icons((position,))
            result = self.run_search(frame, model)
            self.assertIn(result.status, ("supported", "unchanged"))
            self.assertIsNotNone(result.region)
            if result.region == (32, 20, 96, 84):
                self.assertEqual(result.status, "unchanged")
            else:
                self.assertEqual(result.status, "supported")
            frame.close()

    def test_true_rescaled_brightened_icon_is_supported_with_bounded_box_error(self):
        model = self.model()
        frame = self.frame_with_icons(((112, 40),), icon_size=80, brightness=1.15)
        result = self.run_search(frame, model)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.label_id, 1)
        self.assertLessEqual(abs(result.region[0] - 112), 8)
        self.assertLessEqual(abs(result.region[1] - 40), 8)
        frame.close()

    def test_075_scale_and_one_pixel_move_return_actual_regions(self):
        model = self.model()
        scaled = self.frame_with_icons(((111, 51),), icon_size=48)
        result = self.run_search(scaled, model)
        self.assertEqual(result.status, "supported")
        self.assertLessEqual(abs(result.region[0] - 111), 2)
        self.assertLessEqual(abs(result.region[1] - 51), 2)
        scaled.close()

        shifted = self.frame_with_icons(((33, 20),))
        one_pixel = self.run_search(shifted, model)
        self.assertEqual(one_pixel.status, "supported")
        self.assertEqual(one_pixel.region, (33, 20, 97, 84))
        shifted.close()

    def test_one_pixel_move_from_asymmetric_anchor_is_not_reported_unchanged(self):
        frame_size = (257, 163)
        frame_width, frame_height = frame_size
        origin = (26, 16, 91, 77)
        anchor = (
            origin[0] / frame_width, origin[1] / frame_height,
            origin[2] / frame_width, origin[3] / frame_height,
        )

        def asymmetric_icon(kind):
            icon = Image.new("RGB", (65, 61), (20, 20, 20))
            draw = ImageDraw.Draw(icon)
            if kind == "warning":
                for box in ((3, 4, 39, 10), (3, 4, 9, 37), (22, 27, 40, 35),
                            (35, 27, 42, 50), (16, 44, 50, 51), (48, 7, 61, 18)):
                    draw.rectangle(box, fill=(220, 30, 30))
                draw.polygon(((8, 44), (13, 38), (18, 44)), fill=(255, 170, 20))
            else:
                draw.rectangle((7, 25, 57, 35), fill=(25, 90, 220))
                draw.rectangle((25, 5, 35, 55), fill=(25, 90, 220))
            return icon

        warning = asymmetric_icon("warning")
        safe = asymmetric_icon("safe")
        try:
            rows = (
                VisualExample(1, self.feature(warning), 1, "warning", 0, 1,
                              None, anchor, "no_action"),
                VisualExample(2, self.feature(warning), 1, "warning", 50, 1,
                              None, anchor, "no_action"),
                VisualExample(3, self.feature(safe), 2, "safe", 0, 2,
                              None, anchor, "no_action"),
                VisualExample(4, self.feature(safe), 2, "safe", 50, 2,
                              None, anchor, "no_action"),
            )
            model = VisualTeachingModel.fit(rows)
        finally:
            warning.close()
            safe.close()

        def frame_at(position):
            frame = Image.new("RGB", frame_size, (20, 20, 20))
            icon = asymmetric_icon("warning")
            try:
                frame.paste(icon, position)
            finally:
                icon.close()
            return frame

        unchanged_frame = frame_at(origin[:2])
        shifted_frame = frame_at((origin[0], origin[1] + 1))
        try:
            unchanged = self.run_search(
                unchanged_frame, model, original_region=origin,
            )
            self.assertEqual(unchanged.status, "unchanged")
            self.assertEqual(unchanged.region, origin)

            shifted_crop = shifted_frame.crop((
                origin[0], origin[1] + 1, origin[2], origin[3] + 1,
            ))
            try:
                direct_feature = self.feature(shifted_crop)
            finally:
                shifted_crop.close()
            model.reset()
            direct_prediction = model.observe(0, direct_feature)
            self.assertEqual(direct_prediction.status, "supported")
            self.assertEqual(direct_prediction.distance, 0.0)

            moved = self.run_search(
                shifted_frame, model, original_region=origin,
            )
            self.assertEqual(moved.status, "supported")
            self.assertEqual(moved.region, (origin[0], origin[1] + 1,
                                            origin[2], origin[3] + 1))
        finally:
            unchanged_frame.close()
            shifted_frame.close()

    def test_40px_target_on_bottom_left_edge_is_found(self):
        anchor = (0.125, 0.125, 0.28125, 0.375)
        model = self.model(anchor=anchor, size=40)
        frame = self.frame_with_icons(((0, 120),), size=(256, 160), icon_size=40)
        result = self.run_search(frame, model)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.region, (0, 120, 40, 160))
        frame.close()

    def test_720p_frame_finds_40px_target_without_increasing_bounds(self):
        anchor = (0.1, 0.1, 0.13125, 0.1555556)
        model = self.model(anchor=anchor, size=40)
        frame = self.frame_with_icons(((640, 300),), size=(1280, 720), icon_size=40)
        result = self.run_search(frame, model)
        self.assertEqual(result.status, "supported")
        self.assertLessEqual(abs(result.region[0] - 640), 2)
        self.assertLessEqual(abs(result.region[1] - 300), 2)
        self.assertGreater(result.coverage.coarse_positions_scored, 100_000)
        frame.close()

    def test_dark_and_bright_frames_preserve_the_same_label_gate(self):
        model = self.model()
        for brightness in (0.78, 1.18):
            with self.subTest(brightness=brightness):
                frame = self.frame_with_icons(
                    ((112, 40),), brightness=brightness,
                )
                result = self.run_search(frame, model)
                self.assertEqual(result.status, "supported")
                self.assertEqual(result.region, (112, 40, 176, 104))
                frame.close()

    def test_quick_luma_bound_preserves_every_supported_training_variant(self):
        model = self.model()
        target_grids = tuple(dict.fromkeys(
            row.feature.luma_grid for row in model.examples if row.label_id == 1
        ))
        self.assertFalse(_frame_search._may_reach_target_support(
            model.examples[2].feature.luma_grid, target_grids,
        ))
        blue = self.icon(color=(25, 90, 220), kind="cross")
        blue_luma = blue.convert("L", (0.2126, 0.7152, 0.0722, 0))
        try:
            self.assertFalse(_frame_search._may_reach_target_feature(
                _frame_search._quick_luma_grid(blue_luma, (0, 0, 64, 64)),
                _frame_search._quick_chroma_grid(blue, (0, 0, 64, 64)),
                (0, 0, 64, 64), tuple(dict.fromkeys(
                    row.feature for row in model.examples if row.label_id == 1
                )),
            ))
        finally:
            blue.close()
            blue_luma.close()
        supported_variants = 0
        matrix = (0.2126, 0.7152, 0.0722, 0)
        for size in (48, 58, 64, 70, 80):
            base = self.icon(size=size)
            for brightness in (0.78, 1.0, 1.18):
                image = (base.copy() if brightness == 1.0 else base.point(
                    lambda value: min(255, round(value * brightness)),
                ))
                gray = image.convert("L", matrix)
                try:
                    quick = _frame_search._quick_luma_grid(
                        gray, (0, 0, size, size),
                    )
                    chroma = _frame_search._quick_chroma_grid(
                        image, (0, 0, size, size),
                    )
                    feature = self.feature(image)
                    if size == 64 and brightness == 1.0:
                        self.assertEqual(chroma, feature.chroma_grid)
                    model.reset()
                    prediction = model.observe(0, feature)
                    if prediction.status == "supported" and prediction.label_id == 1:
                        supported_variants += 1
                        self.assertTrue(_frame_search._may_reach_target_support(
                            quick, target_grids,
                        ))
                        self.assertTrue(_frame_search._may_reach_target_feature(
                            quick, chroma, (0, 0, size, size), tuple(dict.fromkeys(
                                row.feature for row in model.examples if row.label_id == 1
                            )),
                        ))
                finally:
                    image.close()
                    gray.close()
            base.close()
        self.assertGreater(supported_variants, 0)

    def test_1080p_desktop_frame_finds_small_moved_target(self):
        model = self.model(anchor=(0.1, 0.1, 0.1333333, 0.1592593))
        frame = self.frame_with_icons(
            ((1606, 856),), size=(1920, 1080),
        )
        result = search_visual_label(
            frame, (), model, 1, scope_current=True,
            original_region=(192, 108, 256, 172), budget_ms=5000,
        )
        self.assertEqual(result.status, "supported")
        self.assertLessEqual(abs(result.region[0] - 1606), 4)
        self.assertLessEqual(abs(result.region[1] - 856), 4)
        self.assertGreater(result.coverage.coarse_positions_scored, 1_000_000)
        frame.close()

    def test_two_instances_are_ambiguous_and_never_return_a_position(self):
        frame = self.frame_with_icons(((96, 32), (168, 32)))
        result = self.run_search(frame)
        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.region)
        self.assertLess(result.coverage.completed_scales,
                        result.coverage.planned_scales)
        self.assertFalse(result.coverage.coarse_grid_exhaustive)
        self.assertIn("two independently supported locations",
                      result.coverage.detail)
        frame.close()

    def test_touching_instances_remain_ambiguous(self):
        frame = self.frame_with_icons(((96, 32), (160, 32)))
        result = self.run_search(frame)
        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.region)
        frame.close()

    def test_dense_repeated_candidates_return_ambiguous_after_two_confirmed(self):
        anchor = (0.0625, 0.0666667, 0.1425, 0.1733333)
        model = self.model(anchor=anchor)
        frame = Image.new("RGB", (800, 600), (20, 20, 20))
        icon = self.icon()
        try:
            for y in (10, 100, 190, 280, 370, 460):
                for x in (10, 100, 190, 280, 370, 460, 550, 640, 730):
                    frame.paste(icon, (x, y))
            result = self.run_search(frame, model)
        finally:
            frame.close()
            icon.close()
        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.region)
        self.assertLessEqual(result.coverage.descriptor_checks,
                             _frame_search.MAX_DESCRIPTOR_CHECKS)
        self.assertIn("two independently supported locations",
                      result.coverage.detail)

    def test_same_luminance_clutter_uses_color_bound_and_stays_fail_closed(self):
        size = (800, 600)
        anchor = (32 / size[0], 20 / size[1], 96 / size[0], 84 / size[1])
        positions = [
            (10 + x * 130, 10 + y * 140)
            for y in range(4) for x in range(6)
        ]
        red = self.icon()
        blue = self.icon(color=(0, 110, 200))
        try:
            for target_count in (0, 2):
                frame = Image.new("RGB", size, (20, 20, 20))
                try:
                    for index, position in enumerate(positions):
                        frame.paste(red if index < target_count else blue, position)
                    result = self.run_search(
                        frame, self.model(anchor=anchor), budget_ms=5000,
                    )
                    self.assertIsNone(result.region)
                    if target_count:
                        self.assertEqual(result.status, "ambiguous")
                        self.assertLess(result.coverage.descriptor_checks, 32)
                        self.assertIn("two independently supported locations",
                                      result.coverage.detail)
                    else:
                        self.assertEqual(result.status, "budget_exhausted")
                        self.assertIsNone(result.label_id)
                        self.assertEqual(result.coverage.descriptor_checks, 0)
                finally:
                    frame.close()
        finally:
            red.close()
            blue.close()

    def test_cross_label_conflict_and_unknown_shape_refuse(self):
        frame = self.frame_with_icons(((112, 40),))
        conflict = self.run_search(frame, self.model(conflicting=True))
        self.assertEqual(conflict.status, "conflict")
        self.assertIsNone(conflict.region)
        frame.close()
        triangle = self.frame_with_icons(((112, 40),), kind="triangle")
        unknown = self.run_search(triangle)
        self.assertIn(unknown.status, ("unknown", "conflict"))
        self.assertIsNone(unknown.region)
        with patch.object(_frame_search, "PAIR_THRESHOLD", 1.01):
            fallback_unknown = self.run_search(triangle)
        self.assertIn(fallback_unknown.status, ("unknown", "conflict"))
        self.assertIsNone(fallback_unknown.region)
        triangle.close()

    def test_known_other_label_and_similar_color_icon_do_not_match_target_label(self):
        frame = self.frame_with_icons(((112, 40),), color=(25, 90, 220), kind="cross")
        result = self.run_search(frame)
        self.assertNotEqual(result.label_id, 1)
        self.assertIsNone(result.region)
        frame.close()
        red = self.icon()
        blue = self.icon(color=(80, 55, 215))
        red_feature, blue_feature = self.feature(red), self.feature(blue)
        red.close(); blue.close()
        anchor = (0.125, 0.125, 0.375, 0.525)
        color_model = VisualTeachingModel.fit((
            VisualExample(1, red_feature, 1, "red", 0, 1, None, anchor, "no_action"),
            VisualExample(2, red_feature, 1, "red", 50, 1, None, anchor, "no_action"),
            VisualExample(3, blue_feature, 2, "blue", 0, 2, None, anchor, "no_action"),
            VisualExample(4, blue_feature, 2, "blue", 50, 2, None, anchor, "no_action"),
        ))
        blue_frame = self.frame_with_icons(((112, 40),), color=(80, 55, 215))
        color_result = self.run_search(blue_frame, color_model)
        self.assertNotEqual(color_result.label_id, 1)
        self.assertIsNone(color_result.region)
        blue_frame.close()

    def test_same_luminance_different_color_is_rejected_by_model(self):
        red = self.icon(color=(220, 30, 30))
        blue = self.icon(color=(0, 110, 200))
        red_luma = red.convert("L")
        blue_luma = blue.convert("L")
        self.assertLessEqual(abs(red_luma.getpixel((32, 14))
                                 - blue_luma.getpixel((32, 14))), 1)
        red_feature, blue_feature = self.feature(red), self.feature(blue)
        red.close(); blue.close(); red_luma.close(); blue_luma.close()
        anchor = (0.125, 0.125, 0.375, 0.525)
        model = VisualTeachingModel.fit((
            VisualExample(1, red_feature, 1, "red", 0, 1, None, anchor, "no_action"),
            VisualExample(2, red_feature, 1, "red", 50, 1, None, anchor, "no_action"),
            VisualExample(3, blue_feature, 2, "blue", 0, 2, None, anchor, "no_action"),
            VisualExample(4, blue_feature, 2, "blue", 50, 2, None, anchor, "no_action"),
        ))
        blue_frame = self.frame_with_icons(
            ((112, 40),), color=(0, 110, 200),
        )
        result = self.run_search(blue_frame, model)
        self.assertIn(result.status, ("unknown", "conflict"))
        self.assertIsNone(result.region)
        blue_frame.close()

    def test_masks_and_transparency_block_candidates_and_report_coverage(self):
        frame = self.frame_with_icons(((112, 40),))
        masked = search_visual_label(frame, ((108, 36, 176, 104),), self.model(), 1,
                                     scope_current=True, original_region=(32, 20, 96, 84),
                                     budget_ms=5000)
        self.assertEqual(masked.status, "unknown")
        self.assertIsNone(masked.region)
        self.assertEqual(masked.coverage.masked_pixels, 68 * 68)
        frame.close()
        transparent = Image.new("RGBA", (256, 160), (255, 0, 255, 0))
        ImageDraw.Draw(transparent).rectangle((112, 40, 175, 103), fill=(220, 30, 30, 0))
        alpha_result = self.run_search(transparent)
        self.assertEqual(alpha_result.status, "unknown")
        self.assertIsNone(alpha_result.region)
        self.assertGreater(alpha_result.coverage.transparent_pixels, 0)
        self.assertLess(alpha_result.coverage.visible_pixels, alpha_result.coverage.total_pixels)
        transparent.close()

    def test_opaque_target_on_transparent_canvas_is_searchable(self):
        frame = Image.new("RGBA", (256, 160), (255, 0, 255, 0))
        icon = self.icon()
        try:
            frame.paste(icon, (112, 40))
        finally:
            icon.close()
        with patch.object(_frame_search, "PAIR_THRESHOLD", 1.01), patch.object(
            _frame_search, "MIN_COARSE_SEEDS_FOR_FALLBACK", 0,
        ):
            result = self.run_search(frame)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.region, (112, 40, 176, 104))
        self.assertGreater(result.coverage.transparent_pixels, 0)
        frame.close()

    def test_lower_threshold_seed_fallback_can_find_target_outside_opaque_bounds(self):
        frame = Image.new("RGBA", (256, 160), (255, 0, 255, 0))
        icon = self.icon()
        try:
            frame.paste(icon, (112, 40))
        finally:
            icon.close()
        ImageDraw.Draw(frame).point((0, 0), fill=(255, 255, 255, 255))
        with patch.object(_frame_search, "PAIR_THRESHOLD", 1.01):
            result = self.run_search(frame)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.region, (112, 40, 176, 104))
        frame.close()

    def test_masked_and_fully_transparent_sentinels_are_not_observed(self):
        model = self.model()
        frame = Image.new("RGB", (256, 160), (20, 20, 20))
        pattern = self.icon()
        frame.paste(pattern, (112, 40))
        pattern.close()
        masked = search_visual_label(
            frame, ((112, 40, 176, 104),), model, 1, scope_current=True,
            original_region=(32, 20, 96, 84), budget_ms=5000,
        )
        self.assertIsNone(masked.region)
        frame.close()

        transparent = Image.new("RGBA", (256, 160), (20, 20, 20, 255))
        hidden_pattern = self.icon()
        transparent.paste(hidden_pattern, (112, 40))
        hidden_pattern.close()
        alpha = transparent.getchannel("A")
        ImageDraw.Draw(alpha).rectangle((112, 40, 175, 103), fill=0)
        transparent.putalpha(alpha)
        alpha.close()
        result = self.run_search(transparent, model)
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.region)
        self.assertEqual(result.coverage.transparent_pixels, 64 * 64)
        transparent.close()

    def test_stale_bounds_cancellation_budget_and_untrained_label_fail_closed(self):
        frame = self.frame_with_icons(((96, 40),))
        model = self.model()
        with self.assertRaises(PermissionError):
            search_visual_label(frame, (), model, 1, scope_current=False)
        with self.assertRaises(ValueError):
            search_visual_label(frame, (), model, 1, scope_current=True,
                                original_region=(True, 0, 64, 64))
        oversized = Image.new("RGB", (8193, 20), (0, 0, 0))
        with self.assertRaises(ValueError):
            search_visual_label(oversized, (), model, 1, scope_current=True)
        oversized.close()
        cancelled = self.run_search(frame, model, cancelled=lambda: True)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertIsNone(cancelled.region)
        ticks = iter((10.0, 10.1, 10.2, 10.3))
        limited = self.run_search(frame, model, clock=lambda: next(ticks), budget_ms=50)
        self.assertEqual(limited.status, "budget_exhausted")
        self.assertIsNone(limited.region)
        with self.assertRaises(ValueError):
            search_visual_label(frame, (), model, 9, scope_current=True)
        empty = Image.new("RGB", (256, 160), (20, 20, 20))
        unknown = self.run_search(empty, model)
        self.assertEqual(unknown.status, "unknown")
        self.assertIsNone(unknown.region)
        empty.close(); frame.close()

    def test_descriptor_cap_is_checked_before_each_attempt_and_counts_failures(self):
        frame = self.frame_with_icons(((112, 40),))
        model = self.model()
        with patch.object(_frame_search, "MAX_DESCRIPTOR_CHECKS", 1):
            result = self.run_search(frame, model)
        self.assertEqual(result.status, "budget_exhausted")
        self.assertEqual(result.coverage.descriptor_checks, 1)
        self.assertLessEqual(result.coverage.descriptor_checks, 1)

        with patch.object(_frame_search, "MAX_DESCRIPTOR_CHECKS", 1), patch.object(
            _frame_search._teaching, "extract_masked_region_feature",
            side_effect=ValueError("synthetic low contrast"),
        ):
            failed = self.run_search(frame, model)
        self.assertEqual(failed.status, "budget_exhausted")
        self.assertEqual(failed.coverage.descriptor_checks, 1)
        frame.close()

    def test_origin_feature_failure_is_counted_within_descriptor_cap(self):
        model = self.model()
        blank = Image.new("RGB", (256, 160), (20, 20, 20))
        with patch.object(_frame_search, "MAX_DESCRIPTOR_CHECKS", 1):
            result = self.run_search(blank, model)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.coverage.descriptor_checks, 1)
        blank.close()


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
