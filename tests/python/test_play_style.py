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
                     (3, 0, 0, 2), (3, 0, 0, 0.0)]:
            with self.assertRaises(ValueError):
                self.policy.record(*tick)
        self.assertEqual(self.policy.sample_count, 1)


if __name__ == "__main__":
    unittest.main()
