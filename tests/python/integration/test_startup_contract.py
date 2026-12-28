"""Check the real first-start import path without opening a window.

Source snapshots used for this test design:
ReleaseIntegration_01 scope_preview.py SHA-256 F219B2F5C3E2E4FD2B948A5F7EE73B05DDF97A41F4719A53C5CCB171CEB9BEA7
ReleaseIdentity_03_02 privacy_notice.py SHA-256 351BCD39323949ED497C8E9210CCE0A6FCAD76907284A0A23BFC1142284BB1BF
ReleaseIdentity_03_02 privacy_notice_ui.py SHA-256 82A039F31EE8770B87FDC20D0F254E9AAA67FB8792F2EC18FAD1F9A2ED858464
BundleEntry_04_01 entry_gui.py SHA-256 B60120F81A73F97E4E00BFF18D658F3C6DAE8A220EA6BDD181AF060506CDA85F
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


def _load_real_startup_modules():
    repository_root = Path(__file__).resolve().parents[3]
    import_roots = (
        repository_root / "src" / "python",
        repository_root / "packaging" / "windows" / "beta",
    )
    for import_root in import_roots:
        if not import_root.is_dir():
            raise AssertionError("A required repository import root is missing.")
        value = str(import_root)
        while value in sys.path:
            sys.path.remove(value)
        sys.path.insert(0, value)

    import ctypes
    import tkinter
    import entry_gui
    from shadowplayer_worker.app import privacy_notice_ui, scope_preview
    from shadowplayer_worker.privacy import privacy_notice

    return SimpleNamespace(
        ctypes=ctypes,
        tkinter=tkinter,
        entry_gui=entry_gui,
        scope_preview=scope_preview,
        privacy_notice=privacy_notice,
        privacy_notice_ui=privacy_notice_ui,
    )


class _FakeDpiApi:
    """Supply a scoped DPI context without calling the Windows API."""

    def __init__(self, ctypes):
        self._ctypes = ctypes
        self.calls = []

        def set_context(context):
            self.calls.append(getattr(context, "value", context))
            return self._ctypes.c_void_p(0x5350)

        self.setter = set_context
        self.user32 = SimpleNamespace(SetThreadDpiAwarenessContext=self.setter)


def _forbid_window(*_args, **_kwargs):
    raise AssertionError("The startup contract test must stop before creating a window.")


def _forbid_windows_adapter(*_args, **_kwargs):
    raise AssertionError("The refusal path must stop before constructing Windows.")


@contextmanager
def _guard_startup(modules, *, notice_response, windows_factory):
    notice_path_token = object()
    dpi = _FakeDpiApi(modules.ctypes)
    with ExitStack() as stack:
        user32_loader = stack.enter_context(
            patch.object(modules.ctypes, "WinDLL", return_value=dpi.user32)
        )
        path_reader = stack.enter_context(patch.object(
            modules.privacy_notice,
            "notice_acceptance_path",
            return_value=notice_path_token,
        ))
        current_reader = stack.enter_context(patch.object(
            modules.privacy_notice, "notice_is_current", return_value=False,
        ))
        decision_writer = stack.enter_context(patch.object(
            modules.privacy_notice,
            "complete_notice_decision",
            return_value=SimpleNamespace(persistence_succeeded=False),
        ))
        startup_notice = stack.enter_context(patch.object(
            modules.privacy_notice_ui, "run_startup_notice", return_value=notice_response,
        ))
        link_opener = stack.enter_context(patch.object(
            modules.scope_preview.webbrowser, "open",
        ))
        windows_adapter = stack.enter_context(patch.object(
            modules.scope_preview, "Windows", side_effect=windows_factory,
        ))
        tk_constructor = stack.enter_context(patch.object(
            modules.tkinter, "Tk", side_effect=_forbid_window,
        ))
        toplevel_constructor = stack.enter_context(patch.object(
            modules.tkinter, "Toplevel", side_effect=_forbid_window,
        ))
        yield SimpleNamespace(
            notice_path_token=notice_path_token,
            dpi=dpi,
            user32_loader=user32_loader,
            path_reader=path_reader,
            current_reader=current_reader,
            decision_writer=decision_writer,
            startup_notice=startup_notice,
            link_opener=link_opener,
            windows_adapter=windows_adapter,
            tk_constructor=tk_constructor,
            toplevel_constructor=toplevel_constructor,
        )


@unittest.skipUnless(sys.platform == "win32", "The frozen startup contract is Windows-specific.")
class WindowsStartupContractTests(unittest.TestCase):
    def _load(self):
        return _load_real_startup_modules()

    def _assert_dpi_context_restored(self, modules, calls, launch_count):
        sentinel = modules.ctypes.c_void_p(-4).value
        expected = [sentinel, 0x5350] * launch_count
        self.assertEqual(calls, expected)

    def test_real_entry_and_scope_main_reach_declined_notice_before_ui(self):
        modules = self._load()
        with _guard_startup(
            modules, notice_response=(False, False), windows_factory=_forbid_windows_adapter,
        ) as guarded:
            with patch.object(sys, "argv", ["entry_gui"]):
                self.assertEqual(modules.entry_gui.main(), 2)
            # The console engine must reject implicit or unsupported launches.
            for arguments in ([], ["--unsupported"], ["--native-engine", "--check"]):
                with self.subTest(arguments=arguments):
                    self.assertEqual(modules.entry_gui.main(arguments), 2)
            guarded.startup_notice.assert_not_called()
            guarded.user32_loader.assert_not_called()
            guarded.path_reader.assert_not_called()
            guarded.windows_adapter.assert_not_called()
            self.assertEqual(modules.scope_preview.main([]), 0)

        self.assertEqual(guarded.startup_notice.call_count, 1)
        self.assertEqual(guarded.path_reader.call_count, 1)
        self.assertEqual(guarded.current_reader.call_count, 1)
        guarded.current_reader.assert_any_call(guarded.notice_path_token)
        guarded.decision_writer.assert_not_called()
        guarded.windows_adapter.assert_not_called()
        guarded.link_opener.assert_not_called()
        guarded.tk_constructor.assert_not_called()
        guarded.toplevel_constructor.assert_not_called()
        self.assertEqual(guarded.user32_loader.call_count, 1)
        self._assert_dpi_context_restored(modules, guarded.dpi.calls, 1)

    def test_engine_routes_only_explicit_arguments_without_legacy_ui(self):
        modules = self._load()
        run_engine = Mock(return_value=7)
        engine_module = SimpleNamespace(run_engine=run_engine)
        with _guard_startup(
            modules, notice_response=(False, False), windows_factory=_forbid_windows_adapter,
        ) as guarded, patch.object(modules.scope_preview, "main", side_effect=_forbid_window) as legacy, \
                patch.dict(sys.modules, {"shadowplayer_worker.app.native_engine": engine_module}), \
                patch.object(modules.entry_gui, "_runtime_self_check", side_effect=(True, False)) as check:
            self.assertEqual(modules.entry_gui.main(["--check"]), 0)
            self.assertEqual(modules.entry_gui.main(["--self-check"]), 2)
            run_engine.assert_not_called()
            self.assertEqual(modules.entry_gui.main(["--native-engine"]), 7)
            self.assertEqual(check.call_count, 2)
            run_engine.assert_called_once_with()
            legacy.assert_not_called()
        guarded.startup_notice.assert_not_called()
        guarded.path_reader.assert_not_called()
        guarded.current_reader.assert_not_called()
        guarded.decision_writer.assert_not_called()
        guarded.user32_loader.assert_not_called()
        guarded.windows_adapter.assert_not_called()
        guarded.link_opener.assert_not_called()
        guarded.tk_constructor.assert_not_called()
        guarded.toplevel_constructor.assert_not_called()
        self._assert_dpi_context_restored(modules, guarded.dpi.calls, 0)

    def test_unremembered_acceptance_stops_at_windows_constructor_seam(self):
        modules = self._load()

        class StopBeforeWindowsAdapter(Exception):
            pass

        def stop_before_adapter(*_args, **_kwargs):
            raise StopBeforeWindowsAdapter

        with _guard_startup(
            modules, notice_response=(True, False), windows_factory=stop_before_adapter,
        ) as guarded:
            with self.assertRaises(StopBeforeWindowsAdapter):
                modules.scope_preview.main([])

        guarded.path_reader.assert_called_once_with()
        guarded.current_reader.assert_called_once_with(guarded.notice_path_token)
        guarded.startup_notice.assert_called_once()
        guarded.decision_writer.assert_called_once_with(
            guarded.notice_path_token, True, False,
        )
        guarded.windows_adapter.assert_called_once_with()
        guarded.link_opener.assert_not_called()
        guarded.tk_constructor.assert_not_called()
        guarded.toplevel_constructor.assert_not_called()
        self.assertEqual(guarded.user32_loader.call_count, 1)
        self._assert_dpi_context_restored(modules, guarded.dpi.calls, 1)


# Signature: OpenAI-Codex_native111_startup_qa
