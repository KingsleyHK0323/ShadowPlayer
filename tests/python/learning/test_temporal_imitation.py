"""Synthetic numeric regressions for temporal imitation. OpenAI-Codex_beta_temporal."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning.temporal_imitation import (
    TemporalImitation,
    _training_features,
)


def stationary_demonstrations(reverse=False, start=0.0):
    rows = []
    segments = []
    positions = (-80, -64, -48, -32, -16, 0, 16, 32, 48, 64, 80)
    timestamp = start
    for segment, dx in enumerate(positions):
        if dx == 0:
            action = 0
        else:
            action = -1 if dx < 0 else 1
            if reverse:
                action = -action
        for _ in range(3):
            rows.append((timestamp, dx, 50, action))
            segments.append(segment)
            timestamp += 1 / 30
    return rows, segments


def temporal_demonstrations():
    rows = []
    segments = []
    timestamp = 0.0
    segment = 0
    for _ in range(8):
        rows.extend(((timestamp, 10, 50, 0), (timestamp + 0.05, 0, 50, -1)))
        segments.extend((segment, segment))
        timestamp += 0.1
        segment += 1
        rows.extend(((timestamp, 0, 50, 0), (timestamp + 0.05, 10, 50, 1)))
        segments.extend((segment, segment))
        timestamp += 0.1
        segment += 1
    return rows, segments


class TemporalImitationTests(unittest.TestCase):
    def test_first_observation_uses_zero_velocity_and_follows_both_labels(self):
        rows, segments = stationary_demonstrations()
        model = TemporalImitation.fit(rows, segments)

        self.assertEqual(model.observe(30000.0, -40, 50), -1)
        model.reset()
        self.assertEqual(model.observe(0.0, 40, 50), 1)
        model.reset()
        self.assertEqual(model.observe(123.0, 0, 50), 0)

    def test_observed_velocity_disambiguates_labeled_counterexamples(self):
        rows, segments = temporal_demonstrations()
        model = TemporalImitation.fit(rows, segments)

        self.assertEqual(model.observe(10.0, 10, 50), 0)
        self.assertEqual(model.observe(10.05, 0, 50), -1)
        model.reset()
        self.assertEqual(model.observe(20.0, 0, 50), 0)
        self.assertEqual(model.observe(20.05, 10, 50), 1)

    def test_noncontinuous_training_edges_reset_velocity(self):
        rows = [
            (0.0, 0, 50, -1),
            (0.03, 6, 40, -1),
            (0.06, 12, 30, -1),
            (0.09, 18, 20, 1),
            (0.25, 24, 10, 1),
            (0.28, 30, 15, 1),
        ]
        segments = [0, 0, 1, 1, 1, 1]
        features, _median_dt = _training_features(rows, segments)

        self.assertEqual(features[0][2], 0.0)
        self.assertAlmostEqual(features[1][2], 200.0)
        self.assertEqual(features[2][2], 0.0)  # New segment.
        self.assertAlmostEqual(features[3][2], 200.0)
        self.assertEqual(features[4][2], 0.0)  # More than 100 ms.
        self.assertEqual(features[5][2], 0.0)  # Observable upward reset.
        self.assertAlmostEqual(_median_dt, 0.03)

    def test_continuous_and_non_integer_actions_are_rejected(self):
        rows, segments = stationary_demonstrations()
        invalid = list(rows)
        invalid[0] = (invalid[0][0], invalid[0][1], invalid[0][2], 0.5)
        with self.assertRaises(ValueError):
            TemporalImitation.fit(invalid, segments)

        invalid[0] = (invalid[0][0], invalid[0][1], invalid[0][2], 1.0)
        with self.assertRaises(ValueError):
            TemporalImitation.fit(invalid, segments)

    def test_identical_observed_state_conflict_is_rejected_and_recovers(self):
        rows = []
        segments = []
        timestamp = 0.0
        for segment in range(6):
            action = -1 if segment % 2 == 0 else 1
            rows.extend(((timestamp, 0, 50, action), (timestamp + 0.03, 0, 50, action)))
            segments.extend((segment, segment))
            timestamp += 0.06
        with self.assertRaisesRegex(ValueError, "conflict"):
            TemporalImitation.fit(rows, segments)

        valid_rows, valid_segments = stationary_demonstrations()
        self.assertIsInstance(TemporalImitation.fit(valid_rows, valid_segments), TemporalImitation)

    def test_unknown_support_and_out_of_range_speed_abstain(self):
        rows, segments = stationary_demonstrations()
        model = TemporalImitation.fit(rows, segments)
        self.assertIsNone(model.observe(0.0, 500, 500))

        moving_rows, moving_segments = temporal_demonstrations()
        moving_model = TemporalImitation.fit(moving_rows, moving_segments)
        self.assertEqual(moving_model.observe(0.0, 0, 50), 0)
        self.assertIsNone(moving_model.observe(0.03, 80, 50))

    def test_duplicate_timestamps_do_not_create_runtime_frames(self):
        rows, segments = temporal_demonstrations()
        model = TemporalImitation.fit(rows, segments)

        self.assertEqual(model.observe(0.0, 10, 50), 0)
        self.assertIsNone(model.observe(0.0, -100, 50))
        self.assertEqual(model.observe(0.05, 0, 50), -1)

        duplicate_rows = list(rows)
        duplicate_segments = list(segments)
        duplicate_rows.insert(1, duplicate_rows[0])
        duplicate_segments.insert(1, duplicate_segments[0])
        deduplicated = TemporalImitation.fit(duplicate_rows, duplicate_segments)
        self.assertEqual(deduplicated.to_dict(), model.to_dict())

    def test_gap_expires_until_explicit_reset_then_recovers(self):
        rows, segments = stationary_demonstrations()
        model = TemporalImitation.fit(rows, segments)
        self.assertEqual(model.observe(1.0, -40, 50), -1)
        self.assertIsNone(model.observe(1.101, -40, 50))
        self.assertIsNone(model.observe(1.13, -40, 50))
        model.reset()
        self.assertEqual(model.observe(0.0, -40, 50), -1)

    def test_counterexample_labels_override_expected_coordinate_direction(self):
        rows, segments = stationary_demonstrations(reverse=True)
        model = TemporalImitation.fit(rows, segments)

        self.assertEqual(model.observe(0.0, -40, 50), 1)
        model.reset()
        self.assertEqual(model.observe(0.0, 40, 50), -1)

    def test_roundtrip_is_time_offset_invariant_and_excludes_runtime_state(self):
        rows, segments = stationary_demonstrations(start=30000.0)
        model = TemporalImitation.fit(rows, segments)
        expected = tuple(model.observe(30001 + index / 30, dx, 50)
                         for index, dx in enumerate((-40, -32, 40)))
        checkpoint = model.to_dict()
        self.assertEqual(checkpoint["samples"][0][0], 0.0)
        self.assertNotIn("_last_observation", checkpoint)
        self.assertNotIn("_expired", checkpoint)

        encoded = json.dumps(checkpoint, allow_nan=False)
        restored = TemporalImitation.from_dict(json.loads(encoded))
        self.assertEqual(tuple(restored.observe(index / 30, dx, 50)
                               for index, dx in enumerate((-40, -32, 40))), expected)
        self.assertEqual(restored.to_dict(), checkpoint)

    def test_checkpoint_rejects_version_shape_and_parameter_tampering(self):
        rows, segments = stationary_demonstrations()
        checkpoint = TemporalImitation.fit(rows, segments).to_dict()

        invalid = json.loads(json.dumps(checkpoint))
        invalid["schema"] = "shadowplayer-temporal-imitation/999"
        with self.assertRaises(ValueError):
            TemporalImitation.from_dict(invalid)

        invalid = json.loads(json.dumps(checkpoint))
        invalid["unexpected"] = True
        with self.assertRaises(ValueError):
            TemporalImitation.from_dict(invalid)

        invalid = json.loads(json.dumps(checkpoint))
        invalid["model"]["lo"] += 1
        with self.assertRaisesRegex(ValueError, "do not match"):
            TemporalImitation.from_dict(invalid)

    def test_checkpoint_rejects_shifted_duplicated_and_huge_time_rows(self):
        rows = [
            (index / 32, (index % 3 - 1) * 30, 44, index % 3 - 1)
            for index in range(24)
        ]
        model = TemporalImitation.fit(rows)
        checkpoint = model.to_dict()

        invalid = json.loads(json.dumps(checkpoint))
        for row in invalid["samples"]:
            row[0] += 30
        with self.assertRaisesRegex(ValueError, "start at zero"):
            TemporalImitation.from_dict(invalid)

        invalid = json.loads(json.dumps(checkpoint))
        invalid["samples"].insert(1, list(invalid["samples"][0]))
        invalid["segments"].insert(1, invalid["segments"][0])
        invalid["model"]["sample_count"] += 1
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            TemporalImitation.from_dict(invalid)

        huge = [
            (timestamp * 2.6e12 - 1e12, dx, dy, action)
            for timestamp, dx, dy, action in rows
        ]
        with self.assertRaisesRegex(ValueError, "time span"):
            TemporalImitation.fit(huge)

    def test_bad_observation_does_not_poison_following_prediction(self):
        rows, segments = stationary_demonstrations()
        model = TemporalImitation.fit(rows, segments)
        self.assertEqual(model.observe(5.0, -40, 50), -1)
        with self.assertRaises(ValueError):
            model.observe(4.0, -40, 50)
        self.assertEqual(model.observe(5.03, -40, 50), -1)

    def test_insufficient_or_non_monotonic_data_is_rejected(self):
        rows, segments = stationary_demonstrations()
        with self.assertRaises(ValueError):
            TemporalImitation.fit(rows[:11], segments[:11])

        invalid = list(rows)
        invalid[5] = (invalid[4][0] - 0.01, *invalid[5][1:])
        with self.assertRaises(ValueError):
            TemporalImitation.fit(invalid, segments)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
