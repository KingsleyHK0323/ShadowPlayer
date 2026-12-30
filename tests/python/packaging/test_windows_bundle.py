# OpenAI-Codex_SourceCode01_native111_windows_pack
"""Offline tests for the Windows one-folder bundle contract."""

from __future__ import annotations

import ast
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import zipfile


SOURCE_ROOT = Path(__file__).resolve().parents[3]
BETA_DIR = SOURCE_ROOT / "packaging" / "windows" / "beta"
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))
sys.path.insert(0, str(BETA_DIR))

import entry_gui
import entry_practice
from shadowplayer_worker.app import display_choices as app_display_choices
from shadowplayer_worker.app import display_language as app_display_language
import prepare_bundle
import stage_bundle
import validate_bundle


PUBLIC_COMMIT = "a" * 40


def native_pe():
    """A minimal AMD64 PE32+ header for static packaging checks."""
    data = bytearray(256)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<HH", data, 68, 0x8664, 1)
    struct.pack_into("<HHH", data, 84, 112, 0x0002, 0x20B)
    return bytes(data)


def native_notice():
    return ("ShadowPlayer native desktop — third-party technical notices\n"
            "Selected Slint licensing reference: LicenseRef-Slint-Royalty-free-2.0\n\n"
            "slint 1.0.0\nLicense: LicenseRef-Slint-Royalty-free-2.0\n").encode("utf-8")


def native_stage_inputs(runner_temp):
    desktop = runner_temp / "shadowplayer-package-target" / "release" / "shadowplayer-desktop.exe"
    notices = runner_temp / "shadowplayer-native-notices.txt"
    desktop.parent.mkdir(parents=True)
    desktop.write_bytes(native_pe())
    notices.write_bytes(native_notice())
    return {
        "native_desktop": desktop, "native_notices": notices,
        "native_desktop_sha256": hashlib.sha256(desktop.read_bytes()).hexdigest(),
        "native_notices_sha256": hashlib.sha256(notices.read_bytes()).hexdigest(),
    }


class FakeImage:
    def __init__(self, width=16, height=16):
        self.width = width
        self.height = height
        self.loaded = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def load(self):
        self.loaded = True


def fake_gui_bundle(root: Path, *, commit=PUBLIC_COMMIT, notices=True):
    from shadowplayer_worker.learning import visual_package_check

    bundle_root = root / "bundle"
    internal = bundle_root / "_internal"
    assets = internal / "shadowplayer_worker" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    app_root = internal / "shadowplayer_worker" / "app"
    app_root.mkdir(parents=True, exist_ok=True)
    (bundle_root / "ShadowPlayerEngine.exe").write_bytes(b"host")
    (bundle_root / "ShadowPlayerPractice.exe").write_bytes(b"child")
    (bundle_root / "LICENSE").write_bytes(b"project license")
    (internal / "python314.dll").write_bytes(b"python")
    (internal / "_tkinter.pyd").write_bytes(b"tk extension")
    for library_name, member_name, content in (
        ("tcl90.dll", "tcl_library/init.tcl", b"synthetic Tcl init"),
        ("tcl9tk90.dll", "tk_library/tk.tcl", b"synthetic Tk script"),
    ):
        with zipfile.ZipFile(internal / library_name, "w") as archive:
            archive.writestr(member_name, content)
    (assets / "shadowplayer-app-icon.png").write_bytes(b"synthetic png")
    (assets / "shadowplayer-app-icon.ico").write_bytes(b"synthetic ico")
    (assets / "build-commit.txt").write_bytes(commit.encode("ascii") + b"\n")
    if notices:
        notice_dir = bundle_root / "ThirdPartyNotices"
        notice_dir.mkdir()
        for name in (
            "README.txt",
            "Python-LICENSE.txt",
            "Tcl-9.0.5-license.terms",
            "Tk-9.0.5-license.terms",
            "Pillow-Notice-01-LICENSE.md",
            "PyInstaller-Notice-01-LICENSE.md",
        ):
            (notice_dir / name).write_bytes(b"notice")
        (notice_dir / stage_bundle.NATIVE_NOTICE_NAME).write_bytes(native_notice())
    else:
        (bundle_root / "ThirdPartyNotices").mkdir()
    (app_root / "scope_preview.py").write_bytes(b"synthetic scope module")
    scope_module = types.SimpleNamespace(
        __file__=str(app_root / "scope_preview.py"),
        main=lambda _argv=None: None,
    )
    language_codes = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")
    language_labels = {
        "en-GB": "Learning data",
        "en-US": "Learning data",
        "zh-HK": "學習資料",
        "zh-TW": "學習資料",
        "zh-CN": "学习数据",
    }
    language_module = types.SimpleNamespace(
        __file__=str(app_root / "display_language.py"),
        LANGUAGE_NAMES={code: code for code in language_codes},
        current=lambda: "en-US",
        selection_serial=lambda: 0,
        text=lambda key, code: language_labels.get(code, key) if key == "Learning data" else key,
    )
    (app_root / "display_language.py").write_bytes(b"synthetic display language module")
    language_ui_module = types.SimpleNamespace(
        __file__=str(app_root / "display_language_ui.py"),
    )
    (app_root / "display_language_ui.py").write_bytes(b"synthetic display language UI module")
    display_choices_module = types.SimpleNamespace(
        __file__=str(app_root / "display_choices.py"),
        bind_display_choices=lambda *args, **kwargs: None,
        display_language=language_module,
    )
    (app_root / "display_choices.py").write_bytes(b"synthetic display choices module")
    locale_modules = (
        "locale_shell", "locale_monitor", "locale_teaching", "locale_models",
        "locale_learning", "locale_notice", "locale_practice", "locale_workspace", "locale_feedback",
    )
    imported_locale_modules = {}
    for module_name in locale_modules:
        module_path = app_root / f"{module_name}.py"
        module_path.write_bytes(b"synthetic locale module")
        imported_locale_modules[f"shadowplayer_worker.app.{module_name}"] = types.SimpleNamespace(
            __file__=str(module_path),
        )
    host_module = types.SimpleNamespace(PracticeHost=type("PracticeHost", (), {}))
    target_module = types.SimpleNamespace(
        practice_child_command=lambda: (str(bundle_root / "ShadowPlayerPractice.exe"),
                                        "--practice-child"),
    )
    opened = []

    class ImageApi:
        @staticmethod
        def open(path):
            opened.append(Path(path).name)
            return FakeImage()

    class TclInterpreter:
        def __init__(self):
            self.calls = []

        def eval(self, expression):
            self.calls.append(expression)
            if expression == "info patchlevel":
                return "9.0.5"
            if expression == "info library":
                return "//zipfs:/lib/tcl/tcl_library"
            raise AssertionError("unexpected Tcl check")

        def call(self, *arguments):
            self.calls.append(arguments)
            if arguments == ("file", "exists", "//zipfs:/lib/tcl/tcl_library/init.tcl"):
                return 1
            if arguments == ("file", "size", "//zipfs:/lib/tcl/tcl_library/init.tcl"):
                return 128
            raise AssertionError("unexpected Tcl file check")

    interpreter = TclInterpreter()
    modules = {
        "shadowplayer_worker.app.native_engine": types.SimpleNamespace(run_engine=lambda: 0),
        "shadowplayer_worker.app.native_profile": types.SimpleNamespace(NativeProfile=type("NativeProfile", (), {})),
        "shadowplayer_worker.app.native_workspace": types.SimpleNamespace(NativeWorkspace=type("NativeWorkspace", (), {})),
        "shadowplayer_worker.app.native_monitor": types.SimpleNamespace(NativeMonitor=type("NativeMonitor", (), {})),
        "shadowplayer_worker.app.native_direction": types.SimpleNamespace(dispatch_direction=Mock()),
        "shadowplayer_worker.app.native_visual": types.SimpleNamespace(NativeVisual=type("NativeVisual", (), {})),  # OpenAI-Codex_VisualEntry
        "shadowplayer_worker.app.native_devices": types.SimpleNamespace(NativeDevices=type("NativeDevices", (), {})),
        "shadowplayer_worker.app.native_update": types.SimpleNamespace(NativeUpdate=type("NativeUpdate", (), {})),
        "shadowplayer_worker.app.upgrade_reset": types.SimpleNamespace(),
        "shadowplayer_worker.app.scope_preview": scope_module,
        "shadowplayer_worker.app.display_language": language_module,
        "shadowplayer_worker.app.display_language_ui": language_ui_module,
        "shadowplayer_worker.app.display_choices": display_choices_module,
        **imported_locale_modules,
        "shadowplayer_worker.app.learning_database_ui": types.SimpleNamespace(),
        "shadowplayer_worker.app.learning_workspace_ui": types.SimpleNamespace(),
        "shadowplayer_worker.learning.learning_comparison": types.SimpleNamespace(),
        "shadowplayer_worker.learning.learning_package": types.SimpleNamespace(),
        "shadowplayer_worker.learning.visual_package_check": visual_package_check,
        "shadowplayer_worker.perception.frame_grid_native": types.SimpleNamespace(native_self_check=lambda: True),
        "shadowplayer_worker.workspace.learning_workspace_store": types.SimpleNamespace(),
        "shadowplayer_worker.providers.historical_review": types.SimpleNamespace(),
        "shadowplayer_worker.providers.ai_assist": types.SimpleNamespace(),
        "shadowplayer_worker.providers.ai_request_preview": types.SimpleNamespace(),
        "shadowplayer_worker.providers.ollama_local": types.SimpleNamespace(),
        "shadowplayer_worker.practice.practice_host": host_module,
        "shadowplayer_worker.practice.practice_target": target_module,
        "PIL.Image": ImageApi,
        "PIL.ImageTk": types.SimpleNamespace(),
        "PIL._imaging": types.SimpleNamespace(),
        "tkinter": types.SimpleNamespace(Tcl=lambda: interpreter),
        "tkinter.ttk": types.SimpleNamespace(),
        "tkinter.filedialog": types.SimpleNamespace(),
        "tkinter.font": types.SimpleNamespace(),
        "tkinter.messagebox": types.SimpleNamespace(),
        "tkinter.simpledialog": types.SimpleNamespace(),
        "_tkinter": types.SimpleNamespace(TCL_VERSION="9.0", TK_VERSION="9.0"),
    }
    return bundle_root, internal, modules, opened, interpreter


def fake_distributions(root: Path):
    distributions = {}
    for package_name in ("Pillow", "PyInstaller"):
        package_root = root / package_name
        license_path = package_root / "licenses" / "LICENSE.txt"
        license_path.parent.mkdir(parents=True, exist_ok=True)
        license_path.write_text(f"{package_name} license", encoding="utf-8")

        class Distribution:
            files = (Path("licenses") / "LICENSE.txt",)

            def __init__(self, distribution_root, version):
                self.distribution_root = distribution_root
                self.version = version

            def locate_file(self, item):
                return self.distribution_root / Path(str(item))

        version = "6.22.3" if package_name == "PyInstaller" else "12.0.0"
        distributions[package_name] = Distribution(package_root, version)
    return distributions


def make_upstream_license_inputs(runner_temp: Path):
    license_root = runner_temp / prepare_bundle.UPSTREAM_LICENSE_STAGE_NAME
    license_root.mkdir()
    tcl_content = b"synthetic Tcl license"
    tk_content = b"synthetic Tk license"
    (license_root / prepare_bundle.TCL_LICENSE_INPUT).write_bytes(tcl_content)
    (license_root / prepare_bundle.TK_LICENSE_INPUT).write_bytes(tk_content)
    return hashlib.sha256(tcl_content).hexdigest(), hashlib.sha256(tk_content).hexdigest()


def make_validator_payload(root: Path, *, commit=PUBLIC_COMMIT):
    payload = root / "ShadowPlayerDist" / "ShadowPlayer_1.1.1_x64"
    internal = payload / "_internal"
    assets = internal / "shadowplayer_worker" / "assets"
    notices = payload / "ThirdPartyNotices"
    assets.mkdir(parents=True)
    notices.mkdir(parents=True)
    # The shared verifier has its own tests; these bytes exercise bundle orchestration.
    for name in ("ffmpeg.exe", "ffprobe.exe", "build-info.json", "source/ffmpeg-8.0.4.tar.xz"):
        path = payload / "VideoTools" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic video tool")
    (payload / "ShadowPlayer.exe").write_bytes(native_pe())
    (payload / "ShadowPlayerEngine.exe").write_bytes(native_pe())
    (payload / "ShadowPlayerPractice.exe").write_bytes(native_pe())
    (payload / "LICENSE").write_bytes(b"project license")
    (internal / "python314.dll").write_bytes(b"python")
    (internal / "_tkinter.pyd").write_bytes(b"tk extension")
    (internal / "_imaging.cp314-win_amd64.pyd").write_bytes(b"pillow extension")
    (internal / "base_library.zip").write_bytes(b"runtime archive")
    for library_name, member_name in (
        ("tcl90.dll", "tcl_library/init.tcl"),
        ("tcl9tk90.dll", "tk_library/tk.tcl"),
    ):
        with zipfile.ZipFile(internal / library_name, "w") as archive:
            archive.writestr(member_name, b"synthetic runtime script")
    (assets / "shadowplayer-app-icon.ico").write_bytes(b"ico")
    (assets / "shadowplayer-app-icon.png").write_bytes(b"png")
    (assets / "build-commit.txt").write_bytes(commit.encode("ascii") + b"\n")
    for name in (
        "README.txt",
        "Python-LICENSE.txt",
        "Tcl-9.0.5-license.terms",
        "Tk-9.0.5-license.terms",
        "Pillow-Notice-01-LICENSE.txt",
        "PyInstaller-Notice-01-LICENSE.txt",
    ):
        (notices / name).write_bytes(b"notice")
    (notices / stage_bundle.NATIVE_NOTICE_NAME).write_bytes(native_notice())
    return payload


class EntryPointTests(unittest.TestCase):
    def test_gui_checks_run_the_real_check_and_remain_silent(self):
        output = []
        with patch.object(entry_gui, "_runtime_self_check", side_effect=lambda: output.append("run") or True):
            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(entry_gui.main(["--check"]), 0)
                self.assertEqual(entry_gui.main(["--self-check"]), 0)
            self.assertEqual(output, ["run", "run"])
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(stderr.getvalue(), "")

    def test_gui_check_fails_closed_and_unknown_arguments_do_not_import_ui(self):
        with patch.object(entry_gui, "_runtime_self_check", return_value=False):
            self.assertEqual(entry_gui.main(["--self-check"]), 2)
        with patch.object(entry_gui, "_runtime_self_check") as check:
            self.assertEqual(entry_gui.main(["--unexpected"]), 2)
            check.assert_not_called()

    def test_engine_requires_explicit_mode_and_never_opens_tk(self):
        calls = []
        engine = types.SimpleNamespace(run_engine=lambda: calls.append("engine") or 7)
        legacy = types.SimpleNamespace(main=lambda _args: self.fail("legacy UI launched"))
        with patch.dict(sys.modules, {"shadowplayer_worker.app.native_engine": engine,
                                      "shadowplayer_worker.app.scope_preview": legacy}):
            self.assertEqual(entry_gui.main([]), 2)
            self.assertEqual(entry_gui.main(["--native-engine", "extra"]), 2)
            self.assertEqual(entry_gui.main(["--native-engine"]), 7)
        self.assertEqual(calls, ["engine"])

    def test_child_entry_rejects_other_arguments_and_dispatches_only_fixed_flag(self):
        calls = []
        module = types.SimpleNamespace(_main=lambda args: calls.append(args) or 7)
        with patch.dict(sys.modules, {"shadowplayer_worker.practice.practice_target": module}):
            self.assertEqual(entry_practice.main(["other.py"]), 2)
            self.assertEqual(entry_practice.main(["--practice-child"]), 7)
        self.assertEqual(calls, [["--practice-child"]])

    def test_child_self_check_is_silent_and_invalid_runtime_fails(self):
        with patch.object(entry_practice, "_child_runtime_self_check", return_value=True):
            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(entry_practice.main(["--self-check"]), 0)
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(stderr.getvalue(), "")
        with patch.object(entry_practice, "_child_runtime_self_check", return_value=False):
            self.assertEqual(entry_practice.main(["--check"]), 2)

    def test_display_api_ready_accepts_the_real_module_pair(self):
        self.assertIs(app_display_choices.display_language, app_display_language)
        self.assertIs(
            entry_gui._display_api_ready(app_display_choices, app_display_language),
            True,
        )

    def test_display_api_ready_rejects_old_identity_and_missing_callables(self):
        legacy_choices = types.SimpleNamespace(
            bind_display_choices=lambda *args, **kwargs: None,
            display_language=lambda *args, **kwargs: None,
            selection_serial=lambda: 0,
        )
        self.assertIs(
            entry_gui._display_api_ready(legacy_choices, app_display_language),
            False,
        )

        other_language = types.SimpleNamespace(
            current=lambda: "en-US",
            selection_serial=lambda: 0,
            text=lambda value, code=None: value,
        )
        mismatched_choices = types.SimpleNamespace(
            bind_display_choices=lambda *args, **kwargs: None,
            display_language=other_language,
        )
        self.assertIs(
            entry_gui._display_api_ready(mismatched_choices, app_display_language),
            False,
        )

        missing_binding = types.SimpleNamespace(
            bind_display_choices=None,
            display_language=app_display_language,
        )
        self.assertIs(
            entry_gui._display_api_ready(missing_binding, app_display_language),
            False,
        )

        for api_name in ("current", "selection_serial", "text"):
            with self.subTest(missing_language_api=api_name):
                language = types.SimpleNamespace(
                    current=lambda: "en-US",
                    selection_serial=lambda: 0,
                    text=lambda value, code=None: value,
                )
                setattr(language, api_name, None)
                choices = types.SimpleNamespace(
                    bind_display_choices=lambda *args, **kwargs: None,
                    display_language=language,
                )
                self.assertIs(entry_gui._display_api_ready(choices, language), False)

    def test_gui_learning_project_roundtrip_checks_v8_provenance_and_predictions(self):
        self.assertIs(entry_gui._learning_project_roundtrip_self_check(), True)

    def test_gui_learning_project_roundtrip_fails_closed_when_loader_is_missing(self):
        from shadowplayer_worker.learning import learning_package

        with patch.object(learning_package, "load_learning_project_bytes", None):
            self.assertIs(entry_gui._learning_project_roundtrip_self_check(), False)

    def test_gui_learning_project_roundtrip_rejects_unvalidated_loaded_project(self):
        from shadowplayer_worker.learning import learning_package

        with patch.object(learning_package, "load_learning_project_bytes", return_value=object()):
            self.assertIs(entry_gui._learning_project_roundtrip_self_check(), False)

    def test_engine_runtime_check_requires_each_native_module_contract(self):
        for name in ("native_engine", "native_profile", "native_workspace", "native_monitor",
                     "native_direction", "native_visual", "native_devices", "native_update", "upgrade_reset"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
                key = "shadowplayer_worker.app." + name
                del modules[key]
                self.assertFalse(entry_gui._runtime_self_check(
                    import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                    frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                    internal_root=str(internal), version_info=(3, 14, 11),
                ))

    # OpenAI-Codex_PackDirection: Inspect the callable without sending input.
    def test_direction_entry_must_be_callable_without_being_invoked(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            key = "shadowplayer_worker.app.native_direction"
            dispatch = Mock(side_effect=AssertionError("direction dispatch must not run"))
            for name, module in (
                ("missing", None),
                ("absent entry", types.SimpleNamespace()),
                ("non-callable", types.SimpleNamespace(dispatch_direction=True)),
                ("callable", types.SimpleNamespace(dispatch_direction=dispatch)),
            ):
                with self.subTest(name=name):
                    if module is None:
                        modules.pop(key, None)
                    else:
                        modules[key] = module
                    actual = entry_gui._runtime_self_check(
                        import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                        frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                        internal_root=str(internal), version_info=(3, 14, 11),
                    )
                    self.assertIs(actual, name == "callable")
                    dispatch.assert_not_called()

    def test_visual_module_requires_its_entry_point(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules["shadowplayer_worker.app.native_visual"] = types.SimpleNamespace(NativeVisual=None)
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

    def test_gui_runtime_check_covers_frozen_modules_assets_sqlite_and_tcl_without_tk(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, opened, interpreter = fake_gui_bundle(Path(temporary))
            visual_package_check = modules["shadowplayer_worker.learning.visual_package_check"]
            with (
                patch.object(
                    entry_gui,
                    "_learning_project_roundtrip_self_check",
                    wraps=entry_gui._learning_project_roundtrip_self_check,
                ) as learning_roundtrip,
                patch.object(
                    visual_package_check,
                    "visual_bundle_ready",
                    wraps=visual_package_check.visual_bundle_ready,
                ) as visual_roundtrip,
            ):
                actual = entry_gui._runtime_self_check(
                    import_module=modules.__getitem__,
                    platform_name="win32",
                    pointer_bytes=8,
                    frozen=True,
                    executable=str(bundle / "ShadowPlayerEngine.exe"),
                    internal_root=str(internal),
                    version_info=(3, 14, 11),
                )
                learning_roundtrip.assert_called_once_with()
                visual_roundtrip.assert_called_once_with()
            self.assertTrue(actual)
            self.assertEqual(opened, ["shadowplayer-app-icon.png", "shadowplayer-app-icon.ico"])
            self.assertEqual(interpreter.calls, [
                "info patchlevel", "info library",
                ("file", "exists", "//zipfs:/lib/tcl/tcl_library/init.tcl"),
                ("file", "size", "//zipfs:/lib/tcl/tcl_library/init.tcl"),
            ])

    # OpenAI-Codex_SourceCode04: keep numeric and visual checks independently fail-closed.
    def test_gui_runtime_check_requires_visual_readiness_after_the_numeric_roundtrip(self):
        module_name = "shadowplayer_worker.learning.visual_package_check"
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            for reason, numeric_ready, visual_result in (
                ("numeric failure", False, True),
                ("missing visual module", True, True),
                ("missing visual function", True, True),
                ("visual failure", True, False),
                ("truthy non-bool", True, 1),
                ("visual exception", True, RuntimeError("synthetic visual check failure")),
                ("both pass", True, True),
            ):
                with self.subTest(reason=reason):
                    calls = []

                    def numeric_roundtrip():
                        calls.append("numeric")
                        return numeric_ready

                    def visual_bundle_ready():
                        calls.append("visual")
                        if isinstance(visual_result, Exception):
                            raise visual_result
                        return visual_result

                    def import_module(name):
                        if name != module_name:
                            return modules[name]
                        calls.append("import visual")
                        if reason == "missing visual module":
                            raise ModuleNotFoundError(name)
                        if reason == "missing visual function":
                            return types.SimpleNamespace()
                        return types.SimpleNamespace(visual_bundle_ready=visual_bundle_ready)

                    with patch.object(entry_gui, "_learning_project_roundtrip_self_check",
                                      side_effect=numeric_roundtrip):
                        actual = entry_gui._runtime_self_check(
                            import_module=import_module, platform_name="win32", pointer_bytes=8,
                            frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                            internal_root=str(internal), version_info=(3, 14, 11),
                        )
                    expected_calls = ["numeric"]
                    if numeric_ready:
                        expected_calls.append("import visual")
                        if reason not in ("missing visual module", "missing visual function"):
                            expected_calls.append("visual")
                    self.assertEqual(calls, expected_calls)
                    self.assertIs(actual, reason == "both pass")

    def test_gui_runtime_check_requires_a_strict_native_grid_probe(self):
        name = "shadowplayer_worker.perception.frame_grid_native"
        visual = "shadowplayer_worker.learning.visual_package_check"
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            with (patch.object(entry_gui, "_learning_project_roundtrip_self_check", return_value=True),
                  patch.object(modules[visual], "visual_bundle_ready", return_value=True)):
                for reason, module in (
                    ("missing", None),
                    ("missing function", types.SimpleNamespace()),
                    ("non-callable", types.SimpleNamespace(native_self_check=True)),
                    ("false", types.SimpleNamespace(native_self_check=lambda: False)),
                    ("none", types.SimpleNamespace(native_self_check=lambda: None)),
                    ("truthy", types.SimpleNamespace(native_self_check=lambda: 1)),
                    ("raised", types.SimpleNamespace(native_self_check=lambda: 1 / 0)),
                    ("true", types.SimpleNamespace(native_self_check=lambda: True)),
                ):
                    with self.subTest(reason=reason):
                        if module is None:
                            modules.pop(name, None)
                        else:
                            modules[name] = module
                        actual = entry_gui._runtime_self_check(
                            import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                            frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                            internal_root=str(internal), version_info=(3, 14, 11),
                        )
                        self.assertIs(actual, reason == "true")

    def test_gui_runtime_check_rejects_bad_commit_or_missing_tk_resource(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(
                Path(temporary), commit="not-a-commit",
            )
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            with zipfile.ZipFile(internal / "tcl9tk90.dll", "w") as archive:
                archive.writestr("tk_library/other.tcl", b"wrong file")
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, interpreter = fake_gui_bundle(Path(temporary))
            original_eval = interpreter.eval

            def wrong_patchlevel(expression):
                if expression == "info patchlevel":
                    return "9.0.4"
                return original_eval(expression)

            with patch.object(interpreter, "eval", side_effect=wrong_patchlevel):
                self.assertFalse(entry_gui._runtime_self_check(
                    import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                    frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                    internal_root=str(internal), version_info=(3, 14, 11),
                ))

    def test_gui_runtime_check_requires_complete_bundled_language_catalog(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules.pop("shadowplayer_worker.app.display_language_ui")
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules.pop("shadowplayer_worker.app.locale_workspace")
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules["shadowplayer_worker.app.display_language"].LANGUAGE_NAMES.pop("zh-CN")
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            language_module = modules["shadowplayer_worker.app.display_language"]
            language_module.text = lambda key, code: "wrong label" if code == "zh-TW" else key
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules["shadowplayer_worker.app.locale_workspace"].__file__ = str(
                internal / "shadowplayer_worker" / "locale_workspace.py"
            )
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

    def test_gui_runtime_check_requires_bundled_display_choices_contract(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules.pop("shadowplayer_worker.app.display_choices")
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        missing_apis = (
            ("choices", "bind_display_choices"),
            ("language", "current"),
            ("language", "selection_serial"),
            ("language", "text"),
        )
        for module_kind, api_name in missing_apis:
            with self.subTest(missing_api=api_name), tempfile.TemporaryDirectory() as temporary:
                bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
                module_name = (
                    "shadowplayer_worker.app.display_choices"
                    if module_kind == "choices"
                    else "shadowplayer_worker.app.display_language"
                )
                setattr(modules[module_name], api_name, None)
                self.assertFalse(entry_gui._runtime_self_check(
                    import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                    frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                    internal_root=str(internal), version_info=(3, 14, 11),
                ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules["shadowplayer_worker.app.display_choices"].display_language = types.SimpleNamespace(
                current=lambda: "en-US",
                selection_serial=lambda: 0,
                text=lambda value, code=None: value,
            )
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules["shadowplayer_worker.app.display_choices"].__file__ = str(
                internal / "shadowplayer_worker" / "display_choices.py"
            )
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

    def test_gui_runtime_check_requires_bundled_feedback_locale(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules.pop("shadowplayer_worker.app.locale_feedback")
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

        with tempfile.TemporaryDirectory() as temporary:
            bundle, internal, modules, _opened, _interpreter = fake_gui_bundle(Path(temporary))
            modules["shadowplayer_worker.app.locale_feedback"].__file__ = str(
                internal / "shadowplayer_worker" / "locale_feedback.py"
            )
            self.assertFalse(entry_gui._runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(bundle / "ShadowPlayerEngine.exe"),
                internal_root=str(internal), version_info=(3, 14, 11),
            ))

    def test_child_runtime_check_requires_matching_frozen_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            internal = bundle / "_internal"
            internal.mkdir()
            child = bundle / "ShadowPlayerPractice.exe"
            child.write_bytes(b"child")
            target = types.SimpleNamespace(
                _main=lambda _args=None: 0,
                practice_child_command=lambda: (str(child.resolve()), "--practice-child"),
            )
            modules = {
                "shadowplayer_worker.practice.practice_target": target,
                "PIL.Image": types.SimpleNamespace(),
                "PIL._imaging": types.SimpleNamespace(),
            }
            check = entry_practice._child_runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(child), internal_root=str(internal),
                version_info=(3, 14, 11),
            )
            self.assertTrue(check)
            target.practice_child_command = lambda: ("python.exe", "-I")
            self.assertFalse(entry_practice._child_runtime_self_check(
                import_module=modules.__getitem__, platform_name="win32", pointer_bytes=8,
                frozen=True, executable=str(child), internal_root=str(internal),
                version_info=(3, 14, 11),
            ))


class NoticeStagingTests(unittest.TestCase):
    def _runtime_tree(self, base: Path):
        (base / "LICENSE.txt").write_text("Python license", encoding="utf-8")

    def test_compiled_tcl_identity_uses_a_tcl_interpreter_without_loading_tk(self):
        calls = []

        class TclOnly:
            def eval(self, expression):
                calls.append(expression)
                return "9.0.5"

        modules = {
            "_tkinter": types.SimpleNamespace(TCL_VERSION="9.0", TK_VERSION="9.0"),
            "tkinter": types.SimpleNamespace(Tcl=TclOnly),
        }
        with patch.dict(sys.modules, modules):
            self.assertEqual(prepare_bundle._compiled_tcl_tk_identity(),
                             ("9.0", "9.0", "9.0.5"))
        self.assertEqual(calls, ["info patchlevel"])

    def test_notices_verify_exact_upstream_tcl_tk_inputs_and_stage_commit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "python"
            base.mkdir()
            runner_temp = root / "runner"
            runner_temp.mkdir()
            self._runtime_tree(base)
            tcl_hash, tk_hash = make_upstream_license_inputs(runner_temp)
            distributions = fake_distributions(root)
            with patch.multiple(prepare_bundle,
                                TCL_LICENSE_SHA256=tcl_hash,
                                TK_LICENSE_SHA256=tk_hash):
                stage = prepare_bundle.prepare_notices(
                    runner_temp,
                    base,
                    distributions.__getitem__,
                    python_version="3.14.11",
                    tcl_version="9.0",
                    tk_version="9.0",
                    tcl_patchlevel="9.0.5",
                    public_commit=PUBLIC_COMMIT,
                )
            self.assertEqual((stage / "build-commit.txt").read_bytes(),
                             PUBLIC_COMMIT.encode("ascii") + b"\n")
            notice_names = {path.name for path in (stage / "ThirdPartyNotices").iterdir()}
            self.assertIn("Tcl-9.0.5-license.terms", notice_names)
            self.assertIn("Tk-9.0.5-license.terms", notice_names)
            self.assertEqual((stage / "ThirdPartyNotices" / "Tcl-9.0.5-license.terms").read_bytes(),
                             b"synthetic Tcl license")
            self.assertEqual((stage / "ThirdPartyNotices" / "Tk-9.0.5-license.terms").read_bytes(),
                             b"synthetic Tk license")
            for notice in (stage / "ThirdPartyNotices").iterdir():
                self.assertNotIn(str(root), notice.read_text(encoding="utf-8", errors="ignore"))

    def test_notice_preparation_rejects_missing_or_invalid_commit_before_staging(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "python"
            base.mkdir()
            runner_temp = root / "runner"
            runner_temp.mkdir()
            self._runtime_tree(base)
            distributions = fake_distributions(root)
            with self.assertRaises(prepare_bundle.BundlePreparationError):
                prepare_bundle.prepare_notices(
                    runner_temp, base, distributions.__getitem__,
                    python_version="3.14.11", tcl_version="9.0", tk_version="9.0",
                    tcl_patchlevel="9.0.5",
                    public_commit="not-a-commit",
                )
            self.assertFalse((runner_temp / prepare_bundle.NOTICE_STAGE_NAME).exists())

    def test_notice_preparation_rejects_wrong_upstream_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "python"
            base.mkdir()
            runner_temp = root / "runner"
            runner_temp.mkdir()
            self._runtime_tree(base)
            make_upstream_license_inputs(runner_temp)
            distributions = fake_distributions(root)
            with self.assertRaises(prepare_bundle.BundlePreparationError):
                prepare_bundle.prepare_notices(
                    runner_temp, base, distributions.__getitem__,
                    python_version="3.14.11", tcl_version="9.0", tk_version="9.0",
                    tcl_patchlevel="9.0.5", public_commit=PUBLIC_COMMIT,
                )
            self.assertFalse((runner_temp / prepare_bundle.NOTICE_STAGE_NAME).exists())

    def test_notice_preparation_rejects_unpinned_python_or_pyinstaller(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "python"
            base.mkdir()
            runner_temp = root / "runner"
            runner_temp.mkdir()
            self._runtime_tree(base)
            tcl_hash, tk_hash = make_upstream_license_inputs(runner_temp)
            distributions = fake_distributions(root)
            with patch.multiple(prepare_bundle,
                                TCL_LICENSE_SHA256=tcl_hash,
                                TK_LICENSE_SHA256=tk_hash):
                with self.assertRaises(prepare_bundle.BundlePreparationError):
                    prepare_bundle.prepare_notices(
                        runner_temp, base, distributions.__getitem__,
                        python_version="3.14.10", tcl_version="9.0", tk_version="9.0",
                        tcl_patchlevel="9.0.5", public_commit=PUBLIC_COMMIT,
                    )
                distributions["PyInstaller"].version = "6.22.4"
                with self.assertRaises(prepare_bundle.BundlePreparationError):
                    prepare_bundle.prepare_notices(
                        runner_temp, base, distributions.__getitem__,
                        python_version="3.14.11", tcl_version="9.0", tk_version="9.0",
                        tcl_patchlevel="9.0.5", public_commit=PUBLIC_COMMIT,
                    )
            self.assertFalse((runner_temp / prepare_bundle.NOTICE_STAGE_NAME).exists())
            distributions["PyInstaller"].version = "6.22.3"
            with patch.multiple(prepare_bundle,
                                TCL_LICENSE_SHA256=tcl_hash,
                                TK_LICENSE_SHA256=tk_hash):
                with self.assertRaises(prepare_bundle.BundlePreparationError):
                    prepare_bundle.prepare_notices(
                        runner_temp, base, distributions.__getitem__,
                        python_version="3.14.11", tcl_version="9.0", tk_version="9.0",
                        tcl_patchlevel="9.0.4", public_commit=PUBLIC_COMMIT,
                    )
            self.assertFalse((runner_temp / prepare_bundle.NOTICE_STAGE_NAME).exists())

    def test_notice_preparation_rejects_missing_package_license(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = root / "python"
            base.mkdir()
            runner_temp = root / "runner"
            runner_temp.mkdir()
            self._runtime_tree(base)
            tcl_hash, tk_hash = make_upstream_license_inputs(runner_temp)
            distributions = fake_distributions(root)
            distributions["Pillow"].files = ()
            with patch.multiple(prepare_bundle,
                                TCL_LICENSE_SHA256=tcl_hash,
                                TK_LICENSE_SHA256=tk_hash):
                with self.assertRaises(prepare_bundle.BundlePreparationError):
                    prepare_bundle.prepare_notices(
                        runner_temp, base, distributions.__getitem__,
                        python_version="3.14.11", tcl_version="9.0", tk_version="9.0",
                        tcl_patchlevel="9.0.5", public_commit=PUBLIC_COMMIT,
                    )
            self.assertFalse((runner_temp / prepare_bundle.NOTICE_STAGE_NAME).exists())

    # OpenAI-Codex_native111_package_contract: resolve synthetic roots before constructing inputs.
    def setUp(self):
        # Existing notice tests isolate the shared video staging boundary.
        stage = patch.object(stage_bundle.video_tools, "stage_video_tools", return_value=None)
        stage.start()
        self.addCleanup(stage.stop)

    def test_cargo_hardlink_is_copied_but_linked_notice_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            runner = Path(temporary).resolve(strict=True) / "runner"
            payload = runner / "ShadowPlayerDist" / stage_bundle.DIST_NAME
            payload.mkdir(parents=True)
            (payload / "ShadowPlayerEngine.exe").write_bytes(native_pe())
            notice_source = runner / stage_bundle.NOTICE_STAGE_NAME / "ThirdPartyNotices"
            notice_source.mkdir(parents=True)
            (notice_source / "README.txt").write_bytes(b"notices")
            native = native_stage_inputs(runner)
            desktop = native["native_desktop"]
            os.link(desktop, desktop.with_name("cargo-artifact.exe"))
            stage_bundle.stage_payload(SOURCE_ROOT, runner, **native)
            self.assertEqual((payload / "ThirdPartyNotices" / "README.txt").read_bytes(), b"notices")
            self.assertEqual((payload / "ShadowPlayer.exe").read_bytes(), native_pe())
            self.assertEqual((payload / "ShadowPlayer.exe").stat().st_nlink, 1)
        with tempfile.TemporaryDirectory() as temporary:
            runner = Path(temporary).resolve(strict=True) / "runner"
            payload = runner / "ShadowPlayerDist" / stage_bundle.DIST_NAME
            payload.mkdir(parents=True)
            (payload / "ShadowPlayerEngine.exe").write_bytes(native_pe())
            notice_source = runner / stage_bundle.NOTICE_STAGE_NAME / "ThirdPartyNotices"
            notice_source.mkdir(parents=True)
            (notice_source / "README.txt").write_bytes(b"notices")
            native = native_stage_inputs(runner)
            notices = native["native_notices"]
            os.link(notices, notices.with_name("linked-notices.txt"))
            with self.assertRaisesRegex(stage_bundle.BundleStageError, "A native build input is not a bounded regular file"):
                stage_bundle.stage_payload(SOURCE_ROOT, runner, **native)

    def test_native_notice_limit_is_separate_from_ordinary_notices(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "notice.txt"
            path.write_bytes(native_notice() + b"x" * (stage_bundle.MAX_COPY_BYTES + 1) + b"\n")
            stage_bundle.validate_native_notices(path)
            with self.assertRaises(stage_bundle.BundleStageError):
                stage_bundle._copy_exclusive(path, path.with_name("ordinary.txt"))
            path.write_bytes(native_notice() + b"x" * stage_bundle.MAX_NATIVE_NOTICES + b"\n")
            with self.assertRaises(stage_bundle.BundleStageError):
                stage_bundle.validate_native_notices(path)

    def test_native_inputs_reject_wrong_identity_paths_and_formats_before_staging(self):
        for fault in ("digest", "uppercase", "path", "pe", "notice", "missing"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary).resolve(strict=True)
                runner = root / "runner"
                payload = runner / "ShadowPlayerDist" / stage_bundle.DIST_NAME
                payload.mkdir(parents=True)
                (payload / "ShadowPlayerEngine.exe").write_bytes(native_pe())
                native = native_stage_inputs(runner)
                if fault == "digest":
                    native["native_desktop_sha256"] = "0" * 64
                elif fault == "uppercase":
                    native["native_notices_sha256"] = native["native_notices_sha256"].upper()
                elif fault == "path":
                    native["native_desktop"] = root / "other.exe"
                elif fault == "pe":
                    native["native_desktop"].write_bytes(b"not a PE")
                    native["native_desktop_sha256"] = hashlib.sha256(b"not a PE").hexdigest()
                elif fault == "notice":
                    native["native_notices"].write_bytes(b"not a notice\n")
                    native["native_notices_sha256"] = hashlib.sha256(b"not a notice\n").hexdigest()
                else:
                    native["native_notices"] = None
                message = {
                    "digest": "The native build input does not match its SHA-256.",
                    "uppercase": "The native build identity is missing or invalid.",
                    "path": "The native build input is outside its fixed location.",
                    "pe": "The native executable is not a PE file.",
                    "notice": "The native notices have an invalid format.",
                    "missing": "The native build identity is missing or invalid.",
                }[fault]
                with self.assertRaisesRegex(stage_bundle.BundleStageError, re.escape(message)):
                    stage_bundle.stage_payload(SOURCE_ROOT, runner, **native)
                self.assertFalse((payload / "ShadowPlayer.exe").exists())
                self.assertFalse((payload / "ThirdPartyNotices").exists())

    def test_stage_payload_copies_project_license_and_notice_directory_exclusively(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            runner_temp = root / "runner"
            payload = runner_temp / "ShadowPlayerDist" / "ShadowPlayer_1.1.1_x64"
            notice_source = runner_temp / stage_bundle.NOTICE_STAGE_NAME / "ThirdPartyNotices"
            payload.mkdir(parents=True)
            notice_source.mkdir(parents=True)
            (notice_source / "README.txt").write_bytes(b"notices")
            source_root = SOURCE_ROOT
            (payload / "ShadowPlayerEngine.exe").write_bytes(native_pe())
            native = native_stage_inputs(runner_temp)
            staged = stage_bundle.stage_payload(source_root, runner_temp, **native)
            self.assertEqual(staged, payload.resolve())
            self.assertEqual((payload / "LICENSE").read_bytes(),
                             (source_root / "LICENSE").read_bytes())
            self.assertEqual((payload / "ThirdPartyNotices" / "README.txt").read_bytes(), b"notices")
            self.assertEqual((payload / "ShadowPlayer.exe").read_bytes(), native_pe())
            self.assertEqual((payload / "ThirdPartyNotices" / stage_bundle.NATIVE_NOTICE_NAME).read_bytes(),
                             native_notice())
            with self.assertRaisesRegex(stage_bundle.BundleStageError, "The native desktop target already exists"):
                stage_bundle.stage_payload(source_root, runner_temp, **native)


class VideoToolsPayloadTests(unittest.TestCase):
    # OpenAI-Codex_VideoManifestTestsAU: inspect the installed PowerShell contract without running scripts.
    def test_installer_video_records_match_shared_evidence_and_rejection_guards(self):
        module = (BETA_DIR / "installer" / "WindowsCandidate.MsiTools.psm1").read_text(encoding="utf-8-sig")
        body = module.split("function Assert-VideoToolsPayloadRecords {", 1)[1].split("\nfunction ", 1)[0]
        required = re.search(r"(?s)\$required\s*=\s*@\((.*?)\)", body)
        self.assertIsNotNone(required)
        records = re.findall(r"'([^']+)'", required.group(1))
        tools = stage_bundle.video_tools
        expected = ["VideoTools/ffmpeg.exe", "VideoTools/ffprobe.exe", "VideoTools/build-info.json"]
        expected.extend("VideoTools/source/" + name for name in tools.EVIDENCE)
        self.assertEqual(len(expected), 9)
        self.assertCountEqual(records, expected)
        self.assertIn(tools.SOURCE_SHA256, body)
        # The caller must supply the actual build-info file after validating the manifest records.
        self.assertIn("Assert-VideoToolsPayloadRecords -Entries $entries -BuildInfoPath", module)
        for guard in (
            "$required -cnotcontains $path", "$records.ContainsKey($path)",
            "$records.Count -ne $required.Count", "throw 'The video tools payload contains",
            "Assert-NoReparseAncestors -Path $BuildInfoPath", "Get-Sha256Hex -Path $BuildInfoPath",
            "$info.source_sha256", "$info.source_modified", "$info.build.platform",
            "$info.binary_sha256[$name]", "throw 'The video tools binary identity",
        ):
            with self.subTest(guard=guard):
                self.assertIn(guard, body)


    # OpenAI-Codex_VideoManifestTestsAU: verify both supported record representations structurally.
    def test_installer_video_records_normalize_manifest_and_msi_entries(self):
        module = (BETA_DIR / "installer" / "WindowsCandidate.MsiTools.psm1").read_text(encoding="utf-8-sig")
        body = module.split("function Assert-VideoToolsPayloadRecords {", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("[object[]]$Entries", body)
        self.assertIn("foreach ($entry in $Entries)", body)
        branch = body.split("if ($entry -is [System.Collections.IDictionary]) {", 1)[1]
        manifest, msi = branch.split("} else {", 1)
        msi, common = msi.split("if ($pathValue -isnot [string])", 1)
        for field, variable in (("path", "pathValue"), ("size", "sizeValue"), ("sha256", "hashValue")):
            with self.subTest(field=field):
                self.assertIn("$" + variable + f" = $entry['{field}']", manifest)
                property_name = "Sha256" if field == "sha256" else field.title()
                self.assertIn("$" + variable + " = $entry." + property_name, msi)
        self.assertIn("$keys = @($entry.Keys)", manifest)
        self.assertIn("$properties = @($entry.PSObject.Properties.Name)", msi)
        self.assertIn("throw 'The video tools payload contains an invalid record shape.'", manifest)
        self.assertIn("throw 'The video tools payload contains an invalid record shape.'", msi)
        for guard in ("$pathValue -isnot [string]", "$hashValue -isnot [string]",
                      "$sizeValue -isnot [int] -and $sizeValue -isnot [long]",
                      "[long]$sizeValue -le 0", "$required -cnotcontains $path",
                      "$records.ContainsKey($path)"):
            with self.subTest(guard=guard):
                self.assertIn(guard, branch)
        self.assertIn("throw 'The video tools payload contains an unexpected or invalid record.'", common)
        self.assertIn("Path = $path; Size = [long]$sizeValue; Sha256 = [string]$hashValue", common)


    def test_stage_rejects_shared_verifier_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            runner = Path(temporary).resolve(strict=True) / "runner"
            payload = runner / "ShadowPlayerDist" / stage_bundle.DIST_NAME
            payload.mkdir(parents=True)
            (payload / "ShadowPlayerEngine.exe").write_bytes(native_pe())
            notices = runner / stage_bundle.NOTICE_STAGE_NAME / "ThirdPartyNotices"
            notices.mkdir(parents=True)
            (notices / "README.txt").write_bytes(b"notices")
            native = native_stage_inputs(runner)
            with (patch.object(stage_bundle.video_tools, "stage_video_tools",
                               side_effect=stage_bundle.video_tools.VideoToolsError("invalid_video_tools")) as stage,
                  self.assertRaises(stage_bundle.BundleStageError)):
                stage_bundle.stage_payload(SOURCE_ROOT, runner, **native)
            stage.assert_called_once_with(payload, runner, platform="win32")
            self.assertFalse((payload / "ShadowPlayer.exe").exists())

    def test_manifest_rejects_shared_verifier_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = make_validator_payload(root)
            with (patch.object(stage_bundle.video_tools, "verify_video_tools",
                               side_effect=stage_bundle.video_tools.VideoToolsError("invalid_video_tools")) as verify,
                  self.assertRaises(validate_bundle.BundleValidationError)):
                validate_bundle.create_payload_manifest(payload, root / "manifest.json", PUBLIC_COMMIT)
            verify.assert_called_once_with(payload.resolve(), platform="win32")
            self.assertFalse((root / "manifest.json").exists())

    def test_manifest_rejects_changed_binary_and_source_identity(self):
        for changed in ("binary", "source"):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                payload = make_validator_payload(root)
                correct = hashlib.sha256(b"synthetic video tool").hexdigest()
                digests = {"ffmpeg": correct, "ffprobe": correct}
                with (patch.object(stage_bundle.video_tools, "verify_video_tools", return_value=digests),
                      patch.object(validate_bundle, "VIDEO_SOURCE_SHA256",
                                   correct if changed == "binary" else "0" * 64)):
                    if changed == "binary":
                        (payload / "VideoTools" / "ffmpeg.exe").write_bytes(b"changed")
                    with self.assertRaises(validate_bundle.BundleValidationError):
                        validate_bundle.create_payload_manifest(payload, root / "manifest.json", PUBLIC_COMMIT)
                self.assertFalse((root / "manifest.json").exists())


class ManifestTests(unittest.TestCase):
    def setUp(self):
        # Other manifest tests use synthetic tool bytes, not executable FFmpeg builds.
        def fixture_digests(root, *, platform):
            self.assertEqual(platform, "win32")
            return {name: hashlib.sha256((root / "VideoTools" / f"{name}.exe").read_bytes()).hexdigest()
                    for name in ("ffmpeg", "ffprobe")}

        verify = patch.object(stage_bundle.video_tools, "verify_video_tools", side_effect=fixture_digests)
        source_pin = patch.object(validate_bundle, "VIDEO_SOURCE_SHA256",
                                  hashlib.sha256(b"synthetic video tool").hexdigest())
        # Source archive identity remains enforced by the production verifier.
        verify.start()
        self.addCleanup(verify.stop)
        source_pin.start()
        self.addCleanup(source_pin.stop)

    # OpenAI-Codex_VideoManifestTestsAU: compare installer declarations with a validated Python payload.
    def test_installer_root_types_match_validated_python_payload(self):
        module = (BETA_DIR / "installer" / "WindowsCandidate.MsiTools.psm1").read_text(encoding="utf-8-sig")
        body = module.split("function Assert-PayloadMatchesManifest {", 1)[1].split("\nfunction ", 1)[0]
        names = re.search(r"(?m)^\s*\$expectedRootEntries\s*=\s*@\(([^)]*)\)", body)
        types = re.search(r"(?s)foreach \(\$expectedType in @\((.*?)\)\)\s*\{\s*\$item\s*=", body)
        self.assertIsNotNone(names)
        self.assertIsNotNone(types)
        declared_names = re.findall(r"'([^']+)'", names.group(1))
        declared_types = re.findall(r"@\('([^']+)','(File|Directory)'\)", types.group(1))
        for guard in ("$rootEntries.Count -ne $expectedRootEntries.Count", "$_.Name -ceq $requiredName",
                      "$item.PSIsContainer", "throw \"Payload root entry must be a file:",
                      "throw \"Payload root entry must be a directory:"):
            with self.subTest(guard=guard):
                self.assertIn(guard, body)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = make_validator_payload(root)
            validate_bundle.create_payload_manifest(payload, root / "manifest.json", PUBLIC_COMMIT)
            actual = [(item.name, "Directory" if item.is_dir() else "File") for item in payload.iterdir()]
            self.assertCountEqual(declared_names, [name for name, _kind in actual])
            self.assertCountEqual(declared_types, actual)

    def test_manifest_rejects_wrong_root_types_and_extra_entries(self):
        roots = ("ShadowPlayer.exe", "ShadowPlayerEngine.exe", "ShadowPlayerPractice.exe", "LICENSE",
                 "_internal", "ThirdPartyNotices", "VideoTools")
        for name in (*roots, "unexpected-file", "unexpected-directory"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                payload = make_validator_payload(root)
                target = payload / name
                if name in roots:
                    was_directory = target.is_dir()
                    target.rename(root / "original")
                    if was_directory:
                        target.write_bytes(b"wrong type")
                    else:
                        target.mkdir()
                        (target / "entry").write_bytes(b"wrong type")
                elif name == "unexpected-file":
                    target.write_bytes(b"extra")
                else:
                    target.mkdir()
                manifest = root / "manifest.json"
                with self.assertRaises(validate_bundle.BundleValidationError):
                    validate_bundle.create_payload_manifest(payload, manifest, PUBLIC_COMMIT)
                self.assertFalse(manifest.exists())


    def test_payload_requires_a_verified_single_link(self):
        # OpenAI-Codex_WinTreeStat: emulate Windows DirEntry metadata without hard links.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "payload.bin"
            target.write_bytes(b"data")
            actual = target.lstat()
            cached = types.SimpleNamespace(st_mode=actual.st_mode, st_size=actual.st_size, st_nlink=0)
            entry = types.SimpleNamespace(
                name=target.name, path=str(target), stat=lambda **_kwargs: cached,
                is_dir=lambda **_kwargs: False, is_file=lambda **_kwargs: True,
            )
            for links, attributes, accepted in ((0, 0, False), (2, 0, False),
                                                (None, 0, False), (1, 0x400, False),
                                                (1, 0, True)):
                with self.subTest(links=links, attributes=attributes):
                    info = types.SimpleNamespace(st_mode=actual.st_mode, st_size=actual.st_size,
                                                 st_file_attributes=attributes)
                    if links is not None:
                        info.st_nlink = links
                    calls = []

                    def stat_entry(path, *, follow_symlinks):
                        calls.append((Path(path), follow_symlinks))
                        return info

                    filesystem = types.SimpleNamespace(scandir=lambda _root: [entry], stat=stat_entry)
                    with patch.object(validate_bundle, "os", filesystem):
                        if accepted:
                            self.assertEqual(validate_bundle._walk_payload(root),
                                             [("payload.bin", target, 4)])
                        else:
                            with self.assertRaises(validate_bundle.BundleValidationError):
                                validate_bundle._walk_payload(root)
                    self.assertEqual(calls, [(target, False)])

    def test_manifest_rejects_unverified_native_shape(self):
        for relative, data in (
            ("ShadowPlayer.exe", b"not a PE"),
            ("ShadowPlayerEngine.exe", b"MZ"),
            ("ShadowPlayerPractice.exe", b"not a PE"),
            ("ThirdPartyNotices/shadowplayer-native-notices.txt", b"invalid notice\n"),
        ):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                payload = make_validator_payload(root)
                payload.joinpath(*relative.split("/")).write_bytes(data)
                with self.assertRaises(validate_bundle.BundleValidationError):
                    validate_bundle.create_payload_manifest(payload, root / "manifest.json", PUBLIC_COMMIT)
                self.assertFalse((root / "manifest.json").exists())

    def test_manifest_requires_exact_zipfs_library_members(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = make_validator_payload(root)
            with zipfile.ZipFile(payload / "_internal" / "tcl90.dll", "w") as archive:
                archive.writestr("lib/tcl/tcl_library/init.tcl", b"wrong pre-mount path")
            with self.assertRaises(validate_bundle.BundleValidationError):
                validate_bundle.create_payload_manifest(
                    payload, root / "manifest.json", PUBLIC_COMMIT,
                )

    def test_spec_filters_only_verified_empty_pillow_data_markers(self):
        spec_path = BETA_DIR / "ShadowPlayer.spec"
        tree = ast.parse(spec_path.read_text(encoding="utf-8"))
        wanted_functions = {
            "merge_toc",
            "_is_approved_empty_pillow_data_marker",
            "merge_data_toc",
        }
        selected = []
        found = set()
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "EMPTY_PILLOW_DATA_MARKERS"
                    for target in node.targets):
                selected.append(node)
                found.add("EMPTY_PILLOW_DATA_MARKERS")
            elif isinstance(node, ast.FunctionDef) and node.name in wanted_functions:
                selected.append(node)
                found.add(node.name)
        self.assertEqual(found, wanted_functions | {"EMPTY_PILLOW_DATA_MARKERS"})
        helpers = {"Path": Path}
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(spec_path), "exec"), helpers)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for destination in (
                    "PIL/py.typed",
                    "Pillow-13.0.0.dist-info/REQUESTED",
                    "pillow-13.0.0.dist-info/REQUESTED",
            ):
                source = root.joinpath(*destination.split("/"))
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(b"")
                toc_destination = destination.replace("/", "\\")
                self.assertEqual(
                    helpers["merge_data_toc"]([(toc_destination, str(source), "DATA")]),
                    [],
                )

            nonempty = root / "PIL" / "py.typed"
            nonempty.write_bytes(b"marker data")
            self.assertEqual(
                helpers["merge_data_toc"]([("PIL/py.typed", str(nonempty), "DATA")]),
                [("PIL/py.typed", str(nonempty), "DATA")],
            )

            unknown = root / "vendor" / "empty.dat"
            unknown.parent.mkdir()
            unknown.write_bytes(b"")
            unknown_entry = ("vendor/empty.dat", str(unknown), "DATA")
            self.assertEqual(helpers["merge_data_toc"]([unknown_entry]), [unknown_entry])

            wrong_case_source = root / "wrong-case-source" / "PIL" / "py.typed"
            wrong_case_source.parent.mkdir(parents=True)
            wrong_case_source.write_bytes(b"")
            wrong_case = ("pil/py.typed", str(wrong_case_source), "DATA")
            self.assertEqual(helpers["merge_data_toc"]([wrong_case]), [wrong_case])
            wrong_source = root / "other" / "py.typed"
            wrong_source.parent.mkdir()
            wrong_source.write_bytes(b"")
            wrong_source_entry = ("PIL/py.typed", str(wrong_source), "DATA")
            self.assertEqual(
                helpers["merge_data_toc"]([wrong_source_entry]), [wrong_source_entry],
            )
            binary_source = root / "binary-source" / "PIL" / "py.typed"
            binary_source.parent.mkdir(parents=True)
            binary_source.write_bytes(b"")
            binary_entry = ("PIL/py.typed", str(binary_source), "BINARY")
            self.assertEqual(helpers["merge_data_toc"]([binary_entry]), [binary_entry])

            alternate = root / "other-source" / "PIL" / "py.typed"
            alternate.parent.mkdir(parents=True)
            alternate.write_bytes(b"")
            with self.assertRaises(SystemExit):
                helpers["merge_data_toc"]([
                    ("PIL/py.typed", str(nonempty), "DATA"),
                    ("PIL/py.typed", str(alternate), "DATA"),
                ])

    def test_manifest_rejects_zero_length_payload_files_before_writing(self):
        for relative in ("_internal/unapproved-empty.bin", "ShadowPlayer.exe"):
            with self.subTest(relative=relative):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    payload = make_validator_payload(root)
                    target = payload.joinpath(*relative.split("/"))
                    target.write_bytes(b"")
                    manifest_path = root / "manifest.json"
                    with self.assertRaisesRegex(
                            validate_bundle.BundleValidationError,
                            "zero-length or invalid-sized"):
                        validate_bundle.create_payload_manifest(
                            payload, manifest_path, PUBLIC_COMMIT,
                        )
                    self.assertFalse(manifest_path.exists())

    def test_stage_cli_resolves_checkout_root_from_the_beta_script(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "checkout"
            runner_temp = Path(temporary) / "runner"
            runner_temp.mkdir()
            script = root / "packaging" / "windows" / "beta" / "stage_bundle.py"
            with patch.object(stage_bundle, "__file__", str(script)):
                with patch.dict(os.environ, {
                    "RUNNER_TEMP": str(runner_temp), "SHADOWPLAYER_NATIVE_DESKTOP": "desktop",
                    "SHADOWPLAYER_NATIVE_NOTICES": "notices",
                    "SHADOWPLAYER_NATIVE_DESKTOP_SHA256": "a" * 64,
                    "SHADOWPLAYER_NATIVE_NOTICES_SHA256": "b" * 64,
                }, clear=True):
                    with patch.object(stage_bundle, "stage_payload") as stage_payload:
                        self.assertEqual(stage_bundle.main([]), 0)
            stage_payload.assert_called_once_with(root.resolve(), runner_temp,
                native_desktop="desktop", native_notices="notices",
                native_desktop_sha256="a" * 64, native_notices_sha256="b" * 64)

    def test_manifest_is_exact_sorted_external_utf8_and_matches_every_payload_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = make_validator_payload(root)
            manifest_path = root / "external" / "payload.json"
            manifest_path.parent.mkdir()
            digest = validate_bundle.create_payload_manifest(payload, manifest_path, PUBLIC_COMMIT)
            raw = manifest_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
            manifest = json.loads(raw.decode("utf-8"))
            self.assertEqual(set(manifest), {"schema", "version", "architecture", "files"})
            self.assertEqual(manifest["schema"], "shadowplayer-windows-payload/1")
            self.assertEqual(manifest["version"], "1.1.1")
            self.assertEqual(manifest["architecture"], "x64")
            paths = [item["path"] for item in manifest["files"]]
            self.assertEqual(paths, sorted(paths))
            self.assertEqual(len(paths), len(set(path.casefold() for path in paths)))
            self.assertIn("_internal/shadowplayer_worker/assets/build-commit.txt", paths)
            self.assertNotIn(".git", "\n".join(paths).casefold())
            for item in manifest["files"]:
                self.assertEqual(set(item), {"path", "size", "sha256"})
                file_path = payload.joinpath(*item["path"].split("/"))
                content = file_path.read_bytes()
                self.assertEqual(item["size"], len(content))
                self.assertEqual(item["sha256"], hashlib.sha256(content).hexdigest())
            # OpenAI-Codex_SourceCode02: A prior release is not this build's payload.
            for previous in ("1.0.0", "1.0.1", "1.1.0"):
                previous_manifest = json.dumps({**manifest, "version": previous}).encode("utf-8")
                with self.subTest(previous=previous), self.assertRaisesRegex(
                    validate_bundle.BundleValidationError, "manifest version or architecture",
                ):
                    validate_bundle._parse_manifest(previous_manifest)
            with self.assertRaises(validate_bundle.BundleValidationError):
                validate_bundle.create_payload_manifest(payload, manifest_path, PUBLIC_COMMIT)

    def test_manifest_rejects_commit_mismatch_case_collisions_and_invalid_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = make_validator_payload(root)
            manifest_path = root / "manifest.json"
            with self.assertRaises(validate_bundle.BundleValidationError):
                validate_bundle.create_payload_manifest(payload, manifest_path, "b" * 40)
            with self.assertRaises(validate_bundle.BundleValidationError):
                validate_bundle._validate_path_prefixes(["A/one", "a/two"])
            with self.assertRaises(validate_bundle.BundleValidationError):
                validate_bundle._parse_manifest(b'{"schema":"x","schema":"y"}')
            bad = {
                "schema": "shadowplayer-windows-payload/1",
                "version": "1.1.1",
                "architecture": "x64",
                "files": [{"path": "../escape", "size": 1, "sha256": "0" * 64}],
            }
            with self.assertRaises(validate_bundle.BundleValidationError):
                validate_bundle._parse_manifest(json.dumps(bad).encode("utf-8"))

    # OpenAI-Codex_snapshot111_qa: verify the installer modes and their separate hosted artifacts.
    def test_windows_installer_modes_require_explicit_recovery_inputs(self):
        installer = BETA_DIR / "installer"
        build = (installer / "Build-WindowsCandidate.ps1").read_text(encoding="utf-8-sig")
        validate = (installer / "Test-WindowsCandidatePackage.ps1").read_text(encoding="utf-8-sig")
        for source in (build, validate):
            with self.subTest(source=source[:40]):
                self.assertIn("[switch]$FreshOnly", source)
                self.assertIn("SPOLDER;SPNEWER", source)
                self.assertIn("Installed OR (NOT SPOLDER AND NOT SPNEWER)", source)
        for parameter in ("PreviousMsiPath", "PreviousSnapshotMsiPath", "Previous110MsiPath"):
            self.assertRegex(build, rf"ParameterSetName\s*=\s*'Upgrade'\)\]\[string\]\${parameter}")
        self.assertIn("DefaultParameterSetName = 'Upgrade'", build)
        self.assertRegex(build, r"ParameterSetName\s*=\s*'Fresh'\)\]\[switch\]\$FreshOnly")
        self.assertIn("$isFreshOnly -and -not $FreshOnly", build)
        self.assertIn("if (-not $isFreshOnly)", build)
        self.assertIn("Get-ShadowPlayerRecoveryMsiPins", build)
        self.assertIn("/define:FRESH_ONLY", build)
        self.assertIn("RemoveExistingProducts", build)
        self.assertIn("RemoveExistingProducts", validate)

    # OpenAI-Codex_snapshot111_qa: require the complete third recovery resource in upgrade builds.
    def test_full_installer_pins_110_and_fresh_mode_remains_independent(self):
        installer = BETA_DIR / "installer"
        build = (installer / "Build-WindowsCandidate.ps1").read_text(encoding="utf-8-sig")
        validation = (installer / "Test-WindowsCandidatePackage.ps1").read_text(encoding="utf-8-sig")
        pins = (installer / "WindowsCandidate.MsiTools.psm1").read_text(encoding="utf-8-sig")
        launcher = (installer / "SetupLauncher.cs").read_text(encoding="utf-8-sig")
        for source in (build, validation):
            self.assertIn("SPPREVIOUS110", source)
            self.assertIn("{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}", source)
            self.assertIn("1.1.0", source)
            self.assertIn("SPOLDER;SPNEWER", source)
        self.assertIn("@@LEGACY110_PACKAGE_CODE@@", build)
        self.assertIn("@@LEGACY110_PACKAGE_CODE@@", launcher)
        self.assertIn("ShadowPlayer.Legacy110.msi", pins)
        self.assertIn("ShadowPlayer.Legacy110.msi", launcher)
        self.assertIn("SHADOWPLAYER_SETUP_SOURCE_READY=LEGACY110", launcher)
        self.assertIn("28753920", pins)
        self.assertIn("a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9", pins)
        # OpenAI-Codex_RecoveryAssertionsAZ: Verify the shared preflight resource boundary.
        self.assertIn("Assert-ManagedRecoveryResources -Path $setupPath", validation)
        self.assertIn("Assert-ManagedRecoveryResources -Path $preflightFile -Pins $recoveryPins", validation)
        self.assertIn("Get-PreflightRecoveryOffsets", build)
        self.assertIn("--backup-ack=[SPBACKUPACK]", build)
        self.assertIn("--backup-ack=[SPBACKUPACK]", validation)
        for source in (build, validation):
            for evidence in ("System.Reflection.PortableExecutable.PEReader",
                             "System.Reflection.Metadata.PEReaderExtensions]::GetMetadataReader",
                             "ManifestResources", "Implementation.IsNil", "TryGetDirectoryOffset"):
                self.assertIn(evidence, source)
            self.assertNotIn("Assembly]::Load", source)
        for key in ("RECOVERY_PREFLIGHT_SHA256", "RECOVERY_PREFLIGHT_BYTES",
                    "LEGACY100_RESOURCE_OFFSET", "LEGACY101_RESOURCE_OFFSET", "LEGACY110_RESOURCE_OFFSET"):
            self.assertEqual(launcher.count('"@@' + key + '@@"'), 1)
        self.assertIn("@recoveryCompilerResources", build)
        self.assertNotIn("@recoveryCompilerResources", build[build.index("$stubPath ="):])
        self.assertNotIn("Assert-SetupEmbeddedLegacyMsis", validation)
        self.assertIn("Get-ShadowPlayerRecoveryMsiPins", validation)

    def test_fresh_installer_workflow_uses_a_distinct_verified_artifact(self):
        # OpenAI-Codex_SourceCode01
        workflow = (SOURCE_ROOT / ".github" / "workflows" / "windows-beta.yml").read_text(encoding="utf-8-sig")

        def job(name):
            match = re.search(
                r"(?ms)^  " + re.escape(name) + r":\n(.*?)(?=^  [A-Za-z0-9_-]+:\s*$|\Z)",
                workflow,
            )
            self.assertIsNotNone(match, name)
            return match.group(1)

        def artifact_references(body):
            uses = re.findall(r"(?m)^[ \t]*uses: actions/download-artifact@[^\n]+$", body)
            blocks = re.finditer(
                r"(?m)^([ \t]*)uses: actions/download-artifact@[^\n]+\n\1with:\n", body,
            )
            references = []
            for block in blocks:
                fields = {}
                for line in body[block.end():].splitlines():
                    if not line.strip() or not line.startswith(block.group(1) + "  "):
                        break
                    field = re.fullmatch(r"[ \t]+([A-Za-z0-9_-]+):[ \t]*(.*)", line)
                    self.assertIsNotNone(field)
                    self.assertNotIn(field.group(1), fields)
                    fields[field.group(1)] = field.group(2).strip()
                self.assertTrue(("name" in fields) != ("artifact-ids" in fields))
                references.append(fields)
            self.assertEqual(len(references), len(uses))
            return references

        fresh = job("installed-fresh")
        upgrade = job("installed-candidate")
        build = job("build")
        self.assertRegex(fresh, r"(?m)^\s+- msi\s*$")
        self.assertRegex(fresh, r"(?m)^\s+- exe\s*$")
        self.assertRegex(fresh, r"(?:CANDIDATE_SCENARIO:\s*['\"]?fresh\b|-Scenario[^\n]*\bfresh\b|-\s+fresh\s*$)")
        self.assertNotIn("-PreviousMsiPath", fresh)
        self.assertNotIn("-PreviousSetupPath", fresh)
        self.assertNotIn("previous_assets", fresh)

        fresh_name = "${{ needs.build.outputs.fresh_artifact_name }}"
        upgrade_name = "${{ needs.build.outputs.artifact_name }}"
        journey_name = "shadowplayer-windows-journey-${{ github.run_id }}-${{ github.run_attempt }}"
        recovery_path = (
            "${{ runner.temp }}/shadowplayer-upgrade-msi-${{ github.run_id }}-"
            "${{ github.run_attempt }}-${{ matrix.kind }}-${{ matrix.scenario }}"
        )

        def assert_upgrade_artifacts(body):
            self.assertCountEqual(artifact_references(body), [
                {"name": upgrade_name,
                 "path": "${{ runner.temp }}/candidate-${{ matrix.kind }}-${{ matrix.scenario }}"},
                {"artifact-ids": "${{ needs.build.outputs.msi_archive_id }}",
                 "run-id": "${{ needs.build.outputs.msi_archive_run }}",
                 "github-token": "${{ github.token }}",
                 "merge-multiple": "true",
                 "path": recovery_path},
            ])
            self.assertIn(
                "      - name: Download the exact reusable MSI archive\n"
                "        if: ${{ matrix.scenario != 'fresh' && !startsWith(matrix.scenario, 'v110-') }}\n"
                "        uses: actions/download-artifact@", body,
            )

        def assert_fresh_artifacts(body):
            self.assertCountEqual(artifact_references(body), [
                {"name": fresh_name, "path": "${{ runner.temp }}/fresh-candidate-${{ matrix.kind }}"},
                {"name": journey_name, "path": "${{ runner.temp }}/shadowplayer-journey-probe"},
            ])

        assert_upgrade_artifacts(upgrade)

        assert_fresh_artifacts(fresh)
        self.assertNotEqual(fresh_name, upgrade_name)
        producer = re.fullmatch(r"\$\{\{\s*needs\.([\w-]+)\.outputs\.[\w-]+\s*\}\}", fresh_name)
        self.assertIsNotNone(producer)
        self.assertIn("-FreshOnly", job(producer.group(1)))

        for output in (
            "msi_archive_id: ${{ steps.recovery_identity.outputs.artifact_id }}",
            "msi_archive_run: ${{ steps.recovery_identity.outputs.run_id }}",
            "fresh_package_result: ${{ steps.fresh_package.outcome }}",
            "fresh_upload_result: ${{ steps.fresh_upload.outcome }}",
            "fresh_artifact_name: ${{ steps.fresh_package.outputs.artifact_name }}",
            "fresh_source_sha: ${{ steps.fresh_package.outputs.source_sha }}",
            "journey_sha256: ${{ steps.fresh_package.outputs.journey_sha256 }}",
            "journey_count: ${{ steps.fresh_package.outputs.journey_count }}",
            "journey_upload_result: ${{ steps.journey_upload.outcome }}",
            "SOURCE_SHA: ${{ github.sha }}",
            '"source_sha=$env:SOURCE_SHA"',
            '"shadowplayer-windows-fresh-only-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"',
            "name: " + journey_name,
        ):
            self.assertIn(output, build)
        for guard in (
            "needs.build.outputs.fresh_package_result == 'success'",
            "needs.build.outputs.fresh_upload_result == 'success'",
            "needs.build.outputs.fresh_source_sha == github.sha",
            "format('shadowplayer-windows-fresh-only-{0}-{1}', github.run_id, github.run_attempt)",
            "JOURNEY_SOURCE_SHA: ${{ needs.build.outputs.fresh_source_sha }}",
            "JOURNEY_SHA256: ${{ needs.build.outputs.journey_sha256 }}",
            "JOURNEY_UPLOAD_RESULT: ${{ needs.build.outputs.journey_upload_result }}",
            "$env:JOURNEY_SOURCE_SHA -cne $env:GITHUB_SHA",
            "$env:JOURNEY_UPLOAD_RESULT -cne 'success'",
            "$env:GITHUB_RUN_ATTEMPT",
            "Get-FileHash -LiteralPath $probe -Algorithm SHA256",
        ):
            self.assertIn(guard, fresh)

        invalid = {
            "wrong attempt": fresh.replace("name: " + journey_name,
                                           "name: " + journey_name.replace("github.run_attempt", "github.run_number"), 1),
            "wrong producer": fresh.replace("name: " + fresh_name, "name: " + upgrade_name, 1),
            "recovery ID in fresh": fresh.replace(
                "name: " + fresh_name,
                "artifact-ids: ${{ needs.build.outputs.msi_archive_id }}", 1,
            ),
            "missing download": fresh.replace("uses: actions/download-artifact@", "uses: actions/other@", 1),
            "extra download": fresh + (
                "\n      - name: Unexpected download\n"
                "        uses: actions/download-artifact@v7\n"
                "        with:\n          name: unexpected\n          path: unexpected\n"
            ),
        }
        for reason, body in invalid.items():
            with self.subTest(reason=reason), self.assertRaises(AssertionError):
                assert_fresh_artifacts(body)

        invalid_upgrade = {
            "wrong recovery ID": upgrade.replace(
                "artifact-ids: ${{ needs.build.outputs.msi_archive_id }}",
                "artifact-ids: ${{ needs.build.outputs.artifact_name }}", 1,
            ),
            "wrong recovery run": upgrade.replace(
                "run-id: ${{ needs.build.outputs.msi_archive_run }}",
                "run-id: ${{ github.run_id }}", 1,
            ),
            "wrong recovery path": upgrade.replace(recovery_path, "unexpected", 1),
            "unguarded recovery": upgrade.replace(
                "      - name: Download the exact reusable MSI archive\n"
                "        if: ${{ matrix.scenario != 'fresh' && !startsWith(matrix.scenario, 'v110-') }}\n",
                "      - name: Download the exact reusable MSI archive\n", 1,
            ),
        }
        for reason, body in invalid_upgrade.items():
            with self.subTest(reason=reason), self.assertRaises(AssertionError):
                assert_upgrade_artifacts(body)

        verifier = (BETA_DIR / "installer" / "Test-InstalledCandidate.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Assert-FreshOnlyMsiContract", verifier)
        self.assertIn("0x535001", verifier)
        self.assertIn("GITHUB_JOB -ceq 'installed-fresh'", verifier)

    def test_packaging_spec_declares_two_targets_and_conflict_checks(self):
        spec = (BETA_DIR / "ShadowPlayer.spec").read_text(encoding="utf-8")
        self.assertIn('name="ShadowPlayerEngine"', spec)
        self.assertNotIn('name="ShadowPlayer"', spec)
        for module in ("native_engine", "native_profile", "native_workspace", "native_monitor",
                       "native_visual", "native_devices", "native_update", "upgrade_reset"):
            self.assertIn(f'"shadowplayer_worker.app.{module}"', spec)
        self.assertIn('name="ShadowPlayerPractice"', spec)
        self.assertIn('name="ShadowPlayer_1.1.1_x64"', spec)
        self.assertIn('"ShadowPlayer_1.1.1_x64_notices"', spec)
        self.assertIn('version=str(version_file)', spec)
        self.assertIn('version=str(practice_version_file)', spec)
        self.assertNotIn("console=False", spec)
        self.assertIn("console=True", spec)
        self.assertIn('contents_directory="_internal"', spec)
        self.assertIn('collect_all("PIL")', spec)
        self.assertIn('collect_submodules("shadowplayer_worker")', spec)
        self.assertIn("sys.path.insert(0, str(python_root))", spec)
        self.assertIn("merge_toc(gui_analysis.binaries, practice_analysis.binaries)", spec)
        self.assertIn("merge_data_toc(gui_analysis.datas, practice_analysis.datas)", spec)
        self.assertIn("commit_file", spec)
        self.assertIn('"target" / "release" / "shadowplayer_frame_grid.dll"', spec)
        self.assertIn('binaries=pil_binaries + [(str(native_library), "shadowplayer_native")]', spec)
        self.assertIn("not native_library.is_file()", spec)

    def test_app_and_practice_version_resources_use_the_111_identity(self):
        expected = (
            ("version_info.txt", "ShadowPlayer Engine", "ShadowPlayerEngine.exe"),
            ("version_info_practice.txt", "ShadowPlayer Practice", "ShadowPlayerPractice.exe"),
        )
        for filename, description, executable in expected:
            with self.subTest(filename=filename):
                resource = (BETA_DIR / filename).read_text(encoding="utf-8")
                self.assertIn("filevers=(1, 1, 1, 0)", resource)
                self.assertIn("prodvers=(1, 1, 1, 0)", resource)
                self.assertIn('StringStruct("CompanyName", "KingsleyHK0323")', resource)
                self.assertIn(
                    f'StringStruct("FileDescription", "{description}")', resource
                )
                self.assertIn('StringStruct("FileVersion", "1.1.1.0")', resource)
                self.assertIn(f'StringStruct("OriginalFilename", "{executable}")', resource)
                self.assertIn('StringStruct("ProductName", "ShadowPlayer")', resource)
                self.assertIn('StringStruct("ProductVersion", "1.1.1.0")', resource)
        self.assertEqual(prepare_bundle.VERSION, "1.1.1")
        self.assertEqual(validate_bundle.VERSION, "1.1.1")
        self.assertEqual(stage_bundle.DIST_NAME, "ShadowPlayer_1.1.1_x64")
        self.assertEqual(
            prepare_bundle.NOTICE_STAGE_NAME, "ShadowPlayer_1.1.1_x64_notices"
        )
        self.assertEqual(
            stage_bundle.NOTICE_STAGE_NAME, "ShadowPlayer_1.1.1_x64_notices"
        )
        self.assertEqual(
            prepare_bundle.UPSTREAM_LICENSE_STAGE_NAME,
            "ShadowPlayer_1.1.1_x64_licenses",
        )


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex


# OpenAI-Codex_SourceCode01
# Signature: OpenAI-Codex_SourceCode04, OpenAI-Codex_snapshot111_qa
# OpenAI-Codex_SourceCode02_VideoPackWindows
