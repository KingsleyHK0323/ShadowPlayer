"""Verified exclusive file publication. OpenAI-Codex_beta_package."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile


_READBACK_CHUNK_SIZE = 1024 * 1024


def _file_identity(details: os.stat_result) -> tuple[int, int]:
    return details.st_dev, details.st_ino


def _ensure_stage_identity(stage: Path, expected_identity: tuple[int, int]) -> None:
    if _file_identity(os.lstat(stage)) != expected_identity:
        raise OSError("Temporary file identity verification failed")


def _verify_staged_file(stage: Path, expected: bytes, expected_digest: bytes) -> None:
    expected_length = len(expected)
    if stage.stat().st_size != expected_length:
        raise OSError("Temporary file length verification failed")

    digest = hashlib.sha256()
    offset = 0
    with stage.open("rb") as stream:
        while offset < expected_length:
            end = min(offset + _READBACK_CHUNK_SIZE, expected_length)
            expected_chunk = expected[offset:end]
            actual_chunk = stream.read(len(expected_chunk))
            if actual_chunk != expected_chunk:
                raise OSError("Temporary file content verification failed")
            digest.update(actual_chunk)
            offset = end
        if stream.read(1):
            raise OSError("Temporary file contains trailing bytes")

    if digest.digest() != expected_digest:
        raise OSError("Temporary file hash verification failed")


def write_verified_exclusive(path: str | Path, data: bytes) -> None:
    """Verify staged bytes before atomically creating a new destination file."""
    if type(data) is not bytes:
        raise ValueError("Data must be bytes")

    target = Path(path)
    expected_length = len(data)
    expected_digest = hashlib.sha256(data).digest()
    temporary = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temporary.name)
    stage_identity = None
    try:
        stage_identity = _file_identity(os.fstat(temporary.fileno()))
        written = temporary.write(data)
        if type(written) is not int or written != expected_length:
            raise OSError("Temporary file write was incomplete")
        temporary.flush()
        os.fsync(temporary.fileno())
        temporary.close()

        _ensure_stage_identity(stage, stage_identity)
        _verify_staged_file(stage, data, expected_digest)
        _ensure_stage_identity(stage, stage_identity)

        if os.name == "nt":
            os.rename(stage, target)
            stage = None
        else:
            os.link(stage, target)
            stage.unlink()
            stage = None
    finally:
        try:
            if not temporary.closed:
                temporary.close()
        finally:
            if stage is not None and stage_identity is not None:
                try:
                    _ensure_stage_identity(stage, stage_identity)
                except FileNotFoundError:
                    pass
                except OSError:
                    pass
                else:
                    stage.unlink(missing_ok=True)


# Signature: OpenAI-Codex_beta_package
