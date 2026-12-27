"""Immediate SQLite row draft checks with fake Tk widgets. OpenAI-Codex_SourceCode03."""

from pathlib import Path
import sys
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import learning_database_ui as database_ui


class RowForm:
    def __init__(self):
        self.widget = Mock(name="row_dialog")
        self.widget.winfo_exists.return_value = True
        self.fields = {}
        self.variables = {}
        self.bindings = {}
        self.widget.bind.side_effect = self.bind
        self.widget.destroy.side_effect = self.destroy

    def bind(self, event, callback, *, add=None):
        self.bindings[event] = callback

    def destroy(self):
        self.widget.winfo_exists.return_value = False
        self.bindings["<Destroy>"](SimpleNamespace(widget=self.widget))

    def entry(self, _dialog, *, name, textvariable, **_options):
        self.fields[name] = field = Mock()
        self.variables[name] = textvariable
        field.get = textvariable.get
        return field

    def text(self, _dialog, *, name, **_options):
        self.fields[name] = field = Mock()
        field.edit_modified.return_value = False
        field.index.return_value = "1.0"

        def insert(_index, value):
            field.get.return_value = value

        field.insert.side_effect = insert
        return field


class LearningDatabaseDraftTests(unittest.TestCase):
    def make_editor(self, name="test.sqlite3", rows=()):
        forms = []
        owner = SimpleNamespace(
            tk=Mock(), ttk=Mock(), editor_tabs=Mock(), database_panels={},
            _parent=Mock(), _root_display_label=lambda root: root.name,
            _key=str, _editor_tab_changed=Mock(), messagebox=Mock(),
        )

        def toplevel(_parent):
            form = RowForm()
            forms.append(form)
            owner.ttk.Entry.side_effect = form.entry
            owner.tk.Text.side_effect = form.text
            return form.widget

        def variable(value=""):
            return Mock(get=Mock(return_value=value))

        owner.tk.Toplevel.side_effect = toplevel
        owner.tk.StringVar.side_effect = variable
        owner.ttk.Label.side_effect = lambda *_args, **_options: Mock()
        document = SimpleNamespace(rows=rows)
        root = Path("synthetic-game")
        with (patch.object(database_ui.LearningDatabaseEditor, "_build"),
              patch.object(database_ui.LearningDatabaseEditor, "refresh_game_label"),
              patch.object(database_ui.LearningDatabaseEditor, "refresh_rows")):
            editor = database_ui.LearningDatabaseEditor(owner, root, root / name, document, Mock())
        owner.editor_tabs.select.return_value = editor.tab
        owner.editor_tabs.tabs.return_value = (editor.tab,)
        owner.database_panels[str(editor.path)] = editor
        editor._current_document = Mock(return_value=document)
        return editor, forms

    def test_add_form_reads_each_field_before_the_dirty_timer(self):
        editor, forms = self.make_editor()
        self.assertIs(editor.has_unsaved_row_draft(), False)
        self.assertEqual(editor._row_form_snapshot(), (None, None))
        editor.add_row()
        form, = forms
        self.assertEqual(editor._row_form_snapshot(), (form.widget, ("", "", "{}")))
        self.assertIs(editor.has_unsaved_row_draft(), False)

        trace = form.variables["row_label"].trace_add.call_args.args[1]
        label = form.fields["row_label"]
        label.get.return_value = "example"
        trace("variable", "", "write")
        self.assertIs(editor.has_unsaved_row_draft(), True)
        callback = form.widget.after.call_args.args[1]
        form.widget.after.assert_called_once_with(150, callback)
        label.get.return_value = ""
        self.assertIs(editor.has_unsaved_row_draft(), False)

        kind = form.fields["row_kind"]
        kind.get.return_value = "example"
        self.assertIs(editor.has_unsaved_row_draft(), True)
        kind.get.return_value = ""
        payload = form.fields["row_payload"]
        payload.get.return_value = ""
        self.assertIs(editor.has_unsaved_row_draft(), True)
        payload.get.return_value = "{}"
        self.assertIs(editor.has_unsaved_row_draft(), False)
        form.widget.after.assert_called_once_with(150, callback)
        form.widget.after_cancel.assert_not_called()
        editor.on_step.assert_not_called()

    def test_edit_cancel_close_and_reopen_keep_the_form_baseline_local(self):
        row = SimpleNamespace(id=1, label="old", kind="sample", payload='{"v":1}')
        editor, forms = self.make_editor(rows=(row,))
        editor._row_form(row)
        form, = forms
        payload = form.fields["row_payload"]
        payload.get.return_value = '{"v":2}'
        self.assertIs(editor.has_unsaved_row_draft(), True)

        editor.owner.messagebox.askyesno.return_value = False
        self.assertFalse(editor.close())
        self.assertIs(editor.has_unsaved_row_draft(), True)
        self.assertEqual(editor._row_form_snapshot(), (form.widget, ("old", "sample", '{"v":2}')))
        editor.owner.editor_tabs.forget.assert_not_called()

        editor.owner.messagebox.askyesno.return_value = True
        self.assertTrue(editor.request_close_row_form())
        self.assertIs(editor.has_unsaved_row_draft(), False)
        editor._row_form(row)
        reopened = forms[-1]
        self.assertIsNot(reopened.widget, form.widget)
        self.assertEqual(editor._row_form_snapshot(), (reopened.widget, ("old", "sample", '{"v":1}')))
        self.assertIs(editor.has_unsaved_row_draft(), False)
        reopened.destroy()
        self.assertEqual(editor._row_form_snapshot(), (None, None))
        self.assertTrue(editor.close())
        self.assertIs(editor.has_unsaved_row_draft(), False)
        editor.on_step.assert_not_called()

    def test_other_editor_or_unreadable_active_form_cannot_supply_a_clean_baseline(self):
        first, first_forms = self.make_editor()
        second, second_forms = self.make_editor("other.sqlite3")
        first.add_row()
        second.add_row()
        first_label = first_forms[0].fields["row_label"]
        first_label.get.return_value = "first draft"
        self.assertIs(first.has_unsaved_row_draft(), True)
        self.assertIs(second.has_unsaved_row_draft(), False)

        with patch.object(first, "_row_draft_fields", second._row_draft_fields):
            self.assertIs(first.has_unsaved_row_draft(), True)
        with patch.object(first, "_row_draft_baseline", None):
            self.assertIs(first.has_unsaved_row_draft(), True)
        with patch.object(first_label.get, "side_effect", tk.TclError("synthetic read error")):
            self.assertIs(first.has_unsaved_row_draft(), True)
        second_forms[0].widget.winfo_exists.return_value = False
        self.assertIs(second.has_unsaved_row_draft(), True)

    def test_replacement_during_read_does_not_reuse_the_old_baseline(self):
        editor, forms = self.make_editor()
        editor.add_row()
        original, = forms

        def replace_form():
            editor._dismiss_row_form()
            editor.add_row()
            return ""

        original.fields["row_label"].get.side_effect = replace_form
        self.assertIs(editor.has_unsaved_row_draft(), True)
        self.assertEqual(len(forms), 2)
        self.assertIs(editor._row_form_snapshot()[0], forms[-1].widget)
        self.assertIs(editor.has_unsaved_row_draft(), False)

    def test_approved_insert_clears_the_form_before_recording_its_step(self):
        editor, forms = self.make_editor()
        editor.add_row()
        form, = forms
        form.fields["row_label"].get.return_value = "new"
        form.fields["row_kind"].get.return_value = "sample"
        editor.owner.messagebox.askyesno.return_value = True
        original = editor.document
        saved_row = SimpleNamespace(id=1, label="new", kind="sample", payload="{}")
        updated = SimpleNamespace(rows=(saved_row,))
        commands = {
            options.kwargs["text"]: options.kwargs["command"]
            for options in editor.owner.ttk.Button.call_args_list
        }

        def record(*_args):
            self.assertIs(editor.has_unsaved_row_draft(), False)
            self.assertEqual(editor._row_form_snapshot(), (None, None))

        with (patch.object(database_ui.store, "insert_record", return_value=updated) as insert,
              patch.object(editor, "_record_row_step", side_effect=record) as step):
            commands["Confirm and save"]()
        insert.assert_called_once_with(original, label="new", kind="sample", payload={})
        step.assert_called_once_with("database_row_insert", original, updated, None, saved_row)
