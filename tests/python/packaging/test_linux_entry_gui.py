"""Offline tests for the Linux GUI self-check. OpenAI-Codex_SourceCode05."""

from contextlib import redirect_stderr, redirect_stdout
import importlib
import importlib.util
from io import StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch
from uuid import uuid4


_ROOT = Path(__file__).resolve().parents[3]
_VISUAL_CHECK = "shadowplayer_worker.learning.visual_package_check"
_NATIVE_CHECK = "shadowplayer_worker.perception.frame_grid_native"
_COMMIT = "0123456789abcdef0123456789abcdef01234567"
_FAILURE = "ShadowPlayer Linux self-check failed.\n"


def _load_linux_entry():
    path = _ROOT / "packaging" / "linux" / "entry_gui.py"
    spec = importlib.util.spec_from_file_location(f"_shadowplayer_linux_entry_gui_{uuid4().hex}", path)
    if spec is None or spec.loader is None:
        raise ImportError("Could not locate the Linux GUI entry")
    module = importlib.util.module_from_spec(spec)
    # Keep the private name out of sys.modules and do not write bytecode to the checkout.
    with patch.object(spec.loader, "set_data"):
        spec.loader.exec_module(module)
    return module


class LinuxEntryGuiTests(unittest.TestCase):
    def setUp(self):
        old_entry = sys.modules.get("entry_gui")
        self.entry = _load_linux_entry()
        self.assertNotIn(self.entry.__name__, sys.modules)
        self.assertIs(sys.modules.get("entry_gui"), old_entry)
        self.runtime_check = self.entry._runtime_self_check

        # Model the installed identity without a display, temporary files, or native imports.
        self.internal = _ROOT / "src" / "python"
        library = self.internal / "shadowplayer_worker"
        tcl = SimpleNamespace(eval=Mock(side_effect={
            "info patchlevel": "8.6.13",
            "info library": str(library),
        }.__getitem__))
        self.modules = {
            "shadowplayer_worker.app.scope_preview": SimpleNamespace(main=Mock()),
            "shadowplayer_worker.practice.practice_host": SimpleNamespace(PracticeHost=Mock()),
            "shadowplayer_worker.practice.practice_target": SimpleNamespace(_main=Mock()),
            "PIL._imaging": object(),
            "shadowplayer_worker.app.native_engine": SimpleNamespace(run_engine=Mock()),
            "shadowplayer_worker.app.native_visual": SimpleNamespace(NativeVisual=Mock()),  # OpenAI-Codex_VisualEntry
            "shadowplayer_worker.app.native_direction": SimpleNamespace(dispatch_direction=Mock()),
            **{f"shadowplayer_worker.app.{name}": object() for name in (
                "native_profile", "native_workspace", "native_monitor", "native_devices",
                "native_update", "upgrade_reset",
            )},
            _NATIVE_CHECK: SimpleNamespace(native_self_check=Mock(return_value=True)),
            "tkinter": SimpleNamespace(Tcl=Mock(return_value=tcl), TclVersion=8.6, TkVersion=8.6),
            "_tkinter": SimpleNamespace(TCL_VERSION="8.6", TK_VERSION="8.6"),
        }
        self.importer = Mock(side_effect=self._import_fixture)

        host = _ROOT / "ShadowPlayer"
        self.enterContext(patch.object(self.entry, "platform", SimpleNamespace(machine=lambda: "AMD64")))
        self.enterContext(patch.object(self.entry, "os", SimpleNamespace(environ={"TK_LIBRARY": str(library)})))
        self.enterContext(patch.object(self.entry, "_bundle_paths", return_value=(host, _ROOT, self.internal)))
        self.enterContext(patch.object(self.entry, "_read_commit_marker", return_value=_COMMIT))
        for name in ("_regular_file", "_path_is_bundle_only", "_xlib_is_bundled", "_notice_is_ready",
                     "_icon_is_ready", "_language_api_is_ready", "_workspace_api_is_ready"):
            self.enterContext(patch.object(self.entry, name, return_value=True))

    def _import_fixture(self, name):
        if name not in self.modules:
            raise ModuleNotFoundError(name)
        return self.modules[name]

    def _check(self):
        return self.runtime_check(
            importer=self.importer, platform_name="linux", pointer_bytes=8,
            frozen=True, version_info=(3, 14, 11),
        )

    def _run_cli(self, flag):
        stdout, stderr = StringIO(), StringIO()
        with (
            patch.object(self.entry, "_runtime_self_check", side_effect=self._check),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            exit_code = self.entry.main([flag])
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_installed_checks_run_the_real_visual_bundle_probe_and_keep_the_output(self):
        with patch.object(sys, "path", [str(self.internal), *sys.path]):
            self.modules[_VISUAL_CHECK] = importlib.import_module(_VISUAL_CHECK)
            expected = (
                '{"schema":1,"app":"ShadowPlayer","commit":"' + _COMMIT
                + '","languages":5,"notice":true,"workspace":true}\n'
            )
            for flag in ("--check", "--self-check"):
                with self.subTest(flag=flag):
                    self.importer.reset_mock()
                    self.assertEqual(self._run_cli(flag), (0, expected, ""))
                    self.assertEqual(self.importer.call_args_list[-1], call(_VISUAL_CHECK))

    def test_missing_broken_and_non_true_visual_probes_keep_the_generic_failure(self):
        probes = (
            ("missing module", None),
            ("missing function", SimpleNamespace()),
            ("non-callable", SimpleNamespace(visual_bundle_ready=True)),
            ("raised", SimpleNamespace(visual_bundle_ready=Mock(side_effect=RuntimeError("private details")))),
            ("false", SimpleNamespace(visual_bundle_ready=Mock(return_value=False))),
            ("none", SimpleNamespace(visual_bundle_ready=Mock(return_value=None))),
            ("truthy integer", SimpleNamespace(visual_bundle_ready=Mock(return_value=1))),
            ("truthy object", SimpleNamespace(visual_bundle_ready=Mock(return_value=object()))),
        )
        for name, module in probes:
            with self.subTest(name=name):
                self.importer.reset_mock()
                if module is None:
                    self.modules.pop(_VISUAL_CHECK, None)
                else:
                    self.modules[_VISUAL_CHECK] = module
                self.assertEqual(self._run_cli("--self-check"), (2, "", _FAILURE))
                self.assertEqual(self.importer.call_args_list[-1], call(_VISUAL_CHECK))
                probe = getattr(module, "visual_bundle_ready", None)
                if callable(probe):
                    probe.assert_called_once_with()

    def test_the_visual_probe_runs_only_after_existing_bundle_and_runtime_checks(self):
        visual = Mock(return_value=True)

        def import_with_order_check(name):
            if name == _VISUAL_CHECK:
                self.entry._read_commit_marker.assert_called_once_with(self.internal)
                self.entry._xlib_is_bundled.assert_called_once_with(self.importer, self.internal)
                self.entry._notice_is_ready.assert_called_once_with(_ROOT)
                self.entry._icon_is_ready.assert_called_once_with(self.importer, self.internal)
                self.modules["tkinter"].Tcl.assert_called_once_with()
                self.entry._language_api_is_ready.assert_called_once_with(self.importer)
                self.entry._workspace_api_is_ready.assert_called_once_with(self.importer)
                return SimpleNamespace(visual_bundle_ready=visual)
            return self._import_fixture(name)

        self.importer.side_effect = import_with_order_check
        self.assertEqual(self._check(), _COMMIT)
        visual.assert_called_once_with()

    # OpenAI-Codex_SourceCode03: a frozen check must use the native probe.
    def test_native_probe_rejects_missing_broken_and_non_true_results(self):
        for name, module in (
            ("missing", None),
            ("missing function", SimpleNamespace()),
            ("non-callable", SimpleNamespace(native_self_check=True)),
            ("false", SimpleNamespace(native_self_check=Mock(return_value=False))),
            ("none", SimpleNamespace(native_self_check=Mock(return_value=None))),
            ("truthy", SimpleNamespace(native_self_check=Mock(return_value=1))),
            ("raised", SimpleNamespace(native_self_check=Mock(side_effect=ValueError("synthetic")))),
        ):
            with self.subTest(name=name):
                if module is None:
                    self.modules.pop(_NATIVE_CHECK, None)
                else:
                    self.modules[_NATIVE_CHECK] = module
                self.importer.reset_mock()
                self.assertEqual(self._run_cli("--self-check"), (2, "", _FAILURE))
                self.assertIn(call(_NATIVE_CHECK), self.importer.call_args_list)
                self.assertNotIn(call(_VISUAL_CHECK), self.importer.call_args_list)
                probe = getattr(module, "native_self_check", None)
                if callable(probe):
                    probe.assert_called_once_with()

    def test_frozen_launch_rejects_an_unavailable_native_grid(self):
        stderr = StringIO()
        with (patch.object(self.entry.sys, "frozen", True, create=True),
              patch.object(self.entry, "_native_grid_is_ready", return_value=False) as probe,
              redirect_stderr(stderr)):
            self.assertEqual(self.entry.main([]), 2)
        probe.assert_called_once_with()
        self.assertEqual(stderr.getvalue(), "ShadowPlayer native frame grid is unavailable.\n")

    def test_linux_spec_bundles_only_the_release_native_grid(self):
        spec = (_ROOT / "packaging" / "linux" / "ShadowPlayer.spec").read_text(encoding="utf-8")
        self.assertIn('"target" / "release" / "libshadowplayer_frame_grid.so"', spec)
        self.assertIn('binaries=pil_binaries + [(str(native_library), "shadowplayer_native")]', spec)
        self.assertIn("not native_library.is_file()", spec)

    def test_existing_failures_do_not_load_the_visual_probe(self):
        for original_guard, rejected in (
            ("_read_commit_marker", None),
            ("_path_is_bundle_only", False),
            ("_xlib_is_bundled", False),
            ("_notice_is_ready", False),
            ("_icon_is_ready", False),
            ("_language_api_is_ready", False),
            ("_workspace_api_is_ready", False),
        ):
            with self.subTest(guard=original_guard), patch.object(self.entry, original_guard, return_value=rejected):
                self.importer.reset_mock()
                self.assertIsNone(self._check())
                self.assertNotIn(call(_VISUAL_CHECK), self.importer.call_args_list)

        self.modules["_tkinter"].TCL_VERSION = "9.0"
        self.importer.reset_mock()
        self.assertIsNone(self._check())
        self.assertNotIn(call(_VISUAL_CHECK), self.importer.call_args_list)

    def test_engine_route_never_opens_the_legacy_gui(self):
        with patch.object(self.entry, "_run_native_engine", return_value=0) as engine:
            self.assertEqual(self.entry.main(["--native-engine"]), 0)
        engine.assert_called_once_with()
        stderr = StringIO()
        with (patch.object(self.entry.sys, "frozen", False, create=True),
              patch.object(self.entry, "_run_native_engine") as engine,
              redirect_stderr(stderr)):
            self.assertEqual(self.entry.main([]), 2)
        engine.assert_not_called()
        self.assertIn("--native-engine", stderr.getvalue())

    def test_native_engine_probe_requires_every_dynamic_module(self):
        self.assertTrue(self.entry._native_engine_is_ready(self.importer))
        for name in ("native_engine", "native_profile", "native_workspace", "native_monitor",
                     "native_direction", "native_visual", "native_devices", "native_update", "upgrade_reset"):
            key = "shadowplayer_worker.app." + name
            with self.subTest(name=name):
                module = self.modules.pop(key)
                self.assertFalse(self.entry._native_engine_is_ready(self.importer))
                self.modules[key] = module
        # A present module without its entry point is incomplete too.
        self.modules["shadowplayer_worker.app.native_visual"] = SimpleNamespace(NativeVisual=None)
        self.assertFalse(self.entry._native_engine_is_ready(self.importer))

    # OpenAI-Codex_PackDirection: Check the entry point without dispatching input.
    def test_direction_entry_must_be_callable_without_being_invoked(self):
        key = "shadowplayer_worker.app.native_direction"
        # OpenAI-Codex_LinuxEntryFixture: Supply the final gate only for this test.
        visual = Mock(return_value=True)
        self.modules[_VISUAL_CHECK] = SimpleNamespace(visual_bundle_ready=visual)
        dispatch = Mock(side_effect=AssertionError("direction dispatch must not run"))
        for name, module in (
            ("missing", None),
            ("absent entry", SimpleNamespace()),
            ("non-callable", SimpleNamespace(dispatch_direction=True)),
            ("callable", SimpleNamespace(dispatch_direction=dispatch)),
        ):
            with self.subTest(name=name):
                if module is None:
                    self.modules.pop(key, None)
                else:
                    self.modules[key] = module
                visual.reset_mock()
                self.assertIs(self.entry._native_engine_is_ready(self.importer), name == "callable")
                self.importer.reset_mock()
                self.assertEqual(self._check(), _COMMIT if name == "callable" else None)
                if name == "callable":
                    self.assertEqual(self.importer.call_args_list[-1], call(_VISUAL_CHECK))
                    visual.assert_called_once_with()
                else:
                    self.assertNotIn(call(_VISUAL_CHECK), self.importer.call_args_list)
                    visual.assert_not_called()
                dispatch.assert_not_called()

    def test_ordinary_notice_count_matches_build_limit_with_native_separate(self):
        # OpenAI-Codex_LinuxNoticeN: the native notice does not consume an ordinary slot.
        from tempfile import TemporaryDirectory

        entry = _load_linux_entry()
        required = ("README.txt", "Python-License", "Tcl-x", "Tk-x", "Pillow-x",
                    "PyInstaller-x", "python-xlib-x", "six-x")
        for count, expected in ((32, True), (64, True), (65, False)):
            with self.subTest(ordinary_count=count), TemporaryDirectory() as raw:
                root = Path(raw).resolve(strict=True)
                (root / "LICENSE").write_bytes(b"license")
                notices = root / "ThirdPartyNotices"
                notices.mkdir()
                for name in required:
                    (notices / name).write_bytes(b"x")
                for index in range(count - len(required)):
                    (notices / f"extra-{index:02d}.txt").write_bytes(b"x")
                (notices / entry.NATIVE_NOTICE_NAME).write_bytes(
                    (entry.NATIVE_NOTICE_HEADER + "notice\n").encode("utf-8")
                )
                self.assertEqual(len(tuple(notices.iterdir())), count + 1)
                self.assertIs(entry._notice_is_ready(root), expected)

    def test_native_notice_has_a_separate_limit_without_relaxing_other_notices(self):
        # OpenAI-Codex_native111_package_contract: use an unpatched entry for real file checks.
        entry = _load_linux_entry()
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve(strict=True)
            (root / "LICENSE").write_bytes(b"license")
            notices = root / "ThirdPartyNotices"
            notices.mkdir()
            for name in ("README.txt", "Python-License", "Tcl-x", "Tk-x", "Pillow-x",
                         "PyInstaller-x", "python-xlib-x", "six-x"):
                (notices / name).write_bytes(b"x")
            native = notices / entry.NATIVE_NOTICE_NAME
            native.write_bytes((entry.NATIVE_NOTICE_HEADER + "notice\n").encode("utf-8"))
            with (patch.object(entry, "MAX_NOTICE_FILE_BYTES", 4),
                  patch.object(entry, "MAX_NOTICE_TOTAL_BYTES", 8),
                  patch.object(entry, "MAX_NATIVE_NOTICE_BYTES", 128)):
                self.assertTrue(entry._notice_is_ready(root))
                with patch.object(entry, "MAX_NOTICE_TOTAL_BYTES", 7):
                    self.assertFalse(entry._notice_is_ready(root))
                with patch.object(entry, "MAX_NOTICE_FILES", 7):
                    self.assertFalse(entry._notice_is_ready(root))
                valid = native.read_bytes()
                for invalid in (valid[:-1], valid + b"bad \n", valid + b"\0\n",
                                valid.replace(b"\n", b"\r\n"), b"\xff\n"):
                    native.write_bytes(invalid)
                    self.assertFalse(entry._notice_is_ready(root))
                native.write_bytes(valid)
                (notices / "other").write_bytes(b"x" * 5)
                self.assertFalse(entry._notice_is_ready(root))
                (notices / "other").unlink()
                native.write_bytes(b"n" * 129)
                self.assertFalse(entry._notice_is_ready(root))
                native.unlink()
                self.assertFalse(entry._notice_is_ready(root))


# Signature: OpenAI-Codex_LinuxPack

# Signature: OpenAI-Codex_LinuxPack
