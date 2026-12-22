"""Fixed learning ZIP compatibility snapshots. OpenAI-Codex_SourceCode01."""

import hashlib
import io
import json
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZIP_STORED, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning import learning_package as package
from shadowplayer_worker.learning.learning_review import examples_from_rows


_FIXED_ROWS = (
    (0.0, -70.0, 5.0, -1),
    (0.05, -70.0, 5.0, -1),
    (0.1, -70.0, 5.0, -1),
    (0.15, -70.0, 5.0, -1),
    (0.2, -70.0, 5.0, -1),
    (0.25, -70.0, 5.0, -1),
    (0.3, -70.0, 5.0, -1),
    (0.35, 70.0, 5.0, 1),
    (0.4, 70.0, 5.0, 1),
    (0.45, 70.0, 5.0, 1),
    (0.5, 70.0, 5.0, 1),
    (0.55, 70.0, 5.0, 1),
    (0.6, 70.0, 5.0, 1),
    (0.65, 70.0, 5.0, 1),
)
_FIXED_SOURCES = ("manual_keyboard",) * 13 + ("reviewed_ai_annotation",)
_FIXED_REVIEW_ROWS = (
    (True, None),
    (False, None),
    *((None, None),) * 11,
    (None, "local"),
)


def _fixed_json(value):
    """Encode the frozen ASCII snapshot structure without product serializers."""
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode("ascii")


def _fixed_zip(manifest, samples):
    """Build the two-member stored ZIP layout from fixed JSON bytes."""
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for name, content in (("manifest.json", manifest), ("samples.json", samples)):
            info = ZipInfo(name)
            info.create_system = 0
            archive.writestr(info, content)
    return stream.getvalue()


def _fixed_snapshots():
    """Return independent, synthetic v5 and v8 package snapshots."""
    samples = _fixed_json({
        "schema": "shadowplayer-learning-bundle/5",
        "rows": _FIXED_ROWS,
        "sample_sources": _FIXED_SOURCES,
        "temporal": None,
        "temporal_indices": (),
    })
    unavailable_evaluation = {
        "schema": "shadowplayer-chronological-evaluation/1",
        "scope": "internal",
        "status": "unavailable",
        "reason": "too_few_samples",
    }
    base_manifest = {
        "version": 5,
        "package_schema": "shadowplayer-learning-package/5",
        "algorithm": "signal-catch-knn-v1",
        "dependencies": {"python": "3.14.0", "third_party": []},
        "columns": ["elapsed_seconds", "dx", "dy", "action"],
        "count": 14,
        "file_sha256": {"samples.json": hashlib.sha256(samples).hexdigest()},
        "provenance": {
            "source_category": "mixed",
            "consent_scope": "this_local_export_only",
        },
        "evaluation": unavailable_evaluation,
        "evaluation_algorithm": "signal-catch-knn-v1",
        "temporal_evaluation": {
            "schema": "shadowplayer-chronological-evaluation/1",
            "scope": "internal",
            "status": "unavailable",
            "reason": "not_separately_evaluated",
        },
        "sample_counts": {
            "total": 14,
            "reviewed_ai_annotation": 1,
            "other_sources": 13,
        },
        "temporal": {"algorithm": None, "count": 0, "status": "not_included"},
    }
    base_manifest_bytes = _fixed_json(base_manifest)
    v5_snapshot = _fixed_zip(base_manifest_bytes, samples)

    base_sha256 = hashlib.sha256(v5_snapshot).hexdigest()
    review_rows = _FIXED_REVIEW_ROWS
    review_sha256 = hashlib.sha256(_fixed_json({
        "base_sha256": base_sha256,
        "rows": review_rows,
    })).hexdigest()
    review_manifest = _fixed_json({
        "version": 8,
        "package_schema": "shadowplayer-learning-project/8",
        "base_manifest": base_manifest,
        "base_sha256": base_sha256,
        "review_rows": review_rows,
        "review_sha256": review_sha256,
    })
    v8_snapshot = _fixed_zip(review_manifest, samples)
    return ((5, v5_snapshot, None), (8, v8_snapshot, review_rows))


class SnapshotCompatibilityTests(unittest.TestCase):
    def _assert_data_only_project(self, loaded):
        self.assertIs(type(loaded), package.LearningPackage)
        self.assertEqual(loaded.consent_scope, "this_local_export_only")
        self.assertFalse(hasattr(loaded, "scope_authorized"))
        self.assertFalse(hasattr(loaded, "capture_authorized"))
        self.assertFalse(hasattr(loaded, "ai_authorized"))

    def _assert_snapshot_contents(self, loaded, version, review_rows):
        self._assert_data_only_project(loaded)
        self.assertEqual(loaded.package_version, version)
        self.assertEqual(loaded.sample_count, len(_FIXED_ROWS))
        self.assertEqual(loaded.trained_samples(), _FIXED_ROWS)
        self.assertEqual(loaded.sample_sources, _FIXED_SOURCES)
        self.assertEqual(loaded.temporal_indices, ())
        self.assertIsNone(loaded.temporal_model)
        expected_review = None if review_rows is None else review_rows
        self.assertEqual(loaded.review_provenance, expected_review)
        self.assertEqual(loaded.review_base_version, None if version == 5 else 5)
        self.assertEqual(loaded.source_category, "mixed")
        self.assertEqual(loaded.model.predict(-70.0, 5.0), -1)
        self.assertEqual(loaded.model.predict(70.0, 5.0), 1)

    def _current_export(self, loaded):
        base = package.prepare_package_preview(
            loaded.model,
            source_category=loaded.source_category,
            consent_scope=loaded.consent_scope,
            sample_sources=loaded.sample_sources,
        )
        if loaded.review_provenance is None:
            return base
        examples = examples_from_rows(loaded.trained_samples(), loaded.sample_sources)
        examples = tuple(
            replace(example, round_completed=review[0], ai_mode=review[1])
            for example, review in zip(examples, loaded.review_provenance)
        )
        return package.prepare_review_provenance_preview(base, examples)

    def test_fixed_v5_and_v8_snapshots_keep_samples_sources_and_review_fields(self):
        for version, snapshot, review_rows in _fixed_snapshots():
            with self.subTest(version=version):
                original_digest = hashlib.sha256(snapshot).hexdigest()
                with ZipFile(io.BytesIO(snapshot), "r") as archive:
                    self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
                    manifest = json.loads(archive.read("manifest.json"))
                    self.assertEqual(manifest["version"], version)
                    self.assertEqual(
                        manifest["package_schema"],
                        "shadowplayer-learning-package/5" if version == 5
                        else "shadowplayer-learning-project/8",
                    )
                loaded = package.load_learning_project_bytes(snapshot)
                self._assert_snapshot_contents(loaded, version, review_rows)
                self.assertEqual(hashlib.sha256(snapshot).hexdigest(), original_digest)

    def test_current_export_reopens_and_never_overwrites_a_fixed_snapshot(self):
        for version, snapshot, review_rows in _fixed_snapshots():
            with self.subTest(version=version), tempfile.TemporaryDirectory() as folder:
                old_path = Path(folder) / "fixed-snapshot.zip"
                new_path = Path(folder) / "current-export.zip"
                old_path.write_bytes(snapshot)
                loaded = package.load_learning_project_bytes(old_path.read_bytes())
                plan = self._current_export(loaded)
                self.assertEqual(plan.manifest["version"], version)

                package.save_package_preview(plan, new_path)
                self.assertEqual(new_path.read_bytes(), plan.data)
                reopened = package.load_learning_project_bytes(new_path.read_bytes())
                self._assert_snapshot_contents(reopened, version, review_rows)

                with self.assertRaises(FileExistsError):
                    package.save_package_preview(plan, old_path)
                self.assertEqual(old_path.read_bytes(), snapshot)

    def test_fixed_v5_and_v8_snapshots_reject_payload_corruption(self):
        for version, snapshot, _review_rows in _fixed_snapshots():
            with self.subTest(version=version):
                with ZipFile(io.BytesIO(snapshot), "r") as archive:
                    manifest = archive.read("manifest.json")
                    samples = archive.read("samples.json")
                damaged_samples = samples.replace(b"-70.0", b"-69.0", 1)
                self.assertNotEqual(damaged_samples, samples)
                damaged_snapshot = _fixed_zip(manifest, damaged_samples)
                with self.assertRaises(ValueError):
                    package.load_learning_project_bytes(damaged_snapshot)


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_SourceCode01
