"""Portable Signal Catch demonstrations. OpenAI-Codex_learning_package."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED

if __package__:
    from .human_input import (
        TEACH_QUALITY_CAPACITY, TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL,
        TEACH_QUALITY_SCHEMA,
    )
    from .play_style import PlayStyle
else:
    from human_input import (
        TEACH_QUALITY_CAPACITY, TEACH_QUALITY_MAX_EXTRA_TAPS_PER_INTERVAL,
        TEACH_QUALITY_SCHEMA,
    )
    from play_style import PlayStyle


LIMIT = 256 * 1024
FILES = ("manifest.json", "samples.json")
QUALITY_COUNT_FIELDS = (
    "observations", "direction_labels", "merged_short_press_intervals",
    "merged_short_press_extra_taps", "ambiguous_skipped_intervals",
)
QUALITY_FIELDS = {"schema", *QUALITY_COUNT_FIELDS}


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
    if len(data) > LIMIT:
        raise ValueError("Package too large")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            if tuple(archive.namelist()) != FILES or archive.comment:
                raise ValueError("Unexpected package contents")
            for info in archive.infolist():
                if (info.compress_type != ZIP_STORED or info.flag_bits or info.extra
                        or info.comment or info.orig_filename != info.filename
                        or info.file_size != info.compress_size or info.file_size > LIMIT):
                    raise ValueError("Unsupported package entry")
            manifest, payload = (archive.read(name) for name in FILES)
        rows = json.loads(payload.decode("ascii"))
        policy = _restore(rows)
        manifest_document = json.loads(manifest.decode("ascii"))
        if not isinstance(manifest_document, dict) or type(manifest_document.get("version")) is not int:
            raise ValueError("Invalid package manifest")
        version = manifest_document["version"]
        if version == 1:
            quality = None
        elif version == 2:
            quality = _quality(manifest_document.get("teach_quality"))
        elif version == 3:
            quality = (_quality(manifest_document["teach_quality"])
                       if "teach_quality" in manifest_document else None)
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
        return policy
    except (BadZipFile, RecursionError, NotImplementedError, UnicodeError, OverflowError) as exc:
        raise ValueError("Invalid Signal Catch package") from exc
