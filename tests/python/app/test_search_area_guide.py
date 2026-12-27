"""Headless search-area planning checks. OpenAI-Codex_SourceCode03."""

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.search_area_guide import AreaPlan, plan_search_area
from shadowplayer_worker.perception.visual_frame_search import SCOPED_SEARCH_SCALES
from shadowplayer_worker.perception.visual_screen_review import MAX_FRAME_DIMENSION, MAX_MASKS
from shadowplayer_worker.teaching.visual_teaching import MAX_REGION_DIMENSION


class SearchAreaGuideTests(unittest.TestCase):
    def test_large_areas_narrow_around_the_same_center_and_keep_fit(self):
        for bounds, anchor, size, narrowed in (
            ((11, 9, 891, 459), (64, 64), (880, 450), (371, 154, 531, 314)),
            ((0, 0, 1280, 720), (64, 64), (1280, 720), (560, 280, 720, 440)),
            ((100, 200, 980, 650), (65, 33), (880, 450), (458, 383, 621, 466)),
        ):
            with self.subTest(bounds=bounds, anchor=anchor):
                total = len(SCOPED_SEARCH_SCALES)
                plan = plan_search_area(bounds, anchor)
                self.assertEqual(plan, AreaPlan(*size, total, total, narrowed))
                self.assertEqual(plan_search_area(plan.narrowed, anchor).fitting_scales, total)

    # OpenAI-Codex_SourceCode04: test absolute pixel centers and inward edge clamping.
    def test_click_center_keeps_exact_dimensions_and_scale_fit_at_every_edge(self):
        bounds = (100, 50, 580, 400)
        anchor = (64, 64)
        for center, expected in (
            ((340, 225), (260, 145, 420, 305)),
            ((100, 50), (100, 50, 260, 210)),
            ((579, 50), (420, 50, 580, 210)),
            ((100, 399), (100, 240, 260, 400)),
            ((579, 399), (420, 240, 580, 400)),
        ):
            with self.subTest(center=center):
                plan = plan_search_area(bounds, anchor, center=center)
                self.assertEqual(plan.narrowed, expected)
                self.assertEqual(plan.fitting_scales, len(SCOPED_SEARCH_SCALES))
                self.assertEqual(plan_search_area(expected, anchor).fitting_scales, plan.fitting_scales)

    def test_click_center_respects_half_open_selection_and_existing_limits(self):
        bounds, anchor = (17, 29, 74, 310), (64, 64)
        plan = plan_search_area(bounds, anchor, center=(73, 309))
        self.assertEqual(plan.narrowed, (17, 150, 74, 310))
        self.assertEqual(plan_search_area(plan.narrowed, anchor).fitting_scales, 2)
        for center in ((16, 100), (74, 100), (30, 28), (30, 310)):
            with self.subTest(center=center):
                self.assertIsNone(plan_search_area(bounds, anchor, center=center).narrowed)
        for center in ((True, 100), (30, 29.0), (30,), [30, 29]):
            with self.subTest(center=center), self.assertRaises(ValueError):
                plan_search_area(bounds, anchor, center=center)
        self.assertIsNone(plan_search_area((0, 0, 47, 500), anchor, center=(10, 200)).narrowed)
        self.assertIsNone(plan_search_area((0, 0, 160, 160), anchor, center=(10, 20)).narrowed)
        with self.assertRaisesRegex(ValueError, "intersect"):
            plan_search_area((0, 0, 480, 350), anchor, center=(400, 300), masks=((0, 0, 1, 1),))

    def test_narrow_area_keeps_the_short_axis_and_original_fitting_scales(self):
        anchor = (64, 64)
        plan = plan_search_area((17, 29, 74, 310), anchor)
        self.assertEqual((plan.width, plan.height), (57, 281))
        self.assertEqual(plan.fitting_scales, 2)
        self.assertEqual(plan.narrowed, (17, 89, 74, 249))
        self.assertEqual(plan_search_area(plan.narrowed, anchor).fitting_scales, 2)

    def test_minimum_area_counts_scales_even_when_rounding_repeats_sizes(self):
        plan = plan_search_area((0, 0, 16, 16), (16, 16))
        self.assertEqual(plan, AreaPlan(16, 16, 4, len(SCOPED_SEARCH_SCALES), None))
        with self.assertRaises(FrozenInstanceError):
            plan.width = 17

    def test_patch_pixel_limit_removes_scales_that_would_otherwise_fit(self):
        anchor = (512, 512)
        plan = plan_search_area((0, 0, 1920, 1080), anchor)
        self.assertEqual(plan, AreaPlan(1920, 1080, 4, len(SCOPED_SEARCH_SCALES), (320, 0, 1600, 1080)))
        self.assertEqual(plan_search_area(plan.narrowed, anchor).fitting_scales, 4)

    def test_no_suggestion_without_a_fitting_scale_or_a_smaller_area(self):
        no_fit = plan_search_area((0, 0, 47, 500), (64, 64))
        self.assertEqual(no_fit, AreaPlan(47, 500, 0, len(SCOPED_SEARCH_SCALES), None))
        already_small = plan_search_area((0, 0, 100, 125), (64, 64))
        self.assertEqual(already_small.fitting_scales, len(SCOPED_SEARCH_SCALES))
        self.assertIsNone(already_small.narrowed)

    def test_masks_allow_shared_edges_but_reject_one_overlapping_pixel(self):
        bounds = (10, 20, 26, 36)
        touching = ((26, 20, 27, 36), (10, 36, 26, 37))
        self.assertEqual(plan_search_area(bounds, (16, 16), masks=touching),
                         plan_search_area(bounds, (16, 16)))
        with self.assertRaisesRegex(ValueError, "intersect"):
            plan_search_area(bounds, (16, 16), masks=((25, 35, 27, 37),))

    def test_mask_outside_the_narrowed_area_still_blocks_the_original_selection(self):
        with self.assertRaisesRegex(ValueError, "intersect"):
            plan_search_area((0, 0, 1280, 720), (64, 64), masks=((0, 0, 1, 1),))

    def test_invalid_or_excessive_geometry_is_rejected(self):
        valid_bounds, valid_anchor = (0, 0, 128, 128), (64, 64)
        for bounds in (
            (False, 0, 128, 128), (0, 0, 128.0, 128), (-1, 0, 128, 128),
            (0, 0, 15, 128), (0, 0, 128, 0), (0, 0, 128), (0, 0, float("inf"), 128),
            (0, 0, MAX_FRAME_DIMENSION + 1, 128),
            (0, 0, MAX_FRAME_DIMENSION, MAX_FRAME_DIMENSION),
        ):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                plan_search_area(bounds, valid_anchor)
        for anchor in (
            (True, 64), (64, 16.0), (15, 64), (64,), (MAX_REGION_DIMENSION + 1, 128),
            (513, 512), (1024, 16),
        ):
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                plan_search_area(valid_bounds, anchor)
        for masks in (
            None, ((False, 0, 1, 1),), ((128, 0, 128, 16),),
            ((128, 0, MAX_FRAME_DIMENSION + 1, 1),),
            ((128, 0, 129, 1),) * (MAX_MASKS + 1),
        ):
            with self.subTest(masks=masks), self.assertRaises(ValueError):
                plan_search_area(valid_bounds, valid_anchor, masks=masks)


if __name__ == "__main__":
    unittest.main()
