"""Offline tests for bounded local learning-workspace operations. OpenAI-Codex."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.learning_workspace import (
    WorkspaceConflict,
    WorkspaceError,
    create_file,
    create_folder,
    export_folder,
    export_file,
    format_document_text,
    has_recoverable_deletions,
    import_folder,
    import_file,
    move_entry,
    normalize_root,
    open_document,
    rename_entry,
    resolve_in_root,
    save_document,
    scan_workspace,
    sort_entries,
    trash_entry,
    undo_last_delete,
    validate_document_text,
)
from shadowplayer_worker.learning_workspace_ui import LearningWorkspacePanel


class LearningWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "game-data"
        self.root.mkdir()

    def test_root_and_path_boundary_checks(self):
        self.assertEqual(normalize_root(self.root), self.root.resolve())
        with self.assertRaises(WorkspaceError):
            resolve_in_root(self.root, "../outside.json")
        with self.assertRaises(WorkspaceError):
            resolve_in_root(self.root, self.base / "outside.json", allow_missing=True)
        with self.assertRaises(WorkspaceError):
            normalize_root(self.root / "missing")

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
        self.assertEqual(json_issues[0].line, 1)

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
            "shadowplayer_worker.learning_workspace._is_reparse_point",
            side_effect=lambda path: Path(path).name == "restore.json",
        ):
            self.assertFalse(has_recoverable_deletions(self.root))
            with self.assertRaises(WorkspaceError):
                undo_last_delete(self.root)

    def test_mocked_junctions_are_rejected_without_windows_link_privilege(self):
        junction = self.root / "synthetic-junction"
        junction.mkdir()
        (junction / "training.json").write_text("{}", encoding="utf-8")

        def is_mock_junction(path):
            return Path(path) == junction

        with patch(
            "shadowplayer_worker.learning_workspace._is_reparse_point",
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
            "shadowplayer_worker.learning_workspace._is_reparse_point",
            side_effect=lambda path: Path(path) == linked_child,
        ):
            with self.assertRaises(WorkspaceError):
                import_folder(self.root, source, self.root)
        self.assertFalse(target.exists())
        self.assertFalse(any(path.name.startswith(".shadowplayer-transfer-") for path in self.root.iterdir()))

    def test_tree_context_menu_targets_clicked_row_and_reuses_visible_actions(self):
        class FakeTree:
            def __init__(self):
                self.selected = ("old-row",)
                self.focused = None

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
            def __init__(self, _parent, tearoff):
                self.tearoff = tearoff
                self.items = []
                self.popup = None
                self.released = False

            def add_command(self, **kwargs):
                self.items.append(kwargs)

            def add_separator(self):
                self.items.append(None)

            def tk_popup(self, x, y):
                self.popup = (x, y)

            def grab_release(self):
                self.released = True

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
        panel.action_buttons = buttons
        panel.context_menu = None
        panel.tk = SimpleNamespace(Menu=lambda parent, tearoff: menu_instances.append(FakeMenu(parent, tearoff)) or menu_instances[-1])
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
        open_item = next(item for item in menu.items if item and item["label"] == "Open selected")
        self.assertEqual(open_item["state"], "disabled")
        delete_item = next(item for item in menu.items if item and item["label"] == "Delete to recovery…")
        self.assertIs(delete_item["command"].__self__, buttons["Delete to recovery…"])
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


if __name__ == "__main__":
    unittest.main()
