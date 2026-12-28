"""Linux app entry contracts. OpenAI-Codex_AppLinux."""

# OpenAI-Codex_PreferenceFix
import ast
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import scope_preview as scope_module
from shadowplayer_worker.app import privacy_notice_ui as notice_ui


class LinuxAppEntryTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode05
    def test_startup_notice_uses_registered_tk_only_on_linux(self):
        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = sorted(
            (node for node in ast.walk(main) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "run_startup_notice"),
            key=lambda node: node.lineno,
        )
        self.assertEqual(len(calls), 2)
        native, registered, ttk = object(), [], object()
        for call, notice_options, expected_options in (
            (calls[0], {}, {}),
            (calls[0], {"storage_available": False}, {"storage_available": False}),
            (calls[1], {}, {"storage_available": False}),
        ):
            self.assertEqual(len(call.args), 3)
            expression = compile(ast.Expression(call), "<notice-call>", "eval")
            for adapter in (None, registered):
                with self.subTest(line=call.lineno, uses_registered_tk=adapter is not None, options=notice_options):
                    notice = Mock(return_value=(False, False))
                    link_open = Mock()
                    result = eval(expression, {"__builtins__": {}}, {
                        "run_startup_notice": notice, "tk": native, "registered_tk": adapter,
                        "ttk": ttk, "webbrowser": SimpleNamespace(open=link_open),
                        "notice_options": notice_options,
                    })
                    self.assertEqual(result, (False, False))
                    notice.assert_called_once_with(
                        native if adapter is None else registered, ttk, link_open, **expected_options,
                    )
                    link_open.assert_not_called()

    # OpenAI-Codex_SourceCode03
    def test_both_startup_notice_paths_distinguish_failure_from_cancel(self):
        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        gates = (
            next(node for node in main.body if isinstance(node, ast.If)
                 and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                         and call.func.id == "notice_is_current" for call in ast.walk(node.test))),
            next(node for node in ast.walk(main) if isinstance(node, ast.If)
                 and ast.unparse(node.test) == "not notice_accepted_this_session"),
        )
        display_message = "ShadowPlayer could not open the startup notice display. Check the graphical session."
        cases = (
            ("dependency", "connection_dependency", False,
             "ShadowPlayer could not load the python-xlib dependency required for the startup notice."),
            ("x11_display", "connection_display", False, display_message),
            ("tk_display", None, True, display_message),
            ("native_rejection", "private backend details", False,
             "ShadowPlayer could not verify the startup notice window."),
            ("missing_diagnostics", None, False,
             "ShadowPlayer could not verify the startup notice window."),
            ("cancel", None, False, None),
        )
        for gate in gates:
            probe = ast.parse("def run_notice_gate():\n    continue_startup()\n")
            probe.body[0].body[:0] = gate.body
            gate_code = compile(probe, "<notice-gate>", "exec")
            for case, reason, display_unavailable, message in cases:
                with self.subTest(line=gate.lineno, case=case):
                    backend = SimpleNamespace(close=Mock())
                    if reason is not None:
                        backend.registration_failure = Mock(return_value=reason)
                    if case == "native_rejection":
                        backend.close.side_effect = OSError("private cleanup details")
                    notice = Mock(return_value=(False, False))
                    if message is not None:
                        notice.side_effect = notice_ui.StartupNoticeWindowError(
                            display_unavailable=display_unavailable,
                        )
                    registered, ttk, link_open = object(), object(), Mock()
                    persist, continue_startup = Mock(), Mock()
                    namespace = {
                        "__builtins__": {},
                        "run_startup_notice": notice,
                        "StartupNoticeWindowError": notice_ui.StartupNoticeWindowError,
                        "_exit_startup_notice_failure": scope_module._exit_startup_notice_failure,
                        "registered_tk": registered,
                        "ttk": ttk,
                        "webbrowser": SimpleNamespace(open=link_open),
                        "notice_path": None,
                        "linux_storage_disabled": True,
                        "profile_read_only": False,
                        "linux_api": backend,
                        "sys": SimpleNamespace(platform="linux"),
                        "complete_notice_decision": persist,
                        "continue_startup": continue_startup,
                    }
                    exec(gate_code, namespace)
                    if message is None:
                        self.assertEqual(namespace["run_notice_gate"](), 0)
                        backend.close.assert_not_called()
                    else:
                        with self.assertRaises(SystemExit) as failure:
                            namespace["run_notice_gate"]()
                        self.assertEqual(failure.exception.code, message)
                        self.assertTrue(failure.exception.__suppress_context__)
                        backend.close.assert_called_once_with()
                    notice.assert_called_once_with(registered, ttk, link_open, storage_available=False)
                    persist.assert_not_called()
                    continue_startup.assert_not_called()
                    link_open.assert_not_called()

    def test_read_only_notice_never_writes_or_resolves_preferences(self):
        # OpenAI-Codex_PreferenceFix: run the production notice body with isolated callbacks.
        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        gate = next(node for node in main.body if isinstance(node, ast.If)
                    and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                            and call.func.id == "notice_is_current" for call in ast.walk(node.test)))
        probe = ast.parse("def run_gate():\n    return True\n")
        probe.body[0].body[:0] = gate.body
        compiled = compile(probe, "<read-only-notice>", "exec")
        for platform in ("win32", "linux"):
            for accepted in (False, True):
                for remember in (False, True):
                    with self.subTest(platform=platform, accepted=accepted, remember=remember):
                        notice = Mock(return_value=(accepted, remember))
                        write = Mock(return_value=False)
                        complete = Mock(return_value=SimpleNamespace(persistence_succeeded=False))
                        env = dict(
                            profile_read_only=True, linux_storage_disabled=False, notice_path=None,
                            notice_storage_warning=False, ensure_profile_write=write,
                            run_startup_notice=notice, complete_notice_decision=complete,
                            registered_tk=None, tk=object(), ttk=object(),
                            webbrowser=SimpleNamespace(open=Mock()), sys=SimpleNamespace(platform=platform),
                            StartupNoticeWindowError=notice_ui.StartupNoticeWindowError,
                            _exit_startup_notice_failure=scope_module._exit_startup_notice_failure,
                            linux_api=None,
                        )
                        exec(compiled, env)
                        self.assertEqual(env["run_gate"](), True if accepted else 0)
                        notice.assert_called_once_with(
                            env["tk"], env["ttk"], env["webbrowser"].open, storage_available=False,
                        )
                        self.assertEqual(write.call_count, int(accepted and remember and platform != "linux"))
                        self.assertEqual(complete.call_count, int(accepted and not remember and platform != "linux"))

    def test_startup_notice_registration_failure_is_not_accepted(self):
        window = Mock()
        # OpenAI-Codex_SourceCode03: a valid notice title cannot override native rejection.
        window.title.return_value = "ShadowPlayer Snapshot v1.1.1 — Terms, privacy and data use"
        adapter = SimpleNamespace(register_tk_window=Mock(return_value=False))
        self.assertFalse(notice_ui._register_startup_window(adapter, window))
        adapter.register_tk_window.assert_called_once_with(window, window.title.return_value)

    def test_unsupported_platform_is_rejected_before_tk_import(self):
        with patch.object(scope_module.sys, "platform", "freebsd"):
            with self.assertRaisesRegex(SystemExit, "Windows or Linux"):
                scope_module.main([])

    def test_linux_tk_factory_registers_its_own_root_with_shadowplayer_class(self):
        for window_class in ("Shadowplayer", "ShadowPlayer"):
            with self.subTest(window_class=window_class):
                root = Mock()
                tkinter_module = SimpleNamespace(Tk=Mock(return_value=root), Label=object())
                api = SimpleNamespace(register_application_window=Mock(return_value=True))
                registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)

                created = registered_tk.Tk()
                title = "ShadowPlayer"
                root.title.return_value = title
                root.winfo_class.return_value = window_class
                root.winfo_ismapped.return_value = 1

                self.assertIs(created, root)
                tkinter_module.Tk.assert_called_once_with(className="ShadowPlayer")
                api.register_application_window.assert_not_called()
                self.assertTrue(registered_tk.register_tk_window(root, title))
                api.register_application_window.assert_called_once_with(root)
                self.assertTrue(registered_tk.last_registered)
                self.assertEqual(registered_tk.last_registration_reason, "registered")
                self.assertIs(registered_tk.Label, tkinter_module.Label)

    def test_failed_window_registration_returns_false_for_caller_cleanup(self):
        root = Mock()
        tkinter_module = SimpleNamespace(Tk=Mock(return_value=root))
        api = SimpleNamespace(register_application_window=Mock(return_value=False))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        root.title.return_value = "ShadowPlayer"
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.return_value = 1

        self.assertIs(registered_tk.Tk(), root)
        self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))

        self.assertFalse(registered_tk.last_registered)
        self.assertEqual(registered_tk.last_registration_reason, "native_rejected")
        api.register_application_window.assert_called_once_with(root)

    def test_failed_native_registration_disables_capture_without_destroying_the_app(self):
        root = Mock()
        registration = SimpleNamespace(register_tk_window=Mock(return_value=False))
        api = SimpleNamespace(close=Mock(), capture_canvas=Mock())

        self.assertFalse(scope_module._register_linux_app_or_disable(
            registration, root, "ShadowPlayer", api,
        ))
        registration.register_tk_window.assert_called_once_with(root, "ShadowPlayer")
        api.close.assert_called_once_with()
        root.destroy.assert_not_called()
        self.assertEqual(
            scope_module._embedded_canvas_capture_options("linux", api, enabled=False), {},
        )
        api.capture_canvas.assert_not_called()

    def test_successful_native_registration_keeps_the_backend(self):
        root = Mock()
        registration = SimpleNamespace(register_tk_window=Mock(return_value=True))
        api = SimpleNamespace(close=Mock())

        self.assertTrue(scope_module._register_linux_app_or_disable(
            registration, root, "ShadowPlayer", api,
        ))
        api.close.assert_not_called()

    def test_registration_rejects_wrong_title_before_mapping_or_backend_call(self):
        root = Mock()
        tkinter_module = SimpleNamespace(Tk=Mock(return_value=root))
        api = SimpleNamespace(register_application_window=Mock(return_value=True))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        root.title.return_value = "Stale title"
        root.winfo_class.return_value = "ShadowPlayer"

        self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))
        self.assertEqual(registered_tk.last_registration_reason, "title_mismatch")

        root.update_idletasks.assert_not_called()
        api.register_application_window.assert_not_called()

    def test_registration_rejects_wrong_window_class_before_backend_call(self):
        for window_class in ("UnexpectedWindowClass", "shadowplayer", "SHADOWPLAYER", "ShadowPlayer "):
            with self.subTest(window_class=window_class):
                root = Mock()
                tkinter_module = SimpleNamespace(Tk=Mock(return_value=root))
                api = SimpleNamespace(register_application_window=Mock(return_value=True))
                registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
                root.title.return_value = "ShadowPlayer"
                root.winfo_class.return_value = window_class
                root.winfo_ismapped.return_value = 1

                self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))

                self.assertEqual(registered_tk.last_registration_reason, "tk_class_mismatch")
                root.update_idletasks.assert_not_called()
                api.register_application_window.assert_not_called()

    def test_registration_waits_for_map_with_a_bounded_tk_timer(self):
        root = Mock()
        marker = Mock()
        tkinter_module = SimpleNamespace(
            Tk=Mock(return_value=root), BooleanVar=Mock(return_value=marker),
        )
        api = SimpleNamespace(register_application_window=Mock(return_value=True))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        root.title.return_value = "ShadowPlayer"
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.side_effect = [0, 1]
        root.bind.return_value = "map-binding"
        root.after.return_value = "map-timeout"
        def notify_mapping(_variable):
            mapped = root.bind.call_args.args[1]
            mapped(SimpleNamespace(widget=Mock()))
            marker.set.assert_not_called()
            mapped(SimpleNamespace(widget=root))
            marker.set.assert_called_once_with(True)

        root.wait_variable.side_effect = notify_mapping

        self.assertTrue(registered_tk.register_tk_window(root, "ShadowPlayer"))

        root.after.assert_called_once()
        self.assertEqual(root.after.call_args.args[0], 1500)
        root.after_cancel.assert_called_once_with("map-timeout")
        root.unbind.assert_called_once_with("<Map>", "map-binding")
        api.register_application_window.assert_called_once_with(root)

    def test_registration_rejects_window_that_stays_unmapped_after_timeout(self):
        root = Mock()
        marker = Mock()
        tkinter_module = SimpleNamespace(
            Tk=Mock(return_value=root), BooleanVar=Mock(return_value=marker),
        )
        api = SimpleNamespace(register_application_window=Mock(return_value=True))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        root.title.return_value = "ShadowPlayer"
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.return_value = 0
        root.bind.return_value = "map-binding"
        root.after.return_value = "map-timeout"
        root.wait_variable.side_effect = lambda _variable: root.after.call_args.args[1]()

        self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))
        self.assertEqual(registered_tk.last_registration_reason, "map_timeout")
        marker.set.assert_called_once_with(True)

        root.after.assert_called_once()
        root.after_cancel.assert_called_once_with("map-timeout")
        root.unbind.assert_called_once_with("<Map>", "map-binding")
        api.register_application_window.assert_not_called()

    def test_canvas_capture_callback_is_added_only_for_linux_embedded_pages(self):
        capture = Mock()
        api = SimpleNamespace(capture_canvas=capture)

        self.assertEqual(
            scope_module._embedded_canvas_capture_options("linux", api),
            {"canvas_capture": capture},
        )
        self.assertEqual(
            scope_module._embedded_canvas_capture_options("win32", api), {},
        )
        with self.assertRaisesRegex(RuntimeError, "canvas capture is unavailable"):
            scope_module._embedded_canvas_capture_options("linux", SimpleNamespace())

    def test_registered_linux_api_supplies_first_embedded_canvas_frame(self):
        root = Mock()
        tkinter_module = SimpleNamespace(Tk=Mock(return_value=root))
        order = []

        class FakeLinuxApi:
            def register_application_window(self, window):
                order.append(("register", window))
                return True

            def capture_canvas(self, xid, expected_size):
                order.append(("capture", xid, expected_size))
                return "synthetic-first-frame"

        api = FakeLinuxApi()
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        root.title.return_value = "ShadowPlayer"
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.return_value = 1

        registered_tk.Tk()
        self.assertTrue(registered_tk.register_tk_window(root, "ShadowPlayer"))
        capture_options = scope_module._embedded_canvas_capture_options("linux", api)
        self.assertIs(capture_options["canvas_capture"].__self__, api)
        frame = capture_options["canvas_capture"](0x1234, (480, 300))

        self.assertEqual(frame, "synthetic-first-frame")
        self.assertEqual(order, [
            ("register", root),
            ("capture", 0x1234, (480, 300)),
        ])

    def test_linux_learning_zip_requires_local_storage_check_before_loading(self):
        validator = Mock()
        storage = ModuleType("shadowplayer_worker.privacy.linux_storage")
        storage.require_local_path = validator
        project = object()
        module_name = "shadowplayer_worker.privacy.linux_storage"

        with patch.dict(sys.modules, {module_name: storage}):
            with patch.object(scope_module.sys, "platform", "linux"):
                with patch.object(scope_module.os, "name", "posix"):
                    with patch(
                        "shadowplayer_worker.learning.learning_package.load_learning_project",
                        return_value=project,
                    ) as loader:
                        result = scope_module.load_local_learning_package(
                            "/tmp/synthetic-learning.zip",
                        )

        self.assertIs(result, project)
        validator.assert_called_once_with("/tmp/synthetic-learning.zip")
        loader.assert_called_once_with("/tmp/synthetic-learning.zip")

    def test_linux_learning_zip_rejection_stops_before_package_loading(self):
        validator = Mock(side_effect=ValueError("synthetic non-local path"))
        storage = ModuleType("shadowplayer_worker.privacy.linux_storage")
        storage.require_local_path = validator
        module_name = "shadowplayer_worker.privacy.linux_storage"

        with patch.dict(sys.modules, {module_name: storage}):
            with patch.object(scope_module.sys, "platform", "linux"):
                with patch.object(scope_module.os, "name", "posix"):
                    with patch(
                        "shadowplayer_worker.learning.learning_package.load_learning_project",
                    ) as loader:
                        with self.assertRaisesRegex(ValueError, "non-local path"):
                            scope_module.load_local_learning_package(
                                "/tmp/synthetic-learning.zip",
                            )

        validator.assert_called_once_with("/tmp/synthetic-learning.zip")
        loader.assert_not_called()

    def test_linux_config_and_state_roots_do_not_duplicate_application_directory(self):
        config_base = Path.cwd() / "synthetic-linux-config"
        state_directory = config_base / "ShadowPlayer"
        notice_path_factory = Mock(return_value=state_directory / "notice-acceptance.json")
        preferences_path_factory = Mock(return_value=state_directory / "app-preferences.json")

        paths = scope_module._platform_local_storage_paths(
            "linux",
            notice_path_factory=notice_path_factory,
            preferences_path_factory=preferences_path_factory,
            linux_config_base_factory=Mock(return_value=config_base),
            linux_state_directory_factory=Mock(return_value=state_directory),
        )

        self.assertEqual(
            paths,
            (state_directory / "notice-acceptance.json",
             state_directory / "app-preferences.json"),
        )
        notice_path_factory.assert_called_once_with(str(config_base))
        preferences_path_factory.assert_called_once_with(str(config_base))

    def test_linux_storage_rejects_inconsistent_state_root_before_building_paths(self):
        config_base = Path.cwd() / "synthetic-linux-config"
        notice_path_factory = Mock()
        preferences_path_factory = Mock()

        with self.assertRaisesRegex(ValueError, "paths are inconsistent"):
            scope_module._platform_local_storage_paths(
                "linux",
                notice_path_factory=notice_path_factory,
                preferences_path_factory=preferences_path_factory,
                linux_config_base_factory=Mock(return_value=config_base),
                linux_state_directory_factory=Mock(return_value=config_base / "Other"),
            )

        notice_path_factory.assert_not_called()
        preferences_path_factory.assert_not_called()

    def test_windows_storage_path_factories_keep_existing_zero_argument_calls(self):
        notice_path = object()
        preferences_path = object()
        notice_path_factory = Mock(return_value=notice_path)
        preferences_path_factory = Mock(return_value=preferences_path)

        paths = scope_module._platform_local_storage_paths(
            "win32",
            notice_path_factory=notice_path_factory,
            preferences_path_factory=preferences_path_factory,
        )

        self.assertEqual(paths, (notice_path, preferences_path))
        notice_path_factory.assert_called_once_with()
        preferences_path_factory.assert_called_once_with()

    def test_linux_private_state_directory_helper_is_platform_scoped(self):
        ensure = Mock()
        state_factory = Mock(return_value=Path.cwd() / "synthetic-state")

        scope_module._ensure_platform_state_directory(
            "win32", ensure_private_directory=ensure, state_directory_factory=state_factory,
        )
        ensure.assert_not_called()
        state_factory.assert_not_called()

        scope_module._ensure_platform_state_directory(
            "linux", ensure_private_directory=ensure, state_directory_factory=state_factory,
        )
        ensure.assert_called_once_with(state_factory.return_value)
        state_factory.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_AppLinux
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01
# OpenAI-Codex_snapshot111_identity
