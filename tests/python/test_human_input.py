"""Timestamp alignment checks for Teach mode. OpenAI-Codex."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.human_input import HumanInputTimeline


class HumanInputTests(unittest.TestCase):
    def test_teach_must_be_explicit_and_stop_clears_all_state(self):
        timeline = HumanInputTimeline()
        with self.assertRaises(RuntimeError):
            timeline.record_key("Right", True, 1.0)
        timeline.activate()
        timeline.record_key("Right", True, 1.0)
        timeline.sample(1.01, 20, 40)
        self.assertEqual((timeline.event_count, timeline.sample_count), (1, 1))
        timeline.clear()
        self.assertFalse(timeline.active)
        self.assertEqual((timeline.event_count, timeline.sample_count), (0, 0))
        with self.assertRaises(RuntimeError):
            timeline.sample(1.02, 20, 40)

    def test_key_events_are_aligned_to_the_frame_capture_timestamp(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.record_key("Right", True, 1.02)
        timeline.record_key("Right", False, 1.08)

        before_press = timeline.sample(1.01, 10, 90)
        during_press = timeline.sample(1.05, 12, 88)
        after_release = timeline.sample(1.10, 14, 86)

        self.assertEqual([before_press.action, during_press.action, after_release.action], [0, 1, 0])
        self.assertEqual(before_press.events, ())
        self.assertEqual([(item.key, item.pressed) for item in during_press.events], [("Right", True)])
        self.assertEqual([(item.key, item.pressed) for item in after_release.events], [("Right", False)])

    def test_simultaneous_opposite_keys_and_repeat_events(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        self.assertTrue(timeline.record_key("Left", True, 2.0))
        self.assertFalse(timeline.record_key("Left", True, 2.001))
        timeline.record_key("Right", True, 2.002)
        sample = timeline.sample(2.01, 0, 100)
        self.assertEqual(sample.action, 0)
        self.assertEqual(len(sample.events), 2)

    def test_invalid_or_out_of_order_events_are_rejected(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        for args in (("Space", True, 1.0), ("Left", 1, 1.0), ("Right", True, float("nan"))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                timeline.record_key(*args)
        timeline.record_key("Left", True, 1.0)
        with self.assertRaisesRegex(ValueError, "nondecreasing"):
            timeline.record_key("Right", True, 0.9)
        timeline.sample(1.1, 0, 100)
        with self.assertRaisesRegex(ValueError, "predates"):
            timeline.record_key("Left", False, 1.05)

    def test_histories_remain_bounded(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        for index in range(timeline.SAMPLE_CAPACITY + 10):
            timeline.sample(index + 1.0, 0, 100)
        self.assertEqual(timeline.sample_count, timeline.SAMPLE_CAPACITY)


if __name__ == "__main__":
    unittest.main()
