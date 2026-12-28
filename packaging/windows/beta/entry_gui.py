# OpenAI-Codex_SourceCode01_native111_windows_pack
"""Console engine entry with a side-effect-free offline self-check."""

from __future__ import annotations

import hashlib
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


def _display_api_ready(choices_module, language_module) -> bool:
    """Check the display-choice API contract without invoking UI behavior."""
    return (
        callable(getattr(choices_module, "bind_display_choices", None))
        and getattr(choices_module, "display_language", None) is language_module
        and all(
            callable(getattr(language_module, name, None))
            for name in ("current", "selection_serial", "text")
        )
    )


def _learning_project_roundtrip_self_check() -> bool:
    """Validate synthetic numeric learning and package APIs entirely in memory."""
    try:
        from shadowplayer_worker.learning import learning_package
        from shadowplayer_worker.learning.learning_review import (
            append_reviewed_ai_example,
            examples_from_rows,
        )
        from shadowplayer_worker.learning.play_style import PlayStyle

        if not all(callable(getattr(learning_package, name, None)) for name in (
                "prepare_package_preview", "prepare_review_provenance_preview",
                "load_learning_project_bytes")):
            return False

        policy = PlayStyle()
        timestamp = 0.0
        for dx, action in ((-60.0, -1), (0.0, 0), (60.0, 1)):
            for _ in range(4):
                row = (timestamp, dx, 60.0, action)
                policy.record(*row)
                timestamp += 0.25
        reviewed_ai_row = (timestamp, 60.0, 60.0, 1)
        policy.record(*reviewed_ai_row)
        if policy.sample_count != 13 or not policy.train():
            return False

        recorded = policy.recorded_samples()
        trained = policy.trained_samples()
        if len(recorded) != 13 or recorded != trained:
            return False
        examples = examples_from_rows(
            trained[:12], "manual_keyboard", round_completed=True,
        )
        examples = append_reviewed_ai_example(
            examples, trained[12], ai_mode="local",
        )
        sample_sources = tuple(example.source_category for example in examples)
        expected_sources = ("manual_keyboard",) * 12 + ("reviewed_ai_annotation",)
        if len(examples) != 13 or sample_sources != expected_sources:
            return False

        base_preview = learning_package.prepare_package_preview(
            policy,
            source_category="mixed",
            consent_scope="this_local_export_only",
            sample_sources=sample_sources,
            temporal_indices=(),
        )
        base_data = base_preview.data
        if (type(base_preview) is not learning_package.PackagePreview
                or type(base_data) is not bytes
                or base_preview.size_bytes != len(base_data)
                or base_preview.sha256 != hashlib.sha256(base_data).hexdigest()
                or base_preview.manifest.get("version") != 5):
            return False
        base_loaded = learning_package.load_learning_project_bytes(base_data)
        if (type(base_loaded) is not learning_package.LearningPackage
                or base_loaded.package_version != 5
                or base_loaded.review_provenance is not None
                or base_loaded.review_base_version is not None
                or base_loaded.sample_count != 13
                or base_loaded.sample_sources != expected_sources
                or base_loaded.model.recorded_samples() != recorded
                or base_loaded.model.trained_samples() != trained):
            return False

        preview = learning_package.prepare_review_provenance_preview(
            base_preview, examples,
        )
        data = preview.data
        if (type(preview) is not learning_package.PackagePreview
                or type(data) is not bytes
                or not 0 < len(data) <= learning_package.LEARNING_BUNDLE_LIMIT
                or preview.size_bytes != len(data)
                or preview.sha256 != hashlib.sha256(data).hexdigest()
                or preview.manifest.get("version") != 8):
            return False
        loaded = learning_package.load_learning_project_bytes(data)
        if type(loaded) is not learning_package.LearningPackage:
            return False
        expected_provenance = ((True, None),) * 12 + ((None, "local"),)
        if (loaded.package_version != 8 or loaded.review_base_version != 5
                or loaded.source_category != "mixed"
                or loaded.consent_scope != "this_local_export_only"
                or loaded.sample_count != 13 or loaded.sample_sources != expected_sources
                or loaded.review_provenance != expected_provenance
                or loaded.model.recorded_samples() != recorded
                or loaded.model.trained_samples() != trained):
            return False

        for dx, expected_action in ((-60.0, -1), (0.0, 0), (60.0, 1)):
            before = policy.predict_supported_with_reason(dx, 60.0)
            base_after = base_loaded.model.predict_supported_with_reason(dx, 60.0)
            after = loaded.model.predict_supported_with_reason(dx, 60.0)
            if (type(before[0]) is not int or before != (expected_action, "supported")
                    or type(base_after[0]) is not int or base_after != before
                    or type(after[0]) is not int or after != before):
                return False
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
        if (host.name.casefold() != "shadowplayerengine.exe" or not host.is_file()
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
        if ("shadowplayer-native-notices.txt" not in notice_names
                or any(not any(token in name for name in notice_names)
                       for token in required_notice_tokens)):
            return False
        total_notice_size = 0
        for notice in notice_files:
            if notice.name == "shadowplayer-native-notices.txt":
                if not _regular_file(notice, limit=32 * 1024 * 1024):
                    return False
                raw = notice.read_bytes()
                if (not raw.startswith("ShadowPlayer native desktop — third-party technical notices\n".encode("utf-8"))
                        or not raw.endswith(b"\n") or raw.endswith((b" \n", b"\t\n", b"\n\n"))
                        or b"\r" in raw or b"\0" in raw
                        or b"Selected Slint licensing reference: LicenseRef-Slint-Royalty-free-2.0\n" not in raw):
                    return False
                raw.decode("utf-8", errors="strict")
                continue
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
        "shadowplayer_worker.app.native_engine",
        "shadowplayer_worker.app.native_profile",
        "shadowplayer_worker.app.native_workspace",
        "shadowplayer_worker.app.native_monitor",
        "shadowplayer_worker.app.native_direction",  # OpenAI-Codex_PackDirection
        "shadowplayer_worker.app.native_visual",  # OpenAI-Codex_VisualEntry
        "shadowplayer_worker.app.native_devices",
        "shadowplayer_worker.app.native_update",
        "shadowplayer_worker.app.upgrade_reset",
        "shadowplayer_worker.app.scope_preview",
        "shadowplayer_worker.app.display_language",
        "shadowplayer_worker.app.display_language_ui",
        "shadowplayer_worker.app.display_choices",
        "shadowplayer_worker.app.locale_shell",
        "shadowplayer_worker.app.locale_monitor",
        "shadowplayer_worker.app.locale_teaching",
        "shadowplayer_worker.app.locale_models",
        "shadowplayer_worker.app.locale_learning",
        "shadowplayer_worker.app.locale_notice",
        "shadowplayer_worker.app.locale_practice",
        "shadowplayer_worker.app.locale_workspace",
        "shadowplayer_worker.app.locale_feedback",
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
        native_contract = {
            "native_engine": "run_engine", "native_profile": "NativeProfile",
            "native_workspace": "NativeWorkspace", "native_monitor": "NativeMonitor",
            "native_direction": "dispatch_direction",
            "native_visual": "NativeVisual",
            "native_devices": "NativeDevices", "native_update": "NativeUpdate",
        }
        if any(not callable(getattr(modules[f"shadowplayer_worker.app.{name}"], member, None))
               for name, member in native_contract.items()):
            return False
        scope_module = modules["shadowplayer_worker.app.scope_preview"]
        language_module = modules["shadowplayer_worker.app.display_language"]
        choices_module = modules["shadowplayer_worker.app.display_choices"]
        host_module = modules["shadowplayer_worker.practice.practice_host"]
        target_module = modules["shadowplayer_worker.practice.practice_target"]
        if (not callable(getattr(scope_module, "main", None))
                or not callable(getattr(host_module, "PracticeHost", None))
                or not callable(getattr(target_module, "practice_child_command", None))
                or not _display_api_ready(choices_module, language_module)):
            return False
        language_codes = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")
        language_names = getattr(language_module, "LANGUAGE_NAMES", None)
        language_text = getattr(language_module, "text", None)
        if (type(language_names) is not dict or len(language_names) != len(language_codes)
                or set(language_names) != set(language_codes) or not callable(language_text)):
            return False
        expected_learning_labels = (
            "Learning data", "Learning data", "學習資料", "學習資料", "学习数据",
        )
        actual_learning_labels = tuple(
            language_text("Learning data", language_code) for language_code in language_codes
        )
        if actual_learning_labels != expected_learning_labels:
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
        app_root = (package_root / "app").resolve(strict=False)
        for module_name in (
            "display_language", "display_language_ui", "display_choices", "locale_shell", "locale_monitor",
            "locale_teaching", "locale_models", "locale_learning", "locale_notice",
            "locale_practice", "locale_workspace", "locale_feedback",
        ):
            module = modules[f"shadowplayer_worker.app.{module_name}"]
            module_file = getattr(module, "__file__", None)
            if not isinstance(module_file, str):
                return False
            module_path = Path(module_file).resolve(strict=False)
            if (module_path.stem.casefold() != module_name.casefold()
                    or module_path.suffix.casefold() not in (".py", ".pyc")
                    or module_path.parent != app_root):
                return False
            try:
                module_path.relative_to(internal)
            except (OSError, RuntimeError, ValueError):
                return False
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

        if _learning_project_roundtrip_self_check() is not True:
            return False
        # OpenAI-Codex_SourceCode04: run the shared in-memory probe only after the existing checks.
        visual_package_check = importer("shadowplayer_worker.learning.visual_package_check")
        if visual_package_check.visual_bundle_ready() is not True:
            return False
        return _native_grid_is_ready(importer)
    except Exception:
        return False


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments in (["--check"], ["--self-check"]):
        return 0 if _runtime_self_check() else 2
    if arguments == ["--native-engine"]:
        try:
            from shadowplayer_worker.app.native_engine import run_engine
        except (ImportError, AttributeError):
            return 2
        return run_engine()
    # The console helper never starts the legacy Tk interface.
    return 2


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex


# OpenAI-Codex_SourceCode01
# Signature: OpenAI-Codex_SourceCode04
