"""Portable, data-only comparison exports. OpenAI-Codex_beta_package."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
from dataclasses import dataclass

if __package__:
    from . import learning_comparison as _comparison
else:
    import learning_comparison as _comparison


COMPARISON_VERSION = 1
MAX_COMPARISON_BYTES = 1024 * 1024
_TOP_LEVEL_FIELDS = {"schema", "version", "algorithm", "dataset", "dataset_sha256"}
_DATASET_FIELDS = {"training_rows", "reviewed_ai_rows", "human_holdout_rows"}
_ROW_FIELDS = {"sample_id", "row", "source_category", "ai_mode"}
_HEX_DIGEST_LENGTH = 64


@dataclass(frozen=True, slots=True)
class ComparisonPreview:
    """Immutable exact JSON snapshot and a privacy-safe summary for review."""

    data: bytes
    size_bytes: int
    sha256: str
    content_preview: str


def _canonical_json(value) -> bytes:
    return json.dumps(
        value, allow_nan=False, ensure_ascii=True, sort_keys=True,
        separators=(",", ":"),
    ).encode("ascii")


def _duplicate_key_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_json_constant(_value):
    raise ValueError("Non-finite JSON value")


def _comparison_rows_to_wire(rows):
    return [
        {
            "sample_id": row.sample_id,
            "row": list(row.row),
            "source_category": row.source_category,
            "ai_mode": row.ai_mode,
        }
        for row in rows
    ]


def _dataset_to_wire(dataset):
    if type(dataset) is not _comparison.ComparisonDataset:
        raise ValueError("Invalid comparison dataset")
    try:
        _comparison.validate_comparison_dataset(dataset)
        groups = (
            dataset.training_rows, dataset.reviewed_ai_rows,
            dataset.human_holdout_rows,
        )
        if any(type(group) is not tuple for group in groups):
            raise ValueError("Comparison row groups must be tuples")
        if any(type(row) is not _comparison.ComparisonRow
               for group in groups for row in group):
            raise ValueError("Comparison rows have an unsupported type")
        result = {
            "training_rows": _comparison_rows_to_wire(dataset.training_rows),
            "reviewed_ai_rows": _comparison_rows_to_wire(dataset.reviewed_ai_rows),
            "human_holdout_rows": _comparison_rows_to_wire(dataset.human_holdout_rows),
        }
        total_rows = sum(len(rows) for rows in result.values())
        if not 1 <= total_rows <= 2048:
            raise ValueError("Invalid comparison row count")
        return result
    except Exception:
        raise ValueError("Invalid comparison dataset") from None


def _summary(schema, algorithm, dataset, digest):
    return "\n".join((
        f"schema: {schema}",
        f"algorithm: {algorithm}",
        f"training_rows: {len(dataset['training_rows'])}",
        f"reviewed_ai_rows: {len(dataset['reviewed_ai_rows'])}",
        f"human_holdout_rows: {len(dataset['human_holdout_rows'])}",
        f"dataset_sha256: {digest}",
    ))


def _preview_from_dataset_wire(dataset):
    schema = _comparison.COMPARISON_SCHEMA
    algorithm = _comparison.COMPARISON_ALGORITHM
    dataset_bytes = _canonical_json(dataset)
    digest = hashlib.sha256(dataset_bytes).hexdigest()
    document = {
        "schema": schema,
        "version": COMPARISON_VERSION,
        "algorithm": algorithm,
        "dataset": dataset,
        "dataset_sha256": digest,
    }
    data = _canonical_json(document)
    if len(data) > MAX_COMPARISON_BYTES:
        raise ValueError("Comparison package is too large")
    return ComparisonPreview(
        data=data,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        content_preview=_summary(schema, algorithm, dataset, digest),
    )


def prepare_comparison_preview(dataset) -> ComparisonPreview:
    """Validate the supplied rows and provenance fields; provider identity is not attested."""
    wire_dataset = _dataset_to_wire(dataset)
    try:
        return _preview_from_dataset_wire(wire_dataset)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Invalid comparison dataset") from None


def _rows_from_wire(value):
    if not isinstance(value, list):
        raise ValueError("Invalid comparison row group")
    rows = []
    for item in value:
        if not isinstance(item, dict) or set(item) != _ROW_FIELDS:
            raise ValueError("Invalid comparison row fields")
        row = item["row"]
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError("Invalid comparison numeric row")
        rows.append(_comparison.ComparisonRow(
            sample_id=item["sample_id"],
            row=tuple(row),
            source_category=item["source_category"],
            ai_mode=item["ai_mode"],
        ))
    return tuple(rows)


def load_comparison_bytes(data: bytes) -> _comparison.ComparisonDataset:
    """Validate one bounded canonical comparison file without activating a model."""
    if type(data) is not bytes or len(data) > MAX_COMPARISON_BYTES:
        raise ValueError("Invalid comparison package")
    try:
        document = json.loads(
            data.decode("ascii"), object_pairs_hook=_duplicate_key_object,
            parse_constant=_reject_json_constant,
        )
        if (not isinstance(document, dict) or set(document) != _TOP_LEVEL_FIELDS
                or document.get("schema") != _comparison.COMPARISON_SCHEMA
                or type(document.get("version")) is not int
                or document.get("version") != COMPARISON_VERSION
                or document.get("algorithm") != _comparison.COMPARISON_ALGORITHM
                or not isinstance(document.get("dataset"), dict)
                or set(document["dataset"]) != _DATASET_FIELDS):
            raise ValueError("Unsupported comparison package")
        digest = document.get("dataset_sha256")
        if (not isinstance(digest, str) or len(digest) != _HEX_DIGEST_LENGTH
                or any(character not in "0123456789abcdef" for character in digest)):
            raise ValueError("Invalid comparison dataset digest")
        dataset_wire = document["dataset"]
        dataset_bytes = _canonical_json(dataset_wire)
        if not hashlib.sha256(dataset_bytes).hexdigest() == digest:
            raise ValueError("Comparison dataset digest mismatch")
        total_rows = sum(
            len(rows) if isinstance(rows, list) else 2049
            for rows in dataset_wire.values()
        )
        if not 1 <= total_rows <= 2048:
            raise ValueError("Invalid comparison sample count")
        if _canonical_json(document) != data:
            raise ValueError("Comparison package is not canonical")

        dataset = _comparison.ComparisonDataset(
            training_rows=_rows_from_wire(dataset_wire["training_rows"]),
            reviewed_ai_rows=_rows_from_wire(dataset_wire["reviewed_ai_rows"]),
            human_holdout_rows=_rows_from_wire(dataset_wire["human_holdout_rows"]),
        )
        _comparison.validate_comparison_dataset(dataset)
        if _canonical_json(_dataset_to_wire(dataset)) != dataset_bytes:
            raise ValueError("Comparison package changed during validation")
        return dataset
    except Exception:
        raise ValueError("Invalid comparison package") from None


def load_comparison(path: str | Path) -> _comparison.ComparisonDataset:
    """Read a bounded comparison file once and validate its exact bytes."""
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(MAX_COMPARISON_BYTES + 1)
    except OSError:
        raise
    return load_comparison_bytes(data)


def _verified_preview(preview: ComparisonPreview) -> ComparisonPreview:
    if type(preview) is not ComparisonPreview or type(preview.data) is not bytes:
        raise ValueError("Invalid comparison preview")
    if (type(preview.size_bytes) is not int or preview.size_bytes != len(preview.data)
            or type(preview.sha256) is not str
            or type(preview.content_preview) is not str):
        raise ValueError("Comparison preview is inconsistent")
    dataset = load_comparison_bytes(preview.data)
    verified = prepare_comparison_preview(dataset)
    if (preview.size_bytes != verified.size_bytes
            or preview.sha256 != verified.sha256
            or preview.content_preview != verified.content_preview):
        raise ValueError("Comparison preview was modified or is inconsistent")
    return verified


def save_comparison_preview(preview: ComparisonPreview, path: str | Path) -> None:
    """Save the validated preview bytes exclusively; never replace an existing file."""
    verified = _verified_preview(preview)
    target = Path(path)
    temporary = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    try:
        with temporary as stream:
            written = stream.write(verified.data)
            if type(written) is not int or written != len(verified.data):
                raise OSError("Comparison package write was incomplete")
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            if stream.read(len(verified.data) + 1) != verified.data:
                raise OSError("Comparison package could not be verified after writing")
        if os.name == "nt":
            os.rename(stage, target)
            stage = None
        else:
            os.link(stage, target)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)
