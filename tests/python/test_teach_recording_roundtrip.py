"""Offline synthetic Teach-to-Imitate package checks. OpenAI-Codex."""

from pathlib import Path
import sys
import tempfile
import unittest
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.human_input import HumanInputTimeline
from shadowplayer_worker.learning_package import load_package, save_package
from shadowplayer_worker.play_style import PlayStyle


class TeachRecordingRoundTripTests(unittest.TestCase):
    def test_short_tap_teach_samples_train_export_reload_and_imitate_consistently(self):
        timeline = HumanInputTimeline()
        timeline.activate()
        policy = PlayStyle()
        timestamp = 10.0

        first = timeline.sample(timestamp, 0, 100)
        policy.record(first.timestamp, first.dx, first.dy, first.action)
        policy.teach_quality = timeline.quality_summary

        aligned = []
        for index in range(24):
            key = "Right" if index < 12 else "Left"
            dx = (-80 if key == "Right" else 80) + (index % 3 - 1) * 2
            dy = 100 + index % 2
            timeline.record_key(key, True, timestamp + 0.01)
            timeline.record_key(key, False, timestamp + 0.02)
            if index == 0:
                timeline.record_key(key, True, timestamp + 0.025)
                timeline.record_key(key, False, timestamp + 0.03)
            timestamp += 0.04
            sample = timeline.sample(timestamp, dx, dy)
            aligned.append(sample)
            policy.record(sample.timestamp, sample.dx, sample.dy, sample.action)
            policy.teach_quality = timeline.quality_summary

        for offset, key in ((0.01, "Left"), (0.03, "Right")):
            timeline.record_key(key, True, timestamp + offset)
            timeline.record_key(key, False, timestamp + offset + 0.005)
        timestamp += 0.04
        ambiguous = timeline.sample(timestamp, 0, 100)
        policy.record(ambiguous.timestamp, ambiguous.dx, ambiguous.dy, ambiguous.action)
        policy.teach_quality = timeline.quality_summary

        self.assertEqual(timeline.event_count, 54)
        self.assertEqual(timeline.sample_count, 26)
        self.assertEqual(policy.sample_count, 26)
        self.assertEqual([sample.action for sample in aligned], [1] * 12 + [-1] * 12)
        self.assertEqual(ambiguous.action, 0)
        self.assertEqual(timeline.quality_summary, {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 26,
            "direction_labels": 24,
            "merged_short_press_intervals": 1,
            "merged_short_press_extra_taps": 1,
            "ambiguous_skipped_intervals": 1,
        })
        self.assertTrue(policy.train())

        probes = ((-80, 100), (80, 100), (0, 100))
        trained_prediction = tuple(policy.predict(dx, dy) for dx, dy in probes)
        self.assertEqual(trained_prediction, (1, -1, None))

        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "synthetic-teach.zip"
            save_package(policy, package)
            source_hash = hashlib.sha256(package.read_bytes()).hexdigest()
            restored = load_package(package)
            self.assertEqual(restored.trained_samples(), policy.trained_samples())
            self.assertEqual(restored.teach_quality, timeline.quality_summary)
            imitated_prediction = tuple(restored.predict(dx, dy) for dx, dy in probes)
            self.assertEqual(hashlib.sha256(package.read_bytes()).hexdigest(), source_hash)

        self.assertEqual(imitated_prediction, trained_prediction)
        timeline.clear()
        self.assertEqual((timeline.event_count, timeline.sample_count), (0, 0))
        self.assertEqual(timeline.quality_summary["observations"], 0)
        policy.clear()
        self.assertIsNone(policy.teach_quality)


if __name__ == "__main__":
    unittest.main()
