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
    from .play_style import PlayStyle
else:
    from play_style import PlayStyle


LIMIT = 256 * 1024
FILES = ("manifest.json", "samples.json")


def _encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode("ascii")


def _manifest(payload, count):
    return _encode({
        "version": 1, "algorithm": "signal-catch-knn-v1",
        "columns": ["elapsed_seconds", "dx", "dy", "action"],
        "count": count, "sha256": hashlib.sha256(payload).hexdigest(),
    })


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


def save_package(policy: PlayStyle, path: str | Path) -> None:
    """Publish a complete archive exclusively. No frames or session credentials."""
    rows = list(policy.trained_samples())
    _restore(rows)
    samples = _encode(rows)
    target = Path(path)
    temporary = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    try:
        with temporary as stream:
            with ZipFile(stream, "w") as archive:
                archive.writestr(ZipInfo(FILES[0]), _manifest(samples, len(rows)))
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
        if manifest != _manifest(payload, len(rows)):
            raise ValueError("Manifest or sample checksum mismatch")
        return policy
    except (BadZipFile, RecursionError, NotImplementedError, UnicodeError, OverflowError) as exc:
        raise ValueError("Invalid Signal Catch package") from exc
