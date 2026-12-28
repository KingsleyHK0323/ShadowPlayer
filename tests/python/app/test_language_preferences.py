"""Display-language preference tests. OpenAI-Codex."""

# OpenAI-Codex_PreferenceFix
import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import scope_preview


LANGUAGE_NAMES = {
    "en-GB": "English (UK)",
    "en-US": "English (US)",
    "zh-HK": "繁體中文（香港）",
    "zh-TW": "繁體中文（台灣）",
    "zh-CN": "简体中文",
}


class _Language:
    LANGUAGE_NAMES = LANGUAGE_NAMES

    def __init__(self):
        self.selected = "en-US"
        self.calls = []
        self.serial = 0

    def select(self, code):
        if code not in self.LANGUAGE_NAMES:
            raise ValueError("Unsupported language")
        self.selected = code
        self.calls.append(code)
        self.serial += 1

    def selection_serial(self):
        return self.serial


class _Controller:
    def __init__(self):
        self.refresh_count = 0

    def refresh(self):
        self.refresh_count += 1


class DisplayLanguagePreferenceTests(unittest.TestCase):
    def _write_document(self, path, **changes):
        document = {
            "schema": scope_preview.APP_PREFERENCE_SCHEMA,
            "storage_consent": True,
            "sidebar_mode": "quick_links",
            "recent_projects": [],
        }
        document.update(changes)
        path.write_text(json.dumps(document), encoding="utf-8")

    def test_saved_language_requires_consent_schema_sidebar_and_supported_code(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self._write_document(path, display_language="zh-HK")
            self.assertEqual(scope_preview.load_saved_display_language(path), "zh-HK")

            self._write_document(path, storage_consent=False, display_language="zh-HK")
            self.assertIsNone(scope_preview.load_saved_display_language(path))
            self._write_document(path, sidebar_mode="invalid", display_language="zh-HK")
            self.assertIsNone(scope_preview.load_saved_display_language(path))
            self._write_document(path, schema="unexpected", display_language="zh-HK")
            self.assertIsNone(scope_preview.load_saved_display_language(path))
            self._write_document(path, display_language="zh-CN-extended")
            self.assertIsNone(scope_preview.load_saved_display_language(path))

    def test_saved_language_read_does_not_inspect_recent_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self._write_document(
                path,
                display_language="en-GB",
                recent_projects=[{"path": "deliberately-invalid-and-unused"}],
            )
            with patch.object(Path, "is_file", side_effect=AssertionError("path scan")):
                self.assertEqual(scope_preview.load_saved_display_language(path), "en-GB")

    def test_invalid_and_oversized_files_use_the_default_language(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            path.write_bytes(b"not-json")
            self.assertIsNone(scope_preview.load_saved_display_language(path))
            path.write_bytes(b" " * (16 * 1024 + 1))
            self.assertIsNone(scope_preview.load_saved_display_language(path))
            self.assertIsNone(scope_preview.load_saved_display_language(None))
            self.assertEqual(scope_preview._startup_display_language(None), "en-US")
            self.assertEqual(scope_preview._startup_display_language("unsupported"), "en-US")
            self.assertEqual(scope_preview._startup_display_language("zh-TW"), "zh-TW")

    def test_preference_reader_reads_only_the_bounded_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            path.write_bytes(b" " * (16 * 1024 + 200))
            read_sizes = []
            original_open = Path.open

            class TrackingReader:
                def __init__(self, stream):
                    self.stream = stream

                def __enter__(self):
                    self.stream.__enter__()
                    return self

                def __exit__(self, *args):
                    return self.stream.__exit__(*args)

                def read(self, size=-1):
                    read_sizes.append(size)
                    return self.stream.read(size)

            def tracked_open(target, mode="r", *args, **kwargs):
                return TrackingReader(original_open(target, mode, *args, **kwargs))

            with patch.object(Path, "open", new=tracked_open):
                self.assertIsNone(scope_preview.load_saved_display_language(path))
            self.assertEqual(read_sizes, [16 * 1024 + 1])

    def test_saved_language_applies_only_when_notice_selection_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self._write_document(path, display_language="zh-HK")
            language = _Language()
            language.select("en-US")
            initial_serial = language.selection_serial()
            saved_code = scope_preview.load_saved_display_language(path)

            self.assertEqual(
                scope_preview._apply_saved_startup_language(
                    language, initial_serial, saved_code,
                ),
                "zh-HK",
            )
            self.assertEqual(language.selected, "zh-HK")
            self.assertEqual(language.calls, ["en-US", "zh-HK"])

    def test_explicit_notice_language_including_en_us_wins_over_saved_language(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self._write_document(path, display_language="zh-HK")
            for selected_code in ("zh-TW", "en-US"):
                with self.subTest(selected_code=selected_code):
                    language = _Language()
                    language.select("en-US")
                    initial_serial = language.selection_serial()
                    language.select(selected_code)
                    saved_code = scope_preview.load_saved_display_language(path)

                    self.assertEqual(
                        scope_preview._apply_saved_startup_language(
                            language, initial_serial, saved_code,
                        ),
                        "zh-HK",
                    )
                    self.assertEqual(language.selected, selected_code)

    def test_notice_override_is_not_saved_by_recent_project_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self._write_document(path, display_language="zh-HK")
            language = _Language()
            language.select("en-US")
            initial_serial = language.selection_serial()
            language.select("en-US")
            persisted_language = scope_preview._apply_saved_startup_language(
                language,
                initial_serial,
                scope_preview.load_saved_display_language(path),
            )
            recent_row = {
                "path": str(Path(directory) / "sample.zip"),
                "sample_count": 3,
                "updated_at": "2026-12-21T12:00:00+08:00",
            }

            self.assertTrue(scope_preview.save_app_preferences(
                path, "recent_projects", True, [recent_row],
                display_language=persisted_language,
            ))
            self.assertEqual(language.selected, "en-US")
            self.assertEqual(scope_preview.load_saved_display_language(path), "zh-HK")

    def test_notice_decline_returns_before_preferences_path_or_file_read(self):
        # OpenAI-Codex_SourceCode05
        source = Path(scope_preview.__file__).read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(node for node in module.body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "main")
        gate = next(node for node in main.body if isinstance(node, ast.If)
                    and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                            and call.func.id == "notice_is_current" for call in ast.walk(node.test)))
        condition = compile(ast.Expression(gate.test), "<notice-condition>", "eval")
        for read_only in (False, True):
            for stored in (False, True):
                for local_current in (False, True):
                    with self.subTest(read_only=read_only, stored=stored, local_current=local_current):
                        notice_current = Mock(return_value=local_current)
                        namespace = {
                            "__builtins__": {}, "profile_read_only": read_only,
                            "read_only_preferences": {"notice_current": stored},
                            "notice_is_current": notice_current, "notice_path": "synthetic-notice",
                        }
                        self.assertIs(eval(condition, namespace), not (stored if read_only else local_current))
                        if read_only:
                            notice_current.assert_not_called()
                        else:
                            notice_current.assert_called_once_with("synthetic-notice")
        decline = next(node for node in gate.body if isinstance(node, ast.If)
                       and ast.unparse(node.test) == "not accepted")
        declined_returns = [
            node for node in decline.body if isinstance(node, ast.Return)
            and isinstance(node.value, ast.Constant) and node.value.value == 0
        ]
        self.assertEqual(len(declined_returns), 1)
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)]
        resolvers = sorted((node for node in calls if node.func.id == "_platform_local_storage_paths"),
                           key=lambda node: node.lineno)
        self.assertEqual(len(resolvers), 2)
        first = {item.arg: item.value for item in resolvers[0].keywords}
        second = {item.arg: item.value for item in resolvers[1].keywords}
        self.assertIsInstance(first["preferences_path_factory"], ast.Constant)
        self.assertIsNone(first["preferences_path_factory"].value)
        self.assertIsInstance(second["notice_path_factory"], ast.Constant)
        self.assertIsNone(second["notice_path_factory"].value)
        self.assertIsInstance(second["preferences_path_factory"], ast.Name)
        self.assertEqual(second["preferences_path_factory"].id, "app_preferences_path")
        default_reset = next(node for node in ast.walk(main) if isinstance(node, ast.Call)
                             and isinstance(node.func, ast.Attribute) and node.func.attr == "select"
                             and isinstance(node.func.value, ast.Name) and node.func.value.id == "language"
                             and len(node.args) == 1 and isinstance(node.args[0], ast.Constant)
                             and node.args[0].value == "en-US")
        serial_read = next(node for node in ast.walk(main) if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Attribute) and node.func.attr == "selection_serial"
                           and isinstance(node.func.value, ast.Name) and node.func.value.id == "language")
        self.assertLess(default_reset.lineno, serial_read.lineno)
        self.assertLess(serial_read.lineno, resolvers[0].lineno)
        self.assertLess(resolvers[0].lineno, gate.lineno)
        self.assertLess(declined_returns[0].lineno, resolvers[1].lineno)
        for name in ("app_preferences_path", "Windows"):
            references = [node for node in ast.walk(main) if isinstance(node, ast.Name)
                          and isinstance(node.ctx, ast.Load) and node.id == name]
            self.assertTrue(references)
            self.assertTrue(all(node.lineno > declined_returns[0].lineno for node in references))
        for name in ("load_saved_display_language", "load_app_preferences", "_create_platform_runtime"):
            matching = [node for node in calls if node.func.id == name]
            self.assertTrue(matching)
            self.assertTrue(all(node.lineno > declined_returns[0].lineno for node in matching))

    def test_fixed_choice_bindings_preserve_selection_logic_and_handlers(self):
        source = Path(scope_preview.__file__).read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(
            node for node in module.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "main"
        )
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)]
        bindings = {
            tuple(arg.id for arg in node.args if isinstance(arg, ast.Name))
            for node in calls
            if isinstance(node.func, ast.Name)
            and node.func.id == "bind_display_choices"
        }
        expected_bindings = {
            ("bar_direction_box", "bar_direction_var"),
            ("visual_action_source_combo", "visual_action_source"),
            ("timing_choice",), ("view_choice",), ("source_choice",),
        }
        self.assertTrue(expected_bindings.issubset(bindings))
        indexed_choice_names = {"timing_choice", "view_choice", "source_choice"}
        current_choices = {
            node.func.value.id
            for node in calls
            if isinstance(node.func, ast.Attribute)
            and node.func.attr == "current"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in indexed_choice_names
        }
        self.assertEqual(current_choices, indexed_choice_names)

        action_binding = next(
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and node.func.attr == "bind"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "visual_action_source_combo"
        )
        self.assertTrue(any(
            keyword.arg == "add"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value == "+"
            for keyword in action_binding.keywords
        ))
        self.assertLess(
            next(node.lineno for node in calls
                 if isinstance(node.func, ast.Name)
                 and node.func.id == "bind_display_choices"
                 and node.args
                 and isinstance(node.args[0], ast.Name)
                 and node.args[0].id == "visual_action_source_combo"),
            action_binding.lineno,
        )
        direct_combo_gets = [
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in {
                "bar_direction_box", "visual_action_source_combo",
                "timing_choice", "view_choice", "source_choice",
            }
        ]
        self.assertEqual(direct_combo_gets, [])

    def test_omitting_language_preserves_the_legacy_preference_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self.assertTrue(scope_preview.save_app_preferences(path, "quick_links", True))
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(document), {"schema", "storage_consent", "sidebar_mode", "recent_projects"},
            )
            self.assertTrue(scope_preview.save_app_preferences(path, "quick_links", False))
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(document), {"schema", "storage_consent"})

    def test_language_is_saved_only_with_explicit_storage_consent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self.assertTrue(scope_preview.save_app_preferences(
                path, "recent_projects", True, (), display_language="zh-TW",
            ))
            self.assertEqual(scope_preview.load_saved_display_language(path), "zh-TW")
            self.assertTrue(scope_preview.save_app_preferences(
                path, "recent_projects", False, (), display_language="zh-HK",
            ))
            self.assertIsNone(scope_preview.load_saved_display_language(path))
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("display_language", document)

    def test_recent_metadata_updates_preserve_the_saved_language(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            saved_row = {
                "path": str(Path(directory) / "sample.zip"),
                "sample_count": 2,
                "updated_at": "2026-12-21T12:00:00+08:00",
            }
            self.assertTrue(scope_preview.save_app_preferences(
                path, "recent_projects", True, [saved_row], display_language="zh-HK",
            ))
            self.assertTrue(scope_preview.save_app_preferences(
                path, "recent_projects", True, [saved_row], display_language="zh-HK",
            ))
            self.assertTrue(scope_preview.save_app_preferences(
                path, "quick_links", True, [], display_language="zh-HK",
            ))
            self.assertEqual(scope_preview.load_saved_display_language(path), "zh-HK")
            self.assertEqual(scope_preview.load_app_preferences(path)["recent_projects"], [])

    def test_invalid_language_is_rejected_without_replacing_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self.assertTrue(scope_preview.save_app_preferences(
                path, "quick_links", True, (), display_language="en-US",
            ))
            original = path.read_bytes()
            with self.assertRaises(ValueError):
                scope_preview.save_app_preferences(
                    path, "quick_links", True, (), display_language="en-CA",
                )
            self.assertEqual(path.read_bytes(), original)

    def test_display_name_application_changes_language_and_refreshes_controller(self):
        language = _Language()
        controller = _Controller()
        self.assertEqual(
            scope_preview._apply_display_language_choice(
                LANGUAGE_NAMES["zh-HK"], language, controller,
            ),
            "zh-HK",
        )
        self.assertEqual(language.selected, "zh-HK")
        self.assertEqual(language.calls, ["zh-HK"])
        self.assertEqual(controller.refresh_count, 1)

    def test_display_name_resolution_requires_one_exact_supported_name(self):
        self.assertEqual(
            scope_preview._display_language_code_for_name("English (US)", LANGUAGE_NAMES),
            "en-US",
        )
        with self.assertRaises(ValueError):
            scope_preview._display_language_code_for_name("English", LANGUAGE_NAMES)
        with self.assertRaises(ValueError):
            scope_preview._display_language_code_for_name(
                "Same name", {"en-GB": "Same name", "en-US": "Same name"},
            )


if __name__ == "__main__":
    unittest.main()
