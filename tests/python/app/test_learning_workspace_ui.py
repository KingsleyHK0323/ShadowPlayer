"""Offline fake-widget regressions for the learning-data workspace UI.

OpenAI-Codex
OpenAI-Codex_SourceCode02
OpenAI-Codex_SourceCode04
OpenAI-Codex_SourceCode05
OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import sys
import sqlite3
import tempfile
from threading import Event, Thread
import unittest
from types import MethodType
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import display_language_ui
from shadowplayer_worker.app import learning_database_ui as database_ui
from shadowplayer_worker.app import learning_read_ui
from shadowplayer_worker.app import learning_steps_ui as steps_ui
from shadowplayer_worker.app import learning_workspace_ui as workspace_ui
from shadowplayer_worker.workspace import learning_workspace_store as store
from shadowplayer_worker.workspace import learning_workspace_steps as steps
from shadowplayer_worker.workspace import learning_workspace as workspace


class FakeVariable:
    def __init__(self, value=""):
        self.value = value
        self.traces = {}
        self.trace_serial = 0

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in tuple(self.traces.values()):
            callback("variable", "", "write")

    def trace_add(self, mode, callback):
        assert mode == "write"
        self.trace_serial += 1
        token = str(self.trace_serial)
        self.traces[token] = callback
        return token

    def trace_remove(self, mode, token):
        assert mode == "write"
        del self.traces[token]


class FakeWidget:
    _serial = 0

    def __init__(self, *_args, **kwargs):
        type(self)._serial += 1
        self.name = f".fake{type(self)._serial}"
        self.parent = _args[0] if _args else None
        if isinstance(self.parent, FakeWidget) and "name" in kwargs:
            self.parent.children[kwargs["name"]] = self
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
        notebook = self.parent
        if isinstance(notebook, FakeNotebook) and notebook.children.get(self.name) is self:
            notebook.forget(self)
            notebook.children.pop(self.name)
        self.destroyed = True

    def winfo_exists(self):
        return not self.destroyed

    def title(self, *_args):
        return None

    def transient(self, *_args):
        return None

    def geometry(self, *_args):
        return None

    def resizable(self, *_args):
        return None


class FakeEntry(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.value = ""

    def insert(self, _index, value):
        variable = self.options.get("textvariable")
        if variable is None:
            self.value = value
        else:
            variable.set(value)

    def get(self):
        variable = self.options.get("textvariable")
        return self.value if variable is None else variable.get()


class FakeText(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.value = ""
        self.modified = False
        self.undo_baselines = []
        self.vertical_viewport_fraction = 1.0
        self._vertical_view_start = 0.0

    # OpenAI-Codex_SourceCode05: share Tk's fraction query and movement contract.
    def yview(self, *args):
        if not args:
            return (self._vertical_view_start, self._vertical_view_start + self.vertical_viewport_fraction)
        operation, fraction = args
        assert operation == "moveto", f"Unsupported Text yview operation: {operation}"
        self.yview_moveto(fraction)

    def yview_moveto(self, fraction):
        self._vertical_view_start = max(0.0, min(float(fraction), 1.0 - self.vertical_viewport_fraction))
        scroll_command = self.options.get("yscrollcommand")
        if scroll_command is not None:
            scroll_command(*self.yview())

    def edit_reset(self):
        self.undo_baselines.append(self.value)

    def insert(self, _index, value):
        self.value += value
        self.edit_modified(True)

    def delete(self, *_args):
        self.value = ""
        self.edit_modified(True)

    def get(self, *_args):
        return self.value

    def index(self, index):
        assert index == "end-1c"
        lines = self.value.split("\n")
        return f"{len(lines)}.{len(lines[-1])}"

    def edit_modified(self, value=None):
        if value is None:
            return self.modified
        if self.modified != value:
            self.modified = value
            event = self.bindings.get("<<Modified>>")
            if event is not None:
                event(SimpleNamespace(widget=self))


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
        self.focused = ""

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
            self.focused = ""
            return
        for item in items:
            self.rows.pop(item, None)
        self.selected = tuple(item for item in self.selected if item in self.rows)
        if self.focused not in self.rows:
            self.focused = ""

    def get_children(self, _item=""):
        return tuple(self.rows)

    def selection(self):
        return self.selected

    def selection_set(self, *items):
        self.selected = tuple(str(item) for item in items)

    def focus(self, item=None):
        if item is not None:
            assert not item or item in self.rows
            self.focused = item
        return self.focused

    def selection_remove(self, *items):
        if not items:
            self.selected = ()
        else:
            self.selected = tuple(item for item in self.selected if item not in items)

    def configure(self, **kwargs):
        super().configure(**kwargs)

    def item(self, iid, option=None, **kwargs):
        if option == "values":
            return self.rows[iid]
        if "values" in kwargs:
            self.rows[iid] = kwargs["values"]

    def exists(self, iid):
        return iid in self.rows

    def see(self, _iid):
        return None


class FakeImportTree(FakeTree):
    def __init__(self):
        super().__init__()
        self.parents = {}
        self.deleted_batch_sizes = []
        self.idle_callbacks = {}
        self.idle_serial = 0
        self.cancelled_idle = []
        self.destroy_bindings = {}
        self.destroy_serial = 0

    def insert(self, parent, index, *, iid, **kwargs):
        self.parents[iid] = parent
        super().insert(parent, index, iid=iid, **kwargs)

    def detach(self, iid):
        self.parents[iid] = None

    def set_children(self, parent, *iids):
        for child in self.get_children(parent):
            self.detach(child)
        for iid in iids:
            self.parents[iid] = parent

    def get_children(self, item=""):
        return tuple(iid for iid, parent in self.parents.items() if parent == item)

    def delete(self, *items):
        self.deleted_batch_sizes.append(len(items))
        pending = list(items)
        for item in pending:
            pending.extend(self.get_children(item))
        for item in pending:
            self.parents.pop(item, None)
        super().delete(*pending)

    def bind(self, sequence, callback, add=None):
        if sequence != "<Destroy>":
            return super().bind(sequence, callback, add)
        self.destroy_serial += 1
        binding = f"destroy-{self.destroy_serial}"
        self.destroy_bindings[binding] = callback
        return binding

    def unbind(self, sequence, binding):
        assert sequence == "<Destroy>"
        del self.destroy_bindings[binding]

    def destroy(self):
        super().destroy()
        for callback in tuple(self.destroy_bindings.values()):
            callback(SimpleNamespace(widget=self))
        self.destroy_bindings.clear()

    def after_idle(self, callback):
        self.idle_serial += 1
        token = f"idle-{self.idle_serial}"
        self.idle_callbacks[token] = callback
        return token

    def after_cancel(self, token):
        self.cancelled_idle.append(token)
        del self.idle_callbacks[token]

    def run_next_idle(self):
        self.idle_callbacks.pop(next(iter(self.idle_callbacks)))()

    def run_idle_callbacks(self):
        while self.idle_callbacks:
            self.run_next_idle()


class FakeMenuTree(FakeImportTree):
    def destroy(self):
        for menu in tuple(self.children.values()):
            menu.destroy()
        super().destroy()


class FakeContextMenu(FakeWidget):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        parent.children[self.name] = self
        self.mapped = False
        self.add_command = Mock()
        self.add_separator = Mock()
        self.grab_release = Mock()
        self.tk_popup = Mock(side_effect=self._post)

    def _post(self, _x, _y):
        self.mapped = True

    def unmap(self):
        self.mapped = False
        self.bindings["<Unmap>"](SimpleNamespace(widget=self))

    def winfo_ismapped(self):
        if self.destroyed:
            raise FakeToolkit.TclError("Menu was destroyed")
        return self.mapped

    def destroy(self):
        if self.destroyed:
            raise FakeToolkit.TclError("Menu was already destroyed")
        super().destroy()
        self.mapped = False
        del self.parent.children[self.name]
        self.bindings["<Destroy>"](SimpleNamespace(widget=self))
        self.bindings.clear()


class FakeNotebook(FakeWidget):
    def __init__(self):
        super().__init__()
        self.labels = {}
        self.current = ""

    def add(self, widget, text=""):
        key = str(widget)
        if isinstance(widget, FakeWidget):
            widget.parent = self
            self.children[key] = widget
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
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.protocols = {}
        self.timers = {}
        self.timer_serial = 0

    def protocol(self, name, callback):
        self.protocols[name] = callback

    def after(self, delay, callback):
        self.timer_serial += 1
        token = str(self.timer_serial)
        self.timers[token] = (delay, callback)
        return token

    def after_cancel(self, token):
        del self.timers[token]

    def run_next_timer(self):
        token = next(iter(self.timers))
        _delay, callback = self.timers.pop(token)
        callback()

    def destroy(self):
        super().destroy()
        callback = self.bindings.get("<Destroy>")
        if callback is not None:
            callback(SimpleNamespace(widget=self))


class FakeToolkit:
    TclError = type("TclError", (Exception,), {})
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

    # OpenAI-Codex_SourceCode01
    def test_database_confirmation_bodies_are_localized_without_reinterpreting_data(self):
        game = "遊戲 {0} — Cancel"
        self.owner._root_display_label = lambda _root: game
        self.owner.messagebox = display_language_ui.localized_dialogs(self.owner.messagebox)
        label = "Label {1} — 測試"
        self.panel.document = store.insert_record(
            self.panel.document, label=label, kind="manual", payload={"value": 0},
        )
        self.panel.refresh_rows()
        row = self.panel.document.rows[0]
        self.panel.tree.selection_set(str(row.id))
        source = self.root / "來源{0}.jsonl"
        source.write_bytes(b'{"value":1}\n')
        destination = self.base / "匯出{1}.jsonl"
        self.chosen_source, self.chosen_destination = str(source), str(destination)
        before = self.database_path.read_bytes()
        cases = (
            (
                "zh-HK", "遊戲", "資料庫", "資料列 ID",
                "變更欄位：標籤、類型／分類、資料（JSON）。", "變更欄位：資料 (JSON)",
                "只會變更此遊戲的所選資料庫。",
                f"要移除資料列 ID {row.id}（{label}）嗎？舊資料庫位元組仍可復原。",
                f"預覽：從 {source.name} 新增 1 筆資料列\n至 training.sqlite3。來源不會變更。此操作會記作一個步驟。",
                f"要從 training.sqlite3 匯出 1 筆資料列\n遊戲：{game}\n至以下指定的外部目的地嗎？\n{destination}\n\n不會覆寫現有檔案。",
                "確認資料庫變更", "確認移除資料列", "確認匯入資料庫", "確認匯出資料庫",
            ),
            (
                "zh-TW", "遊戲", "資料庫", "資料列 ID",
                "變更欄位：標籤、類型／類別、資料（JSON）。", "變更欄位：資料 (JSON)",
                "只會變更此遊戲的所選資料庫。",
                f"要移除資料列 ID {row.id}（{label}）嗎？舊資料庫位元組仍可復原。",
                f"預覽：從 {source.name} 新增 1 筆資料列\n至 training.sqlite3。來源不會變更。此操作會記為一個步驟。",
                f"要從 training.sqlite3 匯出 1 筆資料列\n遊戲：{game}\n至以下指定的外部目的地嗎？\n{destination}\n\n不會覆寫現有檔案。",
                "確認資料庫變更", "確認移除資料列", "確認匯入資料庫", "確認匯出資料庫",
            ),
            (
                "zh-CN", "游戏", "数据库", "数据行 ID",
                "更改字段：标签、类型／类别、数据（JSON）。", "更改字段：数据 (JSON)",
                "只会更改此游戏的所选数据库。",
                f"要移除数据行 ID {row.id}（{label}）吗？旧数据库字节仍可恢复。",
                f"预览：从 {source.name} 添加 1 行数据\n至 training.sqlite3。来源不会更改。此操作会记录为一个步骤。",
                f"要从 training.sqlite3 导出 1 行数据\n游戏：{game}\n至以下指定的外部目标位置吗？\n{destination}\n\n不会覆盖现有文件。",
                "确认数据库更改", "确认移除数据行", "确认导入数据库", "确认导出数据库",
            ),
        )
        for (code, game_caption, database_caption, row_caption, add, edit, scope, remove,
             import_body, export_body, change_title, remove_title, import_title, export_title) in cases:
            with self.subTest(code=code), patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code):
                calls = []

                def decline(title, message, **options):
                    calls.append((title, message, options.get("default")))
                    return False

                self.confirmation = decline
                for edit_existing in (False, True):
                    start = len(FakeButton.instances)
                    (self.panel.edit_row if edit_existing else self.panel.add_row)()
                    fields = self.panel._row_dialog.children
                    if not edit_existing:
                        fields["row_label"].insert(0, "draft")
                        fields["row_kind"].insert(0, "manual")
                    payload = fields["row_payload"]
                    payload.delete("1.0", "end")
                    payload.insert("1.0", '{"value":1}')
                    save = next(button for button in FakeButton.instances[start:]
                                if button.text == "Confirm and save")
                    save.invoke()
                    self.assertIsNotNone(self.panel._row_dialog)
                    self.panel._dismiss_row_form()

                self.panel.delete_row()
                self.panel.import_json()
                self.panel.export_jsonl()
                header = f"{game_caption}：{game}\n{database_caption}：training.sqlite3\n"
                self.assertEqual(calls, [
                    (change_title, f"{header}{add}\n\n{scope}", None),
                    (change_title, f"{header}{row_caption}：{row.id}\n{edit}\n\n{scope}", None),
                    (remove_title, header + remove, "no"),
                    (import_title, import_body, None),
                    (export_title, export_body, None),
                ])
                self.assertEqual(self.database_path.read_bytes(), before)
                self.assertEqual(self.steps, [])
                self.assertFalse(destination.exists())

    def test_sqlite_draft_reports_known_size_and_depth_limits_before_confirmation(self):
        with patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "zh-HK"):
            self.panel.add_row()
            dialog = self.panel._row_dialog
            fields = dialog.children
            fields["row_label"].insert(0, "draft")
            fields["row_kind"].insert(0, "manual")
            payload = fields["row_payload"]
            confirm = next(button for button in FakeButton.instances if button.text == "Confirm and save")
            self.confirmation = lambda *_args, **_kwargs: self.fail("Invalid data reached confirmation")
            deep_payload = "[" * 65 + "0" + "]" * 65
            payload.delete("1.0", "end")
            payload.insert("1.0", deep_payload)
            confirm.invoke()
            self.assertEqual(fields["row_form_status"].options["text"],
                             "JSON 資料超過 64 層的巢狀上限。草稿仍保持開啟。")
            self.assertEqual(payload.get(), deep_payload)

            payload.delete("1.0", "end")
            payload.insert("1.0", '{"value":0}')
            with patch.object(store, "MAX_DATABASE_BYTES", 4):
                confirm.invoke()
            self.assertEqual(fields["row_form_status"].options["text"],
                             "JSON 資料超過資料庫的 4 MiB 大小上限。草稿仍保持開啟。")
            self.assertEqual(payload.get(), '{"value":0}')
            self.assertFalse(dialog.destroyed)
            self.assertEqual(self.steps, [])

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

    # OpenAI-Codex_SourceCode04
    def test_all_row_form_close_controls_default_to_keep_editing(self):
        for route in ("Cancel", "Escape", "WM_DELETE_WINDOW"):
            with self.subTest(route=route):
                self.panel.add_row()
                dialog = self.panel._row_dialog
                fields = dialog.children
                fields["row_label"].insert(0, "local draft")
                cancel = next(button for button in reversed(FakeButton.instances)
                              if button.text == "Cancel")
                controls = {
                    "Cancel": cancel.invoke,
                    "Escape": lambda: dialog.bindings["<Escape>"](SimpleNamespace(widget=dialog)),
                    "WM_DELETE_WINDOW": dialog.protocols["WM_DELETE_WINDOW"],
                }
                defaults = []

                def reject(*_args, **kwargs):
                    defaults.append(kwargs["default"])
                    self.assertIs(kwargs["parent"], dialog)
                    return False

                self.confirmation = reject
                controls[route]()
                self.assertEqual(defaults, ["no"])
                self.assertIs(self.panel._row_dialog, dialog)
                self.assertFalse(dialog.destroyed)
                self.assertEqual(fields["row_label"].get(), "local draft")

                self.confirmation = lambda *_args, **_kwargs: True
                controls[route]()
                self.assertTrue(dialog.destroyed)
                self.assertIsNone(self.panel._row_dialog)
                self.assertEqual(store.open_database(self.root, self.database_path).rows, ())
                self.assertEqual(self.steps, [])

    def test_sqlite_unsaved_indicator_tracks_all_fields_and_clears_without_losing_status(self):
        self.panel.add_row()
        dialog = self.panel._row_dialog
        fields = dialog.children
        indicator = fields["row_dirty_status"]
        status = fields["row_form_status"]
        payload = fields["row_payload"]
        read_payload = Mock(wraps=payload.get)
        payload.get = read_payload
        self.assertEqual(indicator.options["text"], "")

        fields["row_label"].insert(0, "changed")
        fields["row_kind"].insert(0, "kind")
        self.assertEqual(len(dialog.timers), 1)
        read_payload.assert_not_called()
        dialog.run_next_timer()
        read_payload.assert_not_called()
        fields["row_label"].options["textvariable"].set("")
        with patch.object(workspace_ui.language, "current", return_value="en-US"):
            next(button for button in reversed(FakeButton.instances)
                 if button.text == "Confirm and save").invoke()
        message = status.options["text"]
        self.assertTrue(message.startswith("Enter a label with 1 to "), message)
        for code, expected in {
            "en-US": "Unsaved row changes", "en-GB": "Unsaved row changes",
            "zh-HK": "資料列有未儲存的變更", "zh-TW": "資料列有未儲存的變更",
            "zh-CN": "数据行有未保存的更改",
        }.items():
            with self.subTest(code=code):
                indicator._shadowplayer_refresh_choice_labels(code)
                self.assertEqual(indicator.options["text"], expected)
                self.assertEqual(status.options["text"], message)

        fields["row_label"].options["textvariable"].set("")
        fields["row_kind"].options["textvariable"].set("")
        dialog.run_next_timer()
        self.assertEqual(indicator.options["text"], "")

        read_payload.reset_mock()
        for token in ("x", "y", "z"):
            payload.insert("end", token)
        self.assertEqual(len(dialog.timers), 1)
        self.assertGreater(next(iter(dialog.timers.values()))[0], 0)
        read_payload.assert_not_called()
        dialog.run_next_timer()
        read_payload.assert_not_called()
        self.assertTrue(indicator.options["text"])

        payload.delete("1.0", "end")
        payload.insert("1.0", "[]")  # Same end index as the original payload, different content.
        dialog.run_next_timer()
        read_payload.assert_called_once_with("1.0", "end-1c")
        self.assertTrue(indicator.options["text"])
        payload.delete("1.0", "end")
        payload.insert("1.0", "{}")
        dialog.run_next_timer()
        self.assertEqual(indicator.options["text"], "")

        fields["row_kind"].insert(0, "a queued edit")
        self.assertEqual(len(dialog.timers), 1)
        self.panel._dismiss_row_form()
        self.assertEqual(dialog.timers, {})
        for field in ("row_label", "row_kind"):
            self.assertEqual(fields[field].options["textvariable"].traces, {})

    def _workspace_with_close_drafts(self, count=1):
        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.tk = FakeToolkit
        panel.shell = FakeWidget()
        panel._parent = lambda: panel.shell
        panel._confirming_pending_changes = False
        panel.database_panels = self.owner.database_panels
        panel.documents = {}
        panel.states_by_tab = {}
        self.owner.editor_tabs = FakeNotebook()
        panel.editor_tabs = self.owner.editor_tabs
        panel.editor_tabs.add(self.panel.frame)
        panel.roots = [self.root]
        panel.active_root = self.root
        panel.selected_views_for_test = ()
        panel._selected_views = lambda: panel.selected_views_for_test
        panel._current_state = lambda: panel.states_by_tab.get(panel.editor_tabs.select())
        panel._key = Path
        panel._register_current_root = self.owner._register_current_root
        panel._show_empty_editor = lambda: None
        panel.refresh_tree = lambda **_kwargs: None
        panel.status_var = FakeVariable()
        panel.path_var = FakeVariable()
        panel.game_ids_by_root = {self.root: "game"}
        panel.step_views = {}
        panel.step_history = None
        panel.checked_paths = set()
        panel._record_paths_step = lambda *_args, **_kwargs: None
        panel._record_draft_step = lambda _state: None
        panel._update_controls = lambda: None
        panel._record_step = lambda *args, **kwargs: self.steps.append((args, kwargs))
        panel.messagebox = SimpleNamespace()
        for index in range(count):
            self._add_close_test_draft(panel, self.root, f"example-{index}.json",
                                       f'{{"value": {index + 1}}}')
        self.owner.editor_tabs.select(self.panel.tab)
        self.panel.add_row()
        dialog = self.panel._row_dialog
        dialog.children["row_kind"].insert(0, "draft type")
        self.confirmation = lambda *_args, **_kwargs: True
        return panel, dialog

    @staticmethod
    def _add_close_test_draft(panel, root, name, draft):
        path = root / name
        path.write_text("{}", encoding="utf-8")
        editor = FakeText()
        editor.insert("1.0", draft)
        panel.editor_tabs.add(editor)
        state = {
            "document": workspace.open_document(root, path),
            "editor": editor, "frame": editor, "validation": FakeVariable(), "tab": str(editor), "dirty": True,
        }
        panel.documents[path] = state
        panel.states_by_tab[state["tab"]] = state
        return path, state

    def test_pending_close_keeps_mixed_drafts_when_the_caller_does_not_destroy_the_window(self):
        panel, dialog = self._workspace_with_close_drafts()
        self._add_close_test_draft(panel, self.root, "extra.jsonl", '{"draft":true}\n')
        panel.editor_tabs.select(self.panel.tab)
        database_bytes = self.database_path.read_bytes()
        files = {path: (path.read_bytes(), state["editor"].get())
                 for path, state in panel.documents.items()}
        row_draft = self.panel._row_form_snapshot()
        prompts = []

        def approve_row(title, _message, *, parent, default):
            self.assertIs(parent, dialog)
            prompts.append((title, default))
            return True

        def discard_text(title, _message, *, parent, default):
            self.assertIs(parent, panel.shell)
            prompts.append((title, default))
            self.assertFalse(panel.confirm_pending_close())
            return False

        self.confirmation = approve_row
        panel.messagebox.askyesnocancel = discard_text
        self.assertTrue(panel.confirm_pending_close())
        self.assertEqual(prompts, [("Discard unsaved row changes?", "no"),
                                  ("Unsaved learning data", "cancel")])
        self.assertFalse(dialog.destroyed)
        self.assertEqual(self.panel._row_form_snapshot(), row_draft)
        self.assertEqual(self.database_path.read_bytes(), database_bytes)
        for path, (original, draft) in files.items():
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(panel.documents[path]["editor"].get(), draft)
            self.assertTrue(panel._is_dirty(panel.documents[path]))
        self.assertEqual(self.steps, [])

        # A later navigation must ask again. The close approval was never consumed.
        self.confirmation = lambda *_args, **_kwargs: False
        self.assertFalse(panel.confirm_pending_changes())
        self.assertFalse(dialog.destroyed)
        self.assertEqual(self.steps, [])

    def test_pending_close_rejects_cancel_and_drafts_or_selection_changed_during_approval(self):
        for outcome in ("cancel", "changed_text", "changed_row", "changed_tab"):
            with self.subTest(outcome=outcome):
                panel, dialog = self._workspace_with_close_drafts()
                path, state = next(iter(panel.documents.items()))
                database_bytes = self.database_path.read_bytes()

                def reply(*_args, **_kwargs):
                    if outcome == "changed_text":
                        state["editor"].insert("end", " ")
                    elif outcome == "changed_row":
                        dialog.children["row_kind"].insert(0, "fresh draft")
                    elif outcome == "changed_tab":
                        panel.editor_tabs.select(state["tab"])
                    return None if outcome == "cancel" else False

                panel.messagebox.askyesnocancel = reply
                self.assertFalse(panel.confirm_pending_close())
                self.assertFalse(dialog.destroyed)
                self.assertIs(self.panel._row_dialog, dialog)
                self.assertEqual(dialog.children["row_kind"].get(),
                                 "fresh draft" if outcome == "changed_row" else "draft type")
                self.assertEqual(state["editor"].get(),
                                 '{"value": 1} ' if outcome == "changed_text" else '{"value": 1}')
                self.assertEqual(path.read_bytes(), b"{}")
                self.assertEqual(self.database_path.read_bytes(), database_bytes)
                self.assertEqual(self.steps, [])
                self.panel._dismiss_row_form()

    def test_pending_close_saves_approved_text_but_keeps_the_sqlite_draft_open(self):
        panel, dialog = self._workspace_with_close_drafts()
        path, state = next(iter(panel.documents.items()))
        database_bytes = self.database_path.read_bytes()
        panel.messagebox.askyesnocancel = lambda *_args, **_kwargs: True
        self.assertTrue(panel.confirm_pending_close())
        self.assertEqual(path.read_bytes(), b'{"value": 1}')
        self.assertFalse(panel._is_dirty(state))
        self.assertIs(self.panel._row_dialog, dialog)
        self.assertFalse(dialog.destroyed)
        self.assertEqual(dialog.children["row_kind"].get(), "draft type")
        self.assertEqual(self.database_path.read_bytes(), database_bytes)
        self.assertEqual([args[0] for args, _ in self.steps], ["save_text"])

    def test_workspace_close_respects_sqlite_guard_and_defers_discard_until_text_approval(self):
        panel, dialog = self._workspace_with_close_drafts()
        path, state = next(iter(panel.documents.items()))

        def unexpected_text_prompt(*_args, **_kwargs):
            self.fail("Text guard ran after SQLite veto")

        panel.messagebox.askyesnocancel = unexpected_text_prompt
        self.confirmation = lambda *_args, **_kwargs: None
        self.assertFalse(panel.confirm_pending_changes())
        self.assertFalse(dialog.destroyed)
        self.confirmation = lambda *_args, **_kwargs: True

        prompts = []

        def text_answer(title, _message, *, parent, default):
            self.assertIs(parent, panel.shell)
            prompts.append((title, default))
            return None if len(prompts) == 1 else False

        panel.messagebox.askyesnocancel = text_answer
        self.assertFalse(panel.confirm_pending_changes())
        self.assertEqual(dialog.children["row_kind"].get(), "draft type")
        self.assertEqual(state["editor"].get(), '{"value": 1}')
        self.assertTrue(panel.confirm_pending_changes())
        self.assertEqual(prompts, [("Unsaved learning data", "cancel")] * 2)
        self.assertTrue(dialog.destroyed)
        self.assertIsNone(self.panel._row_dialog)
        self.assertEqual(state["editor"].get(), "{}")
        self.assertEqual(path.read_bytes(), b"{}")
        self.assertEqual(self.steps, [])

    def test_workspace_close_rejects_draft_changes_during_the_second_prompt(self):
        for change in ("row_fields", "row_form", "database_panel", "text_fields", "text_document"):
            with self.subTest(change=change):
                panel, dialog = self._workspace_with_close_drafts()
                key = self.owner._key(self.database_path)
                path, state = next(iter(panel.documents.items()))
                sqlite_bytes = self.database_path.read_bytes()

                def change_draft(*_args, **_kwargs):
                    if change == "row_fields":
                        dialog.children["row_kind"].insert(0, "draft type changed")
                    elif change == "row_form":
                        self.panel._dismiss_row_form()
                        self.panel.add_row()
                        self.panel._row_dialog.children["row_kind"].insert(0, "draft type")
                    elif change == "database_panel":
                        replacement = database_ui.LearningDatabaseEditor(
                            self.owner, self.root, self.database_path, self.document,
                            lambda *args: self.steps.append(args),
                        )
                        panel.database_panels[key] = replacement
                        replacement.add_row()
                        replacement._row_dialog.children["row_kind"].insert(0, "new panel draft")
                        panel.editor_tabs.select(self.panel.tab)
                    elif change == "text_fields":
                        state["editor"].insert("end", " ")
                    else:
                        panel.documents[path] = dict(state)
                    return change == "text_fields"  # Test both Save and Discard as stale answers.

                panel.messagebox.askyesnocancel = change_draft
                try:
                    self.assertFalse(panel.confirm_pending_changes())
                    self.assertFalse(panel._confirming_pending_changes)
                    self.assertEqual(panel.status_var.get(),
                                     "Drafts changed during confirmation. Review them and try again.")
                    active = panel.database_panels[key]
                    self.assertFalse(active._row_dialog.destroyed)
                    expected_kind = {
                        "row_fields": "draft type changed",
                        "database_panel": "new panel draft",
                    }.get(change, "draft type")
                    self.assertEqual(active._row_dialog.children["row_kind"].get(), expected_kind)
                    self.assertEqual(self.database_path.read_bytes(), sqlite_bytes)
                    self.assertEqual(path.read_bytes(), b"{}")
                    suffix = " " if change == "text_fields" else ""
                    self.assertEqual(panel.documents[path]["editor"].get(), '{"value": 1}' + suffix)
                    self.assertEqual(self.steps, [])
                finally:
                    active = panel.database_panels[key]
                    active._dismiss_row_form()
                    if active is not self.panel:
                        self.owner.editor_tabs.forget(active.tab)
                        self.panel._dismiss_row_form()
                        panel.database_panels[key] = self.panel

    def test_workspace_close_detects_text_change_during_sqlite_confirmation(self):
        panel, dialog = self._workspace_with_close_drafts()
        path, state = next(iter(panel.documents.items()))

        def update_while_confirming(*_args, **_kwargs):
            state["editor"].insert("end", " ")
            return True

        def unexpected_text_prompt(*_args, **_kwargs):
            self.fail("Text confirmation ran after its draft changed")

        self.confirmation = update_while_confirming
        panel.messagebox.askyesnocancel = unexpected_text_prompt
        self.assertFalse(panel.confirm_pending_changes())
        self.assertFalse(dialog.destroyed)
        self.assertEqual(state["editor"].get(), '{"value": 1} ')
        self.assertEqual(path.read_bytes(), b"{}")

    def test_workspace_close_rejects_reentry_and_saves_the_approved_text_group(self):
        panel, dialog = self._workspace_with_close_drafts(count=2)
        observed = []

        def approve(title, *_args, **kwargs):
            observed.append((title, kwargs["default"]))
            self.assertFalse(panel.confirm_pending_changes())
            self.assertFalse(dialog.destroyed)
            return True

        self.confirmation = approve
        panel.messagebox.askyesnocancel = approve
        self.assertTrue(panel.confirm_pending_changes())
        self.assertEqual(observed, [("Discard unsaved row changes?", "no"),
                                    ("Unsaved learning data", "cancel")])
        self.assertTrue(dialog.destroyed)
        self.assertIsNone(self.panel._row_dialog)
        self.assertFalse(panel._confirming_pending_changes)
        for index, (path, state) in enumerate(panel.documents.items(), start=1):
            self.assertEqual(path.read_text(encoding="utf-8"), f'{{"value": {index}}}')
            self.assertEqual(state["document"].text, state["editor"].get())
            self.assertFalse(state["dirty"])
        self.assertEqual([args[0] for args, _ in self.steps], ["save_text", "save_text"])
        self.assertEqual(store.open_database(self.root, self.database_path).rows, ())

    def test_workspace_close_stops_a_partial_save_and_keeps_other_drafts(self):
        for failure in ("save_error", "changed_later_draft"):
            with self.subTest(failure=failure):
                panel, dialog = self._workspace_with_close_drafts(count=2)
                (first, _), (second, second_state) = panel.documents.items()
                panel.messagebox.askyesnocancel = lambda *_args, **_kwargs: True
                save_document = workspace.save_document

                def save_or_interrupt(root, document, text):
                    if document.path == second:
                        raise OSError("synthetic save failure")
                    saved = save_document(root, document, text)
                    if failure == "changed_later_draft":
                        second_state["editor"].insert("end", " ")
                    return saved

                with patch.object(workspace, "save_document", side_effect=save_or_interrupt) as save:
                    self.assertFalse(panel.confirm_pending_changes())
                self.assertEqual(save.call_count, 2 if failure == "save_error" else 1)
                self.assertEqual(first.read_text(encoding="utf-8"), '{"value": 1}')
                self.assertEqual(second.read_bytes(), b"{}")
                suffix = " " if failure == "changed_later_draft" else ""
                self.assertEqual(second_state["editor"].get(), '{"value": 2}' + suffix)
                self.assertFalse(dialog.destroyed)
                self.assertEqual(dialog.children["row_kind"].get(), "draft type")
                self.assertFalse(panel._confirming_pending_changes)
                self.panel._dismiss_row_form()

    def test_close_root_rechecks_both_confirmations_and_keeps_other_root_drafts(self):
        panel, dialog = self._workspace_with_close_drafts()
        path, state = next(iter(panel.documents.items()))
        other = self.base / "other"
        other.mkdir()
        panel.roots.append(other)
        other_path, other_state = self._add_close_test_draft(panel, other, "other.json", '{"other":1}')
        panel.editor_tabs.select(self.panel.tab)

        def switch_root_then_discard(*_args, **_kwargs):
            panel.close_root()  # A nested close cannot reuse either answer.
            panel.active_root = other
            return False

        panel.messagebox.askyesnocancel = switch_root_then_discard
        panel.close_root()
        self.assertFalse(dialog.destroyed)
        self.assertEqual(panel.roots, [self.root, other])
        self.assertEqual(state["editor"].get(), '{"value": 1}')

        panel.active_root = self.root

        def change_row_draft(*_args, **_kwargs):
            dialog.children["row_kind"].insert(0, "new row draft")
            return True

        panel.messagebox.askyesnocancel = change_row_draft
        panel.close_root()
        self.assertFalse(dialog.destroyed)
        self.assertEqual(dialog.children["row_kind"].get(), "new row draft")
        self.assertEqual(path.read_bytes(), b"{}")

        panel.messagebox.askyesnocancel = lambda *_args, **_kwargs: False
        panel.close_root()
        self.assertTrue(dialog.destroyed)
        self.assertEqual(panel.roots, [other])
        self.assertEqual(set(panel.documents), {other_path})
        self.assertEqual(other_state["editor"].get(), '{"other":1}')
        self.assertEqual(other_path.read_bytes(), b"{}")
        self.assertEqual(path.read_bytes(), b"{}")

    def test_close_tab_rejects_changed_text_and_a_switched_database_tab(self):
        panel, dialog = self._workspace_with_close_drafts()
        path, state = next(iter(panel.documents.items()))
        panel.editor_tabs.select(state["tab"])

        def edit_then_discard(*_args, **_kwargs):
            state["editor"].insert("end", " ")
            return False

        panel.messagebox.askyesnocancel = edit_then_discard
        panel.close_current_tab()
        self.assertIs(panel.documents[path], state)
        self.assertEqual(state["editor"].get(), '{"value": 1} ')
        panel.editor_tabs.select(self.panel.tab)

        def switch_then_discard(*_args, **_kwargs):
            panel.editor_tabs.select(state["tab"])
            return True

        self.confirmation = switch_then_discard
        panel.close_current_tab()
        self.assertFalse(dialog.destroyed)
        self.assertEqual(dialog.children["row_kind"].get(), "draft type")
        self.assertIn(self.panel.tab, panel.editor_tabs.tabs())
        self.assertEqual(path.read_bytes(), b"{}")

        panel.messagebox.askyesnocancel = lambda *_args, **_kwargs: False
        panel.close_current_tab()
        self.assertNotIn(path, panel.documents)
        self.assertFalse(dialog.destroyed)
        self.assertEqual(path.read_bytes(), b"{}")

    def test_recovery_rechecks_the_selected_draft_after_each_confirmation(self):
        for change_stage in ("preview", "final", "text", "selection", "disk"):
            with self.subTest(change_stage=change_stage):
                panel, dialog = self._workspace_with_close_drafts()
                self.panel._dismiss_row_form()
                panel.database_panels.clear()
                path, state = next(iter(panel.documents.items()))
                panel.selected_views_for_test = ((self.root, path, False),)
                confirmations = []

                def confirm_move(*_args, **_kwargs):
                    confirmations.append("preview" if not confirmations else "final")
                    if confirmations[-1] == change_stage:
                        state["editor"].insert("end", " ")
                    return True

                def confirm_text(*_args, **_kwargs):
                    confirmations.append("text")
                    if change_stage == "text":
                        state["editor"].insert("end", " ")
                    elif change_stage == "selection":
                        panel.selected_views_for_test = ()
                    elif change_stage == "disk":
                        path.write_text('{"external":true}', encoding="utf-8")
                    return False

                panel.messagebox = SimpleNamespace(askyesno=confirm_move, askyesnocancel=confirm_text)
                with patch.object(workspace, "trash_entries") as move:
                    panel.delete_selected()
                move.assert_not_called()
                expected = {
                    "preview": ["preview"], "final": ["preview", "final"],
                }.get(change_stage, ["preview", "final", "text"])
                self.assertEqual(confirmations, expected)
                self.assertIs(panel.documents[path], state)
                suffix = " " if change_stage in ("preview", "final", "text") else ""
                self.assertEqual(state["editor"].get(), '{"value": 1}' + suffix)
                self.assertEqual(path.read_text(encoding="utf-8"),
                                 '{"external":true}' if change_stage == "disk" else "{}")
                self.assertFalse(panel._confirming_pending_changes)
                self.assertTrue(dialog.destroyed)
                panel.database_panels[self.owner._key(self.database_path)] = self.panel

    # OpenAI-Codex_SourceCode05
    def _recovery_folder_with_draft(self, name):
        panel, _dialog = self._workspace_with_close_drafts(count=0)
        self.panel._dismiss_row_form()
        folder = self.root / name
        nested = folder / "nested"
        nested.mkdir(parents=True)
        edited, state = self._add_close_test_draft(panel, self.root, f"{name}/edited.json",
                                                   '{"value": 1}')
        closed = nested / "unopened.json"
        closed.write_text("{}", encoding="utf-8")
        panel.selected_views_for_test = ((self.root, folder, True),)
        state["draft_step_before"] = state["document"].text
        panel._record_draft_step = MethodType(workspace_ui.LearningWorkspacePanel._record_draft_step, panel)
        panel._record_paths_step = Mock(
            wraps=MethodType(workspace_ui.LearningWorkspacePanel._record_paths_step, panel),
        )
        return panel, folder, edited, state, closed

    def test_recovery_folder_blocks_unreviewed_descendant_changes_without_saving(self):
        for stage, change in (("preview", "rewrite"), ("final", "add"), ("draft", "remove")):
            with self.subTest(stage=stage, change=change):
                panel, folder, edited, state, closed = self._recovery_folder_with_draft(stage)
                added = closed.parent / "new.json"

                def mutate():
                    if change == "rewrite":
                        closed.write_text('{"external": true}', encoding="utf-8")
                    elif change == "add":
                        added.write_text('{"new": true}', encoding="utf-8")
                    else:
                        closed.unlink()

                confirmations = []

                def confirm_move(*_args, **_kwargs):
                    current = "preview" if not confirmations else "final"
                    confirmations.append(current)
                    if stage == current:
                        mutate()
                    return True

                def confirm_save(*_args, **_kwargs):
                    confirmations.append("draft")
                    if stage == "draft":
                        mutate()
                    return True

                panel.messagebox = SimpleNamespace(askyesno=confirm_move, askyesnocancel=confirm_save)
                with patch.object(workspace, "save_document", wraps=workspace.save_document) as save:
                    panel.delete_selected()
                save.assert_not_called()
                self.assertEqual(confirmations, ["preview", "final", "draft"])
                self.assertTrue(folder.is_dir())
                self.assertEqual(edited.read_bytes(), b"{}")
                self.assertEqual(state["editor"].get(), '{"value": 1}')
                self.assertIs(panel.documents[edited], state)
                if change == "rewrite":
                    self.assertEqual(closed.read_text(encoding="utf-8"), '{"external": true}')
                elif change == "add":
                    self.assertTrue(added.is_file())
                else:
                    self.assertFalse(closed.exists())
                self.assertFalse(workspace.has_recoverable_deletions(self.root))
                panel._record_paths_step.assert_not_called()
                self.assertEqual(self.steps, [])

    def test_recovery_folder_allows_an_explicit_save_and_its_backup(self):
        panel, folder, edited, state, closed = self._recovery_folder_with_draft("save")
        panel.messagebox = SimpleNamespace(
            askyesno=lambda *_args, **_kwargs: True,
            askyesnocancel=lambda *_args, **_kwargs: True,
        )
        panel.delete_selected()

        self.assertFalse(folder.exists())
        self.assertNotIn(edited, panel.documents)
        panel._record_paths_step.assert_called_once()
        self.assertEqual([args[0] for args, _ in self.steps],
                         ["edit_draft", "save_text", "move_to_recovery"])
        backup = state["document"].backup_path
        self.assertEqual(backup.read_bytes(), b"{}")
        self.assertEqual(backup.parent, self.root / ".shadowplayer-backups")
        workspace.undo_last_delete(self.root)
        self.assertEqual(edited.read_text(encoding="utf-8"), '{"value": 1}')
        self.assertEqual(closed.read_bytes(), b"{}")

    def test_recovery_folder_cancel_keeps_the_draft_and_saved_files(self):
        panel, folder, edited, state, closed = self._recovery_folder_with_draft("cancel")
        panel.messagebox = SimpleNamespace(
            askyesno=lambda *_args, **_kwargs: True,
            askyesnocancel=lambda *_args, **_kwargs: None,
        )
        panel.delete_selected()
        self.assertTrue(folder.is_dir())
        self.assertEqual(edited.read_bytes(), b"{}")
        self.assertEqual(closed.read_bytes(), b"{}")
        self.assertEqual(state["editor"].get(), '{"value": 1}')
        self.assertIs(panel.documents[edited], state)
        self.assertFalse(workspace.has_recoverable_deletions(self.root))
        panel._record_paths_step.assert_not_called()
        self.assertEqual(self.steps, [])

    def test_recovery_folder_rechecks_unchanged_siblings_after_saving(self):
        panel, folder, edited, state, closed = self._recovery_folder_with_draft("late")
        panel.messagebox = SimpleNamespace(
            askyesno=lambda *_args, **_kwargs: True,
            askyesnocancel=lambda *_args, **_kwargs: True,
        )
        original_save = workspace.save_document

        def save_and_modify_sibling(*args):
            saved = original_save(*args)
            closed.write_text('{"external": true}', encoding="utf-8")
            return saved

        with patch.object(workspace, "save_document", side_effect=save_and_modify_sibling):
            panel.delete_selected()

        self.assertTrue(folder.is_dir())
        self.assertEqual(edited.read_text(encoding="utf-8"), '{"value": 1}')
        self.assertEqual(closed.read_text(encoding="utf-8"), '{"external": true}')
        self.assertEqual(state["editor"].get(), '{"value": 1}')
        self.assertIs(panel.documents[edited], state)
        self.assertFalse(workspace.has_recoverable_deletions(self.root))
        panel._record_paths_step.assert_not_called()
        self.assertEqual([args[0] for args, _ in self.steps], ["edit_draft", "save_text"])

    def test_recovery_failed_save_keeps_only_the_edit_step_and_leaves_the_draft_open(self):
        panel, folder, edited, state, _closed = self._recovery_folder_with_draft("failed-save")
        panel.messagebox = SimpleNamespace(
            askyesno=lambda *_args, **_kwargs: True,
            askyesnocancel=lambda *_args, **_kwargs: True,
        )
        with (
            patch.object(workspace, "save_document", side_effect=OSError("synthetic save failure")),
            patch.object(workspace, "trash_entries") as move,
        ):
            panel.delete_selected()

        move.assert_not_called()
        self.assertTrue(folder.is_dir())
        self.assertEqual(edited.read_bytes(), b"{}")
        self.assertEqual(state["editor"].get(), '{"value": 1}')
        self.assertIs(panel.documents[edited], state)
        panel._record_paths_step.assert_not_called()
        self.assertEqual([args[0] for args, _ in self.steps], ["edit_draft"])

    def test_recovery_without_a_change_records_no_step_when_the_move_fails(self):
        panel, folder, edited, state, _closed = self._recovery_folder_with_draft("unchanged")
        state["editor"].delete("1.0", "end")
        state["editor"].insert("1.0", state["document"].text)
        confirm_save = Mock()
        panel.messagebox = SimpleNamespace(
            askyesno=lambda *_args, **_kwargs: True,
            askyesnocancel=confirm_save,
        )
        with (
            patch.object(workspace, "save_document") as save,
            patch.object(workspace, "trash_entries", side_effect=OSError("synthetic move failure")) as move,
        ):
            panel.delete_selected()

        confirm_save.assert_not_called()
        save.assert_not_called()
        move.assert_called_once()
        self.assertTrue(folder.is_dir())
        self.assertEqual(edited.read_bytes(), b"{}")
        self.assertIs(panel.documents[edited], state)
        panel._record_paths_step.assert_not_called()
        self.assertEqual(self.steps, [])

    def test_recovery_discards_only_after_a_successful_move(self):
        panel, _dialog = self._workspace_with_close_drafts()
        self.panel._dismiss_row_form()
        # The separately opened database stays outside the selected file's operation.
        path, state = next(iter(panel.documents.items()))
        panel.selected_views_for_test = ((self.root, path, False),)
        panel.messagebox = SimpleNamespace(
            askyesno=lambda *_args, **_kwargs: True,
            askyesnocancel=lambda *_args, **_kwargs: False,
        )
        with patch.object(workspace, "trash_entries", side_effect=OSError("synthetic move failure")):
            panel.delete_selected()
        self.assertEqual(state["editor"].get(), '{"value": 1}')
        self.assertIs(panel.documents[path], state)
        self.assertEqual(path.read_bytes(), b"{}")
        panel.delete_selected()
        self.assertNotIn(path, panel.documents)
        self.assertFalse(path.exists())
        self.assertIs(panel.database_panels[self.owner._key(self.database_path)], self.panel)
        workspace.undo_last_delete(self.root)
        self.assertEqual(path.read_bytes(), b"{}")

    def test_invalid_or_failed_sqlite_save_reports_fixed_inline_text_and_keeps_draft(self):
        self.panel.add_row()
        dialog = self.panel._row_dialog
        fields = dialog.children
        fields["row_label"].insert(0, "row")
        fields["row_kind"].insert(0, "manual")
        payload = fields["row_payload"]
        payload.delete("1.0", "end")
        private_text = "synthetic-private-input"
        payload.insert("1.0", private_text)
        save = next(button for button in FakeButton.instances if button.text == "Confirm and save")
        self.confirmation = lambda *_args, **_kwargs: self.fail("Invalid data reached confirmation")
        save.invoke()
        status = fields["row_form_status"]
        self.assertIn("Enter valid JSON data", status.options["text"])
        self.assertNotIn(private_text, status.options["text"])
        self.assertEqual(payload.get(), private_text)
        self.assertFalse(dialog.destroyed)

        payload.delete("1.0", "end")
        payload.insert("1.0", '{"score": 1}')
        self.confirmation = lambda *_args, **_kwargs: True
        with patch.object(store, "insert_record", side_effect=OSError(private_text)):
            save.invoke()
        self.assertEqual(status.options["text"],
                         "The database row could not be saved. Your draft is still open.")
        self.assertNotIn(private_text, self.panel.status_var.get())
        self.assertEqual(payload.get(), '{"score": 1}')
        self.assertFalse(dialog.destroyed)
        self.assertEqual(store.open_database(self.root, self.database_path).rows, ())
        self.assertEqual(self.steps, [])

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
        owner = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        owner.__dict__.update(
            tk=FakeToolkit,
            shell=FakeWidget(),
            editor_tabs=FakeNotebook(),
            active_root=deleted_root,
            _confirming_pending_changes=False,
            _selected_views=lambda: (),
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
            _close_state_now=lambda _state: None,
            _key=lambda path: str(Path(path)),
            _refresh_root_labels=lambda: None,
            _set_active_root=lambda root: setattr(owner, "active_root", root),
            refresh_tree=lambda **_kwargs: None,
            _set_status=lambda _text: None,
        )
        owner.close_root()
        self.assertEqual(closed_ids, [cached_id])
        self.assertEqual(owner.roots, [live_root])
        self.assertEqual(owner.active_root, live_root)
        self.assertEqual(
            owner.checked_paths,
            {(os.path.normcase(str(live_root)), "y")},
        )


class WorkspaceDraftStatusTests(unittest.TestCase):
    def _text_panel(self, document, buffer):
        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.editor_tabs = FakeNotebook()
        panel.roots = [document.root]
        panel.status_var = FakeVariable()
        panel._record_draft_step = lambda *_args, **_kwargs: None
        panel._update_controls = lambda: None
        editor = FakeText()
        editor.insert("1.0", buffer)
        state = {"document": document, "editor": editor, "validation": FakeVariable(),
                 "tab": ".", "dirty": False}
        panel._current_state = lambda: state
        return panel, state, editor

    def test_unsaved_dialog_localizes_the_complete_decision_in_each_chinese_locale(self):
        calls = []

        def cancel(title, message, **options):
            calls.append((title, message, options["default"]))
            return None

        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.messagebox = display_language_ui.localized_dialogs(SimpleNamespace(askyesnocancel=cancel))
        panel._parent = FakeWidget
        cases = (
            ("zh-HK", "未儲存的學習資料",
             "要關閉此編輯器分頁嗎？\n\n是：儲存全部 2 個已編輯檔案。\n否：捨棄未儲存文字並繼續。\n取消：繼續編輯。"),
            ("zh-TW", "未儲存的學習資料",
             "要關閉此編輯器分頁嗎？\n\n是：儲存全部 2 個已編輯的檔案。\n否：捨棄未儲存的文字並繼續。\n取消：繼續編輯。"),
            ("zh-CN", "未保存的学习数据",
             "要关闭此编辑器标签页吗？\n\n是：保存全部 2 个已编辑文件。\n否：放弃未保存的文本并继续。\n取消：继续编辑。"),
        )
        for code, title, body in cases:
            with self.subTest(code=code), patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code):
                self.assertIsNone(panel._ask_unsaved(2, "Close this editor tab?"))
                self.assertEqual(calls.pop(), (title, body, "cancel"))

    # OpenAI-Codex_SourceCode01
    def _reload_text_panel(self, path, buffer):
        path.write_bytes(b"{}")
        panel, state, editor = self._text_panel(workspace.open_document(path.parent, path), buffer)
        panel.tk = FakeToolkit
        panel.shell = FakeWidget()
        panel._parent = lambda: panel.shell
        panel._confirming_pending_changes = False
        panel.active_root = path.parent
        panel._selected_views = lambda: ()
        panel.documents = {path: state}
        panel.database_panels = {}
        state["tab"] = str(editor)
        panel.states_by_tab = {state["tab"]: state}
        panel.editor_tabs.add(editor)
        del panel._current_state
        panel.step_history = None
        panel._record_draft_step = Mock()
        panel._record_step = Mock()
        panel.messagebox = SimpleNamespace(askyesnocancel=Mock())
        panel._sync_dirty(state)
        return panel, state, editor

    def test_reload_rejects_confirmation_after_edit_tab_switch_or_document_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            for change in ("edit", "tab", "document"):
                with self.subTest(change=change):
                    path = Path(directory).resolve() / f"{change}.json"
                    panel, state, editor = self._reload_text_panel(path, '{"draft":1}')
                    original = state["document"]
                    replacement = workspace.open_document(path.parent, path)
                    other_tab = FakeWidget()
                    panel.editor_tabs.add(other_tab)
                    panel.editor_tabs.select(state["tab"])

                    def interrupt(*_args, **_kwargs):
                        if change == "edit":
                            editor.insert("end", " ")
                            return False
                        if change == "tab":
                            panel.editor_tabs.select(other_tab)
                            return True
                        state["document"] = replacement
                        return False

                    panel.messagebox.askyesnocancel.side_effect = interrupt
                    with patch.object(workspace, "open_document") as read, patch.object(workspace, "save_document") as save:
                        self.assertFalse(panel.reload_current())
                    read.assert_not_called()
                    save.assert_not_called()
                    panel._record_draft_step.assert_not_called()
                    panel._record_step.assert_not_called()
                    self.assertIs(state["document"], replacement if change == "document" else original)
                    self.assertEqual(editor.get(), '{"draft":1}' + (" " if change == "edit" else ""))
                    self.assertEqual(path.read_bytes(), b"{}")

    def test_reload_keeps_the_draft_on_late_edit_or_read_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            for change in ("late_edit", "read_error"):
                with self.subTest(change=change):
                    path = Path(directory).resolve() / f"{change}.json"
                    panel, state, editor = self._reload_text_panel(path, '{"draft":1}')
                    original = state["document"]
                    panel.messagebox.askyesnocancel.return_value = False
                    actual_read = workspace.open_document

                    def interrupted_read(root, selected):
                        self.assertEqual(editor.get(), '{"draft":1}')
                        if change == "read_error":
                            raise OSError("synthetic private filesystem text")
                        value = actual_read(root, selected)
                        editor.insert("end", " ")
                        return value

                    with patch.object(workspace, "open_document", side_effect=interrupted_read) as read:
                        with patch.object(workspace, "save_document") as save:
                            self.assertFalse(panel.reload_current())
                    read.assert_called_once_with(path.parent, path)
                    save.assert_not_called()
                    panel._record_draft_step.assert_not_called()
                    panel._record_step.assert_not_called()
                    self.assertIs(state["document"], original)
                    self.assertEqual(editor.get(), '{"draft":1}' + (" " if change == "late_edit" else ""))
                    self.assertEqual(editor.undo_baselines, [])
                    self.assertNotIn("synthetic private filesystem text", panel.status_var.get())
                    self.assertEqual(path.read_bytes(), b"{}")

    def test_reload_cancel_and_clean_noop_do_not_write_or_change_history(self):
        with tempfile.TemporaryDirectory() as directory:
            for dirty in (True, False):
                with self.subTest(dirty=dirty):
                    path = Path(directory).resolve() / f"{dirty}.json"
                    contents = '{"draft":1}' if dirty else "{}"
                    panel, state, editor = self._reload_text_panel(path, contents)
                    original = state["document"]
                    state["validated_text"] = contents
                    panel.messagebox.askyesnocancel.return_value = None
                    with patch.object(workspace, "save_document") as save:
                        with patch.object(workspace, "open_document", wraps=workspace.open_document) as read:
                            self.assertIs(panel.reload_current(), not dirty)
                    if dirty:
                        read.assert_not_called()
                        self.assertEqual(panel.messagebox.askyesnocancel.call_args.kwargs["default"], "cancel")
                    else:
                        read.assert_called_once_with(path.parent, path)
                        panel.messagebox.askyesnocancel.assert_not_called()
                    save.assert_not_called()
                    panel._record_draft_step.assert_not_called()
                    panel._record_step.assert_not_called()
                    self.assertIs(state["document"], original)
                    self.assertEqual(state["validated_text"], contents)
                    self.assertEqual(editor.get(), contents)
                    self.assertEqual(editor.undo_baselines, [])
                    self.assertEqual(path.read_bytes(), b"{}")

    def test_reload_applies_only_the_approved_save_or_discard(self):
        with tempfile.TemporaryDirectory() as directory:
            for save_first in (True, False):
                with self.subTest(save_first=save_first):
                    path = Path(directory).resolve() / f"{save_first}.json"
                    panel, state, editor = self._reload_text_panel(path, '{"draft":1}')
                    original = state["document"]
                    disk_text = "{}" if save_first else '{"disk":2}'
                    if not save_first:
                        path.write_text(disk_text, encoding="utf-8")
                    panel.messagebox.askyesnocancel.return_value = save_first
                    actual_read = workspace.open_document
                    expected = '{"draft":1}' if save_first else disk_text
                    observed = []

                    def observe_read(root, selected):
                        observed.append((selected.read_text(encoding="utf-8"), editor.get()))
                        return actual_read(root, selected)

                    with patch.object(workspace, "save_document", wraps=workspace.save_document) as save:
                        with patch.object(workspace, "open_document", side_effect=observe_read):
                            self.assertTrue(panel.reload_current())
                    if save_first:
                        save.assert_called_once_with(path.parent, original, '{"draft":1}')
                        self.assertEqual(state["document"].backup_path.read_bytes(), b"{}")
                        self.assertEqual([call.args[0] for call in panel._record_step.call_args_list], ["save_text"])
                    else:
                        save.assert_not_called()
                        panel._record_step.assert_not_called()
                    self.assertEqual(observed[-1], (expected, '{"draft":1}'))
                    self.assertEqual(path.read_text(encoding="utf-8"), expected)
                    self.assertEqual(state["document"].text, expected)
                    self.assertEqual(editor.get(), expected)
                    self.assertEqual(editor.undo_baselines, [] if save_first else [expected])
                    self.assertFalse(state["dirty"])

    def test_reload_keeps_the_saved_editor_when_disk_changes_after_save(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "example.json"
            panel, state, editor = self._reload_text_panel(path, '{"draft":1}')
            panel.messagebox.askyesnocancel.return_value = True
            actual_save = workspace.save_document

            def save_then_change_disk(*args):
                saved = actual_save(*args)
                path.write_text('{"external":2}', encoding="utf-8")
                return saved

            with patch.object(workspace, "save_document", side_effect=save_then_change_disk):
                self.assertFalse(panel.reload_current())
            self.assertEqual(editor.get(), '{"draft":1}')
            self.assertEqual(state["document"].text, '{"draft":1}')
            self.assertEqual(path.read_bytes(), b'{"external":2}')
            self.assertEqual([call.args[0] for call in panel._record_step.call_args_list], ["save_text"])

    def test_reload_stops_on_save_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "example.json"
            panel, state, editor = self._reload_text_panel(path, '{"draft":1}')
            original = state["document"]
            panel.messagebox.askyesnocancel.return_value = True
            with patch.object(workspace, "save_document", side_effect=OSError("synthetic error")) as save:
                with patch.object(workspace, "open_document") as read:
                    self.assertFalse(panel.reload_current())
            save.assert_called_once_with(path.parent, original, '{"draft":1}')
            read.assert_not_called()
            panel._record_step.assert_not_called()
            self.assertIs(state["document"], original)
            self.assertTrue(state["dirty"])
            self.assertEqual(editor.get(), '{"draft":1}')
            self.assertEqual(editor.undo_baselines, [])
            self.assertEqual(path.read_bytes(), b"{}")

    def test_validation_and_format_errors_are_localized_without_exposing_exception_text(self):
        cases = (
            ("en-US", "Invalid text — line 1, column 2: Invalid JSON syntax",
             "Format was not applied; the editor text is unchanged. "),
            ("en-GB", "Invalid text — line 1, column 2: Invalid JSON syntax",
             "Format was not applied; the editor text is unchanged. "),
            ("zh-HK", "文字格式無效 — 第 1 行，第 2 欄：JSON 語法無效",
             "未套用格式；編輯器文字沒有變更。"),
            ("zh-TW", "文字格式無效 — 第 1 行，第 2 欄：JSON 語法無效",
             "未套用格式；編輯器文字沒有變更。"),
            ("zh-CN", "文本格式无效 — 第 1 行，第 2 列：JSON 语法无效",
             "未应用格式，编辑器文本未更改。"),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "example.json"
            path.write_bytes(b"{}")
            document = workspace.open_document(root, path)
            for code, validation, prefix in cases:
                with self.subTest(code=code), patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code):
                    panel, state, editor = self._text_panel(document, "{")
                    panel.validate_current()
                    self.assertEqual(state["validation"].get(), validation)
                    panel.format_current()
                    if code.startswith("en-"):
                        expected = (
                            "Invalid JSON syntax at line 1, column 2",
                            "JSON nesting exceeds the supported depth of 64 levels.",
                            "The data exceeds the 4 MiB size limit.",
                            "The learning-data operation could not be completed.",
                        )
                    elif code == "zh-CN":
                        expected = (
                            "第 1 行第 2 列的 JSON 语法无效", "JSON 超过支持的 64 层嵌套深度。",
                            "数据超过 4 MiB 大小上限。", "无法完成学习数据操作。",
                        )
                    else:
                        expected = (
                            "第 1 行第 2 欄的 JSON 語法無效", "JSON 超過支援的 64 層巢狀深度。",
                            "資料超過 4 MiB 大小上限。", "無法完成學習資料操作。",
                        )
                    self.assertEqual(panel.status_var.get(), prefix + expected[0])

                    failures = zip((
                        "JSON nesting exceeds the supported depth",
                        "Formatted text exceeds the workspace file size limit",
                        "synthetic private path {0}",
                    ), expected[1:], strict=True)
                    with patch.object(workspace, "MAX_DOCUMENT_JSON_DEPTH", 64, create=True):
                        for failure, expected in failures:
                            with patch.object(workspace, "format_document_text",
                                              side_effect=workspace.WorkspaceError(failure)):
                                panel.format_current()
                            self.assertEqual(panel.status_var.get(), prefix + expected)
                    self.assertEqual(editor.get(), "{")
                    self.assertEqual(path.read_bytes(), b"{}")

    def test_open_invalid_sqlite_localizes_the_upstream_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "bad.sqlite3"
            path.write_bytes(b"not a database")
            panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
            panel._selected_path = lambda: (root, path, False)
            panel._register_current_root = lambda _root: None
            panel.status_var = FakeVariable()
            with patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "zh-TW"):
                panel.open_selected()
            self.assertEqual(panel.status_var.get(), "所選檔案並非 SQLite 資料庫")
            self.assertEqual(path.read_bytes(), b"not a database")

    def test_dirty_json_result_is_invalidated_only_after_a_substantive_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "example.json"
            path.write_text("{}", encoding="utf-8")
            panel, state, editor = self._text_panel(workspace.open_document(root, path), '{"v": 1}')
            panel._sync_dirty(state)
            self.assertTrue(state["dirty"])
            panel.validate_current()
            self.assertEqual(state["validation"].get(), "Valid JSON.")
            panel._sync_dirty(state)
            self.assertEqual(state["validation"].get(), "Valid JSON.")
            editor.delete("1.0", "end")
            editor.insert("1.0", '{"v":')
            panel._sync_dirty(state)
            expected = "Text changed. Validate again to check syntax."
            self.assertTrue(state["dirty"])
            self.assertEqual(state["validation"].get(), expected)
            self.assertEqual(panel.status_var.get(), expected)
            self.assertNotIn("validated_text", state)
            panel.validate_current()
            self.assertIn("Invalid text", state["validation"].get())
            editor.delete("1.0", "end")
            editor.insert("1.0", "{}")
            panel._sync_dirty(state)
            self.assertFalse(state["dirty"])
            self.assertIn("existing recovery history were preserved", state["validation"].get())
            self.assertTrue(panel._save_state(state))
            self.assertIn("existing recovery history were preserved", state["validation"].get())

    def test_unstorable_formatted_json_preserves_the_draft_and_existing_steps(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "example.json"
            original_bytes = b'\xef\xbb\xbf{"v":1}\r\n'
            path.write_bytes(original_bytes)
            document = workspace.open_document(root, path)
            draft = '{"v":2}\n'
            panel, state, editor = self._text_panel(document, draft)
            steps_before = [("existing draft step",)]
            recorded = steps_before.copy()
            panel._record_draft_step = lambda *_args, **_kwargs: recorded.append(("draft",))
            panel._record_step = lambda *args, **_kwargs: recorded.append(args)
            panel._sync_dirty(state)
            state["validated_text"] = draft
            cap = len(workspace.format_document_text(draft, ".json").encode("utf-8"))
            with patch.object(workspace, "MAX_DATA_BYTES", cap):
                panel.format_current()
            self.assertEqual(editor.get(), draft)
            self.assertTrue(state["dirty"])
            self.assertIs(state["document"], document)
            self.assertEqual(state["validated_text"], draft)
            self.assertEqual(path.read_bytes(), original_bytes)
            self.assertEqual(recorded, steps_before)
            self.assertIn("Format was not applied; the editor text is unchanged.", panel.status_var.get())

    def _root_tree_panel(self, root):
        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.roots = [root]
        panel.active_root = root
        panel.tree = FakeTree()
        panel.root_iid_by_path = {}
        panel.path_by_iid = {}
        panel.kind_by_iid = {}
        panel._unavailable_tree_dates = set()
        panel.checked_paths = set()
        panel._unreadable_root_keys = set()
        panel.details_var = FakeVariable()
        panel.query_var = FakeVariable()
        panel.filter_var = FakeVariable("All files")
        panel.sort_var = FakeVariable("Name")
        panel.scope_var = FakeVariable("Current root")
        panel.selection_mode_var = FakeVariable(False)
        panel._update_controls = lambda: None
        return panel

    # OpenAI-Codex_SourceCode02
    def _import_panel(self, root, pause):
        panel = self._root_tree_panel(root)
        panel.tree = FakeImportTree()
        panel.shell = FakeWidget()
        panel.shell.winfo_viewable = panel.shell.winfo_exists
        panel.editor_tabs = FakeNotebook()
        panel.tk = FakeToolkit
        panel._visible_pane = "tree"
        panel._parent = lambda: panel.shell
        panel.status_var = FakeVariable()
        panel.before_file_dialog = pause
        panel._record_paths_step = Mock(return_value=object())
        return panel

    # OpenAI-Codex_SourceCode01: exercise workspace export with the real file plan and a Tk-free dialog.
    def _export_panel(self, root, views, destination):
        code = workspace_ui.language.current()
        workspace_ui.language.select("en-US")
        self.addCleanup(workspace_ui.language.select, code)
        panel = self._import_panel(root, Mock(return_value=True))
        panel._selected_views = Mock(return_value=views)
        panel.documents = {}
        panel.database_panels = {}
        panel.filedialog = SimpleNamespace(
            askdirectory=Mock(return_value=str(destination)),
            asksaveasfilename=Mock(return_value=str(destination)),
        )
        panel._save_state = Mock(side_effect=AssertionError("Export attempted to save a draft"))
        panel._ask_unsaved = Mock(side_effect=AssertionError("Export attempted to resolve a draft"))
        return panel

    def test_workspace_export_entries_copy_saved_bytes_and_preserve_drafts(self):
        from shadowplayer_worker.app import learning_import_ui

        for kind in ("batch", "file", "folder"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                base = Path(directory).resolve()
                root, destination = base / "game", base / "export"
                folder = root / "teaching"
                folder.mkdir(parents=True)
                destination.mkdir()
                source = folder / "data.jsonl"
                saved, draft = b'{"saved":1}\r\n', '{"private_draft":2}\n'
                source.write_bytes(saved)
                if kind == "file":
                    output = destination / "explicit-name.jsonl"
                    views = ((root, source, False),)
                    expected = (output,)
                elif kind == "folder":
                    output = destination
                    views = ((root, folder, True),)
                    expected = (destination / folder.name,)
                else:
                    output = destination
                    second = root / "model.json"
                    second.write_bytes(b"{}")
                    views = ((root, folder, True), (root, second, False))
                    expected = (destination / folder.name, destination / second.name)
                panel = self._export_panel(root, views, output)
                editor = FakeText()
                editor.insert("1.0", draft)
                panel.documents[source] = {"document": workspace.open_document(root, source), "editor": editor}
                unrelated = Mock(side_effect=AssertionError("Unselected SQLite draft was read"))
                panel.database_panels[root / "unselected.sqlite3"] = SimpleNamespace(
                    root=root, path=root / "unselected.sqlite3", has_unsaved_row_draft=unrelated,
                )

                def drive(_parent, **operation):
                    self.assertIs(operation["has_drafts"], True)
                    self.assertIs(operation["preflight"].func, workspace_ui._plan_workspace_export)
                    self.assertIs(operation["commit"].func, workspace_ui._commit_workspace_export)
                    self.assertNotIn(editor, operation["preflight"].args)
                    self.assertNotIn(panel, operation["commit"].args)
                    plan = operation["preflight"]()
                    self.assertEqual(tuple(destination.iterdir()), ())
                    self.assertTrue(operation["confirm_context"](plan))
                    targets = operation["commit"](plan)
                    self.assertEqual(targets, expected)
                    operation["on_committed"](plan, targets)
                    return targets

                actions = {"batch": panel.export_selected, "file": panel.export_file_dialog,
                           "folder": panel.export_folder_dialog}
                with patch.object(learning_import_ui, "run_export_dialog", side_effect=drive):
                    self.assertIs(actions[kind](), True)
                copied = expected[0] if kind == "file" else expected[0] / source.name
                self.assertEqual(copied.read_bytes(), saved)
                self.assertEqual(source.read_bytes(), saved)
                self.assertEqual(editor.get(), draft)
                panel._record_paths_step.assert_called_once()
                args, kwargs = panel._record_paths_step.call_args
                self.assertEqual(args[:2], ("export_items", root))
                self.assertEqual(args[2][0], (views[0][1].relative_to(root).as_posix(), str(expected[0])))
                self.assertEqual(kwargs["count"], len(expected))
                panel._save_state.assert_not_called()
                panel._ask_unsaved.assert_not_called()
                unrelated.assert_not_called()
                self.assertFalse(panel.import_in_progress)
                self.assertFalse(panel.query_var.traces)

    def test_workspace_export_draft_warning_uses_only_selected_sqlite_subtrees(self):
        from shadowplayer_worker.app import learning_import_ui

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root, output = base / "game", base / "export"
            folder = root / "samples"
            folder.mkdir(parents=True)
            output.mkdir()
            (folder / "saved.json").write_bytes(b"{}")
            row_status = Mock(return_value=True)
            unselected = Mock(side_effect=AssertionError("Unselected row form was queried"))
            panel = self._export_panel(root, ((root, folder, True),), output)
            panel.database_panels = {
                folder / "in.sqlite3": SimpleNamespace(
                    root=root, path=folder / "in.sqlite3", has_unsaved_row_draft=row_status,
                ),
                root / "out.sqlite3": SimpleNamespace(
                    root=root, path=root / "out.sqlite3", has_unsaved_row_draft=unselected,
                ),
            }
            with patch.object(learning_import_ui, "run_export_dialog", return_value=None) as run:
                self.assertIs(panel.export_folder_dialog(), False)
            self.assertIs(run.call_args.kwargs["has_drafts"], True)
            row_status.assert_called_once_with()
            unselected.assert_not_called()

            def change_draft(_parent, **operation):
                plan = operation["preflight"]()
                self.assertIs(operation["has_drafts"], True)
                row_status.return_value = False
                operation["confirm_context"](plan)

            with patch.object(learning_import_ui, "run_export_dialog", side_effect=change_draft):
                self.assertFalse(panel.export_folder_dialog())
            self.assertIn("Export draft status changed.", panel.status_var.get())
            unselected.assert_not_called()
            panel._ask_unsaved.assert_not_called()
            panel._record_paths_step.assert_not_called()
            self.assertEqual(tuple(output.iterdir()), ())

    def test_workspace_export_refuses_reentry_stale_scope_and_other_game_targets(self):
        from shadowplayer_worker.app import learning_import_ui

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root, other, output = base / "game", base / "other-game", base / "export"
            for path in (root, other, output):
                path.mkdir()
            source = root / "data.json"
            source.write_bytes(b"{}")
            panel = self._export_panel(root, ((root, source, False),), output)

            def change_context(_parent, **operation):
                self.assertTrue(panel.import_in_progress)
                self.assertFalse(panel.export_selected())
                self.assertFalse(panel.handle_drop((source,)))
                self.assertFalse(panel.confirm_pending_close())
                self.assertTrue(panel._inspection_blocked())
                reviewed = operation["preflight"]()
                panel.active_root = other
                self.assertFalse(operation["current"]())
                with self.assertRaises(workspace.WorkspaceConflict):
                    operation["confirm_context"](reviewed)
                return None

            with patch.object(learning_import_ui, "run_export_dialog", side_effect=change_context) as run:
                self.assertFalse(panel.export_selected())
            run.assert_called_once()
            panel.filedialog.askdirectory.assert_called_once()
            panel._record_paths_step.assert_not_called()
            self.assertEqual(tuple(output.iterdir()), ())
            self.assertFalse(panel.import_in_progress)

            panel.active_root = root
            panel.roots.append(other)
            panel.filedialog.askdirectory.return_value = str(other)
            with patch.object(learning_import_ui, "run_export_dialog",
                              side_effect=lambda _parent, **job: job["preflight"]()):
                self.assertFalse(panel.export_selected())
            self.assertIn("outside all connected game folders", panel.status_var.get())
            self.assertEqual(tuple(other.iterdir()), ())
            self.assertEqual(source.read_bytes(), b"{}")
            panel._record_paths_step.assert_not_called()

            panel.filedialog.askdirectory.reset_mock()
            panel._zip_inspection_busy = Mock(return_value=True)
            self.assertFalse(panel.export_selected())
            panel.filedialog.askdirectory.assert_not_called()
            panel._zip_inspection_busy.return_value = False
            with patch.object(learning_import_ui, "import_in_progress", return_value=True):
                self.assertFalse(panel.export_selected())
            panel.filedialog.askdirectory.assert_not_called()

    def test_workspace_export_keeps_committed_outcome_and_never_repeats_its_step(self):
        from shadowplayer_worker.app import learning_import_ui

        for case in ("Step failed", "lost view", "late warning", "status failed", "rollback incomplete"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                base = Path(directory).resolve()
                root, output = base / "game", base / "export"
                root.mkdir()
                output.mkdir()
                source = root / "data.json"
                source.write_bytes(b"{}")
                panel = self._export_panel(root, ((root, source, False),), output)
                if case == "Step failed":
                    panel._record_paths_step.return_value = None
                if case == "status failed":
                    set_status = panel._set_status

                    def fail_success_only(message):
                        if "Workspace originals were unchanged." in message:
                            raise RuntimeError("synthetic status failure")
                        set_status(message)

                    panel._set_status = fail_success_only

                def drive(_parent, **operation):
                    plan = operation["preflight"]()
                    self.assertTrue(operation["confirm_context"](plan))
                    if case == "rollback incomplete":
                        # Downstream reports residual copies but does not claim a committed export.
                        raise workspace.ExportRollbackIncomplete(output / ".shadowplayer-transfer-synthetic")
                    targets = operation["commit"](plan)
                    if case == "lost view":
                        panel.scope_var.set("All open roots")
                    operation["on_committed"](plan, targets)
                    if case == "late warning":
                        operation["on_committed"](plan, targets)
                    return targets

                with patch.object(learning_import_ui, "run_export_dialog", side_effect=drive):
                    self.assertIs(panel.export_selected(), case != "rollback incomplete")
                self.assertEqual(source.read_bytes(), b"{}")
                if case == "rollback incomplete":
                    panel._record_paths_step.assert_not_called()
                    self.assertIn("rollback was incomplete", panel.status_var.get())
                    self.assertNotIn("copies are saved", panel.status_var.get())
                else:
                    self.assertEqual((output / source.name).read_bytes(), b"{}")
                    self.assertEqual(panel._record_paths_step.call_count, int(case != "lost view"))
                    self.assertIn("The copies are saved.", panel.status_var.get())
                self.assertFalse(panel.import_in_progress)

    @staticmethod
    def _complete_workspace_import(_parent, **operation):
        plan = operation["preflight"]()
        assert operation["confirm_context"](plan) is True
        targets = operation["commit"](plan)
        operation["on_committed"](plan, targets)
        for _ in operation["publish"](operation["scan"]()):
            pass
        return targets

    def test_workspace_file_folder_and_drop_use_one_approved_transaction_each(self):
        from shadowplayer_worker.app import learning_import_ui, locale_import

        for entry in ("files", "folder", "drop"):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as directory:
                base = Path(directory).resolve()
                root = base / "game"
                root.mkdir()
                first = base / "first.json"
                second = base / "second.jsonl"
                first.write_bytes(b'{"one":1}')
                second.write_bytes(b'{"two":2}\n')
                folder = base / "folder"
                folder.mkdir()
                (folder / "child.json").write_bytes(b'{"child":3}')
                paused = Mock(return_value=True)
                panel = self._import_panel(root, paused)
                panel.refresh_tree(select_root=root)
                panel.filedialog = SimpleNamespace(
                    askopenfilenames=Mock(return_value=(str(first), str(second))),
                    askdirectory=Mock(return_value=str(folder)),
                )
                with (
                    patch.object(learning_import_ui, "run_import_dialog",
                                 side_effect=self._complete_workspace_import) as run,
                    patch.object(locale_import, "text", side_effect=lambda key, *args: key.format(*args)),
                    patch.object(workspace, "execute_import_plan", wraps=workspace.execute_import_plan) as commit,
                ):
                    if entry == "files":
                        panel.import_file_dialog()
                        panel.filedialog.askopenfilenames.assert_called_once()
                    elif entry == "folder":
                        panel.import_folder_dialog()
                        panel.filedialog.askdirectory.assert_called_once()
                    else:
                        self.assertIs(panel.handle_drop((first, second)), True)

                paused.assert_called_once()
                run.assert_called_once()
                commit.assert_called_once()
                callbacks = run.call_args.kwargs
                self.assertIs(callbacks["preflight"].func, workspace_ui._plan_workspace_import)
                self.assertIs(callbacks["commit"].func, workspace_ui._commit_workspace_import)
                self.assertIs(callbacks["scan"].func, workspace_ui._scan_workspace_tree)
                self.assertEqual(callbacks["preflight"].args[-1], (root,))
                self.assertIs(type(callbacks["preflight"].args[2]), tuple)
                count = 1 if entry == "folder" else 2
                target = "folder" if entry == "folder" else "."
                paths = (folder,) if entry == "folder" else (first, second)
                panel._record_paths_step.assert_called_once_with(
                    "import_items", root, tuple((str(path), path.name) for path in paths),
                    count=count, target=target,
                )
                if entry == "folder":
                    self.assertEqual((root / "folder" / "child.json").read_bytes(), b'{"child":3}')
                else:
                    self.assertEqual((root / first.name).read_bytes(), first.read_bytes())
                    self.assertEqual((root / second.name).read_bytes(), second.read_bytes())
                self.assertEqual(panel._selected_views(), ((root, root, True),))
                self.assertIsNone(panel._import_context)

    # OpenAI-Codex_SourceCode02
    def test_workspace_import_success_keeps_the_limited_scan_notice(self):
        from shadowplayer_worker.app import learning_import_ui

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / "synthetic-game"
            root.mkdir()
            source = base / "sample.json"
            source.write_bytes(b"{}")
            panel = self._import_panel(root, Mock(return_value=True))
            limited = workspace.WorkspaceListing((), skipped_links=2, skipped_sensitive=1, truncated=True)
            with (
                patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "en-US"),
                patch.object(learning_import_ui, "run_import_dialog",
                             side_effect=self._complete_workspace_import),
                patch.object(workspace, "scan_workspace", return_value=limited) as scan,
            ):
                self.assertIs(panel.handle_drop((source,)), True)

            scan.assert_called_once_with(root, query="", filter_kind="all", sort_by="name", limit=5_000)
            panel._record_paths_step.assert_called_once()
            self.assertEqual((root / source.name).read_bytes(), b"{}")
            self.assertEqual(
                panel.status_var.get(),
                f"Imported 1 item(s) into {root}; sources remain in place. "
                "Skipped 2 inaccessible or linked entries; "
                "Skipped 1 protected secret or credential paths; "
                "Scan limit reached for synthetic-game.",
            )

    def test_workspace_import_retry_waits_for_cancelled_preflight_without_opening_picker(self):
        from threading import Lock

        from shadowplayer_worker.app import learning_import_ui, locale_import

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / "game"
            root.mkdir()
            source = base / "sample.json"
            source.write_bytes(b"{}")
            pause = Mock(return_value=True)
            panel = self._import_panel(root, pause)
            chooser = Mock(return_value=(str(source),))
            panel.filedialog = SimpleNamespace(askopenfilenames=chooser)
            simulated_slot = Lock()

            def cancel_dialog(_parent, **_operation):
                self.assertTrue(simulated_slot.acquire(blocking=False))
                return None

            with (
                patch.object(learning_import_ui, "import_in_progress", side_effect=simulated_slot.locked),
                patch.object(learning_import_ui, "run_import_dialog", side_effect=cancel_dialog) as run,
                patch.object(locale_import, "text", side_effect=lambda key, *args: key.format(*args)),
            ):
                panel.import_file_dialog()
                self.assertFalse(panel.import_in_progress)
                self.assertTrue(simulated_slot.locked())
                self.assertIn("cancelled", panel.status_var.get())

                panel.import_file_dialog()
                chooser.assert_called_once()
                pause.assert_called_once()
                run.assert_called_once()
                self.assertEqual(
                    panel.status_var.get(), "Another learning import is in progress. Wait for it to finish.",
                )

                simulated_slot.release()
                chooser.return_value = ()
                panel.import_file_dialog()
                self.assertEqual(chooser.call_count, 2)
                self.assertEqual(pause.call_count, 2)
                run.assert_called_once()

            panel._record_paths_step.assert_not_called()
            self.assertEqual(tuple(root.iterdir()), ())

    def test_database_import_owner_checks_its_game_other_games_and_ancestor_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / "current-game"
            other_parent = base / "other-games"
            other = other_parent / "other-game"
            root.mkdir()
            other.mkdir(parents=True)
            allowed = root / "own.json"
            unexpected = other / "other.json"
            for source in (allowed, unexpected):
                source.write_text("{}", encoding="utf-8")
            panel = self._root_tree_panel(root)
            panel.roots.append(other)

            self.assertIsNone(panel._assert_import_sources_are_not_other_games(str(root), allowed))
            self.assertIsNone(panel._assert_import_sources_are_not_other_games(root, str(allowed)))
            for blocked in (unexpected, other, other_parent):
                with self.subTest(source=blocked.name), self.assertRaisesRegex(
                    workspace.WorkspaceError, "Transfers from or containing another open game folder are blocked",
                ):
                    panel._assert_import_sources_are_not_other_games(root, (allowed, blocked))

    def test_workspace_import_cancel_source_change_and_other_root_do_not_write(self):
        from shadowplayer_worker.app import learning_import_ui, locale_import

        for outcome in ("cancel", "source change", "other root"):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as directory:
                base = Path(directory).resolve()
                root, other = base / "game", base / "other-game"
                root.mkdir()
                other.mkdir()
                source = (other if outcome == "other root" else base) / "file.json"
                original = b'{"value":1}'
                source.write_bytes(original)
                panel = self._import_panel(root, Mock(return_value=True))
                panel.roots.append(other)

                def drive(_parent, **operation):
                    reviewed = operation["preflight"]()
                    if outcome == "cancel":
                        return None
                    self.assertTrue(operation["confirm_context"](reviewed))
                    source.write_bytes(b'{"value":2}')
                    return operation["commit"](reviewed)

                with (
                    patch.object(learning_import_ui, "run_import_dialog", side_effect=drive),
                    patch.object(locale_import, "text", side_effect=lambda key, *args: key.format(*args)),
                    patch.object(workspace, "execute_import_plan", wraps=workspace.execute_import_plan) as commit,
                ):
                    self.assertIs(panel.handle_drop((source,)), False)

                commit.assert_not_called()
                panel._record_paths_step.assert_not_called()
                self.assertEqual(tuple(root.iterdir()), ())
                expected = b'{"value":2}' if outcome == "source change" else original
                self.assertEqual(source.read_bytes(), expected)
                self.assertIn({
                    "cancel": "cancelled", "source change": "preview changed", "other root": "another open game",
                }[outcome], panel.status_var.get())

    def test_workspace_import_rejects_replaced_destination_with_the_same_path(self):
        from shadowplayer_worker.app import learning_import_ui, locale_import

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / "game"
            folder = root / "destination"
            folder.mkdir(parents=True)
            source = base / "sample.json"
            source.write_bytes(b"{}")
            panel = self._import_panel(root, Mock(return_value=True))
            panel.refresh_tree(select_root=root)
            panel.tree.selection_set("0|destination")

            def drive(_parent, **operation):
                reviewed = operation["preflight"]()
                self.assertTrue(operation["confirm_context"](reviewed))
                folder.rename(root / "prior-destination")
                folder.mkdir()
                self.assertTrue(operation["current"]())
                return operation["commit"](reviewed)

            with (
                patch.object(learning_import_ui, "run_import_dialog", side_effect=drive),
                patch.object(locale_import, "text", side_effect=lambda key, *args: key.format(*args)),
                patch.object(workspace, "execute_import_plan", wraps=workspace.execute_import_plan) as commit,
            ):
                self.assertIs(panel.handle_drop((source,)), False)

            commit.assert_not_called()
            panel._record_paths_step.assert_not_called()
            self.assertEqual(tuple(folder.iterdir()), ())
            self.assertEqual(tuple((root / "prior-destination").iterdir()), ())
            self.assertIn("preview changed", panel.status_var.get())

    def test_workspace_import_blocks_reentry_close_and_changed_confirmation_context(self):
        from shadowplayer_worker.app import learning_import_ui, locale_import

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / "game"
            root.mkdir()
            source = base / "sample.json"
            source.write_bytes(b"{}")
            paused = Mock(return_value=True)
            panel = self._import_panel(root, paused)

            def drive(_parent, **operation):
                reviewed = operation["preflight"]()
                self.assertTrue(panel.import_in_progress)
                self.assertIs(panel.handle_drop((source,)), False)
                self.assertIs(panel.confirm_pending_changes(), False)
                self.assertIs(panel.confirm_pending_close(), False)
                panel.close_root()
                self.assertEqual(panel.roots, [root])
                self.assertIs(operation["current"](), True)
                panel.query_var.set("changed")
                panel.query_var.set("")
                self.assertIs(operation["current"](), False)
                with self.assertRaises(workspace.WorkspaceConflict):
                    operation["confirm_context"](reviewed)
                return None

            with (
                patch.object(learning_import_ui, "run_import_dialog", side_effect=drive) as run,
                patch.object(locale_import, "text", side_effect=lambda key, *args: key.format(*args)),
            ):
                self.assertIs(panel.handle_drop((source,)), False)

            paused.assert_called_once()
            run.assert_called_once()
            panel._record_paths_step.assert_not_called()
            self.assertEqual(tuple(root.iterdir()), ())
            self.assertIn("view changed", panel.status_var.get())
            self.assertFalse(panel.query_var.traces)
            self.assertFalse(panel.import_in_progress)

    def test_workspace_import_reports_committed_step_and_refresh_failures_as_success(self):
        from shadowplayer_worker.app import learning_import_ui, locale_import

        class SavedWarning(ValueError):
            def __init__(self, targets):
                self.targets = targets

        for failure in ("Step", "scan", "publish", "stale view"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                base = Path(directory).resolve()
                root = base / "game"
                root.mkdir()
                source = base / "sample.json"
                source.write_bytes(b"{}")
                panel = self._import_panel(root, Mock(return_value=True))
                if failure == "Step":
                    panel._record_paths_step.return_value = None

                def drive(_parent, **operation):
                    reviewed = operation["preflight"]()
                    self.assertTrue(operation["confirm_context"](reviewed))
                    targets = operation["commit"](reviewed)
                    try:
                        if failure == "stale view":
                            panel.scope_var.set("All open roots")
                            self.assertIs(operation["current"](), False)
                        operation["on_committed"](reviewed, targets)
                        if failure == "scan":
                            with patch.object(workspace, "scan_workspace", side_effect=OSError("scan failed")):
                                operation["scan"]()
                        else:
                            scanned = operation["scan"]()
                            if failure == "publish":
                                with patch.object(panel.tree, "set_children", side_effect=RuntimeError("publish failed")):
                                    for _ in operation["publish"](scanned):
                                        pass
                            else:
                                operation["publish"](scanned)
                    except (RuntimeError, OSError, ValueError):
                        raise SavedWarning(targets) from None
                    self.fail("The simulated post-commit failure did not occur")

                with (
                    patch.object(learning_import_ui, "ImportCommittedWarning", SavedWarning),
                    patch.object(learning_import_ui, "run_import_dialog", side_effect=drive),
                    patch.object(locale_import, "text", side_effect=lambda key, *args: key.format(*args)),
                    patch.object(workspace, "execute_import_plan", wraps=workspace.execute_import_plan) as commit,
                ):
                    self.assertIs(panel.handle_drop((source,)), True)

                commit.assert_called_once()
                panel._record_paths_step.assert_called_once()
                self.assertEqual((root / source.name).read_bytes(), b"{}")
                self.assertIn("Copies are saved. Review Steps", panel.status_var.get())
                self.assertEqual(panel.tree.get_children(""), ())

    # OpenAI-Codex_SourceCode02
    def _manual_refresh_panel(self, root):
        panel = self._import_panel(root, Mock(return_value=True))
        panel._confirming_pending_changes = False
        panel._zip_inspection = None
        host = FakeDialog()
        host.master = None
        host.unbind = Mock()
        panel.shell = FakeDialog(host)
        panel.shell.master = host
        panel.shell.winfo_toplevel = lambda: host
        panel.shell.winfo_viewable = panel.shell.winfo_exists
        panel.path_var = FakeVariable(str(root))
        panel.status_var.set("Previous workspace status")
        panel._watch_zip_inspection_context()
        panel.refresh_tree(select_root=root)
        return panel, host

    def _two_root_switch_panel(self, directory):
        first = Path(directory).resolve() / "first"
        second = first.with_name("second")
        first.mkdir()
        second.mkdir()
        source = first / "draft.json"
        source.write_text("{}", encoding="utf-8")
        panel, _host = self._manual_refresh_panel(first)
        panel.roots.append(second)
        panel.refresh_tree(select_root=first)
        tree = panel.tree
        old_iid = next(iid for iid, view in panel.path_by_iid.items() if view[1] == source)
        target_iid = panel.root_iid_by_path[panel._key(second)]
        tree.selection_set(old_iid)
        tree.focus(old_iid)
        tree.grab_current = Mock(return_value=None)
        editor = FakeText()
        editor.insert("1.0", '{"draft": true}')
        document = workspace.open_document(first, source)
        panel.documents = {panel._key(source): {"document": document, "editor": editor}}
        return panel, first, second, old_iid, target_iid, source, editor, document

    def _move_selection_with_key(self, panel, target_iid):
        tree = panel.tree
        event = SimpleNamespace(widget=tree, keysym="Down")
        self.assertIsNone(panel._tree_selection_key(event))
        tree.selection_set(target_iid)  # The real Tk class binding moves selection next.
        tree.focus(target_iid)
        panel._tree_selection_changed(SimpleNamespace(widget=tree))

    def test_manual_current_root_commits_only_after_bounded_background_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            panel, first, second, old_iid, target_iid, source, editor, document = (
                self._two_root_switch_panel(directory)
            )
            tree = panel.tree
            original_paths, original_roots = panel.path_by_iid, tree.get_children("")
            pending = []
            entries = tuple(
                ("", workspace.WorkspaceEntry(f"{index}.json", second / f"{index}.json", False, 2, 0))
                for index in range(65)
            )
            scan_result = ((second, workspace.WorkspaceListing((), 0, False), entries),)

            def defer(*, target, args, daemon):
                return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

            with (patch.object(workspace_ui, "Thread", side_effect=defer) as threads,
                  patch.object(workspace_ui, "_scan_workspace_tree", return_value=scan_result) as scan):
                self._move_selection_with_key(panel, target_iid)
                self.assertTrue(panel.tree_refresh_in_progress)
                scan.assert_not_called()
                self.assertEqual(panel.active_root, first)
                self.assertEqual(panel.path_var.get(), str(first))
                self.assertIs(panel.path_by_iid, original_paths)
                self.assertEqual(tree.selection(), (old_iid,))
                self.assertEqual(tree.focus(), old_iid)
                self.assertEqual(panel._target_folder(), first)
                self.assertEqual(panel._tree_selection_key(SimpleNamespace(widget=tree, keysym="Down")), "break")
                self.assertFalse(panel.start_tree_refresh())
                panel.refresh_tree(select_root=second)
                scan.assert_not_called()
                threads.assert_called_once()

                pending.pop()()
                scan.assert_called_once_with(
                    (second,), ("", "all", "name"), cancel_event=panel._tree_refresh.cancel_event,
                )
                panel.shell.run_next_timer()
                self.assertEqual(len(tree.rows) - len(original_paths), 64)
                self.assertEqual(panel.active_root, first)
                self.assertIs(panel.path_by_iid, original_paths)
                self.assertEqual(tree.get_children(""), original_roots)
                panel.shell.run_next_timer()

            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertEqual(panel.active_root, second)
            self.assertEqual(panel.path_var.get(), str(second))
            self.assertEqual(panel._selected_views(), ((second, second, True),))
            self.assertEqual(panel.path_by_iid[tree.focus()], (second, second, True))
            self.assertIn((second, second / "64.json", False), panel.path_by_iid.values())
            self.assertNotIn((first, source, False), panel.path_by_iid.values())
            self.assertIs(panel.documents[panel._key(source)]["document"], document)
            self.assertEqual(editor.get(), '{"draft": true}')
            self.assertEqual(source.read_text(encoding="utf-8"), "{}")

    # OpenAI-Codex_SourceCode02: clearing checks must not scan or publish old checks.
    def test_select_items_off_keeps_view_and_discards_pending_checkmarks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "saved.json"
            source.write_text("{}", encoding="utf-8")
            panel, _host = self._manual_refresh_panel(root)
            tree = panel.tree
            iid = next(i for i, view in panel.path_by_iid.items() if view[1] == source)
            tree.selection_set(iid)
            tree.focus(iid)
            panel.selection_mode_var.set(True)
            panel.checked_paths.add((panel._key(root), panel._key(source)))
            panel._render_checkbox(iid, panel.path_by_iid[iid])
            original = panel.path_by_iid
            pending = []

            def defer(*, target, args, daemon):
                return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

            entries = tuple(
                ("", workspace.WorkspaceEntry(f"{index}.json", root / f"{index}.json", False, 2, 0))
                for index in range(65)
            )
            with (patch.object(workspace_ui, "Thread", side_effect=defer),
                  patch.object(workspace_ui, "_scan_workspace_tree", return_value=(
                      (root, workspace.WorkspaceListing((), 0, False), entries),
                  )) as scan,
                  patch.object(panel, "refresh_tree", side_effect=AssertionError("Synchronous scan"))):
                self.assertTrue(panel.start_tree_refresh())
                pending.pop()()
                panel.shell.run_next_timer()  # Publish only the first detached batch.
                self.assertIsNotNone(panel._tree_refresh.publication)
                panel.selection_mode_var.set(False)
                panel._toggle_selection_mode()
                self.assertFalse(panel.checked_paths)
                self.assertIs(panel.path_by_iid, original)
                self.assertEqual(tree.selection(), (iid,))
                self.assertEqual(tree.focus(), iid)
                self.assertEqual(tree.rows[iid][0], "[ ]")
                panel.shell.run_next_timer()
                tree.run_idle_callbacks()
                scan.assert_called_once()
            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertIs(panel.path_by_iid, original)
            self.assertEqual(tree.rows[iid][0], "[ ]")

    # OpenAI-Codex_SourceCode02: saving the original draft must remain possible after Escape.
    def test_cancelled_root_switch_allows_only_the_original_draft_to_save(self):
        with tempfile.TemporaryDirectory() as directory:
            panel, first, second, old_iid, target_iid, source, editor, document = (
                self._two_root_switch_panel(directory)
            )
            state = panel.documents[panel._key(source)]
            state.update(tab="original", dirty=True, validation=FakeVariable(),
                         draft_step_before=editor.get("1.0", "end-1c"))
            panel.states_by_tab = {"original": state}
            panel.editor_tabs.select("original")
            panel.database_panels = {}
            panel.editor_path_var = FakeVariable()
            panel.action_hint_var = FakeVariable()
            panel._root_display_label = lambda root: root.name
            panel.step_history = None  # OpenAI-Codex_SourceCode01: match the panel initializer.
            panel._record_step = Mock()
            save_button, other_button = FakeButton(), FakeButton()
            panel.buttons = {save_button: lambda *_: True, other_button: lambda *_: True}
            panel.action_buttons = {"Save": save_button}
            del panel._update_controls  # Exercise the real button state logic.
            entered, release = Event(), Event()
            workers = []

            def make_thread(**options):
                worker = Thread(**options)
                workers.append(worker)
                return worker

            def scan(*_args, **_kwargs):
                entered.set()
                if not release.wait(5):
                    raise AssertionError("The synthetic root scan was not released")
                return ((second, workspace.WorkspaceListing((), 0, False), ()),)

            with (patch.object(workspace_ui, "Thread", side_effect=make_thread),
                  patch.object(workspace_ui, "_scan_workspace_tree", side_effect=scan) as scanner,
                  patch.object(panel, "refresh_tree", side_effect=AssertionError("Unexpected rescan"))):
                self._move_selection_with_key(panel, target_iid)
                try:
                    self.assertTrue(entered.wait(5))
                    panel.save_current()
                    self.assertEqual(source.read_text(encoding="utf-8"), "{}")
                    panel.cancel_tree_refresh()
                    panel.shell.run_next_timer()
                    self.assertTrue(panel.tree_refresh_in_progress)
                    self.assertFalse(panel.start_tree_refresh())
                    self.assertEqual(save_button.options["state"], "normal")
                    self.assertEqual(other_button.options["state"], "disabled")
                    panel.active_root = second
                    panel.save_current()
                    self.assertEqual(source.read_text(encoding="utf-8"), "{}")
                    panel.active_root = first
                    panel.save_current()
                    self.assertEqual(source.read_text(encoding="utf-8"), '{"draft": true}')
                    self.assertFalse(state["dirty"])
                    self.assertEqual(state["document"].root, first)
                    panel._record_step.assert_called_once()
                    scanner.assert_called_once()
                    saved = state["document"]
                finally:
                    release.set()
                    for worker in workers:
                        worker.join(5)
                        self.assertFalse(worker.is_alive())
                panel.shell.run_next_timer()
                scanner.assert_called_once()
            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertEqual(panel.active_root, first)
            self.assertIs(state["document"], saved)
            self.assertEqual(panel.tree.selection(), (old_iid,))
            self.assertEqual(panel.tree.focus(), old_iid)

    def test_root_switch_escape_keeps_old_workspace_until_running_reader_releases(self):
        with tempfile.TemporaryDirectory() as directory:
            panel, first, second, old_iid, target_iid, source, editor, document = (
                self._two_root_switch_panel(directory)
            )
            tree = panel.tree
            original_paths, original_roots = panel.path_by_iid, tree.get_children("")
            entered, release = Event(), Event()
            workers = []

            def make_thread(**options):
                worker = Thread(**options)
                workers.append(worker)
                return worker

            def scan(*_args, **_kwargs):
                entered.set()
                if not release.wait(5):
                    raise AssertionError("The synthetic root scan was not released")
                return ((second, workspace.WorkspaceListing((), 0, False), ()),)

            with (patch.object(workspace_ui, "Thread", side_effect=make_thread),
                  patch.object(workspace_ui, "_scan_workspace_tree", side_effect=scan) as scanner):
                self._move_selection_with_key(panel, target_iid)
                try:
                    self.assertTrue(entered.wait(5))
                    grabbed = SimpleNamespace(widget=SimpleNamespace(grab_current=lambda: object()))
                    self.assertIsNone(panel._escape_tree_refresh(grabbed))
                    self.assertFalse(panel._tree_refresh.invalid)
                    focused = SimpleNamespace(widget=SimpleNamespace(grab_current=lambda: None))
                    self.assertIsNone(panel._editor_escape(focused, editor))
                    self.assertTrue(panel._tree_refresh.invalid)
                    panel.shell.run_next_timer()
                    self.assertTrue(panel.tree_refresh_in_progress)
                    self.assertFalse(panel.start_tree_refresh())
                    self.assertEqual(panel.active_root, first)
                finally:
                    release.set()
                    for worker in workers:
                        worker.join(5)
                        self.assertFalse(worker.is_alive())
                panel.shell.run_next_timer()
                scanner.assert_called_once()

            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertIs(panel.path_by_iid, original_paths)
            self.assertEqual(tree.get_children(""), original_roots)
            self.assertEqual(tree.selection(), (old_iid,))
            self.assertEqual(tree.focus(), old_iid)
            self.assertEqual(panel.path_var.get(), str(first))
            self.assertIs(panel.documents[panel._key(source)]["document"], document)
            self.assertEqual(editor.get(), '{"draft": true}')
            self.assertEqual(source.read_text(encoding="utf-8"), "{}")

    def test_failed_root_switch_publication_restores_the_old_paths_and_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            panel, first, second, old_iid, target_iid, source, editor, document = (
                self._two_root_switch_panel(directory)
            )
            tree = panel.tree
            original_paths, original_roots = panel.path_by_iid, tree.get_children("")
            pending = []

            def defer(*, target, args, daemon):
                return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

            with (patch.object(workspace_ui, "Thread", side_effect=defer),
                  patch.object(workspace_ui, "_scan_workspace_tree", return_value=(
                      (second, workspace.WorkspaceListing((), 0, False), ()),
                  )),
                  patch.object(panel, "_describe_tree_selection",
                               side_effect=RuntimeError("Synthetic publication failure"))):
                self._move_selection_with_key(panel, target_iid)
                pending.pop()()
                panel.shell.run_next_timer()

            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertEqual(panel.active_root, first)
            self.assertEqual(panel.path_var.get(), str(first))
            self.assertIs(panel.path_by_iid, original_paths)
            self.assertEqual(tree.get_children(""), original_roots)
            self.assertEqual(tree.selection(), (old_iid,))
            self.assertEqual(tree.focus(), old_iid)
            self.assertIs(panel.documents[panel._key(source)]["document"], document)
            self.assertEqual(editor.get(), '{"draft": true}')

    # OpenAI-Codex_SourceCode03: switching non-text tabs must not leave another game's tree active.
    def test_database_and_steps_tabs_follow_the_current_root_during_refresh(self):
        first, second = Path("game-a"), Path("game-b")
        for kind in ("database", "steps"):
            for scope, target in (("Current root", second), ("All roots", second),
                                  ("Current root", first)):
                with self.subTest(kind=kind, scope=scope, target=target):
                    panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
                    panel.tk = FakeToolkit
                    panel.editor_tabs = FakeNotebook()
                    tab = FakeWidget()
                    panel.editor_tabs.add(tab)
                    tab_id = panel.editor_tabs.select()
                    panel._last_editor_tab = tab_id
                    panel._tab_switching = False
                    panel._import_context = None
                    panel._current_state = lambda: None
                    panel.states_by_tab = {}
                    panel.roots = [first, second]
                    panel.active_root = first
                    panel.scope_var = FakeVariable(scope)
                    panel.path_var = FakeVariable()
                    panel.editor_path_var = FakeVariable()
                    panel._root_display_label = lambda root: root.name
                    path = target / "data.sqlite3"
                    panel.database_panels = ({"db": SimpleNamespace(tab=tab_id, root=target, path=path)}
                                             if kind == "database" else {})
                    panel.step_views = ({"steps": SimpleNamespace(tab=tab_id, root=target)}
                                        if kind == "steps" else {})
                    job = SimpleNamespace(
                        root_switch=None, invalid=False, result=Mock(), publication=None,
                        cancel_event=Event(),  # OpenAI-Codex_SourceCode03
                    )
                    panel._tree_refresh = job
                    panel._refresh_status_if_owned = Mock()
                    panel._invalidate_zip_inspection = Mock()
                    panel._invalidate_workspace_analysis = Mock()
                    panel._update_controls = Mock()
                    panel.tree = Mock()
                    panel.path_by_iid = {"old": (first, first / "old.sqlite3", False)}

                    def publish_tree(*, select_root):
                        self.assertEqual(select_root, target)
                        self.assertEqual(panel.active_root, target)
                        self.assertTrue(job.invalid)
                        panel.path_by_iid = {"new": (target, path, False)}

                    panel.refresh_tree = Mock(side_effect=publish_tree)
                    panel._editor_tab_changed()
                    self.assertEqual(panel.active_root, target)
                    if target != first:
                        self.assertTrue(job.invalid)
                        self.assertTrue(job.cancel_event.is_set())
                        job.result.cancel.assert_called_once_with()
                    else:
                        self.assertFalse(job.invalid)
                        self.assertFalse(job.cancel_event.is_set())
                        job.result.cancel.assert_not_called()
                    if scope == "Current root" and target != first:
                        panel.refresh_tree.assert_called_once_with(select_root=target)
                        if kind == "database":
                            panel.tree.selection_set.assert_called_once_with("new")
                            panel.tree.see.assert_called_once_with("new")
                        else:
                            panel.tree.selection_set.assert_not_called()
                    else:
                        panel.refresh_tree.assert_not_called()
                        panel.tree.selection_set.assert_not_called()

    # OpenAI-Codex_SourceCode02: register real tab controllers without building Tk widgets.
    def _tab_transaction_panel(self, directory):
        panel, first, second, _old_iid, _target, source, editor, document = (
            self._two_root_switch_panel(directory)
        )
        panel.ttk = FakeToolkit
        panel.editor_path_var = FakeVariable()
        panel.messagebox = SimpleNamespace(askyesnocancel=Mock(return_value=False))
        panel._tab_switching = False
        panel._record_step = Mock()
        panel.step_views = {}
        panel.database_panels = {}
        panel.states_by_tab = {}
        tabs = {}
        second_source = second / "target.json"
        second_source.write_text("{}", encoding="utf-8")
        editor.name = ".tab-source-text"
        second_editor = FakeText()
        second_editor.name = ".tab-target-text"
        second_editor.insert("1.0", "{}")
        second_document = workspace.open_document(second, second_source)
        panel.documents = {}
        for root, path, text_editor, text_document in (
            (first, source, editor, document),
            (second, second_source, second_editor, second_document),
        ):
            panel.editor_tabs.add(text_editor)
            tab = str(text_editor)
            state = {"document": text_document, "editor": text_editor, "tab": tab,
                     "validation": FakeVariable(), "dirty": root == first,
                     "draft_step_before": text_editor.get()}
            panel.documents[panel._key(path)] = state
            panel.states_by_tab[tab] = state
            tabs[root, "text"] = tab

        # Only widget construction is bypassed; tab identity and root ownership are real.
        with (patch.object(database_ui.LearningDatabaseEditor, "_build"),
              patch.object(database_ui.LearningDatabaseEditor, "refresh_rows"),
              patch.object(steps_ui.LearningStepsView, "_build"),
              patch.object(steps_ui.LearningStepsView, "refresh")):
            for root in (first, second):
                path = root / "data.sqlite3"
                database = store.create_database(root, path)
                db_panel = database_ui.LearningDatabaseEditor(panel, root, path, database, Mock())
                panel.database_panels[panel._key(path)] = db_panel
                tabs[root, "database"] = db_panel.tab
                game_id = store.game_identity(root)
                steps_view = steps_ui.LearningStepsView(panel, root, game_id, None)
                panel.step_views[game_id] = steps_view
                tabs[root, "steps"] = steps_view.tab
        return panel, first, second, source, editor, tabs

    # OpenAI-Codex_SourceCode02: enter through the notebook event, not a switch helper.
    def test_registered_tab_switch_commits_only_after_the_current_root_scan(self):
        for old_kind, target_kind in (
            ("text", "text"), ("text", "database"), ("text", "steps"),
            ("database", "text"), ("steps", "database"),
        ):
            with self.subTest(old=old_kind, target=target_kind), tempfile.TemporaryDirectory() as directory:
                panel, first, second, source, editor, tabs = self._tab_transaction_panel(directory)
                old_tab, target_tab = tabs[first, old_kind], tabs[second, target_kind]
                panel.editor_tabs.select(old_tab)
                panel._last_editor_tab = old_tab
                old_paths = panel.path_by_iid
                old_rows = panel.tree.get_children("")
                old_selection, old_focus = panel.tree.selection(), panel.tree.focus()
                old_state = panel.documents[panel._key(source)]
                draft = editor.get()
                disk = {Path(key): Path(key).read_bytes() for key in panel.database_panels}
                disk[source] = source.read_bytes()
                pending = []

                def defer(*, target, args, daemon):
                    return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

                with (patch.object(workspace_ui, "Thread", side_effect=defer) as worker,
                      patch.object(workspace_ui, "_scan_workspace_tree",
                                   wraps=workspace_ui._scan_workspace_tree) as scan):
                    panel.editor_tabs.select(target_tab)
                    panel._editor_tab_changed()
                    self.assertTrue(panel.tree_refresh_in_progress)
                    worker.assert_called_once()
                    scan.assert_not_called()
                    self.assertEqual(panel.editor_tabs.select(), old_tab)
                    self.assertEqual(panel.active_root, first)
                    self.assertIs(panel.path_by_iid, old_paths)
                    self.assertEqual(panel.tree.get_children(""), old_rows)
                    self.assertEqual(panel.tree.selection(), old_selection)
                    self.assertEqual(panel.tree.focus(), old_focus)
                    self.assertIs(panel.documents[panel._key(source)], old_state)
                    self.assertEqual(editor.get(), draft)
                    panel._record_step.assert_not_called()

                    pending.pop()()
                    scan.assert_called_once()
                    self.assertEqual(scan.call_args.args[0], (second,))
                    panel.shell.run_next_timer()

                self.assertFalse(panel.tree_refresh_in_progress)
                self.assertEqual(panel.editor_tabs.select(), target_tab)
                self.assertEqual(panel.active_root, second)
                self.assertEqual(panel.path_var.get(), str(second))
                expected_path = {"text": second / "target.json", "database": second / "data.sqlite3",
                                 "steps": second}[target_kind]
                expected_view = (second, expected_path, target_kind == "steps")
                self.assertEqual(panel._selected_views(), (expected_view,))
                self.assertEqual(panel.path_by_iid[panel.tree.focus()], expected_view)
                # OpenAI-Codex_SourceCode02: both roots remain visible; only the active root is scanned.
                root_ids = tuple(panel.root_iid_by_path[panel._key(root)] for root in (first, second))
                self.assertEqual(panel.tree.get_children(""), root_ids)
                for root, iid in zip((first, second), root_ids):
                    self.assertEqual(panel.path_by_iid[iid], (root, root, True))
                self.assertEqual(panel.tree.get_children(root_ids[0]), ())
                self.assertTrue(panel.tree.get_children(root_ids[1]))
                items = tuple(view for view in panel.path_by_iid.values() if view[1] != view[0])
                self.assertTrue(items)
                self.assertTrue(all(view[0] == second for view in items))
                if target_kind != "steps":
                    self.assertIn(expected_view, items)
                self.assertIs(panel.documents[panel._key(source)], old_state)
                self.assertEqual(editor.get(), draft)
                for path, contents in disk.items():
                    self.assertEqual(path.read_bytes(), contents)
                panel._record_step.assert_not_called()

    def test_registered_tab_switch_rejects_late_or_failed_publication(self):
        for reason in ("cancel", "target_closed", "old_edited", "target_edited", "source_row_changed", "target_row_changed",
                       "source_row_opened", "target_row_opened", "publish_error"):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                panel, first, second, source, editor, tabs = self._tab_transaction_panel(directory)
                source_row = reason.startswith("source_row_")
                row_case = source_row or reason.startswith("target_row_")
                old_kind = "database" if source_row else "text"
                target_kind = "text" if source_row or reason == "target_edited" else "database"
                old_tab, target_tab = tabs[first, old_kind], tabs[second, target_kind]
                panel.editor_tabs.select(old_tab)
                panel._last_editor_tab = old_tab
                old_paths = panel.path_by_iid
                old_rows = panel.tree.get_children("")
                old_selection, old_focus = panel.tree.selection(), panel.tree.focus()
                old_state = panel.documents[panel._key(source)]
                row_text, row_dialog = FakeVariable("draft"), FakeDialog()
                if row_case:
                    row_root = first if source_row else second
                    db = panel.database_panels[panel._key(row_root / "data.sqlite3")]
                    row_reader = lambda: (row_text.get(),)
                    if reason.endswith("_changed"):
                        db._row_dialog = row_dialog
                        db._row_draft_fields = row_reader
                        db._row_draft_baseline = (row_dialog, row_reader, ("",))
                    else:
                        self.assertEqual(db._row_form_snapshot(), (None, None))
                pending, injected = [], []
                set_children = panel.tree.set_children

                def defer(*, target, args, daemon):
                    return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

                def fail_once(parent, *children):
                    set_children(parent, *children)
                    if not injected:
                        injected.append(True)
                        raise RuntimeError("Synthetic tab publication failure")

                with (patch.object(workspace_ui, "Thread", side_effect=defer),
                      patch.object(panel.tree, "set_children", side_effect=fail_once)
                      if reason == "publish_error" else patch.object(panel.tree, "set_children", wraps=set_children)):
                    panel.editor_tabs.select(target_tab)
                    panel._editor_tab_changed()
                    self.assertTrue(panel.tree_refresh_in_progress)
                    _delay, late_poll = next(iter(panel.shell.timers.values()))
                    pending.pop()()  # The result is ready but has not been published.
                    if reason == "cancel":
                        panel._escape_tree_refresh(SimpleNamespace(widget=panel.tree))
                    elif reason == "target_closed":
                        panel.editor_tabs.forget(target_tab)
                    elif reason == "old_edited":
                        editor.insert("end", " ")
                    elif reason == "target_edited":
                        # OpenAI-Codex_SourceCode02: reject edits even without a revision update.
                        target_state = panel.states_by_tab[target_tab]
                        target_editor = target_state["editor"]
                        target_before = target_editor.get()
                        target_revision = target_state.get("draft_revision", 0)
                        target_editor.insert("end", " ")
                    elif row_case:
                        if reason.endswith("_opened"):
                            db._row_dialog = row_dialog
                            db._row_draft_fields = row_reader
                            db._row_draft_baseline = (row_dialog, row_reader, ("",))
                        row_text.set("new row draft")
                    expected_draft = editor.get()
                    panel.shell.run_next_timer()
                    late_poll()  # A previously dispatched callback must not change newer state.

                self.assertFalse(panel.tree_refresh_in_progress)
                self.assertEqual(injected, [True] if reason == "publish_error" else [])
                self.assertEqual(panel.active_root, first)
                self.assertEqual(panel.editor_tabs.select(), old_tab)
                self.assertEqual(target_tab in panel.editor_tabs.tabs(), reason != "target_closed")
                self.assertIs(panel.path_by_iid, old_paths)
                self.assertEqual(panel.tree.get_children(""), old_rows)
                self.assertEqual(panel.tree.selection(), old_selection)
                self.assertEqual(panel.tree.focus(), old_focus)
                self.assertIs(panel.documents[panel._key(source)], old_state)
                self.assertEqual(editor.get(), expected_draft)
                if reason == "target_edited":
                    self.assertIs(panel.states_by_tab[target_tab], target_state)
                    self.assertEqual(target_before, "{}")
                    self.assertEqual(target_editor.get(), target_before + " ")
                    self.assertEqual(target_state.get("draft_revision", 0), target_revision)
                    self.assertEqual((second / "target.json").read_bytes(), b"{}")
                if row_case:
                    self.assertIs(db._row_dialog, row_dialog)
                    self.assertEqual(db._row_form_snapshot(), (row_dialog, ("new row draft",)))
                    self.assertTrue(db.has_unsaved_row_draft())
                self.assertEqual(source.read_bytes(), b"{}")
                panel._record_step.assert_not_called()

    # OpenAI-Codex_SourceCode02: a later user selection owns the notebook.
    def test_registered_tab_switch_declined_or_changed_during_confirmation_never_starts(self):
        for reason in ("cancel", "edit", "target_closed", "third_tab"):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                panel, first, second, source, editor, tabs = self._tab_transaction_panel(directory)
                old_tab, target_tab = tabs[first, "text"], tabs[second, "steps"]
                third_tab = tabs[first, "steps"]
                panel.editor_tabs.select(old_tab)
                panel._last_editor_tab = old_tab
                paths = panel.path_by_iid

                def answer(*_args, **options):
                    self.assertEqual(options["default"], "cancel")
                    if reason == "edit":
                        editor.insert("end", " ")
                    elif reason == "target_closed":
                        panel.editor_tabs.forget(target_tab)
                    elif reason == "third_tab":
                        panel.editor_tabs.select(third_tab)
                    return None if reason == "cancel" else False

                panel.messagebox.askyesnocancel = answer
                with patch.object(workspace_ui, "Thread") as worker:
                    panel.editor_tabs.select(target_tab)
                    panel._editor_tab_changed()
                    if reason == "third_tab":
                        self.assertEqual(panel.editor_tabs.select(), third_tab)
                        panel.messagebox.askyesnocancel = Mock(return_value=False)
                        panel._editor_tab_changed()  # Deliver the later notebook event.
                    worker.assert_not_called()
                self.assertFalse(panel.tree_refresh_in_progress)
                self.assertEqual(panel.editor_tabs.select(), third_tab if reason == "third_tab" else old_tab)
                if reason == "third_tab":
                    self.assertEqual(panel._last_editor_tab, third_tab)
                self.assertEqual(panel.active_root, first)
                self.assertIs(panel.path_by_iid, paths)
                self.assertEqual(editor.get(), '{"draft": true}' + (" " if reason == "edit" else ""))
                self.assertEqual(source.read_bytes(), b"{}")
                panel._record_step.assert_not_called()


    def test_registered_tabs_in_same_root_or_all_roots_need_no_new_scan(self):
        for scope, same_root in (("Current root", True), ("All open roots", False)):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as directory:
                panel, first, second, source, editor, tabs = self._tab_transaction_panel(directory)
                panel.scope_var.set(scope)
                old_tab = tabs[first, "text"]
                target_root = first if same_root else second
                target_tab = tabs[target_root, "steps"]
                panel.editor_tabs.select(old_tab)
                panel._last_editor_tab = old_tab
                paths = panel.path_by_iid
                draft = editor.get()
                with (patch.object(workspace_ui, "Thread") as worker,
                      patch.object(workspace_ui, "_scan_workspace_tree") as scan):
                    panel.editor_tabs.select(target_tab)
                    panel._editor_tab_changed()
                    worker.assert_not_called()
                    scan.assert_not_called()
                self.assertEqual(panel.editor_tabs.select(), target_tab)
                self.assertEqual(panel.active_root, target_root)
                self.assertIs(panel.path_by_iid, paths)
                self.assertEqual(editor.get(), draft)
                self.assertEqual(source.read_bytes(), b"{}")
                panel._record_step.assert_not_called()
    def test_programmatic_cross_root_selection_still_publishes_synchronously(self):
        with tempfile.TemporaryDirectory() as directory:
            panel, _first, second, _old_iid, target_iid, *_ = self._two_root_switch_panel(directory)
            panel.tree.selection_set(target_iid)
            panel.tree.focus(target_iid)
            with patch.object(workspace_ui, "Thread") as worker:
                panel._tree_selection_changed(SimpleNamespace(widget=panel.tree))
                worker.assert_not_called()
            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertEqual(panel.active_root, second)
            self.assertEqual(panel._selected_views(), ((second, second, True),))

    def test_manual_refresh_scans_off_event_loop_and_publishes_no_more_than_64_hidden_rows_per_tick(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "saved.json"
            source.write_text("{}", encoding="utf-8")
            panel, _host = self._manual_refresh_panel(root)
            tree = panel.tree
            old_roots = tree.get_children("")
            old_file = next(iid for iid, view in panel.path_by_iid.items() if view[1] == source)
            tree.selection_set(old_file)
            tree.focus(old_file)
            panel.checked_paths.add((panel._key(root), panel._key(source)))
            panel.query_var.set("saved")
            panel.filter_var.set("JSON")
            panel.sort_var.set("Size")
            pending = []

            def defer(*, target, args, daemon):
                self.assertTrue(daemon)
                self.assertIs(target, workspace_ui._run_tree_scan)
                self.assertEqual(args[1:3], ((root,), ("saved", "json", "size")))
                self.assertIs(args[3], panel._tree_refresh.cancel_event)
                return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

            entries = (("", workspace.WorkspaceEntry("saved.json", source, False, 2, 0)),) + tuple(
                ("", workspace.WorkspaceEntry(f"saved-{index}.json", root / f"saved-{index}.json", False, 2, 0))
                for index in range(129)
            )
            listing = workspace.WorkspaceListing((), 0, True)
            heartbeat = Mock()
            with (patch.object(workspace_ui, "Thread", side_effect=defer) as worker,
                  patch.object(workspace_ui, "_scan_workspace_tree", return_value=((root, listing, entries),)) as scan):
                self.assertTrue(panel.start_tree_refresh())
                self.assertTrue(panel.tree_refresh_in_progress)
                self.assertFalse(panel.start_tree_refresh())
                worker.assert_called_once()
                self.assertEqual(panel.status_var.get(), workspace_ui.language.text("Refreshing workspace…"))
                panel.shell.after(0, heartbeat)
                panel.shell.run_next_timer()  # The queued worker has not returned.
                panel.shell.run_next_timer()
                heartbeat.assert_called_once()
                scan.assert_not_called()
                self.assertEqual(tree.get_children(""), old_roots)

                pending.pop()()
                scan.assert_called_once_with(
                    (root,), ("saved", "json", "size"), cancel_event=panel._tree_refresh.cancel_event,
                )
                for total_new_rows in (64, 128):
                    panel.shell.run_next_timer()
                    self.assertTrue(panel.tree_refresh_in_progress)
                    self.assertEqual(len(tree.rows), 2 + total_new_rows)
                    self.assertEqual(tree.get_children(""), old_roots)
                    self.assertEqual(tree.selection(), (old_file,))
                    self.assertEqual(tree.focus(), old_file)
                panel.shell.run_next_timer()

            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertNotEqual(tree.get_children(""), old_roots)
            new_file = next(iid for iid, view in panel.path_by_iid.items() if view[1] == source)
            self.assertEqual(tree.selection(), (new_file,))
            self.assertEqual(tree.focus(), new_file)
            self.assertEqual(tree.rows[new_file][0], "[x]")
            self.assertIn(workspace_ui.language.text("Scan limit reached for {0}").format(root.name),
                          panel.status_var.get())
            self.assertEqual(source.read_text(encoding="utf-8"), "{}")
            tree.run_idle_callbacks()
            self.assertLessEqual(max(tree.deleted_batch_sizes), 64)
            self.assertFalse(panel.shell.timers)
            panel._record_paths_step.assert_not_called()

    def test_manual_refresh_failure_preserves_tree_and_can_retry_to_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "saved.json").write_text("{}", encoding="utf-8")
            panel, _host = self._manual_refresh_panel(root)
            tree = panel.tree
            previous_paths = panel.path_by_iid
            previous_rows = tree.rows.copy()
            generic_failure = "Workspace refresh failed. Use Refresh to try again."
            unreadable = "Some workspace folders could not be read. Use Refresh to try again."
            empty = ((root, workspace.WorkspaceListing((), 0, False), ()),)

            def immediate(*, target, args, daemon):
                return SimpleNamespace(start=lambda: target(*args))

            with (patch.object(workspace_ui, "Thread", side_effect=immediate),
                  patch.object(workspace_ui, "_scan_workspace_tree", side_effect=(
                      RuntimeError("private path"), ((root, None, ()),), empty, empty,
                  )) as scan):
                self.assertTrue(panel.start_tree_refresh())
                panel.shell.run_next_timer()
                self.assertEqual(tree.rows, previous_rows)
                self.assertIs(panel.path_by_iid, previous_paths)
                self.assertEqual(panel.status_var.get(), workspace_ui.language.text(generic_failure))

                self.assertTrue(panel.start_tree_refresh())
                panel.shell.run_next_timer()
                self.assertIs(panel.path_by_iid, previous_paths)
                root_row = panel.root_iid_by_path[panel._key(root)]
                self.assertEqual(tree.rows[root_row][1], workspace_ui._workspace_label("Unreadable root"))
                self.assertEqual(panel.status_var.get(), workspace_ui.language.text(unreadable))

                with patch.object(panel, "_update_controls", side_effect=RuntimeError("private state")):
                    self.assertTrue(panel.start_tree_refresh())
                    panel.shell.run_next_timer()
                self.assertIs(panel.path_by_iid, previous_paths)
                self.assertEqual(tree.get_children(""), (root_row,))
                self.assertEqual(panel.status_var.get(), workspace_ui.language.text(generic_failure))
                tree.run_idle_callbacks()

                self.assertTrue(panel.start_tree_refresh())
                panel.shell.run_next_timer()
                self.assertFalse(panel.tree_refresh_in_progress)
                self.assertEqual(tuple(panel.path_by_iid.values()), ((root, root, True),))
                self.assertEqual(panel._unreadable_root_keys, set())
                self.assertEqual(panel.status_var.get(), workspace_ui.language.text("No matching files or folders."))
                self.assertEqual(scan.call_count, 4)
            panel._record_paths_step.assert_not_called()

    def test_manual_refresh_discards_late_results_and_releases_cancelled_publication(self):
        for invalidation in ("options", "root", "unmap", "escape", "destroy"):
            with self.subTest(invalidation=invalidation), tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                panel, host = self._manual_refresh_panel(root)
                tree = panel.tree
                original = panel.path_by_iid
                entries = tuple(
                    ("", workspace.WorkspaceEntry(f"{index}.json", root / f"{index}.json", False, 2, 0))
                    for index in range(65)
                )
                pending = []

                def defer(*, target, args, daemon):
                    return SimpleNamespace(start=lambda: pending.append(lambda: target(*args)))

                with (patch.object(workspace_ui, "Thread", side_effect=defer),
                      patch.object(workspace_ui, "_scan_workspace_tree", return_value=(
                          (root, workspace.WorkspaceListing((), 0, False), entries),
                      )) as scan):
                    self.assertTrue(panel.start_tree_refresh())
                    _delay, poll = next(iter(panel.shell.timers.values()))
                    if invalidation == "options":
                        pending.pop()()
                        panel.shell.run_next_timer()
                        self.assertEqual(len(tree.rows), 65)
                        panel.query_var.set("changed")
                        panel.query_var.set("")
                    elif invalidation == "root":
                        panel._set_active_root(root / "other")
                        panel._set_active_root(root)
                    elif invalidation == "unmap":
                        host.bindings["<Unmap>"](SimpleNamespace(widget=host))
                    elif invalidation == "escape":
                        panel.cancel_tree_refresh()
                    else:
                        panel.shell.destroy()
                        poll()  # A previously dispatched callback must do nothing.
                    if invalidation != "destroy":
                        self.assertTrue(panel.tree_refresh_in_progress)
                        self.assertFalse(panel.start_tree_refresh())
                    if pending:
                        pending.pop()()
                    if invalidation != "destroy":
                        panel.shell.run_next_timer()
                    self.assertEqual(scan.call_count, int(invalidation == "options"))
                tree.run_idle_callbacks()
                self.assertFalse(panel.tree_refresh_in_progress)
                self.assertFalse(panel.shell.timers)
                self.assertIs(panel.path_by_iid, original)
                self.assertEqual(tree.get_children(""), ("root:0",))
                self.assertEqual(tuple(tree.rows), ("root:0",))
                self.assertEqual(panel.status_var.get(), "Previous workspace status" if invalidation != "destroy"
                                 else workspace_ui.language.text("Refreshing workspace…"))
                panel._record_paths_step.assert_not_called()

    # OpenAI-Codex_SourceCode03
    def test_cancelled_running_refresh_keeps_its_slot_until_the_reader_returns(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            panel, _host = self._manual_refresh_panel(root)
            original = panel.path_by_iid
            entered, release = Event(), Event()
            workers = []

            def make_thread(**options):
                worker = Thread(**options)
                workers.append(worker)
                return worker

            def scan(*_args, **_kwargs):
                entered.set()
                if not release.wait(5):
                    raise AssertionError("Test did not release the synthetic scan")
                return ((root, workspace.WorkspaceListing((), 0, True), ()),)

            with (patch.object(workspace_ui, "Thread", side_effect=make_thread),
                  patch.object(workspace_ui, "_scan_workspace_tree", side_effect=scan) as scanner):
                self.assertTrue(panel.start_tree_refresh())
                try:
                    self.assertTrue(entered.wait(5))
                    job = panel._tree_refresh
                    self.assertFalse(job.cancel_event.is_set())
                    panel.cancel_tree_refresh()
                    self.assertTrue(job.cancel_event.is_set())
                    panel.shell.run_next_timer()
                    self.assertTrue(panel.tree_refresh_in_progress)
                    self.assertFalse(panel.start_tree_refresh())
                finally:
                    release.set()
                    workers[0].join(5)
                self.assertFalse(workers[0].is_alive())
                panel.shell.run_next_timer()
                scanner.assert_called_once()
            self.assertFalse(panel.tree_refresh_in_progress)
            self.assertIs(panel.path_by_iid, original)
            self.assertEqual(panel.status_var.get(), "Previous workspace status")
            panel._record_paths_step.assert_not_called()

    def test_import_tree_prepares_bounded_hidden_rows_and_discards_stale_view(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            panel = self._import_panel(root, Mock(return_value=True))
            panel.refresh_tree(select_root=root)
            tree = panel.tree
            context = workspace_ui._WorkspaceImportContext(panel)
            panel._import_context = context
            entries = tuple(
                ("", workspace.WorkspaceEntry(f"{index}.json", root / f"{index}.json", False, 2, 0))
                for index in range(130)
            )
            listing = workspace.WorkspaceListing((), 0, False)
            scan = ((root, listing, entries),)
            iterator = panel._render_workspace_tree(
                (root,), scan, root, prefix="candidate:", import_context=context,
            )

            next(iterator)
            self.assertEqual(len(tree.rows), 65)
            self.assertEqual(tree.get_children(""), ("root:0",))
            self.assertEqual(tree.selection(), ("root:0",))
            panel.query_var.set("stale")
            with self.assertRaises(workspace.WorkspaceConflict):
                for _ in iterator:
                    pass
            tree.run_idle_callbacks()
            self.assertEqual(tuple(tree.rows), ("root:0",))
            self.assertEqual(panel.path_by_iid, {"root:0": (root, root, True)})
            self.assertLessEqual(max(tree.deleted_batch_sizes), 64)
            self.assertFalse(tree.idle_callbacks)
            self.assertFalse(tree.destroy_bindings)

    def test_destroy_cancels_pending_detached_cleanup_without_requeueing(self):
        for first_batch_completed in (False, True):
            with self.subTest(first_batch_completed=first_batch_completed):
                panel = self._import_panel(Path("synthetic-root"), Mock())
                tree = panel.tree
                rows = tuple(f"detached-{index}" for index in range(130))
                for iid in rows:
                    tree.insert("", "end", iid=iid)
                    tree.detach(iid)
                panel._discard_detached_rows(tree, iter(rows))
                teardown, = tree.destroy_bindings.values()
                teardown(SimpleNamespace(widget=FakeWidget()))
                self.assertEqual(tree.cancelled_idle, [])
                if first_batch_completed:
                    tree.run_next_idle()

                (token, callback), = tree.idle_callbacks.items()
                tree.destroy()
                self.assertEqual(tree.cancelled_idle, [token])
                self.assertFalse(tree.idle_callbacks)
                self.assertFalse(tree.destroy_bindings)
                callback()  # A callback already delivered during teardown must remain inert.
                self.assertEqual(tree.deleted_batch_sizes, [64] if first_batch_completed else [])
                self.assertFalse(tree.idle_callbacks)

    def test_destroy_during_detached_cleanup_does_not_queue_another_batch(self):
        panel = self._import_panel(Path("synthetic-root"), Mock())
        tree = panel.tree

        def delete_and_destroy(*items):
            self.assertEqual(len(items), 64)
            tree.destroy()

        with patch.object(tree, "delete", side_effect=delete_and_destroy) as delete:
            panel._discard_detached_rows(tree, iter(str(index) for index in range(65)))
            tree.run_next_idle()

        delete.assert_called_once()
        self.assertFalse(tree.idle_callbacks)
        self.assertFalse(tree.destroy_bindings)

    def test_refresh_keeps_focused_row_and_selection_by_path_when_iids_shift(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            other, root = parent / "other", parent / "game"
            other.mkdir()
            root.mkdir()
            for name in ("a.json", "b.json"):
                (root / name).write_text("{}", encoding="utf-8")
            panel = self._root_tree_panel(root)
            panel.roots.insert(0, other)
            with patch.object(panel.tree, "see", wraps=panel.tree.see) as see:
                panel.refresh_tree(select_root=root)
                self.assertEqual(panel.tree.selection(), ("root:1",))
                self.assertEqual(panel.tree.focus(), "root:1")
                see.assert_called_with("root:1")

                panel.tree.selection_set("1|a.json", "1|b.json")
                panel.tree.focus("1|b.json")
                panel.checked_paths.add((panel._key(root), panel._key(root / "a.json")))
                checked_before = panel.checked_paths.copy()
                panel.roots.remove(other)
                panel.refresh_tree()
                self.assertEqual(panel.tree.selection(), ("0|a.json", "0|b.json"))
                self.assertEqual(panel.tree.focus(), "0|b.json")
                see.assert_called_with("0|b.json")

                panel.query_var.set("a.json")
                panel.refresh_tree()
                self.assertEqual(panel.tree.selection(), ("0|a.json",))
                self.assertEqual(panel.tree.focus(), "0|a.json")
                see.assert_called_with("0|a.json")
                self.assertEqual(panel.checked_paths, checked_before)

    def _prepare_context_menu_controls(self, panel):
        panel.tree = FakeMenuTree()
        menus = []

        def create_menu(tree, **kwargs):
            menu = FakeContextMenu(tree, **kwargs)
            menus.append(menu)
            return menu

        panel.tk = SimpleNamespace(Menu=Mock(side_effect=create_menu), TclError=FakeToolkit.TclError)
        labels = (
            "Open selected", "New JSON/JSONL…", "New folder…", "Rename…", "Move…",
            "Import file…", "Import folder…", "Export file…", "Export folder…",
            "Delete to recovery…", "Undo delete",
        )
        panel.action_buttons = {label: Mock() for label in labels}
        panel.buttons = {button: Mock(return_value=True) for button in panel.action_buttons.values()}
        return menus

    def test_context_menu_uses_keyboard_focus_and_keeps_right_click_and_batch_rules(self):
        root = Path("synthetic-game")
        panel = self._root_tree_panel(root)
        menus = self._prepare_context_menu_controls(panel)
        panel._current_state = lambda: None
        panel._tree_selection_changed = Mock()
        panel._set_status = Mock()
        first, focused = "a", "b"
        for iid in (first, focused):
            panel.tree.insert("", "end", iid=iid)
            panel.path_by_iid[iid] = (root, root / f"{iid}.json", False)
        panel.tree.selection_set(first, focused)
        panel.tree.focus(focused)
        panel.tree.bbox = Mock(return_value=(4, 20, 100, 18))
        panel.tree.winfo_rootx = lambda: 10
        panel.tree.winfo_rooty = lambda: 30
        panel.tree.identify_row = Mock(return_value=first)
        panel.tree.see = Mock()
        open_button = panel.action_buttons["Open selected"]
        observed = []
        open_button.invoke.side_effect = lambda: observed.append(panel._selected_view())

        self.assertEqual(panel._keyboard_context_menu(), "break")
        menu, = menus
        panel.tree.bbox.assert_called_once_with(focused)
        panel.tree.see.assert_called_once_with(focused)
        panel.tree.identify_row.assert_not_called()
        menu.tk_popup.assert_called_once_with(14, 59)
        menu.grab_release.assert_called_once_with()
        self.assertEqual(panel.tree.selection(), (first, focused))
        panel._tree_selection_changed.assert_not_called()
        open_button.invoke.assert_not_called()
        open_action = menu.add_command.call_args_list[0].kwargs["command"]
        panel.buttons[open_button].assert_called_once_with(root, False, panel.path_by_iid[focused])

        panel.tree.focus(first)
        open_action()
        open_button.invoke.assert_not_called()
        panel.tree.focus(focused)
        open_action()
        self.assertEqual(observed, [(root, root / "b.json", False)])
        self.assertEqual(panel.tree.selection(), (focused,))
        panel._tree_selection_changed.assert_called_once_with()

        token, = panel.tree.idle_callbacks
        late_disposal = panel.tree.idle_callbacks[token]
        panel._show_context_menu(SimpleNamespace(y=7, x_root=11, y_root=13))
        ordinary = menus[1]
        panel.tree.identify_row.assert_called_once_with(7)
        self.assertEqual(panel.tree.selection(), (first,))
        self.assertEqual(panel.tree.focus(), first)
        ordinary.tk_popup.assert_called_once_with(11, 13)
        self.assertFalse(menu.winfo_exists())
        self.assertEqual(panel.tree.cancelled_idle, [token])
        late_disposal()
        open_action()
        self.assertIs(panel.context_menu, ordinary)
        self.assertEqual(tuple(panel.tree.children.values()), (ordinary,))
        self.assertEqual(observed, [(root, root / "b.json", False)])

        ordinary.add_command.call_args_list[0].kwargs["command"]()
        self.assertEqual(observed, [(root, root / "b.json", False), (root, root / "a.json", False)])
        panel.tree.run_idle_callbacks()
        self.assertFalse(ordinary.winfo_exists())
        self.assertFalse(panel.tree.children)

        panel.checked_paths.add((panel._key(root), panel._key(root / "b.json")))
        panel.selection_mode_var.set(True)
        checked_before = panel.checked_paths.copy()
        panel.tk.Menu.reset_mock()
        self.assertEqual(panel._keyboard_context_menu(), "break")
        self.assertEqual(panel._show_context_menu(SimpleNamespace(y=7)), "break")
        panel.tk.Menu.assert_not_called()
        self.assertEqual(panel.tree.selection(), (first,))
        self.assertEqual(panel.checked_paths, checked_before)
        self.assertEqual(panel._set_status.call_count, 2)

    # OpenAI-Codex_SourceCode02
    def test_right_click_on_selected_range_preserves_it_until_a_current_command(self):
        root = Path("synthetic-game")
        panel = self._root_tree_panel(root)
        menus = self._prepare_context_menu_controls(panel)
        panel._current_state = Mock(return_value=None)
        panel._tree_selection_changed = Mock()
        selected = ("one", "two")
        for iid in selected:
            panel.tree.insert("", "end", iid=iid)
            panel.path_by_iid[iid] = (root, root / f"{iid}.json", False)
        panel.tree.selection_set(*selected)
        panel.tree.focus("two")
        panel.tree.identify_row = Mock(return_value="one")
        open_button = panel.action_buttons["Open selected"]
        clicked = SimpleNamespace(y=9, x_root=25, y_root=32)

        self.assertEqual(panel._show_context_menu(clicked), "break")
        self.assertEqual(panel.tree.selection(), selected)
        self.assertEqual(panel.tree.focus(), "two")
        panel._tree_selection_changed.assert_not_called()
        menus[0].unmap()
        menus[0].unmap()
        self.assertEqual(len(panel.tree.idle_callbacks), 1)
        panel.tree.run_next_idle()
        self.assertFalse(menus[0].winfo_exists())
        self.assertFalse(panel.tree.children)
        dismissed_command = menus[0].add_command.call_args_list[0].kwargs["command"]
        dismissed_command()
        open_button.invoke.assert_not_called()
        self.assertEqual(panel.tree.selection(), selected)
        self.assertEqual(panel.tree.focus(), "two")

        self.assertEqual(panel._show_context_menu(clicked), "break")
        command = menus[1].add_command.call_args_list[0].kwargs["command"]
        panel.tree.focus("one")
        command()
        panel.tree.focus("two")
        panel.tree.selection_set("two")
        command()
        open_button.invoke.assert_not_called()
        panel.tree.selection_set(*selected)
        menus[1].unmap()
        command()  # A selected command can follow Unmap before idle runs.
        panel.tree.run_next_idle()
        self.assertFalse(menus[1].winfo_exists())
        open_button.invoke.assert_called_once()
        panel._tree_selection_changed.assert_called_once_with()
        self.assertEqual(panel.tree.selection(), ("one",))
        self.assertEqual(panel.tree.focus(), "one")
        command()
        open_button.invoke.assert_called_once()

        panel.tree.insert("", "end", iid="outside")
        panel.path_by_iid["outside"] = (root, root / "outside.json", False)
        panel.tree.selection_set(*selected)
        panel.tree.identify_row.return_value = "outside"
        self.assertEqual(panel._show_context_menu(clicked), "break")
        self.assertEqual(panel.tree.selection(), ("outside",))
        self.assertEqual(panel.tree.focus(), "outside")
        menus[2].unmap()
        panel.tree.run_next_idle()
        menus[2].add_command.call_args_list[0].kwargs["command"]()
        open_button.invoke.assert_called_once()
        self.assertFalse(panel.tree.children)

        panel.tree.selection_set(*selected)
        panel.tree.identify_row.return_value = ""
        self.assertEqual(panel._show_context_menu(clicked), "break")
        self.assertEqual(panel.tree.selection(), ())
        self.assertEqual(panel.tk.Menu.call_count, 3)

    # OpenAI-Codex_SourceCode04
    def test_native_popup_keeps_its_command_and_destroy_cancels_pending_disposal(self):
        panel = self._root_tree_panel(Path("synthetic-game"))
        menus = self._prepare_context_menu_controls(panel)
        button = panel.action_buttons["Open selected"]
        default_factory = panel.tk.Menu.side_effect

        def create_native_menu(tree, **kwargs):
            menu = default_factory(tree, **kwargs)

            def native_popup(x, y):
                menu._post(x, y)
                menu.unmap()
                tree.run_idle_callbacks()
                self.assertTrue(menu.winfo_exists())
                menu.add_command.call_args_list[0].kwargs["command"]()

            menu.tk_popup.side_effect = native_popup
            return menu

        panel.tk.Menu.side_effect = create_native_menu
        self.assertEqual(panel._post_context_menu(11, 13), "break")
        button.invoke.assert_called_once()
        self.assertTrue(menus[0].winfo_exists())
        self.assertEqual(len(panel.tree.idle_callbacks), 1)
        panel.tree.run_next_idle()
        self.assertFalse(menus[0].winfo_exists())

        panel.tk.Menu.side_effect = default_factory
        self.assertEqual(panel._post_context_menu(11, 13), "break")
        menu = menus[1]
        menu.unmap()
        token, = panel.tree.idle_callbacks
        late_disposal = panel.tree.idle_callbacks[token]
        panel.tree.destroy()
        self.assertEqual(panel.tree.cancelled_idle, [token])
        self.assertFalse(panel.tree.idle_callbacks)
        self.assertFalse(menu.winfo_exists())
        self.assertIsNone(panel.context_menu)
        self.assertFalse(panel.tree.children)
        late_disposal()
        button.invoke.assert_called_once()

    # OpenAI-Codex_SourceCode03
    def test_details_wrapper_is_explicitly_excluded_from_native_focus_order(self):
        source = Path(workspace_ui.__file__).read_text(encoding="utf-8")
        panel = next(node for node in ast.parse(source).body
                     if isinstance(node, ast.ClassDef) and node.name == "LearningWorkspacePanel")
        build = next(node for node in panel.body
                     if isinstance(node, ast.FunctionDef) and node.name == "_build")
        wrapper = next(node.value for node in build.body
                       if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "details_frame"
                               for target in node.targets))
        self.assertIsInstance(wrapper, ast.Call)
        takefocus = next(option.value for option in wrapper.keywords if option.arg == "takefocus")
        self.assertIs(ast.literal_eval(takefocus), False)

    def test_read_only_details_tab_supports_x11_and_windows_traversal(self):
        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        view = panel.details_text = Mock()
        for keysym, state, backwards in (("ISO_Left_Tab", 0, True), ("Tab", 1, True), ("Tab", 0, False)):
            with self.subTest(keysym=keysym, state=state):
                view.reset_mock()
                self.assertEqual(panel._details_keypress(SimpleNamespace(keysym=keysym, state=state)), "break")
                previous, following = view.tk_focusPrev, view.tk_focusNext
                target, unused = (previous, following) if backwards else (following, previous)
                target.assert_called_once_with()
                target.return_value.focus_set.assert_called_once_with()
                unused.assert_not_called()

        view.tk_focusPrev.return_value = None
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="ISO_Left_Tab", state=0)), "break")
        view.tk_focusNext.return_value = view
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="Tab", state=0)), "break")
        view.focus_set.assert_not_called()
        self.assertIsNone(panel._details_keypress(SimpleNamespace(keysym="c", state=4)))
        self.assertEqual(panel._details_keypress(SimpleNamespace(keysym="x", state=0)), "break")


    def test_selected_root_kind_is_localized_on_insertion_and_language_switch(self):
        # Keep user names, child rows and selection intact. OpenAI-Codex_SourceCode05.
        labels = {
            "en-US": "Selected root",
            "en-GB": "Selected root",
            "zh-HK": "所選根目錄",
            "zh-TW": "所選根目錄",
            "zh-CN": "所选根目录",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "Selected root"
            root.mkdir()
            document = root / "Selected root.json"
            document.write_text("{}", encoding="utf-8")
            child_iid = "0|Selected root.json"
            for code, label in labels.items():
                with self.subTest(action="insert", code=code):
                    panel = self._root_tree_panel(root)
                    with (
                        patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code),
                        patch.object(panel.tree, "insert", wraps=panel.tree.insert) as insert,
                    ):
                        panel.refresh_tree(select_root=root)
                    insert.assert_any_call(
                        "", "end", iid="root:0", text="Selected root",
                        values=("", label, "", ""), open=True,
                    )
                    self.assertEqual(panel.tree.rows["root:0"], ("", label, "", ""))
                    self.assertEqual(panel.path_by_iid["root:0"], (root, root, True))
                    self.assertEqual(panel.path_by_iid[child_iid], (root, document, False))

            panel.tree.selection_set(child_iid)
            child_row = panel.tree.rows[child_iid]
            paths = panel.path_by_iid.copy()
            for code, label in labels.items():
                with (
                    self.subTest(action="switch", code=code),
                    patch.object(panel.tree, "item", wraps=panel.tree.item) as update,
                ):
                    panel._refresh_root_scan_labels(code)
                    update.assert_called_once_with("root:0", values=("", label, "", ""))
                    self.assertEqual(panel.tree.rows["root:0"], ("", label, "", ""))
                    self.assertEqual(panel.tree.rows[child_iid], child_row)
                    self.assertEqual(panel.tree.selection(), (child_iid,))
                    self.assertEqual(panel.path_by_iid, paths)
            self.assertEqual(document.read_bytes(), b"{}")

    def test_child_kinds_switch_without_replacing_rows_or_rescanning(self):
        # Exercise insertion and the live locale hook. OpenAI-Codex_SourceCode05.
        cases = (
            ("en-US", "Folder", "Learning ZIP", "File"),
            ("en-GB", "Folder", "Learning ZIP", "File"),
            ("zh-HK", "資料夾", "學習 ZIP", "檔案"),
            ("zh-TW", "資料夾", "學習 ZIP", "檔案"),
            ("zh-CN", "文件夹", "学习 ZIP", "文件"),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "File").mkdir()
            (root / "Learning ZIP").write_bytes(b"no suffix")
            archive = root / "Folder.zip"
            archive.write_bytes(b"synthetic")
            for code, folder_label, zip_label, file_label in cases:
                with self.subTest(action="insert", code=code):
                    panel = self._root_tree_panel(root)
                    panel.checked_paths.add((panel._key(root), panel._key(archive)))
                    with patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code):
                        panel.refresh_tree(select_root=root)
                    self.assertEqual(panel.tree.rows["0|File"][1], folder_label)
                    self.assertEqual(panel.tree.rows["0|Folder.zip"][1], zip_label)
                    self.assertEqual(panel.tree.rows["0|Learning ZIP"][1], file_label)
                    self.assertEqual(panel.tree.rows["0|Folder.zip"][0], "[x]")

            panel.tree.selection_set("0|Folder.zip")
            original_rows = panel.tree.rows.copy()
            original_paths = panel.path_by_iid.copy()
            with patch.object(workspace, "scan_workspace") as rescan:
                for code, folder_label, zip_label, file_label in cases:
                    with self.subTest(action="switch", code=code):
                        panel._refresh_workspace_locale(code)
                        for iid, label in (("0|File", folder_label), ("0|Folder.zip", zip_label),
                                           ("0|Learning ZIP", file_label)):
                            check, _kind, size, modified = original_rows[iid]
                            self.assertEqual(panel.tree.rows[iid], (check, label, size, modified))
                        self.assertEqual(panel.tree.selection(), ("0|Folder.zip",))
                        self.assertEqual(panel.path_by_iid, original_paths)
                rescan.assert_not_called()
            self.assertEqual(archive.read_bytes(), b"synthetic")

    def test_recycle_bin_relocalizes_existing_items_without_reading_or_restoring(self):
        cases = (
            ("en-US", "Folder", "File", "Unavailable", "Recycle bin", "Original path"),
            ("en-GB", "Folder", "File", "Unavailable", "Recycle bin", "Original path"),
            ("zh-HK", "資料夾", "檔案", "不可用", "回收區", "原始路徑"),
            ("zh-TW", "資料夾", "檔案", "不可用", "回收區", "原始路徑"),
            ("zh-CN", "文件夹", "文件", "不可用", "回收站", "原始路径"),
        )
        panel = self._root_tree_panel(Path("Folder"))
        panel._parent = FakeWidget
        items = (
            {"relative_path": "File", "is_directory": True, "deleted_ns": 1_700_000_000_000_000_000},
            {"relative_path": "Folder", "is_directory": False, "deleted_ns": 10**30},
        )
        for code, folder, file, unavailable, title, heading in cases:
            with self.subTest(action="open", code=code):
                dialog = FakeDialog()
                tree = FakeTree()
                panel.tk = SimpleNamespace(Toplevel=lambda _parent: dialog, StringVar=FakeVariable)
                panel.ttk = SimpleNamespace(Treeview=lambda *_a, **_k: tree, Scrollbar=FakeWidget,
                                            Label=FakeWidget, Frame=FakeWidget, Button=FakeButton)
                with (
                    patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code),
                    patch.object(workspace, "list_recoverable_deletions", return_value=items) as listing,
                    patch.object(dialog, "title", wraps=dialog.title) as set_title,
                    patch.object(tree, "heading", wraps=tree.heading) as set_heading,
                    patch.object(tree, "insert", wraps=tree.insert) as insert,
                ):
                    panel.open_recycle_bin()
                listing.assert_called_once_with(panel.active_root)
                set_title.assert_called_with(f"{title} — Folder")
                set_heading.assert_any_call("#0", text=heading)
                real_date = tree.rows["recovery-0"][1]
                insert.assert_any_call("", "end", iid="recovery-0", text="File", values=(folder, real_date))
                insert.assert_any_call("", "end", iid="recovery-1", text="Folder", values=(file, unavailable))
        tree.selection_set("recovery-1")
        with (
            patch.object(workspace, "list_recoverable_deletions") as listing,
            patch.object(workspace, "restore_recoverable_item") as restore,
        ):
            for code, folder, file, unavailable, _title, _heading in cases:
                with self.subTest(action="switch", code=code):
                    tree._shadowplayer_refresh_choice_labels(code)
                    self.assertEqual(tree.rows["recovery-0"], (folder, real_date))
                    self.assertEqual(tree.rows["recovery-1"], (file, unavailable))
                    self.assertEqual(tree.selection(), ("recovery-1",))
            listing.assert_not_called()
            restore.assert_not_called()

    def test_workspace_dialogs_fit_verified_work_area_and_stack_translated_actions(self):
        from shadowplayer_worker.app import window_placement

        class SizedDialog(FakeDialog):
            def __init__(self, parent):
                super().__init__()
                self.tk = parent.tk

            def geometry(self, value):
                self.placement = value

            def minsize(self, width, height):
                self.minimum = width, height

        root = Path("synthetic-game")
        parent = FakeWidget()
        parent.tk = SimpleNamespace(call=lambda *args: "win32" if args[0] == "tk" else "8.6.14")
        panel = self._root_tree_panel(root)
        panel._parent = lambda: parent
        panel._current_state = lambda: {"document": SimpleNamespace(root=root, path=root / "draft.json")}
        panel._editor_text = lambda _state: '{"draft":true}'
        panel._record_paths_step = Mock()
        panel.refresh_tree = Mock()
        dialogs, lists, labels, frames, buttons, scrollbars = [], [], [], [], [], []

        def make(factory, collection):
            def create(*args, **kwargs):
                item = factory(*args, **kwargs)
                collection.append(item)
                return item
            return create

        panel.tk = SimpleNamespace(Toplevel=make(SizedDialog, dialogs), Text=FakeText, StringVar=FakeVariable)
        panel.ttk = SimpleNamespace(
            Treeview=make(FakeTree, lists), Label=make(FakeWidget, labels), Frame=make(FakeWidget, frames),
            Button=make(FakeButton, buttons), Scrollbar=make(FakeWidget, scrollbars),
        )
        item = {
            "relative_path": "draft.json", "bucket_id": "synthetic",
            "is_directory": False, "deleted_ns": 1,
        }
        codes = (
            ("en-US", "Close", "Restore selected"), ("en-GB", "Close", "Restore selected"),
            ("zh-HK", "關閉", "還原所選項目"), ("zh-TW", "關閉", "還原所選項目"),
            ("zh-CN", "关闭", "还原所选项目"),
        )
        area = (-1000, 30, -600, 480)
        with (
            patch.object(window_placement, "sys", SimpleNamespace(platform="win32")),
            patch.object(window_placement, "_windows_settings_work_area", return_value=(area, (16, 30))),
            patch.object(workspace, "open_document", return_value=SimpleNamespace(text="{}")),
            patch.object(workspace, "list_recoverable_deletions", return_value=(item,)),
            patch.object(workspace, "restore_recoverable_item", return_value=root / "draft.json") as restore,
        ):
            for code, close_text, restore_text in codes:
                with self.subTest(code=code), patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code):
                    panel.compare_current()
                    panel.open_recycle_bin()
                    compare, recycle = dialogs[-2:]
                    compare_close, restore_button, recycle_close = buttons[-3:]
                    for dialog in (compare, recycle):
                        match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", dialog.placement)
                        self.assertIsNotNone(match)
                        width, height, x, y = map(int, match.groups())
                        self.assertLessEqual(area[0], x)
                        self.assertLessEqual(area[1], y)
                        self.assertLessEqual(x + width + 16, area[2])
                        self.assertLessEqual(y + height + 30, area[3])
                        self.assertEqual(dialog.minimum, (320, 320))
                    self.assertEqual(compare_close.options["text"], close_text)
                    self.assertEqual(restore_button.options["text"], restore_text)
                    self.assertEqual(recycle_close.options["text"], close_text)
                    actions = frames[-1]
                    actions.winfo_width = lambda: 220
                    restore_button.winfo_reqwidth = lambda: 150
                    recycle_close.winfo_reqwidth = lambda: 110
                    actions.bindings["<Configure>"](SimpleNamespace())
                    self.assertEqual((restore_button.grid_options["row"], recycle_close.grid_options["row"]), (0, 1))
                    self.assertLess(actions.grid_options["row"], scrollbars[-1].grid_options["row"])
                    self.assertIn("xscrollcommand", lists[-1].options)
                    labels[-1].bindings["<Configure>"](SimpleNamespace(width=200))
                    self.assertEqual(labels[-1].options["wraplength"], 196)
                    self.assertEqual(compare.bindings["<Escape>"](SimpleNamespace()), "break")
                    self.assertTrue(compare.destroyed)

            restore.assert_not_called()
            lists[-1].selection_set("recovery-0")
            buttons[-2].invoke()
            restore.assert_called_once_with(root, "synthetic", "draft.json")
            panel._record_paths_step.assert_called_once()
            buttons[-1].invoke()
            self.assertTrue(dialogs[-1].destroyed)

    def test_workspace_dialog_borrows_existing_linux_geometry_provider(self):
        from shadowplayer_worker.app import window_placement

        panel = self._root_tree_panel(Path("synthetic-game"))
        panel.tk = SimpleNamespace(Toplevel=Mock(return_value=FakeDialog()))
        parent = FakeWidget()
        panel._parent = lambda: parent
        adapter = object()
        panel._linux_work_area_api = adapter
        with patch.object(window_placement, "configure_settings_dialog") as configure:
            dialog = panel._open_workspace_dialog("Synthetic dialog")
        configure.assert_called_once_with(parent, dialog, linux_api=adapter)

    def test_workspace_model_readiness_follows_the_selected_runtime_strategy(self):
        panel = self._root_tree_panel(Path("synthetic-game"))
        model = SimpleNamespace(sample_count=2, ready=True)
        samples = ((0.0, None, None, -0.5), (1.0, None, None, 1))
        model.trained_samples = lambda: samples
        model.recorded_samples = lambda: samples
        panel.get_model = lambda: model
        panel.get_model_source = lambda: "path/to/synthetic.zip"
        panel.get_temporal_model = lambda: SimpleNamespace(to_dict=lambda: {"algorithm": "test-temporal"})
        panel.get_temporal_runtime_policy = lambda: None
        panel.get_active_strategy = lambda: "Temporal"

        for code, state in (("en-US", "Unavailable"), ("en-GB", "Unavailable"),
                            ("zh-HK", "不可用"), ("zh-TW", "不可用"), ("zh-CN", "不可用")):
            with self.subTest(code=code), patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code):
                message = panel._active_model_message()
                self.assertEqual(message[2], ("unavailable (Temporal is selected; no fallback is used)",))
                self.assertEqual(message[4], ("Unavailable",))
                description = panel._active_model_description()
                self.assertIn(f" · {state} · ", description)
                self.assertIn("synthetic.zip", description)

        with patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "en-US"):
            model.ready = False
            panel.get_temporal_runtime_policy = lambda: object()
            temporal = panel._active_model_description()
            self.assertIn("+test-temporal", temporal)
            self.assertIn("2 samples · ready · source synthetic.zip", temporal)
            self.assertIn("left/neutral/right 1/0/1", temporal)
            panel.get_active_strategy = lambda: "PlayStyle"
            self.assertIn("2 samples · not trained / insufficient action diversity",
                          panel._active_model_description())
            panel.get_active_strategy = lambda: "Temporal"
            panel.get_model = lambda: None
            panel.get_temporal_runtime_policy = lambda: None
            self.assertIn("0 samples · Unavailable", panel._active_model_description())

    def _zip_inspection_panel(self, root, archive):
        panel = self._root_tree_panel(root)
        panel.tk = FakeToolkit
        panel.shell = FakeWidget()
        host = FakeDialog()
        host.master = None
        host.unbind = Mock()
        panel.shell.master = host
        panel.shell.winfo_toplevel = lambda: host
        panel.shell.winfo_viewable = panel.shell.winfo_exists
        panel.shell.after = host.after
        panel.shell.after_cancel = host.after_cancel
        panel.path_var = FakeVariable()
        panel.status_var = FakeVariable("Previous status")
        panel.details_var.set("Previous details")
        panel.documents = {}
        panel.path_by_iid = {
            "archive": (root, archive, False),
            "other": (root, root / "other.json", False),
        }
        panel.tree.selection_set("archive")
        panel.on_load_package = Mock(side_effect=AssertionError("Inspection must not load a model"))
        inspect_button = FakeButton(command=panel.inspect_selected)
        panel.action_buttons = {"Inspect / verify": inspect_button}
        panel._watch_zip_inspection_context()
        panel._refresh_inspect_button()
        return panel

    def test_zip_inspection_publishes_the_checked_corrupt_snapshot_without_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            archive = root / "private-name.zip"
            original = b"This fixture is not a ZIP archive."
            archive.write_bytes(original)
            panel = self._zip_inspection_panel(root, archive)
            checked = []

            def delayed_read(parent, reader, *paths, current):
                self.assertIs(parent, panel.shell)
                self.assertIs(reader, workspace.check_file_integrity)
                self.assertEqual(paths, (root, archive))
                self.assertIs(current(), True)
                host = panel.shell.master
                host.bindings["<Unmap>"](SimpleNamespace(widget=FakeWidget()))
                self.assertIs(current(), True)
                self.assertEqual(panel.details_var.get(), "Previous details")
                self.assertEqual(panel.status_var.get(), "Previous status")
                checked.append(reader(*paths))
                self.assertIs(current(), True)
                return checked[0]

            with (
                patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "en-US"),
                patch.object(learning_read_ui, "read_zip_responsively", side_effect=delayed_read) as read,
            ):
                panel.inspect_selected()
            read.assert_called_once()
            self.assertEqual(len(checked), 1)
            self.assertFalse(checked[0]["valid"])
            self.assertTrue(checked[0]["issues"])
            self.assertIn(f'SHA-256: {checked[0]["sha256"]}', panel.details_var.get())
            self.assertIn("Format/schema check: invalid", panel.details_var.get())
            self.assertIn("The ZIP did not pass validation or changed during inspection.", panel.details_var.get())
            self.assertEqual(panel.status_var.get(), "Inspected Learning ZIP without changing it.")
            self.assertNotIn(archive.name, panel.status_var.get())
            self.assertNotIn(checked[0]["issues"][0], panel.details_var.get())
            panel.on_load_package.assert_not_called()
            self.assertEqual(archive.read_bytes(), original)
            self.assertEqual(list(root.iterdir()), [archive])

    # OpenAI-Codex_SourceCode04: nested Tk requests cannot displace an active inspection.
    def test_zip_inspection_ignores_repeat_commands_and_blocks_import_until_the_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            archive = root / "archive.zip"
            original = b"Broken archive used for an integrity report."
            archive.write_bytes(original)
            panel = self._zip_inspection_panel(root, archive)
            button = panel.action_buttons["Inspect / verify"]

            def read(parent, reader, *paths, current):
                self.assertIs(parent, panel.shell)
                self.assertIs(current(), True)
                ticket = panel._zip_inspection
                self.assertIsNotNone(ticket)
                self.assertEqual(button.options["state"], "disabled")
                self.assertFalse(panel._inspect_ready((root, archive, False)))
                button.invoke()  # A command already queued may reach the handler.
                self.assertIsNone(panel._inspect_zip(root, archive))
                chooser = Mock(side_effect=AssertionError("Inspection must block import"))
                self.assertFalse(panel._run_workspace_import(chooser))
                chooser.assert_not_called()
                self.assertIs(panel._zip_inspection, ticket)
                self.assertIs(current(), True)
                self.assertEqual(panel.status_var.get(), "Previous status")
                return reader(*paths)

            with (
                patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "en-US"),
                patch.object(learning_read_ui, "read_zip_responsively", side_effect=read) as read_once,
            ):
                button.invoke()
            read_once.assert_called_once()
            self.assertEqual(button.options["state"], "normal")
            self.assertIsNone(panel._zip_inspection)
            self.assertIn("Format/schema check: invalid", panel.details_var.get())
            self.assertEqual(panel.status_var.get(), "Inspected Learning ZIP without changing it.")
            panel.on_load_package.assert_not_called()
            self.assertEqual(archive.read_bytes(), original)

    def test_cancelled_zip_keeps_inspect_disabled_until_reader_releases_its_slot(self):
        root = Path("Folder")
        panel = self._zip_inspection_panel(root, root / "archive.zip")
        button = panel.action_buttons["Inspect / verify"]
        host = panel.shell.master

        def cancel_reader(*_args, current):
            self.assertIs(current(), True)
            read_in_progress.return_value = True
            raise learning_read_ui.ZipReadCancelled

        with (
            patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "en-US"),
            patch.object(learning_read_ui, "read_in_progress", return_value=False) as read_in_progress,
            patch.object(learning_read_ui, "read_zip_responsively", side_effect=cancel_reader) as read,
        ):
            button.invoke()
            self.assertIsNone(panel._zip_inspection)
            self.assertEqual(panel.status_var.get(), "ZIP inspection cancelled.")
            self.assertEqual(button.options["state"], "disabled")
            self.assertEqual(len(host.timers), 1)
            button.invoke()
            read.assert_called_once()
            host.run_next_timer()
            self.assertEqual(button.options["state"], "disabled")
            self.assertEqual(len(host.timers), 1)
            read_in_progress.return_value = False
            host.run_next_timer()
            self.assertEqual(button.options["state"], "normal")
            self.assertEqual(host.timers, {})

    def test_active_import_blocks_inspection_and_destroy_cancels_its_shared_slot_check(self):
        from shadowplayer_worker.app import learning_import_ui

        root = Path("Folder")
        panel = self._zip_inspection_panel(root, root / "archive.zip")
        button = panel.action_buttons["Inspect / verify"]
        host = panel.shell.master
        with (
            patch.object(learning_import_ui, "import_in_progress", return_value=True),
            patch.object(learning_read_ui, "read_zip_responsively") as read,
        ):
            button.invoke()
            self.assertEqual(button.options["state"], "disabled")
            self.assertIsNone(getattr(panel, "_zip_inspection", None))
            self.assertEqual(panel.status_var.get(), "Previous status")
            read.assert_not_called()
            self.assertEqual(len(host.timers), 1)
            _delay, late_callback = next(iter(host.timers.values()))
            panel.shell.bindings["<Destroy>"](SimpleNamespace(widget=panel.shell))
            panel.shell.destroy()
            self.assertEqual(host.timers, {})
            late_callback()
            self.assertEqual(host.timers, {})
            self.assertEqual(button.options["state"], "disabled")

    def test_zip_inspection_does_not_read_a_disconnected_root(self):
        root = Path("Folder")
        panel = self._zip_inspection_panel(root, root / "archive.zip")
        panel.roots.clear()
        with patch.object(learning_read_ui, "read_zip_responsively") as read:
            panel.inspect_selected()
        read.assert_not_called()
        self.assertEqual(panel.status_var.get(), "Previous status")
        self.assertEqual(panel.details_var.get(), "Previous details")

    def test_zip_inspection_reports_cancel_busy_and_failed_in_five_languages(self):
        outcomes = (
            (learning_read_ui.ZipReadCancelled, (
                "ZIP inspection cancelled.", "ZIP inspection cancelled.",
                "已取消檢查 ZIP。", "已取消檢查 ZIP。", "已取消检查 ZIP。",
            )),
            (learning_read_ui.ZipReadBusy, (
                "Another ZIP is being read. Try again when it finishes.",
                "Another ZIP is being read. Try again when it finishes.",
                "正在讀取另一個 ZIP，請在完成後再試。", "正在讀取另一個 ZIP，請在完成後再試。",
                "正在读取另一个 ZIP，请在完成后重试。",
            )),
            (learning_read_ui.ZipReadFailed, (
                "The ZIP could not be checked. The file was not changed.",
                "The ZIP could not be checked. The file was not changed.",
                "無法檢查 ZIP。檔案未變更。", "無法檢查 ZIP。檔案未變更。",
                "无法检查 ZIP。文件未更改。",
            )),
        )
        locales = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        root = Path("Folder")
        for failure, messages in outcomes:
            for code, expected in zip(locales, messages, strict=True):
                with self.subTest(failure=failure, code=code):
                    panel = self._zip_inspection_panel(root, root / "archive.zip")
                    with (
                        patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", code),
                        patch.object(learning_read_ui, "read_zip_responsively", side_effect=failure),
                        patch.object(workspace, "check_file_integrity") as inspect,
                    ):
                        panel.inspect_selected()
                    self.assertEqual(panel.status_var.get(), expected)
                    self.assertEqual(panel.details_var.get(), "Previous details")
                    self.assertIsNone(panel._zip_inspection)
                    self.assertEqual(panel.action_buttons["Inspect / verify"].options["state"], "normal")
                    inspect.assert_not_called()
                    panel.on_load_package.assert_not_called()

    def test_zip_inspection_drops_late_reports_and_errors_after_workspace_changes(self):
        root = Path("Folder")
        archive = root / "archive.zip"

        def change_selection(panel):
            for item in ("other", "archive"):
                panel.tree.selection_set(item)
                panel._tree_selection_changed()

        def change_filter(panel):
            for value in ("JSON", "All files"):
                panel.filter_var.set(value)

        def change_mode(panel):
            for active in (True, False):
                panel.selection_mode_var.set(active)

        def change_root(panel):
            for folder in (root / "different", root):
                panel._set_active_root(folder)

        def hide_and_return(panel):
            host = panel.shell.master
            host.bindings["<Unmap>"](SimpleNamespace(widget=host))

        def close_panel(panel):
            panel.shell.bindings["<Destroy>"](SimpleNamespace(widget=panel.shell))
            panel.shell.destroy()

        def change_feedback(panel):
            panel.status_var.set("A newer operation reported its status")

        for change in (change_selection, change_filter, change_mode, change_root,
                       hide_and_return, close_panel, change_feedback):
            for cancelled in (False, True):
                with self.subTest(change=change.__name__, cancelled=cancelled):
                    panel = self._zip_inspection_panel(root, archive)
                    latest = []

                    def late_result(_parent, _reader, *_paths, current):
                        self.assertIs(current(), True)
                        change(panel)
                        latest.extend((panel.status_var.get(), panel.details_var.get()))
                        self.assertIs(current(), False)
                        panel.inspect_selected()
                        self.assertEqual([panel.status_var.get(), panel.details_var.get()], latest)
                        if cancelled:
                            raise learning_read_ui.ZipReadCancelled
                        return {"late": True}

                    with patch.object(learning_read_ui, "read_zip_responsively", side_effect=late_result) as read:
                        panel.inspect_selected()
                    read.assert_called_once()
                    self.assertEqual([panel.status_var.get(), panel.details_var.get()], latest)
                    self.assertIsNone(panel._zip_inspection)
                    panel.on_load_package.assert_not_called()

    def test_report_statistics_relocalize_without_reopening_files_or_translating_values(self):
        root = Path("Folder")
        document = root / "File.jsonl"
        panel = self._root_tree_panel(root)
        panel.status_var = FakeVariable()
        panel.documents = {}
        panel._selected_view = lambda: (root, document, False)
        report = {
            "format": "JSONL", "size_bytes": 30, "sha256": "a" * 64,
            "valid": False, "record_count": 2, "model": None, "issues": ("Folder {0}",),
        }
        cases = (
            ("en-US", "Nonblank rows: 2", "Format/schema check: invalid"),
            ("en-GB", "Nonblank rows: 2", "Format/schema check: invalid"),
            ("zh-HK", "非空白資料列：2", "格式／結構檢查：無效"),
            ("zh-TW", "非空白資料列：2", "格式／結構檢查：無效"),
            ("zh-CN", "非空白数据行：2", "格式／结构检查：无效"),
        )
        with (
            patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "zh-CN"),
            patch.object(workspace, "check_file_integrity", return_value=report) as inspect,
            patch.object(learning_read_ui, "read_zip_responsively") as read_zip,
        ):
            panel.inspect_selected()
            self.assertIn("非空白数据行：2", panel.details_var.get())
            for code, rows, verdict in cases:
                with self.subTest(code=code):
                    panel._refresh_workspace_locale(code)
                    self.assertIn(rows, panel.details_var.get())
                    self.assertIn(verdict, panel.details_var.get())
                    self.assertIn("Folder {0}", panel.details_var.get())
                    self.assertIn(report["sha256"], panel.details_var.get())
                    self.assertEqual(panel._selected_view(), (root, document, False))
            inspect.assert_called_once_with(root, document)
            read_zip.assert_not_called()

    def test_workspace_summary_switches_locale_without_rescanning(self):
        panel = self._root_tree_panel(Path("Folder"))
        panel.status_var = FakeVariable()
        panel.get_model = None
        panel.get_active_strategy = None
        panel.shell = SimpleNamespace(winfo_exists=lambda: True, winfo_viewable=lambda: True)
        summary = {
            "files_scanned": 6, "bytes_scanned": 512, "valid_json_files": 1, "invalid_json_files": 0,
            "jsonl_records": 3, "jsonl_invalid_lines": 1, "valid_models": 0, "invalid_models": 1,
            "model_samples": 0, "valid_sqlite_databases": 1, "invalid_sqlite_databases": 0,
            "sqlite_rows": 12, "model_action_counts": {-1: 4, 0: 5, 1: 6},
            "visual_examples": 0, "visual_labels": 0, "visual_datasets": 0, "visual_projects": 0,
            "skipped_files": 2, "skipped_sensitive": 1, "skipped_links": 0,
            "model_continuous_action_min": -0.25, "model_continuous_action_max": 0.5,
            "truncated": True,
        }
        cases = (
            ("en-US", "JSONL: 3 nonblank rows / 1 invalid rows", "1 valid / 0 invalid · 12 rows"),
            ("en-GB", "JSONL: 3 nonblank rows / 1 invalid rows", "1 valid / 0 invalid · 12 rows"),
            ("zh-HK", "JSONL：3 筆非空白列／1 筆無效列", "1 個有效／0 個無效 · 12 筆資料列"),
            ("zh-TW", "JSONL：3 筆非空白列／1 筆無效列", "1 個有效／0 個無效 · 12 筆資料列"),
            ("zh-CN", "JSONL：3 条非空行／1 条无效行", "1 个有效／0 个无效 · 12 条数据行"),
        )
        with (
            patch.object(workspace_ui.language, "_CURRENT_LANGUAGE", "zh-HK"),
            patch.object(workspace, "summarize_workspace", return_value=summary) as summarize,
            patch.object(learning_read_ui, "read_workspace_responsively",
                         side_effect=lambda _shell, reader, root, *, current: reader(root) if current() else None) as read,
        ):
            panel.analyze_workspace()
            read.assert_called_once()
            self.assertEqual(read.call_args.args, (panel.shell, summarize, panel.active_root))
            self.assertIn(cases[2][1], panel.details_var.get())
            for code, jsonl, sqlite in cases:
                with self.subTest(code=code):
                    panel._refresh_workspace_locale(code)
                    self.assertIn(jsonl, panel.details_var.get())
                    self.assertIn(sqlite, panel.details_var.get())
                    self.assertIn("4/5/6", panel.details_var.get())
                    self.assertIn("-0.250", panel.details_var.get())
                    self.assertIn("+0.500", panel.details_var.get())
            summarize.assert_called_once_with(panel.active_root)

    # OpenAI-Codex_SourceCode04: a later action must retain its status and draft.
    def test_workspace_analysis_discards_late_results_and_keeps_drafts(self):
        panel = self._root_tree_panel(Path("Folder"))
        panel.shell = SimpleNamespace(winfo_exists=lambda: True, winfo_viewable=lambda: True)
        panel.status_var = FakeVariable()
        draft = object()
        panel.documents = {"draft": draft}
        original_details = panel.details_var.get()

        def finish_late(_shell, _reader, root, *, current):
            self.assertEqual(root, Path("Folder"))
            self.assertTrue(current())
            panel._set_status("Saved by another action")
            self.assertFalse(current())
            return {"stale": True}

        with patch.object(learning_read_ui, "read_workspace_responsively", side_effect=finish_late) as read:
            panel.analyze_workspace()
        read.assert_called_once()
        self.assertEqual(panel.status_var.get(), "Saved by another action")
        self.assertEqual(panel.details_var.get(), original_details)
        self.assertIs(panel.documents["draft"], draft)
        self.assertIsNone(panel._workspace_analysis)

    def test_workspace_analysis_cancel_timeout_busy_and_failure_are_fixed_and_preserve_details(self):
        panel = self._root_tree_panel(Path("Folder"))
        panel.shell = SimpleNamespace(winfo_exists=lambda: True, winfo_viewable=lambda: True)
        panel.status_var = FakeVariable()
        original_details = panel.details_var.get()
        cases = (
            (learning_read_ui.ZipReadCancelled("private"), "Workspace analysis cancelled."),
            (learning_read_ui.WorkspaceReadTimeout("private"), "Workspace analysis timed out. No files were changed."),
            (learning_read_ui.ZipReadBusy("private"), "A workspace read is already in progress. Try again when it finishes."),
            (learning_read_ui.ZipReadFailed("private"), "Workspace analysis could not be completed. No files were changed."),
        )
        for error, message in cases:
            with self.subTest(error=type(error).__name__), patch.object(
                learning_read_ui, "read_workspace_responsively", side_effect=error,
            ):
                panel.analyze_workspace()
                self.assertEqual(panel.status_var.get(), workspace_ui.language.text(message))
                self.assertEqual(panel.details_var.get(), original_details)
                self.assertIsNone(panel._workspace_analysis)

    def test_unreadable_root_is_distinct_from_empty_and_clears_after_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            panel = self._root_tree_panel(root)
            with patch.object(workspace, "scan_workspace", side_effect=PermissionError("private root")):
                panel.refresh_tree(select_root=root)
            self.assertEqual(panel.tree.rows["root:0"][1], "Unreadable root")
            self.assertEqual(panel.details_var.get(),
                             "This workspace folder could not be read. Refresh to try again.")
            panel._refresh_root_scan_labels("zh-HK")
            self.assertEqual(panel.tree.rows["root:0"][1], "無法讀取的根目錄")
            panel.refresh_tree(select_root=root)
            self.assertEqual(panel.tree.rows["root:0"][1], "Selected root")
            self.assertEqual(panel._unreadable_root_keys, set())
            self.assertIn("Workspace root selected", panel.details_var.get())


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


# OpenAI-Codex_SourceCode04: Model notebook ownership and late editor callbacks without Tk.
class WorkspaceOwnedFrameLifecycleTests(unittest.TestCase):
    def make_panel(self):
        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.tk = panel.ttk = FakeToolkit
        panel.shell = FakeDialog()
        panel.editor_tabs = FakeNotebook()
        panel.documents, panel.states_by_tab = {}, {}
        panel.database_panels, panel.step_views = {}, {}
        panel.active_root = Path("synthetic")
        panel._root_display_label = lambda root: root.name
        panel._update_controls = Mock()
        panel._show_workspace_pane = Mock()
        panel._sync_dirty = Mock()
        panel._record_draft_step = Mock()
        panel._editor_tab_changed = Mock()
        panel._set_status = Mock()
        return panel

    def open_text(self, panel, name):
        path = panel.active_root / name
        panel._create_editor(SimpleNamespace(path=path, root=panel.active_root, text="{}"))
        return panel.documents[panel._key(path)]

    def test_text_and_placeholder_frames_close_without_late_callbacks(self):
        panel = self.make_panel()
        panel._show_empty_editor()
        placeholder = panel._empty_editor_frame
        first = self.open_text(panel, "first.json")
        self.assertTrue(placeholder.destroyed)
        second = self.open_text(panel, "second.jsonl")
        panel.editor_tabs.select(first["tab"])
        first["editor"].insert("1.0", "draft")
        token = first["draft_step_after_id"]
        late_callback = panel.shell.timers[token][1]
        cancelled = SimpleNamespace(resolve=Mock(return_value=False))
        panel._close_current_tab(cancelled)
        cancelled.resolve.assert_called_once()
        self.assertFalse(first["frame"].destroyed)
        self.assertIn(token, panel.shell.timers)
        approved = SimpleNamespace(resolve=Mock(return_value=True))
        panel._close_current_tab(approved)
        approved.resolve.assert_called_once()
        self.assertTrue(first["frame"].destroyed)
        self.assertNotIn(token, panel.shell.timers)
        self.assertFalse(second["frame"].destroyed)
        late_callback()
        panel._record_draft_step.assert_not_called()
        reopened = self.open_text(panel, "first.json")
        panel._close_state_now(first)
        self.assertIs(panel.documents[panel._key(reopened["document"].path)], reopened)
        self.assertFalse(reopened["frame"].destroyed)
        panel._close_state_now(reopened)
        panel._close_state_now(second)
        for _ in range(3):
            empty = panel._empty_editor_frame
            state = self.open_text(panel, "repeat.json")
            self.assertTrue(empty.destroyed)
            panel._close_state_now(state)
            self.assertTrue(state["frame"].destroyed)
            self.assertEqual(tuple(panel.editor_tabs.children), (panel.empty_tab_id,))

    def test_database_and_steps_destroy_only_approved_owned_frames(self):
        panel = self.make_panel()
        root = panel.active_root
        with (
            patch.object(database_ui.LearningDatabaseEditor, "_build"),
            patch.object(database_ui.LearningDatabaseEditor, "refresh_rows"),
            patch.object(steps_ui.LearningStepsView, "_build"),
            patch.object(steps_ui.LearningStepsView, "refresh"),
        ):
            database = database_ui.LearningDatabaseEditor(panel, root, root / "data.sqlite3", None, Mock())
            view = steps_ui.LearningStepsView(panel, root, "game", None)
        key = panel._key(database.path)
        panel.database_panels[key] = database
        panel.step_views[view.game_id] = view
        database._row_close_guard = Mock(return_value=False)
        self.assertFalse(database.close())
        database._row_close_guard.assert_called_once()
        self.assertFalse(database.frame.destroyed)
        self.assertIn(database.tab, panel.editor_tabs.tabs())
        self.assertIs(panel.database_panels[key], database)
        database._row_close_guard = Mock(return_value=True)
        self.assertTrue(database.close())
        self.assertTrue(database.frame.destroyed)
        self.assertFalse(view.frame.destroyed)
        self.assertNotIn(key, panel.database_panels)
        changed = panel._editor_tab_changed.call_count
        self.assertTrue(database.close())
        self.assertEqual(panel._editor_tab_changed.call_count, changed)
        view.close()
        self.assertTrue(view.frame.destroyed)
        self.assertNotIn(view.game_id, panel.step_views)
        changed = panel._editor_tab_changed.call_count
        view.close()
        view.refresh()
        view._selection_changed()
        self.assertEqual(panel._editor_tab_changed.call_count, changed)


class WorkspaceTextEditorInteractionTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01: exercise the local Text bindings without a display.
    def make_editor(self, *, windowing="x11", text_factory=FakeToolkit.Text):
        code = workspace_ui.language.current()
        workspace_ui.language.select("en-US")
        self.addCleanup(workspace_ui.language.select, code)
        panel = workspace_ui.LearningWorkspacePanel.__new__(workspace_ui.LearningWorkspacePanel)
        panel.editor_tabs = FakeNotebook()
        panel.documents, panel.states_by_tab = {}, {}
        panel.active_root = Path("game")
        panel.status_var = FakeVariable()
        panel._confirming_pending_changes = False
        panel._editor_context_menu_widget = None
        panel._remove_empty_editor = Mock()
        panel._root_display_label = lambda _root: "Synthetic"
        panel._update_controls = Mock()
        panel._record_draft_step = Mock()
        panel._record_step = Mock()
        panel._steps_api = lambda: steps
        panel._schedule_draft_step = Mock()
        panel._save_state = Mock()
        panel.ttk = FakeToolkit

        def make_menu(editor, **options):
            menu = FakeContextMenu(editor, **options)
            menu.master = editor
            menu.grab_current = lambda: editor.grab_current()
            menu.tk = editor.tk
            return menu

        panel.tk = SimpleNamespace(
            Text=text_factory, StringVar=FakeToolkit.StringVar,
            TclError=FakeToolkit.TclError, Menu=Mock(side_effect=make_menu),
        )
        panel._create_editor(SimpleNamespace(
            path=panel.active_root / "data.json", root=panel.active_root, text="{}",
        ))
        state = panel._current_state()
        editor = state["editor"]
        window = object()
        focus = [editor]
        idle = []
        editor.cget = lambda name: editor.options.get(name, "normal")
        editor.winfo_viewable = lambda: not editor.destroyed
        editor.winfo_toplevel = lambda: window
        editor.focus_displayof = lambda: focus[0]
        editor.focus_set = Mock(side_effect=lambda: focus.__setitem__(0, editor))
        editor.winfo_rootx = lambda: 20
        editor.winfo_rooty = lambda: 30
        editor.bbox = lambda _index: (1, 2, 8, 12)
        editor.grab_current = Mock(return_value=None)
        editor.compare = Mock(side_effect=lambda *_args: bool(editor.get()))
        editor.tag_ranges = Mock(return_value=())
        editor.history_available = {"canundo": True, "canredo": False}

        def tk_call(*args):
            if args == ("tk", "windowingsystem"):
                return windowing
            if args[:2] == (str(editor), "edit"):
                return editor.history_available[args[2]]
            if args[0] == "::tk::MenuUnpost":
                self.assertIs(editor.grab_current(), editor.children[args[1]])
                editor.grab_current.return_value = None
                editor.children[args[1]].unmap()
                return None
            raise AssertionError(f"Unexpected Tk command: {args!r}")

        editor.tk = SimpleNamespace(call=Mock(side_effect=tk_call), getboolean=bool)
        editor.event_generate = Mock()
        editor.clipboard_get = Mock(side_effect=FakeToolkit.TclError("Empty clipboard"))
        editor.selection_get = Mock(side_effect=AssertionError("Selection was read before dispatch"))

        def schedule_idle(callback):
            idle.append(callback)
            return callback

        editor.after_idle = Mock(side_effect=schedule_idle)
        editor.after_cancel = Mock(side_effect=idle.remove)
        return panel, state, editor, focus, idle

    def test_open_editor_resets_loaded_undo_and_ctrl_tab_only_moves_focus(self):
        panel, state, editor, focus, _idle = self.make_editor()
        self.assertEqual(editor.undo_baselines, ["{}"])
        self.assertNotIn("<Tab>", editor.bindings)
        self.assertNotIn("<Shift-Tab>", editor.bindings)
        next_widget, previous_widget = Mock(), Mock()
        for target in (next_widget, previous_widget):
            target.winfo_toplevel.return_value = editor.winfo_toplevel()
            target.winfo_viewable.return_value = True
        editor.tk_focusNext = lambda: next_widget
        editor.tk_focusPrev = lambda: previous_widget
        event = SimpleNamespace(widget=editor)
        self.assertEqual(editor.bindings["<Control-Tab>"](event), "break")
        for sequence in ("<Control-Shift-Tab>", "<Control-ISO_Left_Tab>"):
            self.assertEqual(editor.bindings[sequence](event), "break")
        next_widget.focus_set.assert_called_once_with()
        self.assertEqual(previous_widget.focus_set.call_count, 2)
        focus[0] = next_widget
        editor.bindings["<Control-Tab>"](event)
        next_widget.focus_set.assert_called_once_with()
        self.assertIs(panel._current_state(), state)
        self.assertEqual(editor.get(), "{}")
        panel._record_step.assert_not_called()

    def test_editor_and_line_numbers_share_the_vertical_view_after_scrolling_and_edits(self):
        scrollbars = {}

        def make_scrollbar(*args, **kwargs):
            scrollbar = FakeWidget(*args, **kwargs)
            scrollbar.set = Mock()
            scrollbars[kwargs["orient"]] = scrollbar
            return scrollbar

        with patch.object(FakeToolkit, "Scrollbar", side_effect=make_scrollbar):
            panel, state, editor, _focus, _idle = self.make_editor()
        numbers = state["numbers"]
        vertical_bar = scrollbars["vertical"]
        self.assertEqual(numbers.get(), "1")
        self.assertEqual(editor.yview(), (0.0, 1.0))
        self.assertEqual(numbers.yview(), editor.yview())

        editor.insert("end", "\n \n \n ")
        self.assertEqual(numbers.get(), "1\n2\n3\n4")
        editor.vertical_viewport_fraction = numbers.vertical_viewport_fraction = 0.25
        vertical_bar.options["command"]("moveto", "0.5")
        self.assertEqual(editor.yview(), (0.5, 0.75))
        self.assertEqual(numbers.yview(), editor.yview())
        vertical_bar.set.assert_called_once_with(0.5, 0.75)

        numbers.yview_moveto("0.0")
        self.assertNotEqual(numbers.yview(), editor.yview())
        editor.insert("end", "\n ")
        self.assertEqual(numbers.get(), "1\n2\n3\n4\n5")
        self.assertEqual(numbers.yview(), editor.yview())
        self.assertEqual(numbers.options["state"], "disabled")

        for sequence in ("<KeyRelease>", "<ButtonRelease-1>"):
            with self.subTest(sequence=sequence):
                numbers.yview_moveto("0.0")
                editor.bindings[sequence](SimpleNamespace(widget=editor))
                self.assertEqual(numbers.yview(), editor.yview())
        panel._record_step.assert_not_called()

    def test_text_menu_uses_only_current_selection_and_records_undo_as_draft(self):
        panel, state, editor, _focus, idle = self.make_editor()
        editor.insert("end", " ")
        editor.edit_undo = Mock(side_effect=lambda: setattr(editor, "value", "{}"))
        event = SimpleNamespace(widget=editor)
        self.assertEqual(editor.bindings["<Shift-F10>"](event), "break")
        menu = panel._editor_context_menu_widget
        menu.tk_popup.assert_called_once_with(21, 44)
        entries = {call.kwargs["label"]: call.kwargs for call in menu.add_command.call_args_list}
        self.assertEqual(set(entries), {"Undo", "Redo", "Cut", "Copy", "Paste", "Select all"})
        for label in ("Cut", "Copy", "Redo"):
            self.assertEqual(entries[label]["state"], "disabled")
        entries["Cut"]["command"]()
        editor.event_generate.assert_not_called()
        entries["Undo"]["command"]()
        editor.edit_undo.assert_called_once_with()
        self.assertFalse(state["dirty"])
        self.assertEqual(panel._record_step.call_args.args[0], "undo_draft")
        self.assertEqual(panel._record_step.call_args.kwargs["scope"], "draft")
        entries["Paste"]["command"]()
        editor.event_generate.assert_not_called()
        idle.pop()()
        self.assertIsNone(panel._editor_context_menu_widget)

        editor.tag_ranges.return_value = ("1.0", "1.1")
        self.assertEqual(editor.bindings["<Button-3>"](
            SimpleNamespace(widget=editor, x_root=80, y_root=100),
        ), "break")
        menu = panel._editor_context_menu_widget
        menu.tk_popup.assert_called_once_with(80, 100)
        entries = {call.kwargs["label"]: call.kwargs for call in menu.add_command.call_args_list}
        self.assertEqual(entries["Copy"]["state"], "normal")
        editor.event_generate.assert_not_called()
        entries["Copy"]["command"]()
        editor.event_generate.assert_called_once_with("<<Copy>>")
        panel._save_state.assert_not_called()

    def test_text_menu_escape_or_stale_context_blocks_commands_and_disposes_once(self):
        for cause in ("escape", "lost_focus", "changed_tab", "import", "read_only"):
            with self.subTest(cause=cause):
                panel, state, editor, focus, idle = self.make_editor()
                editor.bindings["<Shift-F10>"](SimpleNamespace(widget=editor))
                menu = panel._editor_context_menu_widget
                paste = next(call.kwargs["command"] for call in menu.add_command.call_args_list
                             if call.kwargs["label"] == "Paste")
                if cause == "escape":
                    focus[0] = menu
                    menu.bindings["<Escape>"](SimpleNamespace(widget=menu))
                elif cause == "lost_focus":
                    focus[0] = None
                elif cause == "changed_tab":
                    panel.editor_tabs.select(FakeWidget())
                elif cause == "import":
                    panel._import_context = object()
                elif cause == "read_only":
                    editor.configure(state="disabled")
                paste()
                if cause != "escape":
                    idle.pop()()
                paste()
                editor.event_generate.assert_not_called()
                self.assertIsNone(panel._editor_context_menu_widget)
                self.assertTrue(menu.destroyed)
                self.assertEqual(idle, [])
                if cause == "escape":
                    self.assertIs(focus[0], editor)
                else:
                    editor.focus_set.assert_not_called()
                self.assertIs(state["editor"], editor)
                panel._save_state.assert_not_called()

    def test_empty_text_menu_passes_paste_to_tk_without_reading_the_clipboard(self):
        panel, state, editor, _focus, idle = self.make_editor()
        editor.delete("1.0", "end")
        editor.history_available.update(canundo=False, canredo=False)
        editor.tag_ranges.return_value = ("1.0", "end")  # Tk may include the implicit final newline.
        editor.bindings["<Shift-F10>"](SimpleNamespace(widget=editor))
        menu = panel._editor_context_menu_widget
        entries = {call.kwargs["label"]: call.kwargs for call in menu.add_command.call_args_list}
        self.assertEqual(entries["Paste"]["state"], "normal")
        for label in ("Undo", "Redo", "Cut", "Copy", "Select all"):
            self.assertEqual(entries[label]["state"], "disabled")
        editor.clipboard_get.assert_not_called()
        editor.selection_get.assert_not_called()
        editor.event_generate.assert_not_called()

        # The native event may do nothing when Tk cannot obtain clipboard text.
        entries["Paste"]["command"]()
        idle.pop()()
        editor.event_generate.assert_called_once_with("<<Paste>>")
        editor.clipboard_get.assert_not_called()
        editor.selection_get.assert_not_called()
        self.assertEqual(editor.get(), "")
        self.assertTrue(state["dirty"])
        self.assertIsNone(panel._editor_context_menu_widget)
        panel._save_state.assert_not_called()

    def test_empty_text_menu_can_dispatch_available_draft_history(self):
        for label, operation, step in (("Undo", "canundo", "undo_draft"),
                                       ("Redo", "canredo", "redo_draft")):
            with self.subTest(label=label):
                panel, state, editor, _focus, idle = self.make_editor()
                editor.delete("1.0", "end")
                restored = '{"restored":1}'
                editor.edit_undo = editor.edit_redo = Mock(
                    side_effect=lambda: setattr(editor, "value", restored),
                )
                editor.history_available.update(canundo=False, canredo=False)
                editor.history_available[operation] = True
                editor.bindings["<Shift-F10>"](SimpleNamespace(widget=editor))
                menu = panel._editor_context_menu_widget
                entries = {call.kwargs["label"]: call.kwargs for call in menu.add_command.call_args_list}
                self.assertEqual(entries[label]["state"], "normal")
                entries[label]["command"]()
                idle.pop()()
                self.assertEqual(editor.get(), restored)
                self.assertTrue(state["dirty"])
                self.assertEqual(panel._record_step.call_args.args[0], step)
                editor.event_generate.assert_not_called()
                panel._save_state.assert_not_called()

    def test_editor_escape_unposts_its_own_grab_and_cancels_disposal(self):
        panel, _state, editor, focus, idle = self.make_editor()
        event = SimpleNamespace(widget=editor)
        editor.bindings["<Shift-F10>"](event)
        menu = panel._editor_context_menu_widget
        menu.grab_release.assert_not_called()
        editor.grab_current.return_value = menu
        focus[0] = menu
        self.assertEqual(editor.bindings["<Escape>"](event), "break")
        editor.tk.call.assert_any_call("::tk::MenuUnpost", str(menu))
        editor.after_cancel.assert_called_once()
        self.assertEqual(idle, [])
        self.assertTrue(menu.destroyed)
        self.assertIsNone(editor.grab_current())
        self.assertIsNone(panel._editor_context_menu_widget)
        self.assertIs(focus[0], editor)
        self.assertIsNone(editor.bindings["<Escape>"](event))

    def test_x11_focus_loss_retires_menu_without_reclaiming_focus(self):
        panel, _state, editor, focus, idle = self.make_editor()
        editor.bindings["<Shift-F10>"](SimpleNamespace(widget=editor))
        menu = panel._editor_context_menu_widget
        editor.grab_current.return_value = menu
        focus[0] = editor
        menu.bindings["<FocusOut>"](SimpleNamespace(widget=menu))
        idle.pop()()
        self.assertIs(panel._editor_context_menu_widget, menu)

        focus[0] = None
        menu.bindings["<FocusOut>"](SimpleNamespace(widget=menu))
        idle.pop()()
        editor.focus_set.assert_not_called()
        self.assertTrue(menu.destroyed)
        self.assertIsNone(panel._editor_context_menu_widget)
        self.assertIsNone(editor.grab_current())
        self.assertEqual(idle, [])

    def test_win32_native_return_retires_menu_without_waiting_for_unmap(self):
        panel, _state, editor, focus, idle = self.make_editor(windowing="win32")
        editor.bindings["<Shift-F10>"](SimpleNamespace(widget=editor))
        menu = panel._editor_context_menu_widget
        self.assertEqual(len(idle), 1)
        idle.pop()()
        self.assertTrue(menu.destroyed)
        self.assertIsNone(panel._editor_context_menu_widget)
        self.assertIsNone(editor.grab_current())
        self.assertIs(focus[0], editor)

    def test_unknown_x11_keysym_keeps_standard_reverse_traversal(self):
        class WithoutX11Keysym(FakeText):
            def bind(self, sequence, callback, add=None):
                if sequence == "<Control-ISO_Left_Tab>":
                    raise FakeToolkit.TclError("unknown keysym")
                super().bind(sequence, callback, add=add)

        _panel, _state, editor, _focus, _idle = self.make_editor(
            text_factory=WithoutX11Keysym, windowing="win32",
        )
        previous = Mock()
        previous.winfo_toplevel.return_value = editor.winfo_toplevel()
        previous.winfo_viewable.return_value = True
        editor.tk_focusPrev = lambda: previous
        event = SimpleNamespace(widget=editor)
        self.assertNotIn("<Control-ISO_Left_Tab>", editor.bindings)
        self.assertEqual(editor.bindings["<Control-Shift-Tab>"](event), "break")
        previous.focus_set.assert_called_once_with()


# OpenAI-Codex_SourceCode04

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_SourceCode04
