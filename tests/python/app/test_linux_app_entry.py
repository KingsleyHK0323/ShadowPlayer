"""Linux app entry contracts. OpenAI-Codex_AppLinux."""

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
    def test_startup_notice_uses_registered_tk_only_on_linux(self):
        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)
                 and node.func.id == "run_startup_notice"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0].args), 3)
        choice = calls[0].args[0]
        self.assertIsInstance(choice, ast.IfExp)
        self.assertEqual(ast.dump(choice.test), ast.dump(
            ast.parse("registered_tk is not None", mode="eval").body))
        self.assertEqual(ast.dump(choice.body), ast.dump(ast.Name(id="registered_tk", ctx=ast.Load())))
        self.assertEqual(ast.dump(choice.orelse), ast.dump(ast.Name(id="tk", ctx=ast.Load())))
        expression = compile(ast.Expression(choice), "<notice-choice>", "eval")
        native, registered = object(), object()
        self.assertIs(eval(expression, {"__builtins__": {}},
                           {"tk": native, "registered_tk": registered}), registered)
        self.assertIs(eval(expression, {"__builtins__": {}},
                           {"tk": native, "registered_tk": None}), native)

    def test_startup_notice_registration_failure_is_not_accepted(self):
        window = Mock()
        window.title.return_value = "ShadowPlayer Snapshot v1.0.1"
        adapter = SimpleNamespace(register_tk_window=Mock(return_value=False))
        self.assertFalse(notice_ui._register_startup_window(adapter, window))
        adapter.register_tk_window.assert_called_once_with(window, window.title.return_value)

    def test_unsupported_platform_is_rejected_before_tk_import(self):
        with patch.object(scope_module.sys, "platform", "freebsd"):
            with self.assertRaisesRegex(SystemExit, "Windows or Linux"):
                scope_module.main([])

    def test_linux_tk_factory_registers_its_own_root_with_shadowplayer_class(self):
        root = Mock()
        tkinter_module = SimpleNamespace(Tk=Mock(return_value=root), Label=object())
        api = SimpleNamespace(register_application_window=Mock(return_value=True))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)

        created = registered_tk.Tk()
        title = "ShadowPlayer"
        root.title.return_value = title
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.return_value = 1

        self.assertIs(created, root)
        tkinter_module.Tk.assert_called_once_with(className="ShadowPlayer")
        api.register_application_window.assert_not_called()
        self.assertTrue(registered_tk.register_tk_window(root, title))
        api.register_application_window.assert_called_once_with(root)
        self.assertTrue(registered_tk.last_registered)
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

        self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))

        root.update_idletasks.assert_not_called()
        api.register_application_window.assert_not_called()

    def test_registration_rejects_wrong_window_class_before_backend_call(self):
        root = Mock()
        tkinter_module = SimpleNamespace(Tk=Mock(return_value=root))
        api = SimpleNamespace(register_application_window=Mock(return_value=True))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        root.title.return_value = "ShadowPlayer"
        root.winfo_class.return_value = "UnexpectedWindowClass"

        self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))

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
        root.wait_variable.side_effect = lambda variable: variable.set(True)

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
        root.wait_variable.side_effect = lambda variable: variable.set(True)

        self.assertFalse(registered_tk.register_tk_window(root, "ShadowPlayer"))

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
