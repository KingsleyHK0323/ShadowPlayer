"""Synthetic checks for Teach observation review. OpenAI-Codex."""

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.teaching.teach_review import (
    MAX_ROWS, filter_teach_review, navigate_teach_review, review_teach_rows,
)

KEY = "manual_keyboard"
POINTER = "manual_pointer"
PAD = "manual_game_controller"
MIXED = "mixed"


def rows_for(actions):
    return tuple((i / 10, float(i), 20.0, action) for i, action in enumerate(actions))


class TeachReviewTests(unittest.TestCase):
    def test_direction_zero_and_magnitude_have_separate_meanings(self):
        rows = rows_for((0, 0.0, -0.0, -1, -0.5, -0.25, 1, 0, 0.5, 0.5))
        review = review_teach_rows(rows, (KEY,) * len(rows))
        self.assertEqual(review.direction_indices, (3, 6, 7, 8))
        self.assertEqual(review.reversal_indices, (6,))
        self.assertEqual(review.zero_start_indices, (0, 7))
        self.assertEqual(review.zero_indices, (0, 1, 2, 7))
        self.assertEqual((review.entered_zero_count, review.left_zero_count), (1, 2))
        self.assertEqual(review.magnitude_change_count, 2)
        self.assertTrue(review.rows[1].action_type_changed)
        self.assertEqual(review.rows[2].direction, 0)
        self.assertFalse(review.rows[4].direction_changed)
        self.assertTrue(review.rows[4].magnitude_changed)
        self.assertIs(type(review.rows[0].action), int)
        self.assertIs(type(review.rows[1].action), float)

    def test_time_and_original_neighbours_survive_filtering(self):
        rows = ((0, 0, 5, -1), (0, 2, 7, 1), (0.25, 4, 8, 0),
                (0.5, 8, 10, -0.5), (1, 10, 11, 1))
        review = review_teach_rows(rows, (KEY, POINTER, MIXED, PAD, KEY))
        self.assertIsNone(review.rows[0].previous_index)
        self.assertIsNone(review.rows[0].elapsed_ms)
        self.assertEqual(review.rows[1].elapsed_ms, 0)
        self.assertEqual((review.rows[1].delta_dx, review.rows[1].delta_dy), (2, 2))
        self.assertTrue(review.rows[1].source_changed)
        self.assertEqual(filter_teach_review(review, view="reversals", source=KEY), (4,))
        self.assertEqual(filter_teach_review(review, view="reversals", source=POINTER), (1,))
        self.assertEqual(filter_teach_review(review, source=KEY), (0, 4))
        self.assertEqual(review.rows[4].previous_index, 3)
        self.assertEqual(review.rows[4].elapsed_ms, 500)
        self.assertEqual(dict(review.source_counts), {KEY: 2, POINTER: 1, MIXED: 1, PAD: 1})

    def test_segment_boundaries_do_not_claim_transitions(self):
        rows = rows_for((1, -1, 0, 0, 1, -1, 0))
        review = review_teach_rows(rows, (KEY,) * 7, segment_starts=(0, 1, 3, 5))
        self.assertEqual(review.direction_indices, (2, 4, 6))
        self.assertEqual(review.reversal_indices, ())
        self.assertEqual(review.zero_start_indices, (2, 3, 6))
        for index in (1, 3, 5):
            row = review.rows[index]
            self.assertTrue(row.segment_start)
            self.assertFalse(row.direction_changed)
            self.assertFalse(row.source_changed)
            self.assertIsNone(row.delta_dx)
            self.assertEqual(row.previous_index, index - 1)
            self.assertIsNotNone(row.elapsed_ms)

    def test_navigation_uses_original_indices_and_does_not_wrap(self):
        indices = (0, 3, 7)
        self.assertEqual(navigate_teach_review(indices, None, 1), 0)
        self.assertEqual(navigate_teach_review(indices, None, -1), 7)
        self.assertEqual(navigate_teach_review(indices, 2, 1), 3)
        self.assertEqual(navigate_teach_review(indices, 2, -1), 0)
        self.assertEqual(navigate_teach_review(indices, 3, 1), 7)
        self.assertIsNone(navigate_teach_review(indices, 0, -1))
        self.assertIsNone(navigate_teach_review(indices, 7, 1))
        self.assertIsNone(navigate_teach_review((), None, 1))
        for invalid in ((1, 1), (2, 1), (True,), (MAX_ROWS,), [1]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                navigate_teach_review(invalid, None, 1)
        for current, step in ((True, 1), (0, True), (0, 0), (-1, 1)):
            with self.assertRaises(ValueError):
                navigate_teach_review(indices, current, step)

    def test_empty_constant_and_capacity(self):
        empty = review_teach_rows((), ())
        self.assertEqual(filter_teach_review(empty), ())
        self.assertEqual(empty.zero_start_indices, ())
        rows = tuple((i, 0, 0, 0.0) for i in range(MAX_ROWS))
        review = review_teach_rows(rows, (MIXED,) * MAX_ROWS)
        self.assertEqual(len(review.rows), MAX_ROWS)
        self.assertEqual(review.zero_start_indices, (0,))
        self.assertEqual(len(review.zero_indices), MAX_ROWS)
        self.assertEqual(review.direction_indices, ())
        with self.assertRaises(ValueError):
            review_teach_rows(rows + ((MAX_ROWS, 0, 0, 0),), (KEY,) * (MAX_ROWS + 1))
        with self.assertRaises(FrozenInstanceError):
            review.rows[0].direction = 1
        with self.assertRaises(FrozenInstanceError):
            review.rows = ()

    def test_invalid_rows_sources_and_segments_are_rejected(self):
        good = ((0, 0, 0, 0),)
        for row in ((True, 0, 0, 0), (0, True, 0, 0), (0, 0, False, 0),
                    (0, 0, 0, True), (0, 0, 0, 2), (0, 0, 0, float("nan")),
                    (0, float("inf"), 0, 0), (0, 0, -1, 0), (0, 481, 0, 0),
                    (3601, 0, 0, 0), (0, 10**1000, 0, 0), (0, 0, 0), [0, 0, 0, 0]):
            with self.subTest(row_type=type(row)), self.assertRaises(ValueError):
                review_teach_rows((row,), (KEY,))
        for rows, sources in ((good, ()), (good, ("unknown",)), (good, (None,)),
                              (list(good), (KEY,)), (good, [KEY]),
                              (((1, 0, 0, 0), (0, 0, 0, 1)), (KEY, KEY))):
            with self.assertRaises(ValueError):
                review_teach_rows(rows, sources)
        for starts in ((1,), (0, 0), (False,), (0, 1), [0], (-1,)):
            with self.assertRaises(ValueError):
                review_teach_rows(good, (KEY,), segment_starts=starts)
        with self.assertRaises(ValueError):
            filter_teach_review(review_teach_rows(good, (KEY,)), source="unknown")
        with self.assertRaises(ValueError):
            filter_teach_review(review_teach_rows(good, (KEY,)), view="unknown")


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
