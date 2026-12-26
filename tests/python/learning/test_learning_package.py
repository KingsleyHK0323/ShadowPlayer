"""Signal Catch package checks. Phase 31 A4 OpenAI-Codex_beta_package; integration OpenAI-Codex."""

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning import learning_package as package
from shadowplayer_worker.learning.temporal_imitation import TemporalImitation
from shadowplayer_worker.privacy import verified_storage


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

    # OpenAI-Codex_SourceCode05
    def _assert_project_review(self, version, expected_project):
        data = self.path.read_bytes()
        review = package.load_learning_project_review(self.path)
        self.assertIs(type(review.project), type(expected_project))
        self.assertEqual(review.project.sample_count, expected_project.sample_count)
        self.assertEqual(review.version, version)
        self.assertEqual(review.size_bytes, len(data))
        self.assertEqual(review.sha256, hashlib.sha256(data).hexdigest())
        self.assertIs(type(review.entries), tuple)
        with ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
            expected_entries = []
            for name in archive.namelist():
                content = archive.read(name)
                expected_entries.append((name, len(content), hashlib.sha256(content).hexdigest()))
        self.assertEqual(
            [(entry.name, entry.size_bytes, entry.sha256) for entry in review.entries],
            expected_entries,
        )
        self.assertEqual(self.path.read_bytes(), data)
        return review

    def test_project_review_reads_one_bounded_file_and_uses_the_validated_snapshot(self):
        package.save_package(self.policy, self.path)
        original_open = Path.open
        observed_reads = []

        @contextmanager
        def tracked_open(path, mode):
            with original_open(path, mode) as stream:
                def read(size):
                    data = stream.read(size)
                    observed_reads.append((size, data))
                    return data

                yield SimpleNamespace(read=read)

        with (
            patch.object(Path, "open", autospec=True, side_effect=tracked_open) as opened,
            patch.object(package, "load_learning_project_bytes",
                         wraps=package.load_learning_project_bytes) as validate,
            patch.object(package, "_read_archive", wraps=package._read_archive) as read_members,
        ):
            review = package.load_learning_project_review(self.path)

        opened.assert_called_once_with(self.path, "rb")
        self.assertEqual(len(observed_reads), 1)
        limit, data = observed_reads[0]
        self.assertEqual(limit, package.LEARNING_BUNDLE_LIMIT + 1)
        validate.assert_called_once()
        self.assertIs(validate.call_args.args[0], data)
        self.assertIs(read_members.call_args.args[0], data)
        self.assertEqual(review.sha256, hashlib.sha256(data).hexdigest())
        self.assertEqual(review.project.trained_samples(), self.policy.trained_samples())
        self.assertFalse(hasattr(review, "data"))
        self.assertFalse(hasattr(review, "path"))
        self.assertFalse(hasattr(review.entries[0], "content_preview"))
        with self.assertRaises(FrozenInstanceError):
            review.version = 8
        with self.assertRaises(FrozenInstanceError):
            review.entries[0].name = "unexpected"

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

    def test_package_exports_use_verified_storage_before_publication(self):
        preview = package.prepare_package_preview(
            self.policy, source_category="unknown", consent_scope="this_local_export_only",
        )
        folder = self.path.parent / "write-failures"
        folder.mkdir()
        real_factory = verified_storage.tempfile.NamedTemporaryFile

        class FalseFullWriter:
            def __init__(self, wrapped):
                self._wrapped = wrapped
                self.name = wrapped.name

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def write(self, data):
                self._wrapped.write(data[:max(1, len(data) // 2)])
                return len(data)

        with patch.object(
                verified_storage.tempfile, "NamedTemporaryFile",
                side_effect=lambda *args, **kwargs: FalseFullWriter(
                    real_factory(*args, **kwargs),
                )):
            for name, write in (
                ("legacy.zip", lambda path: package.save_package(self.policy, path)),
                ("preview.zip", lambda path: package.save_package_preview(preview, path)),
            ):
                path = folder / name
                with self.subTest(name=name), self.assertRaises(OSError):
                    write(path)
                self.assertFalse(path.exists())
                self.assertEqual(tuple(folder.iterdir()), ())

    def test_legacy_v1_v2_v3_exports_keep_the_original_archive_bytes(self):
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 20,
            "direction_labels": 20,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        cases = (
            (self.policy, None, 1),
            (self.policy, quality, 2),
            (self._continuous_policy(), None, 3),
        )
        for index, (policy, package_quality, version) in enumerate(cases):
            with self.subTest(version=version):
                rows = list(policy.trained_samples())
                encoded = package._encode(rows)
                expected = io.BytesIO()
                with ZipFile(expected, "w") as archive:
                    archive.writestr(
                        ZipInfo(package.FILES[0]),
                        package._manifest(encoded, len(rows), package_quality, version),
                    )
                    archive.writestr(ZipInfo(package.FILES[1]), encoded)
                path = self.path.with_name(f"legacy-v{version}-{index}.zip")
                package.save_package(policy, path, package_quality)
                self.assertEqual(path.read_bytes(), expected.getvalue())

    def test_v4_v5_v6_preview_sizes_reject_float_integer_equivalents(self):
        v4 = package.prepare_package_preview(
            self.policy, source_category="unknown", consent_scope="unknown",
        )
        rows, segments = self._temporal_demonstrations()
        temporal_policy = package.PlayStyle()
        for row in rows:
            temporal_policy.record(*row)
        self.assertTrue(temporal_policy.train())
        v5 = package.prepare_package_preview(
            temporal_policy, source_category="manual_keyboard",
            consent_scope="unknown",
            temporal_policy=TemporalImitation.fit(rows, segments),
            sample_sources=("manual_keyboard",) * len(rows),
            temporal_indices=tuple(range(len(rows))),
        )
        v6 = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="unknown",
            sample_sources=(), visual_examples=self._visual_examples(1),
        )

        for version, preview in ((4, v4), (5, v5), (6, v6)):
            with self.subTest(version=version, field="archive"):
                modified = replace(preview, size_bytes=float(preview.size_bytes))
                with self.assertRaisesRegex(ValueError, "validated package preview"):
                    package.save_package_preview(modified, self.path)
                self.assertFalse(self.path.exists())
            with self.subTest(version=version, field="entry"):
                entry = preview.entries[0]
                modified = replace(
                    preview,
                    entries=(replace(entry, size_bytes=float(entry.size_bytes)), *preview.entries[1:]),
                )
                with self.assertRaisesRegex(ValueError, "validated package preview"):
                    package.save_package_preview(modified, self.path)
                self.assertFalse(self.path.exists())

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

    def _visual_examples(self, count=1, *, pillow_versions=None,
                         input_sources=None, label="目標"):
        from shadowplayer_worker.teaching import visual_teaching
        VisualExample = visual_teaching.VisualExample
        VisualFeature = visual_teaching.VisualFeature

        versions = pillow_versions or (None,) * count
        sources = input_sources or ("no_action",) * count
        self.assertEqual(len(versions), count)
        self.assertEqual(len(sources), count)
        result = []
        for index in range(count):
            feature = VisualFeature(
                luma_grid=(128,) * visual_teaching.LUMA_VALUE_COUNT,
                chroma_grid=(85,) * visual_teaching.CHROMA_VALUE_COUNT,
                aspect_ratio_milli=1000,
                mean_luminance_q255=128,
                contrast_q255=32,
                pillow_version=versions[index],
            )
            result.append(VisualExample(
                example_id=index + 1,
                feature=feature,
                label_id=1,
                confirmed_label=label,
                relative_time_ms=0,
                segment_id=index + 1,
                action=None,
                normalized_region=(0.1, 0.1, 0.9, 0.9),
                input_source=sources[index],
            ))
        return tuple(result)

    def _separate_visual_projects(self):
        from shadowplayer_worker.teaching import visual_teaching

        example = self._visual_examples(1, input_sources=("keyboard",))[0]
        negative = replace(example, action=-0.5)
        positive = replace(
            example, action=0.5,
            feature=replace(example.feature, pillow_version="12.0.0"),
        )
        return (
            visual_teaching.visual_examples_to_dict((negative,)),
            visual_teaching.visual_examples_to_dict((positive,)),
        )

    def _temporal_demonstrations(self):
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
                routed = package.load_learning_project(self.path)
                self.assertIsInstance(routed, package.PlayStyle)
                self.assertEqual(routed.trained_samples(), policy.trained_samples())
                self.assertEqual(restored.teach_quality, policy_quality)
                reviewed = self._assert_project_review(version, routed)
                self.assertEqual(reviewed.project.trained_samples(), policy.trained_samples())
                self.assertEqual(reviewed.project.teach_quality, policy_quality)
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
                routed = package.load_learning_project(self.path)
                self.assertIsInstance(routed, package.PlayStyle)
                self.assertEqual(routed.trained_samples(), before_rows)
                reviewed = self._assert_project_review(package.PACKAGE_V4, routed)
                self.assertEqual(reviewed.project.trained_samples(), before_rows)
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

    def test_v5_temporal_package_round_trips_quality_models_and_prediction(self):
        rows, segments = self._temporal_demonstrations()
        policy = package.PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": len(rows),
            "direction_labels": 16,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        policy.teach_quality = quality
        temporal = TemporalImitation.fit(rows, segments)
        sources = ("manual_keyboard",) * len(rows)
        plan = package.prepare_package_preview(
            policy, source_category="manual_keyboard",
            consent_scope="this_local_export_only", temporal_policy=temporal,
            sample_sources=sources, temporal_indices=tuple(range(len(rows))),
        )
        manifest = plan.manifest
        self.assertEqual(manifest["version"], 5)
        self.assertEqual(manifest["algorithm"], "signal-catch-knn-v1+observed-dx-velocity-thresholds/1")
        self.assertEqual(manifest["evaluation_algorithm"], "signal-catch-knn-v1")
        self.assertEqual(manifest["temporal_evaluation"]["status"], "unavailable")
        self.assertEqual(manifest["sample_counts"], {
            "total": len(rows), "reviewed_ai_annotation": 0, "other_sources": len(rows),
        })
        play_probes = ((-80, 5), (80, 5), (0, 5))
        expected_play = tuple(policy.predict(*probe) for probe in play_probes)
        temporal_trace = ((0.0, 10, 50), (0.05, 0, 50), (0.1, 0, 50), (0.15, 10, 50))
        temporal.reset()
        expected_temporal = tuple(temporal.observe(*row) for row in temporal_trace)

        package.save_package_preview(plan, self.path)
        loaded = package.load_package(self.path)
        routed = package.load_learning_project(self.path)
        self.assertIsInstance(loaded, package.LearningPackage)
        self.assertIsInstance(routed, package.LearningPackage)
        reviewed = self._assert_project_review(package.PACKAGE_V5, routed)
        self.assertEqual(reviewed.project.trained_samples(), policy.trained_samples())
        self.assertEqual(reviewed.project.sample_sources, sources)
        self.assertEqual(loaded.teach_quality, quality)
        self.assertEqual(loaded.sample_sources, sources)
        self.assertEqual(loaded.temporal_indices, tuple(range(len(rows))))
        self.assertEqual(loaded.trained_samples(), policy.trained_samples())
        self.assertEqual(tuple(loaded.model.predict(*probe) for probe in play_probes), expected_play)
        loaded.temporal_model.reset()
        self.assertEqual(
            tuple(loaded.temporal_model.observe(*row) for row in temporal_trace),
            expected_temporal,
        )

    def test_v5_provenance_only_keeps_ai_rows_and_omits_absent_temporal_algorithm(self):
        from shadowplayer_worker.app.scope_preview import format_package_preview

        def add_ai_row(policy, action):
            last = policy.recorded_samples()[-1]
            policy.record(last[0] + 0.05, 12, 40, action)
            self.assertTrue(policy.train())
            sources = ("manual_keyboard",) * (policy.sample_count - 1) + ("reviewed_ai_annotation",)
            return package.prepare_package_preview(
                policy, source_category="mixed", consent_scope="this_local_export_only",
                sample_sources=sources, temporal_indices=(),
            )

        discrete = package.PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            discrete.record(index / 32, 80 * action, 5, action)
        self.assertTrue(discrete.train())

        continuous = package.PlayStyle()
        for index in range(24):
            action = (-0.75, 0.0, 0.4)[index % 3]
            continuous.record(index / 30, (index % 3) * 20, 50, action)
        self.assertTrue(continuous.train())

        for policy, action, expected_algorithm in (
            (discrete, -1, "signal-catch-knn-v1"),
            (continuous, 0.25, "signal-catch-knn-v2-continuous"),
        ):
            with self.subTest(algorithm=expected_algorithm):
                plan = add_ai_row(policy, action)
                manifest = plan.manifest
                self.assertEqual(manifest["algorithm"], expected_algorithm)
                self.assertEqual(manifest["temporal"]["status"], "not_included")
                self.assertIsNone(manifest["temporal"]["algorithm"])
                self.assertEqual(manifest["sample_counts"]["reviewed_ai_annotation"], 1)
                text = format_package_preview(plan)
                self.assertNotIn("+observed-dx-velocity-thresholds/1", text)
                self.assertIn("does not include a temporal policy", text)
                loaded = package._load_package_bytes(plan.data)
                self.assertIsNone(loaded.temporal_model)
                self.assertEqual(loaded.sample_sources[-1], "reviewed_ai_annotation")
                self.assertEqual(loaded.recorded_samples()[-1][3], action)

    def test_v5_rejects_non_string_consent_scope_without_mutating_source_policy(self):
        policy = self._continuous_policy()
        rows = policy.trained_samples()
        sources = ("manual_keyboard",) * len(rows)
        plan = package.prepare_package_preview(
            policy, source_category="manual_keyboard", consent_scope="this_local_export_only",
            sample_sources=sources, temporal_indices=(),
        )
        source_rows = policy.recorded_samples()
        source_hash = hashlib.sha256(plan.data).hexdigest()
        manifest_bytes, payload = package._read_archive(plan.data)
        for invalid in ([], {}):
            with self.subTest(invalid_type=type(invalid).__name__):
                document = json.loads(manifest_bytes.decode("ascii"))
                document["provenance"]["consent_scope"] = invalid
                damaged = package._archive_bytes(package._encode(document), payload)
                with self.assertRaises(ValueError):
                    package._load_package_bytes(damaged)
                self.assertEqual(policy.recorded_samples(), source_rows)
                self.assertEqual(hashlib.sha256(plan.data).hexdigest(), source_hash)

    def test_v6_visual_only_preview_routes_once_and_does_not_claim_readiness(self):
        examples = self._visual_examples(
            1, pillow_versions=(None,), input_sources=("no_action",)
        )
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=examples,
        )
        manifest = preview.manifest
        self.assertEqual(manifest["version"], package.PACKAGE_V6)
        self.assertEqual(manifest["package_schema"], package.LEARNING_BUNDLE_SCHEMA_V6)
        self.assertEqual(manifest["visual_model_status"], "not_included")
        self.assertEqual(manifest["visual_evaluation"]["status"], "not_evaluated")
        self.assertEqual(manifest["algorithms"], {
            "play_style": None, "temporal": None, "visual_rebuild": "visual-knn-v2",
        })
        self.assertEqual(manifest["visual_schema"], {
            "dataset": "shadowplayer-visual-dataset/2",
            "feature": "shadowplayer-visual-feature/2",
            "example": "shadowplayer-visual-example/2",
        })
        self.assertEqual(preview.size_bytes, len(preview.data))
        self.assertEqual(preview.sha256, hashlib.sha256(preview.data).hexdigest())
        self.assertEqual([entry.name for entry in preview.entries], list(package.FILES))
        for entry in preview.entries:
            encoded = entry.content_preview.encode("ascii")
            self.assertEqual(len(encoded), entry.size_bytes)
            self.assertEqual(hashlib.sha256(encoded).hexdigest(), entry.sha256)
        self.assertFalse(self.path.exists())

        package.save_package_preview(preview, self.path)
        before_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        loaded = package.load_learning_bundle(self.path)
        self.assertIsInstance(loaded, package.LearningBundle)
        self.assertIsNone(loaded.play_style)
        self.assertIsNone(loaded.temporal_policy)
        self.assertFalse(loaded.ready)
        self.assertEqual(loaded.visual_examples, examples)
        self.assertEqual(loaded.provenance.source_category, "unknown")
        self.assertEqual(loaded.provenance.consent_scope, "this_local_export_only")
        self.assertEqual(loaded.provenance.package_version, 6)
        self.assertEqual(loaded.provenance.third_party_dependencies, (
            package.DependencyProvenance("Pillow", (), 1),
        ))

        original_open = Path.open
        opened = []

        def count_open(path, *args, **kwargs):
            opened.append(path)
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", count_open):
            routed = package.load_learning_project(self.path)
        self.assertEqual(opened, [self.path])
        self.assertIsInstance(routed, package.LearningBundle)
        self.assertEqual(routed.visual_examples, examples)
        reviewed = self._assert_project_review(package.PACKAGE_V6, routed)
        self.assertEqual(reviewed.project.visual_examples, examples)
        routed_from_bytes = package.load_learning_project_bytes(preview.data)
        self.assertIsInstance(routed_from_bytes, package.LearningBundle)
        self.assertEqual(routed_from_bytes.visual_examples, examples)
        with self.assertRaises(ValueError):
            package.load_learning_project_bytes(b"invalid")
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before_hash)
        with self.assertRaises(ValueError):
            package.load_package(self.path)

    def test_v6_mixed_bundle_rebuilds_play_style_temporal_and_quality(self):
        rows, segments = self._temporal_demonstrations()
        policy = package.PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": len(rows),
            "direction_labels": 16,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        policy.teach_quality = quality
        sources = ("manual_keyboard",) * len(rows)
        temporal = TemporalImitation.fit(rows, segments)
        visual_examples = self._visual_examples(
            2, pillow_versions=("12.0.0", None),
            input_sources=("keyboard", "controller"),
        )
        plan = package.prepare_learning_bundle_preview(
            policy, source_category="manual_keyboard",
            consent_scope="this_local_export_only", sample_sources=sources,
            temporal_policy=temporal, temporal_indices=tuple(range(len(rows))),
            visual_examples=visual_examples,
        )
        manifest = plan.manifest
        self.assertEqual(manifest["version"], 6)
        self.assertEqual(manifest["dependencies"]["third_party"], [{
            "name": "Pillow", "versions": ["12.0.0"],
            "unknown_version_examples": 1,
        }])
        self.assertEqual(manifest["evaluation"], package._chronological_evaluation(
            list(policy.trained_samples())
        ))
        self.assertEqual(manifest["teach_quality"], quality)
        self.assertEqual(manifest["counts"], {
            "play_style": len(rows), "temporal": len(rows), "visual": 2,
        })
        self.assertEqual(manifest["visual_evaluation"]["status"], "not_evaluated")
        play_probes = ((-80, 50), (10, 50), (80, 50))
        expected_play = tuple(policy.predict(*probe) for probe in play_probes)
        temporal_trace = ((0.0, 10, 50), (0.05, 0, 50), (0.1, 0, 50), (0.15, 10, 50))
        temporal.reset()
        expected_temporal = tuple(temporal.observe(*sample) for sample in temporal_trace)

        package.save_package_preview(plan, self.path)
        loaded = package.load_learning_project(self.path)
        self.assertIsInstance(loaded, package.LearningBundle)
        self.assertTrue(loaded.ready)
        self.assertEqual(loaded.sample_sources, sources)
        self.assertEqual(loaded.temporal_indices, tuple(range(len(rows))))
        self.assertEqual(loaded.play_style.teach_quality, quality)
        self.assertEqual(loaded.play_style.trained_samples(), policy.trained_samples())
        self.assertEqual(tuple(loaded.play_style.predict(*probe) for probe in play_probes),
                         expected_play)
        self.assertEqual(loaded.visual_examples, visual_examples)
        loaded.temporal_policy.reset()
        self.assertEqual(tuple(loaded.temporal_policy.observe(*sample) for sample in temporal_trace),
                         expected_temporal)
        self.assertEqual(loaded.provenance.algorithms, (
            "signal-catch-knn-v1", package.TEMPORAL_ALGORITHM, "visual-knn-v2",
        ))

    def test_v6_visual_dataset_capacity_and_pillow_versions_round_trip(self):
        count = 512
        versions = tuple(
            None if index % 3 == 0 else "11.2.0" if index % 2 == 0 else "12.0.0"
            for index in range(count)
        )
        examples = self._visual_examples(
            count, pillow_versions=versions, label="界" * 32,
        )
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=examples,
        )
        self.assertLessEqual(preview.size_bytes, package.LEARNING_BUNDLE_LIMIT)
        manifest, payload = package._read_archive(
            preview.data, limit=package.LEARNING_BUNDLE_LIMIT
        )
        document = json.loads(payload.decode("ascii"))
        visual_data = document["visual_examples"]
        self.assertLessEqual(len(package._encode(visual_data)), package.VISUAL_DATASET_LIMIT)
        self.assertEqual(json.loads(manifest)["counts"]["visual"], count)
        self.assertEqual(json.loads(manifest)["dependencies"]["third_party"], [{
            "name": "Pillow", "versions": ["11.2.0", "12.0.0"],
            "unknown_version_examples": sum(version is None for version in versions),
        }])
        loaded = package.load_learning_project_bytes(preview.data)
        self.assertEqual(loaded.visual_examples, examples)
        self.assertEqual(
            tuple(example.feature.pillow_version for example in loaded.visual_examples),
            versions,
        )

    def test_v6_accepts_maximum_legal_visual_dataset_under_size_caps(self):
        from shadowplayer_worker.teaching import visual_teaching as vt

        feature = vt.VisualFeature(
            luma_grid=(255,) * vt.LUMA_VALUE_COUNT,
            chroma_grid=tuple(value for _ in range(vt.CHROMA_VALUE_COUNT // 2)
                              for value in (254, 1)),
            aspect_ratio_milli=16_000,
            mean_luminance_q255=250,
            contrast_q255=255,
            pillow_version="1." + "a" * 62,
        )
        examples = tuple(
            vt.VisualExample(
                example_id=vt.MAX_IDENTIFIER - 511 + index,
                feature=feature,
                label_id=1,
                confirmed_label="界" * 32,
                relative_time_ms=index * 169_000,
                segment_id=1,
                action=0.999999999,
                normalized_region=(
                    0.0123456789, 0.0234567891, 0.9765432109, 0.9876543211,
                ),
                input_source="controller",
            )
            for index in range(512)
        )
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=examples,
        )
        self.assertLessEqual(preview.size_bytes, package.LEARNING_BUNDLE_LIMIT)
        _manifest, payload = package._read_archive(
            preview.data, limit=package.LEARNING_BUNDLE_LIMIT
        )
        visual_bytes = package._encode(json.loads(payload.decode("ascii"))["visual_examples"])
        self.assertGreater(len(visual_bytes), 1_200_000)
        self.assertLessEqual(len(visual_bytes), package.VISUAL_DATASET_LIMIT)
        restored = package.load_learning_project_bytes(preview.data)
        self.assertEqual(restored.visual_examples, examples)

        with self.assertRaises(ValueError):
            package.prepare_learning_bundle_preview(
                None, source_category="unknown", consent_scope="unknown",
                sample_sources=(), visual_examples=(row for row in examples[:1]),
            )

    def test_v6_export_and_load_do_not_fit_or_activate_visual_model(self):
        from shadowplayer_worker.teaching.visual_teaching import VisualTeachingModel

        examples = self._visual_examples(1)
        with patch.object(VisualTeachingModel, "fit", side_effect=AssertionError("fit called")):
            preview = package.prepare_learning_bundle_preview(
                None, source_category="unknown", consent_scope="unknown",
                sample_sources=(), visual_examples=examples,
            )
            loaded = package.load_learning_project_bytes(preview.data)
        self.assertIsNone(loaded.play_style)
        self.assertIsNone(loaded.temporal_policy)
        self.assertFalse(loaded.ready)
        self.assertEqual(loaded.visual_examples, examples)

    def test_v6_rejects_tampered_preview_and_preserves_existing_output(self):
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=self._visual_examples(1),
        )
        self.assertFalse(self.path.exists())
        for modified in (
            replace(preview, data=b"arbitrary bytes"),
            replace(preview, size_bytes=preview.size_bytes + 1),
            replace(preview, entries=()),
            replace(preview, _manifest_json="{}"),
        ):
            with self.subTest(modified=modified.size_bytes):
                with self.assertRaises(ValueError):
                    package.save_package_preview(modified, self.path)
                self.assertFalse(self.path.exists())

        package.save_package_preview(preview, self.path)
        before_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(FileExistsError):
            package.save_package_preview(preview, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before_hash)
        failed_path = self.path.with_name("io-failure.zip")
        with patch.object(package.os, "fsync", side_effect=OSError("mock failure")):
            with self.assertRaises(OSError):
                package.save_package_preview(preview, failed_path)
        self.assertFalse(failed_path.exists())
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before_hash)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_v6_rejects_extra_fields_bad_bounds_schema_and_versions(self):
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=self._visual_examples(1),
        )
        manifest_bytes, payload_bytes = package._read_archive(
            preview.data, limit=package.LEARNING_BUNDLE_LIMIT
        )
        payload_document = json.loads(payload_bytes.decode("ascii"))
        cases = []

        document = dict(payload_document)
        document["unexpected"] = True
        cases.append(("extra-payload-field", package._archive_bytes(
            manifest_bytes, package._encode(document), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        document = json.loads(payload_bytes.decode("ascii"))
        document["visual_examples"]["feature_schema"] = "shadowplayer-visual-feature/1"
        cases.append(("feature-schema", package._archive_bytes(
            manifest_bytes, package._encode(document), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        document = json.loads(payload_bytes.decode("ascii"))
        document["visual_examples"]["examples"][0]["feature"]["luma_grid"][0] = 999
        cases.append(("out-of-bounds-feature", package._archive_bytes(
            manifest_bytes, package._encode(document), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        manifest_document = json.loads(manifest_bytes.decode("ascii"))
        manifest_document["version"] = 7
        cases.append(("incompatible-version", package._archive_bytes(
            package._encode(manifest_document), payload_bytes,
            limit=package.LEARNING_BUNDLE_LIMIT,
        )))
        cases.append(("sample-checksum", package._archive_bytes(
            manifest_bytes, payload_bytes + b" ", limit=package.LEARNING_BUNDLE_LIMIT
        )))
        cases.append(("zip-tail", preview.data + b"unlisted trailing data"))

        for name, data in cases:
            with self.subTest(name=name):
                self.path.write_bytes(data)
                with self.assertRaises(ValueError):
                    package.load_learning_project(self.path)

    def test_v7_visual_projects_round_trip_without_merging_projects(self):
        projects = self._separate_visual_projects()
        preview = package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_projects=projects,
        )
        from shadowplayer_worker.teaching import visual_teaching
        example_groups = tuple(
            tuple(visual_teaching.visual_examples_from_dict(dataset))
            for dataset in projects
        )
        preview_from_rows = package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_projects=example_groups,
        )
        self.assertEqual(preview_from_rows.data, preview.data)
        manifest = preview.manifest
        self.assertEqual(manifest["version"], package.PACKAGE_V7)
        self.assertEqual(manifest["package_schema"], package.LEARNING_BUNDLE_SCHEMA_V7)
        self.assertEqual(manifest["counts"], {
            "play_style": 0, "temporal": 0, "visual": 2, "visual_projects": 2,
        })
        self.assertEqual(manifest["visual_project_counts"], [
            {"examples": 1, "labels": 1}, {"examples": 1, "labels": 1},
        ])
        self.assertTrue(all(set(count) == {"examples", "labels"}
                            for count in manifest["visual_project_counts"]))
        manifest_text = json.dumps(manifest)
        for forbidden in ("project_id", "project_name", "file_name", "confirmed_label"):
            self.assertNotIn(forbidden, manifest_text)
        self.assertEqual([entry.name for entry in preview.entries], list(package.FILES))
        self.assertEqual(preview.size_bytes, len(preview.data))
        self.assertEqual(preview.sha256, hashlib.sha256(preview.data).hexdigest())
        for entry in preview.entries:
            content = entry.content_preview.encode("ascii")
            self.assertEqual(len(content), entry.size_bytes)
            self.assertEqual(hashlib.sha256(content).hexdigest(), entry.sha256)

        expected_projects = tuple(
            tuple(visual_teaching.visual_examples_from_dict(dataset))
            for dataset in projects
        )
        loaded_from_bytes = package.load_learning_project_bytes(preview.data)
        self.assertIsInstance(loaded_from_bytes, package.MultiVisualBundle)
        self.assertIsNone(loaded_from_bytes.play_style)
        self.assertIsNone(loaded_from_bytes.temporal_policy)
        self.assertEqual(loaded_from_bytes.sample_sources, ())
        self.assertEqual(loaded_from_bytes.temporal_indices, ())
        self.assertEqual(loaded_from_bytes.visual_projects, expected_projects)
        self.assertEqual(loaded_from_bytes.visual_projects[0][0].action, -0.5)
        self.assertEqual(loaded_from_bytes.visual_projects[1][0].action, 0.5)
        self.assertEqual(loaded_from_bytes.sample_count, 0)
        self.assertFalse(loaded_from_bytes.ready)
        self.assertEqual(loaded_from_bytes.provenance.source_category, "unknown")
        self.assertEqual(loaded_from_bytes.provenance.package_version, 7)
        self.assertEqual(loaded_from_bytes.provenance.third_party_dependencies, (
            package.DependencyProvenance("Pillow", ("12.0.0",), 1),
        ))

        tampered_previews = (
            replace(preview, data=b"unverified bytes"),
            replace(preview, size_bytes=preview.size_bytes + 1),
            replace(preview, entries=()),
            replace(preview, _manifest_json="{}"),
        )
        for tampered in tampered_previews:
            with self.assertRaises(ValueError):
                package.save_package_preview(tampered, self.path)
            self.assertFalse(self.path.exists())
        package.save_package_preview(preview, self.path)
        self.assertEqual(self.path.read_bytes(), preview.data)
        loaded_from_path = package.load_learning_project(self.path)
        self.assertIsInstance(loaded_from_path, package.MultiVisualBundle)
        self.assertEqual(loaded_from_path.visual_projects, expected_projects)
        reviewed = self._assert_project_review(package.PACKAGE_V7, loaded_from_path)
        self.assertEqual(reviewed.project.visual_projects, expected_projects)
        with self.assertRaises(ValueError):
            package.load_learning_bundle(self.path)
        with self.assertRaises(FileExistsError):
            package.save_package_preview(preview, self.path)
        self.assertEqual(self.path.read_bytes(), preview.data)

    def test_v7_mixed_bundle_rebuilds_play_style_temporal_and_preserves_visual_split(self):
        rows, segments = self._temporal_demonstrations()
        policy = package.PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": len(rows),
            "direction_labels": 16,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        policy.teach_quality = quality
        temporal = TemporalImitation.fit(rows, segments)
        sources = ("manual_keyboard",) * len(rows)
        projects = self._separate_visual_projects()
        preview = package.prepare_multi_visual_bundle_preview(
            policy, source_category="manual_keyboard",
            consent_scope="this_local_export_only", sample_sources=sources,
            temporal_policy=temporal, temporal_indices=tuple(range(len(rows))),
            visual_projects=projects,
        )
        self.assertEqual(preview.manifest["counts"], {
            "play_style": len(rows), "temporal": len(rows),
            "visual": 2, "visual_projects": 2,
        })
        self.assertEqual(preview.manifest["algorithms"]["visual_rebuild"], "visual-knn-v2")
        self.assertEqual(preview.manifest["evaluation"],
                         package._chronological_evaluation(list(policy.trained_samples())))
        loaded = package.load_learning_project_bytes(preview.data)
        self.assertIsInstance(loaded, package.MultiVisualBundle)
        self.assertEqual(loaded.provenance.package_version, 7)
        self.assertEqual(loaded.sample_count, policy.sample_count)
        self.assertEqual(loaded.sample_sources, sources)
        self.assertEqual(loaded.temporal_indices, tuple(range(len(rows))))
        self.assertEqual(loaded.play_style.trained_samples(), policy.trained_samples())
        self.assertEqual(loaded.teach_quality, quality)
        self.assertEqual(loaded.visual_projects, tuple(
            tuple(package._visual_dataset_functions()[1](dataset)) for dataset in projects
        ))
        self.assertEqual(loaded.temporal_policy.to_dict(), temporal.to_dict())

    def test_v7_requires_two_nonempty_projects_and_caps_total_visual_rows(self):
        from shadowplayer_worker.teaching import visual_teaching

        projects = self._separate_visual_projects()
        empty_project = visual_teaching.visual_examples_to_dict(())
        for invalid in ((), projects[:1], (empty_project, projects[1])):
            with self.subTest(project_count=len(invalid)):
                with self.assertRaises(ValueError):
                    package.prepare_multi_visual_bundle_preview(
                        None, source_category="unknown", consent_scope="unknown",
                        sample_sources=(), visual_projects=invalid,
                    )
        with self.assertRaisesRegex(ValueError, "consistent input form"):
            package.prepare_multi_visual_bundle_preview(
                None, source_category="unknown", consent_scope="unknown",
                sample_sources=(),
                visual_projects=(projects[0],
                                 tuple(visual_teaching.visual_examples_from_dict(projects[1]))),
            )

        distant_rows = list(self._visual_examples(
            2, input_sources=("keyboard", "keyboard")
        ))
        distant_rows[1] = replace(
            distant_rows[1], normalized_region=(0.2, 0.2, 0.8, 0.8)
        )
        with self.assertRaisesRegex(ValueError, "region anchor"):
            package.prepare_multi_visual_bundle_preview(
                None, source_category="unknown", consent_scope="unknown",
                sample_sources=(), visual_projects=(
                    tuple(distant_rows),
                    tuple(visual_teaching.visual_examples_from_dict(projects[1])),
                ),
            )

        maximum_projects = (
            visual_teaching.visual_examples_to_dict(self._visual_examples(256)),
            visual_teaching.visual_examples_to_dict(self._visual_examples(256)),
        )
        maximum_preview = package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="unknown",
            sample_sources=(), visual_projects=maximum_projects,
        )
        self.assertLessEqual(maximum_preview.size_bytes, package.LEARNING_BUNDLE_LIMIT)
        loaded = package.load_learning_project_bytes(maximum_preview.data)
        self.assertEqual(tuple(len(project) for project in loaded.visual_projects), (256, 256))
        self.assertEqual(maximum_preview.manifest["counts"]["visual"], 512)

        over_limit_projects = (
            maximum_projects[0],
            visual_teaching.visual_examples_to_dict(self._visual_examples(257)),
        )
        with self.assertRaisesRegex(ValueError, "512 example limit"):
            package.prepare_multi_visual_bundle_preview(
                None, source_category="unknown", consent_scope="unknown",
                sample_sources=(), visual_projects=over_limit_projects,
            )
        with self.assertRaisesRegex(ValueError, "Package too large"):
            package._archive_bytes(b"{}", b"x" * package.LEARNING_BUNDLE_LIMIT,
                                   limit=package.LEARNING_BUNDLE_LIMIT)

    def test_v7_rejects_project_corruption_and_manifest_count_tampering(self):
        projects = self._separate_visual_projects()
        preview = package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_projects=projects,
        )
        manifest_bytes, payload_bytes = package._read_archive(
            preview.data, limit=package.LEARNING_BUNDLE_LIMIT
        )
        cases = []

        payload = json.loads(payload_bytes.decode("ascii"))
        payload["visual_projects"][0]["examples"][0]["feature"]["luma_grid"][0] = 999
        cases.append(("feature-bounds", package._archive_bytes(
            manifest_bytes, package._encode(payload), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        payload = json.loads(payload_bytes.decode("ascii"))
        del payload["visual_projects"][1]["example_schema"]
        cases.append(("missing-project-schema", package._archive_bytes(
            manifest_bytes, package._encode(payload), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        payload = json.loads(payload_bytes.decode("ascii"))
        payload["visual_projects"][0]["private_name"] = "must-not-be-accepted"
        cases.append(("project-extra-field", package._archive_bytes(
            manifest_bytes, package._encode(payload), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        payload = json.loads(payload_bytes.decode("ascii"))
        payload["visual_projects"][0] = payload["visual_projects"][0]["examples"]
        cases.append(("wire-raw-rows", package._archive_bytes(
            manifest_bytes, package._encode(payload), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        payload = json.loads(payload_bytes.decode("ascii"))
        payload["unexpected"] = "not-allowed"
        cases.append(("payload-extra-field", package._archive_bytes(
            manifest_bytes, package._encode(payload), limit=package.LEARNING_BUNDLE_LIMIT
        )))

        manifest = json.loads(manifest_bytes.decode("ascii"))
        manifest["counts"]["visual_projects"] = True
        cases.append(("strict-integer-count", package._archive_bytes(
            package._encode(manifest), payload_bytes, limit=package.LEARNING_BUNDLE_LIMIT
        )))

        manifest = json.loads(manifest_bytes.decode("ascii"))
        manifest["visual_project_counts"][0]["project_id"] = "not-allowed"
        cases.append(("no-project-identifiers", package._archive_bytes(
            package._encode(manifest), payload_bytes, limit=package.LEARNING_BUNDLE_LIMIT
        )))

        for name, data in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    package.load_learning_project_bytes(data)

        from shadowplayer_worker.teaching import visual_teaching
        rows = self._visual_examples(2, input_sources=("keyboard", "keyboard"))
        one_multi_row_project = visual_teaching.visual_examples_to_dict(rows)
        anchor_preview = package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="unknown",
            sample_sources=(), visual_projects=(one_multi_row_project, projects[1]),
        )
        anchor_manifest, anchor_payload_bytes = package._read_archive(
            anchor_preview.data, limit=package.LEARNING_BUNDLE_LIMIT
        )
        anchor_payload = json.loads(anchor_payload_bytes.decode("ascii"))
        anchor_payload["visual_projects"][0]["examples"][1][
            "normalized_region"
        ] = [0.2, 0.2, 0.8, 0.8]
        damaged_anchor = package._archive_bytes(
            anchor_manifest, package._encode(anchor_payload),
            limit=package.LEARNING_BUNDLE_LIMIT,
        )
        with self.assertRaisesRegex(ValueError, "region anchor"):
            package.load_learning_project_bytes(damaged_anchor)

        document = json.loads(manifest_bytes.decode("ascii"))
        document["version"] = 8
        incompatible = package._archive_bytes(
            package._encode(document), payload_bytes, limit=package.LEARNING_BUNDLE_LIMIT
        )
        with self.assertRaises(ValueError):
            package.load_learning_project_bytes(incompatible)

    def test_v7_visual_import_does_not_fit_or_activate_a_model(self):
        from shadowplayer_worker.teaching.visual_teaching import VisualTeachingModel

        preview = package.prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="unknown",
            sample_sources=(), visual_projects=self._separate_visual_projects(),
        )
        with patch.object(VisualTeachingModel, "fit", side_effect=AssertionError("fit called")):
            loaded = package.load_learning_project_bytes(preview.data)
        self.assertIsInstance(loaded, package.MultiVisualBundle)
        self.assertFalse(loaded.ready)
        self.assertIsNone(loaded.play_style)
        self.assertIsNone(loaded.temporal_policy)

    def test_learning_project_malformed_archives_normalize_to_value_error(self):
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=self._visual_examples(1),
        )
        crc_corrupted = bytearray(preview.data)
        needle = b"shadowplayer-learning-bundle/6"
        marker = crc_corrupted.find(needle)
        self.assertGreaterEqual(marker, 0)
        crc_corrupted[marker + len(needle) - 1] = ord("7")
        deep_manifest = (b'{"version":6,"nested":'
                         + b"[" * 2000 + b"0" + b"]" * 2000 + b"}")
        cases = (
            ("short-header", b"PK\x03\x04" + b"\x00" * 11),
            ("truncated", preview.data[:-25]),
            ("crc", bytes(crc_corrupted)),
            ("non-ascii-manifest", package._archive_bytes(
                b"\xff", b"{}", limit=package.LEARNING_BUNDLE_LIMIT
            )),
            ("deep-json", package._archive_bytes(
                deep_manifest, b"{}", limit=package.LEARNING_BUNDLE_LIMIT
            )),
        )
        for name, data in cases:
            with self.subTest(name=name):
                self.path.write_bytes(data)
                with self.assertRaises(ValueError):
                    package.load_learning_project(self.path)
                with self.assertRaises(ValueError):
                    package.load_learning_project_review(self.path)

    def test_project_review_rejects_an_oversized_archive(self):
        self.path.write_bytes(b"PK\x03\x04" + b"\x00" * package.LEARNING_BUNDLE_LIMIT)
        with self.assertRaisesRegex(ValueError, "too large"):
            package.load_learning_project_review(self.path)

    def test_v8_review_provenance_round_trip_and_legacy_bytes(self):
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        rows, segments = self._temporal_demonstrations()
        policy = package.PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        temporal = TemporalImitation.fit(rows, segments)
        sources = ("manual_keyboard",) * len(rows)
        options = dict(source_category="manual_keyboard", consent_scope="this_local_export_only")
        legacy = package.prepare_package_preview(policy, **options)
        self.assertEqual(legacy.manifest["version"], 4)
        base = package.prepare_package_preview(
            policy, **options, sample_sources=sources, temporal_policy=temporal,
            temporal_indices=tuple(range(len(rows))),
        )
        examples = examples_from_rows(rows, sources, tuple(range(len(rows))), tuple(segments))
        examples = tuple(replace(item, round_completed=(True, False, None)[i % 3])
                         for i, item in enumerate(examples))
        plan = package.prepare_review_provenance_preview(base, examples)
        loaded = package.load_learning_project_bytes(plan.data)
        self.assertEqual(loaded.package_version, 8)
        self.assertEqual(loaded.review_base_version, 5)
        self.assertEqual(loaded.review_provenance, tuple((item.round_completed, None) for item in examples))
        self.assertEqual(loaded.sample_sources, sources)
        self.assertEqual(loaded.trained_samples(), policy.trained_samples())
        self.assertEqual(loaded.temporal_model.to_dict(), temporal.to_dict())
        self.assertEqual(loaded.model.predict(80, 5), policy.predict(80, 5))
        self.assertEqual(base.data, package.prepare_package_preview(
            policy, **options, sample_sources=sources, temporal_policy=temporal,
            temporal_indices=tuple(range(len(rows))),
        ).data)
        package.save_package_preview(plan, self.path)
        self.assertEqual(self.path.read_bytes(), plan.data)
        reviewed = self._assert_project_review(package.PACKAGE_V8, loaded)
        self.assertEqual(reviewed.project.review_base_version, 5)
        self.assertEqual(reviewed.project.review_provenance, loaded.review_provenance)
        self.assertEqual(reviewed.sha256, plan.sha256)
        self.assertNotEqual(reviewed.sha256, base.sha256)
        with self.assertRaises(FileExistsError):
            package.save_package_preview(plan, self.path)
        with self.assertRaises(ValueError):
            package.load_package(self.path)

    def test_v8_full_capacity_keeps_order_and_unknown_status(self):
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        policy = package.PlayStyle()
        for i in range(package.PlayStyle.CAPACITY):
            policy.record(i / 50, -50 if i % 2 else 50, 5, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        rows = policy.trained_samples()
        sources = ("manual_keyboard",) * len(rows)
        examples = list(examples_from_rows(rows, sources))
        examples[-1] = replace(examples[-1], round_completed=True)
        base = package.prepare_package_preview(
            policy, source_category="manual_keyboard", consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        plan = package.prepare_review_provenance_preview(base, examples)
        loaded = package.load_learning_project_bytes(plan.data)
        self.assertEqual(len(loaded.review_provenance), 2048)
        self.assertEqual(loaded.review_provenance[0], (None, None))
        self.assertEqual(loaded.review_provenance[-1], (True, None))
        self.assertEqual(loaded.trained_samples(), rows)

    def test_v8_visual_projects_and_ai_modes_remain_separate(self):
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        rows = self.policy.trained_samples()
        sources = ("manual_pointer",) * (len(rows) - 3) + ("reviewed_ai_annotation",) * 3
        examples = list(examples_from_rows(rows, sources))
        examples[0] = replace(examples[0], round_completed=True)
        examples[1] = replace(examples[1], round_completed=False)
        for index, mode in zip(range(len(rows) - 3, len(rows)), ("local", "cloud", "unknown")):
            examples[index] = replace(examples[index], ai_mode=mode)
        options = dict(source_category="mixed", consent_scope="this_local_export_only",
                       sample_sources=sources)
        visual_rows = self._visual_examples(1)
        single = package.prepare_learning_bundle_preview(self.policy, **options, visual_examples=visual_rows)
        projects = self._separate_visual_projects()
        multi = package.prepare_multi_visual_bundle_preview(self.policy, **options, visual_projects=projects)
        for base, version in ((single, 6), (multi, 7)):
            with self.subTest(version=version):
                plan = package.prepare_review_provenance_preview(base, tuple(examples))
                loaded = package.load_learning_project_bytes(plan.data)
                self.assertEqual(loaded.review_base_version, version)
                self.assertEqual(loaded.review_provenance[-3:], ((None, "local"), (None, "cloud"), (None, "unknown")))
                self.assertEqual(loaded.play_style.trained_samples(), rows)
                original = package.load_learning_project_bytes(base.data)
                from shadowplayer_worker.app.scope_preview import format_visual_bundle_preview
                displayed_rows = (original.visual_examples if version == 6
                                  else original.visual_projects)
                preview_text = format_visual_bundle_preview(plan, displayed_rows)
                self.assertIn("v8", preview_text)
                self.assertIn(plan.sha256, preview_text)
                self.assertIn("1 local, 1 cloud", preview_text)
                if version == 6:
                    self.assertEqual(loaded.visual_examples, original.visual_examples)
                else:
                    self.assertEqual(loaded.visual_projects, original.visual_projects)
                self.assertIsNone(original.review_provenance)
                self.path.write_bytes(plan.data)
                reviewed = self._assert_project_review(package.PACKAGE_V8, loaded)
                self.assertEqual(reviewed.project.review_base_version, version)
                self.assertEqual(reviewed.sha256, plan.sha256)

    def test_v8_rejects_misaligned_or_modified_review_and_noncanonical_archives(self):
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        rows = self.policy.trained_samples()
        sources = ("manual_keyboard",) * len(rows)
        base = package.prepare_package_preview(
            self.policy, source_category="manual_keyboard", consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        examples = examples_from_rows(rows, sources, round_completed=True)
        for changed in (
            (replace(examples[0], row=(*rows[0][:3], float(rows[0][3]))), *examples[1:]),
            (replace(examples[0], source_category="unknown"), *examples[1:]),
            (replace(examples[0], round_completed=1), *examples[1:]),
            (replace(examples[0], ai_mode="cloud"), *examples[1:]),
            (replace(examples[0], temporal_order=0, temporal_segment=0), *examples[1:]),
            (replace(examples[0], example_id=examples[1].example_id), *examples[1:]),
            tuple(reversed(examples)),
        ):
            with self.subTest(changed=changed[0].example_id), self.assertRaises(ValueError):
                package.prepare_review_provenance_preview(base, changed)
        plan = package.prepare_review_provenance_preview(base, examples)
        manifest, payload = package._read_archive(plan.data, limit=package.LEARNING_BUNDLE_LIMIT)
        for mutate in (
            lambda doc: doc["review_rows"][0].__setitem__(0, False),
            lambda doc: doc["review_rows"][0].__setitem__(0, 1),
            lambda doc: doc["review_rows"][0].__setitem__(1, "cloud"),
            lambda doc: doc.__setitem__("extra", True),
            lambda doc: doc.__setitem__("base_sha256", "0" * 64),
        ):
            doc = json.loads(manifest)
            mutate(doc)
            data = package._archive_bytes(package._encode(doc), payload, limit=package.LEARNING_BUNDLE_LIMIT)
            with self.assertRaises(ValueError):
                package.load_learning_project_bytes(data)
        with self.assertRaises(ValueError):
            package.load_learning_project_bytes(plan.data + b"extra")
        with self.assertRaises(ValueError):
            package.prepare_review_provenance_preview(
                package.prepare_package_preview(self.policy, source_category="manual_keyboard",
                                                consent_scope="this_local_export_only"), examples,
            )


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_beta_package
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_SourceCode05
