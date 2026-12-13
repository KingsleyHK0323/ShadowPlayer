"""Signal Catch package checks. Phase 31 A4 OpenAI-Codex_beta_package."""

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from dataclasses import replace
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

    def _continuous_policy(self, distant_holdout=False, same_timestamp=False):
        policy = package.PlayStyle()
        for i in range(20):
            if distant_holdout and i >= 16:
                dx = 400
            else:
                dx = -80 if i < 10 else 80
            action = -0.75 if i < 10 else 0.75
            timestamp = 0 if same_timestamp else i / 32
            policy.record(timestamp, dx, 5, action)
        self.assertTrue(policy.train())
        return policy

    def test_legacy_v1_v2_v3_packages_remain_loadable(self):
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 25,
            "direction_labels": 21,
            "merged_short_press_intervals": 2,
            "merged_short_press_extra_taps": 4,
            "ambiguous_skipped_intervals": 1,
        }
        policies = (
            (self.policy, None, 1),
            (self.policy, quality, 2),
            (self._continuous_policy(), None, 3),
        )
        for policy, policy_quality, version in policies:
            with self.subTest(version=version):
                policy.teach_quality = policy_quality
                package.save_package(policy, self.path)
                if version == 1:
                    with self.assertRaises(ValueError):
                        package._preview_from_v4_bytes(self.path.read_bytes())
                with ZipFile(self.path) as archive:
                    self.assertEqual(json.loads(archive.read("manifest.json"))["version"], version)
                restored = package.load_package(self.path)
                self.assertEqual(restored.trained_samples(), policy.trained_samples())
                self.assertEqual(restored.teach_quality, policy_quality)
                self.path.unlink()

    def test_v4_preview_round_trip_rebuilds_model_and_evaluation(self):
        probes = ((-80, 5), (80, 5), (0, 5), (60, 5))
        for policy, category, algorithm in (
            (self.policy, "reviewed_ai_annotation", "signal-catch-knn-v1"),
            (self._continuous_policy(), "mixed", "signal-catch-knn-v2-continuous"),
        ):
            with self.subTest(algorithm=algorithm):
                before_rows = policy.trained_samples()
                expected = tuple(policy.predict(*probe) for probe in probes)
                preview = package.prepare_package_preview(
                    policy, source_category=category,
                    consent_scope="this_local_export_only",
                )
                manifest = preview.manifest
                self.assertEqual(preview.size_bytes, len(preview.data))
                self.assertEqual(preview.sha256, hashlib.sha256(preview.data).hexdigest())
                self.assertEqual([entry.name for entry in preview.entries], list(package.FILES))
                self.assertEqual(
                    preview.entries[1].sha256,
                    manifest["file_sha256"]["samples.json"],
                )
                self.assertEqual(manifest["algorithm"], algorithm)
                self.assertEqual(manifest["version"], 4)
                self.assertEqual(manifest["package_schema"], package.PACKAGE_SCHEMA_V4)
                self.assertEqual(manifest["provenance"], {
                    "source_category": category,
                    "consent_scope": "this_local_export_only",
                })
                evaluation = manifest["evaluation"]
                self.assertEqual(evaluation["status"], "available")
                self.assertEqual(evaluation["method"], package.EVALUATION_METHOD)
                self.assertEqual(evaluation["train_count"], 16)
                self.assertEqual(evaluation["test_count"], 4)
                self.assertEqual(evaluation["train_count"] + evaluation["test_count"], 20)
                self.assertEqual(evaluation["unknown_count"] + evaluation["predicted_count"], 4)
                self.assertEqual(evaluation["mae_x10000"], 0)
                self.assertEqual(policy.trained_samples(), before_rows)
                self.assertIn("\"provenance\"", preview.entries[0].content_preview)
                self.assertEqual(len(preview.entries[1].content_preview), preview.entries[1].size_bytes)

                package.save_package_preview(preview, self.path)
                restored = package.load_package(self.path)
                self.assertEqual(restored.trained_samples(), before_rows)
                self.assertEqual(tuple(restored.predict(*probe) for probe in probes), expected)
                with ZipFile(self.path) as archive:
                    self.assertEqual(
                        json.loads(archive.read("manifest.json"))["evaluation"],
                        evaluation,
                    )
                self.path.unlink()

    def test_v4_evaluation_groups_equal_timestamps_and_records_unknowns(self):
        small = package.PlayStyle()
        for i in range(12):
            action = -1 if i < 6 else 1
            small.record(i / 32, 80 * action, 5, action)
        self.assertTrue(small.train())
        small_preview = package.prepare_package_preview(
            small, source_category="built_in_practice", consent_scope="unknown"
        )
        self.assertEqual(small_preview.manifest["evaluation"]["reason"], "too_few_samples")

        same_time = self._continuous_policy(same_timestamp=True)
        preview = package.prepare_package_preview(
            same_time, source_category="unknown", consent_scope="unknown"
        )
        self.assertEqual(preview.manifest["evaluation"], {
            "schema": package.EVALUATION_SCHEMA,
            "scope": "internal",
            "status": "unavailable",
            "reason": "no_separable_time_boundary",
        })
        package.save_package_preview(preview, self.path)
        package.load_package(self.path)

        distant = self._continuous_policy(distant_holdout=True)
        distant_preview = package.prepare_package_preview(
            distant, source_category="manual_game_controller",
            consent_scope="this_local_export_only",
        )
        evaluation = distant_preview.manifest["evaluation"]
        self.assertEqual(evaluation["unknown_count"], 4)
        self.assertEqual(evaluation["predicted_count"], 0)
        self.assertNotIn("mae_x10000", evaluation)

        grouped = package.PlayStyle()
        for i in range(20):
            action = -1 if i < 10 else 1
            grouped.record((i // 2) / 32, 80 * action, 5, action)
        self.assertTrue(grouped.train())
        grouped_preview = package.prepare_package_preview(
            grouped, source_category="manual_keyboard",
            consent_scope="this_local_export_only",
        )
        grouped_evaluation = grouped_preview.manifest["evaluation"]
        self.assertEqual(grouped_evaluation["train_count"], 16)
        self.assertLess(grouped.trained_samples()[15][0], grouped.trained_samples()[16][0])

    def test_v4_capacity_evaluation_uses_all_rows_with_bounded_split(self):
        policy = package.PlayStyle()
        for i in range(package.PlayStyle.CAPACITY):
            action = -1 if i % 2 == 0 else 1
            policy.record(i / 32, 80 * action, 5, action)
        self.assertTrue(policy.train())
        preview = package.prepare_package_preview(
            policy, source_category="mixed", consent_scope="this_local_export_only"
        )
        evaluation = preview.manifest["evaluation"]
        self.assertEqual(evaluation["train_count"], int(package.PlayStyle.CAPACITY * 0.8))
        self.assertEqual(evaluation["test_count"], package.PlayStyle.CAPACITY - evaluation["train_count"])
        self.assertEqual(evaluation["unknown_count"] + evaluation["predicted_count"],
                         evaluation["test_count"])

    def test_v4_archive_bytes_ignore_host_create_system_default(self):
        baseline = package.prepare_package_preview(
            self.policy, source_category="unknown",
            consent_scope="this_local_export_only",
        )
        original_constructor = package.ZipInfo
        for host_default in (0, 3):
            def with_host_default(filename, *, _default=host_default):
                info = original_constructor(filename)
                info.create_system = _default
                return info

            with self.subTest(host_default=host_default):
                with patch.object(package, "ZipInfo", side_effect=with_host_default):
                    preview = package.prepare_package_preview(
                        self.policy, source_category="unknown",
                        consent_scope="this_local_export_only",
                    )
                    self.assertEqual(preview.data, baseline.data)
                    self.path.write_bytes(preview.data)
                    restored = package.load_package(self.path)
                    self.assertEqual(restored.trained_samples(), self.policy.trained_samples())
                self.path.unlink()

    def test_v4_rejects_corruption_bounds_extra_fields_and_incompatible_versions(self):
        preview = package.prepare_package_preview(
            self.policy, source_category="built_in_practice",
            consent_scope="this_local_export_only",
        )
        with ZipFile(io.BytesIO(preview.data)) as archive:
            manifest_bytes = archive.read("manifest.json")
            samples_bytes = archive.read("samples.json")
        cases = []

        document = json.loads(manifest_bytes)
        document["unexpected"] = True
        cases.append(("extra-field", package._archive_bytes(package._encode(document), samples_bytes)))

        document = json.loads(manifest_bytes)
        document["algorithm"] = "untrusted-algorithm"
        cases.append(("algorithm", package._archive_bytes(package._encode(document), samples_bytes)))

        document = json.loads(manifest_bytes)
        document["evaluation"]["mae_x10000"] = 123
        cases.append(("evaluation", package._archive_bytes(package._encode(document), samples_bytes)))

        document = json.loads(manifest_bytes)
        document["dependencies"]["python"] = "4.0.0"
        cases.append(("python-version", package._archive_bytes(package._encode(document), samples_bytes)))

        document = json.loads(manifest_bytes)
        document["provenance"]["source_category"] = "free text"
        cases.append(("source-category", package._archive_bytes(package._encode(document), samples_bytes)))

        document = json.loads(manifest_bytes)
        document["provenance"]["consent_scope"] = "all uses"
        cases.append(("consent-scope", package._archive_bytes(package._encode(document), samples_bytes)))

        cases.append(("sample-checksum", package._archive_bytes(manifest_bytes, samples_bytes + b" ")))
        cases.append(("zip-tail", preview.data + b"unlisted trailing data"))

        rows = json.loads(samples_bytes.decode("ascii"))
        rows[-1][1] = 481
        out_of_bounds = package._encode(rows)
        document = package._manifest_v4(
            out_of_bounds, rows, "built_in_practice", "this_local_export_only",
            package._chronological_evaluation(rows),
            python_version=json.loads(manifest_bytes)["dependencies"]["python"],
        )
        cases.append(("bounds", package._archive_bytes(document, out_of_bounds)))

        for name, data in cases:
            with self.subTest(name=name):
                self.path.write_bytes(data)
                with self.assertRaises(ValueError):
                    package.load_package(self.path)

    def test_v4_cancel_tamper_same_name_and_io_failure_are_non_destructive(self):
        preview = package.prepare_package_preview(
            self.policy, source_category="unknown",
            consent_scope="this_local_export_only",
        )
        # Preparing or cancelling a preview has no filesystem side effect.
        self.assertFalse(self.path.exists())

        tampered = replace(preview, data=b"arbitrary bytes")
        with self.assertRaises(ValueError):
            package.save_package_preview(tampered, self.path)
        self.assertFalse(self.path.exists())

        inconsistent = replace(preview, size_bytes=preview.size_bytes + 1)
        with self.assertRaises(ValueError):
            package.save_package_preview(inconsistent, self.path)
        self.assertFalse(self.path.exists())

        self.path.write_bytes(b"preserve this original")
        original_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(FileExistsError):
            package.save_package_preview(preview, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), original_hash)

        with patch.object(package.os, "fsync", side_effect=OSError("mock failure")):
            with self.assertRaises(OSError):
                package.save_package_preview(preview, self.path.with_name("failed.zip"))
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), original_hash)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
