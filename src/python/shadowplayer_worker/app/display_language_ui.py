"""Root-scoped display text adapters for Tk widgets and dialogs. OpenAI-Codex."""

from functools import wraps
import tkinter as tk
from tkinter import ttk
from weakref import WeakKeyDictionary, ref

from shadowplayer_worker.app import display_language as language

_STATIC_TEXT_WIDGETS = (
    tk.Label,
    tk.Button,
    tk.Checkbutton,
    tk.Radiobutton,
    tk.LabelFrame,
    tk.Menubutton,
    ttk.Label,
    ttk.Button,
    ttk.Checkbutton,
    ttk.Radiobutton,
    ttk.LabelFrame,
    ttk.Menubutton,
)
_DIALOG_METHODS = frozenset({
    "showinfo",
    "showwarning",
    "showerror",
    "askquestion",
    "askokcancel",
    "askyesno",
    "askyesnocancel",
    "askretrycancel",
    "askstring",
    "askinteger",
    "askfloat",
    "askdirectory",
    "askopenfile",
    "askopenfiles",
    "askopenfilename",
    "askopenfilenames",
    "asksaveasfile",
    "asksaveasfilename",
})
_POSITIONAL_DIALOG_TEXT_METHODS = frozenset({
    "showinfo",
    "showwarning",
    "showerror",
    "askquestion",
    "askokcancel",
    "askyesno",
    "askyesnocancel",
    "askretrycancel",
    "askstring",
    "askinteger",
    "askfloat",
})
_FILETYPE_DIALOG_METHODS = frozenset({
    "askopenfile",
    "askopenfiles",
    "askopenfilename",
    "askopenfilenames",
    "asksaveasfile",
    "asksaveasfilename",
})
_CONTROLLERS = WeakKeyDictionary()


class _VariableBinding:
    __slots__ = ("source_name", "mirror", "command_name")

    def __init__(self, source_name, mirror, command_name):
        self.source_name = source_name
        self.mirror = mirror
        self.command_name = command_name


class _RootLanguageController:
    def __init__(self, root):
        self._root_ref = ref(root)
        self._disposed = False
        self._widget_text = WeakKeyDictionary()
        self._variable_text = WeakKeyDictionary()
        self._notebook_text = WeakKeyDictionary()
        self._tree_heading_text = WeakKeyDictionary()
        self._menu_text = WeakKeyDictionary()
        self._window_title = WeakKeyDictionary()
        self._bind_ids = {}
        for sequence, callback in (("<Map>", self._on_map), ("<Destroy>", self._on_destroy)):
            self._bind_ids[sequence] = root.bind_class("all", sequence, callback, add="+")
        self.refresh()

    def _root(self):
        return self._root_ref()

    def _refresh_window_title(self, window, code):
        try:
            current_title = window.title()
        except tk.TclError:
            return
        if type(current_title) is not str:
            return
        previous = self._window_title.get(window)
        source_title = current_title if previous is None or current_title != previous[1] else previous[0]
        visible_title = language.text(source_title, code)
        self._window_title[window] = (source_title, visible_title)
        if current_title != visible_title:
            try:
                window.title(visible_title)
            except tk.TclError:
                self._window_title.pop(window, None)

    def _belongs_to_root(self, widget):
        root = self._root()
        if root is None or self._disposed:
            return False
        current = widget
        visited = set()
        while current is not None:
            try:
                if current.tk is not root.tk:
                    return False
                if current is root:
                    return True
                marker = id(current)
                if marker in visited:
                    return False
                visited.add(marker)
                current = getattr(current, "master", None)
            except (AttributeError, tk.TclError):
                return False
        return False

    def _on_map(self, event):
        widget = getattr(event, "widget", None)
        if widget is None or not self._belongs_to_root(widget):
            return
        code = language.current()
        self._refresh_widget(widget, code)

    def _on_destroy(self, event):
        root = self._root()
        widget = getattr(event, "widget", None)
        if root is None or widget is None or not self._belongs_to_root(widget):
            return
        self._remove_variable_binding(widget)
        self._widget_text.pop(widget, None)
        self._notebook_text.pop(widget, None)
        self._tree_heading_text.pop(widget, None)
        self._menu_text.pop(widget, None)
        if getattr(widget, "_w", None) == root._w:
            self._dispose()

    def _dispose(self):
        if self._disposed:
            return
        root = self._root()
        for widget in list(self._variable_text.keys()):
            self._remove_variable_binding(widget)
        self._disposed = True
        if root is not None:
            for sequence, binding_id in tuple(self._bind_ids.items()):
                if binding_id:
                    try:
                        root._unbind(("bind", "all", sequence), binding_id)
                    except tk.TclError:
                        pass
            _CONTROLLERS.pop(root, None)
        self._bind_ids.clear()
        self._root_ref = lambda: None

    def _remove_variable_binding(self, widget):
        binding = self._variable_text.pop(widget, None)
        root = self._root()
        if binding is None or root is None or not binding.command_name:
            return
        try:
            root.tk.call(
                "trace", "remove", "variable", binding.source_name, "write", binding.command_name,
            )
        except tk.TclError:
            pass
        try:
            root.deletecommand(binding.command_name)
        except tk.TclError:
            pass

    def _update_mirror(self, binding, code):
        root = self._root()
        if root is None or self._disposed:
            return
        try:
            value = root.getvar(binding.source_name)
        except tk.TclError:
            value = ""
        visible = language.text(value, code) if type(value) is str else str(value)
        try:
            binding.mirror.set(visible)
        except tk.TclError:
            pass

    def _source_variable_changed(self, widget_ref):
        widget = widget_ref()
        if widget is None or self._disposed:
            return
        binding = self._variable_text.get(widget)
        if binding is not None:
            self._update_mirror(binding, language.current())

    def _refresh_textvariable(self, widget, source_name, code):
        binding = self._variable_text.get(widget)
        if binding is not None:
            mirror_name = str(binding.mirror)
            if source_name == mirror_name or source_name == binding.source_name:
                self._update_mirror(binding, code)
                if source_name == binding.source_name:
                    try:
                        widget.configure(textvariable=binding.mirror)
                    except tk.TclError:
                        self._remove_variable_binding(widget)
                return
            self._remove_variable_binding(widget)
        root = self._root()
        if root is None or type(source_name) is not str or not source_name:
            return
        try:
            root.getvar(source_name)
        except tk.TclError:
            return
        mirror = tk.StringVar(master=root)
        widget_ref = ref(widget)
        command_name = root.register(
            lambda *_arguments: self._source_variable_changed(widget_ref)
        )
        try:
            root.tk.call("trace", "add", "variable", source_name, "write", command_name)
        except tk.TclError:
            try:
                root.deletecommand(command_name)
            except tk.TclError:
                pass
            return
        binding = _VariableBinding(source_name, mirror, command_name)
        self._variable_text[widget] = binding
        self._update_mirror(binding, code)
        try:
            widget.configure(textvariable=mirror)
        except tk.TclError:
            self._remove_variable_binding(widget)

    def _refresh_static_text(self, widget, code):
        try:
            raw_variable_name = widget.cget("textvariable")
            variable_name = "" if raw_variable_name is None else str(raw_variable_name)
        except tk.TclError:
            variable_name = ""
        if variable_name:
            self._widget_text.pop(widget, None)
            self._refresh_textvariable(widget, variable_name, code)
            return
        self._remove_variable_binding(widget)
        try:
            current_text = widget.cget("text")
        except tk.TclError:
            return
        if type(current_text) is not str:
            return
        previous = self._widget_text.get(widget)
        source_text = current_text if previous is None or current_text != previous[1] else previous[0]
        visible_text = language.text(source_text, code)
        self._widget_text[widget] = (source_text, visible_text)
        if current_text != visible_text:
            try:
                widget.configure(text=visible_text)
            except tk.TclError:
                self._widget_text.pop(widget, None)

    def _refresh_indexed_text(self, storage, widget, key, current_text, setter, code):
        if type(current_text) is not str:
            return
        values = storage.get(widget)
        if values is None:
            values = {}
        previous = values.get(key)
        source_text = current_text if previous is None or current_text != previous[1] else previous[0]
        visible_text = language.text(source_text, code)
        values[key] = (source_text, visible_text)
        storage[widget] = values
        if current_text != visible_text:
            setter(visible_text)

    def _refresh_notebook(self, widget, code):
        current_tabs = set()
        for tab_id in widget.tabs():
            key = str(tab_id)
            current_tabs.add(key)
            current_text = widget.tab(tab_id, "text")
            self._refresh_indexed_text(
                self._notebook_text, widget, key, current_text,
                lambda value, tab_id=tab_id: widget.tab(tab_id, text=value), code,
            )
        values = self._notebook_text.get(widget)
        if values is not None:
            self._notebook_text[widget] = {key: value for key, value in values.items() if key in current_tabs}

    def _refresh_treeview(self, widget, code):
        raw_columns = widget.cget("columns")
        columns = raw_columns if isinstance(raw_columns, (tuple, list)) else widget.tk.splitlist(raw_columns)
        column_ids = ("#0", *tuple(columns))
        current_columns = set(str(column) for column in column_ids)
        for column in column_ids:
            current_text = widget.heading(column, "text")
            self._refresh_indexed_text(
                self._tree_heading_text, widget, str(column), current_text,
                lambda value, column=column: widget.heading(column, text=value), code,
            )
        values = self._tree_heading_text.get(widget)
        if values is not None:
            self._tree_heading_text[widget] = {key: value for key, value in values.items() if key in current_columns}

    def _refresh_menu(self, widget, code):
        end = widget.index("end")
        current_items = set()
        if end is None:
            self._menu_text.pop(widget, None)
            return
        for index in range(int(end) + 1):
            if widget.type(index) not in {"command", "checkbutton", "radiobutton", "cascade"}:
                continue
            current_text = widget.entrycget(index, "label")
            key = str(index)
            current_items.add(key)
            self._refresh_indexed_text(
                self._menu_text, widget, key, current_text,
                lambda value, index=index: widget.entryconfigure(index, label=value), code,
            )
        values = self._menu_text.get(widget)
        if values is not None:
            self._menu_text[widget] = {key: value for key, value in values.items() if key in current_items}

    def refresh(self):
        """Refresh fixed display strings for this root without changing source variables."""
        root = self._root()
        if root is None or self._disposed:
            return
        code = language.current()
        self._refresh_window_title(root, code)
        pending = [root]
        visited = set()
        while pending:
            widget = pending.pop()
            if not self._belongs_to_root(widget):
                continue
            marker = (id(widget.tk), widget._w)
            if marker in visited:
                continue
            visited.add(marker)
            try:
                self._refresh_widget(widget, code)
                pending.extend(widget.winfo_children())
            except tk.TclError:
                continue

    def _refresh_widget(self, widget, code):
        if not self._belongs_to_root(widget):
            return
        try:
            refresh_choice_labels = getattr(widget, "_shadowplayer_refresh_choice_labels", None)
            if callable(refresh_choice_labels):
                refresh_choice_labels(code)
            if isinstance(widget, (tk.Tk, tk.Toplevel)):
                self._refresh_window_title(widget, code)
            if isinstance(widget, tk.Menu):
                self._refresh_menu(widget, code)
            elif isinstance(widget, ttk.Notebook):
                self._refresh_notebook(widget, code)
            elif isinstance(widget, ttk.Treeview):
                self._refresh_treeview(widget, code)
            if isinstance(widget, _STATIC_TEXT_WIDGETS):
                self._refresh_static_text(widget, code)
        except tk.TclError:
            return


def install(root):
    """Install or return one root-scoped controller for this Tk root."""
    try:
        controller = _CONTROLLERS.get(root)
    except TypeError as error:
        raise TypeError("A Tk root widget is required") from error
    if controller is not None and not controller._disposed:
        return controller
    controller = _RootLanguageController(root)
    _CONTROLLERS[root] = controller
    return controller


class _LocalizedDialogs:
    __slots__ = ("_module", "_wrappers")

    def __init__(self, module):
        if module is None:
            raise TypeError("A dialog module is required")
        self._module = module
        self._wrappers = {}

    def __getattr__(self, name):
        target = getattr(self._module, name)
        if name not in _DIALOG_METHODS or not callable(target):
            return target
        wrapper = self._wrappers.get(name)
        if wrapper is not None:
            return wrapper

        @wraps(target)
        def localized_call(*args, **kwargs):
            values = list(args)
            options = dict(kwargs)
            if name in _POSITIONAL_DIALOG_TEXT_METHODS:
                for index in (0, 1):
                    if index < len(values) and type(values[index]) is str:
                        values[index] = language.text(values[index])
            if type(options.get("title")) is str:
                options["title"] = language.text(options["title"])
            if type(options.get("message")) is str:
                options["message"] = language.text(options["message"])
            if name in _FILETYPE_DIALOG_METHODS and "filetypes" in options:
                options["filetypes"] = _localize_filetypes(options["filetypes"])
            return target(*values, **options)

        self._wrappers[name] = localized_call
        return localized_call


def _localize_filetypes(filetypes):
    """Translate registered fixed file-type labels without changing file patterns."""
    if type(filetypes) not in (tuple, list):
        return filetypes
    localized = []
    for entry in filetypes:
        if type(entry) in (tuple, list) and entry:
            label = entry[0]
            if (
                type(label) is str
                and label in language.MESSAGES
                and "{" not in label
                and "}" not in label
            ):
                label = language.text(label)
                entry = (label, *entry[1:]) if type(entry) is tuple else [label, *entry[1:]]
        localized.append(entry)
    return tuple(localized) if type(filetypes) is tuple else localized


def localized_dialogs(module):
    """Return a proxy that translates exact dialog titles and messages only."""
    return _LocalizedDialogs(module)


__all__ = ("install", "localized_dialogs")
