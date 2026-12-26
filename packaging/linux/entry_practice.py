"""Frozen Linux entry for the fixed first-party practice child."""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import platform
import re
import struct
import sys


def _regular_file(path: Path, *, limit: int) -> bool:
    try:
        info = path.lstat()
        return (
            path.is_file()
            and not path.is_symlink()
            and not bool(getattr(info, "st_file_attributes", 0) & 0x400)
            and type(info.st_size) is int
            and 0 < info.st_size <= limit
        )
    except (OSError, RuntimeError, ValueError):
        return False


def _regular_directory(path: Path) -> bool:
    try:
        info = path.lstat()
        return (
            path.is_dir()
            and not path.is_symlink()
            and not bool(getattr(info, "st_file_attributes", 0) & 0x400)
        )
    except (OSError, RuntimeError, ValueError):
        return False


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _bundle_paths(*, executable=None, internal_root=None):
    executable = sys.executable if executable is None else executable
    internal_root = getattr(sys, "_MEIPASS", None) if internal_root is None else internal_root
    if not isinstance(internal_root, (str, os.PathLike)):
        return None
    try:
        host = Path(executable).resolve(strict=True)
        internal = Path(internal_root).resolve(strict=True)
        app_root = host.parent
        expected_internal = (app_root / "_internal").resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if (host.name != "ShadowPlayerPractice" or not host.is_file()
            or not _regular_directory(app_root)
            or not _regular_directory(internal)
            or internal != expected_internal):
        return None
    return host, app_root, internal


def _read_commit_marker(internal: Path):
    marker = internal / "shadowplayer_worker" / "assets" / "build-commit.txt"
    if not _regular_file(marker, limit=64) or not _inside(marker, internal):
        return None
    try:
        raw = marker.read_bytes()
    except OSError:
        return None
    if re.fullmatch(rb"[0-9a-f]{40}\n", raw) is None:
        return None
    return raw[:-1].decode("ascii")


def _xlib_is_bundled(importer, internal: Path) -> bool:
    xlib_root = internal / "Xlib"
    init_file = xlib_root / "__init__.py"
    if not _regular_directory(xlib_root) or not _regular_file(init_file, limit=256 * 1024):
        return False
    try:
        module = importer("Xlib")
        module_file = getattr(module, "__file__", None)
        if not isinstance(module_file, str):
            return False
        Path(module_file).resolve(strict=True).relative_to(xlib_root.resolve(strict=True))
        package_path = getattr(module, "__path__", None)
        if package_path is None:
            return False
        return all(
            Path(entry).resolve(strict=True).is_relative_to(xlib_root.resolve(strict=True))
            for entry in package_path
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        return False


def _path_is_bundle_only(internal: Path) -> bool:
    try:
        root = internal.resolve(strict=True)
        for entry in sys.path:
            if not isinstance(entry, str) or not entry:
                return False
            path = Path(entry)
            if not path.is_absolute():
                return False
            path.resolve(strict=False).relative_to(root)
    except (OSError, RuntimeError, TypeError, ValueError):
        return False
    return True


def _runtime_self_check(*, importer=None, platform_name=None, pointer_bytes=None,
                        frozen=None, executable=None, internal_root=None, version_info=None):
    importer = importlib.import_module if importer is None else importer
    platform_name = sys.platform if platform_name is None else platform_name
    pointer_bytes = struct.calcsize("P") if pointer_bytes is None else pointer_bytes
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    version_info = sys.version_info if version_info is None else version_info
    if (platform_name != "linux" or platform.machine().casefold() not in ("x86_64", "amd64")
            or pointer_bytes != 8 or not frozen or tuple(version_info[:3]) != (3, 14, 11)):
        return None
    try:
        paths = _bundle_paths(executable=executable, internal_root=internal_root)
        if paths is None:
            return None
        host, app_root, internal = paths
        if not _regular_file(app_root / "ShadowPlayer", limit=512 * 1024 * 1024):
            return None
        if not _path_is_bundle_only(internal) or not _xlib_is_bundled(importer, internal):
            return None
        commit = _read_commit_marker(internal)
        if commit is None:
            return None
        target = importer("shadowplayer_worker.practice.practice_target")
        image = importer("PIL.Image")
        importer("PIL._imaging")
        if not callable(getattr(target, "_main", None)):
            return None
        if target.practice_child_command() != (str(host), "--practice-child"):
            return None
        synthetic = image.new("RGB", (1, 1), (0, 0, 0))
        if synthetic.size != (1, 1):
            return None
        return commit
    except Exception:
        return None


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments in (["--check"], ["--self-check"]):
        try:
            commit = _runtime_self_check()
        except Exception:
            commit = None
        if commit is None:
            sys.stderr.write("ShadowPlayer Practice Linux self-check failed.\n")
            return 2
        result = {
            "schema": 1,
            "app": "ShadowPlayerPractice",
            "commit": commit,
            "child": True,
        }
        sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
        return 0
    if arguments != ["--practice-child"]:
        sys.stderr.write("ShadowPlayerPractice requires its fixed child argument.\n")
        return 2
    from shadowplayer_worker.practice.practice_target import _main

    return _main(["--practice-child"])


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_linux_packaging
