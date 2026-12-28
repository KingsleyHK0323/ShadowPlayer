"""Copy the project and third-party notices into the hosted build payload."""

from __future__ import annotations

import os
from pathlib import Path
import sys


# OpenAI-Codex_SourceCode02
DIST_NAME = "ShadowPlayer_1.1.1_x64"
NOTICE_STAGE_NAME = "ShadowPlayer_1.1.1_x64_notices"
MAX_COPY_BYTES = 2 * 1024 * 1024


class BundleStageError(ValueError):
    """A fixed, non-sensitive staging failure."""


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _copy_exclusive(source: Path, target: Path) -> None:
    if _is_reparse(source) or not source.is_file():
        raise BundleStageError("A required staged file is unavailable.")
    try:
        size = source.stat().st_size
        if not 0 < size <= MAX_COPY_BYTES:
            raise BundleStageError("A required staged file has an invalid size.")
        content = source.read_bytes()
        if len(content) != size:
            raise BundleStageError("A staged file changed while it was copied.")
        with target.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise BundleStageError("The payload already contains a staged file.") from None
    except OSError:
        raise BundleStageError("A required file could not be staged.") from None


def stage_payload(source_root: Path, runner_temp: Path) -> Path:
    source_root = Path(source_root).resolve(strict=True)
    runner_temp = Path(runner_temp).resolve(strict=True)
    payload = runner_temp / "ShadowPlayerDist" / DIST_NAME
    notices_source = runner_temp / NOTICE_STAGE_NAME / "ThirdPartyNotices"
    license_source = source_root / "LICENSE"
    if (_is_reparse(payload) or not payload.is_dir()
            or _is_reparse(notices_source) or not notices_source.is_dir()):
        raise BundleStageError("The bundle payload or notice staging area is unavailable.")
    if _is_reparse(license_source):
        raise BundleStageError("The project license is unavailable.")
    notice_target = payload / "ThirdPartyNotices"
    if notice_target.exists() or notice_target.is_symlink():
        raise BundleStageError("The payload already contains third-party notices.")
    try:
        notice_target.mkdir()
        for source in sorted(notices_source.iterdir(), key=lambda item: item.name):
            if source.name in (".", "..") or Path(source.name).name != source.name:
                raise BundleStageError("The notice staging area has an invalid file name.")
            _copy_exclusive(source, notice_target / source.name)
        _copy_exclusive(license_source, payload / "LICENSE")
    except OSError:
        raise BundleStageError("The project license or notices could not be staged.") from None
    return payload


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments:
        return 2
    runner_temp_value = os.environ.get("RUNNER_TEMP")
    if not runner_temp_value:
        return 2
    source_root = Path(__file__).resolve().parents[3]
    try:
        stage_payload(source_root, Path(runner_temp_value))
    except BundleStageError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_snapshot111_identity
