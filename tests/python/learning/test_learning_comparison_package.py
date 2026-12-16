"""Offline portable comparison-package checks. OpenAI-Codex_beta_package."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning import learning_comparison as comparison
from shadowplayer_worker.learning import learning_comparison_package as package


class ComparisonPackageTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "dataset.spcompare.json"

    def _dataset(self, *, with_ai=True):
        training = tuple(
            comparison.ComparisonRow(
                sample_id=f"sample-{index + 1:04d}",
                row=(index / 10, 30 + index * 9, 40 + index % 3, -1 if index < 8 else 1),
                source_category=("manual_keyboard" if index % 2 else "manual_pointer"),
                ai_mode=None,
            )
            for index in range(16)
        )
        ai = (
            tuple(
                comparison.ComparisonRow(
                    sample_id=f"sample-{17 + index:04d}",
                    row=(2.0 + index / 10, 210 + index * 10, 60 + index, 0.75 if index % 2 else -1),
                    source_category="reviewed_ai_annotation",
                    ai_mode=mode,
                )
                for index, mode in enumerate(("local", "cloud", "unknown"))
            ) if with_ai else ()
        )
        holdout_offset = 17 + len(ai)
        holdout = tuple(
            comparison.ComparisonRow(
                sample_id=f"sample-{holdout_offset + index:04d}",
                row=(4.0 + index / 10, 350 + index * 10, 90 + index, -1 if index % 2 else 0.5),
                source_category="manual_game_controller",
                ai_mode=None,
            )
            for index in range(4)
        )
        dataset = comparison.ComparisonDataset(training, ai, holdout)
        comparison.validate_comparison_dataset(dataset)
        return dataset

    def _rewrite(self, document):
        dataset_bytes = package._canonical_json(document["dataset"])
        document["dataset_sha256"] = hashlib.sha256(dataset_bytes).hexdigest()
        return package._canonical_json(document)

    def test_round_trip_preserves_partitions_provenance_types_and_recomputed_report(self):
        source = self._dataset()
        original_report = comparison.compare_learning_data(source)
        preview = package.prepare_comparison_preview(source)
        preview_again = package.prepare_comparison_preview(source)
        self.assertEqual(preview_again.data, preview.data)
        self.assertEqual(preview.size_bytes, len(preview.data))
        self.assertEqual(preview.sha256, hashlib.sha256(preview.data).hexdigest())
        self.assertIn("training_rows: 16", preview.content_preview)
        self.assertIn("reviewed_ai_rows: 3", preview.content_preview)
        self.assertIn("human_holdout_rows: 4", preview.content_preview)
        self.assertNotIn("sample-0001", preview.content_preview)
        self.assertEqual(json.loads(preview.data)["schema"], comparison.COMPARISON_SCHEMA)
        self.assertEqual(json.loads(preview.data)["algorithm"], comparison.COMPARISON_ALGORITHM)

        restored = package.load_comparison_bytes(preview.data)
        self.assertEqual(restored, source)
        self.assertIs(type(restored.training_rows[0].row[0]), float)
        self.assertIs(type(restored.training_rows[0].row[1]), int)
        self.assertIs(type(restored.reviewed_ai_rows[0].row[3]), int)
        self.assertIs(type(restored.reviewed_ai_rows[1].row[3]), float)
        self.assertEqual(
            comparison.compare_learning_data(restored),
            original_report,
        )

    def test_path_load_reads_exact_file_and_no_ai_rows_remain_explicit(self):
        source = self._dataset(with_ai=False)
        preview = package.prepare_comparison_preview(source)
        package.save_comparison_preview(preview, self.path)
        before = self.path.read_bytes()
        original_open = Path.open
        opened = []

        def count_open(path, *args, **kwargs):
            opened.append(path)
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", count_open):
            restored = package.load_comparison(self.path)
        self.assertEqual(opened, [self.path])
        self.assertEqual(restored, source)
        self.assertEqual(self.path.read_bytes(), before)
        report = comparison.compare_learning_data(restored)
        groups = {group.mode: group for group in report.groups}
        for mode in ("local", "cloud", "unknown"):
            group = groups[mode]
            self.assertEqual(group.status, "no_ai_samples")
            self.assertEqual(group.holdout_count, len(source.human_holdout_rows))
            self.assertEqual(group.predictions, ())
            self.assertIsNone(group.coverage)
            self.assertIsNone(group.direction_accuracy)
            self.assertIsNone(group.improved_count)

    def test_round_trip_accepts_the_2048_row_capacity_boundary(self):
        rows = []
        for index in range(2047):
            rows.append(comparison.ComparisonRow(
                sample_id=f"sample-{index + 1:04d}",
                row=(index / 10, -480 + index % 961, index // 961,
                     -1 if index % 2 == 0 else 1),
                source_category=("manual_keyboard" if index % 2 else "manual_pointer"),
                ai_mode=None,
            ))
        holdout = comparison.ComparisonRow(
            sample_id="sample-2048",
            row=(204.7, -480 + 2047 % 961, 2047 // 961, 0.25),
            source_category="manual_game_controller",
            ai_mode=None,
        )
        dataset = comparison.ComparisonDataset(tuple(rows), (), (holdout,))
        comparison.validate_comparison_dataset(dataset)
        preview = package.prepare_comparison_preview(dataset)
        self.assertLessEqual(preview.size_bytes, package.MAX_COMPARISON_BYTES)
        restored = package.load_comparison_bytes(preview.data)
        self.assertEqual(restored, dataset)
        self.assertEqual(
            sum(map(len, (restored.training_rows, restored.reviewed_ai_rows,
                          restored.human_holdout_rows))),
            2048,
        )

    def test_rejects_duplicate_keys_unknown_fields_bad_hash_version_and_algorithm(self):
        preview = package.prepare_comparison_preview(self._dataset())
        document = json.loads(preview.data)
        duplicate_key = preview.data.replace(
            b'"schema":', b'"schema":"other","schema":', 1
        )
        cases = [("duplicate-key", duplicate_key)]

        unknown_top = dict(document)
        unknown_top["extra"] = "blocked"
        cases.append(("unknown-top-field", package._canonical_json(unknown_top)))

        unknown_group = json.loads(preview.data)
        unknown_group["dataset"]["extra"] = []
        cases.append(("unknown-dataset-field", self._rewrite(unknown_group)))

        unknown_row = json.loads(preview.data)
        unknown_row["dataset"]["training_rows"][0]["note"] = "private"
        cases.append(("unknown-row-field", self._rewrite(unknown_row)))

        bad_hash = dict(document)
        bad_hash["dataset_sha256"] = "0" * 64
        cases.append(("hash-mismatch", package._canonical_json(bad_hash)))

        bad_version = dict(document)
        bad_version["version"] = 2
        cases.append(("version", package._canonical_json(bad_version)))

        bad_algorithm = dict(document)
        bad_algorithm["algorithm"] = "untrusted"
        cases.append(("algorithm", package._canonical_json(bad_algorithm)))

        for name, data in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as caught:
                    package.load_comparison_bytes(data)
                self.assertNotIn("private", str(caught.exception))

    def test_rejects_nonfinite_boolean_range_overlap_and_bad_ai_provenance(self):
        preview = package.prepare_comparison_preview(self._dataset())
        cases = []

        nonfinite = json.loads(preview.data)
        nonfinite["dataset"]["training_rows"][0]["row"][1] = float("nan")
        nonfinite_bytes = json.dumps(
            nonfinite, allow_nan=True, ensure_ascii=True, sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        with self.assertRaises(ValueError):
            package.load_comparison_bytes(nonfinite_bytes)

        boolean = json.loads(preview.data)
        boolean["dataset"]["training_rows"][0]["row"][1] = True
        cases.append(("boolean-number", self._rewrite(boolean)))

        bad_range = json.loads(preview.data)
        bad_range["dataset"]["human_holdout_rows"][0]["row"][2] = -1
        cases.append(("numeric-range", self._rewrite(bad_range)))

        overlap = json.loads(preview.data)
        overlap["dataset"]["human_holdout_rows"][0]["row"][1:3] = (
            overlap["dataset"]["training_rows"][0]["row"][1:3]
        )
        cases.append(("split-overlap", self._rewrite(overlap)))

        bad_ai_mode = json.loads(preview.data)
        bad_ai_mode["dataset"]["reviewed_ai_rows"][0]["ai_mode"] = None
        cases.append(("missing-ai-mode", self._rewrite(bad_ai_mode)))

        bad_manual_mode = json.loads(preview.data)
        bad_manual_mode["dataset"]["training_rows"][0]["ai_mode"] = "local"
        cases.append(("manual-ai-mode", self._rewrite(bad_manual_mode)))

        for name, data in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    package.load_comparison_bytes(data)

        with self.assertRaises(ValueError):
            package.load_comparison_bytes(b'{"schema":"x","value":NaN}')
        with self.assertRaises(ValueError):
            package.load_comparison_bytes(preview.data + b" ")
        with self.assertRaises(ValueError):
            package.load_comparison_bytes(preview.data + b" " * package.MAX_COMPARISON_BYTES)

    def test_rejects_invalid_dataset_on_export_without_disclosing_values(self):
        dataset = self._dataset()
        bad = replace(
            dataset,
            human_holdout_rows=(dataset.training_rows[0],),
        )
        with self.assertRaises(ValueError) as caught:
            package.prepare_comparison_preview(bad)
        self.assertEqual(str(caught.exception), "Invalid comparison dataset")

        empty = comparison.ComparisonDataset((), (), ())
        with self.assertRaises(ValueError):
            package.prepare_comparison_preview(empty)
        empty_wire = {
            "training_rows": [], "reviewed_ai_rows": [], "human_holdout_rows": [],
        }
        empty_digest = hashlib.sha256(package._canonical_json(empty_wire)).hexdigest()
        empty_document = {
            "schema": comparison.COMPARISON_SCHEMA,
            "version": package.COMPARISON_VERSION,
            "algorithm": comparison.COMPARISON_ALGORITHM,
            "dataset": empty_wire,
            "dataset_sha256": empty_digest,
        }
        with self.assertRaises(ValueError):
            package.load_comparison_bytes(package._canonical_json(empty_document))

    def test_save_is_exact_exclusive_and_rejects_modified_previews(self):
        preview = package.prepare_comparison_preview(self._dataset())
        self.assertFalse(self.path.exists())
        for modified in (
            replace(preview, data=b"arbitrary"),
            replace(preview, size_bytes=preview.size_bytes + 1),
            replace(preview, size_bytes=True),
            replace(preview, sha256="0" * 64),
            replace(preview, content_preview="altered"),
        ):
            with self.subTest(size=modified.size_bytes, preview=modified.content_preview[:12]):
                with self.assertRaises(ValueError):
                    package.save_comparison_preview(modified, self.path)
                self.assertFalse(self.path.exists())

        package.save_comparison_preview(preview, self.path)
        self.assertEqual(self.path.read_bytes(), preview.data)
        original_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(FileExistsError):
            package.save_comparison_preview(preview, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), original_hash)

    def test_write_failures_do_not_publish_or_damage_an_existing_file(self):
        preview = package.prepare_comparison_preview(self._dataset())
        short_target = self.path.with_name("short.spcompare.json")
        protected_target = self.path.with_name("protected.spcompare.json")
        protected_target.write_bytes(b"preserve original")
        protected_hash = hashlib.sha256(protected_target.read_bytes()).hexdigest()
        original_factory = package.tempfile.NamedTemporaryFile

        class PartialWriter:
            def __init__(self, wrapped, report_full_length):
                self._wrapped = wrapped
                self._report_full_length = report_full_length

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def __enter__(self):
                self._wrapped.__enter__()
                return self

            def __exit__(self, *args):
                return self._wrapped.__exit__(*args)

            def write(self, data):
                partial = data[:len(data) // 2]
                self._wrapped.write(partial)
                if self._report_full_length:
                    return len(data)
                return len(partial)

        def writer_factory(*args, report_full_length=False, **kwargs):
            return PartialWriter(
                original_factory(*args, **kwargs), report_full_length=report_full_length
            )

        with patch.object(package.tempfile, "NamedTemporaryFile", side_effect=writer_factory):
            with self.assertRaises(OSError):
                package.save_comparison_preview(preview, short_target)
        self.assertFalse(short_target.exists())

        with patch.object(
                package.tempfile, "NamedTemporaryFile",
                side_effect=lambda *args, **kwargs: writer_factory(
                    *args, report_full_length=True, **kwargs
                )):
            with self.assertRaises(OSError):
                package.save_comparison_preview(preview, protected_target)
        self.assertEqual(
            hashlib.sha256(protected_target.read_bytes()).hexdigest(), protected_hash
        )

        failed_target = self.path.with_name("failed.spcompare.json")
        with patch.object(package.os, "fsync", side_effect=OSError("mock failure")):
            with self.assertRaises(OSError):
                package.save_comparison_preview(preview, failed_target)
        self.assertFalse(failed_target.exists())
        self.assertEqual(
            hashlib.sha256(protected_target.read_bytes()).hexdigest(), protected_hash
        )
        self.assertEqual(
            {entry.name for entry in self.path.parent.iterdir()},
            {protected_target.name},
        )


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
