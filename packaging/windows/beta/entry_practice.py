"""Frozen console entry for the fixed first-party practice child."""

from __future__ import annotations

import importlib
from pathlib import Path
import struct
import sys


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments in (["--check"], ["--self-check"]):
        return 0 if _child_runtime_self_check() else 2
    if arguments != ["--practice-child"]:
        return 2

    from shadowplayer_worker.practice.practice_target import _main

    return _main(["--practice-child"])


def _child_runtime_self_check(
    *,
    import_module=None,
    platform_name=None,
    pointer_bytes=None,
    frozen=None,
    executable=None,
    internal_root=None,
    version_info=None,
) -> bool:
    """Check the frozen child runtime without opening a practice window."""

    importer = importlib.import_module if import_module is None else import_module
    platform_name = sys.platform if platform_name is None else platform_name
    pointer_bytes = struct.calcsize("P") if pointer_bytes is None else pointer_bytes
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    executable = sys.executable if executable is None else executable
    internal_root = getattr(sys, "_MEIPASS", None) if internal_root is None else internal_root
    version_info = sys.version_info if version_info is None else version_info
    if (platform_name != "win32" or pointer_bytes != 8 or not frozen
            or tuple(version_info[:3]) != (3, 14, 11) or not internal_root):
        return False
    try:
        child = Path(executable).resolve(strict=True)
        internal = Path(internal_root).resolve(strict=True)
        if (child.name.casefold() != "shadowplayerpractice.exe" or not child.is_file()
                or internal != (child.parent / "_internal").resolve(strict=True)):
            return False
        target = importer("shadowplayer_worker.practice.practice_target")
        importer("PIL.Image")
        importer("PIL._imaging")
        return (callable(getattr(target, "_main", None))
                and target.practice_child_command() == (str(child), "--practice-child"))
    except Exception:
        return False


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex
