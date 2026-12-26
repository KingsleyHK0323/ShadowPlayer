"""Offline regressions for fixed workspace choice labels. OpenAI-Codex."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import display_choices
from shadowplayer_worker.app import learning_steps_ui, learning_workspace_ui


class FakeVariable:
    _next_trace = 0

    def __init__(self, value=""):
        self.value = value
        self.traces = {}

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in tuple(self.traces.values()):
            callback("", "", "write")

    def trace_add(self, _mode, callback):
        type(self)._next_trace += 1
        name = f"trace-{type(self)._next_trace}"
        self.traces[name] = callback
        return name

    def trace_remove(self, _mode, name):
        self.traces.pop(name, None)


class FakeWidget:
    _next_name = 0

    def __init__(self, master=None, **kwargs):
        type(self)._next_name += 1
        self.name = f".fake{type(self)._next_name}"
        self.master = master
        self.children = []
        if master is not None:
            master.children.append(self)
        self.visible = True
        self.exists = True
        self.width = 900
        self.options = dict(kwargs)
        self.bindings = {}
        self.rows = {}
        self.text = ""

    def __str__(self):
        return self.name

    def pack(self, **_kwargs):
        return None

    def grid(self, **_kwargs):
        self.visible = True

    def grid_remove(self):
        self.visible = False

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return 400

    def winfo_reqwidth(self):
        return 100

    def winfo_reqheight(self):
        return 600

    def winfo_exists(self):
        return self.exists

    def winfo_children(self):
        return tuple(self.children)

    def winfo_toplevel(self):
        return self if self.master is None else self.master.winfo_toplevel()

    def event_generate(self, sequence):
        for callback in tuple(self.bindings.get(sequence, ())):
            callback(SimpleNamespace(widget=self, width=self.width))

    def destroy(self):
        self.exists = False
        self.event_generate("<Destroy>")

    def configure(self, **kwargs):
        self.options.update(kwargs)

    config = configure

    def cget(self, name):
        return self.options.get(name, "")

    def bind(self, sequence, callback, add=None):
        handlers = self.bindings.setdefault(sequence, [])
        if add != "+":
            handlers.clear()
        handlers.append(callback)
        return f"binding-{len(handlers)}"

    def unbind(self, sequence, _binding=None):
        self.bindings.pop(sequence, None)

    def rowconfigure(self, *_args, **_kwargs):
        return None

    def columnconfigure(self, *_args, **_kwargs):
        return None

    def add(self, *_args, **_kwargs):
        return None

    def heading(self, *_args, **_kwargs):
        return None

    def column(self, *_args, **_kwargs):
        return None

    def yview(self, *_args):
        return (0.0, 1.0)

    def xview(self, *_args):
        return (0.0, 1.0)

    def set(self, *_args):
        return None

    def delete(self, *items):
        if not items:
            self.rows.clear()
        else:
            for item in items:
                self.rows.pop(item, None)

    def get_children(self, _item=""):
        return tuple(self.rows)

    def insert(self, *args, **kwargs):
        if "iid" in kwargs:
            self.rows[kwargs["iid"]] = kwargs.get("values", ())
        elif args:
            self.text += str(args[-1])

    def selection_set(self, _item):
        return None

    def see(self, _item):
        return None


class FakeCanvas(FakeWidget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._next_idle = 0
        self.pending = {}
        self.place_size = None
        self.tk = SimpleNamespace(call=self._font_call)

    @staticmethod
    def _font_call(*args):
        if args != ("font", "measure", "TkDefaultFont", "M"):
            raise AssertionError("Unexpected workspace font query")
        return 8

    def create_window(self, _x, _y, *, window, anchor):
        self.content = window
        return 1

    def itemconfigure(self, item, *, width, height):
        if item != 1:
            raise AssertionError("Unexpected workspace window item")
        self.place_size = (width, height)

    def after_idle(self, callback):
        self._next_idle += 1
        token = f"idle-{self._next_idle}"
        self.pending[token] = callback
        return token

    def after_cancel(self, token):
        del self.pending[token]

    def run_idle(self):
        for token in tuple(self.pending):
            self.pending.pop(token)()


class FakeCombo(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.index = -1

    def current(self, index=None):
        if index is None:
            return self.index
        self.index = index
        return self.index


class LegacyFakeCombo(FakeCombo):
    def bind(self, sequence, callback):
        return super().bind(sequence, callback)


class FakeMenu(FakeWidget):
    def add_command(self, **_kwargs):
        return None


class FakeNotebook(FakeWidget):
    def __init__(self, *_args, **kwargs):
        super().__init__(*_args, **kwargs)
        self.pages = {}

    def add(self, widget, text=""):
        self.pages[str(widget)] = text

    def tabs(self):
        return tuple(self.pages)


class FakeToolkit:
    Canvas = FakeCanvas
    Frame = FakeWidget
    Label = FakeWidget
    Scrollbar = FakeWidget
    Treeview = FakeWidget
    Combobox = FakeCombo
    Entry = FakeWidget
    Button = FakeWidget
    Checkbutton = FakeWidget
    Menubutton = FakeWidget
    Panedwindow = FakeWidget
    Notebook = FakeNotebook
    Text = FakeWidget
    Menu = FakeMenu

    @staticmethod
    def StringVar(value=""):
        return FakeVariable(value)

    BooleanVar = StringVar


class FakeLegacyToolkit(FakeToolkit):
    Combobox = LegacyFakeCombo


class FakeHistory:
    max_steps = 256

    def __init__(self):
        self.scopes = []

    def for_game(self, _game_id, *, scope=None):
        self.scopes.append(scope)
        return []


class WorkspaceDisplayChoiceTests(unittest.TestCase):
    @staticmethod
    def _translated(source, code=None):
        return source if code == "en-US" else f"{code}::{source}"

    def _workspace_panel(self):
        panel = learning_workspace_ui.LearningWorkspacePanel.__new__(
            learning_workspace_ui.LearningWorkspacePanel,
        )
        panel.tk = FakeToolkit
        panel.ttk = FakeToolkit
        panel.path_var = FakeVariable("C:/game-data")
        panel.active_model_var = FakeVariable("No active Signal Catch model is loaded.")
        panel.details_var = FakeVariable("")
        panel.status_var = FakeVariable("No workspace selected. Add one or more local game-data folders.")
        panel.query_var = FakeVariable("Keep this user search text")
        panel.filter_var = FakeVariable("All files")
        panel.sort_var = FakeVariable("Name")
        panel.scope_var = FakeVariable("Current root")
        panel.selection_mode_var = FakeVariable(False)
        panel.action_hint_var = FakeVariable("")
        panel._set_details = lambda _text: None
        panel._show_empty_editor = lambda: None
        panel._build(FakeWidget())
        return panel

    def test_workspace_choice_refresh_keeps_source_values_and_user_text(self):
        with patch.object(display_choices.display_language, "current", return_value="en-US"), \
                patch.object(display_choices.display_language, "text", side_effect=self._translated):
            panel = self._workspace_panel()
            groups = (
                (panel.scope_box, panel.scope_var, ("Current root", "All open roots")),
                (panel.filter_box, panel.filter_var,
                 ("All files", "JSON", "JSONL", "Learning ZIP", "SQLite database", "Folders")),
                (panel.sort_box, panel.sort_var, ("Name", "Type", "Size", "Modified")),
            )
            for combo, source_var, source_values in groups:
                self.assertEqual(combo.cget("values"), source_values)
                self.assertEqual(combo._shadowplayer_choice_binding["source_values"], source_values)
                self.assertTrue(combo._shadowplayer_refresh_choice_labels("zh-HK"))
                self.assertEqual(
                    combo.cget("values"),
                    tuple(self._translated(value, "zh-HK") for value in source_values),
                )
                self.assertEqual(source_var.get(), source_values[0])
            self.assertEqual(panel.query_var.get(), "Keep this user search text")
            panel.filter_box.current(1)
            for callback in panel.filter_box.bindings["<<ComboboxSelected>>"]:
                callback(None)
            self.assertEqual(panel.filter_var.get(), "JSON")
            self.assertEqual(panel.query_var.get(), "Keep this user search text")

    def test_workspace_viewport_runs_panel_layout_and_more_actions(self):
        panel = self._workspace_panel()
        canvas = panel.shell._workspace_scroll_canvas
        self.assertIs(canvas.content._workspace_scroll_canvas, canvas)
        canvas.run_idle()
        self.assertEqual(canvas.place_size, (900, 600))
        self.assertFalse(panel._narrow_layout)

        canvas.width = 420
        canvas.event_generate("<Configure>")
        canvas.run_idle()
        self.assertEqual(canvas.place_size, (420, 600))
        self.assertTrue(panel._narrow_layout)
        self.assertFalse(panel._extra_actions.visible)
        panel._toggle_more_actions()
        self.assertTrue(panel._extra_actions.visible)
        self.assertEqual(len(canvas.pending), 1)

    def test_workspace_viewport_cancels_queued_resize_when_destroyed(self):
        for target in ("canvas", "content"):
            with self.subTest(target=target):
                panel = self._workspace_panel()
                canvas = panel.shell._workspace_scroll_canvas
                self.assertEqual(len(canvas.pending), 1)
                stale_resize = next(iter(canvas.pending.values()))
                (canvas if target == "canvas" else canvas.content).destroy()
                self.assertFalse(canvas.pending)

                # Geometry events already queued must not reopen the idle callback.
                canvas.event_generate("<Configure>")
                canvas.content.event_generate("<Configure>")
                stale_resize()
                self.assertFalse(canvas.pending)
                self.assertIsNone(canvas.place_size)

    def test_steps_business_handler_runs_after_choice_value_is_restored(self):
        with patch.object(display_choices.display_language, "current", return_value="en-US"), \
                patch.object(display_choices.display_language, "text", side_effect=self._translated):
            history = FakeHistory()
            owner = SimpleNamespace(
                tk=FakeToolkit,
                ttk=FakeToolkit,
                editor_tabs=FakeNotebook(),
                _root_display_label=lambda root: str(root),
            )
            view = learning_steps_ui.LearningStepsView(owner, "game", "game-id", history)
            callbacks = view.scope_box.bindings["<<ComboboxSelected>>"]
            self.assertEqual(len(callbacks), 2)
            self.assertTrue(view.scope_box._shadowplayer_refresh_choice_labels("zh-HK"))
            self.assertEqual(view.scope_var.get(), "All Steps")
            view.scope_box.current(1)
            for callback in callbacks:
                callback(None)
            self.assertEqual(view.scope_var.get(), "Draft")
            self.assertEqual(history.scopes[-1], "draft")

    def test_legacy_fake_bind_signature_keeps_steps_view_constructible(self):
        with patch.object(display_choices.display_language, "current", return_value="en-US"), \
                patch.object(display_choices.display_language, "text", side_effect=self._translated):
            history = FakeHistory()
            owner = SimpleNamespace(
                tk=FakeLegacyToolkit,
                ttk=FakeLegacyToolkit,
                editor_tabs=FakeNotebook(),
                _root_display_label=lambda root: str(root),
            )
            view = learning_steps_ui.LearningStepsView(owner, "game", "game-id", history)
            self.assertEqual(view.scope_var.get(), "All Steps")
            self.assertEqual(view.scope_box.cget("values"), ("All Steps", "Draft", "Saved"))
            self.assertEqual(len(view.scope_box.bindings["<<ComboboxSelected>>"]), 1)

    def test_dynamic_template_keeps_braces_in_a_safe_path(self):
        path = Path(r"C:\game-data\{safe}\draft.json")
        source = "Opened {0}; original text was not changed."
        self.assertEqual(
            display_choices.display_language.text(source, "zh-HK").format(path),
            f"已開啟 {path}；原始文字沒有變更。",
        )
        self.assertEqual(
            display_choices.display_language.text(source, "en-US").format(path),
            f"Opened {path}; original text was not changed.",
        )

if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_DesktopFix01_SC04
