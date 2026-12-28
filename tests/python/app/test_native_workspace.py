"""Synthetic workspace session tests. OpenAI-Codex_WorkspaceData, OpenAI-Codex_RootSession."""

import hashlib
import json
import stat
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shadowplayer_worker.app.native_workspace import NativeWorkspace, _root_token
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

    # OpenAI-Codex_StepMetrics: Project only the selected game's safe Step values.
    def test_step_changes_include_same_length_jsonl_without_private_values(self):
        file = self.first / "private-file.jsonl"
        initial = '{"count":1,"password":"secret-before","name":"private-before"}\n'
        edited = '{"count":2,"password":"secret-afterx","name":"private-afterx"}\n'
        self.assertEqual(len(initial.encode("utf-8")), len(edited.encode("utf-8")))
        file.write_bytes(initial.encode("utf-8"))
        self.open_file(self.first, file.name)
        result = self.action("edit", edited)
        changes = result["step_changes"]
        self.assertEqual(len(changes), len(result["steps"]))
        change = changes[-1]
        self.assertEqual(change["number"], int(result["steps"][-1].split(":", 1)[0]))
        self.assertEqual(change["kind"], "jsonl_text")
        self.assertEqual(change["before"], [True, 1, len(initial.encode("utf-8")), 1])
        self.assertEqual(change["after"], [True, 1, len(edited.encode("utf-8")), 1])
        self.assertEqual(change["fields"], [["$[0].count", 1, 2]])
        self.assertTrue(change["limited"])
        encoded = json.dumps(changes)
        for private in ("password", "secret-before", "secret-afterx", "private-before", "private-afterx", file.name):
            self.assertNotIn(private, encoded)
        self.assertEqual(file.read_bytes(), initial.encode("utf-8"))
        unchanged = self.action("edit", edited)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["step_changes"], changes)
        discarded = self.action("discard", confirmed=True)
        self.assertEqual(discarded["step_changes"], changes)

    def test_step_changes_limit_fields_and_remain_separate_by_game(self):
        first = self.first / "data.json"
        second = self.second / "data.json"
        first.write_bytes(b'{"count":1,"score":1,"x":1,"y":1}')
        second.write_bytes(b'{"count":4}')
        self.open_file(self.first, first.name)
        edited = self.action("edit", '{"count":2,"score":2,"x":2,"y":2}')
        change = edited["step_changes"][-1]
        self.assertEqual(change["fields"], [["$.count", 1, 2], ["$.score", 1, 2], ["$.x", 1, 2]])
        self.assertTrue(change["limited"])
        self.action("discard", confirmed=True)
        opened = self.open_file(self.second, second.name)
        self.assertEqual(opened["step_changes"], [])
        other = self.action("edit", '{"count":5}')
        self.assertEqual(other["step_changes"][-1]["fields"], [["$.count", 4, 5]])
        self.assertFalse(other["step_changes"][-1]["limited"])
        self.action("discard", confirmed=True)
        restored = self.action("root_switch", "0")
        self.assertEqual(restored["step_changes"], edited["step_changes"])
        self.assertEqual(restored["steps"], edited["steps"])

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
        self.assertEqual(updated["step_changes"][-1]["kind"], "sqlite_row")
        self.assertEqual(updated["step_changes"][-1]["fields"], [["$.payload.count", 1, 2]])
        self.assertEqual(same["step_changes"], created["step_changes"])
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


    def test_root_token_binds_each_selected_directory_and_rejects_replacement(self):
        empty = self.action("root_create", str(self.parent / "not-created"))
        self.assertEqual(empty["root_token"], "")
        first = self.action("root_open", str(self.first))
        second = self.action("root_open", str(self.second))
        info = self.first.lstat()
        expected = hashlib.sha256(
            f"shadowplayer-native-root/1|{info.st_dev}|{info.st_ino}".encode("ascii")
        ).hexdigest()
        self.assertEqual(first["root_token"], expected)
        self.assertNotEqual(first["root_token"], second["root_token"])
        moved = self.parent / "original"
        self.first.rename(moved)
        try:
            self.first.mkdir()
            for op, value, confirmed in (
                ("root_open", str(self.first), False), ("root_switch", "0", False),
            ):
                with self.subTest(op=op), self.assertRaises(ValueError):
                    self.action(op, value, confirmed)
            self.assertEqual(self.action("root_switch", "1")["root_token"], second["root_token"])
        finally:
            if self.first.exists():
                self.first.rename(self.parent / "replacement")
            moved.rename(self.first)
        self.assertEqual(self.action("root_switch", "0")["root_token"], expected)

    def test_root_identity_requires_a_real_directory_and_nonzero_inode(self):
        for mode, device, inode, attributes in (
            (stat.S_IFDIR, 1, 0, 0), (stat.S_IFDIR, None, 1, 0),
            (stat.S_IFLNK, 1, 1, 0), (stat.S_IFDIR, 1, 1, 0x400),
        ):
            info = SimpleNamespace(st_mode=mode, st_dev=device, st_ino=inode,
                                   st_file_attributes=attributes)
            with self.subTest(info=info), patch.object(store, "register_game_root", return_value=self.first), \
                    patch.object(Path, "lstat", return_value=info), self.assertRaises(ValueError):
                _root_token(self.first)

    def test_replaced_root_rejects_mutation_and_preserves_draft(self):
        file = self.first / "data.json"
        file.write_bytes(b'{"n":1}')
        self.open_file(self.first, file.name)
        draft = self.action("edit", '{"n":2}')
        moved = self.parent / "original"
        self.first.rename(moved)
        try:
            self.first.mkdir()
            replacement = self.first / file.name
            replacement.write_bytes(b'{"n":3}')
            for op, value in (("save", '{"n":2}'), ("new_db", "new.sqlite3")):
                with self.subTest(op=op), self.assertRaises(ValueError):
                    self.action(op, value, confirmed=True)
            self.assertEqual(replacement.read_bytes(), b'{"n":3}')
            self.assertFalse((self.first / "new.sqlite3").exists())
        finally:
            if self.first.exists():
                self.first.rename(self.parent / "replacement")
            moved.rename(self.first)
        self.assertEqual(self.action("files")["document"], draft["document"])
        self.assertEqual(file.read_bytes(), b'{"n":1}')

    def test_create_database_is_confirmed_exclusive_and_reopens_exact_document(self):
        initial = self.action("root_open", str(self.first))
        denied = self.action("new_db", "data.sqlite3")
        self.assertEqual(denied["warning"], "confirmation_required")
        self.assertEqual(denied["steps"], initial["steps"])
        target = self.first / "data.sqlite3"
        self.assertFalse(target.exists())
        created = self.action("new_db", target.name, confirmed=True)
        self.assertTrue(created["changed"])
        self.assertEqual(created["file_name"], target.name)
        self.assertEqual(created["records"], [])
        self.assertEqual(created["root_token"], initial["root_token"])
        self.assertEqual(created["steps"], ["1: create_file | data.sqlite3 | saved"])
        original = target.read_bytes()
        with self.assertRaises((ValueError, OSError)):
            self.action("new_db", target.name, confirmed=True)
        for name in ("../outside.sqlite3", "bad.json", ".ssh/hidden.sqlite3"):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                self.action("new_db", name, confirmed=True)
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse((self.parent / "outside.sqlite3").exists())
        fields = {"label": "row", "kind": "event", "payload": {"漢": [1, 2]}}
        self.action("record_create", json.dumps(fields, ensure_ascii=False), confirmed=True)
        listing = self.action("files")
        self.action("file_open", str(listing["files"].index(target.name)))
        selected = self.action("record", "0")
        self.assertEqual(json.loads(selected["document"]), fields)
        self.assertNotEqual(selected["records"][0], selected["document"])


    def test_recheck_file_reads_exact_current_text_without_writing_or_recording(self):
        file = self.first / "data.json"
        file.write_bytes(b'{"n":1}\n')
        initial = self.open_file(self.first, file.name)
        index = str(initial["file_index"])
        first = b'{\r\n  "n": 2\r\n}'
        file.write_bytes(first)
        unchanged = self.action("file_open", index)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["document"], initial["document"])
        checked = self.action("recheck_file", index)
        self.assertTrue(checked["changed"])
        self.assertNotIn("warning", checked)
        self.assertEqual(checked["document"], first.decode("utf-8"))
        self.assertEqual(checked["steps"], initial["steps"])
        self.assertEqual(file.read_bytes(), first)
        second = b'{"n":3}\n'
        file.write_bytes(second)
        again = self.action("recheck_file", index)
        self.assertTrue(again["changed"])
        self.assertNotIn("warning", again)
        self.assertNotEqual(again["document"], checked["document"])
        self.assertEqual(again["document"], second.decode("utf-8"))
        self.assertEqual(again["steps"], initial["steps"])
        self.assertEqual(file.read_bytes(), second)

    def test_recheck_failure_preserves_document_and_rejects_other_targets(self):
        file = self.first / "data.jsonl"
        file.write_bytes(b'{"n":1}\n')
        (self.first / "other.json").write_bytes(b'{}')
        initial = self.open_file(self.first, file.name)
        index = str(initial["file_index"])
        other = str(initial["files"].index("other.json"))
        original_document = self.session._document
        for value, confirmed in ((other, False), ("99", False), (index, True)):
            with self.subTest(value=value, confirmed=confirmed), self.assertRaises(ValueError):
                self.action("recheck_file", value, confirmed)
        file.write_bytes(b'\xff')
        with self.assertRaises(ValueError):
            self.action("recheck_file", index)
        self.assertIs(self.session._document, original_document)
        self.assertEqual(self.session._draft, initial["document"])
        self.assertEqual(file.read_bytes(), b'\xff')
        file.write_bytes(b'{"n":2}\r\n')
        with patch.object(self.session, "_snapshot", side_effect=ValueError("snapshot_failed")):
            with self.assertRaises(ValueError):
                self.action("recheck_file", index)
        self.assertIs(self.session._document, original_document)
        self.assertEqual(self.session._draft, initial["document"])
        file.write_bytes(b'{"n":2}\r\n')
        draft = self.action("edit", '{"n":9}\n')
        with self.assertRaises(ValueError):
            self.action("recheck_file", index)
        self.assertEqual(self.session._draft, draft["document"])
        self.assertEqual(file.read_bytes(), b'{"n":2}\r\n')
        self.assertEqual(self.action("files")["steps"], draft["steps"])

    def test_recheck_rejects_database_and_replaced_root(self):
        self.action("root_open", str(self.first))
        created = self.action("new_db", "data.sqlite3", confirmed=True)
        with self.assertRaises(ValueError):
            self.action("recheck_file", str(created["file_index"]))
        file = self.first / "data.json"
        file.write_bytes(b'{}')
        listing = self.action("files")
        initial = self.action("file_open", str(listing["files"].index(file.name)))
        moved = self.parent / "original"
        self.first.rename(moved)
        try:
            self.first.mkdir()
            (self.first / file.name).write_bytes(b'{"replacement":true}')
            with self.assertRaises(ValueError):
                self.action("recheck_file", str(initial["file_index"]))
            self.assertEqual(self.session._draft, initial["document"])
            self.assertEqual((self.first / file.name).read_bytes(), b'{"replacement":true}')
        finally:
            if self.first.exists():
                self.first.rename(self.parent / "replacement")
            moved.rename(self.first)


    # OpenAI-Codex_WorkspaceCopies: Exercise tickets with isolated synthetic files.
    def test_transfer_file_and_folder_copy_and_single_step(self):
        self.action("root_open", str(self.first))
        external = self.parent / "external"
        external.mkdir()
        source = external / "data.json"
        source.write_bytes(b'{"n":1}')
        before = self.action("files")["steps"]
        preview = self.action("import_plan", str(source))
        self.assertEqual(set(preview), {"kind", "ticket", "root_token", "source", "target", "files", "bytes", "directory"})
        self.assertIs(preview["directory"], False)
        self.assertEqual(preview["kind"], "import")
        self.assertRegex(preview["ticket"], r"^[0-9a-f]{32}$")
        self.assertEqual((preview["files"], preview["bytes"]), (1, 7))
        self.assertFalse((self.first / source.name).exists())
        copied = self.action("transfer_apply", preview["ticket"], confirmed=True)
        self.assertEqual((self.first / source.name).read_bytes(), source.read_bytes())
        self.assertEqual(len(copied["steps"]), len(before) + 1)
        self.assertIn("import_items", copied["steps"][-1])
        with self.assertRaises(ValueError):
            self.action("transfer_apply", preview["ticket"], confirmed=True)
        folder = external / "group"
        folder.mkdir()
        (folder / "part.jsonl").write_bytes(b'{}\n')
        plan = self.action("import_plan", str(folder))
        self.assertIs(plan["directory"], True)
        self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertEqual((self.first / "group" / "part.jsonl").read_bytes(), b'{}\n')
        for item in ("data.json", "group"):
            request = json.dumps({"item": item, "folder": str(external)})
            # Export must refuse the existing same-name destination.
            with self.assertRaises(ValueError):
                self.action("export_plan", request)
        destination = self.parent / "destination"
        destination.mkdir()
        for item in ("data.json", "group"):
            request = json.dumps({"item": item, "folder": str(destination)})
            plan = self.action("export_plan", request)
            prior = self.action("transfer_apply", plan["ticket"], confirmed=True)
            self.assertTrue(prior["changed"])
            self.assertIn("export_items", prior["steps"][-1])
        self.assertEqual((destination / "data.json").read_bytes(), source.read_bytes())
        self.assertEqual((destination / "group" / "part.jsonl").read_bytes(), b'{}\n')

    def test_empty_directory_transfers_record_one_step_each(self):
        self.action("root_open", str(self.first))
        external = self.parent / "external"
        external.mkdir()
        destination = self.parent / "destination"
        destination.mkdir()
        for name, nested in (("empty", False), ("external copy", True)):
            with self.subTest(name=name):
                source = external / name
                source.mkdir()
                if nested:
                    (source / "child").mkdir()
                before = self.action("files")["steps"]
                plan = self.action("import_plan", str(source))
                self.assertEqual(set(plan), {"kind", "ticket", "root_token", "source", "target", "files", "bytes", "directory"})
                self.assertIs(plan["directory"], True)
                self.assertEqual((plan["files"], plan["bytes"]), (0, 0))
                imported = self.action("transfer_apply", plan["ticket"], confirmed=True)
                self.assertTrue(imported["changed"])
                self.assertNotIn("warning", imported)
                self.assertEqual(len(imported["steps"]), len(before) + 1)
                self.assertIn("import_items", imported["steps"][-1])
                request = json.dumps({"item": name, "folder": str(destination)})
                plan = self.action("export_plan", request)
                self.assertIs(plan["directory"], True)
                self.assertEqual((plan["files"], plan["bytes"]), (0, 0))
                exported = self.action("transfer_apply", plan["ticket"], confirmed=True)
                self.assertTrue(exported["changed"])
                self.assertNotIn("warning", exported)
                self.assertEqual(len(exported["steps"]), len(before) + 2)
                self.assertIn("export_items", exported["steps"][-1])
                self.assertNotIn(str(external), exported["steps"][-2])
                self.assertNotIn(str(destination), exported["steps"][-1])
                self.assertTrue((destination / name).is_dir())
                self.assertEqual((destination / name / "child").is_dir(), nested)
                with self.assertRaises(ValueError):
                    self.action("transfer_apply", plan["ticket"], confirmed=True)

    def test_completed_export_reports_step_failure_without_retry_or_noop_warning(self):
        source = self.first / "external copy"
        source.mkdir()
        (source / "data.json").write_bytes(b'{}')
        destination = self.parent / "destination"
        destination.mkdir()
        self.action("root_open", str(self.first))
        plan = self.action("export_plan", json.dumps({"item": source.name, "folder": str(destination)}))
        with patch.object(self.session._history, "record", return_value=None) as record:
            result = self.action("transfer_apply", plan["ticket"], confirmed=True)
        record.assert_called_once()
        self.assertTrue(result["changed"])
        self.assertEqual(result["warning"], "step_unavailable")
        self.assertEqual((destination / source.name / "data.json").read_bytes(), b'{}')
        self.assertEqual((source / "data.json").read_bytes(), b'{}')
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.open_file(self.first, "external copy/data.json")
        with patch.object(self.session._history, "record", return_value=None) as record:
            unchanged = self.action("edit", '{}')
            reloaded = self.action("reload_file", confirmed=True)
        record.assert_not_called()
        self.assertFalse(unchanged["changed"])
        self.assertNotIn("warning", unchanged)
        self.assertTrue(reloaded["changed"])
        self.assertNotIn("warning", reloaded)

    def test_transfer_cancel_stale_and_changed_inputs_never_publish(self):
        self.action("root_open", str(self.first))
        self.action("root_open", str(self.second))
        self.action("root_switch", "0")
        source = self.parent / "data.json"
        source.write_bytes(b'{}')
        plan = self.action("import_plan", str(source))
        self.action("transfer_cancel", plan["ticket"])
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        plan = self.action("import_plan", str(source))
        self.action("files")
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        plan = self.action("import_plan", str(source))
        source.write_bytes(b'{"changed":true}')
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertFalse((self.first / source.name).exists())
        plan = self.action("import_plan", str(source))
        (self.first / source.name).write_bytes(b'{"keep":true}')
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertEqual((self.first / source.name).read_bytes(), b'{"keep":true}')
        for path in (self.first, self.second, self.parent):
            with self.assertRaises(ValueError):
                self.action("import_plan", str(path))
        destination = self.parent / "out"
        destination.mkdir()
        request = json.dumps({"item": source.name, "folder": str(destination)})
        plan = self.action("export_plan", request)
        destination.rename(self.parent / "moved-out")
        destination.mkdir()
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertFalse((destination / source.name).exists())
        plan = self.action("export_plan", request)
        self.action("root_switch", "1")
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertFalse((destination / source.name).exists())
        with self.assertRaises(ValueError):
            self.action("export_plan", json.dumps({"item": "../data.json", "folder": str(destination)}))

    def test_reload_requires_clean_confirmed_current_file_and_preserves_history(self):
        for name, initial, replacement in (
            ("data.json", b'{"n":1}', b'{"n":2}'),
            ("data.jsonl", b'{"n":1}\n', b'{"n":2}\n'),
        ):
            with self.subTest(name=name):
                file = self.first / name
                file.write_bytes(initial)
                opened = self.open_file(self.first, name)
                file.write_bytes(replacement)
                with self.assertRaises(ValueError):
                    self.action("reload_file")
                reloaded = self.action("reload_file", confirmed=True)
                self.assertTrue(reloaded["changed"])
                self.assertEqual(reloaded["document"].encode("utf-8"), replacement)
                self.assertEqual(reloaded["steps"], opened["steps"])
                self.action("edit", '{"draft":true}')
                with self.assertRaises(ValueError):
                    self.action("reload_file", confirmed=True)
                self.assertEqual(self.action("files")["document"], '{"draft":true}')
                self.assertEqual(file.read_bytes(), replacement)
                self.action("discard", confirmed=True)
                file.unlink()
                with self.assertRaises(ValueError):
                    self.action("reload_file", confirmed=True)
                self.assertEqual(self.session._draft.encode("utf-8"), replacement)
        database = self.first / "data.sqlite3"
        document = store.create_database(self.first, database)
        opened = self.open_file(self.first, database.name)
        store.insert_record(document, label="external", kind="event", payload={"n": 1})
        reloaded = self.action("reload_file", confirmed=True)
        self.assertEqual(len(reloaded["records"]), 1)
        self.assertEqual(reloaded["steps"], opened["steps"])


# OpenAI-Codex_WorkspaceData
# OpenAI-Codex_WorkspaceFix
# OpenAI-Codex_RootSession
