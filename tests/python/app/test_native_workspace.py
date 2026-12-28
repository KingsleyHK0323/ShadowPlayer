"""Synthetic workspace session tests. OpenAI-Codex_WorkspaceData."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shadowplayer_worker.app.native_workspace import NativeWorkspace
from shadowplayer_worker.workspace import learning_workspace_store as store


class NativeWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.parent = Path(self.temporary.name).resolve(strict=True)
        self.first = self.parent / "game-a"
        self.second = self.parent / "game-b"
        self.first.mkdir()
        self.second.mkdir()
        self.session = NativeWorkspace()
        self.addCleanup(self.session.close)

    def action(self, name, value="", confirmed=False):
        return self.session.handle("workspace_" + name, {"value": value, "confirmed": confirmed})

    def open_file(self, root, name):
        self.action("root_open", str(root))
        listing = self.action("files")
        return self.action("file_open", str(listing["files"].index(name)))

    def test_roots_are_independent_and_dirty_navigation_is_rejected(self):
        (self.first / "data.json").write_text('{"count": 1}\n', encoding="utf-8")
        (self.second / "data.json").write_text('{"count": 2}\n', encoding="utf-8")
        initial = self.open_file(self.first, "data.json")
        self.assertEqual(initial["root_index"], 0)
        draft = self.action("edit", '{"count": 3}\n')
        self.assertTrue(draft["dirty"])
        self.assertTrue(draft["can_save"])
        self.assertIn("edit_draft", draft["steps"][0])
        with self.assertRaises(ValueError):
            self.action("root_open", str(self.second))
        self.assertEqual((self.first / "data.json").read_text(encoding="utf-8"), '{"count": 1}\n')
        cancelled = self.action("discard")
        self.assertTrue(cancelled["dirty"])
        self.assertEqual(cancelled["warning"], "confirmation_required")
        discarded = self.action("discard", confirmed=True)
        self.assertFalse(discarded["dirty"])
        self.assertEqual(discarded["steps"], draft["steps"])
        second = self.action("root_open", str(self.second))
        self.assertEqual(second["root_index"], 1)
        self.assertEqual(second["steps"], [])
        first = self.action("root_switch", "0")
        self.assertEqual(first["steps"], draft["steps"])

    def test_save_keeps_backup_and_rejects_external_change(self):
        file = self.first / "data.json"
        file.write_text('{"count": 1}\n', encoding="utf-8")
        self.open_file(self.first, file.name)
        self.action("edit", '{"count": 2}\n')
        denied = self.action("save", '{"count": 2}\n')
        self.assertTrue(denied["dirty"])
        saved = self.action("save", '{"count": 2}\n', confirmed=True)
        self.assertFalse(saved["dirty"])
        self.assertEqual(file.read_text(encoding="utf-8"), '{"count": 2}\n')
        self.assertTrue(any("save_text" in step for step in saved["steps"]))
        self.assertEqual(len(list((self.first / ".shadowplayer-backups").glob("*.bak"))), 1)
        unchanged = self.action("save", '{"count": 2}\n', confirmed=True)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["steps"], saved["steps"])
        self.action("edit", '{"count": 4}\n')
        file.write_text('{"count": 5}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.action("save", '{"count": 4}\n', confirmed=True)
        self.assertEqual(file.read_text(encoding="utf-8"), '{"count": 5}\n')
        self.assertTrue(self.action("files")["dirty"])

    def test_create_trash_restore_and_path_boundaries(self):
        self.action("root_open", str(self.first))
        denied = self.action("new_json", "new.json")
        self.assertEqual(denied["warning"], "confirmation_required")
        self.assertFalse((self.first / "new.json").exists())
        created = self.action("new_json", "new.json", confirmed=True)
        self.assertEqual(created["file_name"], "new.json")
        with self.assertRaises(ValueError):
            self.action("new_json", "../outside.json", confirmed=True)
        self.assertFalse((self.parent / "outside.json").exists())
        (self.first / ".ssh").mkdir()
        with self.assertRaises(ValueError):
            self.action("new_json", ".ssh/hidden.json", confirmed=True)
        self.assertFalse((self.first / ".ssh" / "hidden.json").exists())
        with self.assertRaises((ValueError, OSError)):
            self.action("root_open", str(self.first / ".." / "game-b"))
        trashed = self.action("trash", confirmed=True)
        self.assertFalse((self.first / "new.json").exists())
        self.assertEqual(trashed["restore_target"], "new.json")
        self.assertTrue(any("move_to_recovery" in step for step in trashed["steps"]))
        restored = self.action("restore", confirmed=True)
        self.assertTrue((self.first / "new.json").exists())
        self.assertTrue(any("restore_recovery_item" in step for step in restored["steps"]))

    def test_root_creation_and_overlap_are_explicit(self):
        self.action("root_open", str(self.first))
        with self.assertRaises(ValueError):
            self.action("root_open", str(self.parent))
        target = (self.parent / "new-game").resolve()
        self.action("root_create", str(target))
        self.assertFalse(target.exists())
        result = self.action("root_create", str(target), confirmed=True)
        self.assertTrue(target.is_dir())
        self.assertEqual(result["root_index"], 1)
        self.assertEqual(result["workspace_path"], str(target.resolve(strict=True)))
        self.assertEqual(result["roots"][1], str(target.resolve(strict=True)))

    def test_sqlite_record_form_and_no_change(self):
        database = self.first / "data.sqlite3"
        store.create_database(self.first, database)
        initial = self.open_file(self.first, database.name)
        self.assertEqual(initial["records"], [])
        fields = {"label": "sample", "kind": "event", "payload": {"count": 1}}
        raw = json.dumps(fields)
        denied = self.action("record_create", raw)
        self.assertEqual(denied["warning"], "confirmation_required")
        created = self.action("record_create", raw, confirmed=True)
        self.assertEqual(len(created["records"]), 1)
        self.assertEqual(created["record_index"], 0)
        selected = self.action("record", "0")
        self.assertEqual(json.loads(selected["document"]), fields)
        same = self.action("record_save", raw, confirmed=True)
        self.assertFalse(same["changed"])
        self.assertEqual(same["steps"], created["steps"])
        fields["payload"]["count"] = 2
        updated = self.action("record_save", json.dumps(fields), confirmed=True)
        self.assertTrue(updated["changed"])
        self.assertEqual(json.loads(updated["document"]), fields)
        deleted = self.action("record_delete", confirmed=True)
        self.assertEqual(deleted["records"], [])
        self.assertTrue(any("database_row_delete" in step for step in deleted["steps"]))
        self.assertEqual(store.open_database(self.first, database).rows, ())

    def test_invalid_json_and_closed_session_do_not_write(self):
        file = self.first / "data.jsonl"
        file.write_bytes(b'{"count": 1}\n')
        self.open_file(self.first, file.name)
        draft = self.action("edit", '{"count":\n')
        self.assertEqual(draft["document"].encode("utf-8"), b'{"count":\n')
        rejected = self.action("save", '{"count":', confirmed=True)
        self.assertFalse(rejected["changed"])
        self.assertEqual(rejected["warning"], "invalid_document")
        after_failure = self.action("files")
        self.assertEqual(after_failure["steps"], draft["steps"])
        self.assertEqual(after_failure["document"].encode("utf-8"), b'{"count":\n')
        self.assertEqual(file.read_bytes(), b'{"count": 1}\n')
        discarded = self.action("discard", confirmed=True)
        self.assertFalse(discarded["dirty"])
        self.assertEqual(discarded["document"].encode("utf-8"), b'{"count": 1}\n')
        self.assertEqual(discarded["steps"], draft["steps"])
        self.session.close()
        with self.assertRaises(ValueError):
            self.action("files")
        self.assertTrue(draft["dirty"])

    def test_invalid_save_does_not_replace_draft_and_discard_reopens(self):
        file = self.first / "data.json"
        original = '{"count": 1}\n'
        file.write_bytes(original.encode("utf-8"))
        opened = self.open_file(self.first, file.name)
        rejected = self.action("save", '{"count":', confirmed=True)
        self.assertEqual(rejected["warning"], "invalid_document")
        self.assertFalse(rejected["changed"])
        self.assertEqual(rejected["document"], original)
        self.assertEqual(rejected["steps"], opened["steps"])
        self.assertFalse(rejected["dirty"])
        self.assertEqual(file.read_bytes(), original.encode("utf-8"))
        self.action("discard", confirmed=True)
        self.assertEqual(self.open_file(self.first, file.name)["document"], original)
        corrected = self.action("save", '{"count": 2}\n', confirmed=True)
        self.assertTrue(corrected["changed"])
        self.assertTrue(any("save_text" in step for step in corrected["steps"]))

    def test_save_preserves_original_newline_style_without_adding_a_final_newline(self):
        cases = (
            (b'{"n":1}', '{"n":2}', b'{"n":2}'),
            (b'{"n":1}\r\n', '{"n":2}\n', b'{"n":2}\r\n'),
            (b'{"n":1}\n', '{"n":2}\r\n', b'{"n":2}\n'),
            (b'\xef\xbb\xbf{"n":1}\r', '{"n":2}\n', b'\xef\xbb\xbf{"n":2}\r'),
            (b'{"n":1}\r\n', '{"n":2}', b'{"n":2}'),
        )
        for index, (original, edited, expected) in enumerate(cases):
            with self.subTest(index=index):
                root = self.parent / f"newline-{index}"
                root.mkdir()
                file = root / "data.json"
                file.write_bytes(original)
                self.open_file(root, file.name)
                saved = self.action("save", edited, confirmed=True)
                self.assertTrue(saved["changed"])
                self.assertEqual(file.read_bytes(), expected)
                self.assertEqual(saved["document"], expected.decode("utf-8-sig"))
                backups = tuple((root / ".shadowplayer-backups").glob("*.bak"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_bytes(), original)

    def test_four_mib_utf8_json_and_jsonl_round_trip(self):
        limit = 4 * 1024 * 1024
        values = (
            ("large.json", json.dumps({"text": '"' * ((limit - 32) // 2)}, ensure_ascii=False)),
            ("large.jsonl", json.dumps({"text": "漢" * ((limit - 32) // 3)}, ensure_ascii=False) + "\n"),
        )
        for name, value in values:
            with self.subTest(name=name):
                value += " " * (limit - len(value.encode("utf-8")))
                self.assertEqual(len(value.encode("utf-8")), limit)
                file = self.first / name
                file.write_bytes(b"{}")
                self.open_file(self.first, name)
                edited = self.action("edit", value)
                self.assertEqual(edited["document"], value)
                saved = self.action("save", value, confirmed=True)
                self.assertTrue(saved["changed"])
                self.assertEqual(file.read_bytes(), value.encode("utf-8"))
                with self.assertRaises(ValueError):
                    self.action("edit", value + " ")
                self.assertEqual(self.action("files")["document"], value)

    def test_pagination_and_invalid_requests(self):
        database = self.first / "data.sqlite3"
        initial = store.create_database(self.first, database)
        for index in range(3):
            initial = store.insert_record(initial, label=f"row {index}", kind="event", payload=index)
        with patch("shadowplayer_worker.app.native_workspace._PAGE_SIZE", 2):
            first = self.open_file(self.first, database.name)
            self.assertTrue(first["more_records"])
            second = self.action("db_page", "1")
            self.assertEqual(second["record_page"], 1)
            self.assertEqual(len(second["records"]), 1)
            self.assertFalse(second["more_records"])
            self.assertEqual(self.action("record", "0")["record_index"], 0)
            self.assertEqual(self.action("db_page", "-1")["record_page"], 0)
            for name, value in (("record", "-1"), ("db_page", "2"), ("file_open", "01")):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.action(name, value)
        with self.assertRaises(ValueError):
            self.session.handle("workspace_files", {"value": "", "confirmed": 1})


# OpenAI-Codex_WorkspaceData
# OpenAI-Codex_WorkspaceFix
