"""Frozen GUI entry with a side-effect-free self-check."""

from __future__ import annotations

import importlib
from pathlib import Path
import re
import sqlite3
import struct
import sys
import zipfile


def _regular_file(path: Path, *, limit: int) -> bool:
    try:
        info = path.lstat()
        attributes = getattr(info, "st_file_attributes", 0)
        return (path.is_file() and not path.is_symlink()
                and not bool(attributes & 0x400)
                and 0 < info.st_size <= limit)
    except OSError:
        return False


def _regular_directory(path: Path) -> bool:
    try:
        info = path.lstat()
        attributes = getattr(info, "st_file_attributes", 0)
        return path.is_dir() and not path.is_symlink() and not bool(attributes & 0x400)
    except OSError:
        return False


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _archive_has_bounded_file(archive_path: Path, member_name: str, *, limit: int) -> bool:
    if not _regular_file(archive_path, limit=512 * 1024 * 1024):
        return False
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = [item for item in archive.infolist() if item.filename == member_name]
            if len(members) != 1:
                return False
            member = members[0]
            if member.is_dir() or not 0 < member.file_size <= limit:
                return False
            with archive.open(member) as stream:
                content = stream.read(limit + 1)
                return len(content) == member.file_size and stream.read(1) == b""
    except (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile):
        return False


def _runtime_self_check(
    *,
    import_module=None,
    platform_name=None,
    pointer_bytes=None,
    frozen=None,
    executable=None,
    internal_root=None,
    version_info=None,
) -> bool:
    """Check installed runtime files without opening a Tk window or user data."""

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
        host = Path(executable).resolve(strict=True)
        bundle_root = host.parent
        internal = Path(internal_root).resolve(strict=True)
        expected_internal = (bundle_root / "_internal").resolve(strict=True)
        if (host.name.casefold() != "shadowplayer.exe" or not host.is_file()
                or internal != expected_internal or not internal.is_dir()):
            return False
        child = bundle_root / "ShadowPlayerPractice.exe"
        if not _regular_file(child, limit=512 * 1024 * 1024):
            return False
        if not _regular_file(bundle_root / "LICENSE", limit=2 * 1024 * 1024):
            return False
        commit_file = internal / "shadowplayer_worker" / "assets" / "build-commit.txt"
        if not _regular_file(commit_file, limit=64) or not _within(commit_file, internal):
            return False
        if not re.fullmatch(rb"[0-9a-f]{40}\n", commit_file.read_bytes()):
            return False
        notices = bundle_root / "ThirdPartyNotices"
        if not _regular_directory(notices):
            return False
        try:
            notice_files = sorted(notices.iterdir(), key=lambda item: item.name.casefold())
        except OSError:
            return False
        if not notice_files or len(notice_files) > 32:
            return False
        notice_names = {item.name.casefold() for item in notice_files}
        required_notice_tokens = (
            "readme.txt", "python-license", "tcl-9.0.5-license.terms",
            "tk-9.0.5-license.terms", "pillow-notice", "pyinstaller-notice",
        )
        if any(not any(token in name for name in notice_names)
               for token in required_notice_tokens):
            return False
        total_notice_size = 0
        for notice in notice_files:
            if not _regular_file(notice, limit=2 * 1024 * 1024):
                return False
            total_notice_size += notice.stat().st_size
            if total_notice_size > 8 * 1024 * 1024:
                return False
            notice.read_bytes()
        if not any(path.is_file() and path.name.casefold().startswith("python314")
                   and path.suffix.casefold() == ".dll" for path in internal.iterdir()):
            return False
        for runtime_name in ("tcl90.dll", "tcl9tk90.dll", "_tkinter.pyd"):
            if not _regular_file(internal / runtime_name, limit=512 * 1024 * 1024):
                return False
    except (OSError, RuntimeError, ValueError):
        return False

    required_modules = (
        "shadowplayer_worker.app.scope_preview",
        "shadowplayer_worker.app.learning_database_ui",
        "shadowplayer_worker.app.learning_workspace_ui",
        "shadowplayer_worker.learning.learning_comparison",
        "shadowplayer_worker.learning.learning_package",
        "shadowplayer_worker.workspace.learning_workspace_store",
        "shadowplayer_worker.providers.historical_review",
        "shadowplayer_worker.providers.ai_assist",
        "shadowplayer_worker.providers.ai_request_preview",
        "shadowplayer_worker.providers.ollama_local",
        "shadowplayer_worker.practice.practice_host",
        "shadowplayer_worker.practice.practice_target",
        "PIL.Image",
        "PIL.ImageTk",
        "PIL._imaging",
        "tkinter",
        "tkinter.ttk",
        "tkinter.filedialog",
        "tkinter.font",
        "tkinter.messagebox",
        "tkinter.simpledialog",
        "_tkinter",
    )
    try:
        modules = {name: importer(name) for name in required_modules}
        scope_module = modules["shadowplayer_worker.app.scope_preview"]
        host_module = modules["shadowplayer_worker.practice.practice_host"]
        target_module = modules["shadowplayer_worker.practice.practice_target"]
        if (not callable(getattr(scope_module, "main", None))
                or not callable(getattr(host_module, "PracticeHost", None))
                or not callable(getattr(target_module, "practice_child_command", None))):
            return False
        connection = sqlite3.connect(":memory:")
        try:
            if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
                return False
        finally:
            connection.close()

        tcl_module = modules["_tkinter"]
        if (getattr(tcl_module, "TCL_VERSION", None) != "9.0"
                or getattr(tcl_module, "TK_VERSION", None) != "9.0"):
            return False
        interpreter = modules["tkinter"].Tcl()
        patchlevel = interpreter.eval("info patchlevel")
        tcl_library = interpreter.eval("info library")
        if (patchlevel != "9.0.5"
                or tcl_library != "//zipfs:/lib/tcl/tcl_library"):
            return False
        init_script = f"{tcl_library}/init.tcl"
        init_exists = interpreter.call("file", "exists", init_script)
        init_size = interpreter.call("file", "size", init_script)
        if (int(init_exists) != 1 or not 0 < int(init_size) <= 2 * 1024 * 1024
                or not _archive_has_bounded_file(
                    internal / "tcl9tk90.dll", "tk_library/tk.tcl",
                    limit=2 * 1024 * 1024,
                )):
            return False

        package_root = Path(scope_module.__file__).resolve().parents[1]
        icon_root = package_root / "assets"
        if not _within(icon_root, internal):
            return False
        image_module = modules["PIL.Image"]
        for icon_name in ("shadowplayer-app-icon.png", "shadowplayer-app-icon.ico"):
            icon_path = icon_root / icon_name
            if not _regular_file(icon_path, limit=2 * 1024 * 1024):
                return False
            with image_module.open(icon_path) as image:
                if image.width <= 0 or image.height <= 0:
                    return False
                image.load()
    except Exception:
        return False
    return True


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments in (["--check"], ["--self-check"]):
        return 0 if _runtime_self_check() else 2
    if arguments:
        return 2

    from shadowplayer_worker.app.scope_preview import main as launch_app

    launch_app([])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex
