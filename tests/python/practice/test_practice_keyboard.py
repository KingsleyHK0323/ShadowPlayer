"""Synthetic tests for the immutable keyboard practice policy.

OpenAI-Codex_ml_practice
"""

from __future__ import annotations

import copy
import math
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.practice.practice_keyboard import (
    KeyboardPracticePolicy,
    _Leaf,
    _Split,
)


def sources(count: int) -> list[str]:
    return ["manual_keyboard"] * count


def boundary_rows() -> list[tuple[int, int, int, int]]:
    rows = []
    for index in range(11):
        rows.append((index, 40 + index, 80 + index, -1))
    for index in range(11):
        rows.append((11 + index, 60 + index, 100 + index, 1))
    return rows


def separated_rows(left_count: int = 5, left_actions=None, right_count: int = 15,
                   right_action: int = 1) -> list[tuple[int, float, int, int]]:
    if left_actions is None:
        left_actions = [-1] * left_count
    rows = []
    for index, action in enumerate(left_actions):
        rows.append((index, 10.0 + index * 0.1, 50, action))
    for index in range(right_count):
        rows.append((left_count + index, 200 + index, 250, right_action))
    return rows


def tree_depth(node) -> int:
    if isinstance(node, _Leaf):
        return 0
    return 1 + max(tree_depth(node.left), tree_depth(node.right))


class KeyboardPracticePolicyTests(unittest.TestCase):
    def fit(self, rows):
        return KeyboardPracticePolicy.fit(rows, sample_sources=sources(len(rows)))

    def test_dx_then_dy_tie_break_and_inclusive_left_boundary(self):
        rows = boundary_rows()
        policy = self.fit(rows)
        self.assertIsInstance(policy._root, _Split)
        self.assertEqual(policy._root.feature, 0)
        self.assertEqual(policy._root.threshold, 55.0)
        self.assertEqual(policy.predict_supported_with_reason(55.0, 95.0), (-1, "supported"))
        self.assertEqual(policy.predict_supported_with_reason(55.0001, 95.0), (1, "supported"))

    def test_exact_weighted_gini_tie_chooses_lowest_threshold(self):
        actions = [-1] * 5 + [1] * 2 + [-1] * 5
        rows = [(index, index, 100, action) for index, action in enumerate(actions)]
        policy = self.fit(rows)
        self.assertIsInstance(policy._root, _Split)
        self.assertEqual(policy._root.feature, 0)
        self.assertEqual(policy._root.threshold, 4.5)

    def test_adjacent_float_midpoint_keeps_observations_on_their_counted_sides(self):
        lower = math.nextafter(1.0, 0.0)
        upper = 1.0
        rows = [(index, lower, 50, -1) for index in range(6)]
        rows.extend((index + 6, upper, 50, 1) for index in range(6))
        policy = self.fit(rows)
        self.assertIsInstance(policy._root, _Split)
        self.assertLessEqual(lower, policy._root.threshold)
        self.assertLess(policy._root.threshold, upper)
        self.assertEqual(policy.predict_supported_with_reason(lower, 50), (-1, "supported"))
        self.assertEqual(policy.predict_supported_with_reason(upper, 50), (1, "supported"))

    def test_root_depth_and_minimum_leaf_size(self):
        rows = boundary_rows()
        policy = self.fit(rows)
        self.assertEqual(tree_depth(policy._root), 1)
        self.assertIsInstance(policy._root.left, _Leaf)
        self.assertIsInstance(policy._root.right, _Leaf)
        self.assertEqual(len(policy._root.left.sample_indices), 11)
        self.assertEqual(len(policy._root.right.sample_indices), 11)

    def test_purity_accepts_exactly_eighty_percent_in_both_required_sets(self):
        rows = separated_rows(left_actions=[-1, -1, -1, -1, 1], right_count=15)
        policy = self.fit(rows)
        self.assertEqual(policy.predict_supported_with_reason(10.2, 50), (-1, "supported"))

    def test_leaf_purity_below_eighty_percent_conflicts(self):
        rows = separated_rows(left_actions=[-1, -1, -1, -1, 1, 1], right_count=15,
                              right_action=-1)
        policy = self.fit(rows)
        self.assertEqual(policy.predict_supported_with_reason(10.2, 50), (None, "conflicting_actions"))

    def test_same_leaf_neighbors_below_eighty_percent_conflict_without_third_global_gate(self):
        # The root cannot isolate the four close samples into a child smaller than five.
        actions = [-1, -1, -1, 1] + [-1] * 8
        rows = []
        for index, action in enumerate(actions):
            dy = 50 if index < 4 else 250
            rows.append((index, 10.0 + index * 0.1, dy, action))
        policy = self.fit(rows)
        self.assertIsInstance(policy._root, _Split)
        self.assertEqual(policy.predict_supported_with_reason(10.15, 50), (None, "conflicting_actions"))

    def test_global_ellipse_with_opposite_leaf_is_not_a_third_purity_gate(self):
        policy = self.fit(boundary_rows())
        # The query ellipse covers both equally sized classes, but the chosen leaf is pure.
        self.assertEqual(policy.predict_supported_with_reason(55.0, 95.0), (-1, "supported"))

    def test_global_support_requires_three_and_current_leaf_also_requires_three(self):
        rows = [(0, 10.0, 100, -1), (1, 10.1, 100, -1)]
        rows.extend((index, 200 + index, 250, 1) for index in range(2, 12))
        policy = self.fit(rows)
        self.assertEqual(policy.predict_supported_with_reason(10.05, 100), (None, "insufficient_support"))

        rows = []
        rows.extend((index, 10.0 + index * 0.1, 100, -1) for index in range(2))
        rows.extend((index + 2, 20.0 + index * 0.1, 100, 1) for index in range(6))
        rows.extend((index + 8, 10.2 + index * 0.1, 250, -1) for index in range(4))
        policy = self.fit(rows)
        self.assertIsInstance(policy._root, _Split)
        self.assertEqual(policy.predict_supported_with_reason(15.0, 100), (None, "insufficient_support"))

    def test_exact_pose_conflict_precedes_tree_vote(self):
        rows = [(index, 25, 60, action) for index, action in enumerate([-1, 0, 1] * 4)]
        policy = self.fit(rows)
        self.assertIsInstance(policy._root, _Leaf)
        self.assertEqual(policy._root.action, -1)
        self.assertEqual(policy.predict_supported_with_reason(25, 60), (None, "conflicting_actions"))
        self.assertIsNone(policy.predict(25, 60))
        self.assertIsNone(policy.predict_supported(25, 60))

    def test_off_domain_query_is_unknown_without_teacher_fallback(self):
        policy = self.fit(boundary_rows())
        self.assertEqual(policy.predict_supported_with_reason(-450, 20), (None, "insufficient_support"))
        self.assertEqual(policy.predict_supported_with_reason(200, 10), (None, "insufficient_support"))

    def test_zero_and_positive_negative_actions_remain_integer_predictions(self):
        for action in (-1, 0, 1):
            rows = [(index, 10 + index * 0.1, 70, action) for index in range(12)]
            policy = self.fit(rows)
            prediction, reason = policy.predict_supported_with_reason(10.5, 70)
            self.assertEqual(reason, "supported")
            self.assertEqual(prediction, action)
            self.assertIs(type(prediction), int)
            self.assertEqual(policy.predict_supported(10.5, 70), prediction)
            self.assertEqual(policy.predict(10.5, 70), prediction)

    def test_numeric_limits_are_inclusive(self):
        rows = boundary_rows()
        rows[0] = (0, -480, 0, -1)
        rows[-1] = (3600, 480, 300, 1)
        policy = self.fit(rows)
        self.assertEqual(policy.sample_count, len(rows))

    def test_repeated_observations_are_allowed_but_conflicting_labels_are_unknown(self):
        rows = [(index, 10, 50, -1 if index < 6 else 1) for index in range(12)]
        policy = self.fit(rows)
        self.assertEqual(policy.sample_count, 12)
        self.assertEqual(policy.predict_supported_with_reason(10, 50), (None, "conflicting_actions"))

    def test_list_inputs_are_copied_and_policy_leaves_are_immutable(self):
        rows = [list(row) for row in boundary_rows()]
        provenance = sources(len(rows))
        policy = KeyboardPracticePolicy.fit(rows, sample_sources=provenance)
        original_digest = policy.sha256
        rows[0][1] = 470
        provenance[0] = "manual_pointer"
        self.assertEqual(policy.sha256, original_digest)
        self.assertEqual(policy.sample_count, 22)
        self.assertIs(copy.deepcopy(policy), policy)
        with self.assertRaises(AttributeError):
            policy._root = None
        with self.assertRaises((AttributeError, TypeError)):
            policy._root.threshold = 1.0
        with self.assertRaises(AttributeError):
            del policy._root.threshold
        with self.assertRaises(AttributeError):
            del policy._root
        self.assertTrue(copy.deepcopy(policy).ready)
        with self.assertRaises(TypeError):
            KeyboardPracticePolicy(None, (), frozenset(), "0" * 64, _seal=object())

    def test_digest_is_lowercase_sha256_and_preserves_numeric_types(self):
        rows = boundary_rows()
        left = self.fit(rows)
        typed = list(rows)
        typed[0] = (float(rows[0][0]), rows[0][1], rows[0][2], rows[0][3])
        right = self.fit(typed)
        self.assertEqual(len(left.sha256), 64)
        self.assertTrue(all(char in "0123456789abcdef" for char in left.sha256))
        self.assertNotEqual(left.sha256, right.sha256)
        self.assertIs(left.ready, True)
        self.assertEqual(left.sample_count, len(rows))

    def test_rejects_invalid_bounds_types_times_sources_and_actions(self):
        good = boundary_rows()
        invalid_rows = (
            (0, True, 20, -1),
            (0, 20, False, -1),
            (True, 20, 30, -1),
            (0, float("nan"), 20, -1),
            (0, 20, float("inf"), -1),
            (0, 20, -0.1, -1),
            (0, 481, 20, -1),
            (0, 20, 301, -1),
            (3601, 20, 30, -1),
            (0, 20, 30, True),
            (0, 20, 30, 1.0),
            (0, 20, 30, 2),
            (0, 10**500, 20, -1),
        )
        for row in invalid_rows:
            rows = list(good)
            rows[0] = row
            with self.subTest(row=row):
                with self.assertRaises(ValueError):
                    self.fit(rows)

        rows = list(good)
        rows[0] = (20, rows[0][1], rows[0][2], rows[0][3])
        rows[1] = (19, rows[1][1], rows[1][2], rows[1][3])
        with self.assertRaisesRegex(ValueError, "nondecreasing"):
            self.fit(rows)
        with self.assertRaises(ValueError):
            self.fit(good[:11])
        with self.assertRaises(ValueError):
            self.fit(good + [good[-1]] * 2027)
        with self.assertRaises(ValueError):
            KeyboardPracticePolicy.fit(good, sample_sources=sources(len(good) - 1))
        mixed = sources(len(good))
        mixed[3] = "manual_pointer"
        with self.assertRaisesRegex(ValueError, "manual_keyboard"):
            KeyboardPracticePolicy.fit(good, sample_sources=mixed)
        with self.assertRaises(ValueError):
            KeyboardPracticePolicy.fit(iter(good), sample_sources=sources(len(good)))

    def test_2048_rows_fit_with_bounded_depth(self):
        rows = []
        actions = (-1, 0, 1)
        for index in range(2048):
            dx = (index % 961) - 480
            dy = (index * 7) % 301
            rows.append((index * 0.25, dx, dy, actions[(index // 13) % 3]))
        started = time.perf_counter()
        policy = self.fit(rows)
        elapsed = time.perf_counter() - started
        self.assertEqual(policy.sample_count, 2048)
        self.assertLessEqual(tree_depth(policy._root), 5)
        self.assertLess(elapsed, 12.0)

    def test_v4_v5_in_memory_package_reload_rebuilds_same_policy(self):
        from shadowplayer_worker.learning.learning_package import (
            _load_package_bytes,
            prepare_package_preview,
        )
        from shadowplayer_worker.learning.play_style import PlayStyle

        source_policy = PlayStyle()
        for row in boundary_rows():
            timestamp, dx, dy, action = row
            source_policy.record(timestamp / 30, dx, dy, action)
        self.assertTrue(source_policy.train())
        typed_rows = source_policy.trained_samples()
        expected = KeyboardPracticePolicy.fit(typed_rows, sample_sources=sources(len(typed_rows)))

        previews = (
            prepare_package_preview(source_policy, source_category="manual_keyboard",
                                    consent_scope="this_local_export_only"),
            prepare_package_preview(source_policy, source_category="manual_keyboard",
                                    consent_scope="this_local_export_only",
                                    sample_sources=sources(len(typed_rows))),
        )
        self.assertEqual([preview.entries[0].name for preview in previews],
                         ["manifest.json", "manifest.json"])
        for expected_version, preview in zip((4, 5), previews):
            loaded = _load_package_bytes(preview.data)
            self.assertEqual(loaded.package_version, expected_version)
            restored = loaded if isinstance(loaded, PlayStyle) else loaded.model
            rebuilt = KeyboardPracticePolicy.fit(
                restored.trained_samples(), sample_sources=sources(restored.sample_count)
            )
            self.assertEqual(rebuilt.sha256, expected.sha256)
            for dx, dy in ((45, 85), (65, 105), (200, 250)):
                self.assertEqual(rebuilt.predict_supported_with_reason(dx, dy),
                                 expected.predict_supported_with_reason(dx, dy))


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
