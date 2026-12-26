"""Offline fake-widget regressions for the learning-data workspace UI. OpenAI-Codex."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import sqlite3
import tempfile
import unittest
from types import MethodType
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import learning_database_ui as database_ui
from shadowplayer_worker.app import learning_steps_ui as steps_ui
from shadowplayer_worker.app import learning_workspace_ui as workspace_ui
from shadowplayer_worker.workspace import learning_workspace_store as store
from shadowplayer_worker.workspace import learning_workspace_steps as steps
from shadowplayer_worker.workspace import learning_workspace as workspace


class FakeVariable:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeWidget:
    _serial = 0

    def __init__(self, *_args, **kwargs):
        type(self)._serial += 1
        self.name = f".fake{type(self)._serial}"
        self.parent = _args[0] if _args else None
        self.options = dict(kwargs)
        self.grid_options = {}
        self.children = {}
        self.bindings = {}
        self.destroyed = False

    def __str__(self):
        return self.name

    def grid(self, **_kwargs):
        self.grid_options = dict(_kwargs)
        return None

    def pack(self, **_kwargs):
        return None

    def rowconfigure(self, *_args, **_kwargs):
        return None

    def columnconfigure(self, *_args, **_kwargs):
        return None

    def configure(self, **kwargs):
        self.options.update(kwargs)

    config = configure

    def bind(self, sequence, callback, add=None):
        self.bindings[sequence] = callback

    def yview(self, *_args):
        return (0.0, 1.0)

    def xview(self, *_args):
        return (0.0, 1.0)

    def set(self, *_args):
        return None

    def destroy(self):
        self.destroyed = True

    def title(self, *_args):
        return None

    def transient(self, *_args):
        return None

    def geometry(self, *_args):
        return None


class FakeEntry(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.value = ""

    def insert(self, _index, value):
        self.value = value

    def get(self):
        return self.value


class FakeText(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.value = ""

    def insert(self, _index, value):
        self.value += value

    def delete(self, *_args):
        self.value = ""

    def get(self, *_args):
        return self.value


class FakeButton(FakeWidget):
    instances = []

    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.command = kwargs.get("command")
        self.text = kwargs.get("text", "")
        type(self).instances.append(self)

    def invoke(self):
        return self.command() if self.command else None


class FakeTree(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.rows = {}
        self.selected = ()

    def heading(self, *_args, **_kwargs):
        return None

    def column(self, *_args, **_kwargs):
        return None

    def insert(self, _parent, _index, *, iid, values=(), **_kwargs):
        self.rows[iid] = values

    def delete(self, *items):
        if not items:
            self.rows.clear()
            self.selected = ()
            return
        for item in items:
            self.rows.pop(item, None)
        self.selected = tuple(item for item in self.selected if item in self.rows)

    def get_children(self, _item=""):
        return tuple(self.rows)

    def selection(self):
        return self.selected

    def selection_set(self, item):
        self.selected = (str(item),)

    def selection_remove(self, *items):
        if not items:
            self.selected = ()
        else:
            self.selected = tuple(item for item in self.selected if item not in items)

    def configure(self, **kwargs):
        super().configure(**kwargs)


class FakeNotebook(FakeWidget):
    def __init__(self):
        super().__init__()
        self.labels = {}
        self.current = ""

    def add(self, widget, text=""):
        key = str(widget)
        self.labels[key] = text
        self.current = key

    def tabs(self):
        return tuple(self.labels)

    def select(self, tab=None):
        if tab is not None:
            self.current = str(tab)
        return self.current

    def forget(self, tab):
        self.labels.pop(str(tab), None)
        if self.current == str(tab):
            self.current = next(iter(self.labels), "")

    def tab(self, tab, **kwargs):
        self.labels[str(tab)] = kwargs.get("text", self.labels.get(str(tab), ""))


class FakeDialog(FakeWidget):
    pass


class FakeToolkit:
    Frame = FakeWidget
    Label = FakeWidget
    Scrollbar = FakeWidget
    Treeview = FakeTree
    Combobox = FakeWidget
    Entry = FakeEntry
    Button = FakeButton

    @staticmethod
    def StringVar(value=""):
        return FakeVariable(value)

    @staticmethod
    def Text(*args, **kwargs):
        return FakeText(*args, **kwargs)

    @staticmethod
    def Toplevel(*args, **kwargs):
        return FakeDialog(*args, **kwargs)


class LearningWorkspaceDatabaseUITests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.root = self.base / "game"
        self.root.mkdir()
        connection = sqlite3.connect(":memory:")
        try:
            if (not callable(getattr(connection, "serialize", None))
                    or not callable(getattr(connection, "deserialize", None))):
                self.skipTest("This Python sqlite3 build lacks serialize/deserialize support")
        finally:
            connection.close()
        self.database_path = self.root / "training.sqlite3"
        self.document = store.create_database(self.root, self.database_path)
        self.steps = []
        self.confirmation = lambda *_args, **_kwargs: True
        self.chosen_source = ""
        self.chosen_destination = ""
        self.owner = SimpleNamespace()
        self.owner.tk = FakeToolkit
        self.owner.ttk = FakeToolkit
        self.owner.editor_tabs = FakeNotebook()
        self.owner.roots = [self.root]
        self.owner.database_panels = {}
        self.owner.statuses = []
        self.owner._root_display_label = lambda root: Path(root).name
        self.owner._register_current_root = lambda root: store.register_game_root(
            root, registered=tuple(item for item in self.owner.roots if item != Path(root)),
        )
        self.owner._key = lambda path: str(Path(path))
        self.owner._parent = lambda: FakeWidget()
        self.owner._before_file_dialog = lambda: True
        self.owner._assert_import_sources_are_not_other_games = lambda _root, _sources: None
        self.owner._assert_export_destination_is_not_other_game = lambda *_args, **_kwargs: None
        self.owner._editor_tab_changed = lambda: None
        self.owner._set_status = self.owner.statuses.append
        self.owner.messagebox = SimpleNamespace(askyesno=lambda *args, **kwargs: self.confirmation(*args, **kwargs))
        self.owner.filedialog = SimpleNamespace(
            askopenfilename=lambda **_kwargs: self.chosen_source,
            asksaveasfilename=lambda **_kwargs: self.chosen_destination,
        )
        FakeButton.instances.clear()
        self.panel = database_ui.LearningDatabaseEditor(
            self.owner, self.root, self.database_path, self.document,
            lambda *args: self.steps.append(args),
        )
        self.owner.database_panels[self.owner._key(self.database_path)] = self.panel

    def _prepare_delete_rows(self, count=1):
        for index in range(count):
            self.panel.document = store.insert_record(
                self.panel.document,
                label=f"row-{index + 1}",
                kind="manual",
                payload={"index": index + 1},
            )
        self.panel.refresh_rows()
        rows = self.panel.document.rows
        self.panel.tree.selection_set(str(rows[0].id))
        return rows

    def _delete_button(self):
        return next(button for button in FakeButton.instances if button.text == "Delete row…")

    def _delete_state(self):
        backup_path = self.panel.document.backup_path
        backup_bytes = backup_path.read_bytes() if backup_path is not None else None
        return (
            self.database_path.read_bytes(),
            backup_path,
            backup_bytes,
            self.panel.document.rows,
            self.panel.tree.selection(),
            self.panel.details.value,
        )

    def test_preview_uses_store_rules_and_keeps_unicode_line_separators_inside_json_values(self):
        source = self.root / "events.jsonl"
        source.write_text('{"label":"north\u2028south","value":1}\r\n', encoding="utf-8")
        preview, count, raw = self.panel._preview_import_count(source)
        self.assertEqual(preview.path, source)
        self.assertEqual(count, 1)
        self.assertIn("\u2028", raw.decode("utf-8"))

        duplicate = self.root / "duplicate.jsonl"
        duplicate.write_text('{"value":1,"value":2}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.panel._preview_import_count(duplicate)
        non_finite = self.root / "non-finite.json"
        non_finite.write_text('{"value":NaN}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.panel._preview_import_count(non_finite)

    def test_import_callback_passes_the_reviewed_source_snapshot_and_adds_one_step(self):
        source = self.root / "events.jsonl"
        source.write_bytes(b'{"action":"left"}\r\n{"action":"right"}\n')
        self.chosen_source = str(source)
        original_import = store.import_json_records
        received = []

        def capture(document, path, *, expected_source_snapshot=None):
            received.append((Path(path), expected_source_snapshot))
            return original_import(
                document, path, expected_source_snapshot=expected_source_snapshot,
            )

        with patch.object(database_ui.store, "import_json_records", side_effect=capture):
            self.panel.import_json()

        self.assertEqual(len(self.panel.document.rows), 2)
        self.assertEqual(len(self.steps), 1)
        self.assertEqual(self.steps[0][0], "database_import_json")
        self.assertEqual(self.steps[0][-1], 2)
        self.assertEqual(received[0][0], source)
        self.assertIsNotNone(received[0][1])

    def test_confirmation_rejects_a_replaced_import_source_before_database_write(self):
        source = self.root / "events.jsonl"
        source.write_bytes(b'{"action":"left"}\n')
        self.chosen_source = str(source)

        def replace_source(*_args, **_kwargs):
            source.write_bytes(b'{"action":"right"}\n')
            return True

        self.confirmation = replace_source
        self.panel.import_json()

        self.assertEqual(self.panel.document.rows, ())
        self.assertEqual(source.read_bytes(), b'{"action":"right"}\n')
        self.assertEqual(self.steps, [])
        self.assertIn("failed", self.panel.status_var.get().casefold())

    def test_store_snapshot_guard_rejects_a_source_swap_after_ui_recheck(self):
        source = self.root / "events.jsonl"
        source.write_bytes(b'{"action":"left"}\n')
        self.chosen_source = str(source)
        original_import = store.import_json_records

        def swap_after_ui_check(document, path, *, expected_source_snapshot=None):
            source.write_bytes(b'{"action":"right"}\n')
            return original_import(
                document, path, expected_source_snapshot=expected_source_snapshot,
            )

        with patch.object(database_ui.store, "import_json_records", side_effect=swap_after_ui_check):
            self.panel.import_json()

        self.assertEqual(self.panel.document.rows, ())
        self.assertEqual(self.steps, [])
        self.assertIn("failed", self.panel.status_var.get().casefold())

    def test_import_step_uses_changed_rows_even_when_database_size_is_unchanged(self):
        previous = SimpleNamespace(
            rows=(SimpleNamespace(id=1, label="left", kind="jsonl", payload="1"),),
            snapshot=SimpleNamespace(size=4096),
        )
        current = SimpleNamespace(
            rows=(SimpleNamespace(id=1, label="right", kind="jsonl", payload="1"),),
            snapshot=SimpleNamespace(size=4096),
        )
        self.panel.refresh_rows = lambda: None
        self.panel.tree.selection = lambda: ()
        self.panel.tree.selection_remove = lambda *_args: None
        self.panel._show_details = lambda _text: None

        changed = self.panel._record_database_step("database_import_json", previous, current)

        self.assertTrue(changed)
        self.assertEqual(len(self.steps), 1)
        self.assertEqual(self.steps[0][0], "database_import_json")

    def test_row_form_rechecks_document_identity_after_confirmation(self):
        row = store.insert_record(self.panel.document, label="left", kind="manual", payload={"x": 1}).rows[0]
        self.panel.document = store.open_database(self.root, self.database_path)
        self.panel.refresh_rows()
        self.panel.tree.selection_set(str(row.id))
        self.panel.edit_row()
        confirm_button = next(
            button for button in FakeButton.instances if button.text == "Confirm and save"
        )
        token = self.panel.document

        def switch_document(*_args, **_kwargs):
            self.panel.document = store.open_database(self.root, self.database_path)
            return True

        self.confirmation = switch_document
        confirm_button.invoke()

        self.assertIsNot(self.panel.document, token)
        self.assertEqual(store.open_database(self.root, self.database_path).rows[0], row)
        self.assertEqual(self.steps, [])
        self.assertIn("changed during confirmation", self.panel.status_var.get().casefold())

    def test_empty_database_export_creates_no_empty_file_or_step(self):
        self.chosen_destination = str(self.base / "empty.jsonl")
        self.panel.export_jsonl()
        self.assertFalse(Path(self.chosen_destination).exists())
        self.assertEqual(self.steps, [])
        self.assertIn("no rows", self.panel.status_var.get().casefold())

    def test_delete_row_requires_both_confirmations_with_cancel_default(self):
        self._prepare_delete_rows()
        before = self._delete_state()
        calls = []

        def confirm(*_args, **kwargs):
            calls.append(kwargs)
            return len(calls) == 1

        self.confirmation = confirm
        self._delete_button().invoke()
        self.assertEqual(self._delete_state(), before)
        self.assertEqual(self.steps, [])
        self.assertEqual([call.get("default") for call in calls], ["no", "no"])

    def test_delete_row_requires_explicit_true_and_preserves_all_state_on_cancel(self):
        self._prepare_delete_rows()
        before = self._delete_state()
        for answer in (False, None, "yes"):
            with self.subTest(answer=answer):
                self.confirmation = lambda *_args, _answer=answer, **_kwargs: _answer
                self._delete_button().invoke()
                self.assertEqual(self._delete_state(), before)
                self.assertEqual(self.steps, [])
                self.assertIn("unchanged", self.panel.status_var.get().casefold())

    def test_delete_row_dialog_exception_preserves_database_backup_steps_and_form(self):
        self._prepare_delete_rows()
        before = self._delete_state()

        def fail_confirmation(*_args, **_kwargs):
            raise RuntimeError("synthetic dialog failure")

        self.confirmation = fail_confirmation
        self._delete_button().invoke()

        self.assertEqual(self._delete_state(), before)
        self.assertEqual(self.steps, [])
        self.assertIn("confirmation failed", self.panel.status_var.get().casefold())

    def test_delete_row_rechecks_selection_after_confirmation(self):
        rows = self._prepare_delete_rows(count=2)
        before = self._delete_state()

        def change_selection(*_args, **_kwargs):
            self.panel.tree.selection_set(str(rows[1].id))
            return True

        self.confirmation = change_selection
        self._delete_button().invoke()

        after = self._delete_state()
        self.assertEqual(after[:4], before[:4])
        self.assertEqual(after[4], (str(rows[1].id),))
        self.assertEqual(after[5], before[5])
        self.assertEqual(self.steps, [])
        self.assertIn("changed during confirmation", self.panel.status_var.get().casefold())

    def test_delete_row_true_writes_once_and_backups_exact_previous_database(self):
        rows = self._prepare_delete_rows()
        before_bytes = self.database_path.read_bytes()
        self.confirmation = lambda *_args, **_kwargs: True
        button = self._delete_button()
        button.invoke()
        after_first_delete = self.database_path.read_bytes()
        button.invoke()

        self.assertNotEqual(after_first_delete, before_bytes)
        self.assertEqual(self.panel.document.rows, ())
        self.assertEqual(self.panel.document.backup_path.read_bytes(), before_bytes)
        self.assertEqual(len(self.steps), 1)
        self.assertEqual(self.steps[0][0], "database_row_delete")
        self.assertEqual(self.steps[0][1], self.database_path.relative_to(self.root).as_posix())
        self.assertEqual(self.steps[0][-1], 1)
        self.assertEqual(len(rows), 1)

    def test_database_and_steps_tabs_refresh_disambiguated_parent_labels(self):
        first_root = self.base / "team-one" / "shared" / "Game"
        second_root = self.base / "team-two" / "shared" / "Game"
        first_root.mkdir(parents=True)
        second_root.mkdir(parents=True)
        self.owner.roots = [first_root, second_root]
        self.owner._root_display_label = MethodType(
            workspace_ui.LearningWorkspacePanel._root_display_label, self.owner,
        )
        self.panel.root = first_root
        self.panel.path = first_root / "training.sqlite3"
        self.owner.editor_tabs.add(self.panel.frame, text="Database")
        self.panel.tab = str(self.panel.frame)

        history = steps.StepHistory()
        self.owner.step_views = {}
        self.owner._last_editor_tab = None
        self.owner._editor_tab_changed = lambda: None
        view = steps_ui.LearningStepsView(self.owner, first_root, "a" * 64, history)
        self.owner.step_views[view.game_id] = view
        self.owner.roots.append(self.base / "team-three" / "shared" / "Game")
        workspace_ui.LearningWorkspacePanel._refresh_root_labels(self.owner)
        expected_database_label = "Database · Game — team-one / shared · training.sqlite3"
        self.assertEqual(self.owner.editor_tabs.labels[self.panel.tab], expected_database_label)
        self.assertIn("Game — team-one / shared", self.panel.context_var.get())
        self.assertEqual(
            self.owner.editor_tabs.labels[view.tab],
            "Steps · Game — team-one / shared",
        )
        self.assertIn("xscrollcommand", self.panel.tree.options)
        self.assertIn("xscrollcommand", view.tree.options)

    def test_rename_move_and_recovery_require_related_database_tabs_closed(self):
        owner = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        owner.database_panels = {"db": SimpleNamespace(
            root=self.root, path=self.database_path,
        )}
        for path in (self.database_path, self.root):
            with self.subTest(path=path):
                with self.assertRaisesRegex(workspace.WorkspaceConflict, "Close the open SQLite tab"):
                    workspace_ui.LearningWorkspacePanel._ensure_database_tabs_closed(
                        owner, self.root, (path,),
                    )
        workspace_ui.LearningWorkspacePanel._ensure_database_tabs_closed(
            owner, self.base / "other-game", (self.database_path,),
        )

    def test_close_deleted_root_uses_cached_game_identity_and_clears_its_history(self):
        deleted_root = self.base / "removed-game"
        live_root = self.base / "live-game"
        live_root.mkdir()
        cached_id = "b" * 64
        closed_ids = []
        view = SimpleNamespace(close=lambda: None)
        owner = SimpleNamespace(
            active_root=deleted_root,
            documents={},
            database_panels={},
            game_ids_by_root={str(deleted_root): cached_id},
            step_views={cached_id: view},
            step_history=SimpleNamespace(close_game=closed_ids.append),
            roots=[deleted_root, live_root],
            checked_paths={
                (os.path.normcase(str(deleted_root)), "x"),
                (os.path.normcase(str(live_root)), "y"),
            },
            _resolve_unsaved=lambda *_args: True,
            _close_state_now=lambda _state: None,
            _key=lambda path: str(Path(path)),
            _refresh_root_labels=lambda: None,
            _set_active_root=lambda root: setattr(owner, "active_root", root),
            refresh_tree=lambda **_kwargs: None,
            _set_status=lambda _text: None,
        )
        workspace_ui.LearningWorkspacePanel.close_root(owner)
        self.assertEqual(closed_ids, [cached_id])
        self.assertEqual(owner.roots, [live_root])
        self.assertEqual(owner.active_root, live_root)
        self.assertEqual(
            owner.checked_paths,
            {(os.path.normcase(str(live_root)), "y")},
        )


class WorkspacePresentationTests(unittest.TestCase):
    """Check fixed labels and width decisions without a Tk display."""

    def test_control_columns_respect_requested_width(self):
        self.assertEqual(workspace_ui._control_columns(0, (60, 60)), 1)
        self.assertEqual(workspace_ui._control_columns(100, (60, 60)), 1)
        self.assertEqual(workspace_ui._control_columns(136, (60, 60)), 2)
        self.assertEqual(workspace_ui._control_columns(1000, (60, 60)), 2)
        self.assertEqual(workspace_ui._control_columns(100, ()), 1)

    def test_pane_switch_keeps_the_same_frames_and_wide_weights(self):
        class Pane:
            def __init__(self):
                self.visible = False
                self.columns = {}
                self.options = {}

            def grid(self, **options):
                self.visible = True
                self.options.update(options)

            def grid_remove(self):
                self.visible = False

            def columnconfigure(self, column, **options):
                self.columns[column] = options

            def configure(self, **options):
                pass

        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.panes = Pane()
        panel._tree_frame, panel._editor_frame = Pane(), Pane()
        panel._pane_switch = Pane()
        panel._tree_view_button, panel._editor_view_button = Pane(), Pane()
        panel._narrow_layout, panel._visible_pane, panel._pane_layout_key = True, "tree", None
        panel._apply_workspace_panes()
        self.assertTrue(panel._tree_frame.visible)
        self.assertFalse(panel._editor_frame.visible)
        panel._show_workspace_pane("editor")
        self.assertFalse(panel._tree_frame.visible)
        self.assertTrue(panel._editor_frame.visible)
        panel._narrow_layout = False
        panel._apply_workspace_panes()
        self.assertTrue(panel._tree_frame.visible and panel._editor_frame.visible)
        self.assertEqual(panel.panes.columns[0]["weight"], 38)
        self.assertEqual(panel.panes.columns[1]["weight"], 62)
        with self.assertRaises(ValueError):
            panel._show_workspace_pane("unknown")

    def test_workspace_canvas_uses_panel_background(self):
        class Canvas(FakeWidget):
            def create_window(self, *_args, **_kwargs):
                return 1

            def after_idle(self, _callback):
                return "pending"

        from shadowplayer_worker.app import desktop_theme

        _, shell = workspace_ui._scrollable_workspace(
            None, SimpleNamespace(Canvas=Canvas), FakeToolkit,
        )
        self.assertEqual(shell._workspace_scroll_canvas.options["background"],
                         desktop_theme.COLORS["panel"])

    def test_split_threshold_tracks_the_ui_font(self):
        self.assertEqual(workspace_ui._workspace_split_threshold(8), 674)
        self.assertEqual(workspace_ui._workspace_split_threshold(16), 1347)
        self.assertGreater(workspace_ui._workspace_split_threshold(16),
                           workspace_ui._workspace_split_threshold(8))

    def test_workspace_fixed_labels_have_five_language_values(self):
        for key, translations in workspace_ui._WORKSPACE_LABELS.items():
            with self.subTest(key=key):
                self.assertEqual(len(translations), 4)
                self.assertEqual(workspace_ui._workspace_label(key, "en-US"), key)
                for code, expected in zip(
                    ("en-GB", "zh-HK", "zh-TW", "zh-CN"), translations,
                ):
                    self.assertEqual(workspace_ui._workspace_label(key, code), expected)


# OpenAI-Codex_SourceCode04

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_SourceCode04
