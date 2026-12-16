"""Synthetic fixtures for PlayStyle.

OpenAI-Codex_pixel_learning, OpenAI-Codex_beta_pose_policy.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning.play_style import PlayStyle


class PlayStyleTests(unittest.TestCase):
    def setUp(self):
        self.policy = PlayStyle()

    def populate(self):
        for i in range(12):
            action = i % 3 - 1
            self.policy.record(i / 30, action * 90, 100 + i, action)

    def test_requires_minimum_count_and_diversity(self):
        self.assertIsNone(self.policy.predict(0, 0))
        for i in range(11):
            self.policy.record(i, 0, 0, 0)
        self.assertFalse(self.policy.train())
        self.policy.record(11, 0, 0, 0)
        self.assertFalse(self.policy.train())
        self.policy.record(12, 75, 100, 1)
        self.assertTrue(self.policy.train())
        self.assertIsNone(self.policy.predict(75, 100))

    def test_nearby_left_idle_right_and_outliers(self):
        self.populate()
        self.assertTrue(self.policy.train())
        for action in (-1, 0, 1):
            self.assertEqual(self.policy.predict(action * 91, 104), action)
        self.assertIsNone(self.policy.predict(300, 103))
        self.assertIsNone(self.policy.predict(0, 400))

    def test_follows_examples_instead_of_a_hardcoded_direction(self):
        for i in range(12):
            self.policy.record(i, 65, 10 if i < 6 else 200, -1 if i < 6 else 1)
        self.policy.train()
        self.assertEqual(self.policy.predict(65, 10), -1)
        self.assertIs(type(self.policy.predict(65, 10)), int)
        self.assertEqual(self.policy.predict(65, 200), 1)

    def test_split_votes_abstain(self):
        for i in range(12):
            self.policy.record(i, 0, 100, -1 if i < 6 else 1)
        self.policy.train()
        self.assertIsNone(self.policy.predict(0, 100))

    def test_snapshot_capacity_and_reset(self):
        self.populate()
        self.policy.train()
        for i in range(self.policy.CAPACITY):
            self.policy.record(1 + i, 0, 100, 0)
        self.assertEqual(self.policy.sample_count, self.policy.CAPACITY)
        self.assertEqual(self.policy.predict(-90, 100), -1)
        self.assertFalse(self.policy.train())
        self.assertIsNone(self.policy.predict(-90, 100))
        self.policy.clear()
        self.populate()
        self.policy.train()
        self.policy.clear()
        self.assertFalse(self.policy.ready)
        self.assertEqual(self.policy.sample_count, 0)

    def test_bad_tick_does_not_change_examples(self):
        self.policy.record(2, 0, 0, 0)
        for tick in [(1, 0, 0, 0), (3, 0, -1, 1), (3, 0, 1, True),
                     (3, float("inf"), 0, 1), (float("nan"), 0, 0, 1),
                     (3, 0, 0, 2), (3, 0, 0, 1.01), (3, 0, 0, -1.01)]:
            with self.assertRaises(ValueError):
                self.policy.record(*tick)
        self.assertEqual(self.policy.sample_count, 1)

    def test_continuous_zero_and_fractional_actions_round_trip_in_package_v3(self):
        import tempfile
        from pathlib import Path
        from shadowplayer_worker.learning.learning_package import load_package, save_package

        for index in range(12):
            action = 0.0 if index < 6 else 0.45
            self.policy.record(index / 30, -40 if action == 0.0 else 40, 10, action)
        self.assertTrue(self.policy.train())
        expected = tuple(self.policy.predict(dx, 10) for dx in (-40, 40))
        self.assertTrue(all(type(action) is float for action in expected))

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "continuous.zip"
            save_package(self.policy, path)
            restored = load_package(path)
            self.assertEqual(tuple(restored.predict(dx, 10) for dx in (-40, 40)), expected)
            self.assertEqual([row[3] for row in restored.trained_samples()[:6]], [0.0] * 6)
            self.assertEqual([row[3] for row in restored.trained_samples()[6:]], [0.45] * 6)

    def test_supported_prediction_rejects_repeated_strong_opposite_actions_at_one_pose(self):
        from shadowplayer_worker.practice.visual_play import (
            UnsupportedImitationAction, resolve_imitation_action,
        )

        for actions in (
                [-1.0, 1.0] * 6,
                [-0.95, 0.9] * 6,
                [-1] * 5 + [-1.0, 1] * 1 + [1.0] * 5):
            policy = PlayStyle()
            for index, action in enumerate(actions):
                policy.record(index / 30, 10, 44, action)
            self.assertTrue(policy.train())
            with self.subTest(actions=actions):
                self.assertIsNone(policy.predict_supported(10, 44))
                self.assertEqual(policy.predict_supported_with_reason(10, 44),
                                 (None, "conflicting_actions"))
                with self.assertRaisesRegex(UnsupportedImitationAction, "Unknown is not treated"):
                    resolve_imitation_action(policy, 10, 44)

    def test_supported_prediction_reason_distinguishes_untrained_and_insufficient_support(self):
        self.assertEqual(self.policy.predict_supported_with_reason(0, 0), (None, "untrained"))

        for index in range(12):
            dx = 10 if index < 2 else 500
            action = -1 if index % 2 == 0 else 1
            self.policy.record(index, dx, 44, action)
        self.assertTrue(self.policy.train())
        self.assertEqual(self.policy.predict_supported_with_reason(10, 44),
                         (None, "insufficient_support"))
        self.assertEqual(self.policy.predict_supported_with_reason(10, 400),
                         (None, "insufficient_support"))

    def test_supported_prediction_reason_preserves_int_and_float_zero(self):
        discrete = PlayStyle()
        for index in range(12):
            dx = 10 if index < 6 else 300
            discrete.record(index, dx, 44, 0 if index < 6 else 1)
        self.assertTrue(discrete.train())
        result = discrete.predict_supported_with_reason(10, 44)
        self.assertEqual(result, (0, "supported"))
        self.assertIs(type(result[0]), int)
        self.assertEqual(discrete.predict(10, 44), result[0])
        self.assertEqual(discrete.predict_supported(10, 44), result[0])

        continuous = PlayStyle()
        for index in range(12):
            action = 0.0 if index < 6 else 0.45
            continuous.record(index, -40 if index < 6 else 40, 10, action)
        self.assertTrue(continuous.train())
        result = continuous.predict_supported_with_reason(-40, 10)
        self.assertEqual(result, (0.0, "supported"))
        self.assertIs(type(result[0]), float)
        self.assertEqual(continuous.predict(-40, 10), result[0])
        self.assertEqual(continuous.predict_supported(-40, 10), result[0])

    def test_discrete_vote_accepts_exact_sixty_percent_and_rejects_lower_support(self):
        for actions, expected in (
                ([-1] * 3 + [1] * 2, (-1, "supported")),
                ([-1] * 2 + [1] * 2 + [0], (None, "conflicting_actions"))):
            policy = PlayStyle()
            nearby_count = len(actions)
            for index in range(12):
                dx = 10 if index < nearby_count else 500
                action = actions[index] if index < nearby_count else (index % 3 - 1)
                policy.record(index, dx, 44, action)
            self.assertTrue(policy.train())
            with self.subTest(actions=actions):
                result = policy.predict_supported_with_reason(10, 44)
                self.assertEqual(result, expected)
                self.assertEqual(policy.predict(10, 44), result[0])
                self.assertEqual(policy.predict_supported(10, 44), result[0])

    def test_continuous_conflict_reason_preserves_eighty_percent_boundary(self):
        for positive_count, expected in (
                (12, "supported"),
                (11, "conflicting_actions")):
            policy = PlayStyle()
            actions = [-1.0] * 3 + [1.0] * positive_count
            for index, action in enumerate(actions):
                policy.record(index, 10, 44, action)
            self.assertTrue(policy.train())
            with self.subTest(positive_count=positive_count):
                prediction, reason = policy.predict_supported_with_reason(10, 44)
                self.assertEqual(reason, expected)
                if expected == "supported":
                    self.assertIs(type(prediction), float)
                    self.assertAlmostEqual(prediction, 0.6)
                else:
                    self.assertIsNone(prediction)
                self.assertEqual(policy.predict_supported(10, 44), prediction)

    def test_prediction_reason_rejects_invalid_positions_like_legacy_apis(self):
        for position in ((True, 0), (0, -1), (float("inf"), 0), (0, float("nan"))):
            with self.subTest(position=position):
                with self.assertRaises(ValueError):
                    self.policy.predict_supported_with_reason(*position)
                with self.assertRaises(ValueError):
                    self.policy.predict(*position)
                with self.assertRaises(ValueError):
                    self.policy.predict_supported(*position)

    def test_reason_api_computes_knn_once_for_default_policy(self):
        from unittest.mock import patch

        self.populate()
        self.assertTrue(self.policy.train())
        original_prediction = self.policy._predict_with_reason
        with patch.object(self.policy, "_predict_with_reason",
                          wraps=original_prediction) as compute_prediction:
            self.assertEqual(self.policy.predict_supported_with_reason(-91, 104),
                             (-1, "supported"))
        compute_prediction.assert_called_once_with(-91.0, 104.0)

    def test_supported_prediction_preserves_subclass_and_instance_predict_overrides(self):
        class PredictOverride(PlayStyle):
            def __init__(self):
                super().__init__()
                self.calls = []

            def predict(self, dx, dy):
                self.calls.append((dx, dy))
                return 1

        subclass_policy = PredictOverride()
        self.assertEqual(subclass_policy.predict_supported(2, 3), 1)
        self.assertEqual(subclass_policy.calls, [(2.0, 3.0)])
        self.assertEqual(subclass_policy.predict_supported_with_reason(2, 3),
                         (1, "supported"))
        self.assertEqual(len(subclass_policy.calls), 2)

        for index in range(16):
            action = -1 if index < 15 else 1
            dx = 2 if index < 15 else 90
            subclass_policy.record(index, dx, 3, action)
        self.assertTrue(subclass_policy.train())
        subclass_policy.calls.clear()
        self.assertEqual(subclass_policy.predict_supported(2, 3), 1)
        self.assertEqual(subclass_policy.calls, [(2.0, 3.0)])

        instance_policy = PlayStyle()
        instance_calls = []

        def instance_predict(dx, dy):
            instance_calls.append((dx, dy))
            return 1

        instance_policy.predict = instance_predict
        self.assertEqual(instance_policy.predict_supported(2, 3), 1)
        self.assertEqual(instance_calls, [(2.0, 3.0)])
        with self.assertRaises(ValueError):
            instance_policy.predict_supported(True, 3)
        self.assertEqual(instance_calls, [(2.0, 3.0)])

    def test_supported_prediction_preserves_class_level_predict_patch(self):
        from unittest.mock import patch

        with patch.object(PlayStyle, "predict", return_value=1) as patched_predict:
            policy = PlayStyle()
            self.assertEqual(policy.predict_supported(-72, 121), 1)
            self.assertEqual(patched_predict.call_count, 1)
            with self.assertRaises(ValueError):
                policy.predict_supported(-72, -1)
            self.assertEqual(patched_predict.call_count, 1)

    def test_supported_prediction_keeps_neutral_noise_and_single_direction_intensity(self):
        neutral = PlayStyle()
        for index, action in enumerate([0.0, 0.0, 0.0, 0.01, -0.01, 0.0,
                                        0.8, 0.8, 0.8, 0.8, 0.8, 0.8]):
            dx = 10 if index < 6 else 200
            neutral.record(index / 30, dx, 44, action)
        self.assertTrue(neutral.train())
        self.assertEqual(neutral.predict_supported(10, 44), 0.0)

        analog = PlayStyle()
        for index, action in enumerate([0.2, 0.3, 0.4, 0.5, 0.6, 0.7,
                                        0.2, 0.3, 0.4, 0.5, 0.6, 0.7]):
            analog.record(index / 30, 10 + index % 2, 44, action)
        self.assertTrue(analog.train())
        predicted = analog.predict_supported(10, 44)
        self.assertIs(type(predicted), float)
        self.assertGreater(predicted, 0.2)

    def test_supported_prediction_does_not_mix_opposite_labels_from_adjacent_poses(self):
        policy = PlayStyle()
        for index, action in enumerate([-1.0] * 6 + [1.0] * 6):
            dx = 9 if index < 6 else 11
            policy.record(index / 30, dx, 44, action)
        self.assertTrue(policy.train())
        self.assertIsNotNone(policy.predict_supported(10, 44))


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
