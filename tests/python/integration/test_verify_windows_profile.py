"""Synthetic contracts for the hosted Windows profile probe. OpenAI-Codex_win_profile_accept."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import verify_windows_profile as probe
else:
    import verify_windows_profile as probe


class WindowsProfileProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "shadowplayer-journey-abcd1234" / "home"
        self.home.mkdir(parents=True)
        for name in probe._DIRS:
            (self.home / name).mkdir()
        for name in ("Local", "Roaming"):
            (self.home / "appdata" / name).mkdir()
        self.env = {
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "TEMP": str(self.home / "tmp"), "TMP": str(self.home / "tmp"),
            "APPDATA": str(self.home / "appdata"), "LOCALAPPDATA": str(self.home / "localappdata"),
            "XDG_CONFIG_HOME": str(self.home / "config"), "XDG_CACHE_HOME": str(self.home / "cache"),
            "XDG_DATA_HOME": str(self.home / "data"), "XDG_STATE_HOME": str(self.home / "state"),
            "XDG_RUNTIME_DIR": str(self.home / "runtime"),
        }

    def test_fresh_synthetic_tree_is_accepted(self):
        probe._validate_home(self.home, self.root, self.env)

    def test_real_or_mismatched_locations_are_rejected_before_inspection(self):
        for home, root, env in (
            (self.home, self.root / "other", self.env),
            (self.home / "other", self.root, self.env),
            (self.home, self.root, dict(self.env, LOCALAPPDATA=str(self.root))),
            (self.home, self.root, dict(self.env, HOME="")),
            (self.home, self.root, {key: value for key, value in self.env.items() if key != "TMP"}),
        ):
            with self.subTest(home=home, root=root):
                with self.assertRaises((ValueError, OSError)):
                    probe._validate_home(home, root, env)

    def test_unexpected_state_is_rejected_without_reading_it(self):
        marker = self.home / "localappdata" / "unexpected.json"
        marker.write_bytes(b"synthetic")
        with self.assertRaises(ValueError):
            probe._validate_home(self.home, self.root, self.env)
        self.assertEqual(marker.read_bytes(), b"synthetic")

    def test_nested_appdata_and_extra_home_entries_are_rejected(self):
        marker = self.home / "appdata" / "Local" / "unexpected.json"
        marker.write_bytes(b"synthetic")
        with self.assertRaises(ValueError):
            probe._validate_home(self.home, self.root, self.env)
        marker.unlink()
        (self.home / "extra").mkdir()
        with self.assertRaises(ValueError):
            probe._validate_home(self.home, self.root, self.env)

    def test_only_fixed_codes_cross_process_boundary(self):
        for code in probe._OK:
            self.assertTrue(probe._valid_code(code))
        for stage in probe._STAGES:
            for kind in probe._KINDS:
                self.assertTrue(probe._valid_code("source_" + stage + "_" + kind))
        for code in ("", "source_check_private", "source_check_other\n", "C:\\private", "source_ok"):
            self.assertFalse(probe._valid_code(code))

    def test_error_classification_never_returns_exception_text(self):
        error = OSError("synthetic private detail")
        self.assertEqual(probe._error_code("prepare", error), "source_prepare_os")
        error.winerror = 5
        self.assertEqual(probe._error_code("startup", error), "source_startup_win5")
        error.winerror = 3
        self.assertEqual(probe._error_code("startup", error), "source_startup_win3")
        self.assertEqual(probe._error_code("check", ValueError("synthetic")), "source_check_other")

    def test_fresh_view_rejects_consent_type_and_stamp_changes(self):
        view = dict(reset=False, accepted=False, updates=False, lang=0, remember=False, stamp="a" * 64)
        self.assertTrue(probe._fresh_view(view))
        for key, value in (("reset", True), ("accepted", True), ("updates", True),
                           ("lang", False), ("remember", True), ("stamp", "bad")):
            with self.subTest(key=key):
                self.assertFalse(probe._fresh_view(dict(view, **{key: value})))
        self.assertFalse(probe._fresh_view(dict(view, extra=1)))

    def test_source_probe_refuses_nonisolated_or_nonwindows_execution(self):
        with patch.object(probe.sys, "platform", "linux"):
            self.assertEqual(probe._source_probe(self.root, self.home), "source_guard_other")

    def test_regular_rejects_relative_and_parent_traversal(self):
        for path in (Path("relative"), self.home / ".." / "home"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    probe._regular(path, directory=True)

    def test_source_checks_repeat_and_close_without_accepting(self):
        from types import SimpleNamespace

        view = dict(reset=False, accepted=False, updates=False, lang=0, remember=False, stamp="a" * 64)
        source = Path(probe.__file__).absolute().parents[3] / "src" / "python"
        directory = self.home / "localappdata" / "ShadowPlayer"
        calls = []

        class ResetError(Exception):
            pass

        class ProfileError(Exception):
            pass

        class Profile:
            def handle(self, operation, params):
                calls.append((operation, params))
                return dict(view)

            def close(self):
                calls.append(("close", {}))

        reset = SimpleNamespace(
            __file__=str(source / "shadowplayer_worker/app/upgrade_reset.py"), ResetError=ResetError,
            _startup_profile_directory=lambda: (directory, True),
            prepare_upgrade_reset=lambda: SimpleNamespace(directory=directory, items=(), completed=False,
                                                           journal=None, read_only=True),
            read_only_preferences=lambda plan: {"storage_consent": False, "notice_current": False},
        )
        native = SimpleNamespace(__file__=str(source / "shadowplayer_worker/app/native_profile.py"),
                                 ProfileError=ProfileError, NativeProfile=Profile)
        with patch.object(probe.sys, "platform", "win32"), \
                patch.object(probe.sys, "flags", SimpleNamespace(isolated=1)), \
                patch.object(probe.sys, "dont_write_bytecode", True), \
                patch.object(probe.sys, "path", list(probe.sys.path)), \
                patch.object(probe, "_validate_home"), \
                patch.object(probe, "_regular", side_effect=lambda path, **kwargs: path), \
                patch.object(probe.importlib, "import_module", side_effect=(reset, native)):
            self.assertEqual(probe._source_probe(self.root, self.home), "source_ok_readonly")
        self.assertEqual(calls, [("profile_check", {}), ("profile_check", {}), ("close", {})])

    def test_bounded_process_rejects_extra_or_stderr_output(self):
        import io
        from types import SimpleNamespace

        def child(stdout, stderr):
            return SimpleNamespace(stdout=io.BytesIO(stdout), stderr=io.BytesIO(stderr),
                                   wait=lambda timeout: 0, poll=lambda: 0, returncode=0,
                                   kill=lambda: None)

        for stdout, stderr in ((b"x" * (probe._LIMIT + 1), b""), (b"source_ok_readonly\n", b"detail")):
            with self.subTest(stdout_size=len(stdout), stderr_size=len(stderr)):
                with patch.object(probe.subprocess, "Popen", return_value=child(stdout, stderr)):
                    with self.assertRaises(ValueError):
                        probe._bounded_process(["synthetic"], {}, 1)
