"""Portable Signal Catch demonstrations. OpenAI-Codex_beta_package."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from dataclasses import dataclass
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

if __package__:
    from .human_input import (
        TEACH_QUALITY_CAPACITY, TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL,
        TEACH_QUALITY_SCHEMA,
    )
    from .play_style import PlayStyle
    from .temporal_imitation import ALGORITHM as TEMPORAL_ALGORITHM, TemporalImitation
else:
    from human_input import (
        TEACH_QUALITY_CAPACITY, TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL,
        TEACH_QUALITY_SCHEMA,
    )
    from play_style import PlayStyle
    from temporal_imitation import ALGORITHM as TEMPORAL_ALGORITHM, TemporalImitation


LIMIT = 256 * 1024
FILES = ("manifest.json", "samples.json")
PACKAGE_V4 = 4
PACKAGE_V5 = 5
PACKAGE_SCHEMA_V4 = "shadowplayer-learning-package/4"
PACKAGE_SCHEMA_V5 = "shadowplayer-learning-package/5"
LEARNING_BUNDLE_SCHEMA_V5 = "shadowplayer-learning-bundle/5"
EVALUATION_SCHEMA = "shadowplayer-chronological-evaluation/1"
EVALUATION_METHOD = "chronological-holdout-80-20"
EVALUATION_SCALE = 10000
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


def _archive_bytes(manifest, samples):
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for name, content in zip(FILES, (manifest, samples)):
            info = ZipInfo(name)
            # ZipInfo defaults create_system from os.name; keep v4 bytes portable.
            info.create_system = 0
            archive.writestr(info, content)
    data = stream.getvalue()
    if len(data) > LIMIT:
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


def _read_archive(data):
    if len(data) > LIMIT:
        raise ValueError("Package too large")
    with ZipFile(io.BytesIO(data)) as archive:
        if tuple(archive.namelist()) != FILES or archive.comment:
            raise ValueError("Unexpected package contents")
        for info in archive.infolist():
            if (info.compress_type != ZIP_STORED or info.flag_bits or info.extra
                    or info.comment or info.orig_filename != info.filename
                    or info.file_size != info.compress_size or info.file_size > LIMIT):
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
    except (BadZipFile, RecursionError, NotImplementedError, UnicodeError, OverflowError) as exc:
        raise ValueError("Invalid Signal Catch package") from exc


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


def _preview_from_package_bytes(data, *, validate=True):
    if validate:
        _load_package_bytes(data)
    manifest, payload = _read_archive(data)
    document = json.loads(manifest.decode("ascii"))
    if document.get("version") == PACKAGE_V4:
        return _preview_from_v4_bytes(data, validate=False)
    if document.get("version") != PACKAGE_V5 or data != _archive_bytes(manifest, payload):
        raise ValueError("A canonical v4 or v5 package is required for export preview")
    entries = tuple(
        PackageEntryPreview(name, len(content), hashlib.sha256(content).hexdigest(),
                             content.decode("ascii"))
        for name, content in zip(FILES, (manifest, payload))
    )
    return PackagePreview(data, len(data), hashlib.sha256(data).hexdigest(),
                          entries, manifest.decode("ascii"))


def save_package_preview(preview: PackagePreview, path: str | Path) -> None:
    """Validate an immutable v4/v5 preview again and publish its exact bytes exclusively."""
    if type(preview) is not PackagePreview or type(preview.data) is not bytes:
        raise ValueError("Expected a validated package preview")
    _load_package_bytes(preview.data)
    verified = _preview_from_package_bytes(preview.data, validate=False)
    if (preview.size_bytes != verified.size_bytes
            or preview.sha256 != verified.sha256
            or preview.entries != verified.entries
            or preview._manifest_json != verified._manifest_json):
        raise ValueError("Package preview was modified or is inconsistent")

    target = Path(path)
    temporary = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    try:
        with temporary as stream:
            stream.write(verified.data)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "nt":
            os.rename(stage, target)
            stage = None
        else:
            os.link(stage, target)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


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
    target = Path(path)
    temporary = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    try:
        with temporary as stream:
            with ZipFile(stream, "w") as archive:
                archive.writestr(ZipInfo(FILES[0]), _manifest(samples, len(rows), quality, version))
                archive.writestr(ZipInfo(FILES[1]), samples)
            if stream.tell() > LIMIT:
                raise ValueError("Package too large")
            stream.flush()
            os.fsync(stream.fileno())
        # Windows rename and POSIX hard-link creation both reject existing targets.
        if os.name == "nt":
            os.rename(stage, target)
            stage = None
        else:
            os.link(stage, target)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def load_package(path: str | Path) -> PlayStyle:
    """Load a bounded data-only archive into a new policy. Never extract files."""
    with Path(path).open("rb") as stream:
        data = stream.read(LIMIT + 1)
    return _load_package_bytes(data)
