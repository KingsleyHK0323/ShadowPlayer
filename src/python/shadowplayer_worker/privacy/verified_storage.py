"""Verified exclusive file publication. OpenAI-Codex_beta_package."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile


_READBACK_CHUNK_SIZE = 1024 * 1024


def _file_identity(details: os.stat_result) -> tuple[int, int]:
    return details.st_dev, details.st_ino


def _require_local_path(path: str | Path) -> None:
    if sys.platform.startswith("linux"):
        from shadowplayer_worker.privacy.linux_storage import require_local_path

        require_local_path(path)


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
    _require_local_path(target)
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


def _ordinary_stage_identity(path):
    details = os.lstat(path)
    if (not stat.S_ISREG(details.st_mode)
            or not details.st_ino
            or getattr(details, "st_file_attributes", 0) & 0x400):
        raise OSError("The temporary file is not an ordinary file")
    return _file_identity(details)


def _stream_stage_snapshot(path):
    identity = _ordinary_stage_identity(path)
    details = os.lstat(path)
    if _file_identity(details) != identity:
        raise OSError("The temporary file identity changed")
    return identity, details.st_size, details.st_mtime_ns


class _CheckedBackupWriter:
    def __init__(self, stream):
        self._stream = stream

    def __getattr__(self, name):
        return getattr(self._stream, name)

    def write(self, data):
        count = self._stream.write(data)
        if type(count) is not int or count != len(data):
            raise OSError("The backup write was incomplete")
        return count


def write_verified_stream_exclusive(path, write_stage, verify_stage):
    """Publish a streamed backup after verifying its identified temporary file.

    Callbacks write to the supplied binary stream and verify the closed stage.
    The destination must be new. Only the identified stage is cleaned up.
    """
    target = Path(path)
    _require_local_path(target)
    parent = os.lstat(target.parent)
    if (not stat.S_ISDIR(parent.st_mode)
            or not parent.st_ino
            or getattr(parent, "st_file_attributes", 0) & 0x400):
        raise OSError("The backup directory is not an ordinary directory")
    parent_identity = _file_identity(parent)
    temporary = tempfile.NamedTemporaryFile(
        dir=target.parent, prefix=".shadowplayer-backup-", suffix=".tmp", delete=False,
    )
    stage = Path(temporary.name)
    identity = None
    try:
        identity = _file_identity(os.fstat(temporary.fileno()))
        write_stage(_CheckedBackupWriter(temporary))
        temporary.flush()
        os.fsync(temporary.fileno())
        temporary.close()
        stage_snapshot = _stream_stage_snapshot(stage)
        if stage_snapshot[0] != identity:
            raise OSError("The temporary file identity changed")
        if verify_stage(stage) is not True:
            raise OSError("The backup stage could not be verified")
        if _stream_stage_snapshot(stage) != stage_snapshot:
            raise OSError("The temporary file changed during verification")
        current_parent = os.lstat(target.parent)
        if (not stat.S_ISDIR(current_parent.st_mode)
                or getattr(current_parent, "st_file_attributes", 0) & 0x400
                or _file_identity(current_parent) != parent_identity):
            raise OSError("The backup directory changed")
        if os.name == "nt":
            os.rename(stage, target)
            stage = None
        else:
            os.link(stage, target)
            if _ordinary_stage_identity(stage) != identity:
                raise OSError("The temporary file identity changed")
            stage.unlink()
            stage = None
    finally:
        try:
            if not temporary.closed:
                temporary.close()
        finally:
            if stage is not None and identity is not None:
                try:
                    owned = _ordinary_stage_identity(stage) == identity
                except OSError:
                    owned = False
                if owned:
                    stage.unlink(missing_ok=True)


# Signature: OpenAI-Codex_beta_package
# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore
