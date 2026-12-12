"""Offline synthetic Teach-to-Imitate package checks. OpenAI-Codex."""

from pathlib import Path
import sys
import tempfile
import unittest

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

        aligned = []
        for index in range(24):
            key = "Right" if index < 12 else "Left"
            dx = (-80 if key == "Right" else 80) + (index % 3 - 1) * 2
            dy = 100 + index % 2
            timeline.record_key(key, True, timestamp + 0.01)
            timeline.record_key(key, False, timestamp + 0.02)
            timestamp += 0.04
            sample = timeline.sample(timestamp, dx, dy)
            aligned.append(sample)
            policy.record(sample.timestamp, sample.dx, sample.dy, sample.action)

        self.assertEqual(timeline.event_count, 48)
        self.assertEqual(timeline.sample_count, 25)
        self.assertEqual(policy.sample_count, 25)
        self.assertEqual([sample.action for sample in aligned], [1] * 12 + [-1] * 12)
        self.assertTrue(policy.train())

        probes = ((-80, 100), (80, 100), (0, 100))
        trained_prediction = tuple(policy.predict(dx, dy) for dx, dy in probes)
        self.assertEqual(trained_prediction, (1, -1, None))

        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "synthetic-teach.zip"
            save_package(policy, package)
            restored = load_package(package)
            self.assertEqual(restored.trained_samples(), policy.trained_samples())
            imitated_prediction = tuple(restored.predict(dx, dy) for dx, dy in probes)

        self.assertEqual(imitated_prediction, trained_prediction)
        timeline.clear()
        self.assertEqual((timeline.event_count, timeline.sample_count), (0, 0))


if __name__ == "__main__":
    unittest.main()
