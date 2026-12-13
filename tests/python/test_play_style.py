"""Synthetic fixtures for PlayStyle. OpenAI-Codex_pixel_learning."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.play_style import PlayStyle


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
        from shadowplayer_worker.learning_package import load_package, save_package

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
        from shadowplayer_worker.visual_play import (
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
                with self.assertRaisesRegex(UnsupportedImitationAction, "Unknown is not treated"):
                    resolve_imitation_action(policy, 10, 44)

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
