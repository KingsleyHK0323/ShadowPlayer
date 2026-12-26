"""Write verified counts from a hosted Windows unittest stderr capture.

The caller owns the capture and must preserve the original test exit code.
OpenAI-Codex_SourceCode04
"""

from __future__ import annotations

import argparse
import os
import stat
from pathlib import Path

from metrics import MAX_LOG_BYTES, _parse_unittest_output


def _record_counts(log_path: Path, output_path: Path) -> None:
    log_info = log_path.stat(follow_symlinks=False)
    if not stat.S_ISREG(log_info.st_mode) or not 0 < log_info.st_size <= MAX_LOG_BYTES:
        return
    with log_path.open("rb") as capture:
        if not os.path.samestat(log_info, os.fstat(capture.fileno())):
            return
        raw = capture.read(MAX_LOG_BYTES + 1)
    if len(raw) != log_info.st_size:
        return

    counts, _diagnostic = _parse_unittest_output(raw.decode("utf-8-sig").splitlines())
    if counts is None:
        return
    passed, skipped, failed = counts
    total = passed + skipped + failed
    if not 0 < total <= MAX_LOG_BYTES:
        return

    output_info = output_path.stat(follow_symlinks=False)
    if not stat.S_ISREG(output_info.st_mode) or os.path.samestat(log_info, output_info):
        return
    line = f"verified_counts=total={total} passed={passed} skipped={skipped} failed={failed}\n"
    # GitHub owns this existing per-step file. Append one ASCII line without truncating it.
    fd = os.open(output_path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0))
    try:
        if os.path.samestat(output_info, os.fstat(fd)):
            os.write(fd, line.encode("ascii"))
    finally:
        os.close(fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True, metavar="STDERR_FILE", type=Path)
    args = parser.parse_args(argv)
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        try:
            _record_counts(args.log, Path(output_path))
        except (OSError, ValueError):
            # A missing capture, invalid text or unavailable output leaves the counts unset.
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
