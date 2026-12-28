"""Frozen Linux GUI entry with a silent, offline self-check."""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import platform
import re
import struct
import sys
import tempfile


LANGUAGE_CODES = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")
EXPECTED_LEARNING_LABELS = (
    "Learning data", "Learning data", "學習資料", "學習資料", "学习数据",
)
MAX_NOTICE_FILE_BYTES = 2 * 1024 * 1024
MAX_NOTICE_TOTAL_BYTES = 8 * 1024 * 1024
# OpenAI-Codex_LinuxNoticeN: match the ordinary notice count accepted by the package builder.
MAX_NOTICE_FILES = 64
MAX_NATIVE_NOTICE_BYTES = 32 * 1024 * 1024
NATIVE_NOTICE_NAME = "shadowplayer-native-notices.txt"
# OpenAI-Codex_LinuxPack
NATIVE_ENGINE_MODULES = (
    "shadowplayer_worker.app.native_engine",
    "shadowplayer_worker.app.native_profile",
    "shadowplayer_worker.app.native_workspace",
    "shadowplayer_worker.app.native_monitor",
    "shadowplayer_worker.app.native_direction",  # OpenAI-Codex_PackDirection
    "shadowplayer_worker.app.native_visual",  # OpenAI-Codex_VisualEntry
    "shadowplayer_worker.app.native_devices",
    "shadowplayer_worker.app.native_update",
    "shadowplayer_worker.app.upgrade_reset",
)
NATIVE_NOTICE_HEADER = "ShadowPlayer native desktop — third-party technical notices\n"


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
    if (host.name != "ShadowPlayerEngine" or not host.is_file()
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


def _notice_is_ready(app_root: Path) -> bool:
    license_path = app_root / "LICENSE"
    notices = app_root / "ThirdPartyNotices"
    if (not _regular_file(license_path, limit=2 * 1024 * 1024)
            or not _inside(license_path, app_root)
            or not _regular_directory(notices)
            or not _inside(notices, app_root)):
        return False
    try:
        items = sorted(notices.iterdir(), key=lambda item: item.name.casefold())
    except OSError:
        return False
    # OpenAI-Codex_LinuxPack: the generated Rust notice has its own bounded allowance.
    ordinary = [item for item in items if item.name != NATIVE_NOTICE_NAME]
    if not ordinary or len(ordinary) > MAX_NOTICE_FILES:
        return False
    names = set()
    total = 0
    for item in items:
        native = item.name == NATIVE_NOTICE_NAME
        limit = MAX_NATIVE_NOTICE_BYTES if native else MAX_NOTICE_FILE_BYTES
        if not _regular_file(item, limit=limit) or not _inside(item, notices):
            return False
        try:
            content = item.read_bytes()
            info = item.stat()
            if native:
                decoded = content.decode("utf-8")
                if (not decoded.startswith(NATIVE_NOTICE_HEADER) or not decoded.endswith("\n")
                        or "\0" in decoded or "\r" in decoded
                        or any(line.endswith((" ", "\t")) for line in decoded.splitlines())):
                    return False
        except (OSError, UnicodeError):
            return False
        if len(content) != info.st_size:
            return False
        if not native:
            total += len(content)
            if total > MAX_NOTICE_TOTAL_BYTES:
                return False
        names.add(item.name.casefold())
    required_tokens = (
        "readme.txt", "python-license", "tcl-", "tk-", "pillow-",
        "pyinstaller-", "python-xlib-", "six-",
    )
    return (NATIVE_NOTICE_NAME in names
            and all(any(token in name for name in names) for token in required_tokens))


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


def _language_api_is_ready(importer) -> bool:
    try:
        language = importer("shadowplayer_worker.app.display_language")
        choices = importer("shadowplayer_worker.app.display_choices")
        names = getattr(language, "LANGUAGE_NAMES", None)
        translate = getattr(language, "text", None)
        if (type(names) is not dict or set(names) != set(LANGUAGE_CODES)
                or not callable(translate)
                or not callable(getattr(choices, "bind_display_choices", None))
                or getattr(choices, "display_language", None) is not language):
            return False
        return tuple(translate("Learning data", code) for code in LANGUAGE_CODES) \
            == EXPECTED_LEARNING_LABELS
    except Exception:
        return False


def _workspace_api_is_ready(importer) -> bool:
    try:
        workspace = importer("shadowplayer_worker.workspace.learning_workspace")
        store = importer("shadowplayer_worker.workspace.learning_workspace_store")
        required = (
            "create_file", "open_document", "resolve_in_root", "validate_document_text",
        )
        if any(not callable(getattr(workspace, name, None)) for name in required):
            return False
        if (type(getattr(store, "DATABASE_SCHEMA_VERSION", None)) is not int
                or store.DATABASE_SCHEMA_VERSION < 1
                or not callable(getattr(store, "open_database", None))):
            return False
        with tempfile.TemporaryDirectory(prefix="shadowplayer-offline-check-") as raw_root:
            root = Path(raw_root).resolve(strict=True)
            source = workspace.create_file(root, root, "offline-check.json", '{"schema":1}')
            document = workspace.open_document(root, source)
            if (document.text != '{"schema":1}'
                    or workspace.validate_document_text(document.text, ".json") != ()
                    or workspace.resolve_in_root(root, source) != source.resolve(strict=True)):
                return False
            try:
                workspace.resolve_in_root(root, root.parent / "outside-self-check.json")
            except workspace.WorkspaceError:
                pass
            else:
                return False
        return True
    except Exception:
        return False


def _icon_is_ready(importer, internal: Path) -> bool:
    icon = internal / "shadowplayer_worker" / "assets" / "shadowplayer-app-icon.png"
    if not _regular_file(icon, limit=2 * 1024 * 1024) or not _inside(icon, internal):
        return False
    try:
        image = importer("PIL.Image")
        with image.open(icon) as decoded:
            decoded.verify()
        return True
    except Exception:
        return False


def _native_grid_is_ready(importer=None):
    # OpenAI-Codex_SourceCode03: never substitute the Python path for a frozen probe.
    importer = importlib.import_module if importer is None else importer
    try:
        module = importer("shadowplayer_worker.perception.frame_grid_native")
        return module.native_self_check() is True
    except Exception:
        return False


def _native_engine_is_ready(importer) -> bool:
    # OpenAI-Codex_LinuxPack: dynamic native-engine imports must survive freezing.
    try:
        modules = {name: importer(name) for name in NATIVE_ENGINE_MODULES}
        return (callable(getattr(modules["shadowplayer_worker.app.native_engine"], "run_engine", None))
                and callable(getattr(modules["shadowplayer_worker.app.native_visual"], "NativeVisual", None))
                and callable(getattr(modules["shadowplayer_worker.app.native_direction"], "dispatch_direction", None)))
    except Exception:
        return False


def _run_native_engine():
    module = importlib.import_module("shadowplayer_worker.app.native_engine")
    return module.run_engine()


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
        practice = app_root / "ShadowPlayerPractice"
        desktop = app_root / "ShadowPlayer"
        if (not _regular_file(practice, limit=512 * 1024 * 1024)
                or not _regular_file(desktop, limit=512 * 1024 * 1024)):
            return None
        commit = _read_commit_marker(internal)
        if commit is None:
            return None
        if not _path_is_bundle_only(internal) or not _xlib_is_bundled(importer, internal):
            return None
        if not _notice_is_ready(app_root) or not _icon_is_ready(importer, internal):
            return None
        required_modules = (
            "shadowplayer_worker.app.scope_preview",
            "shadowplayer_worker.practice.practice_host",
            "shadowplayer_worker.practice.practice_target",
            "PIL._imaging",
            "tkinter",
            "_tkinter",
        )
        modules = {name: importer(name) for name in required_modules}
        scope = modules["shadowplayer_worker.app.scope_preview"]
        host_module = modules["shadowplayer_worker.practice.practice_host"]
        target = modules["shadowplayer_worker.practice.practice_target"]
        if (not callable(getattr(scope, "main", None))
                or not callable(getattr(host_module, "PracticeHost", None))
                or not callable(getattr(target, "_main", None))):
            return None
        tkinter = importer("tkinter")
        tcl_module = importer("_tkinter")
        tcl = tkinter.Tcl()
        patchlevel = tcl.eval("info patchlevel")
        if (not isinstance(patchlevel, str)
                or str(tkinter.TclVersion) != str(tcl_module.TCL_VERSION)
                or str(tkinter.TkVersion) != str(tcl_module.TK_VERSION)
                or not patchlevel.startswith(str(tcl_module.TCL_VERSION) + ".")):
            return None
        tcl_library = Path(tcl.eval("info library")).resolve(strict=True)
        tk_library_value = os.environ.get("TK_LIBRARY")
        if not isinstance(tk_library_value, str) or not tk_library_value:
            return None
        tk_library = Path(tk_library_value).resolve(strict=True)
        if (not tcl_library.is_relative_to(internal)
                or not tk_library.is_relative_to(internal)
                or not _regular_file(tcl_library / "init.tcl", limit=2 * 1024 * 1024)
                or not _regular_file(tk_library / "tk.tcl", limit=2 * 1024 * 1024)):
            return None
        if not _language_api_is_ready(importer) or not _workspace_api_is_ready(importer):
            return None
        if not _native_engine_is_ready(importer) or not _native_grid_is_ready(importer):
            return None
        # OpenAI-Codex_SourceCode05: verify the shared in-memory visual bundle after the runtime gates.
        visual_check = importer("shadowplayer_worker.learning.visual_package_check")
        if visual_check.visual_bundle_ready() is not True:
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
            sys.stderr.write("ShadowPlayer Linux self-check failed.\n")
            return 2
        result = {
            "schema": 1,
            "app": "ShadowPlayer",
            "commit": commit,
            "languages": 5,
            "notice": True,
            "workspace": True,
        }
        sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
        return 0
    if arguments == ["--native-engine"]:
        return _run_native_engine()
    if getattr(sys, "frozen", False) and not _native_grid_is_ready():
        sys.stderr.write("ShadowPlayer native frame grid is unavailable.\n")
        return 2
    sys.stderr.write("ShadowPlayer Engine requires --native-engine or --self-check.\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_linux_packaging

# Signature: OpenAI-Codex_LinuxPack
