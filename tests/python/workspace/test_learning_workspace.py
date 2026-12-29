# OpenAI-Codex_EditorExactU
"""Offline tests for bounded local learning-workspace operations.

OpenAI-Codex_beta_workspace
OpenAI-Codex
OpenAI-Codex_SourceCode02
OpenAI-Codex_SourceCode04
"""

from contextlib import contextmanager
import hashlib
import ast
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.workspace.learning_workspace import (
    ExportRollbackIncomplete,
    WorkspaceConflict,
    WorkspaceError,
    check_file_integrity,
    create_file,
    create_folder,
    diff_text,
    ensure_formatted_document_fits,
    export_entries,
    export_folder,
    export_file,
    execute_export_plan,
    execute_import_plan,
    format_document_text,
    has_recoverable_deletions,
    import_folder,
    import_entries,
    import_file,
    list_recoverable_deletions,
    move_entries,
    move_entry,
    normalize_root,
    open_document,
    plan_export_entries,
    plan_export_file,
    plan_import_entries,
    rename_entry,
    restore_recoverable_item,
    resolve_in_root,
    save_document,
    scan_workspace,
    sort_entries,
    summarize_workspace,
    trash_entries,
    trash_entry,
    undo_last_delete,
    validate_document_text,
)
from shadowplayer_worker.learning import learning_package as package
from shadowplayer_worker.learning.learning_review import examples_from_rows
from shadowplayer_worker.app import display_language
from shadowplayer_worker.workspace import learning_workspace as workspace_api
from shadowplayer_worker.workspace import learning_workspace_drop as drop_api
from shadowplayer_worker.workspace import learning_workspace_store as store_api
from shadowplayer_worker.privacy import verified_storage
from shadowplayer_worker.app.learning_workspace_ui import LearningWorkspacePanel
from shadowplayer_worker.app.scope_preview import append_bounded_log
from shadowplayer_worker.teaching.visual_teaching import VisualExample, VisualFeature


class LearningWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "game-data"
        self.root.mkdir()

    def _visual_feature(self):
        return VisualFeature(
            (80,) * 384, (80, 40) * 24, 1000, 100, 20, None,
        )

    def _sqlite_database(self, name):
        connection = sqlite3.connect(":memory:")
        try:
            if (not callable(getattr(connection, "serialize", None))
                    or not callable(getattr(connection, "deserialize", None))):
                self.skipTest("This Python sqlite3 build lacks serialize/deserialize support")
        finally:
            connection.close()
        return store_api.create_database(self.root, self.root / name)

    def _visual_projects(self):
        feature = self._visual_feature()
        region = (0.1, 0.1, 0.2, 0.2)
        return (
            (
                VisualExample(1, feature, 1, "occupied", 0, 1, -1.0, region, "keyboard"),
                VisualExample(2, feature, 2, "empty", 50, 1, 0.0, region, "keyboard"),
            ),
            (
                VisualExample(1, feature, 1, "open", 0, 1, 1.0, region, "keyboard"),
                VisualExample(2, feature, 1, "open", 50, 1, 1.0, region, "keyboard"),
            ),
        )

    def _trained_workspace_policy(self):
        policy = package.PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            policy.record(index / 20, (index % 4) * 20, (index % 3) * 15, action)
        self.assertTrue(policy.train())
        return policy

    def _v7_preview(self):
        sources = ("manual_keyboard",) * 20
        return package.prepare_multi_visual_bundle_preview(
            self._trained_workspace_policy(),
            source_category="manual_keyboard",
            consent_scope="this_local_export_only",
            sample_sources=sources,
            visual_projects=self._visual_projects(),
        )

    def test_root_and_path_boundary_checks(self):
        self.assertEqual(normalize_root(self.root), self.root.resolve())
        with self.assertRaises(WorkspaceError):
            resolve_in_root(self.root, "../outside.json")
        with self.assertRaises(WorkspaceError):
            resolve_in_root(self.root, self.base / "outside.json", allow_missing=True)
        with self.assertRaises(WorkspaceError):
            normalize_root(self.root / "missing")

    # OpenAI-Codex
    def test_resolve_in_root_accepts_the_unnormalized_temp_name(self):
        raw_root = Path(self.temp.name) / "Unnormalized Long Root"
        raw_root.mkdir()
        canonical_root = normalize_root(raw_root)
        raw_path = raw_root / "direct.json"
        raw_path.write_text('{"value":1}', encoding="utf-8")

        resolved = resolve_in_root(canonical_root, raw_path)
        self.assertEqual(resolved, (canonical_root / raw_path.name).resolve())

    # OpenAI-Codex
    def test_resolve_in_root_accepts_a_short_spelling_of_the_selected_root(self):
        if os.name != "nt":
            self.skipTest("Windows short-path aliases are unavailable")
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_short_path_name = kernel32.GetShortPathNameW
        get_short_path_name.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
        get_short_path_name.restype = ctypes.c_uint32
        buffer = ctypes.create_unicode_buffer(32768)
        root = self.root.resolve()
        length = get_short_path_name(str(root), buffer, len(buffer))
        if length == 0 or length >= len(buffer):
            self.skipTest("The selected workspace has no short-path spelling")
        short_root = Path(buffer.value)
        if os.path.normcase(str(short_root)) == os.path.normcase(str(root)):
            self.skipTest("This volume does not expose a distinct short-path spelling")

        alias_path = short_root / "short-alias.json"
        alias_path.write_text('{"alias":true}', encoding="utf-8")
        self.assertEqual(resolve_in_root(self.root, alias_path), alias_path.resolve())

    # OpenAI-Codex
    def test_resolve_in_root_matches_one_short_ancestor_with_long_suffix(self):
        canonical_root = self.base / "Long User Folder" / "game-data"
        canonical_root.mkdir(parents=True)
        canonical_root = normalize_root(canonical_root)
        canonical_path = canonical_root / "mixed-alias.json"
        canonical_path.write_text('{"value":1}', encoding="utf-8")

        root_parts = list(canonical_root.parts)
        alias_index = next(
            index for index, part in enumerate(root_parts)
            if part.casefold() == "long user folder"
        )
        short_components = list(root_parts)
        short_components[alias_index] = "LONGUS~1"
        mixed_parts = list(root_parts)
        mixed_parts[alias_index] = "LONGUS~1"
        mixed_root = Path(root_parts[0], *mixed_parts[1:])
        mixed_path = mixed_root / canonical_path.name
        original_resolve = type(mixed_path).resolve

        def resolve_path(path, *, strict=False):
            if path == mixed_path:
                return original_resolve(canonical_path, strict=strict)
            return original_resolve(path, strict=strict)

        with patch.object(
            workspace_api, "_windows_short_components",
            return_value=tuple(short_components),
        ):
            with patch.object(type(mixed_path), "resolve", new=resolve_path):
                resolved = resolve_in_root(canonical_root, mixed_path)

        self.assertEqual(resolved, canonical_path.resolve())
        self.assertNotEqual(resolved, mixed_path)

        wrong_parts = list(mixed_parts)
        wrong_parts[alias_index] = "OTHER~1"
        wrong_path = Path(root_parts[0], *wrong_parts[1:]) / canonical_path.name
        with patch.object(
            workspace_api, "_windows_short_components",
            return_value=tuple(short_components),
        ):
            with self.assertRaises(WorkspaceError):
                resolve_in_root(canonical_root, wrong_path)

    def test_scanning_filters_sorts_and_hides_recovery_directories(self):
        folder = self.root / "Run A"
        folder.mkdir()
        (folder / "z.json").write_text('{"z":1}', encoding="utf-8")
        (folder / "a.jsonl").write_text('{"a":1}\n', encoding="utf-8")
        (folder / "model.zip").write_bytes(b"synthetic zip marker")
        (folder / "readme.txt").write_text("data", encoding="utf-8")
        (self.root / ".shadowplayer-backups").mkdir()
        (self.root / ".shadowplayer-backups" / "private.json").write_text("{}", encoding="utf-8")

        listing = scan_workspace(self.root, filter_kind="json", query="z.json")
        relatives = {entry.relative for entry in listing.entries}
        self.assertEqual(relatives, {"Run A", "Run A/z.json"})
        siblings = scan_workspace(self.root / "Run A").entries
        self.assertEqual([item.path.name for item in sort_entries(siblings, "name")],
                         ["a.jsonl", "model.zip", "readme.txt", "z.json"])
        self.assertNotIn(".shadowplayer-backups/private.json", {
            entry.relative for entry in scan_workspace(self.root).entries
        })
        self.assertIn("Run A/model.zip", {
            entry.relative for entry in scan_workspace(self.root, filter_kind="zip").entries
        })

    # OpenAI-Codex_SourceCode03
    def test_scan_cancels_without_reading_the_tail_and_closes_the_stream(self):
        cancelled = False
        closed = False
        seen = []

        def entries():
            nonlocal cancelled
            for name in ("a.json", "b.json", "c.json"):
                seen.append(name)
                if len(seen) == 2:
                    cancelled = True
                yield SimpleNamespace(name=name)

        @contextmanager
        def synthetic_scan(folder):
            nonlocal closed
            self.assertEqual(folder, self.root)
            try:
                yield entries()
            finally:
                closed = True

        with patch.object(workspace_api, "_scan_directory", synthetic_scan):
            with self.assertRaises(workspace_api.WorkspaceScanCancelled):
                scan_workspace(self.root, is_cancelled=lambda: cancelled)
        self.assertEqual(seen, ["a.json", "b.json"])
        self.assertTrue(closed)

    # OpenAI-Codex_SourceCode03
    def test_scan_closes_the_stream_on_listing_failure(self):
        closed = False

        def entries():
            yield SimpleNamespace(name="first.json")
            raise OSError("synthetic private path")

        @contextmanager
        def failing_scan(folder):
            nonlocal closed
            try:
                yield entries()
            finally:
                closed = True

        with patch.object(workspace_api, "_scan_directory", failing_scan):
            with self.assertRaises(WorkspaceError) as result:
                scan_workspace(self.root)
        self.assertTrue(closed)
        self.assertEqual(str(result.exception), "This workspace folder could not be read. Refresh to try again.")
        self.assertTrue(result.exception.__suppress_context__)

    # OpenAI-Codex_SourceCode03
    def test_bounded_scan_preserves_sorted_prefix_and_ignored_entries(self):
        for name in ("c.json", "a.json", "b.json", ".shadowplayer-transfer-hidden"):
            (self.root / name).write_text("{}", encoding="utf-8")
        (self.root / ".shadowplayer-backups").mkdir()
        original = workspace_api._scan_directory
        expected = scan_workspace(self.root, limit=2, filter_kind="json")

        @contextmanager
        def reversed_folder(path):
            with original(path) as entries:
                yield iter(sorted(entries, key=lambda entry: entry.name, reverse=True))

        with patch.object(workspace_api, "_scan_directory", reversed_folder):
            actual = scan_workspace(self.root, limit=2, filter_kind="json")
        self.assertEqual({entry.relative for entry in actual.entries}, {"a.json", "b.json"})
        self.assertEqual(set(actual.entries), set(expected.entries))
        self.assertTrue(actual.truncated)
        self.assertEqual((actual.skipped_links, actual.skipped_sensitive),
                         (expected.skipped_links, expected.skipped_sensitive))

    # OpenAI-Codex_SourceCode04
    def test_scan_reports_root_listing_failure_without_exposing_the_error(self):
        with patch.object(workspace_api, "_scan_directory", side_effect=PermissionError("synthetic private path")):
            with self.assertRaises(WorkspaceError) as result:
                scan_workspace(self.root)
        self.assertEqual(
            str(result.exception), "This workspace folder could not be read. Refresh to try again.",
        )
        self.assertTrue(result.exception.__suppress_context__)
        self.assertEqual(scan_workspace(self.root).entries, ())

    def test_scan_skips_an_unreadable_child_and_keeps_readable_entries(self):
        child = self.root / "restricted"
        child.mkdir()
        (self.root / "readable.json").write_text("{}", encoding="utf-8")
        original = workspace_api._scan_directory

        def list_folder(path):
            if path == child:
                raise PermissionError("synthetic private path")
            return original(path)

        with patch.object(workspace_api, "_scan_directory", list_folder):
            listing = scan_workspace(self.root)
        self.assertEqual({entry.relative for entry in listing.entries}, {"restricted", "readable.json"})
        self.assertEqual(listing.skipped_links, 1)

    def test_links_are_not_followed_or_opened(self):
        outside = self.base / "outside.json"
        outside.write_text('{"safe":true}', encoding="utf-8")
        link = self.root / "linked.json"
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"file symlinks are unavailable: {error}")
        with self.assertRaises(WorkspaceError):
            resolve_in_root(self.root, link)
        with self.assertRaises(WorkspaceError):
            open_document(self.root, link)
        self.assertEqual(scan_workspace(self.root).skipped_links, 1)

    def test_jsonl_validation_and_format_preserve_invalid_lines(self):
        text = '{ "valid" : 1 }\nnot-json\n{"also": }\n'
        issues = validate_document_text(text, ".jsonl")
        self.assertEqual([issue.line for issue in issues], [2, 3])
        formatted = format_document_text(text, ".jsonl")
        self.assertEqual(formatted.splitlines()[0], '{"valid":1}')
        self.assertEqual(formatted.splitlines()[1], "not-json")
        self.assertEqual(formatted.splitlines()[2], '{"also": }')
        json_issues = validate_document_text('{"broken": }', ".json")
        self.assertEqual(len(json_issues), 1)
        self.assertEqual((json_issues[0].line, json_issues[0].column), (1, 12))
        with self.assertRaisesRegex(ValueError, "^Invalid JSON syntax at line 1, column 12$"):
            format_document_text('{"broken": }', ".json")

    # OpenAI-Codex_SourceCode05
    def test_jsonl_uses_physical_rows_for_format_validation_and_integrity(self):
        value = "a\u2028b\u0085c\u2029d"
        first = '{ "text": "' + value + '" }'
        invalid_space = "\u2028"
        broken = '{"broken": }'
        text = f'{first}\r\n\t \r{invalid_space}\r\n{broken}\r{{ "next": 1 }}\r'
        issues = validate_document_text(text, ".jsonl")
        self.assertEqual([(issue.line, issue.column) for issue in issues], [(3, 1), (4, 12)])
        formatted = format_document_text(text, ".jsonl")
        self.assertEqual(
            formatted.split("\n"),
            ['{"text":"' + value + '"}', "\t ", invalid_space, broken, '{"next":1}', ""],
        )
        path = self.root / "unicode-rows.jsonl"
        original = text.encode("utf-8")
        path.write_bytes(original)
        report = check_file_integrity(self.root, path)
        self.assertFalse(report["valid"])
        self.assertEqual(report["record_count"], 4)
        self.assertEqual(len(report["issues"]), 2)
        self.assertEqual(path.read_bytes(), original)

    def test_json_rejects_duplicate_keys_nonfinite_numbers_and_nesting_limits(self):
        private_key = "private-payload"
        nesting = workspace_api.MAX_DOCUMENT_JSON_DEPTH + 1
        cases = (
            (r'{"nested":{"private-payload":1,"private-\u0070ayload":2}}', "duplicate key"),
            ('{"n": NaN}', "Non-finite"),
            ('{"n": Infinity}', "Non-finite"),
            ('{"n": -Infinity}', "Non-finite"),
            ('{"n": 1e999}', "Non-finite"),
            ("[" * nesting + "0" + "]" * nesting, "nesting"),
        )
        for text, reason in cases:
            with self.subTest(reason=reason):
                issues = validate_document_text(text, ".json")
                self.assertEqual(len(issues), 1)
                self.assertIn(reason, issues[0].message)
                self.assertNotIn(private_key, issues[0].message)
                with self.assertRaisesRegex(ValueError, reason) as raised:
                    format_document_text(text, ".json")
                self.assertNotIn(private_key, str(raised.exception))
                self.assertEqual(format_document_text(text + "\n", ".jsonl"), text + "\n")

    def test_json_container_depth_limit_ignores_delimiters_inside_unicode_strings(self):
        limit = workspace_api.MAX_DOCUMENT_JSON_DEPTH
        value = '[{"fake":"]"}]' * (limit + 1) + '界\u2028\u2029\u0085' + '\\ "quoted" \\'
        leaf = json.dumps(value, ensure_ascii=False)

        def nested(depth):
            opening = ['{"層":' if index % 2 == 0 else "[" for index in range(depth)]
            closing = ["}" if token.startswith("{") else "]" for token in reversed(opening)]
            return "".join(opening) + leaf + "".join(closing)

        exact = nested(limit)
        too_deep = nested(limit + 1)
        self.assertEqual(validate_document_text(leaf, ".json"), ())
        self.assertEqual(validate_document_text(exact, ".json"), ())
        pretty = format_document_text(exact, ".json")
        self.assertEqual(json.loads(pretty), json.loads(exact))
        self.assertEqual(format_document_text(exact + "\n", ".jsonl"), exact + "\n")

        with patch.object(workspace_api.json, "loads", side_effect=AssertionError(
            "The over-limit value reached the decoder"
        )) as decode:
            issue, = validate_document_text(too_deep, ".json")
            self.assertEqual(issue.message, "JSON nesting exceeds the supported depth")
            with self.assertRaisesRegex(ValueError, "JSON nesting exceeds the supported depth"):
                format_document_text(too_deep, ".json")
            decode.assert_not_called()

        text = '{ "before": 1 }\n' + too_deep + '\n{ "after": 2 }\n'
        issue, = validate_document_text(text, ".jsonl")
        self.assertEqual((issue.line, issue.column), (2, 1))
        self.assertIn("nesting", issue.message)
        self.assertEqual(
            format_document_text(text, ".jsonl"),
            '{"before":1}\n' + too_deep + '\n{"after":2}\n',
        )

    def test_json_large_integer_decoder_error_is_a_safe_validation_issue(self):
        digit_limit = sys.get_int_max_str_digits()
        if 0 < digit_limit <= sys.int_info.default_max_str_digits:
            oversized = "9" * (digit_limit + 1)
            self.assertIn("supported limits", validate_document_text(oversized, ".json")[0].message)
            self.assertEqual(format_document_text(oversized + "\n", ".jsonl"), oversized + "\n")
        with patch.object(workspace_api.json, "loads", side_effect=ValueError("private-path")):
            issues = validate_document_text('{"n": 1}', ".json")
            self.assertEqual(len(issues), 1)
            self.assertEqual((issues[0].line, issues[0].column), (1, 1))
            self.assertIn("supported limits", issues[0].message)
            self.assertNotIn("private-path", issues[0].message)
            with self.assertRaisesRegex(ValueError, "^A JSON number exceeds the supported limits$"):
                format_document_text('{"n": 1}', ".json")

    def test_json_format_refuses_numeric_value_loss_and_keeps_original_jsonl_rows(self):
        for literal in ("1.000000000000000000001", "1e-500"):
            with self.subTest(literal=literal):
                row = f'{{ "value": {literal} }}'
                self.assertEqual(validate_document_text(row, ".json"), ())
                with self.assertRaisesRegex(ValueError, "lose precision"):
                    format_document_text(row, ".json")
                self.assertEqual(
                    format_document_text(row + '\n{ "safe": 0.1 }\n', ".jsonl"),
                    row + '\n{"safe":0.1}\n',
                )
        escaped = r'{ "text": "\ud800" }'
        self.assertEqual(format_document_text(escaped, ".jsonl"), r'{"text":"\ud800"}')

    # OpenAI-Codex_SourceCode05
    def test_pretty_json_counts_utf8_bytes_and_final_newline_before_returning(self):
        original = '["\u754c"]\n'
        expected = '[\n  "\u754c"\n]\n'
        budget = len(expected.encode("utf-8"))
        with patch.object(workspace_api, "MAX_DATA_BYTES", budget):
            self.assertEqual(format_document_text(original, ".json"), expected)
        for insufficient_budget in (budget - 1, len(expected)):
            with self.subTest(budget=insufficient_budget), patch.object(
                workspace_api, "MAX_DATA_BYTES", insufficient_budget,
            ):
                with self.assertRaisesRegex(WorkspaceError, "^Formatted text exceeds"):
                    format_document_text(original, ".json")

    def test_json_encoder_stops_consuming_chunks_at_the_byte_limit(self):
        def chunks(_encoder, _value):
            yield "["
            yield " " * 8
            self.fail("The encoder was consumed beyond the size limit")

        with (
            patch.object(workspace_api, "MAX_DATA_BYTES", 8),
            patch.object(workspace_api.json.JSONEncoder, "iterencode", new=chunks),
        ):
            with self.assertRaisesRegex(WorkspaceError, "^Formatted text exceeds"):
                format_document_text("[0]", ".json")

    def test_jsonl_limit_includes_preserved_rows_and_separators(self):
        original = '{ "v": "\u00e9" }\r\nnot-json-\u754c\r\n'
        expected = '{"v":"\u00e9"}\nnot-json-\u754c\n'
        budget = len(expected.encode("utf-8"))
        with patch.object(workspace_api, "MAX_DATA_BYTES", budget):
            self.assertEqual(format_document_text(original, ".jsonl"), expected)
        for insufficient_budget in (budget - 1, budget - 2):
            with self.subTest(budget=insufficient_budget), patch.object(
                workspace_api, "MAX_DATA_BYTES", insufficient_budget,
            ):
                with self.assertRaisesRegex(WorkspaceError, "^Formatted text exceeds"):
                    format_document_text(original, ".jsonl")

    def test_formatted_save_budget_counts_original_crlf_and_utf8_bom(self):
        path = self.root / "encoded-budget.json"
        original = b'\xef\xbb\xbf{"text":"old"}\r\n'
        path.write_bytes(original)
        document = open_document(self.root, path)
        self.assertTrue(document.utf8_bom)
        self.assertEqual(document.newline, "\r\n")
        formatted = '{\n  "text": "\u00e9"\n}\n'
        budget = len(b"\xef\xbb\xbf" + formatted.replace("\n", "\r\n").encode("utf-8"))
        with patch.object(workspace_api, "MAX_DATA_BYTES", budget):
            self.assertIsNone(ensure_formatted_document_fits(document, formatted))
        with patch.object(workspace_api, "MAX_DATA_BYTES", budget - 1):
            with self.assertRaisesRegex(WorkspaceError, "cannot be saved$"):
                ensure_formatted_document_fits(document, formatted)
        self.assertEqual(path.read_bytes(), original)

    def test_malformed_json_and_jsonl_open_and_save_as_plain_text(self):
        json_path = self.root / "broken.json"
        json_original = b'{"broken": }\n'
        json_path.write_bytes(json_original)
        opened_json = open_document(self.root, json_path)
        self.assertEqual(opened_json.text, '{"broken": }\n')
        self.assertTrue(validate_document_text(opened_json.text, ".json"))
        json_edited = save_document(self.root, opened_json, '{"still_broken": }\n')
        self.assertEqual(json_path.read_bytes(), b'{"still_broken": }\n')
        self.assertTrue(validate_document_text(json_edited.text, ".json"))
        self.assertTrue(json_edited.backup_path and json_edited.backup_path.read_bytes() == json_original)

        jsonl_path = self.root / "broken.jsonl"
        jsonl_original = b'{"valid":1}\nnot-json\n'
        jsonl_path.write_bytes(jsonl_original)
        opened_jsonl = open_document(self.root, jsonl_path)
        self.assertEqual(opened_jsonl.text, '{"valid":1}\nnot-json\n')
        self.assertEqual([issue.line for issue in validate_document_text(opened_jsonl.text, ".jsonl")], [2])
        self.assertEqual(jsonl_path.read_bytes(), jsonl_original)
        jsonl_edited = save_document(
            self.root, opened_jsonl, format_document_text(opened_jsonl.text, ".jsonl"),
        )
        self.assertIn("not-json", jsonl_edited.text)
        self.assertEqual([issue.line for issue in validate_document_text(jsonl_edited.text, ".jsonl")], [2])

    def test_save_keeps_line_endings_bom_and_recoverable_original(self):
        path = self.root / "training.json"
        original = b'\xef\xbb\xbf{"version":1}\r\n'
        path.write_bytes(original)
        document = open_document(self.root, path)
        saved = save_document(self.root, document, '{"version":2}\n')
        self.assertEqual(path.read_bytes(), b'\xef\xbb\xbf{"version":2}\r\n')
        self.assertTrue(saved.backup_path and saved.backup_path.is_file())
        self.assertEqual(saved.backup_path.read_bytes(), original)
        self.assertEqual(hashlib.sha256(saved.backup_path.read_bytes()).hexdigest(),
                         hashlib.sha256(original).hexdigest())

    def test_noop_save_preserves_all_json_and_jsonl_byte_formats(self):
        endings = ("\n", "\r", "\r\n")
        cases = 0
        for suffix in (".json", ".jsonl"):
            for newline in endings:
                for bom in (False, True):
                    for trailing_newline in (False, True):
                        with self.subTest(suffix=suffix, newline=repr(newline), bom=bom,
                                          trailing_newline=trailing_newline):
                            content = ('{"value":1}' if suffix == ".json"
                                       else '{"value":1}' + newline + '{"value":2}')
                            if trailing_newline:
                                content += newline
                            original = (b"\xef\xbb\xbf" if bom else b"") + content.encode("utf-8")
                            path = self.root / f"format-{cases}{suffix}"
                            path.write_bytes(original)
                            document = open_document(self.root, path)
                            editor_text = workspace_api.normalize_newlines(document.text)
                            saved = save_document(self.root, document, editor_text)
                            self.assertEqual(path.read_bytes(), original)
                            self.assertEqual(saved.snapshot, document.snapshot)
                            self.assertIsNone(saved.backup_path)
                            self.assertFalse((self.root / ".shadowplayer-backups").exists())
                            cases += 1
        self.assertEqual(cases, 24)

    def test_noop_save_preserves_the_previous_recovery_path(self):
        path = self.root / "recoverable.jsonl"
        original = b'{"value":1}\r\n'
        path.write_bytes(original)
        opened = open_document(self.root, path)
        saved = save_document(self.root, opened, '{"value":2}\n')
        backup = saved.backup_path
        self.assertIsNotNone(backup)
        unchanged = save_document(
            self.root, saved, workspace_api.normalize_newlines(saved.text),
        )
        self.assertEqual(unchanged.backup_path, backup)
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(path.read_bytes(), b'{"value":2}\r\n')

    def test_noop_save_does_not_reopen_or_adopt_a_replacement_after_snapshot_check(self):
        path = self.root / "raced.jsonl"
        original = b'{"value":"reviewed"}\r\n'
        replacement = b'{"value":"external"}\n'
        path.write_bytes(original)
        document = open_document(self.root, path)
        original_read = workspace_api._read_stable
        calls = [0]

        def read_then_replace(candidate):
            payload, snapshot = original_read(candidate)
            if Path(candidate) == path and calls[0] == 0:
                calls[0] += 1
                path.write_bytes(replacement)
            return payload, snapshot

        with patch.object(workspace_api, "_read_stable", side_effect=read_then_replace):
            saved = save_document(self.root, document, workspace_api.normalize_newlines(document.text))

        self.assertIs(saved, document)
        self.assertEqual(saved.snapshot.sha256, hashlib.sha256(original).hexdigest())
        self.assertEqual(path.read_bytes(), replacement)
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    def test_native_mixed_save_preserves_exact_bytes_and_legacy_default(self):
        cases = (
            ("mixed.json", '{\r\n  "first": "漢",\n  "second": 1\r}\n',
             '{\r\n  "first": "漢",\n  "second": 2\r}\n'),
            ("mixed.jsonl", '{"a":"漢"}\r\n{"b":1}\n{"c":3}\r{"d":4}',
             '{"a":"漢"}\r\n{"b":2}\n{"c":3}\r{"d":4}'),
        )
        for name, original, draft in cases:
            with self.subTest(name=name):
                path = self.root / name
                before = b"\xef\xbb\xbf" + original.encode("utf-8")
                path.write_bytes(before)
                document = open_document(self.root, path)
                ensure_formatted_document_fits(document, draft, preserve_mixed=True)
                saved = save_document(self.root, document, draft, preserve_mixed=True)
                self.assertEqual(path.read_bytes(), b"\xef\xbb\xbf" + draft.encode("utf-8"))
                self.assertEqual(saved.text, draft)
                self.assertEqual(saved.backup_path.read_bytes(), before)

                # The default API still normalizes to the original preferred style.
                legacy = save_document(self.root, saved, draft.replace(":2", ":5").replace(" 2", " 5"))
                self.assertNotEqual(legacy.text, draft.replace(":2", ":5").replace(" 2", " 5"))
                self.assertEqual(legacy.text, workspace_api.normalize_newlines(legacy.text).replace("\n", "\r\n"))

    def test_native_mixed_save_noop_conflict_and_exact_size_preflight(self):
        path = self.root / "mixed-budget.jsonl"
        original = b'\xef\xbb\xbf{"n":1}\r\n{"n":2}\n{"n":3}\r'
        path.write_bytes(original)
        opened = open_document(self.root, path)
        unchanged = save_document(self.root, opened, workspace_api.normalize_newlines(opened.text),
                                  preserve_mixed=True)
        self.assertIs(unchanged, opened)
        self.assertEqual(path.read_bytes(), original)
        draft = opened.text.replace("2", "9")
        size = len(b"\xef\xbb\xbf" + draft.encode("utf-8"))
        with patch.object(workspace_api, "MAX_DATA_BYTES", size - 1):
            with self.assertRaises(workspace_api.DocumentTooLarge):
                ensure_formatted_document_fits(opened, draft, preserve_mixed=True)
        with patch.object(workspace_api, "MAX_DATA_BYTES", size):
            self.assertIsNone(ensure_formatted_document_fits(opened, draft, preserve_mixed=True))
        path.write_bytes(b'{"external":true}')
        with self.assertRaises(WorkspaceConflict):
            save_document(self.root, opened, draft, preserve_mixed=True)
        self.assertEqual(path.read_bytes(), b'{"external":true}')
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    def test_noop_save_keeps_mixed_line_endings_and_mtime_after_snapshot_check(self):
        path = self.root / "mixed.jsonl"
        original = b'{"one":1}\r\n{"two":2}\n{"three":3}\r'
        path.write_bytes(original)
        opened = open_document(self.root, path)
        original_mtime = path.stat().st_mtime_ns

        saved = save_document(
            self.root, opened, workspace_api.normalize_newlines(opened.text),
        )

        self.assertIs(saved, opened)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(path.stat().st_mtime_ns, original_mtime)
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    def test_exclusive_workspace_write_never_replaces_or_deletes_a_collision(self):
        target = self.root / "existing.json"
        original = b'{"kept":true}'
        target.write_bytes(original)
        with self.assertRaises(FileExistsError):
            workspace_api._write_exclusive(target, b'{"replacement":true}')
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(tuple(path.name for path in self.root.iterdir()), (target.name,))

    def test_save_document_verified_write_failure_keeps_original_and_cleans_staging(self):
        target = self.root / "events.jsonl"
        original = b'{"action":"left"}\r\n'
        target.write_bytes(original)
        document = open_document(self.root, target)
        factory = verified_storage.tempfile.NamedTemporaryFile
        calls = [0]

        class FalseFullWriter:
            def __init__(self, wrapped):
                self._wrapped = wrapped
                self.name = wrapped.name

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def write(self, data):
                self._wrapped.write(data[:max(1, len(data) // 2)])
                return len(data)

        def fail_second_write(*args, **kwargs):
            calls[0] += 1
            wrapped = factory(*args, **kwargs)
            return FalseFullWriter(wrapped) if calls[0] == 2 else wrapped

        with patch.object(
                verified_storage.tempfile, "NamedTemporaryFile", side_effect=fail_second_write):
            with self.assertRaises(OSError):
                save_document(self.root, document, '{"action":"right"}\n')
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse(any(path.name.startswith(".shadowplayer-save-") for path in self.root.iterdir()))
        backups = self.root / ".shadowplayer-backups"
        self.assertEqual(len(tuple(backups.iterdir())), 1)
        self.assertEqual(next(backups.iterdir()).read_bytes(), original)

    def test_save_document_does_not_delete_a_preexisting_temporary_name(self):
        target = self.root / "events.jsonl"
        original = b'{"action":"left"}\n'
        target.write_bytes(original)
        document = open_document(self.root, target)
        collision = self.root / ".shadowplayer-save-collision.tmp"
        collision_bytes = b"owned by another writer"
        collision.write_bytes(collision_bytes)
        with patch.object(
                workspace_api.uuid, "uuid4",
                side_effect=(SimpleNamespace(hex="backup"), SimpleNamespace(hex="collision"))):
            with self.assertRaises(FileExistsError):
                save_document(self.root, document, '{"action":"right"}\n')
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(collision.read_bytes(), collision_bytes)

    def test_external_change_blocks_save_without_changing_external_bytes(self):
        path = self.root / "events.jsonl"
        path.write_text('{"action":"left"}\n', encoding="utf-8")
        opened = open_document(self.root, path)
        external_bytes = b'{"action":"right"}\n'
        path.write_bytes(external_bytes)
        with self.assertRaises(WorkspaceConflict):
            save_document(self.root, opened, '{"action":"stay"}\n')
        self.assertEqual(path.read_bytes(), external_bytes)
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    def test_create_import_export_rename_and_move_refuse_overwrites(self):
        source_folder = self.root / "first"
        source_folder.mkdir()
        target_folder = self.root / "second"
        target_folder.mkdir()
        file_path = create_file(self.root, source_folder, "sample.json", '{"value":1}\n')
        with self.assertRaises(FileExistsError):
            create_file(self.root, source_folder, "sample.json", "{}")
        with self.assertRaises(WorkspaceError):
            create_file(self.root, source_folder, "../escape.json", "{}")
        created_folder = create_folder(self.root, source_folder, "nested")
        renamed = rename_entry(self.root, file_path, "renamed.json")
        self.assertEqual(renamed.name, "renamed.json")
        with self.assertRaises(WorkspaceError):
            move_entry(self.root, created_folder, created_folder)
        moved = move_entry(self.root, renamed, target_folder)
        self.assertEqual(moved.read_text(encoding="utf-8"), '{"value":1}\n')

        outside = self.base / "import.jsonl"
        imported_bytes = b'{"source":"synthetic"}\r\n'
        outside.write_bytes(imported_bytes)
        imported = import_file(self.root, outside, target_folder)
        self.assertEqual(imported.read_bytes(), imported_bytes)
        with self.assertRaises(FileExistsError):
            import_file(self.root, outside, target_folder)
        exported = self.base / "export.jsonl"
        export_file(self.root, imported, exported)
        self.assertEqual(exported.read_bytes(), imported_bytes)
        before_hash = hashlib.sha256(exported.read_bytes()).hexdigest()
        with self.assertRaises(FileExistsError):
            export_file(self.root, imported, exported)
        self.assertEqual(hashlib.sha256(exported.read_bytes()).hexdigest(), before_hash)

    # OpenAI-Codex_SourceCode02: Exercise reviewed identities and the existing transaction boundary.
    def test_single_export_plan_keeps_the_exact_custom_name_and_source(self):
        source = self.root / "source.jsonl"
        payload = b'{"saved":1}\r\n'
        source.write_bytes(payload)
        destination = self.base / "saved copy.JSONL"
        plan = plan_export_file(self.root, source, destination)

        self.assertEqual(plan.root, self.root)
        self.assertEqual(plan.destination, self.base)
        self.assertEqual(plan.items[0].source, source)
        self.assertEqual(plan.items[0].name, destination.name)
        self.assertEqual(plan.targets, (destination,))
        self.assertEqual((plan.total_files, plan.total_bytes), (1, len(payload)))
        self.assertFalse(destination.exists())
        self.assertEqual(execute_export_plan(plan), (destination,))
        self.assertEqual(destination.read_bytes(), payload)
        self.assertEqual(source.read_bytes(), payload)
        self.assertEqual(set(self.base.iterdir()), {self.root, destination})
        with self.assertRaises(FileExistsError):
            execute_export_plan(plan)
        self.assertEqual(destination.read_bytes(), payload)

    def test_export_rejects_a_replacement_root_or_destination_before_staging(self):
        for replace_root in (True, False):
            with self.subTest(replace_root=replace_root), tempfile.TemporaryDirectory(dir=self.base) as directory:
                base = Path(directory).resolve()
                root, destination = base / "game", base / "backup"
                root.mkdir()
                destination.mkdir()
                source = root / "saved.json"
                source.write_bytes(b'{"saved":1}')
                plan = plan_export_entries(root, (source,), destination)
                replaced = root if replace_root else destination
                parked = base / "original"
                replaced.rename(parked)
                replaced.mkdir()
                if replace_root:
                    source.write_bytes(b'{"saved":1}')

                with patch.object(workspace_api, "_write_transfer_item") as stage_copy:
                    with self.assertRaisesRegex(WorkspaceConflict, "root changed|destination changed"):
                        execute_export_plan(plan)
                    stage_copy.assert_not_called()
                self.assertEqual(tuple(destination.iterdir()), ())
                if replace_root:
                    self.assertEqual((parked / source.name).read_bytes(), b'{"saved":1}')
                    self.assertEqual(source.read_bytes(), b'{"saved":1}')
                else:
                    self.assertEqual(tuple(parked.iterdir()), ())

    def test_export_rejects_replaced_identical_source_file_and_empty_child(self):
        destination = self.base / "backup"
        destination.mkdir()
        source = self.root / "saved.json"
        source.write_bytes(b'{"saved":1}')
        file_plan = plan_export_file(self.root, source, destination / "copied.json")
        source.rename(self.base / "original.json")
        source.write_bytes(b'{"saved":1}')
        with self.assertRaisesRegex(WorkspaceConflict, "reviewed export source changed"):
            execute_export_plan(file_plan)

        folder = self.root / "folder"
        empty = folder / "nested" / "empty"
        empty.mkdir(parents=True)
        nested_file = folder / "saved.json"
        nested_file.write_bytes(b'{"saved":2}')
        folder_plan = plan_export_entries(self.root, (folder,), destination)
        parked_empty = self.base / "parked-empty"
        empty.rename(parked_empty)
        empty.mkdir()
        with self.assertRaisesRegex(WorkspaceConflict, "reviewed export source changed"):
            execute_export_plan(folder_plan)
        self.assertEqual(tuple(destination.iterdir()), ())
        self.assertEqual(tuple(parked_empty.iterdir()), ())
        self.assertEqual(tuple(empty.iterdir()), ())
        self.assertEqual(nested_file.read_bytes(), b'{"saved":2}')

    def test_single_export_rejects_changed_format_and_late_existing_target(self):
        source = self.root / "saved.json"
        source.write_bytes(b'{"saved":1}')
        destination = self.base / "outside"
        destination.mkdir()
        with self.assertRaisesRegex(WorkspaceError, "keep the source"):
            plan_export_file(self.root, source, destination / "saved.jsonl")
        target = destination / "other.json"
        plan = plan_export_file(self.root, source, target)
        for name in ("../other.json", "other.jsonl"):
            with self.subTest(name=name), self.assertRaises(WorkspaceError):
                execute_export_plan(replace(plan, items=(replace(plan.items[0], name=name),)))
        self.assertEqual(tuple(destination.iterdir()), ())
        marker = b'{"external":true}'
        target.write_bytes(marker)
        with self.assertRaises(FileExistsError):
            execute_export_plan(plan)
        self.assertEqual(target.read_bytes(), marker)

    def test_export_rejects_a_symbolic_link_created_after_review(self):
        source = self.root / "saved.json"
        source.write_bytes(b'{"saved":1}')
        destination = self.base / "outside"
        destination.mkdir()
        target = destination / "other.json"
        plan = plan_export_file(self.root, source, target)
        missing = self.base / "missing.json"
        try:
            target.symlink_to(missing)
        except (OSError, NotImplementedError):
            self.skipTest("File symlinks are unavailable")
        with self.assertRaisesRegex(WorkspaceError, "Symbolic links"):
            execute_export_plan(plan)
        self.assertTrue(target.is_symlink())
        self.assertFalse(missing.exists())
        self.assertEqual(tuple(destination.iterdir()), (target,))
        self.assertEqual(source.read_bytes(), b'{"saved":1}')

    def test_export_detects_source_changes_during_staging_and_rolls_back(self):
        source = self.root / "saved.json"
        source.write_bytes(b'{"saved":1}')
        target = self.base / "other.json"
        plan = plan_export_file(self.root, source, target)
        stage_copy = workspace_api._write_transfer_item

        def edit_after_copy(item, slot, created):
            stage_copy(item, slot, created)
            source.write_bytes(b'{"updated":true}')

        with patch.object(workspace_api, "_write_transfer_item", side_effect=edit_after_copy):
            with self.assertRaisesRegex(WorkspaceConflict, "reviewed export source changed"):
                execute_export_plan(plan)
        self.assertEqual(set(self.base.iterdir()), {self.root})
        self.assertEqual(source.read_bytes(), b'{"updated":true}')

    def test_export_rechecks_each_source_before_publication(self):
        first = self.root / "first.json"
        second = self.root / "second.json"
        destination = self.base / "backup"
        destination.mkdir()
        first.write_bytes(b'{"saved":1}')
        second.write_bytes(b'{"saved":2}')
        plan = plan_export_entries(self.root, (first, second), destination)
        rename = workspace_api.rename_no_replace

        def edit_after_first_publication(slot, target):
            rename(slot, target)
            if target == destination / first.name:
                second.write_bytes(b'{"changed":true}')

        with patch.object(workspace_api, "rename_no_replace", side_effect=edit_after_first_publication) as move:
            with self.assertRaisesRegex(WorkspaceConflict, "reviewed export source changed"):
                execute_export_plan(plan)
        self.assertEqual(move.call_count, 2)  # The first copy was published and then moved back.
        self.assertEqual(tuple(destination.iterdir()), ())
        self.assertEqual(first.read_bytes(), b'{"saved":1}')
        self.assertEqual(second.read_bytes(), b'{"changed":true}')

    def test_export_abandons_staging_when_destination_changes_before_publication(self):
        source = self.root / "saved.json"
        payload = b'{"saved":1}'
        source.write_bytes(payload)
        destination = self.base / "backup"
        destination.mkdir()
        parked = self.base / "original-backup"
        plan = plan_export_entries(self.root, (source,), destination)
        stage_copy = workspace_api._write_transfer_item

        def move_after_copy(item, slot, created):
            stage_copy(item, slot, created)
            destination.rename(parked)
            destination.mkdir()

        with patch.object(workspace_api, "_write_transfer_item", side_effect=move_after_copy):
            with self.assertRaisesRegex(ExportRollbackIncomplete, "rollback was incomplete") as failure:
                execute_export_plan(plan)
        stage, = parked.iterdir()
        self.assertEqual(failure.exception.staging_directory, destination / stage.name)
        self.assertEqual((stage / "item-00000").read_bytes(), payload)
        self.assertEqual(tuple(destination.iterdir()), ())
        self.assertEqual(source.read_bytes(), payload)

    def test_move_refuses_existing_destination_and_paths_outside_root(self):
        source_folder = self.root / "source"
        source_folder.mkdir()
        destination = self.root / "destination"
        destination.mkdir()
        (source_folder / "data.json").write_text("{}", encoding="utf-8")
        (destination / "data.json").write_text('{"kept":true}', encoding="utf-8")
        with self.assertRaises(FileExistsError):
            move_entry(self.root, source_folder / "data.json", destination)
        self.assertEqual((destination / "data.json").read_text(encoding="utf-8"), '{"kept":true}')
        with self.assertRaises(WorkspaceError):
            move_entry(self.root, source_folder / "data.json", self.base)

    def test_folder_import_and_export_copy_without_overwrite(self):
        source = self.base / "Game One"
        (source / "nested").mkdir(parents=True)
        (source / "events.jsonl").write_bytes(b'{"tick":1}\r\n')
        (source / "nested" / "state.json").write_text('{"level":2}', encoding="utf-8")
        imported = import_folder(self.root, source, self.root)
        self.assertEqual((imported / "events.jsonl").read_bytes(), b'{"tick":1}\r\n')
        self.assertEqual((imported / "nested" / "state.json").read_text(encoding="utf-8"), '{"level":2}')
        with self.assertRaises(FileExistsError):
            import_folder(self.root, source, self.root)
        exported_parent = self.base / "exported"
        exported_parent.mkdir()
        exported = export_folder(self.root, imported, exported_parent)
        self.assertEqual((exported / "nested" / "state.json").read_text(encoding="utf-8"), '{"level":2}')
        with self.assertRaises(FileExistsError):
            export_folder(self.root, imported, exported_parent)
        child_destination = imported / "nested"
        with self.assertRaises(WorkspaceError):
            export_folder(self.root, imported, child_destination)
        self.assertFalse(any(path.name.startswith(".shadowplayer-transfer-")
                             for path in child_destination.iterdir()))

    def test_single_and_batch_export_reject_sqlite_sidecar_targets_and_allow_clean_database(self):
        document = self._sqlite_database("training.sqlite3")
        external = self.base / "external"
        external.mkdir()
        original = document.path.read_bytes()
        for suffix in ("-wal", "-shm", "-journal"):
            with self.subTest(sidecar=suffix):
                sidecar = external / f"training.sqlite3{suffix}"
                marker = b"pre-existing synthetic sidecar"
                sidecar.write_bytes(marker)
                with self.assertRaises(WorkspaceConflict):
                    export_file(self.root, document.path, external / "training.sqlite3")
                with self.assertRaises(WorkspaceConflict):
                    export_entries(self.root, (document.path,), external)
                self.assertEqual(sidecar.read_bytes(), marker)
                self.assertFalse((external / "training.sqlite3").exists())
                sidecar.unlink()
        self.assertEqual(document.path.read_bytes(), original)

        exported = export_file(self.root, document.path, external / "clean-copy.sqlite3")
        copied = store_api.open_database(external, exported)
        self.assertEqual(copied.rows, document.rows)
        self.assertEqual(exported.read_bytes(), original)

    def test_single_file_export_rejects_destination_inside_selected_game_root(self):
        source = self.root / "events.json"
        source.write_bytes(b'{"safe":true}')
        with self.assertRaises(WorkspaceError):
            export_file(self.root, source, self.root / "copy.json")
        self.assertFalse((self.root / "copy.json").exists())
        self.assertEqual(source.read_bytes(), b'{"safe":true}')

    def test_sqlite_sidecars_block_rename_move_and_orphan_sidecar_operations(self):
        database = self.root / "source.sqlite3"
        database.write_bytes(b"synthetic database bytes")
        wal = self.root / "source.sqlite3-wal"
        wal_bytes = b"orphan-safe marker"
        wal.write_bytes(wal_bytes)
        destination = self.root / "destination"
        destination.mkdir()

        with self.assertRaises(WorkspaceConflict):
            rename_entry(self.root, database, "renamed.sqlite3")
        with self.assertRaises(WorkspaceConflict):
            move_entry(self.root, database, destination)
        with self.assertRaises(WorkspaceConflict):
            trash_entry(self.root, database)
        self.assertEqual(database.read_bytes(), b"synthetic database bytes")
        self.assertEqual(wal.read_bytes(), wal_bytes)
        self.assertFalse((destination / database.name).exists())
        self.assertEqual(list_recoverable_deletions(self.root), ())

        orphan = self.root / "orphan.sqlite3-journal"
        orphan.write_bytes(b"orphan journal")
        with self.assertRaises(WorkspaceConflict):
            trash_entry(self.root, orphan)
        self.assertEqual(orphan.read_bytes(), b"orphan journal")

    def test_recovery_refuses_sqlite_sidecars_beside_restore_destinations(self):
        first = self.root / "restore-one.sqlite3"
        first.write_bytes(b"first synthetic database")
        trash_entry(self.root, first)
        first_item = next(item for item in list_recoverable_deletions(self.root)
                          if item["relative_path"] == first.name)
        first_sidecar = self.root / f"{first.name}-wal"
        first_sidecar.write_bytes(b"first orphan wal")
        with self.assertRaises(WorkspaceConflict):
            restore_recoverable_item(self.root, first_item["bucket_id"], first_item["relative_path"])
        self.assertFalse(first.exists())
        self.assertEqual(first_sidecar.read_bytes(), b"first orphan wal")
        self.assertTrue(any(item["relative_path"] == first.name
                            for item in list_recoverable_deletions(self.root)))

        second = self.root / "restore-two.sqlite3"
        second.write_bytes(b"second synthetic database")
        trash_entry(self.root, second)
        second_sidecar = self.root / f"{second.name}-shm"
        second_sidecar.write_bytes(b"second orphan shm")
        with self.assertRaises(WorkspaceConflict):
            undo_last_delete(self.root)
        self.assertFalse(second.exists())
        self.assertEqual(second_sidecar.read_bytes(), b"second orphan shm")
        self.assertTrue(any(item["relative_path"] == second.name
                            for item in list_recoverable_deletions(self.root)))

    def test_sqlite_rename_move_and_recovery_work_without_sidecars(self):
        document = self._sqlite_database("clean.sqlite3")
        renamed = rename_entry(self.root, document.path, "renamed.sqlite3")
        self.assertEqual(store_api.open_database(self.root, renamed).rows, document.rows)

        destination = self.root / "destination"
        destination.mkdir()
        moved = move_entry(self.root, renamed, destination)
        self.assertEqual(store_api.open_database(self.root, moved).rows, document.rows)
        trash_entry(self.root, moved)
        item = next(item for item in list_recoverable_deletions(self.root)
                    if item["relative_path"] == "destination/renamed.sqlite3")
        restored = restore_recoverable_item(
            self.root, item["bucket_id"], item["relative_path"],
        )
        self.assertEqual(store_api.open_database(self.root, restored).rows, document.rows)

    def test_renaming_folder_with_open_json_draft_rebases_tab_and_records_one_path_step(self):
        source_folder = self.root / "JSON folder"
        source_folder.mkdir()
        source_file = source_folder / "child.json"
        source_file.write_text('{"saved":true}\n', encoding="utf-8")
        document = open_document(self.root, source_file)
        draft = '{"draft":"kept"}\n'

        class FakeTabs:
            def __init__(self):
                self.labels = {}

            def tab(self, tab, **kwargs):
                self.labels[tab] = kwargs.get("text", self.labels.get(tab, ""))

        steps = []
        statuses = []
        editor_path = SimpleNamespace(set=lambda value: setattr(editor_path, "value", value))
        editor_path.value = ""
        owner = SimpleNamespace(
            active_root=self.root,
            documents={},
            editor_tabs=FakeTabs(),
            editor_path_var=editor_path,
            _parent=lambda: None,
            _editor_text=lambda current: current["editor"].get(),
            simpledialog=SimpleNamespace(askstring=lambda *_args, **_kwargs: "Renamed JSON folder"),
            messagebox=SimpleNamespace(askyesno=lambda *_args, **_kwargs: True),
            _selected_path=lambda: (self.root, source_folder, True),
            _ensure_database_tabs_closed=lambda *_args: None,
            _affected_states=lambda *_args: [state],
            _check_relocation_states=lambda _states: True,
            _register_current_root=lambda _root: None,
            _root_display_label=lambda root: Path(root).name,
            _key=lambda path: os.path.normcase(str(Path(path))),
            _record_paths_step=lambda *args, **kwargs: steps.append((args, kwargs)),
            refresh_tree=lambda **_kwargs: None,
            _set_status=statuses.append,
            _update_controls=lambda: None,
        )
        owner._rebase_states = lambda source, destination, states: LearningWorkspacePanel._rebase_states(
            owner, source, destination, states,
        )
        owner._sync_dirty = lambda current: LearningWorkspacePanel._sync_dirty(owner, current)
        validation_updates = []
        state = {
            "document": document,
            "editor": SimpleNamespace(get=lambda *_args: draft),
            "tab": "child-tab",
            "dirty": True,
            "validation": SimpleNamespace(set=validation_updates.append),
        }
        owner.documents[owner._key(document.path)] = state

        LearningWorkspacePanel.rename_selected(owner)

        renamed_folder = self.root / "Renamed JSON folder"
        renamed_file = renamed_folder / "child.json"
        self.assertFalse(source_folder.exists())
        self.assertEqual(renamed_file.read_text(encoding="utf-8"), '{"saved":true}\n')
        self.assertEqual(state["document"].path, renamed_file)
        self.assertEqual(workspace_api.normalize_newlines(state["document"].text), '{"saved":true}\n')
        self.assertEqual(state["editor"].get(), draft)
        self.assertTrue(state["dirty"])
        self.assertEqual(set(owner.documents), {owner._key(renamed_file)})
        self.assertIs(owner.documents[owner._key(renamed_file)], state)
        self.assertEqual(editor_path.value, "game-data · Renamed JSON folder/child.json")
        self.assertIn("* Unsaved", owner.editor_tabs.labels["child-tab"])
        self.assertEqual(validation_updates, [])
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0][0][0], "rename_item")
        self.assertEqual(steps[0][0][2], (("JSON folder", "Renamed JSON folder"),))

    def test_single_sqlite_import_revalidates_the_committed_destination(self):
        source_root = self.base / "external-source"
        source_root.mkdir()
        source_document = store_api.create_database(
            source_root, source_root / "reviewed.sqlite3",
        )
        source_document = store_api.insert_record(
            source_document, label="sample", kind="manual", payload={"value": 1},
        )
        original_validate = store_api.validate_database_path
        validations = []

        def capture_validation(path, **kwargs):
            validations.append((Path(path), dict(kwargs)))
            return original_validate(path, **kwargs)

        with patch.object(store_api, "validate_database_path", side_effect=capture_validation):
            imported = import_file(self.root, source_document.path, self.root)

        self.assertEqual(store_api.open_database(self.root, imported).rows, source_document.rows)
        self.assertIn((imported, {}), validations)

    def test_delete_moves_to_recoverable_trash_and_undo_restores(self):
        path = self.root / "record.jsonl"
        original = b'{"tick":4}\ninvalid\n'
        path.write_bytes(original)
        trashed = trash_entry(self.root, path)
        self.assertEqual(trashed, path)
        self.assertFalse(path.exists())
        self.assertTrue(has_recoverable_deletions(self.root))
        restored = undo_last_delete(self.root)
        self.assertEqual(restored, path)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(has_recoverable_deletions(self.root))
        with self.assertRaises(WorkspaceError):
            undo_last_delete(self.root)

    def test_undo_delete_refuses_to_overwrite_restored_path(self):
        original = self.root / "record.json"
        original.write_text('{"version":1}', encoding="utf-8")
        trash_entry(self.root, original)
        original.write_text('{"version":2}', encoding="utf-8")
        with self.assertRaises(FileExistsError):
            undo_last_delete(self.root)
        self.assertEqual(original.read_text(encoding="utf-8"), '{"version":2}')
        self.assertTrue(has_recoverable_deletions(self.root))

    def test_recovery_ignores_reparse_restore_metadata(self):
        bucket = self.root / ".shadowplayer-trash" / "synthetic-bucket"
        bucket.mkdir(parents=True)
        (bucket / "restore.json").write_text(json.dumps({
            "schema": "shadowplayer-workspace-trash/1",
            "deleted_ns": 1,
            "original_relative": "restored.json",
            "stored_name": "restored.json",
        }), encoding="utf-8")
        with patch(
            "shadowplayer_worker.workspace.learning_workspace._is_reparse_point",
            side_effect=lambda path: Path(path).name == "restore.json",
        ):
            self.assertFalse(has_recoverable_deletions(self.root))
            with self.assertRaises(WorkspaceError):
                undo_last_delete(self.root)

    def test_mocked_junctions_are_rejected_without_windows_link_privilege(self):
        canonical_root = normalize_root(self.root)
        junction = canonical_root / "synthetic-junction"
        junction.mkdir()
        (junction / "training.json").write_text("{}", encoding="utf-8")

        def is_mock_junction(path):
            return Path(path) == junction

        with patch(
            "shadowplayer_worker.workspace.learning_workspace._is_reparse_point",
            side_effect=is_mock_junction,
        ):
            with self.assertRaises(WorkspaceError):
                resolve_in_root(self.root, junction / "training.json")
            listing = scan_workspace(self.root)
            self.assertEqual(listing.skipped_links, 1)
            self.assertNotIn("synthetic-junction", {entry.relative for entry in listing.entries})
            with self.assertRaises(WorkspaceError):
                rename_entry(self.root, junction, "renamed")
        self.assertTrue((junction / "training.json").is_file())

        source = self.base / "synthetic-import"
        linked_child = source / "synthetic-junction"
        linked_child.mkdir(parents=True)
        (linked_child / "item.json").write_text("{}", encoding="utf-8")
        target = self.root / source.name
        with patch(
            "shadowplayer_worker.workspace.learning_workspace._is_reparse_point",
            side_effect=lambda path: Path(path) == linked_child,
        ):
            with self.assertRaises(WorkspaceError):
                import_folder(self.root, source, self.root)
        self.assertFalse(target.exists())
        self.assertFalse(any(path.name.startswith(".shadowplayer-transfer-") for path in self.root.iterdir()))

    def test_tree_context_menu_targets_clicked_row_and_reuses_visible_actions(self):
        from tkinter import TclError

        # OpenAI-Codex_SourceCode04: mirror the menu events without creating a Tk root.
        class FakeTree:
            def __init__(self):
                self.selected = ("old-row",)
                self.focused = None
                self.children = {}
                self.idle_callbacks = {}

            def after_idle(self, callback):
                token = object()
                self.idle_callbacks[token] = callback
                return token

            def after_cancel(self, token):
                del self.idle_callbacks[token]

            def run_next_idle(self):
                token = next(iter(self.idle_callbacks))
                self.idle_callbacks.pop(token)()

            def identify_row(self, _y):
                return "clicked-row"

            def selection_set(self, iid):
                self.selected = (iid,)

            def selection(self):
                return self.selected

            def focus(self, iid):
                self.focused = iid

            def exists(self, iid):
                return iid == "clicked-row"

        class FakeButton:
            def __init__(self, state="normal"):
                self.state = state
                self.invoked = 0

            def cget(self, option):
                return self.state if option == "state" else None

            def invoke(self):
                self.invoked += 1

        class FakeMenu:
            def __init__(self, parent, tearoff):
                self.parent = parent
                self.name = f"menu-{id(self)}"
                parent.children[self.name] = self
                self.tearoff = tearoff
                self.items = []
                self.bindings = {}
                self.popup = None
                self.released = False
                self.mapped = False
                self.destroyed = False

            def bind(self, sequence, callback, *, add=None):
                self.bindings[sequence] = callback

            def add_command(self, **kwargs):
                self.items.append(kwargs)

            def add_separator(self):
                self.items.append(None)

            def tk_popup(self, x, y):
                self.popup = (x, y)
                self.mapped = True

            def grab_release(self):
                self.released = True

            def winfo_ismapped(self):
                if self.destroyed:
                    raise TclError("Menu was destroyed")
                return self.mapped

            def choose(self, item):
                if not self.winfo_ismapped():
                    raise TclError("Menu was not posted")
                if item["state"] == "disabled":
                    return
                self.mapped = False
                self.bindings["<Unmap>"](SimpleNamespace(widget=self))
                item["command"]()

            def destroy(self):
                if self.destroyed:
                    raise TclError("Menu was already destroyed")
                self.destroyed = True
                self.mapped = False
                del self.parent.children[self.name]
                self.bindings["<Destroy>"](SimpleNamespace(widget=self))
                self.bindings.clear()

        tree = FakeTree()
        menu_instances = []
        action_labels = (
            "Open selected", "New JSON/JSONL…", "New folder…", "Rename…", "Move…",
            "Import file…", "Import folder…", "Export file…", "Export folder…",
            "Delete to recovery…", "Undo delete",
        )
        buttons = {label: FakeButton("disabled" if label == "Open selected" else "normal")
                   for label in action_labels}
        panel = object.__new__(LearningWorkspacePanel)
        panel.tree = tree
        panel.selection_mode_var = SimpleNamespace(get=lambda: False)
        panel.action_buttons = buttons
        panel.context_menu = None

        def create_menu(parent, tearoff):
            menu = FakeMenu(parent, tearoff)
            menu_instances.append(menu)
            return menu

        panel.tk = SimpleNamespace(Menu=create_menu, TclError=TclError)
        selected_at_update = []
        panel._tree_selection_changed = lambda: selected_at_update.append(tree.selection())

        result = panel._show_context_menu(SimpleNamespace(y=12, x_root=340, y_root=520))

        self.assertEqual(result, "break")
        self.assertEqual(tree.selection(), ("clicked-row",))
        self.assertEqual(tree.focused, "clicked-row")
        self.assertEqual(selected_at_update, [("clicked-row",)])
        self.assertEqual(len(menu_instances), 1)
        menu = menu_instances[0]
        self.assertEqual(menu.popup, (340, 520))
        self.assertTrue(menu.released)
        self.assertTrue(menu.winfo_ismapped())
        self.assertIs(panel.context_menu, menu)
        open_item = next(item for item in menu.items if item and item["label"] == "Open selected")
        self.assertEqual(open_item["state"], "disabled")
        menu.choose(open_item)
        self.assertEqual(buttons["Open selected"].invoked, 0)
        self.assertTrue(menu.winfo_ismapped())
        delete_item = next(item for item in menu.items if item and item["label"] == "Delete to recovery…")
        self.assertEqual(delete_item["state"], "normal")
        menu.choose(delete_item)  # Tk unmaps the menu before dispatching the chosen command.
        self.assertEqual([label for label, button in buttons.items() if button.invoked],
                         ["Delete to recovery…"])
        self.assertEqual(buttons["Delete to recovery…"].invoked, 1)
        self.assertEqual(tree.selection(), ("clicked-row",))
        self.assertEqual(tree.focused, "clicked-row")
        self.assertEqual(selected_at_update, [("clicked-row",)])
        self.assertEqual(len(tree.idle_callbacks), 1)
        tree.run_next_idle()
        self.assertFalse(tree.children)
        self.assertIsNone(panel.context_menu)
        self.assertTrue(menu.destroyed)
        delete_item["command"]()
        self.assertEqual(buttons["Delete to recovery…"].invoked, 1)

    def test_tree_context_menu_on_blank_clears_stale_selection_without_opening_menu(self):
        class FakeTree:
            def __init__(self):
                self.selected = ("old-row",)
                self.removed = ()

            def identify_row(self, _y):
                return ""

            def selection(self):
                return self.selected

            def selection_remove(self, *items):
                self.removed = items
                self.selected = ()

        tree = FakeTree()
        menu_instances = []
        panel = object.__new__(LearningWorkspacePanel)
        panel.tree = tree
        panel.selection_mode_var = SimpleNamespace(get=lambda: False)
        panel.action_buttons = {}
        panel.tk = SimpleNamespace(Menu=lambda *args, **kwargs: menu_instances.append((args, kwargs)))
        selected_at_update = []
        panel._tree_selection_changed = lambda: selected_at_update.append(tree.selection())

        result = panel._show_context_menu(SimpleNamespace(y=99, x_root=340, y_root=520))

        self.assertEqual(result, "break")
        self.assertEqual(tree.removed, ("old-row",))
        self.assertEqual(tree.selection(), ())
        self.assertEqual(selected_at_update, [()])
        self.assertEqual(menu_instances, [])

    def test_selection_mode_uses_only_visible_checked_rows(self):
        visible_a = self.root / "a.json"
        visible_b = self.root / "b.json"
        focused_unchecked = self.root / "focus.json"
        hidden_checked = self.root / "filtered.json"
        views = {
            "root": (self.root, self.root, True),
            "a": (self.root, visible_a, False),
            "b": (self.root, visible_b, False),
            "focus": (self.root, focused_unchecked, False),
        }
        selection = ["focus"]
        mode = [True]
        panel = object.__new__(LearningWorkspacePanel)
        panel.tree = SimpleNamespace(selection=lambda: tuple(selection))
        panel.selection_mode_var = SimpleNamespace(get=lambda: mode[0])
        panel.path_by_iid = views
        panel.checked_paths = {
            (os.path.normcase(str(self.root)), os.path.normcase(str(visible_a))),
            (os.path.normcase(str(self.root)), os.path.normcase(str(visible_b))),
            (os.path.normcase(str(self.root)), os.path.normcase(str(hidden_checked))),
        }

        checked = panel._selected_views()
        self.assertEqual(tuple(item[1] for item in checked), (visible_a, visible_b))
        self.assertNotIn(focused_unchecked, tuple(item[1] for item in checked))

        panel.checked_paths.clear()
        self.assertEqual(panel._selected_views(), ())

        mode[0] = False
        selection[:] = ["a", "focus"]
        self.assertEqual(
            tuple(item[1] for item in panel._selected_views()),
            (visible_a, focused_unchecked),
        )

        mode[0] = True
        panel.checked_paths = {
            (os.path.normcase(str(self.root)), os.path.normcase(str(visible_a))),
            (os.path.normcase(str(self.root)), os.path.normcase(str(visible_b))),
        }
        selection[:] = ["focus"]
        self.assertEqual(tuple(item[1] for item in panel._selected_views()), (visible_a, visible_b))

    def test_unified_diff_marks_missing_final_newline(self):
        result = diff_text('{"before":1}', '{"after":2}\n')
        self.assertIn('-{"before":1}\n\\ No newline at end of file\n', result)
        self.assertIn('+{"after":2}\n', result)
        self.assertLess(result.index('\\ No newline at end of file'), result.index('+{"after":2}'))

        both_missing = diff_text("before", "after")
        self.assertEqual(both_missing.count("\\ No newline at end of file"), 2)
        self.assertIn("-before\n\\ No newline at end of file\n+after\n\\ No newline at end of file\n", both_missing)

    def test_compare_action_reads_the_current_saved_file(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "learning_workspace_ui.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        panel = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LearningWorkspacePanel")
        compare = next(node for node in panel.body if isinstance(node, ast.FunctionDef) and node.name == "compare_current")
        calls = {
            node.func.attr for node in ast.walk(compare)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        self.assertIn("open_document", calls)
        self.assertIn("diff_text", calls)

    def _registered_tab_switch_panel(self, *, scope="All open roots"):
        # OpenAI-Codex_SourceCode01: register both editors for real switch validation.
        class FakeEditor:
            def __init__(self, text):
                self.text = text

            def get(self, _start, _end):
                return self.text

        class FakeTabs:
            def __init__(self):
                self.current = "new-tab"
                self.selections = []

            def select(self, tab=None):
                if tab is not None:
                    self.current = tab
                    self.selections.append(tab)
                return self.current

            def tabs(self):
                return ("old-tab", "new-tab")

        panel = object.__new__(LearningWorkspacePanel)
        panel.tk = SimpleNamespace(TclError=RuntimeError)
        panel.shell = SimpleNamespace(winfo_exists=lambda: True)
        panel.active_root = self.root
        panel.roots = [self.root]
        panel.scope_var = SimpleNamespace(get=lambda: scope)
        panel.selection_mode_var = SimpleNamespace(get=lambda: False)
        panel.tree = SimpleNamespace(selection=lambda: ())
        panel.path_by_iid = {}
        panel.editor_tabs = FakeTabs()
        panel._last_editor_tab = "old-tab"
        panel._tab_switching = False
        panel._confirming_pending_changes = False
        panel.database_panels = {}
        panel.step_views = {}
        panel.states_by_tab = {}
        panel.documents = {}
        for tab, filename, saved_text, draft in (
            ("old-tab", "old.json", "saved text", "unsaved draft"),
            ("new-tab", "new.json", "other text", "other text"),
        ):
            document = SimpleNamespace(
                root=self.root, path=self.root / filename, text=saved_text, snapshot="original",
            )
            state = {
                "tab": tab, "document": document, "editor": FakeEditor(draft),
                "draft_revision": 0, "validation": SimpleNamespace(set=Mock()),
            }
            panel.states_by_tab[tab] = state
            panel.documents[panel._key(document.path)] = state
        prompt = Mock(return_value=None)
        panel.messagebox = SimpleNamespace(askyesnocancel=prompt)
        panel._parent = lambda: None
        panel._set_status = Mock()
        panel._record_draft_step = Mock()
        panel._record_step = Mock()
        panel._sync_dirty = Mock()
        panel._update_controls = Mock()
        panel._steps_api = lambda: SimpleNamespace(text_snapshots=lambda *_args, **_kwargs: ("before", "after"))
        panel.editor_path_var = SimpleNamespace(set=Mock())
        panel.path_var = SimpleNamespace(set=Mock())
        return panel, prompt

    def test_unsaved_tab_cancel_keeps_draft_and_restores_previous_tab(self):
        panel, prompt = self._registered_tab_switch_panel()
        first_editor = panel.states_by_tab["old-tab"]["editor"]
        restored = panel.editor_tabs.selections

        panel._editor_tab_changed()

        prompt.assert_called_once_with(
            "Unsaved learning data",
            "Switch editor tabs? Yes saves this file; No keeps its unsaved draft in the current tab; Cancel stays here.",
            parent=None, default="cancel",
        )
        self.assertEqual(first_editor.text, "unsaved draft")
        self.assertEqual(restored, ["old-tab"])
        self.assertEqual(panel._last_editor_tab, "old-tab")
        panel._record_step.assert_not_called()

    def test_same_root_tab_confirmation_rejects_changed_draft(self):
        panel, prompt = self._registered_tab_switch_panel(scope="Current root")
        editor = panel.states_by_tab["old-tab"]["editor"]

        def change_draft(*_args, **_kwargs):
            editor.text = "newer draft"
            return True

        prompt.side_effect = change_draft
        with patch.object(workspace_api, "save_document") as save:
            panel._editor_tab_changed()
        prompt.assert_called_once()
        save.assert_not_called()
        panel._record_step.assert_not_called()
        self.assertEqual(editor.text, "newer draft")
        self.assertEqual(panel.editor_tabs.select(), "old-tab")
        self.assertEqual(panel._last_editor_tab, "old-tab")

    def test_same_root_tab_confirmation_saves_unchanged_draft_and_switches(self):
        panel, prompt = self._registered_tab_switch_panel(scope="Current root")
        state = panel.states_by_tab["old-tab"]
        document = state["document"]
        saved = SimpleNamespace(
            root=self.root, path=document.path, text="unsaved draft", snapshot="saved", backup_path=None,
        )
        prompt.return_value = True
        with patch.object(workspace_api, "save_document", return_value=saved) as save:
            panel._editor_tab_changed()
        prompt.assert_called_once()
        save.assert_called_once_with(self.root, document, "unsaved draft")
        panel._record_step.assert_called_once_with(
            "save_text", self.root, "old.json", "before", "after", scope="saved", count=1,
        )
        self.assertIs(state["document"], saved)
        state["validation"].set.assert_called_once()
        self.assertEqual(panel.editor_tabs.select(), "new-tab")
        self.assertEqual(panel._last_editor_tab, "new-tab")
    def test_close_or_page_leave_cancel_preserves_multiple_drafts(self):
        class FakeEditor:
            def __init__(self, text):
                self.text = text

            def get(self, _start, _end):
                return self.text

        first_path = self.root / "one.json"
        second_path = self.root / "two.json"
        first = {"editor": FakeEditor("draft one"), "tab": "tab-one", "draft_step_after_id": 1,
                 "document": SimpleNamespace(text="saved one", path=first_path, root=self.root)}
        second = {"editor": FakeEditor("draft two"), "tab": "tab-two", "draft_step_after_id": 2,
                  "document": SimpleNamespace(text="saved two", path=second_path, root=self.root)}
        panel = object.__new__(LearningWorkspacePanel)
        toplevel = object()
        panel.tk = SimpleNamespace(TclError=RuntimeError)
        panel.shell = SimpleNamespace(winfo_exists=lambda: True, winfo_toplevel=lambda: toplevel)
        panel.editor_tabs = SimpleNamespace(select=lambda: "tab-one")
        panel._confirming_pending_changes = False
        panel.active_root = self.root
        panel.roots = [self.root]
        panel.selection_mode_var = SimpleNamespace(get=lambda: False)
        panel.tree = SimpleNamespace(selection=lambda: ("row-one",))
        panel.path_by_iid = {"row-one": (self.root, first_path, False)}
        panel.documents = {str(first_path): first, str(second_path): second}
        panel.states_by_tab = {"tab-one": first, "tab-two": second}
        panel.database_panels = {}
        prompt = Mock(return_value=None)
        panel.messagebox = SimpleNamespace(askyesnocancel=prompt)
        panel._save_state = Mock()
        panel._replace_editor_text = Mock()
        panel._record_draft_step = Mock()
        panel._record_step = Mock()

        self.assertFalse(panel.confirm_pending_changes())
        prompt.assert_called_once()
        self.assertEqual(prompt.call_args.args[0], "Unsaved learning data")
        self.assertIn("save all 2 edited file(s)", prompt.call_args.args[1])
        self.assertEqual(prompt.call_args.kwargs, {"parent": toplevel, "default": "cancel"})
        self.assertEqual(first["editor"].text, "draft one")
        self.assertEqual(second["editor"].text, "draft two")
        self.assertIs(panel.documents[str(first_path)], first)
        self.assertIs(panel.documents[str(second_path)], second)
        self.assertEqual((first["draft_step_after_id"], second["draft_step_after_id"]), (1, 2))
        self.assertFalse(panel._confirming_pending_changes)
        panel._save_state.assert_not_called()
        panel._replace_editor_text.assert_not_called()
        panel._record_draft_step.assert_not_called()
        panel._record_step.assert_not_called()

    def test_visible_undo_and_redo_call_the_current_editor_history(self):
        class FakeEditor:
            def __init__(self):
                self.calls = []
                self.text = "unchanged draft"

            def get(self, _start, _end):
                return self.text

            def edit_undo(self):
                self.calls.append("undo")

            def edit_redo(self):
                self.calls.append("redo")

        editor = FakeEditor()
        panel = object.__new__(LearningWorkspacePanel)
        state = {"editor": editor, "draft_step_before": editor.text}
        panel._current_state = lambda: state
        panel._sync_dirty = lambda current: self.assertIs(current, state)
        panel._set_status = lambda _message: None
        panel.tk = SimpleNamespace(TclError=RuntimeError)

        panel.undo_current()
        panel.redo_current()

        self.assertEqual(editor.calls, ["undo", "redo"])

    def test_context_menu_is_paused_during_checkbox_batch_selection(self):
        class FakeTree:
            def identify_row(self, _y):
                raise AssertionError("Context menu must not retarget checkbox batches")

        messages = []
        panel = object.__new__(LearningWorkspacePanel)
        panel.selection_mode_var = SimpleNamespace(get=lambda: True)
        panel.tree = FakeTree()
        panel._set_status = messages.append

        result = panel._show_context_menu(SimpleNamespace(y=12, x_root=0, y_root=0))

        self.assertEqual(result, "break")
        self.assertEqual(len(messages), 1)
        self.assertIn("checked rows", messages[0])

    def _headless_import_panel(self, messages):
        from tkinter import TclError

        def option(value):
            return SimpleNamespace(
                get=lambda: value, trace_add=Mock(return_value="import-context-trace"),
                trace_remove=Mock(),
            )

        panel = object.__new__(LearningWorkspacePanel)
        panel.active_root = self.root
        panel.roots = [self.root]
        panel.shell = SimpleNamespace(winfo_viewable=lambda: True, winfo_exists=lambda: True)
        panel.tree = SimpleNamespace(selection=lambda: ())
        panel.editor_tabs = SimpleNamespace(select=lambda: "")
        panel.path_by_iid = {}
        panel.states_by_tab = {}
        panel.database_panels = {}
        panel.step_views = {}
        panel._visible_pane = "tree"
        panel.tk = SimpleNamespace(TclError=TclError)
        panel.query_var = option("")
        panel.filter_var = option("All files")
        panel.sort_var = option("Name")
        panel.scope_var = option("Current root")
        panel.selection_mode_var = option(False)
        panel.action_hint_var = Mock()
        panel.messagebox = SimpleNamespace(
            askyesno=Mock(side_effect=AssertionError("Import bypassed the shared dialog")),
        )
        panel._record_paths_step = Mock(side_effect=AssertionError("Cancelled import wrote a Step"))
        panel._parent = lambda: None
        panel._set_status = messages.append
        return panel

    def _cancel_after_real_import_preflight(self, source_hashes):
        # OpenAI-Codex_SourceCode05: the dialog double exercises the real plan before cancelling.
        def cancel(parent, *, preflight, confirm_context, commit, on_committed, scan, publish, current):
            self.assertIsNone(parent)
            self.assertIs(current(), True)
            plan = preflight()
            self.assertIsInstance(plan, workspace_api.WorkspaceTransferPlan)
            self.assertEqual(plan.root, self.root)
            self.assertEqual(plan.destination, self.root)
            self.assertEqual(tuple(item.source for item in plan.items), tuple(source_hashes))
            self.assertEqual(plan.total_files, len(source_hashes))
            self.assertEqual(plan.total_bytes, sum(path.stat().st_size for path in source_hashes))
            self.assertEqual(
                {item.source: item.files[0].snapshot.sha256 for item in plan.items},
                source_hashes,
            )
            self.assertIs(current(), True)
            self.assertEqual(tuple(self.root.iterdir()), ())
            return None

        return cancel

    def test_manual_import_cancel_preserves_source_and_destination_hashes(self):
        source = self.base / "manual.json"
        source.write_bytes(b'{"manual":true}')
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        messages = []
        events = []
        panel = self._headless_import_panel(messages)
        panel.before_file_dialog = lambda: events.append("pause")
        panel.filedialog = SimpleNamespace(
            askopenfilenames=lambda **kwargs: events.append("dialog") or (str(source),)
        )

        with (
            patch(
                "shadowplayer_worker.app.learning_import_ui.run_import_dialog",
                side_effect=self._cancel_after_real_import_preflight({source: source_hash}),
            ) as dialog,
            patch.object(
                workspace_api, "execute_import_plan", autospec=True,
                side_effect=AssertionError("Cancelled import attempted to write"),
            ) as commit,
        ):
            panel.import_file_dialog()

        dialog.assert_called_once()
        commit.assert_not_called()
        panel._record_paths_step.assert_not_called()
        panel.messagebox.askyesno.assert_not_called()

        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_hash)
        self.assertEqual(tuple(self.root.iterdir()), ())
        self.assertIn("cancelled", messages[-1].casefold())
        self.assertEqual(events, ["pause", "dialog"])

    def test_workspace_file_dialog_is_blocked_if_scope_cannot_be_paused(self):
        messages = []
        dialog_calls = []
        panel = object.__new__(LearningWorkspacePanel)
        panel.before_file_dialog = lambda: (_ for _ in ()).throw(RuntimeError("test pause failure"))
        panel.filedialog = SimpleNamespace(
            askdirectory=lambda **kwargs: dialog_calls.append(kwargs),
        )
        panel._set_status = messages.append

        panel.add_root_dialog()

        self.assertEqual(dialog_calls, [])
        self.assertIn("could not be safely paused", messages[-1])

    def test_every_workspace_file_chooser_runs_the_capture_preflight_first(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "learning_workspace_ui.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        panel = next(node for node in tree.body
                     if isinstance(node, ast.ClassDef) and node.name == "LearningWorkspacePanel")
        methods = {node.name: node for node in panel.body if isinstance(node, ast.FunctionDef)}
        def method_calls(method, names):
            return [
                node for node in ast.walk(method)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in names
            ]

        chooser_names = ("askopenfilename", "askopenfilenames", "askdirectory", "asksaveasfilename")
        shared = methods["_run_workspace_import"]
        pause = next(
            node for node in ast.walk(shared)
            if isinstance(node, ast.If) and isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and node.test.operand in method_calls(node.test, ("_before_file_dialog",))
        )
        self.assertTrue(any(
            isinstance(statement, ast.Return) and isinstance(statement.value, ast.Constant)
            and statement.value.value is False for statement in pause.body
        ))
        choose_sources = next(
            node for node in ast.walk(shared)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "choose_sources"
        )
        self.assertLess(pause.lineno, choose_sources.lineno)

        for name, expected in (
            ("import_file_dialog", "askopenfilenames"),
            ("import_folder_dialog", "askdirectory"),
        ):
            with self.subTest(method=name):
                method = methods[name]
                choosers = method_calls(method, chooser_names)
                self.assertEqual([call.func.attr for call in choosers], [expected])
                delegation, = method_calls(method, ("_run_workspace_import",))
                callback = delegation.args[0]
                if isinstance(callback, ast.Name):
                    callback = next(
                        node for node in method.body
                        if isinstance(node, ast.FunctionDef) and node.name == callback.id
                    )
                self.assertIn(choosers[0], tuple(ast.walk(callback)))

        for name in ("add_root_dialog", "move_selected"):
            with self.subTest(method=name):
                method = methods[name]
                preflight = min(call.lineno for call in method_calls(method, ("_before_file_dialog",)))
                chooser = min(call.lineno for call in method_calls(method, chooser_names))
                self.assertLess(preflight, chooser)

        # OpenAI-Codex_SourceCode02: all export entry points share the guarded chooser.
        for name, kind in (
            ("export_selected", "batch"),
            ("export_file_dialog", "file"),
            ("export_folder_dialog", "folder"),
        ):
            with self.subTest(method=name):
                method = methods[name]
                self.assertEqual(method_calls(method, chooser_names), [])
                delegation, = method_calls(method, ("_run_workspace_export",))
                expected = ast.parse(f"self._run_workspace_export({kind!r})", mode="eval").body
                self.assertEqual(ast.dump(delegation), ast.dump(expected))
                statement, = method.body
                self.assertIsInstance(statement, ast.Return)
                self.assertIs(statement.value, delegation)

        shared = methods["_run_workspace_export"]
        preflight, = method_calls(shared, ("_before_file_dialog",))
        expected = ast.parse("self._before_file_dialog(import_context=context)", mode="eval").body
        self.assertEqual(ast.dump(preflight), ast.dump(expected))
        (suite, guard), = (
            (block.body, statement)
            for block in shared.body if isinstance(block, ast.Try)
            for statement in block.body
            if isinstance(statement, ast.If) and isinstance(statement.test, ast.UnaryOp)
            and isinstance(statement.test.op, ast.Not) and statement.test.operand is preflight
        )
        blocked, = guard.body
        self.assertIsInstance(blocked, ast.Return)
        self.assertIsInstance(blocked.value, ast.Constant)
        self.assertIs(blocked.value.value, False)
        self.assertEqual(guard.orelse, [])

        choosers = method_calls(shared, chooser_names)
        self.assertCountEqual([call.func.attr for call in choosers], ["asksaveasfilename", "askdirectory"])
        filedialog = ast.parse("self.filedialog", mode="eval").body
        for chooser in choosers:
            self.assertEqual(ast.dump(chooser.func.value), ast.dump(filedialog))
        after_guard = ast.Module(body=suite[suite.index(guard) + 1:], type_ignores=[])
        self.assertCountEqual(method_calls(after_guard, chooser_names), choosers)

    def test_each_export_entry_stops_before_chooser_when_capture_preflight_is_denied(self):
        folder = self.root / "examples"
        folder.mkdir()
        source = folder / "saved.json"
        other = self.root / "other.json"
        sources = {source: b'{"saved":1}', other: b'{"saved":2}'}
        for path, payload in sources.items():
            path.write_bytes(payload)

        for action, selection in (
            ("export_selected", ((self.root, source, False), (self.root, other, False))),
            ("export_file_dialog", ((self.root, source, False),)),
            ("export_folder_dialog", ((self.root, folder, True),)),
        ):
            with self.subTest(method=action):
                panel = self._headless_import_panel([])
                panel.path_by_iid = {str(index): view for index, view in enumerate(selection)}
                panel.tree.selection = lambda: tuple(panel.path_by_iid)
                seen_contexts = []

                def refuse_capture_pause():
                    seen_contexts.append(panel._import_context)
                    return False

                panel.before_file_dialog = Mock(side_effect=refuse_capture_pause)
                panel.filedialog = SimpleNamespace(
                    askdirectory=Mock(side_effect=AssertionError("Export opened a folder chooser after denial")),
                    asksaveasfilename=Mock(side_effect=AssertionError("Export opened a save chooser after denial")),
                )
                with patch(
                    "shadowplayer_worker.app.learning_import_ui.run_export_dialog",
                    side_effect=AssertionError("Export reached transfer review after denial"),
                ) as dialog:
                    self.assertIs(getattr(panel, action)(), False)

                panel.before_file_dialog.assert_called_once_with()
                context, = seen_contexts
                self.assertIs(context.exporting, True)
                self.assertEqual(context.views, selection)
                self.assertFalse(panel.import_in_progress)
                panel.filedialog.askdirectory.assert_not_called()
                panel.filedialog.asksaveasfilename.assert_not_called()
                dialog.assert_not_called()
                panel._record_paths_step.assert_not_called()
                self.assertEqual(set(self.base.iterdir()), {self.root})
                self.assertEqual(set(self.root.iterdir()), {folder, other})
                self.assertEqual(tuple(folder.iterdir()), (source,))
                self.assertEqual({path: path.read_bytes() for path in sources}, sources)

    def test_drop_cancel_preserves_all_source_hashes_and_workspace(self):
        sources = []
        source_hashes = {}
        for name, payload in (("one.json", b'{"one":1}'), ("two.jsonl", b'{"two":2}\n')):
            source = self.base / name
            source.write_bytes(payload)
            sources.append(source)
            source_hashes[source] = hashlib.sha256(payload).hexdigest()

        messages = []
        panel = self._headless_import_panel(messages)

        with (
            patch(
                "shadowplayer_worker.app.learning_import_ui.run_import_dialog",
                side_effect=self._cancel_after_real_import_preflight(source_hashes),
            ) as dialog,
            patch.object(
                workspace_api, "execute_import_plan", autospec=True,
                side_effect=AssertionError("Cancelled import attempted to write"),
            ) as commit,
        ):
            self.assertFalse(panel.handle_drop(tuple(sources)))

        dialog.assert_called_once()
        commit.assert_not_called()
        panel._record_paths_step.assert_not_called()
        panel.messagebox.askyesno.assert_not_called()
        self.assertEqual(
            {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in sources},
            source_hashes,
        )
        self.assertEqual(tuple(self.root.iterdir()), ())
        self.assertIn("cancelled", messages[-1].casefold())

    def test_import_source_change_after_preflight_leaves_no_partial_batch(self):
        first = self.base / "first.json"
        second = self.base / "second.json"
        first.write_bytes(b'{"version":1}')
        second.write_bytes(b'{"version":1}')
        plan = plan_import_entries(self.root, (first, second), self.root)
        original_hashes = {
            path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)
        }
        second.write_bytes(b'{"version":2}')
        changed_hash = hashlib.sha256(second.read_bytes()).hexdigest()

        with self.assertRaises(WorkspaceConflict):
            execute_import_plan(plan)

        self.assertEqual(tuple(self.root.iterdir()), ())
        self.assertFalse(any(path.name.startswith(".shadowplayer-transfer-") for path in self.root.iterdir()))
        self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), original_hashes[first])
        self.assertEqual(hashlib.sha256(second.read_bytes()).hexdigest(), changed_hash)

    def test_batch_import_commit_failure_rolls_back_without_overwrite(self):
        sources = []
        source_hashes = {}
        for name in ("one.json", "two.json"):
            source = self.base / name
            source.write_text(json.dumps({"source": name}), encoding="utf-8")
            sources.append(source)
            source_hashes[source] = hashlib.sha256(source.read_bytes()).hexdigest()
        plan = plan_import_entries(self.root, sources, self.root)
        original_rename = workspace_api.rename_no_replace

        def fail_second_commit(source, destination):
            if Path(destination).name == "two.json":
                raise OSError("synthetic second commit failure")
            return original_rename(source, destination)

        with patch.object(workspace_api, "rename_no_replace", side_effect=fail_second_commit):
            with self.assertRaisesRegex(OSError, "synthetic second commit failure"):
                execute_import_plan(plan)

        self.assertEqual(tuple(self.root.iterdir()), ())
        self.assertEqual(
            {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in sources},
            source_hashes,
        )

    def test_batch_move_failure_rolls_back_original_bytes(self):
        source_a = self.root / "a.json"
        source_b = self.root / "b.json"
        source_a.write_bytes(b'{"a":1}')
        source_b.write_bytes(b'{"b":2}')
        destination = self.root / "destination"
        destination.mkdir()
        hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (source_a, source_b)}
        original_rename = workspace_api.rename_no_replace

        def fail_second_stage(source, target):
            if Path(source) == source_b and Path(target).name.startswith("item-"):
                raise OSError("synthetic second move failure")
            return original_rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=fail_second_stage):
            with self.assertRaisesRegex(OSError, "synthetic second move failure"):
                move_entries(self.root, (source_a, source_b), destination)

        self.assertEqual({path: hashlib.sha256(path.read_bytes()).hexdigest() for path in hashes}, hashes)
        self.assertEqual(tuple(destination.iterdir()), ())
        self.assertFalse(any(path.name.startswith(".shadowplayer-batch-") for path in self.root.iterdir()))

    # OpenAI-Codex_SourceCode05
    def test_recovery_plan_bounds_only_the_selected_subtree_without_reading_data(self):
        selected = self.root / "selected"
        nested = selected / "nested"
        nested.mkdir(parents=True)
        (nested / "data.json").write_bytes(b"synthetic original")
        outside = self.root / "unselected"
        outside.mkdir()
        original_scandir = os.scandir
        observed = []

        def scoped_scandir(path):
            path = Path(path)
            self.assertIn(path, (selected, nested))
            observed.append(path)
            return original_scandir(path)

        with (
            patch.object(workspace_api.os, "scandir", side_effect=scoped_scandir),
            patch.object(workspace_api, "_read_stable", side_effect=AssertionError("Read file content")),
        ):
            plan = workspace_api.plan_recovery(self.root, (selected,))
        self.assertEqual(plan.paths, (selected,))
        self.assertEqual(observed, [selected, nested])
        with patch.object(workspace_api, "MAX_SCAN_ENTRIES", 2):
            with self.assertRaisesRegex(workspace_api.WorkspaceError, "scan limits"):
                workspace_api.plan_recovery(self.root, (selected,))
        with patch.object(workspace_api, "_MAX_RECOVERY_DEPTH", 1):
            with self.assertRaisesRegex(workspace_api.WorkspaceError, "scan limits"):
                workspace_api.plan_recovery(self.root, (selected,))

    def test_recovery_plan_rejects_nested_mount_before_scanning_it(self):
        selected = self.root / "selected"
        nested = selected / "mounted"
        nested.mkdir(parents=True)
        seen = []
        original_scandir = os.scandir

        def scoped_scandir(path):
            self.assertEqual(Path(path), selected)
            seen.append(path)
            return original_scandir(path)

        with (
            patch.object(workspace_api, "_recovery_nested_mounts",
                         return_value=frozenset((Path("selected") / "mounted",))),
            patch.object(workspace_api.os, "scandir", side_effect=scoped_scandir),
        ):
            with self.assertRaisesRegex(workspace_api.RecoveryConflict, "nested mount"):
                workspace_api.plan_recovery(self.root, (selected,))
        self.assertEqual(seen, [selected])

    def test_recovery_commit_rejects_a_stale_plan_before_creating_a_bucket(self):
        selected = self.root / "closed"
        selected.mkdir()
        unopened = selected / "unopened.json"
        unopened.write_bytes(b"{}")
        plan = workspace_api.plan_recovery(self.root, (selected,))
        unopened.write_bytes(b'{"longer": true}')

        with self.assertRaises(workspace_api.RecoveryConflict):
            trash_entries(self.root, (selected,), expected=plan)

        self.assertEqual(unopened.read_bytes(), b'{"longer": true}')
        self.assertFalse((self.root / ".shadowplayer-trash").exists())

    def test_batch_recovery_rolls_back_and_restores_only_selected_item(self):
        first = self.root / "first.json"
        second = self.root / "second.json"
        first.write_bytes(b'{"first":1}')
        second.write_bytes(b'{"second":2}')
        original_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)}
        original_rename = workspace_api.rename_no_replace

        def fail_second_trash(source, target):
            if Path(source) == second:
                raise OSError("synthetic second recovery failure")
            return original_rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=fail_second_trash):
            with self.assertRaisesRegex(OSError, "synthetic second recovery failure"):
                trash_entries(self.root, (first, second))

        self.assertEqual({path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)}, original_hashes)
        self.assertFalse(has_recoverable_deletions(self.root))

        trash_entries(self.root, (first, second))
        items = list_recoverable_deletions(self.root)
        self.assertEqual({item["relative_path"] for item in items}, {"first.json", "second.json"})
        first_item = next(item for item in items if item["relative_path"] == "first.json")
        restored = restore_recoverable_item(self.root, first_item["bucket_id"], "first.json")
        self.assertEqual(restored.read_bytes(), b'{"first":1}')
        remaining = list_recoverable_deletions(self.root)
        self.assertEqual([item["relative_path"] for item in remaining], ["second.json"])

        second.write_bytes(b'{"external":true}')
        external_hash = hashlib.sha256(second.read_bytes()).hexdigest()
        second_item = remaining[0]
        with self.assertRaises(FileExistsError):
            restore_recoverable_item(self.root, second_item["bucket_id"], "second.json")
        self.assertEqual(hashlib.sha256(second.read_bytes()).hexdigest(), external_hash)
        self.assertEqual([item["relative_path"] for item in list_recoverable_deletions(self.root)], ["second.json"])

    def test_recovery_manifest_external_change_is_never_replaced(self):
        bucket = self.root / ".shadowplayer-trash" / "synthetic-bucket"
        bucket.mkdir(parents=True)
        manifest = bucket / "restore.json"
        manifest.write_bytes(b'{"version":1}')
        expected = manifest.read_bytes()
        changed = b'{"version":2}'
        manifest.write_bytes(changed)

        with self.assertRaises(WorkspaceConflict):
            workspace_api._replace_recovery_manifest(
                manifest, {"version": 3}, expected_bytes=expected,
            )

        self.assertEqual(manifest.read_bytes(), changed)
        self.assertEqual(tuple(path.name for path in bucket.iterdir()), ("restore.json",))

    def test_recovery_manifest_preserves_preexisting_staging_collision(self):
        bucket = self.root / ".shadowplayer-trash" / "collision-bucket"
        bucket.mkdir(parents=True)
        manifest = bucket / "restore.json"
        original = b'{"version":1}'
        manifest.write_bytes(original)
        collision = bucket / ".restore-collision.tmp"
        collision_bytes = b"foreign staging file"
        collision.write_bytes(collision_bytes)
        with patch.object(workspace_api.uuid, "uuid4", return_value=SimpleNamespace(hex="collision")):
            with self.assertRaises(FileExistsError):
                workspace_api._replace_recovery_manifest(manifest, {"version": 2})
        self.assertEqual(manifest.read_bytes(), original)
        self.assertEqual(collision.read_bytes(), collision_bytes)

    def test_batch_export_is_copy_only_refuses_overwrite_and_rolls_back(self):
        first = self.root / "first.json"
        second = self.root / "second.jsonl"
        first.write_bytes(b'{"first":1}')
        second.write_bytes(b'{"second":2}\n')
        source_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)}
        destination = self.base / "exports"
        destination.mkdir()
        exported = export_entries(self.root, (first, second), destination)
        self.assertEqual(tuple(path.name for path in exported), ("first.json", "second.jsonl"))
        self.assertEqual({path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)}, source_hashes)
        exported_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in exported}
        with self.assertRaises(FileExistsError):
            export_entries(self.root, (first, second), destination)
        self.assertEqual({path: hashlib.sha256(path.read_bytes()).hexdigest() for path in exported}, exported_hashes)

        failing_destination = self.base / "failed-exports"
        failing_destination.mkdir()
        original_rename = workspace_api.rename_no_replace

        def fail_second_export(source, target):
            if Path(target).name == "second.jsonl":
                raise OSError("synthetic second export failure")
            return original_rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=fail_second_export):
            with self.assertRaisesRegex(OSError, "synthetic second export failure"):
                export_entries(self.root, (first, second), failing_destination)
        self.assertEqual(tuple(failing_destination.iterdir()), ())
        self.assertEqual({path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)}, source_hashes)

    # OpenAI-Codex_SourceCode02: Inject competing writes at the real no-replace boundary.
    def test_import_late_collision_rolls_back_known_outputs_only(self):
        folder = self.base / "first"
        folder.mkdir()
        (folder / "child.json").write_bytes(b'{"source":1}')
        second = self.base / "second.json"
        second.write_bytes(b'{"source":2}')
        plan = plan_import_entries(self.root, (folder, second), self.root)
        collision = self.root / second.name
        rename = workspace_api.rename_no_replace
        observed = []

        def compete(source, destination):
            observed.append((source, destination))
            if destination == collision and source.parent != self.root:
                collision.write_bytes(b'{"external":true}')
            return rename(source, destination)

        with patch.object(workspace_api, "rename_no_replace", side_effect=compete):
            with self.assertRaises(FileExistsError):
                execute_import_plan(plan)

        self.assertEqual(tuple(self.root.iterdir()), (collision,))
        self.assertEqual(collision.read_bytes(), b'{"external":true}')
        self.assertEqual((folder / "child.json").read_bytes(), b'{"source":1}')
        self.assertEqual(second.read_bytes(), b'{"source":2}')
        self.assertEqual(len(observed), 3)
        self.assertEqual(observed[-1], (self.root / folder.name, observed[0][0]))

    def test_export_rollback_preserves_changed_published_tree_and_late_directory(self):
        first = self.root / "first"
        second = self.root / "second"
        first.mkdir()
        second.mkdir()
        (first / "child.json").write_bytes(b'{"original":1}')
        destination = self.base / "exports"
        destination.mkdir()
        published = destination / first.name
        collision = destination / second.name
        rename = workspace_api.rename_no_replace

        def compete(source, target):
            if target == collision:
                # A directory can appear after the existence check even when empty.
                collision.mkdir()
                (published / "late.json").write_bytes(b'{"external":true}')
            return rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=compete) as move:
            with self.assertRaisesRegex(ExportRollbackIncomplete, "rollback was incomplete") as failure:
                export_entries(self.root, (first, second), destination)

        self.assertEqual(move.call_count, 2)
        self.assertTrue(collision.is_dir())
        self.assertEqual(tuple(collision.iterdir()), ())
        self.assertEqual((published / "late.json").read_bytes(), b'{"external":true}')
        self.assertEqual((published / "child.json").read_bytes(), b'{"original":1}')
        self.assertEqual(tuple(first.iterdir()), (first / "child.json",))
        stage, = destination.glob(".shadowplayer-transfer-*")
        self.assertEqual(failure.exception.staging_directory, stage)
        self.assertTrue((stage / "item-00001").is_dir())

    def test_import_rollback_preserves_new_file_in_private_stage(self):
        source = self.base / "first.json"
        source.write_bytes(b'{"original":1}')
        original = workspace_api.rename_no_replace
        abandoned = None

        def fail_commit(slot, target):
            nonlocal abandoned
            if target == self.root / source.name:
                abandoned = slot.parent / "late.json"
                abandoned.write_bytes(b'{"external":true}')
                raise OSError("synthetic commit failure")
            return original(slot, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=fail_commit):
            with self.assertRaisesRegex(WorkspaceConflict, "rollback was incomplete"):
                import_entries(self.root, (source,), self.root)

        self.assertIsNotNone(abandoned)
        self.assertFalse((self.root / source.name).exists())
        self.assertEqual(abandoned.read_bytes(), b'{"external":true}')
        self.assertEqual((abandoned.parent / "item-00000").read_bytes(), source.read_bytes())

    def test_rename_preserves_empty_directory_created_at_commit(self):
        source = self.root / "source"
        source.mkdir()
        (source / "child.json").write_bytes(b'{"original":true}')
        collision = self.root / "destination"
        rename = workspace_api.rename_no_replace
        external_identity = []

        def compete(old, new):
            self.assertEqual((old, new), (source, collision))
            collision.mkdir()
            external_identity.append(collision.stat().st_ino)
            return rename(old, new)

        with patch.object(workspace_api, "rename_no_replace", side_effect=compete):
            with self.assertRaises(FileExistsError):
                rename_entry(self.root, source, collision.name)

        self.assertEqual([collision.stat().st_ino], external_identity)
        self.assertEqual(tuple(collision.iterdir()), ())
        self.assertEqual((source / "child.json").read_bytes(), b'{"original":true}')

    def test_batch_move_rollback_never_overwrites_recreated_original(self):
        first = self.root / "first.json"
        second = self.root / "second.json"
        destination = self.root / "destination"
        destination.mkdir()
        first.write_bytes(b'{"original":1}')
        second.write_bytes(b'{"original":2}')
        target_collision = destination / second.name
        rename = workspace_api.rename_no_replace

        def compete(source, target):
            if target == target_collision:
                first.write_bytes(b'{"external":1}')
                target_collision.write_bytes(b'{"external":2}')
            return rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=compete):
            with self.assertRaisesRegex(WorkspaceConflict, "staging directory"):
                move_entries(self.root, (first, second), destination)

        self.assertEqual(first.read_bytes(), b'{"external":1}')
        self.assertEqual(second.read_bytes(), b'{"original":2}')
        self.assertEqual(target_collision.read_bytes(), b'{"external":2}')
        self.assertFalse((destination / first.name).exists())
        stage, = self.root.glob(".shadowplayer-batch-*")
        self.assertEqual((stage / "item-00000").read_bytes(), b'{"original":1}')

    def test_recovery_rollback_keeps_replaced_staged_child_and_foreign_manifest(self):
        first = self.root / "first"
        first.mkdir()
        (first / "child.json").write_bytes(b'{"original":1}')
        second = self.root / "second.json"
        second.write_bytes(b'{"original":2}')
        rename = workspace_api.rename_no_replace

        def compete(source, target):
            if source == second:
                bucket = target.parent
                staged_child = bucket / "entry-00000" / "child.json"
                staged_child.write_bytes(b'{"external":1}')
                (bucket / "restore.json").write_bytes(b'{"external":true}')
                raise OSError("synthetic recovery failure")
            return rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=compete) as move:
            with self.assertRaisesRegex(WorkspaceConflict, "recovery bucket"):
                trash_entries(self.root, (first, second))

        self.assertEqual(move.call_count, 2)
        self.assertFalse(first.exists())
        self.assertEqual(second.read_bytes(), b'{"original":2}')
        bucket, = (self.root / ".shadowplayer-trash").iterdir()
        self.assertEqual((bucket / "entry-00000" / "child.json").read_bytes(), b'{"external":1}')
        self.assertEqual((bucket / "restore.json").read_bytes(), b'{"external":true}')

    # OpenAI-Codex_SourceCode02: Ordinary workspace transactions only inspect metadata.
    def test_move_and_recovery_do_not_open_ordinary_child_payloads(self):
        original = self.root / "original"
        original.mkdir()
        (original / "empty").mkdir()
        payload_name = "ordinary-payload.txt"
        payload = b"unrelated synthetic text"
        (original / payload_name).write_bytes(payload)
        other = self.root / "other"
        other.mkdir()
        destination = self.root / "destination"
        destination.mkdir()
        collision = destination / other.name
        rename = workspace_api.rename_no_replace
        os_open = os.open
        path_open = Path.open

        def reject_payload(path):
            if isinstance(path, (str, os.PathLike)) and Path(path).name == payload_name:
                self.fail("An ordinary child was opened during a metadata-only transaction")

        def checked_os_open(path, *args, **kwargs):
            reject_payload(path)
            return os_open(path, *args, **kwargs)

        def checked_path_open(path, *args, **kwargs):
            reject_payload(path)
            return path_open(path, *args, **kwargs)

        def compete(source, target):
            if target == collision:
                collision.mkdir()
            return rename(source, target)

        with (
            patch.object(os, "open", side_effect=checked_os_open),
            patch.object(Path, "open", checked_path_open),
        ):
            with patch.object(workspace_api, "rename_no_replace", side_effect=compete):
                with self.assertRaises(FileExistsError):
                    move_entries(self.root, (original, other), destination)

            self.assertTrue((original / "empty").is_dir())
            self.assertTrue(other.is_dir())
            self.assertEqual(tuple(destination.iterdir()), (collision,))
            self.assertFalse(any(self.root.glob(".shadowplayer-batch-*")))

            moved = move_entry(self.root, original, destination)
            self.assertEqual(moved, destination / original.name)
            self.assertFalse(original.exists())
            trash_entries(self.root, (moved,))
            self.assertFalse(moved.exists())
            item, = list_recoverable_deletions(self.root)
            self.assertEqual(
                restore_recoverable_item(self.root, item["bucket_id"], item["relative_path"]), moved,
            )
            trash_entries(self.root, (moved,))
            self.assertEqual(undo_last_delete(self.root), moved)

        self.assertEqual((moved / payload_name).read_bytes(), payload)
        self.assertEqual(tuple((moved / "empty").iterdir()), ())
        self.assertEqual(tuple(collision.iterdir()), ())
        self.assertFalse(has_recoverable_deletions(self.root))

    def test_undo_keeps_edited_restored_file_on_second_destination_collision(self):
        first = self.root / "first.json"
        second = self.root / "second.json"
        first.write_bytes(b'{"value":1}')
        second.write_bytes(b'{"value":2}')
        trash_entries(self.root, (first, second))
        bucket, = (self.root / ".shadowplayer-trash").iterdir()
        manifest = bucket / "restore.json"
        manifest_bytes = manifest.read_bytes()
        rename = workspace_api.rename_no_replace

        def compete(source, target):
            if target == second:
                before = first.stat()
                first.write_bytes(b'{"value":3}')
                os.utime(first, ns=(before.st_atime_ns, before.st_mtime_ns - 10_000_000_000))
                self.assertNotEqual(first.stat().st_mtime_ns, before.st_mtime_ns)
                second.write_bytes(b'{"external":true}')
            return rename(source, target)

        with patch.object(workspace_api, "rename_no_replace", side_effect=compete) as move:
            with self.assertRaisesRegex(WorkspaceConflict, "recovery bucket"):
                undo_last_delete(self.root)

        self.assertEqual(move.call_count, 2)
        self.assertEqual(first.read_bytes(), b'{"value":3}')
        self.assertEqual(second.read_bytes(), b'{"external":true}')
        self.assertFalse((bucket / "entry-00000").exists())
        self.assertEqual((bucket / "entry-00001").read_bytes(), b'{"value":2}')
        self.assertEqual(manifest.read_bytes(), manifest_bytes)

    def test_sensitive_data_is_blocked_and_workspace_statistics_are_bounded(self):
        secret = self.root / "api_token.json"
        secret.write_text('{"token":"synthetic"}', encoding="utf-8")
        with self.assertRaises(WorkspaceError):
            open_document(self.root, secret)

        external_folder = self.base / "import-with-secret"
        external_folder.mkdir()
        (external_folder / "safe.json").write_text("{}", encoding="utf-8")
        sensitive = external_folder / "refresh_token.json"
        sensitive.write_text('{"token":"synthetic"}', encoding="utf-8")
        with self.assertRaises(WorkspaceError):
            import_folder(self.root, external_folder, self.root)
        self.assertFalse((self.root / external_folder.name).exists())

        valid_json = self.root / "valid.json"
        valid_json.write_text('{"sample":true}', encoding="utf-8")
        invalid_jsonl = self.root / "events.jsonl"
        invalid_jsonl.write_text('{"event":1}\nnot-json\n', encoding="utf-8")
        policy = package.PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            policy.record(index, 80 * action, 5, action)
        self.assertTrue(policy.train())
        model = self.root / "model.zip"
        package.save_package(policy, model)
        model_hash = hashlib.sha256(model.read_bytes()).hexdigest()
        invalid_zip = self.root / "broken.zip"
        invalid_zip.write_bytes(b"not a zip")
        invalid_zip_hash = hashlib.sha256(invalid_zip.read_bytes()).hexdigest()

        json_report = check_file_integrity(self.root, valid_json)
        jsonl_report = check_file_integrity(self.root, invalid_jsonl)
        model_report = check_file_integrity(self.root, model)
        broken_report = check_file_integrity(self.root, invalid_zip)
        self.assertTrue(json_report["valid"])
        self.assertEqual(json_report["record_count"], 1)
        self.assertFalse(jsonl_report["valid"])
        self.assertEqual(jsonl_report["record_count"], 2)
        self.assertTrue(model_report["valid"])
        self.assertEqual(model_report["model"]["sample_count"], 20)
        self.assertEqual(sum(model_report["model"]["action_counts"].values()), 20)
        self.assertEqual(model_report["sha256"], model_hash)
        self.assertEqual(hashlib.sha256(model.read_bytes()).hexdigest(), model_hash)
        self.assertFalse(broken_report["valid"])
        self.assertEqual(hashlib.sha256(invalid_zip.read_bytes()).hexdigest(), invalid_zip_hash)

        summary = summarize_workspace(self.root, max_files=2, max_bytes=1024 * 1024)
        self.assertEqual(summary["files_scanned"], 2)
        self.assertGreater(summary["skipped_sensitive"], 0)
        self.assertTrue(summary["truncated"])

    def test_continuous_v3_v4_v5_ai_integrity_and_workspace_summaries(self):
        def continuous_policy():
            policy = package.PlayStyle()
            for index in range(24):
                action = (-0.75, 0.0, 0.4)[index % 3]
                policy.record(index / 30, (index % 3) * 20, 50, action)
            self.assertTrue(policy.train())
            return policy

        v3_policy = continuous_policy()
        v3_path = self.root / "continuous-v3.zip"
        package.save_package(v3_policy, v3_path)

        v4_policy = continuous_policy()
        v4_path = self.root / "continuous-v4.zip"
        v4_plan = package.prepare_package_preview(
            v4_policy, source_category="manual_keyboard", consent_scope="unknown",
        )
        package.save_package_preview(v4_plan, v4_path)

        v5_policy = continuous_policy()
        last = v5_policy.recorded_samples()[-1]
        v5_policy.record(last[0] + 0.05, 12, 40, 0.25)
        self.assertTrue(v5_policy.train())
        v5_path = self.root / "continuous-v5-ai.zip"
        sources = ("manual_keyboard",) * 24 + ("reviewed_ai_annotation",)
        v5_plan = package.prepare_package_preview(
            v5_policy, source_category="mixed", consent_scope="this_local_export_only",
            sample_sources=sources, temporal_indices=(),
        )
        package.save_package_preview(v5_plan, v5_path)

        expected_counts = {
            "continuous-v3.zip": {-1: 8, 0: 8, 1: 8},
            "continuous-v4.zip": {-1: 8, 0: 8, 1: 8},
            "continuous-v5-ai.zip": {-1: 8, 0: 8, 1: 9},
        }
        for path in (v3_path, v4_path, v5_path):
            with self.subTest(package=path.name):
                report = check_file_integrity(self.root, path)
                self.assertTrue(report["valid"], report["issues"])
                model = report["model"]
                self.assertEqual(model["algorithm"], "signal-catch-knn-v2-continuous")
                self.assertEqual(model["time_basis"], "elapsed_seconds_relative_to_first_row")
                self.assertEqual(model["action_counts"], expected_counts[path.name])
                self.assertEqual(model["continuous_action_min"], -0.75)
                self.assertEqual(model["continuous_action_max"], 0.4)
        v5_report = check_file_integrity(self.root, v5_path)["model"]
        self.assertEqual(v5_report["package_version"], 5)
        self.assertEqual(v5_report["temporal_status"], "not_included")
        self.assertEqual(v5_report["sample_source_counts"]["reviewed_ai_annotation"], 1)
        self.assertEqual(v5_report["source_category"], "mixed")

        summary = summarize_workspace(self.root)
        self.assertEqual(summary["valid_models"], 3)
        self.assertEqual(summary["model_samples"], 73)
        self.assertEqual(summary["model_action_counts"], {-1: 24, 0: 24, 1: 25})
        self.assertEqual(summary["model_continuous_action_min"], -0.75)
        self.assertEqual(summary["model_continuous_action_max"], 0.4)

        loaded = package.load_package(v5_path)
        panel = object.__new__(LearningWorkspacePanel)
        panel.get_model = lambda: loaded
        panel.get_model_source = lambda: str(v5_path)
        panel.get_temporal_model = lambda: loaded.temporal_model
        panel.get_active_strategy = lambda: "PlayStyle"
        description = panel._active_model_description()
        self.assertIn("signal-catch-knn-v2-continuous", description)
        self.assertIn("continuous action range -0.750 to +0.400", description)
        self.assertIn("relative elapsed seconds", description)
        self.assertNotIn("no timestamp is recorded", description)

    def _inspect_workspace_zip(self, path):
        from shadowplayer_worker.app import learning_read_ui

        window = object()
        shell = SimpleNamespace(
            winfo_exists=lambda: True, winfo_viewable=lambda: True,
            winfo_toplevel=lambda: window,
        )
        panel = object.__new__(LearningWorkspacePanel)
        panel.shell = shell
        panel.roots = [self.root]
        panel.active_root = self.root
        panel.selection_mode_var = SimpleNamespace(get=lambda: False)
        panel.tree = SimpleNamespace(selection=lambda: ("archive",))
        panel.path_by_iid = {"archive": (self.root, path, False)}
        panel.documents = {}
        panel.details_var = Mock()
        panel._set_status = Mock()
        panel.on_load_package = Mock(side_effect=AssertionError("Inspect must not load a model"))

        def read_without_tk(parent, owner, _slot, reader, args, current):
            self.assertIs(parent, shell)
            self.assertIs(owner, window)
            self.assertIs(reader, check_file_integrity)
            self.assertEqual(args, (self.root, path))
            self.assertIs(current(), True)
            result = reader(*args)
            self.assertIs(current(), True)
            return result

        with (
            patch.object(display_language, "_CURRENT_LANGUAGE", "en-US"),
            patch.object(learning_read_ui, "_wait_for_read", autospec=True, side_effect=read_without_tk) as wait,
        ):
            panel.inspect_selected()
        wait.assert_called_once()
        self.assertIs(wait.call_args.args[-1](), False)
        panel.on_load_package.assert_not_called()
        return panel

    def test_v7_multi_visual_integrity_counts_and_inspection_keep_projects_separate(self):
        preview = self._v7_preview()
        self.assertEqual(preview.manifest["package_schema"], "shadowplayer-learning-bundle/7")
        self.assertEqual(preview.manifest["counts"]["play_style"], 20)
        self.assertEqual(preview.manifest["counts"]["visual"], 4)
        self.assertEqual(preview.manifest["counts"]["visual_projects"], 2)
        self.assertEqual(
            preview.manifest["visual_project_counts"],
            [{"examples": 2, "labels": 2}, {"examples": 2, "labels": 1}],
        )
        self.assertEqual(len(preview.entries), 2)
        path = self.root / "multi-visual-v7.zip"
        path.write_bytes(preview.data)

        loader = workspace_api._load_learning_package
        with patch.object(workspace_api, "_load_learning_package", wraps=loader) as load_once:
            report = check_file_integrity(self.root, path)
        load_once.assert_called_once()
        self.assertEqual(load_once.call_args.args[1], preview.data)
        self.assertEqual(path.read_bytes(), preview.data)
        self.assertTrue(report["valid"], report["issues"])
        self.assertEqual(report["record_count"], 20)
        model = report["model"]
        self.assertEqual(model["package_version"], 7)
        self.assertEqual(model["sample_count"], 20)
        self.assertEqual(model["visual_example_count"], 4)
        self.assertEqual(model["visual_project_count"], 2)
        self.assertEqual(model["visual_label_count"], 3)
        self.assertEqual(
            model["visual_project_counts"], preview.manifest["visual_project_counts"],
        )
        self.assertEqual(
            model["visual_action_counts"],
            {"unlabeled": 0, "left": 1, "neutral": 1, "right": 2},
        )
        self.assertEqual(model["temporal_sample_count"], 0)
        summary = summarize_workspace(self.root)
        self.assertEqual(summary["model_samples"], 20)
        self.assertEqual(summary["visual_examples"], 4)
        self.assertEqual(summary["visual_datasets"], 0)
        self.assertEqual(summary["visual_projects"], 2)
        self.assertEqual(summary["visual_labels"], 3)

        panel = self._inspect_workspace_zip(path)
        details = panel.details_var.set.call_args.args[0]
        self.assertIn("Visual project 1: 2 example(s), 2 confirmed label(s).", details)
        self.assertIn("Visual project 2: 2 example(s), 1 confirmed label(s).", details)
        self.assertIn("without replacing the active in-memory model", details)
        panel._set_status.assert_called_once_with("Inspected Learning ZIP without changing it.")
        self.assertEqual(path.read_bytes(), preview.data)

    def test_v6_visual_bundle_is_one_packaged_dataset_not_one_region_project(self):
        examples = (
            VisualExample(1, self._visual_feature(), 1, "target", 0, 1, None,
                          (0.1, 0.1, 0.2, 0.2), "no_action"),
            VisualExample(2, self._visual_feature(), 1, "target", 50, 1, None,
                          (0.1, 0.1, 0.2, 0.2), "no_action"),
        )
        preview = package.prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=examples,
        )
        path = self.root / "visual-v6.zip"
        path.write_bytes(preview.data)
        report = check_file_integrity(self.root, path)
        self.assertTrue(report["valid"], report["issues"])
        model = report["model"]
        self.assertEqual(model["package_version"], 6)
        self.assertEqual(model["visual_project_count"], 1)
        self.assertEqual(model["visual_project_counts"], [{"examples": 2, "labels": 1}])

        multi_anchor_rows = (
            VisualExample(1, self._visual_feature(), 1, "target", 0, 1, None,
                          (0.1, 0.1, 0.2, 0.2), "no_action"),
            VisualExample(2, self._visual_feature(), 1, "target", 50, 1, None,
                          (0.7, 0.7, 0.9, 0.9), "no_action"),
        )
        legacy_v6 = SimpleNamespace(
            play_style=None, visual_examples=multi_anchor_rows, temporal_policy=None,
            sample_sources=(), temporal_indices=(),
            provenance=SimpleNamespace(
                source_category="unknown", consent_scope="this_local_export_only",
                algorithms=(), package_version=6,
            ),
        )
        legacy_path = self.root / "legacy-multi-anchor-v6.zip"
        legacy_path.write_bytes(b"synthetic legacy v6 bytes")
        with patch.object(workspace_api, "_load_learning_package", return_value=legacy_v6):
            legacy_report = check_file_integrity(self.root, legacy_path)
        self.assertTrue(legacy_report["valid"], legacy_report["issues"])
        self.assertEqual(legacy_report["model"]["visual_project_count"], 1)
        self.assertEqual(
            legacy_report["model"]["visual_project_counts"],
            [{"examples": 2, "labels": 1}],
        )

        with patch.object(workspace_api, "_load_learning_package", return_value=legacy_v6) as load_legacy:
            panel = self._inspect_workspace_zip(legacy_path)
        load_legacy.assert_called_once_with(legacy_path, b"synthetic legacy v6 bytes")
        self.assertEqual(legacy_path.read_bytes(), b"synthetic legacy v6 bytes")
        details = panel.details_var.set.call_args.args[0]
        self.assertIn("Packaged visual dataset 1: 2 example(s), 1 confirmed label(s).", details)
        self.assertIn("Import may separate a v6 dataset into region projects by normalized region.", details)
        self.assertNotIn("1 region project(s)", details)

        loader = workspace_api._load_learning_package
        def load_with_legacy_fixture(candidate, data=None):
            if Path(candidate).name == legacy_path.name:
                return legacy_v6
            return loader(candidate, data)

        with patch.object(workspace_api, "_load_learning_package", side_effect=load_with_legacy_fixture):
            summary = summarize_workspace(self.root)
        self.assertEqual(summary["visual_datasets"], 2)
        self.assertEqual(summary["visual_projects"], 0)
        self.assertEqual(summary["visual_labels"], 2)

    # OpenAI-Codex_SourceCode04
    def test_v8_inspection_distinguishes_all_base_shapes_and_counts_only_saved_review_claims(self):
        policy = self._trained_workspace_policy()
        projects = self._visual_projects()
        sources = ("manual_keyboard",) * 17 + ("reviewed_ai_annotation",) * 3
        examples = list(examples_from_rows(policy.trained_samples(), sources))
        examples[0] = replace(examples[0], round_completed=True)
        examples[1] = replace(examples[1], round_completed=False)
        examples[-3] = replace(examples[-3], ai_mode="local")
        examples[-2] = replace(examples[-2], ai_mode="cloud")
        options = dict(source_category="mixed", consent_scope="this_local_export_only", sample_sources=sources)
        bases = (
            package.prepare_package_preview(policy, **options),
            package.prepare_learning_bundle_preview(policy, **options, visual_examples=projects[0]),
            package.prepare_multi_visual_bundle_preview(policy, **options, visual_projects=projects),
        )
        paths = []
        for base_version, base in enumerate(bases, start=5):
            with self.subTest(base_version=base_version):
                plan = package.prepare_review_provenance_preview(base, examples)
                path = self.root / f"review-v8-from-v{base_version}.zip"
                package.save_package_preview(plan, path)
                paths.append(path)
                digest = hashlib.sha256(plan.data).hexdigest()

                report = check_file_integrity(self.root, path)
                self.assertTrue(report["valid"], report["issues"])
                self.assertEqual((report["record_count"], report["sha256"]), (20, digest))
                model = report["model"]
                self.assertEqual((model["package_version"], model["review_base_version"]), (8, base_version))
                self.assertEqual(model["sample_count"], 20)
                self.assertEqual(model["action_counts"], {-1: 10, 0: 0, 1: 10})
                self.assertEqual(model["sample_source_counts"], {"manual_keyboard": 17, "reviewed_ai_annotation": 3})
                self.assertEqual((model["source_category"], model["consent_scope"]),
                                 ("mixed", "this_local_export_only"))
                self.assertEqual(model["temporal_status"], "not_included")
                self.assertEqual(model["review_summary"], {
                    "completed": 1, "interrupted": 1, "round_unknown": 18,
                    "ai_local": 1, "ai_cloud": 1, "ai_unknown": 1,
                })
                expected_projects = (
                    [], [{"examples": 2, "labels": 2}],
                    [{"examples": 2, "labels": 2}, {"examples": 2, "labels": 1}],
                )[base_version - 5]
                self.assertEqual(model["visual_project_counts"], expected_projects)
                self.assertEqual(model["visual_model_status"],
                                 "data_only_not_activated" if expected_projects else "not_included")

                panel = self._inspect_workspace_zip(path)
                details = panel.details_var.set.call_args.args[0]
                self.assertIn(digest, details)
                self.assertIn("v8 package · 20 Signal Catch sample(s)", details)
                self.assertIn(f"Review validated v8 from v{base_version}", details)
                self.assertIn("1 local, 1 cloud and 1 not recorded", details)
                self.assertIn("unverified claims", details)
                self.assertIn("3 explicitly reviewed AI label(s)", details)
                if base_version == 5:
                    self.assertNotIn("Visual teaching data only", details)
                elif base_version == 6:
                    self.assertIn("Packaged visual dataset 1: 2 example(s), 2 confirmed label(s).", details)
                else:
                    self.assertIn("Visual project 2: 2 example(s), 1 confirmed label(s).", details)
                panel._refresh_localized_details("zh-HK")
                self.assertIn(f"基於 v{base_version}", panel.details_var.set.call_args.args[0])
                panel.on_load_package.assert_not_called()
                self.assertEqual(path.read_bytes(), plan.data)

        totals = summarize_workspace(self.root)
        self.assertEqual((totals["valid_models"], totals["model_samples"]), (3, 60))
        self.assertEqual((totals["visual_examples"], totals["visual_labels"]), (6, 5))
        self.assertEqual((totals["visual_datasets"], totals["visual_projects"]), (1, 2))

        with package.ZipFile(paths[-1]) as archive:
            valid_manifest = json.loads(archive.read("manifest.json"))
            payload = archive.read("samples.json")
        for name, field, value, problem in (
            ("corrupt-review", "review_sha256", "0" * 64, "digest does not match"),
            ("unknown-version", "version", 9, "Unsupported learning project version"),
        ):
            with self.subTest(name=name):
                manifest = dict(valid_manifest)
                manifest[field] = value
                original = package._archive_bytes(package._encode(manifest), payload)
                path = self.root / f"{name}.zip"
                path.write_bytes(original)
                report = check_file_integrity(self.root, path)
                self.assertFalse(report["valid"])
                self.assertIsNone(report["model"])
                self.assertTrue(any(problem in issue for issue in report["issues"]))
                self.assertEqual(path.read_bytes(), original)

    def test_rejected_v7_project_keeps_zip_bytes_and_invalidates_the_whole_report(self):
        preview = self._v7_preview()
        with package.ZipFile(io.BytesIO(preview.data)) as archive:
            manifest = archive.read("manifest.json")
            payload = json.loads(archive.read("samples.json").decode("ascii"))
        payload["visual_projects"][1]["examples"].clear()
        damaged_payload = package._encode(payload)
        damaged = package._archive_bytes(
            manifest, damaged_payload, limit=package.LEARNING_BUNDLE_LIMIT,
        )
        path = self.root / "corrupt-second-visual-project.zip"
        path.write_bytes(damaged)
        original = path.read_bytes()
        report = check_file_integrity(self.root, path)
        self.assertFalse(report["valid"])
        self.assertIsNone(report["model"])
        self.assertTrue(any("Visual projects cannot be empty" in issue for issue in report["issues"]))
        self.assertEqual(path.read_bytes(), original)

    def test_details_report_is_bounded_readonly_scrollable_and_project_scoped(self):
        source = (Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "learning_workspace_ui.py").read_text(encoding="utf-8")
        self.assertIn("height=7, wrap=\"word\", state=\"disabled\", takefocus=True", source)
        self.assertIn("details_scroll = ttk.Scrollbar", source)
        self.assertIn('bind("<KeyPress>", self._details_keypress)', source)
        self.assertIn('bind("<MouseWheel>", self._details_mousewheel)', source)
        self.assertIn('"Packaged visual dataset"', source)
        self.assertIn('"Visual project"', source)
        self.assertIn("Import may separate a v6 dataset into region projects by normalized region.", source)

        class View:
            def __init__(self):
                self.scrolls = []
                self.positions = []
                self.focus_moves = []

            def tk_focusNext(self):
                return FocusTarget(self, "next")

            def tk_focusPrev(self):
                return FocusTarget(self, "previous")

            def yview_scroll(self, units, _kind):
                self.scrolls.append(units)

            def yview_moveto(self, fraction):
                self.positions.append(fraction)

        class FocusTarget:
            def __init__(self, owner, direction):
                self.owner = owner
                self.direction = direction

            def focus_set(self):
                self.owner.focus_moves.append(self.direction)

        panel = object.__new__(LearningWorkspacePanel)
        panel.details_text = View()
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="Down", state=0)), "break")
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="Prior", state=0)), "break")
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="Home", state=0)), "break")
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="End", state=0)), "break")
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="Tab", state=0)), "break")
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="Tab", state=1)), "break")
        self.assertEqual(panel.details_text.scrolls, [1, -6])
        self.assertEqual(panel.details_text.positions, [0, 1])
        self.assertEqual(panel.details_text.focus_moves, ["next", "previous"])

    def test_monitor_log_auxiliary_entries_obey_the_same_200_line_cap(self):
        lines = [f"existing {index}" for index in range(200)]
        append_bounded_log(lines, "AI review rejected at capacity")
        self.assertEqual(len(lines), 200)
        self.assertEqual(lines[0], "existing 1")
        self.assertEqual(lines[-1], "AI review rejected at capacity")

    def test_drop_rejects_unc_and_mapped_drives_before_path_queries_and_reports_error(self):
        class PathSpy:
            def __new__(cls, *_args, **_kwargs):
                raise AssertionError("Path must not be constructed for a rejected remote path")

        remote_checks = []
        with patch.object(drop_api, "Path", PathSpy):
            for remote in (r"\\server\share\synthetic.json", r"\\?\C:\synthetic.json", r"\Device\HarddiskVolume1\synthetic.json"):
                with self.subTest(remote=remote), self.assertRaisesRegex(ValueError, "UNC and device"):
                    drop_api.ensure_local_drop_path(
                        remote, platform="win32",
                        remote_drive_check=lambda raw, platform: remote_checks.append((raw, platform)) or False,
                    )
            self.assertEqual(remote_checks, [])
            with self.assertRaisesRegex(ValueError, "Mapped network drives"):
                drop_api.ensure_local_drop_path(
                    r"Z:\synthetic.json", platform="win32",
                    remote_drive_check=lambda raw, platform: remote_checks.append((raw, platform)) or True,
                )
        self.assertEqual(remote_checks, [(r"Z:\synthetic.json", "win32")])

        with patch.object(workspace_api, "Path", PathSpy):
            with self.assertRaises(WorkspaceError):
                workspace_api._external_source(r"\\server\share\synthetic.json")
            with patch.object(drop_api, "_is_remote_drive", return_value=True):
                with self.assertRaisesRegex(WorkspaceError, "Mapped network drives"):
                    workspace_api._external_source(r"Z:\synthetic.json")

        good = self.base / "local.json"
        good.write_text("{}", encoding="utf-8")
        self.assertEqual(
            drop_api.normalize_drop_paths((good,), platform="win32", remote_drive_check=lambda *_: False),
            (good,),
        )

        errors = []
        dispatched = []
        target = object.__new__(drop_api.NativeFileDropTarget)
        target.platform = "win32"
        target.on_paths = dispatched.append
        target.on_error = errors.append
        target.dispatch((r"\\server\share\synthetic.json",))
        self.assertEqual(dispatched, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("Drop rejected", errors[0])

    def test_visible_learning_data_controls_are_wired_without_tk_startup(self):
        source = (Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "learning_workspace_ui.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        panel = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LearningWorkspacePanel")
        methods = {node.name: node for node in panel.body if isinstance(node, ast.FunctionDef)}
        for label in (
            "Select items", "Toggle selected row", "Compare draft", "Undo edit", "Redo edit",
            "Analyze data", "Inspect / verify", "Import file…", "Import folder…",
            "Move selected…", "Export selected…", "Delete selected to recovery…", "Recycle bin…",
        ):
            self.assertIn(label, source)
        self.assertIn("Restore selected", source)
        self.assertIn("list_recoverable_deletions", source)
        self.assertIn("restore_recoverable_item", source)
        self.assertIn("checked_paths", source)
        self.assertTrue(methods)


# OpenAI-Codex_StudioReserve56: The studio namespace is private to its repository.
class StudioReservedNamespaceTests(unittest.TestCase):
    def test_reserved_namespace_is_not_an_editable_or_transferable_workspace(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace
        from shadowplayer_worker.workspace import learning_workspace_store as store

        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary).resolve()
            root, outside = parent / "game", parent / "outside"
            root.mkdir()
            outside.mkdir()
            protected = root / ".shadowplayer-studio"
            protected.mkdir()
            child = protected / "child"
            child.mkdir()
            data = child / "data.json"
            original = b'{"n":1}'
            data.write_bytes(original)
            outer = root / "outer"
            outer.mkdir()
            nested = outer / ".shadowplayer-studio"
            nested.mkdir()
            (nested / "data.json").write_bytes(original)
            for operation in (
                lambda: workspace.normalize_root(child),
                lambda: store.register_game_root(child),
                lambda: workspace.open_document(root, data),
                lambda: workspace.create_file(root, child, "new.json", "{}"),
                lambda: workspace.create_folder(root, child, "new"),
                lambda: workspace.rename_entry(root, data, "renamed.json"),
                lambda: workspace.move_entry(root, data, root),
                lambda: workspace.trash_entries(root, (data,)),
                lambda: workspace.plan_export_entries(root, (data,), outside),
                lambda: workspace.plan_import_entries(root, (data,), root),
                lambda: workspace.rename_entry(root, outer, "renamed"),
                lambda: workspace.plan_export_entries(root, (outer,), outside),
            ):
                with self.subTest(operation=operation), self.assertRaises((ValueError, OSError)):
                    operation()
            listing = workspace.scan_workspace(root)
            self.assertTrue(all(".shadowplayer-studio" not in entry.relative.casefold()
                                for entry in listing.entries))
            self.assertEqual(data.read_bytes(), original)
            self.assertEqual((nested / "data.json").read_bytes(), original)
            self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_DesktopFix01_SC04
