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


_FIXED_VISUAL_FEATURE_SCHEMA = "shadowplayer-visual-feature/2"
_FIXED_VISUAL_EXAMPLE_SCHEMA = "shadowplayer-visual-example/2"
_FIXED_VISUAL_DATASET_SCHEMA = "shadowplayer-visual-dataset/2"
_FIXED_VISUAL_MODEL_ALGORITHM = "visual-knn-v2"
_FIXED_V6_SCHEMA = "shadowplayer-learning-bundle/6"
_FIXED_V7_SCHEMA = "shadowplayer-learning-bundle/7"
_FIXED_REVIEW_SCHEMA = "shadowplayer-learning-project/8"


def _fixed_visual_example(example_id, label_id, label, region, relative_time_ms,
                          action, input_source, luma_value):
    return {
        "schema": _FIXED_VISUAL_EXAMPLE_SCHEMA,
        "example_id": example_id,
        "feature": {
            "schema": _FIXED_VISUAL_FEATURE_SCHEMA,
            "luma_grid": [luma_value] * 384,
            "chroma_grid": [80, 90] * 24,
            "aspect_ratio_milli": 1000,
            "mean_luminance_q255": 128,
            "contrast_q255": 32,
            "pillow_version": "12.0.0",
        },
        "label_id": label_id,
        "confirmed_label": label,
        "relative_time_ms": relative_time_ms,
        "segment_id": 1,
        "action": action,
        "normalized_region": list(region),
        "input_source": input_source,
    }


def _fixed_visual_dataset(rows):
    return {
        "schema": _FIXED_VISUAL_DATASET_SCHEMA,
        "feature_schema": _FIXED_VISUAL_FEATURE_SCHEMA,
        "example_schema": _FIXED_VISUAL_EXAMPLE_SCHEMA,
        "normalized_region_anchor": list(rows[0]["normalized_region"]),
        "examples": list(rows),
    }


def _fixed_visual_bundle_snapshot(version, visual_groups):
    """Build a tiny canonical v6 or v7 ZIP without calling a package exporter."""
    datasets = tuple(_fixed_visual_dataset(rows) for rows in visual_groups)
    rows = _FIXED_ROWS
    sources = _FIXED_SOURCES
    payload_document = {
        "schema": _FIXED_V6_SCHEMA if version == 6 else _FIXED_V7_SCHEMA,
        "play_style": rows,
        "sample_sources": sources,
        "temporal": None,
        "temporal_indices": (),
        ("visual_examples" if version == 6 else "visual_projects"):
            datasets[0] if version == 6 else datasets,
    }
    payload = _fixed_json(payload_document)
    visual_count = sum(len(dataset["examples"]) for dataset in datasets)
    manifest = {
        "version": version,
        "package_schema": _FIXED_V6_SCHEMA if version == 6 else _FIXED_V7_SCHEMA,
        "dependencies": {
            "python": "3.14.0",
            "third_party": [{
                "name": "Pillow",
                "versions": ["12.0.0"],
                "unknown_version_examples": 0,
            }],
        },
        "algorithms": {
            "play_style": "signal-catch-knn-v1",
            "temporal": None,
            "visual_rebuild": _FIXED_VISUAL_MODEL_ALGORITHM,
        },
        "counts": {
            "play_style": len(rows),
            "temporal": 0,
            "visual": visual_count,
        },
        "evaluation_algorithm": "signal-catch-knn-v1",
        "evaluation": {
            "schema": "shadowplayer-chronological-evaluation/1",
            "scope": "internal",
            "status": "unavailable",
            "reason": "too_few_samples",
        },
        "temporal_evaluation": {
            "schema": "shadowplayer-chronological-evaluation/1",
            "scope": "internal",
            "status": "unavailable",
            "reason": "no_temporal_policy",
        },
        "visual_schema": {
            "dataset": _FIXED_VISUAL_DATASET_SCHEMA,
            "feature": _FIXED_VISUAL_FEATURE_SCHEMA,
            "example": _FIXED_VISUAL_EXAMPLE_SCHEMA,
        },
        "visual_model_status": "not_included",
        "visual_evaluation": {
            "schema": "shadowplayer-visual-evaluation/1",
            "scope": "internal",
            "status": "not_evaluated",
            "reason": "confirmed_examples_only",
        },
    }
    if version == 7:
        manifest["counts"]["visual_projects"] = len(datasets)
        manifest["visual_project_counts"] = [
            {"examples": len(dataset["examples"]),
             "labels": len({row["label_id"] for row in dataset["examples"]})}
            for dataset in datasets
        ]
    manifest["file_sha256"] = {"samples.json": hashlib.sha256(payload).hexdigest()}
    manifest["provenance"] = {
        "source_category": "mixed",
        "consent_scope": "this_local_export_only",
    }
    return _fixed_zip(_fixed_json(manifest), payload)


def _fixed_visual_review_snapshot(base_snapshot):
    """Wrap a fixed v6/v7 visual ZIP using the v8 review envelope contract."""
    with ZipFile(io.BytesIO(base_snapshot), "r") as archive:
        base_manifest = json.loads(archive.read("manifest.json"))
        payload = archive.read("samples.json")
    base_sha256 = hashlib.sha256(base_snapshot).hexdigest()
    binding = {"base_sha256": base_sha256, "rows": _FIXED_REVIEW_ROWS}
    review_sha256 = hashlib.sha256(_fixed_json(binding)).hexdigest()
    manifest = {
        "version": 8,
        "package_schema": _FIXED_REVIEW_SCHEMA,
        "base_manifest": base_manifest,
        "base_sha256": base_sha256,
        "review_rows": _FIXED_REVIEW_ROWS,
        "review_sha256": review_sha256,
    }
    return _fixed_zip(_fixed_json(manifest), payload)


def _fixed_visual_snapshot_cases():
    single_region = (0.1, 0.2, 0.9, 0.8)
    v6_rows = (
        _fixed_visual_example(1, 1, "Icon", single_region, 0, -0.35, "mouse", 112),
        _fixed_visual_example(2, 1, "Icon", single_region, 40, 0.0, "mouse", 118),
        _fixed_visual_example(3, 2, "Panel", single_region, 80, 0.0, "keyboard", 130),
        _fixed_visual_example(4, 3, "Overlay", single_region, 120, None, "no_action", 142),
    )
    v7_groups = (
        (
            _fixed_visual_example(1, 1, "Icon", (0.1, 0.1, 0.4, 0.5),
                                  0, -0.35, "mouse", 112),
            _fixed_visual_example(2, 1, "Icon", (0.1, 0.1, 0.4, 0.5),
                                  40, 0.0, "mouse", 118),
        ),
        (
            _fixed_visual_example(1, 1, "Panel", (0.55, 0.2, 0.95, 0.8),
                                  0, 0.75, "keyboard", 130),
            _fixed_visual_example(2, 2, "Overlay", (0.55, 0.2, 0.95, 0.8),
                                  40, None, "no_action", 142),
        ),
    )
    v6 = _fixed_visual_bundle_snapshot(6, (v6_rows,))
    v7 = _fixed_visual_bundle_snapshot(7, v7_groups)
    return (
        (6, v6, (v6_rows,), None),
        (7, v7, v7_groups, None),
        (8, _fixed_visual_review_snapshot(v6), (v6_rows,), 6),
        (8, _fixed_visual_review_snapshot(v7), v7_groups, 7),
    )

class FixedVisualSnapshotCompatibilityTests(unittest.TestCase):
    def _visual_groups(self, loaded):
        if hasattr(loaded, "visual_projects"):
            return tuple(tuple(project) for project in loaded.visual_projects)
        return (tuple(loaded.visual_examples),)

    def _assert_visual_groups(self, actual_groups, expected_groups):
        self.assertEqual(len(actual_groups), len(expected_groups))
        for actual_rows, expected_rows in zip(actual_groups, expected_groups):
            self.assertEqual(len(actual_rows), len(expected_rows))
            for actual, expected in zip(actual_rows, expected_rows):
                self.assertEqual(actual.example_id, expected["example_id"])
                self.assertEqual(actual.label_id, expected["label_id"])
                self.assertEqual(actual.confirmed_label, expected["confirmed_label"])
                self.assertEqual(actual.relative_time_ms, expected["relative_time_ms"])
                self.assertEqual(actual.segment_id, expected["segment_id"])
                self.assertEqual(actual.normalized_region,
                                 tuple(expected["normalized_region"]))
                self.assertEqual(actual.input_source, expected["input_source"])
                expected_action = expected["action"]
                if expected_action is None:
                    self.assertIsNone(actual.action)
                else:
                    self.assertIs(type(actual.action), float)
                    self.assertEqual(actual.action, expected_action)
                self.assertEqual(actual.feature.to_dict(), expected["feature"])

    def _reexport_loaded_visual_bundle(self, loaded):
        policy = loaded.play_style
        provenance = loaded.provenance
        options = {
            "play_style": policy,
            "source_category": provenance.source_category,
            "consent_scope": provenance.consent_scope,
            "sample_sources": loaded.sample_sources,
            "temporal_policy": loaded.temporal_policy,
            "temporal_indices": loaded.temporal_indices,
        }
        if hasattr(loaded, "visual_projects"):
            preview = package.prepare_multi_visual_bundle_preview(
                **options, visual_projects=loaded.visual_projects,
            )
        else:
            preview = package.prepare_learning_bundle_preview(
                **options, visual_examples=loaded.visual_examples,
            )
        if loaded.review_provenance is None:
            return preview
        temporal_segments = (
            tuple(loaded.temporal_policy.to_dict()["segments"])
            if loaded.temporal_policy is not None else ()
        )
        reviewed = examples_from_rows(
            policy.trained_samples(), loaded.sample_sources,
            loaded.temporal_indices, temporal_segments,
        )
        reviewed = tuple(
            replace(example, round_completed=fields[0], ai_mode=fields[1])
            for example, fields in zip(reviewed, loaded.review_provenance)
        )
        return package.prepare_review_provenance_preview(preview, reviewed)

    def test_fixed_visual_v6_v7_and_v8_snapshots_reexport_without_loss(self):
        for version, snapshot, expected_groups, review_base in _fixed_visual_snapshot_cases():
            with self.subTest(version=version, review_base=review_base), \
                    tempfile.TemporaryDirectory() as folder:
                original_path = Path(folder) / "fixed-source.zip"
                exported_path = Path(folder) / "reexported.zip"
                original_path.write_bytes(snapshot)
                original_digest = hashlib.sha256(snapshot).hexdigest()
                loaded = package.load_learning_project(original_path)
                self.assertEqual(loaded.provenance.package_version, version)
                self.assertEqual(loaded.review_base_version, review_base)
                self.assertEqual(
                    loaded.review_provenance,
                    _FIXED_REVIEW_ROWS if review_base is not None else None,
                )
                self.assertEqual(loaded.play_style.recorded_samples(), _FIXED_ROWS)
                self.assertEqual(loaded.play_style.trained_samples(), _FIXED_ROWS)
                self.assertEqual(loaded.sample_sources, _FIXED_SOURCES)
                self._assert_visual_groups(
                    self._visual_groups(loaded), expected_groups,
                )
                probes = ((-70.0, 5.0), (70.0, 5.0), (0.0, 30.0))
                predictions = tuple(loaded.play_style.predict(*probe) for probe in probes)

                preview = self._reexport_loaded_visual_bundle(loaded)
                self.assertEqual(preview.manifest["version"], version)
                if version == 8:
                    self.assertEqual(preview.manifest["base_manifest"]["version"], review_base)
                package.save_package_preview(preview, exported_path)
                self.assertEqual(exported_path.read_bytes(), preview.data)
                reopened = package.load_learning_project(exported_path)
                self.assertEqual(reopened.provenance.package_version, version)
                self.assertEqual(reopened.review_base_version, review_base)
                self.assertEqual(
                    reopened.review_provenance,
                    _FIXED_REVIEW_ROWS if review_base is not None else None,
                )
                self.assertEqual(reopened.play_style.recorded_samples(), _FIXED_ROWS)
                self.assertEqual(reopened.play_style.trained_samples(), _FIXED_ROWS)
                self.assertEqual(reopened.sample_sources, _FIXED_SOURCES)
                self._assert_visual_groups(
                    self._visual_groups(reopened), expected_groups,
                )
                self.assertEqual(
                    tuple(reopened.play_style.predict(*probe) for probe in probes),
                    predictions,
                )
                with self.assertRaises(FileExistsError):
                    package.save_package_preview(preview, original_path)
                self.assertEqual(original_path.read_bytes(), snapshot)
                self.assertEqual(hashlib.sha256(original_path.read_bytes()).hexdigest(),
                                 original_digest)

    def test_fixed_visual_v6_v7_and_v8_snapshots_reject_changed_payloads(self):
        for version, snapshot, _expected_groups, review_base in _fixed_visual_snapshot_cases():
            with self.subTest(version=version, review_base=review_base):
                with ZipFile(io.BytesIO(snapshot), "r") as archive:
                    manifest = archive.read("manifest.json")
                    payload = archive.read("samples.json")
                changed_payload = payload.replace(b'"action":0.0', b'"action":0.25', 1)
                self.assertNotEqual(changed_payload, payload)
                with self.assertRaises(ValueError):
                    package.load_learning_project_bytes(_fixed_zip(manifest, changed_payload))

if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode02
