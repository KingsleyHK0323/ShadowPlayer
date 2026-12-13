"""Signal Catch package checks. Phase 31 A4 round-trip OpenAI-Codex."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker import learning_package as package


class PackageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "demo.zip"
        self.policy = package.PlayStyle()
        for i in range(20):
            action = -1 if i < 10 else 1
            self.policy.record(978000 + i / 32, 80 * action, 5, action)
        self.assertTrue(self.policy.train())

    def archive(self, rows, version_ok=True):
        payload = json.dumps(rows).encode()
        with ZipFile(self.path, "w") as archive:
            archive.writestr("manifest.json", package._manifest(
                payload if version_ok else b"changed", len(rows)))
            archive.writestr("samples.json", payload)

    def test_round_trip_only_frozen_examples(self):
        self.policy.record(978001, 12, 4, 0)
        probes = [(-80, 5), (80, 5), (0, 5), (-60, 5), (60, 5),
                  (-80, 299), (300, 5)]
        expected = [self.policy.predict(dx, dy) for dx, dy in probes]
        self.assertEqual(expected, [-1, 1, None, -1, 1, None, None])
        package.save_package(self.policy, self.path)
        with ZipFile(self.path) as archive:
            self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
            self.assertEqual(json.loads(archive.read("manifest.json"))["version"], 1)
            self.assertEqual(json.loads(archive.read("samples.json"))[0], [0, -80, 5, -1])
        before = self.path.read_bytes()
        source_hash = hashlib.sha256(before).hexdigest()
        restored = package.load_package(self.path)
        self.assertEqual(restored.sample_count, 20)
        self.assertEqual(restored.trained_samples(), self.policy.trained_samples())
        self.assertEqual([restored.predict(dx, dy) for dx, dy in probes], expected)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), source_hash)
        self.assertIsNone(restored.teach_quality)

    def test_teach_quality_round_trip_is_numeric_and_does_not_change_training(self):
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 25,
            "direction_labels": 21,
            "merged_short_press_intervals": 2,
            "merged_short_press_extra_taps": 4,
            "ambiguous_skipped_intervals": 1,
        }
        self.policy.teach_quality = quality
        probes = ((-80, 5), (80, 5), (0, 5))
        expected = tuple(self.policy.predict(dx, dy) for dx, dy in probes)
        trained_rows = self.policy.trained_samples()
        package.save_package(self.policy, self.path)
        source_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()

        with ZipFile(self.path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
            self.assertEqual(manifest["version"], 2)
            self.assertEqual(manifest["teach_quality"], quality)
            sample_bytes = archive.read("samples.json")
            self.assertNotIn(b"Left", sample_bytes)
            self.assertNotIn(b"Right", sample_bytes)

        restored = package.load_package(self.path)
        self.assertEqual(restored.teach_quality, quality)
        self.assertEqual(restored.trained_samples(), trained_rows)
        self.assertEqual(tuple(restored.predict(dx, dy) for dx, dy in probes), expected)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), source_hash)

    def test_reject_inconsistent_quality_metadata(self):
        rows = self.policy.trained_samples()
        payload = package._encode(rows)
        invalid = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 2,
            "direction_labels": 3,
            "merged_short_press_intervals": 1,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        document = {
            "version": 2,
            "algorithm": "signal-catch-knn-v1",
            "columns": ["elapsed_seconds", "dx", "dy", "action"],
            "count": len(rows),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "teach_quality": invalid,
        }
        with ZipFile(self.path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(document, separators=(",", ":")))
            archive.writestr("samples.json", payload)
        with self.assertRaisesRegex(ValueError, "quality"):
            package.load_package(self.path)

    def test_quality_extra_tap_budget_is_per_merged_interval(self):
        rows = self.policy.trained_samples()
        payload = package._encode(rows)

        def write_quality(merged, extras):
            quality = {
                "schema": "shadowplayer-teach-quality/1",
                "observations": 20,
                "direction_labels": 3,
                "merged_short_press_intervals": merged,
                "merged_short_press_extra_taps": extras,
                "ambiguous_skipped_intervals": 1,
            }
            document = {
                "version": 2,
                "algorithm": "signal-catch-knn-v1",
                "columns": ["elapsed_seconds", "dx", "dy", "action"],
                "count": len(rows),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "teach_quality": quality,
            }
            with ZipFile(self.path, "w") as archive:
                archive.writestr("manifest.json", json.dumps(document, separators=(",", ":")))
                archive.writestr("samples.json", payload)
            return quality

        for merged, extras in ((0, 1), (1, 256), (2, 511)):
            with self.subTest(merged=merged, extras=extras):
                write_quality(merged, extras)
                with self.assertRaisesRegex(ValueError, "quality"):
                    package.load_package(self.path)

        for merged, extras in ((0, 0), (1, 255), (2, 510)):
            with self.subTest(merged=merged, extras=extras):
                expected = write_quality(merged, extras)
                loaded = package.load_package(self.path)
                self.assertEqual(loaded.teach_quality, expected)

    def test_no_overwrite_or_partial_output(self):
        self.path.write_bytes(b"original")
        source_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(FileExistsError):
            package.save_package(self.policy, self.path)
        with patch.object(package.os, "fsync", side_effect=OSError("mock failure")):
            with self.assertRaises(OSError):
                package.save_package(self.policy, self.path.with_suffix(".new"))
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), source_hash)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_reject_untrained(self):
        self.policy.clear()
        with self.assertRaises(ValueError):
            package.save_package(self.policy, self.path)
        self.assertFalse(self.path.exists())

    def test_reject_corruption_and_unexpected_members(self):
        source_path = self.path.with_name("source.zip")
        package.save_package(self.policy, source_path)
        source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        original_predictions = [self.policy.predict(dx, dy)
                                for dx, dy in ((-80, 5), (80, 5), (0, 5))]
        self.archive(self.policy.trained_samples(), False)
        with self.assertRaises(ValueError):
            package.load_package(self.path)
        self.archive(self.policy.trained_samples())
        with ZipFile(self.path, "a") as archive:
            archive.writestr("../extra", b"blocked")
        with self.assertRaises(ValueError):
            package.load_package(self.path)
        for value in (b"broken", bytes(package.LIMIT + 1)):
            self.path.write_bytes(value)
            with self.assertRaises(ValueError):
                package.load_package(self.path)
        self.assertEqual(self.policy.sample_count, 20)
        self.assertEqual([self.policy.predict(dx, dy)
                          for dx, dy in ((-80, 5), (80, 5), (0, 5))], original_predictions)
        self.assertEqual(hashlib.sha256(source_path.read_bytes()).hexdigest(), source_hash)

    def test_reject_invalid_samples_even_with_matching_checksum(self):
        rows = list(self.policy.trained_samples())
        for first in ([1, 0, 0, 0], [0, 481, 0, -1], [0, 0, 301, 0],
                      [0, 0, 0, True], [0, float("nan"), 8, 0], [0, 1], {}):
            self.archive([first] + rows[1:])
            with self.assertRaises(ValueError):
                package.load_package(self.path)
        self.archive(rows * 103)
        with self.assertRaises(ValueError):
            package.load_package(self.path)


if __name__ == "__main__":
    unittest.main()
