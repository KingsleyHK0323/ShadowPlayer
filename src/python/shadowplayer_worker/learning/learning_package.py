"""Portable Signal Catch demonstrations. OpenAI-Codex_beta_package."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import struct
import zlib
from dataclasses import dataclass, replace
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

from shadowplayer_worker.devices.human_input import (
    TEACH_QUALITY_CAPACITY, TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL,
    TEACH_QUALITY_SCHEMA,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.temporal_imitation import ALGORITHM as TEMPORAL_ALGORITHM, TemporalImitation
from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive


LIMIT = 256 * 1024
FILES = ("manifest.json", "samples.json")
PACKAGE_V4 = 4
PACKAGE_V5 = 5
PACKAGE_V6 = 6
PACKAGE_V7 = 7
PACKAGE_V8 = 8
REVIEW_PROJECT_SCHEMA = "shadowplayer-learning-project/8"
PACKAGE_SCHEMA_V4 = "shadowplayer-learning-package/4"
PACKAGE_SCHEMA_V5 = "shadowplayer-learning-package/5"
LEARNING_BUNDLE_SCHEMA_V6 = "shadowplayer-learning-bundle/6"
LEARNING_BUNDLE_SCHEMA_V7 = "shadowplayer-learning-bundle/7"
LEARNING_BUNDLE_SCHEMA_V5 = "shadowplayer-learning-bundle/5"
EVALUATION_SCHEMA = "shadowplayer-chronological-evaluation/1"
EVALUATION_METHOD = "chronological-holdout-80-20"
EVALUATION_SCALE = 10000
VISUAL_DATASET_LIMIT = 1280 * 1024
LEARNING_BUNDLE_LIMIT = 2 * 1024 * 1024
SOURCE_CATEGORIES = frozenset({
    "manual_keyboard", "manual_pointer", "manual_game_controller",
    "built_in_practice", "reviewed_ai_annotation", "mixed", "unknown",
})
CONSENT_SCOPES = frozenset({"unknown", "this_local_export_only"})
QUALITY_COUNT_FIELDS = (
    "observations", "direction_labels", "merged_short_press_intervals",
    "merged_short_press_extra_taps", "ambiguous_skipped_intervals",
)
QUALITY_FIELDS = {"schema", *QUALITY_COUNT_FIELDS}
_ARCHIVE_DECODE_ERRORS = (
    BadZipFile, EOFError, NotImplementedError, UnicodeError, OverflowError,
    RecursionError, struct.error, zlib.error, RuntimeError,
)


@dataclass(frozen=True, slots=True)
class PackageEntryPreview:
    """A complete text preview and integrity summary for one ZIP entry."""

    name: str
    size_bytes: int
    sha256: str
    content_preview: str


@dataclass(frozen=True, slots=True)
class PackagePreview:
    """An immutable snapshot of the exact ZIP bytes offered for export."""

    data: bytes
    size_bytes: int
    sha256: str
    entries: tuple[PackageEntryPreview, ...]
    _manifest_json: str

    @property
    def manifest(self):
        """Return a fresh manifest object so callers cannot mutate the plan."""
        return json.loads(self._manifest_json)


@dataclass(frozen=True, slots=True)
class LearningPackage:
    """A validated v5 package carrying compatible KNN and opt-in temporal models."""

    model: PlayStyle
    temporal_model: object
    sample_sources: tuple[str, ...]
    temporal_indices: tuple[int, ...]
    source_category: str
    consent_scope: str
    package_version: int = PACKAGE_V5
    review_provenance: tuple | None = None
    review_base_version: int | None = None

    @property
    def ready(self):
        return self.model.ready or self.temporal_model is not None

    @property
    def sample_count(self):
        return self.model.sample_count

    @property
    def teach_quality(self):
        return self.model.teach_quality

    def trained_samples(self):
        return self.model.trained_samples()

    def recorded_samples(self):
        return self.model.recorded_samples()


@dataclass(frozen=True, slots=True)
class DependencyProvenance:
    name: str
    versions: tuple[str, ...]
    unknown_versions: int


@dataclass(frozen=True, slots=True)
class BundleProvenance:
    source_category: str
    consent_scope: str
    python_version: str
    algorithms: tuple[str, ...]
    third_party_dependencies: tuple[DependencyProvenance, ...]
    package_version: int = PACKAGE_V6


@dataclass(frozen=True, slots=True)
class LearningBundle:
    """Validated, data-only v6 bundle; visual examples are not fitted on load."""

    play_style: PlayStyle | None
    temporal_policy: object | None
    sample_sources: tuple[str, ...]
    temporal_indices: tuple[int, ...]
    visual_examples: tuple[object, ...]
    provenance: BundleProvenance
    review_provenance: tuple | None = None
    review_base_version: int | None = None

    @property
    def ready(self):
        return bool((self.play_style and self.play_style.ready)
                    or self.temporal_policy is not None)

    @property
    def teach_quality(self):
        return self.play_style.teach_quality if self.play_style is not None else None

    @property
    def sample_count(self):
        return self.play_style.sample_count if self.play_style is not None else 0


@dataclass(frozen=True, slots=True)
class MultiVisualBundle:
    """Validated, data-only v7 bundle with independent visual projects."""

    play_style: PlayStyle | None
    temporal_policy: object | None
    sample_sources: tuple[str, ...]
    temporal_indices: tuple[int, ...]
    visual_projects: tuple[tuple[object, ...], ...]
    provenance: BundleProvenance
    review_provenance: tuple | None = None
    review_base_version: int | None = None

    @property
    def ready(self):
        return bool((self.play_style and self.play_style.ready)
                    or self.temporal_policy is not None)

    @property
    def teach_quality(self):
        return self.play_style.teach_quality if self.play_style is not None else None

    @property
    def sample_count(self):
        return self.play_style.sample_count if self.play_style is not None else 0


@dataclass(frozen=True, slots=True)
class LearningProjectReviewEntry:
    """Integrity metadata for one validated, fixed ZIP member."""

    name: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True, slots=True)
class LearningProjectReview:
    """Reviewed archive metadata paired with the usual loaded learning project."""

    project: PlayStyle | LearningPackage | LearningBundle | MultiVisualBundle
    version: int
    size_bytes: int
    sha256: str
    entries: tuple[LearningProjectReviewEntry, ...]


def _python_version(value=None):
    if value is None:
        value = ".".join(str(part) for part in sys.version_info[:3])
    if (type(value) is not str
            or not re.fullmatch(r"3\.(?:[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", value)
            or int(value.split(".")[1]) < 10):
        raise ValueError("Unsupported Python dependency version")
    return value


def aggregate_source_categories(categories):
    """Summarize per-row provenance without upgrading unknown history."""
    values = tuple(categories)
    if any(type(value) is not str or value not in SOURCE_CATEGORIES for value in values):
        raise ValueError("Invalid sample source category")
    if not values or any(value == "unknown" for value in values):
        return "unknown"
    return values[0] if len(set(values)) == 1 else "mixed"


def _encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode("ascii")


def _quality(value):
    if not isinstance(value, dict) or set(value) != QUALITY_FIELDS:
        raise ValueError("Invalid Teach quality summary")
    if value["schema"] != TEACH_QUALITY_SCHEMA:
        raise ValueError("Unsupported Teach quality summary")
    result = {"schema": TEACH_QUALITY_SCHEMA}
    for field in QUALITY_COUNT_FIELDS:
        count = value[field]
        if type(count) is not int or count < 0:
            raise ValueError("Invalid Teach quality count")
        result[field] = count
    observations = result["observations"]
    labels = result["direction_labels"]
    merged = result["merged_short_press_intervals"]
    extras = result["merged_short_press_extra_taps"]
    ambiguous = result["ambiguous_skipped_intervals"]
    # OpenAI-Codex: each merged interval contributes its own bounded extra-tap budget.
    if (observations > TEACH_QUALITY_CAPACITY or labels > observations
            or merged > labels or extras < merged
            or extras > merged * TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL
            or ambiguous > observations - labels):
        raise ValueError("Inconsistent Teach quality counts")
    return result


def _manifest(payload, count, quality=None, version=None):
    if version is None:
        version = 1 if quality is None else 2
    document = {
        "version": version,
        "algorithm": ("signal-catch-knn-v2-continuous" if version == 3
                      else "signal-catch-knn-v1"),
        "columns": ["elapsed_seconds", "dx", "dy", "action"],
        "count": count, "sha256": hashlib.sha256(payload).hexdigest(),
    }
    if quality is not None and version in (2, 3):
        document["teach_quality"] = _quality(quality)
    return _encode(document)


def _unavailable_evaluation(reason):
    return {
        "schema": EVALUATION_SCHEMA,
        "scope": "internal",
        "status": "unavailable",
        "reason": reason,
    }


def _chronological_evaluation(rows):
    """Recompute a bounded chronological holdout using only these samples."""
    count = len(rows)
    if count < 15:
        return _unavailable_evaluation("too_few_samples")

    desired = int(count * 0.8)
    cuts = [index for index in range(12, count - 2)
            if rows[index - 1][0] < rows[index][0]]
    if not cuts:
        return _unavailable_evaluation("no_separable_time_boundary")
    cut = min(cuts, key=lambda index: (abs(index - desired), index))
    training_rows = rows[:cut]
    if len({row[3] for row in training_rows}) < 2:
        return _unavailable_evaluation("insufficient_training_diversity")

    policy = _restore(training_rows)
    test_rows = rows[cut:]
    unknown = 0
    errors = []
    for _seconds, dx, dy, expected in test_rows:
        predicted = policy.predict(dx, dy)
        if predicted is None:
            unknown += 1
        else:
            errors.append(abs(float(predicted) - float(expected)))

    result = {
        "schema": EVALUATION_SCHEMA,
        "scope": "internal",
        "status": "available",
        "method": EVALUATION_METHOD,
        "train_count": len(training_rows),
        "test_count": len(test_rows),
        "unknown_count": unknown,
        "predicted_count": len(errors),
        "mae_scale": EVALUATION_SCALE,
    }
    if errors:
        # Decimal half-up keeps the serialized metric stable at four decimals.
        from decimal import Decimal, ROUND_HALF_UP
        mean_error = Decimal(str(sum(errors))) / Decimal(len(errors))
        result["mae_x10000"] = int(
            (mean_error * EVALUATION_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
    return result


def _manifest_v4(payload, rows, source_category, consent_scope, evaluation,
                 quality=None, python_version=None):
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    python_version = _python_version(python_version)

    has_continuous_control = any(type(row[3]) is float for row in rows)
    document = {
        "version": PACKAGE_V4,
        "package_schema": PACKAGE_SCHEMA_V4,
        "algorithm": ("signal-catch-knn-v2-continuous" if has_continuous_control
                      else "signal-catch-knn-v1"),
        "dependencies": {"python": python_version, "third_party": []},
        "columns": ["elapsed_seconds", "dx", "dy", "action"],
        "count": len(rows),
        "file_sha256": {"samples.json": hashlib.sha256(payload).hexdigest()},
        "provenance": {
            "source_category": source_category,
            "consent_scope": consent_scope,
        },
        "evaluation": evaluation,
    }
    if quality is not None:
        document["teach_quality"] = _quality(quality)
    return _encode(document)


# OpenAI-Codex: v5 identifies only algorithms actually present in the package.
def _manifest_v5(payload, rows, source_category, consent_scope, evaluation,
                 temporal_count, sample_sources, quality=None, python_version=None):
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    if type(sample_sources) not in (list, tuple) or len(sample_sources) != len(rows):
        raise ValueError("Sample provenance must match the exported rows")
    if type(temporal_count) is not int or temporal_count < 0:
        raise ValueError("Temporal sample count is invalid")
    python_version = _python_version(python_version)
    knn_algorithm = (
        "signal-catch-knn-v2-continuous"
        if any(type(row[3]) is float for row in rows) else "signal-catch-knn-v1"
    )
    document = {
        "version": PACKAGE_V5,
        "package_schema": PACKAGE_SCHEMA_V5,
        "algorithm": knn_algorithm + ("+" + TEMPORAL_ALGORITHM if temporal_count else ""),
        "dependencies": {"python": python_version, "third_party": []},
        "columns": ["elapsed_seconds", "dx", "dy", "action"],
        "count": len(rows),
        "file_sha256": {"samples.json": hashlib.sha256(payload).hexdigest()},
        "provenance": {
            "source_category": source_category,
            "consent_scope": consent_scope,
        },
        "evaluation": evaluation,
        "evaluation_algorithm": knn_algorithm,
        "temporal_evaluation": _unavailable_evaluation("not_separately_evaluated"),
        "sample_counts": {
            "total": len(rows),
            "reviewed_ai_annotation": sum(
                value == "reviewed_ai_annotation" for value in sample_sources
            ),
            "other_sources": sum(
                value != "reviewed_ai_annotation" for value in sample_sources
            ),
        },
        "temporal": {
            "algorithm": TEMPORAL_ALGORITHM if temporal_count else None,
            "count": temporal_count,
            "status": "included" if temporal_count else "not_included",
        },
    }
    if quality is not None:
        document["teach_quality"] = _quality(quality)
    return _encode(document)


def _manifest_v6(payload, rows, source_category, consent_scope, temporal_count,
                 visual_dataset, visual_examples, quality=None, python_version=None):
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    if type(temporal_count) is not int or not 0 <= temporal_count <= 2048:
        raise ValueError("Temporal sample count is invalid")
    if type(visual_examples) not in (tuple, list) or len(visual_examples) > 512:
        raise ValueError("Visual sample count is invalid")
    visual_count = len(visual_examples)
    python_version = _python_version(python_version)
    knn_algorithm = (
        "signal-catch-knn-v2-continuous"
        if any(type(row[3]) is float for row in rows)
        else "signal-catch-knn-v1" if rows else None
    )
    if visual_count:
        from shadowplayer_worker.teaching import visual_teaching
        visual_algorithm = visual_teaching.MODEL_ALGORITHM
        feature_schema = visual_dataset.get("feature_schema")
        example_schema = visual_dataset.get("example_schema")
        visual_schema = {
            "dataset": visual_dataset.get("schema"),
            "feature": feature_schema,
            "example": example_schema,
        }
        pillow_versions = set()
        unknown_pillow_versions = 0
        for example in visual_examples:
            version = getattr(example.feature, "pillow_version", None)
            if version is None:
                unknown_pillow_versions += 1
            else:
                pillow_versions.add(version)
        third_party = [{
            "name": "Pillow",
            "versions": sorted(pillow_versions),
            "unknown_version_examples": unknown_pillow_versions,
        }]
    else:
        visual_algorithm = None
        visual_schema = None
        third_party = []
    algorithms = {
        "play_style": knn_algorithm,
        "temporal": TEMPORAL_ALGORITHM if temporal_count else None,
        "visual_rebuild": visual_algorithm,
    }
    document = {
        "version": PACKAGE_V6,
        "package_schema": LEARNING_BUNDLE_SCHEMA_V6,
        "dependencies": {"python": python_version, "third_party": third_party},
        "algorithms": algorithms,
        "counts": {
            "play_style": len(rows),
            "temporal": temporal_count,
            "visual": visual_count,
        },
        "evaluation_algorithm": knn_algorithm,
        "evaluation": (_chronological_evaluation(rows) if rows else
                       _unavailable_evaluation("no_play_style_samples")),
        "temporal_evaluation": (_unavailable_evaluation("not_separately_evaluated")
                                if temporal_count else
                                _unavailable_evaluation("no_temporal_policy")),
        "visual_schema": visual_schema,
        "visual_model_status": "not_included" if visual_count else "not_applicable",
        "visual_evaluation": ({
            "schema": "shadowplayer-visual-evaluation/1",
            "scope": "internal",
            "status": "not_evaluated",
            "reason": "confirmed_examples_only",
        } if visual_count else {
            "schema": "shadowplayer-visual-evaluation/1",
            "scope": "internal",
            "status": "not_included",
        }),
        "file_sha256": {"samples.json": hashlib.sha256(payload).hexdigest()},
        "provenance": {
            "source_category": source_category,
            "consent_scope": consent_scope,
        },
    }
    if quality is not None:
        document["teach_quality"] = _quality(quality)
    return _encode(document)


def _validate_visual_projects(visual_projects):
    """Validate independent visual datasets without merging their label spaces."""
    if type(visual_projects) not in (tuple, list) or len(visual_projects) < 2:
        raise ValueError("At least two visual projects are required")
    declared_total = 0
    for dataset in visual_projects:
        if type(dataset) is not dict:
            raise ValueError("Each visual project must be a dataset object")
        examples = dataset.get("examples")
        if type(examples) is not list or not examples:
            raise ValueError("Visual projects cannot be empty")
        declared_total += len(examples)
        if declared_total > 512 or len(examples) > 512:
            raise ValueError("Visual projects exceed the 512 example limit")
    visual_examples_to_dict, visual_examples_from_dict = _visual_dataset_functions()
    projects = []
    datasets = []
    total_examples = 0
    for dataset in visual_projects:
        dataset_bytes = _encode(dataset)
        if len(dataset_bytes) > VISUAL_DATASET_LIMIT:
            raise ValueError("Visual project dataset is too large")
        examples = tuple(visual_examples_from_dict(dataset))
        if not examples:
            raise ValueError("Visual projects cannot be empty")
        canonical_dataset = visual_examples_to_dict(examples)
        if _encode(canonical_dataset) != dataset_bytes:
            raise ValueError("Visual project dataset is not canonical")
        total_examples += len(examples)
        if total_examples > 512:
            raise ValueError("Visual projects exceed the 512 example limit")
        projects.append(examples)
        datasets.append(canonical_dataset)
    return tuple(projects), tuple(datasets)


def _normalize_visual_projects_for_export(visual_projects):
    """Accept either uniform v6 datasets or uniform in-memory example groups."""
    if type(visual_projects) not in (tuple, list) or len(visual_projects) < 2:
        raise ValueError("At least two visual projects are required")
    kinds = tuple("dataset" if type(project) is dict else
                  "examples" if type(project) in (tuple, list) else "invalid"
                  for project in visual_projects)
    if len(set(kinds)) != 1 or kinds[0] == "invalid":
        raise ValueError("Visual projects must use one consistent input form")
    if kinds[0] == "dataset":
        return _validate_visual_projects(visual_projects)

    from shadowplayer_worker.teaching import visual_teaching
    total_examples = 0
    for project in visual_projects:
        if not project:
            raise ValueError("Visual projects cannot be empty")
        total_examples += len(project)
        if total_examples > 512 or len(project) > 512:
            raise ValueError("Visual projects exceed the 512 example limit")
        if any(type(example) is not visual_teaching.VisualExample for example in project):
            raise ValueError("Visual project rows must be VisualExample values")
    datasets = tuple(
        visual_teaching.visual_examples_to_dict(tuple(project))
        for project in visual_projects
    )
    return _validate_visual_projects(datasets)


def _manifest_v7(payload, rows, source_category, consent_scope, temporal_count,
                 visual_projects, quality=None, python_version=None):
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    if type(temporal_count) is not int or not 0 <= temporal_count <= 2048:
        raise ValueError("Temporal sample count is invalid")
    if type(visual_projects) is not tuple or len(visual_projects) < 2:
        raise ValueError("At least two visual projects are required")
    visual_examples = tuple(example for project in visual_projects for example in project)
    if not visual_examples or len(visual_examples) > 512 or any(not project for project in visual_projects):
        raise ValueError("Visual project sample count is invalid")
    python_version = _python_version(python_version)
    knn_algorithm = (
        "signal-catch-knn-v2-continuous"
        if any(type(row[3]) is float for row in rows)
        else "signal-catch-knn-v1" if rows else None
    )
    from shadowplayer_worker.teaching import visual_teaching
    pillow_versions = set()
    unknown_pillow_versions = 0
    for example in visual_examples:
        version = getattr(example.feature, "pillow_version", None)
        if version is None:
            unknown_pillow_versions += 1
        else:
            pillow_versions.add(version)
    visual_schema = {
        "dataset": visual_teaching.DATASET_SCHEMA,
        "feature": visual_teaching.FEATURE_SCHEMA,
        "example": visual_teaching.EXAMPLE_SCHEMA,
    }
    project_counts = [
        {"examples": len(project), "labels": len({row.label_id for row in project})}
        for project in visual_projects
    ]
    document = {
        "version": PACKAGE_V7,
        "package_schema": LEARNING_BUNDLE_SCHEMA_V7,
        "dependencies": {
            "python": python_version,
            "third_party": [{
                "name": "Pillow",
                "versions": sorted(pillow_versions),
                "unknown_version_examples": unknown_pillow_versions,
            }],
        },
        "algorithms": {
            "play_style": knn_algorithm,
            "temporal": TEMPORAL_ALGORITHM if temporal_count else None,
            "visual_rebuild": visual_teaching.MODEL_ALGORITHM,
        },
        "counts": {
            "play_style": len(rows),
            "temporal": temporal_count,
            "visual": len(visual_examples),
            "visual_projects": len(visual_projects),
        },
        "evaluation_algorithm": knn_algorithm,
        "evaluation": (_chronological_evaluation(rows) if rows else
                       _unavailable_evaluation("no_play_style_samples")),
        "temporal_evaluation": (_unavailable_evaluation("not_separately_evaluated")
                                if temporal_count else
                                _unavailable_evaluation("no_temporal_policy")),
        "visual_schema": visual_schema,
        "visual_model_status": "not_included",
        "visual_evaluation": {
            "schema": "shadowplayer-visual-evaluation/1",
            "scope": "internal",
            "status": "not_evaluated",
            "reason": "confirmed_examples_only",
        },
        "visual_project_counts": project_counts,
        "file_sha256": {"samples.json": hashlib.sha256(payload).hexdigest()},
        "provenance": {
            "source_category": source_category,
            "consent_scope": consent_scope,
        },
    }
    if quality is not None:
        document["teach_quality"] = _quality(quality)
    return _encode(document)


def _archive_bytes(manifest, samples, *, limit=LIMIT):
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for name, content in zip(FILES, (manifest, samples)):
            info = ZipInfo(name)
            # ZipInfo defaults create_system from os.name; keep v4 bytes portable.
            info.create_system = 0
            archive.writestr(info, content)
    data = stream.getvalue()
    if len(data) > limit:
        raise ValueError("Package too large")
    return data


def prepare_package_preview(policy: PlayStyle, *, source_category: str,
                            consent_scope: str, temporal_policy=None,
                            sample_sources=None, temporal_indices=None) -> PackagePreview:
    """Build one immutable v4 or explicitly opted-in v5 package preview."""
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    rows = list(policy.trained_samples())
    _restore(rows)
    if temporal_policy is not None or sample_sources is not None:
        checkpoint = temporal_policy.to_dict() if temporal_policy is not None else None
        if temporal_policy is not None and type(checkpoint) is not dict:
            raise ValueError("Temporal checkpoint is invalid")
        if sample_sources is None:
            raise ValueError("Version 5 exports require per-sample provenance")
        if type(sample_sources) not in (list, tuple) or len(sample_sources) != len(rows):
            raise ValueError("Sample provenance must match the exported rows")
        sources = tuple(sample_sources)
        if any(type(value) is not str or value not in SOURCE_CATEGORIES for value in sources):
            raise ValueError("Invalid sample source category")
        if aggregate_source_categories(sources) != source_category:
            raise ValueError("The package source category does not match its sample provenance")
        if temporal_indices is None:
            temporal_indices = ()
        if type(temporal_indices) not in (list, tuple):
            raise ValueError("Temporal sample mapping is invalid")
        indices = tuple(temporal_indices)
        temporal_rows = checkpoint.get("samples") if checkpoint is not None else []
        if (not isinstance(temporal_rows, list)
                or len(indices) != len(temporal_rows)
                or (checkpoint is None and indices)
                or any(type(index) is not int or not 0 <= index < len(rows) for index in indices)
                or tuple(sorted(set(indices))) != indices):
            raise ValueError("Temporal sample mapping is invalid")
        if temporal_rows:
            first_row = rows[indices[0]]
            for temporal_row, index in zip(temporal_rows, indices):
                source_row = rows[index]
                if (sources[index] in ("unknown", "reviewed_ai_annotation")
                        or type(source_row[3]) is not int
                        or len(temporal_row) != 4
                        or temporal_row[0] != source_row[0] - first_row[0]
                        or tuple(temporal_row[1:]) != tuple(source_row[1:])):
                    raise ValueError("Temporal demonstrations do not match the reviewed source rows")
            temporal_policy = TemporalImitation.from_dict(checkpoint)
        payload_document = {
            "schema": LEARNING_BUNDLE_SCHEMA_V5,
            "rows": rows,
            "sample_sources": list(sources),
            "temporal": checkpoint,
            "temporal_indices": list(indices),
        }
        samples = _encode(payload_document)
        evaluation = _chronological_evaluation(rows)
        quality = getattr(policy, "teach_quality", None)
        quality = _quality(quality) if quality is not None else None
        manifest = _manifest_v5(
            samples, rows, source_category, consent_scope, evaluation,
            len(temporal_rows), sources, quality,
        )
        return _preview_from_package_bytes(_archive_bytes(manifest, samples), validate=False)

    quality = getattr(policy, "teach_quality", None)
    quality = _quality(quality) if quality is not None else None
    samples = _encode(rows)
    evaluation = _chronological_evaluation(rows)
    manifest = _manifest_v4(
        samples, rows, source_category, consent_scope, evaluation, quality
    )
    return _preview_from_v4_bytes(_archive_bytes(manifest, samples), validate=False)


def _visual_dataset_functions():
    from shadowplayer_worker.teaching.visual_teaching import visual_examples_from_dict, visual_examples_to_dict
    return visual_examples_to_dict, visual_examples_from_dict


def _visual_dataset_from_examples(examples):
    if type(examples) not in (list, tuple):
        raise ValueError("Visual examples must be a list or tuple")
    if not examples:
        return None
    visual_examples_to_dict, _ = _visual_dataset_functions()
    dataset = visual_examples_to_dict(tuple(examples))
    if (type(dataset) is not dict
            or type(dataset.get("examples")) is not list
            or not 1 <= len(dataset["examples"]) <= 512):
        raise ValueError("Invalid visual example dataset")
    encoded = _encode(dataset)
    if len(encoded) > VISUAL_DATASET_LIMIT:
        raise ValueError("Visual example dataset is too large")
    return dataset


def _validate_temporal_rows(rows, sources, checkpoint, indices):
    if checkpoint is None:
        if indices:
            raise ValueError("Temporal indices require a temporal policy")
        return None, ()
    if not rows or type(checkpoint) is not dict:
        raise ValueError("Temporal policies require PlayStyle source rows")
    temporal_rows = checkpoint.get("samples")
    if (type(indices) not in (list, tuple)
            or not isinstance(temporal_rows, list)
            or len(indices) != len(temporal_rows)
            or any(type(index) is not int or not 0 <= index < len(rows) for index in indices)
            or tuple(sorted(set(indices))) != tuple(indices)):
        raise ValueError("Invalid temporal sample mapping")
    temporal_model = TemporalImitation.from_dict(checkpoint)
    first_row = rows[indices[0]] if indices else None
    if not indices:
        raise ValueError("A temporal policy requires mapped source rows")
    for temporal_row, index in zip(temporal_rows, indices):
        source_row = rows[index]
        if (sources[index] in ("unknown", "reviewed_ai_annotation")
                or type(source_row[3]) is not int
                or len(temporal_row) != 4
                or temporal_row[0] != source_row[0] - first_row[0]
                or tuple(temporal_row[1:]) != tuple(source_row[1:])):
            raise ValueError("Temporal demonstrations do not match the source rows")
    return temporal_model, tuple(temporal_rows)


def prepare_learning_bundle_preview(play_style, *, source_category: str,
                                    consent_scope: str, sample_sources,
                                    temporal_policy=None, temporal_indices=(),
                                    visual_examples=()) -> PackagePreview:
    """Prepare a data-only v6 bundle without fitting or activating any model."""
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    if type(sample_sources) not in (list, tuple):
        raise ValueError("Sample provenance must be a list or tuple")
    if play_style is None:
        rows = []
        quality = None
    else:
        if not isinstance(play_style, PlayStyle) or not play_style.ready:
            raise ValueError("A supplied PlayStyle must be trained")
        rows = list(play_style.trained_samples())
        _restore(rows)
        quality = getattr(play_style, "teach_quality", None)
        quality = _quality(quality) if quality is not None else None

    sources = tuple(sample_sources)
    if (len(sources) != len(rows)
            or any(type(value) is not str or value not in SOURCE_CATEGORIES for value in sources)):
        raise ValueError("Sample provenance must match the PlayStyle rows")
    expected_source = aggregate_source_categories(sources) if rows else "unknown"
    if source_category != expected_source:
        raise ValueError("source_category describes PlayStyle rows only")

    if temporal_policy is None:
        checkpoint = None
    else:
        if not hasattr(temporal_policy, "to_dict"):
            raise ValueError("Temporal policy is invalid")
        checkpoint = temporal_policy.to_dict()
    if type(temporal_indices) not in (list, tuple):
        raise ValueError("Temporal indices must be a list or tuple")
    indices = tuple(temporal_indices)
    temporal_model, temporal_rows = _validate_temporal_rows(
        rows, sources, checkpoint, indices
    )
    del temporal_model

    if (type(visual_examples) not in (list, tuple)
            or len(visual_examples) > 512):
        raise ValueError("Visual examples must be a bounded list or tuple")
    visual_rows = tuple(visual_examples)
    visual_dataset = _visual_dataset_from_examples(visual_rows)
    visual_count = len(visual_rows)
    if not rows and not visual_count:
        raise ValueError("A learning bundle must contain PlayStyle rows or visual examples")

    payload_document = {
        "schema": LEARNING_BUNDLE_SCHEMA_V6,
        "play_style": rows if rows else None,
        "sample_sources": list(sources),
        "temporal": checkpoint,
        "temporal_indices": list(indices),
        "visual_examples": visual_dataset,
    }
    payload = _encode(payload_document)
    manifest = _manifest_v6(
        payload, rows, source_category, consent_scope, len(temporal_rows),
        visual_dataset, visual_rows, quality,
    )
    return _preview_from_learning_bundle_bytes(
        _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT),
        validate=False,
    )


def prepare_multi_visual_bundle_preview(play_style, *, source_category: str,
                                        consent_scope: str, sample_sources,
                                        temporal_policy=None, temporal_indices=(),
                                        visual_projects) -> PackagePreview:
    """Prepare a v7 bundle whose independently validated visual datasets stay separate."""
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid source category")
    if type(consent_scope) is not str or consent_scope not in CONSENT_SCOPES:
        raise ValueError("Invalid consent scope")
    if type(sample_sources) not in (list, tuple):
        raise ValueError("Sample provenance must be a list or tuple")
    if play_style is None:
        rows = []
        quality = None
    else:
        if not isinstance(play_style, PlayStyle) or not play_style.ready:
            raise ValueError("A supplied PlayStyle must be trained")
        rows = list(play_style.trained_samples())
        _restore(rows)
        quality = getattr(play_style, "teach_quality", None)
        quality = _quality(quality) if quality is not None else None

    sources = tuple(sample_sources)
    if (len(sources) != len(rows)
            or any(type(value) is not str or value not in SOURCE_CATEGORIES
                   for value in sources)):
        raise ValueError("Sample provenance must match the PlayStyle rows")
    expected_source = aggregate_source_categories(sources) if rows else "unknown"
    if source_category != expected_source:
        raise ValueError("source_category describes PlayStyle rows only")

    checkpoint = None
    if temporal_policy is not None:
        if not hasattr(temporal_policy, "to_dict"):
            raise ValueError("Temporal policy is invalid")
        checkpoint = temporal_policy.to_dict()
    if type(temporal_indices) not in (list, tuple):
        raise ValueError("Temporal indices must be a list or tuple")
    indices = tuple(temporal_indices)
    _temporal_model, temporal_rows = _validate_temporal_rows(
        rows, sources, checkpoint, indices
    )
    projects, datasets = _normalize_visual_projects_for_export(visual_projects)

    payload_document = {
        "schema": LEARNING_BUNDLE_SCHEMA_V7,
        "play_style": rows if rows else None,
        "sample_sources": list(sources),
        "temporal": checkpoint,
        "temporal_indices": list(indices),
        "visual_projects": list(datasets),
    }
    payload = _encode(payload_document)
    manifest = _manifest_v7(
        payload, rows, source_category, consent_scope, len(temporal_rows),
        projects, quality,
    )
    return _preview_from_multi_visual_bundle_bytes(
        _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT),
        validate=False,
    )


def _read_archive(data, *, limit=LIMIT):
    if len(data) > limit:
        raise ValueError("Package too large")
    with ZipFile(io.BytesIO(data)) as archive:
        if tuple(archive.namelist()) != FILES or archive.comment:
            raise ValueError("Unexpected package contents")
        for info in archive.infolist():
            if (info.compress_type != ZIP_STORED or info.flag_bits or info.extra
                    or info.comment or info.orig_filename != info.filename
                    or info.file_size != info.compress_size or info.file_size > limit):
                raise ValueError("Unsupported package entry")
        return tuple(archive.read(name) for name in FILES)


def _load_package_bytes(data):
    try:
        manifest, payload = _read_archive(data)
        document = json.loads(manifest.decode("ascii"))
        if not isinstance(document, dict) or type(document.get("version")) is not int:
            raise ValueError("Invalid package manifest")
        version = document["version"]
        if version == PACKAGE_V5:
            bundle = json.loads(payload.decode("ascii"))
            if (type(bundle) is not dict
                    or set(bundle) != {"schema", "rows", "sample_sources", "temporal", "temporal_indices"}
                    or bundle.get("schema") != LEARNING_BUNDLE_SCHEMA_V5
                    or _encode(bundle) != payload):
                raise ValueError("Invalid v5 learning bundle")
            rows = bundle["rows"]
            policy = _restore(rows)
            sources = bundle["sample_sources"]
            if (type(sources) is not list or len(sources) != len(rows)
                    or any(type(value) is not str or value not in SOURCE_CATEGORIES
                           for value in sources)):
                raise ValueError("Invalid per-sample provenance")
            provenance = document.get("provenance")
            if (not isinstance(provenance, dict)
                    or set(provenance) != {"source_category", "consent_scope"}
                    or type(provenance.get("source_category")) is not str
                    or provenance.get("source_category") not in SOURCE_CATEGORIES
                    or aggregate_source_categories(sources) != provenance.get("source_category")
                    or type(provenance.get("consent_scope")) is not str
                    or provenance.get("consent_scope") not in CONSENT_SCOPES):
                raise ValueError("Invalid package provenance")
            indices = bundle["temporal_indices"]
            temporal_checkpoint = bundle["temporal"]
            temporal_rows = (temporal_checkpoint.get("samples")
                             if isinstance(temporal_checkpoint, dict) else [])
            if (type(indices) is not list or not isinstance(temporal_rows, list)
                    or len(indices) != len(temporal_rows)
                    or (temporal_checkpoint is None and indices)
                    or any(type(index) is not int or not 0 <= index < len(rows) for index in indices)
                    or tuple(sorted(set(indices))) != tuple(indices)):
                raise ValueError("Invalid temporal sample mapping")
            temporal_model = None
            if temporal_checkpoint is not None:
                temporal_model = TemporalImitation.from_dict(temporal_checkpoint)
                first_row = rows[indices[0]]
                for temporal_row, index in zip(temporal_rows, indices):
                    source_row = rows[index]
                    if (sources[index] in ("unknown", "reviewed_ai_annotation")
                            or type(source_row[3]) is not int
                            or len(temporal_row) != 4
                            or temporal_row[0] != source_row[0] - first_row[0]
                            or tuple(temporal_row[1:]) != tuple(source_row[1:])):
                        raise ValueError("Temporal demonstrations do not match the source rows")
            dependencies = document.get("dependencies")
            if (not isinstance(dependencies, dict)
                    or set(dependencies) != {"python", "third_party"}
                    or dependencies.get("third_party") != []):
                raise ValueError("Unsupported package dependencies")
            evaluation = _chronological_evaluation(rows)
            quality = (_quality(document["teach_quality"])
                       if "teach_quality" in document else None)
            expected = _manifest_v5(
                payload, rows, provenance["source_category"], provenance["consent_scope"],
                evaluation, len(temporal_rows), sources, quality,
                python_version=dependencies.get("python"),
            )
            if manifest != expected or data != _archive_bytes(manifest, payload):
                raise ValueError("Manifest or evaluation mismatch")
            policy.package_version = PACKAGE_V5
            policy.teach_quality = quality
            policy.source_category = provenance["source_category"]
            policy.consent_scope = provenance["consent_scope"]
            return LearningPackage(
                policy, temporal_model, tuple(sources), tuple(indices),
                provenance["source_category"], provenance["consent_scope"],
            )

        rows = json.loads(payload.decode("ascii"))
        policy = _restore(rows)
        if version == 1:
            quality = None
        elif version == 2:
            quality = _quality(document.get("teach_quality"))
        elif version == 3:
            quality = (_quality(document["teach_quality"])
                       if "teach_quality" in document else None)
        elif version == PACKAGE_V4:
            quality = (_quality(document["teach_quality"])
                       if "teach_quality" in document else None)
            dependencies = document.get("dependencies")
            if (not isinstance(dependencies, dict)
                    or set(dependencies) != {"python", "third_party"}
                    or dependencies.get("third_party") != []):
                raise ValueError("Unsupported package dependencies")
            python_version = dependencies.get("python")
            evaluation = _chronological_evaluation(rows)
            provenance = document.get("provenance")
            if not isinstance(provenance, dict) or set(provenance) != {
                    "source_category", "consent_scope"}:
                raise ValueError("Invalid package provenance")
            expected = _manifest_v4(
                payload, rows, provenance.get("source_category"),
                provenance.get("consent_scope"), evaluation, quality,
                python_version=python_version,
            )
            if manifest != expected:
                raise ValueError("Manifest or evaluation mismatch")
            if data != _archive_bytes(manifest, payload):
                raise ValueError("Package ZIP is not canonical")
            policy.teach_quality = quality
            policy.package_version = PACKAGE_V4
            policy.source_category = provenance["source_category"]
            policy.consent_scope = provenance["consent_scope"]
            return policy
        else:
            raise ValueError("Unsupported package version")

        if manifest != _manifest(payload, len(rows), quality, version):
            raise ValueError("Manifest or sample checksum mismatch")
        if version in (1, 2):
            if any(type(row[3]) is not int or row[3] not in (-1, 0, 1) for row in rows):
                raise ValueError("Legacy packages require discrete integer actions")
        elif not any(type(row[3]) is float for row in rows):
            raise ValueError("Version 3 requires at least one continuous action value")
        policy.teach_quality = quality
        policy.package_version = version
        policy.source_category = "unknown"
        policy.consent_scope = "unknown"
        return policy
    except _ARCHIVE_DECODE_ERRORS as exc:
        raise ValueError("Invalid Signal Catch package") from exc


def _load_learning_bundle_bytes(data):
    try:
        manifest, payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
        document = json.loads(manifest.decode("ascii"))
        bundle = json.loads(payload.decode("ascii"))
        if (type(document) is not dict or type(document.get("version")) is not int
                or document["version"] != PACKAGE_V6):
            raise ValueError("A v6 learning bundle is required")
        if (type(bundle) is not dict
                or set(bundle) != {
                    "schema", "play_style", "sample_sources", "temporal",
                    "temporal_indices", "visual_examples",
                }
                or bundle.get("schema") != LEARNING_BUNDLE_SCHEMA_V6
                or _encode(bundle) != payload):
            raise ValueError("Invalid v6 learning bundle")

        raw_rows = bundle["play_style"]
        if raw_rows is None:
            rows = []
            policy = None
        else:
            if type(raw_rows) is not list:
                raise ValueError("Invalid PlayStyle sample rows")
            rows = raw_rows
            policy = _restore(rows)

        sources = bundle["sample_sources"]
        if (type(sources) is not list or len(sources) != len(rows)
                or any(type(value) is not str or value not in SOURCE_CATEGORIES
                       for value in sources)):
            raise ValueError("Invalid per-sample provenance")

        provenance = document.get("provenance")
        if (not isinstance(provenance, dict)
                or set(provenance) != {"source_category", "consent_scope"}
                or type(provenance.get("source_category")) is not str
                or provenance.get("source_category") not in SOURCE_CATEGORIES
                or type(provenance.get("consent_scope")) is not str
                or provenance.get("consent_scope") not in CONSENT_SCOPES):
            raise ValueError("Invalid package provenance")
        expected_source = aggregate_source_categories(sources) if rows else "unknown"
        if provenance["source_category"] != expected_source:
            raise ValueError("source_category does not match PlayStyle sample provenance")

        if policy is not None:
            quality = (_quality(document["teach_quality"])
                       if "teach_quality" in document else None)
            policy.teach_quality = quality
            policy.package_version = PACKAGE_V6
            policy.source_category = provenance["source_category"]
            policy.consent_scope = provenance["consent_scope"]
        elif "teach_quality" in document:
            raise ValueError("Teach quality requires PlayStyle samples")
        else:
            quality = None

        indices = bundle["temporal_indices"]
        if type(indices) is not list:
            raise ValueError("Temporal indices must be a list")
        checkpoint = bundle["temporal"]
        temporal_policy, temporal_rows = _validate_temporal_rows(
            rows, sources, checkpoint, tuple(indices)
        )

        visual_dataset = bundle["visual_examples"]
        if visual_dataset is None:
            visual_examples = ()
            visual_count = 0
        else:
            visual_examples_to_dict, visual_examples_from_dict = _visual_dataset_functions()
            if len(_encode(visual_dataset)) > VISUAL_DATASET_LIMIT:
                raise ValueError("Visual example dataset is too large")
            visual_examples = tuple(visual_examples_from_dict(visual_dataset))
            canonical_dataset = visual_examples_to_dict(visual_examples)
            if _encode(canonical_dataset) != _encode(visual_dataset):
                raise ValueError("Visual examples are not canonical")
            visual_count = len(visual_examples)
            if not 1 <= visual_count <= 512:
                raise ValueError("Visual sample count is invalid")

        if not rows and not visual_count:
            raise ValueError("A learning bundle has no samples")
        dependencies = document.get("dependencies")
        if (not isinstance(dependencies, dict)
                or set(dependencies) != {"python", "third_party"}):
            raise ValueError("Unsupported bundle dependencies")
        expected = _manifest_v6(
            payload, rows, provenance["source_category"], provenance["consent_scope"],
            len(temporal_rows), visual_dataset, visual_examples, quality,
            python_version=dependencies.get("python"),
        )
        if manifest != expected:
            raise ValueError("Bundle manifest or data hash mismatch")
        if data != _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT):
            raise ValueError("Learning bundle ZIP is not canonical")

        algorithms = tuple(
            value for value in json.loads(manifest.decode("ascii"))["algorithms"].values()
            if value is not None
        )
        third_party_dependencies = tuple(
            DependencyProvenance(
                dependency["name"], tuple(dependency["versions"]),
                dependency["unknown_version_examples"],
            )
            for dependency in dependencies["third_party"]
        )
        provenance_info = BundleProvenance(
            provenance["source_category"], provenance["consent_scope"],
            dependencies["python"], algorithms,
            third_party_dependencies,
        )
        return LearningBundle(
            policy, temporal_policy, tuple(sources), tuple(indices),
            visual_examples, provenance_info,
        )
    except _ARCHIVE_DECODE_ERRORS as exc:
        raise ValueError("Invalid ShadowPlayer learning bundle") from exc


def _load_multi_visual_bundle_bytes(data):
    try:
        if type(data) is not bytes:
            raise ValueError("Learning project data must be bytes")
        manifest, payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
        document = json.loads(manifest.decode("ascii"))
        bundle = json.loads(payload.decode("ascii"))
        if (type(document) is not dict or type(document.get("version")) is not int
                or document["version"] != PACKAGE_V7):
            raise ValueError("A v7 multi-visual bundle is required")
        if (type(bundle) is not dict
                or set(bundle) != {
                    "schema", "play_style", "sample_sources", "temporal",
                    "temporal_indices", "visual_projects",
                }
                or bundle.get("schema") != LEARNING_BUNDLE_SCHEMA_V7
                or _encode(bundle) != payload):
            raise ValueError("Invalid v7 multi-visual bundle")

        raw_rows = bundle["play_style"]
        if raw_rows is None:
            rows = []
            policy = None
        else:
            if type(raw_rows) is not list:
                raise ValueError("Invalid PlayStyle sample rows")
            rows = raw_rows
            policy = _restore(rows)

        sources = bundle["sample_sources"]
        if (type(sources) is not list or len(sources) != len(rows)
                or any(type(value) is not str or value not in SOURCE_CATEGORIES
                       for value in sources)):
            raise ValueError("Invalid per-sample provenance")

        provenance = document.get("provenance")
        if (type(provenance) is not dict
                or set(provenance) != {"source_category", "consent_scope"}
                or type(provenance.get("source_category")) is not str
                or provenance.get("source_category") not in SOURCE_CATEGORIES
                or type(provenance.get("consent_scope")) is not str
                or provenance.get("consent_scope") not in CONSENT_SCOPES):
            raise ValueError("Invalid package provenance")
        expected_source = aggregate_source_categories(sources) if rows else "unknown"
        if provenance["source_category"] != expected_source:
            raise ValueError("source_category does not match PlayStyle sample provenance")

        if policy is not None:
            quality = (_quality(document["teach_quality"])
                       if "teach_quality" in document else None)
            policy.teach_quality = quality
            policy.package_version = PACKAGE_V7
            policy.source_category = provenance["source_category"]
            policy.consent_scope = provenance["consent_scope"]
        elif "teach_quality" in document:
            raise ValueError("Teach quality requires PlayStyle samples")
        else:
            quality = None

        indices = bundle["temporal_indices"]
        if type(indices) is not list:
            raise ValueError("Temporal indices must be a list")
        temporal_policy, temporal_rows = _validate_temporal_rows(
            rows, sources, bundle["temporal"], tuple(indices)
        )
        projects, datasets = _validate_visual_projects(bundle["visual_projects"])
        if tuple(datasets) != tuple(bundle["visual_projects"]):
            raise ValueError("Visual projects are not canonical")

        dependencies = document.get("dependencies")
        if type(dependencies) is not dict or set(dependencies) != {"python", "third_party"}:
            raise ValueError("Unsupported bundle dependencies")
        expected = _manifest_v7(
            payload, rows, provenance["source_category"], provenance["consent_scope"],
            len(temporal_rows), projects, quality,
            python_version=dependencies.get("python"),
        )
        if manifest != expected:
            raise ValueError("Bundle manifest or data hash mismatch")
        if data != _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT):
            raise ValueError("Learning bundle ZIP is not canonical")

        algorithms = tuple(
            value for value in json.loads(manifest.decode("ascii"))["algorithms"].values()
            if value is not None
        )
        third_party_dependencies = tuple(
            DependencyProvenance(
                dependency["name"], tuple(dependency["versions"]),
                dependency["unknown_version_examples"],
            )
            for dependency in dependencies["third_party"]
        )
        provenance_info = BundleProvenance(
            provenance["source_category"], provenance["consent_scope"],
            dependencies["python"], algorithms, third_party_dependencies,
            package_version=PACKAGE_V7,
        )
        return MultiVisualBundle(
            policy, temporal_policy, tuple(sources), tuple(indices),
            projects, provenance_info,
        )
    except _ARCHIVE_DECODE_ERRORS as exc:
        raise ValueError("Invalid ShadowPlayer multi-visual bundle") from exc


def _learning_project_manifest(data):
    try:
        if type(data) is not bytes or len(data) > LEARNING_BUNDLE_LIMIT:
            raise ValueError("Learning project is too large or not bytes")
        if not data.startswith(b"PK\x03\x04"):
            raise ValueError("Invalid learning project ZIP magic")
        manifest, _payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
        document = json.loads(manifest.decode("ascii"))
        if (type(document) is not dict or type(document.get("version")) is not int
                or document["version"] not in (
                    1, 2, 3, PACKAGE_V4, PACKAGE_V5, PACKAGE_V6, PACKAGE_V7, PACKAGE_V8,
                )):
            raise ValueError("Unsupported learning project version")
        return document
    except _ARCHIVE_DECODE_ERRORS as exc:
        raise ValueError("Invalid ShadowPlayer learning project") from exc


def _load_learning_project_bytes(data):
    document = _learning_project_manifest(data)
    if document["version"] == PACKAGE_V8:
        return _load_review_project_bytes(data)
    if document["version"] == PACKAGE_V7:
        return _load_multi_visual_bundle_bytes(data)
    if document["version"] == PACKAGE_V6:
        return _load_learning_bundle_bytes(data)
    return _load_package_bytes(data)


def _review_project_parts(project):
    if type(project) is LearningPackage:
        policy, temporal = project.model, project.temporal_model
    elif type(project) in (LearningBundle, MultiVisualBundle):
        policy, temporal = project.play_style, project.temporal_policy
    else:
        raise ValueError("A source-aligned learning project is required")
    if policy is None or not policy.ready:
        raise ValueError("Review provenance requires trained numeric rows")
    segments = tuple(temporal.to_dict()["segments"]) if temporal is not None else ()
    return policy, project.sample_sources, project.temporal_indices, segments


def _review_manifest(base_manifest, base_sha256, fields):
    binding = {"base_sha256": base_sha256, "rows": fields}
    return _encode({
        "version": PACKAGE_V8,
        "package_schema": REVIEW_PROJECT_SCHEMA,
        "base_manifest": base_manifest,
        "base_sha256": base_sha256,
        "review_rows": fields,
        "review_sha256": hashlib.sha256(_encode(binding)).hexdigest(),
    })


def _load_review_project_bytes(data):
    from shadowplayer_worker.learning.learning_review import validate_review_provenance
    try:
        manifest, payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
        document = json.loads(manifest.decode("ascii"))
        if (type(document) is not dict or set(document) != {
                "version", "package_schema", "base_manifest", "base_sha256",
                "review_rows", "review_sha256",
        } or type(document["version"]) is not int or document["version"] != PACKAGE_V8
                or document["package_schema"] != REVIEW_PROJECT_SCHEMA
                or type(document["base_manifest"]) is not dict
                or type(document["base_manifest"].get("version")) is not int
                or document["base_manifest"]["version"] not in (PACKAGE_V5, PACKAGE_V6, PACKAGE_V7)
                or type(document["base_sha256"]) is not str
                or not re.fullmatch(r"[0-9a-f]{64}", document["base_sha256"])):
            raise ValueError("Invalid review project manifest")
        base_manifest = document["base_manifest"]
        base = _archive_bytes(_encode(base_manifest), payload, limit=LEARNING_BUNDLE_LIMIT)
        digest = hashlib.sha256(base).hexdigest()
        if digest != document["base_sha256"]:
            raise ValueError("Review project base digest does not match")
        project = _load_learning_project_bytes(base)
        _policy, sources, _indices, _segments = _review_project_parts(project)
        fields = validate_review_provenance(document["review_rows"], sources)
        expected = _review_manifest(base_manifest, digest, fields)
        if manifest != expected or data != _archive_bytes(expected, payload, limit=LEARNING_BUNDLE_LIMIT):
            raise ValueError("Review project is not canonical or its digest does not match")
        base_version = base_manifest["version"]
        if type(project) is LearningPackage:
            return replace(project, package_version=PACKAGE_V8, review_provenance=fields,
                           review_base_version=base_version)
        return replace(project, provenance=replace(project.provenance, package_version=PACKAGE_V8),
                       review_provenance=fields, review_base_version=base_version)
    except (KeyError, IndexError, TypeError, *_ARCHIVE_DECODE_ERRORS) as exc:
        raise ValueError("Invalid review project") from exc


def prepare_review_provenance_preview(base_preview, examples) -> PackagePreview:
    """Opt in to the two local review fields on an already validated v5, v6 or v7 preview."""
    from shadowplayer_worker.learning.learning_review import review_provenance_for_export
    if type(base_preview) is not PackagePreview or type(base_preview.data) is not bytes:
        raise ValueError("A validated base preview is required")
    document = _learning_project_manifest(base_preview.data)
    if document["version"] not in (PACKAGE_V5, PACKAGE_V6, PACKAGE_V7):
        raise ValueError("Review provenance requires a v5, v6 or v7 numeric project")
    project = _load_learning_project_bytes(base_preview.data)
    checked = _preview_from_package_bytes(base_preview.data, validate=False)
    if base_preview != checked:
        raise ValueError("The base preview changed")
    policy, sources, indices, segments = _review_project_parts(project)
    fields = review_provenance_for_export(
        policy.recorded_samples(), policy.trained_samples(), examples,
        sample_sources=sources, temporal_indices=indices, temporal_segments=segments,
    )
    if not any(completed is not None or mode in ("local", "cloud")
               for completed, mode in fields):
        raise ValueError("No recorded round status or AI mode is available")
    manifest, payload = _read_archive(base_preview.data, limit=LEARNING_BUNDLE_LIMIT)
    outer = _review_manifest(json.loads(manifest.decode("ascii")), checked.sha256, fields)
    data = _archive_bytes(outer, payload, limit=LEARNING_BUNDLE_LIMIT)
    _load_review_project_bytes(data)
    return _preview_from_package_bytes(data, validate=False)


def load_learning_project_bytes(data: bytes) -> PlayStyle | LearningPackage | LearningBundle | MultiVisualBundle:
    """Validate and route one already-read archive snapshot without reopening a path."""
    return _load_learning_project_bytes(data)


def _read_learning_project_file(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        return stream.read(LEARNING_BUNDLE_LIMIT + 1)


def load_learning_project(path: str | Path) -> PlayStyle | LearningPackage | LearningBundle | MultiVisualBundle:
    """Read a project archive once, then route strictly by ZIP magic and manifest version."""
    return load_learning_project_bytes(_read_learning_project_file(path))


def load_learning_project_review(path: str | Path) -> LearningProjectReview:
    """Load an archive and summarize the same validated bytes without retaining their payload."""
    # OpenAI-Codex_SourceCode05: report the outer archive, including for wrapped v8 projects.
    data = _read_learning_project_file(path)
    project = load_learning_project_bytes(data)
    contents = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
    version = json.loads(contents[0].decode("ascii"))["version"]
    entries = tuple(
        LearningProjectReviewEntry(name, len(content), hashlib.sha256(content).hexdigest())
        for name, content in zip(FILES, contents, strict=True)
    )
    return LearningProjectReview(
        project=project, version=version, size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(), entries=entries,
    )


def load_learning_bundle(path: str | Path) -> LearningBundle:
    """Load only a validated v6 data bundle; never fit or activate any model."""
    with Path(path).open("rb") as stream:
        data = stream.read(LEARNING_BUNDLE_LIMIT + 1)
    return _load_learning_bundle_bytes(data)


def _preview_from_v4_bytes(data, *, validate=True):
    if validate:
        _load_package_bytes(data)
    manifest, samples = _read_archive(data)
    document = json.loads(manifest.decode("ascii"))
    if document.get("version") != PACKAGE_V4:
        raise ValueError("A v4 package is required for an export preview")
    if data != _archive_bytes(manifest, samples):
        raise ValueError("Package ZIP is not canonical")
    entries = tuple(
        PackageEntryPreview(
            name=name,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            content_preview=content.decode("ascii"),
        )
        for name, content in zip(FILES, (manifest, samples))
    )
    return PackagePreview(
        data=data,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        entries=entries,
        _manifest_json=manifest.decode("ascii"),
    )


def _preview_from_learning_bundle_bytes(data, *, validate=True):
    if validate:
        _load_learning_bundle_bytes(data)
    manifest, payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
    document = json.loads(manifest.decode("ascii"))
    if document.get("version") != PACKAGE_V6:
        raise ValueError("A v6 learning bundle is required for this preview")
    if data != _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT):
        raise ValueError("Learning bundle ZIP is not canonical")
    entries = tuple(
        PackageEntryPreview(name, len(content), hashlib.sha256(content).hexdigest(),
                             content.decode("ascii"))
        for name, content in zip(FILES, (manifest, payload))
    )
    return PackagePreview(data, len(data), hashlib.sha256(data).hexdigest(),
                          entries, manifest.decode("ascii"))


def _preview_from_multi_visual_bundle_bytes(data, *, validate=True):
    if validate:
        _load_multi_visual_bundle_bytes(data)
    manifest, payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
    document = json.loads(manifest.decode("ascii"))
    if document.get("version") != PACKAGE_V7:
        raise ValueError("A v7 multi-visual bundle is required for this preview")
    if data != _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT):
        raise ValueError("Learning bundle ZIP is not canonical")
    entries = tuple(
        PackageEntryPreview(name, len(content), hashlib.sha256(content).hexdigest(),
                             content.decode("ascii"))
        for name, content in zip(FILES, (manifest, payload))
    )
    return PackagePreview(data, len(data), hashlib.sha256(data).hexdigest(),
                          entries, manifest.decode("ascii"))


def _preview_from_package_bytes(data, *, validate=True):
    if validate:
        _load_learning_project_bytes(data)
    manifest, payload = _read_archive(data, limit=LEARNING_BUNDLE_LIMIT)
    document = json.loads(manifest.decode("ascii"))
    if document.get("version") == PACKAGE_V4:
        return _preview_from_v4_bytes(data, validate=False)
    if document.get("version") == PACKAGE_V6:
        return _preview_from_learning_bundle_bytes(data, validate=False)
    if document.get("version") == PACKAGE_V7:
        return _preview_from_multi_visual_bundle_bytes(data, validate=False)
    if document.get("version") == PACKAGE_V8:
        if data != _archive_bytes(manifest, payload, limit=LEARNING_BUNDLE_LIMIT):
            raise ValueError("Review project ZIP is not canonical")
    elif document.get("version") != PACKAGE_V5 or data != _archive_bytes(manifest, payload):
        raise ValueError("A canonical v4, v5, v6 or v7 package is required for export preview")
    entries = tuple(
        PackageEntryPreview(name, len(content), hashlib.sha256(content).hexdigest(),
                             content.decode("ascii"))
        for name, content in zip(FILES, (manifest, payload))
    )
    return PackagePreview(data, len(data), hashlib.sha256(data).hexdigest(),
                          entries, manifest.decode("ascii"))


def save_package_preview(preview: PackagePreview, path: str | Path) -> None:
    """Validate an immutable preview again and publish its exact bytes exclusively."""
    if (type(preview) is not PackagePreview or type(preview.data) is not bytes
            or type(preview.size_bytes) is not int or type(preview.entries) is not tuple
            or any(type(entry) is not PackageEntryPreview
                   or type(entry.size_bytes) is not int for entry in preview.entries)):
        raise ValueError("Expected a validated package preview")
    _load_learning_project_bytes(preview.data)
    verified = _preview_from_package_bytes(preview.data, validate=False)
    if (preview.size_bytes != verified.size_bytes
            or preview.sha256 != verified.sha256
            or preview.entries != verified.entries
            or preview._manifest_json != verified._manifest_json):
        raise ValueError("Package preview was modified or is inconsistent")

    write_verified_exclusive(Path(path), verified.data)


def _restore(rows):
    if not isinstance(rows, list) or not PlayStyle.MIN_SAMPLES <= len(rows) <= PlayStyle.CAPACITY:
        raise ValueError("Invalid sample count")
    policy = PlayStyle()
    for i, row in enumerate(rows):
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise ValueError("Invalid sample shape")
        seconds, dx, dy, action = row
        policy.record(seconds, dx, dy, action)
        if (i == 0 and seconds != 0) or seconds > 3600 or abs(dx) > 480 or dy > 300:
            raise ValueError("Sample outside Signal Catch bounds")
    if not policy.train():
        raise ValueError("Insufficient action diversity")
    return policy


def save_package(policy: PlayStyle, path: str | Path, quality=None) -> None:
    """Publish a complete archive exclusively. No frames or session credentials."""
    rows = list(policy.trained_samples())
    _restore(rows)
    if quality is None:
        quality = getattr(policy, "teach_quality", None)
    quality = _quality(quality) if quality is not None else None
    samples = _encode(rows)
    has_continuous_control = any(type(row[3]) is float for row in rows)
    version = 3 if has_continuous_control else 2 if quality is not None else 1
    archive_buffer = io.BytesIO()
    with ZipFile(archive_buffer, "w") as archive:
        archive.writestr(ZipInfo(FILES[0]), _manifest(samples, len(rows), quality, version))
        archive.writestr(ZipInfo(FILES[1]), samples)
    data = archive_buffer.getvalue()
    if len(data) > LIMIT:
        raise ValueError("Package too large")
    write_verified_exclusive(Path(path), data)


def load_package(path: str | Path) -> PlayStyle:
    """Load a bounded data-only archive into a new policy. Never extract files."""
    with Path(path).open("rb") as stream:
        data = stream.read(LIMIT + 1)
    return _load_package_bytes(data)
