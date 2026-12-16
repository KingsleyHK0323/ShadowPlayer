"""Timestamp alignment checks for Teach mode. OpenAI-Codex."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.devices.human_input import (
    HumanInputTimeline, format_quality_summary,
)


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

    def test_short_press_and_release_between_frames_keeps_one_action_label(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.sample(3.00, -80, 120)
        timeline.record_key("Right", True, 3.02)
        timeline.record_key("Right", False, 3.04)

        next_frame = timeline.sample(3.05, -76, 120)

        self.assertEqual(next_frame.action, 1)
        self.assertEqual([(event.key, event.pressed) for event in next_frame.events],
                         [("Right", True), ("Right", False)])
        self.assertEqual(timeline.sample_count, 2)
        with self.assertRaisesRegex(ValueError, "timestamps must increase"):
            timeline.sample(3.05, -76, 120)
        self.assertEqual(timeline.sample_count, 2)
        following_frame = timeline.sample(3.06, -74, 120)
        self.assertEqual((following_frame.action, following_frame.events), (0, ()))
        self.assertEqual((timeline.event_count, timeline.sample_count), (2, 3))
        self.assertEqual(timeline.quality_summary, {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 3,
            "direction_labels": 1,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        })

    def test_opposite_unobserved_taps_in_one_interval_remain_ambiguous(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.sample(3.50, 0, 100)
        for offset, key in ((0.01, "Left"), (0.03, "Right")):
            timeline.record_key(key, True, 3.50 + offset)
            timeline.record_key(key, False, 3.50 + offset + 0.01)
        sample = timeline.sample(3.55, 0, 100)
        self.assertEqual(sample.action, 0)
        self.assertEqual(len(sample.events), 4)
        self.assertEqual(timeline.sample_count, 2)
        self.assertEqual(timeline.quality_summary["direction_labels"], 0)
        self.assertEqual(timeline.quality_summary["ambiguous_skipped_intervals"], 1)

    def test_quality_counts_merges_extra_same_direction_taps_and_skips_ambiguity(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.sample(5.00, 0, 100)
        for down, up in ((5.01, 5.02), (5.03, 5.04), (5.05, 5.06)):
            timeline.record_key("Right", True, down)
            timeline.record_key("Right", False, up)
        merged = timeline.sample(5.07, 2, 100)
        self.assertEqual(merged.action, 1)
        self.assertEqual(merged.merged_short_press_extra_taps, 2)
        self.assertFalse(merged.ambiguous_short_press_interval_skipped)

        for offset, key in ((0.01, "Left"), (0.03, "Right")):
            timeline.record_key(key, True, 5.08 + offset)
            timeline.record_key(key, False, 5.09 + offset)
        ambiguous = timeline.sample(5.12, 0, 100)
        self.assertEqual(ambiguous.action, 0)
        self.assertTrue(ambiguous.ambiguous_short_press_interval_skipped)

        summary = timeline.quality_summary
        self.assertEqual(summary, {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 3,
            "direction_labels": 1,
            "merged_short_press_intervals": 1,
            "merged_short_press_extra_taps": 2,
            "ambiguous_skipped_intervals": 1,
        })
        text = format_quality_summary(summary)
        self.assertIn("3 observation rows", text)
        self.assertIn("2 extra taps folded into one label", text)
        self.assertIn("1 ambiguous opposite-direction capture interval skipped as neutral", text)

    def test_new_short_tap_after_a_held_key_was_observed_is_preserved(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.sample(3.70, 0, 100)
        timeline.record_key("Right", True, 3.71)
        held = timeline.sample(3.72, 0, 100)
        self.assertEqual(held.action, 1)

        timeline.record_key("Right", False, 3.73)
        timeline.record_key("Right", True, 3.74)
        timeline.record_key("Right", False, 3.75)
        tapped = timeline.sample(3.76, 0, 100)
        self.assertEqual(tapped.action, 1)
        self.assertEqual([(event.key, event.pressed) for event in tapped.events],
                         [("Right", False), ("Right", True), ("Right", False)])

    def test_stop_clears_unpaired_press_before_the_next_teach_round(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.sample(4.00, 10, 100)
        timeline.record_key("Left", True, 4.01)
        timeline.clear()

        self.assertEqual((timeline.event_count, timeline.sample_count), (0, 0))
        with self.assertRaises(RuntimeError):
            timeline.record_key("Left", False, 4.02)
        timeline.activate()
        fresh = timeline.sample(5.00, 20, 100)
        self.assertEqual((fresh.action, fresh.events), (0, ()))
        self.assertEqual(timeline.quality_summary["observations"], 1)
        self.assertEqual(timeline.quality_summary["direction_labels"], 0)

    def test_simultaneous_opposite_keys_and_repeat_events(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        self.assertTrue(timeline.record_key("Left", True, 2.0))
        self.assertFalse(timeline.record_key("Left", True, 2.001))
        timeline.record_key("Right", True, 2.002)
        sample = timeline.sample(2.01, 0, 100)
        self.assertEqual(sample.action, 0)
        self.assertEqual(len(sample.events), 2)
        self.assertEqual(timeline.quality_summary["ambiguous_skipped_intervals"], 1)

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
        self.assertEqual(timeline.quality_summary["observations"], timeline.SAMPLE_CAPACITY)
        self.assertEqual(timeline.quality_summary["direction_labels"], 0)


class TeachDirectionEvidenceTests(unittest.TestCase):
    def test_clean_turn_and_release_then_tap_are_kept(self):
        for old, new, expected in (("Left", "Right", 1), ("Right", "Left", -1)):
            for tap in (False, True):
                with self.subTest(old=old, tap=tap):
                    timeline = HumanInputTimeline()
                    timeline.activate()
                    timeline.record_key(old, True, 1.0)
                    self.assertEqual(timeline.sample(1.1, 0, 100).action, -expected)
                    timeline.record_key(old, False, 1.2)
                    timeline.record_key(new, True, 1.3)
                    if tap:
                        timeline.record_key(new, False, 1.4)
                    sample = timeline.sample(1.5, 0, 100)
                    self.assertEqual(sample.action, expected)
                    self.assertFalse(sample.ambiguous_short_press_interval_skipped)
                    following = timeline.sample(1.6, 0, 100)
                    self.assertEqual(following.action, 0 if tap else expected)

    def test_overlap_and_opposite_taps_do_not_replay(self):
        for first, second in (("Left", "Right"), ("Right", "Left")):
            for overlap in (False, True):
                with self.subTest(first=first, overlap=overlap):
                    timeline = HumanInputTimeline()
                    timeline.activate()
                    timeline.sample(1.0, 0, 100)
                    timeline.record_key(first, True, 1.1)
                    if not overlap:
                        timeline.record_key(first, False, 1.2)
                    timeline.record_key(second, True, 1.3)
                    if overlap:
                        timeline.record_key(first, False, 1.4)
                    timeline.record_key(second, False, 1.5)
                    sample = timeline.sample(1.6, 0, 100)
                    self.assertTrue(sample.ambiguous_short_press_interval_skipped)
                    self.assertEqual(sample.action, 0)
                    following = timeline.sample(1.7, 0, 100)
                    self.assertEqual(following.action, 0)
                    self.assertFalse(following.ambiguous_short_press_interval_skipped)

    def test_held_overlap_remains_unknown_until_next_clear_frame(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        timeline.record_key("Left", True, 1.0)
        timeline.record_key("Right", True, 1.1)
        self.assertTrue(timeline.sample(1.2, 0, 100).ambiguous_short_press_interval_skipped)
        self.assertTrue(timeline.sample(1.3, 0, 100).ambiguous_short_press_interval_skipped)
        timeline.record_key("Left", False, 1.4)
        self.assertTrue(timeline.sample(1.5, 0, 100).ambiguous_short_press_interval_skipped)
        sample = timeline.sample(1.6, 0, 100)
        self.assertEqual(sample.action, 1)
        self.assertFalse(sample.ambiguous_short_press_interval_skipped)

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
