"""Tk views for the local learning-data workspace. OpenAI-Codex_beta_workspace."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path, PurePosixPath
from collections import deque

if __package__:
    from . import learning_workspace as workspace
    from .learning_workspace_drop import NativeFileDropTarget
else:
    import learning_workspace as workspace
    from learning_workspace_drop import NativeFileDropTarget


class LearningWorkspacePanel:
    """Manage explicitly selected roots and keep each open text buffer independent."""

    def __init__(
        self, parent, tk, ttk, messagebox, filedialog, simpledialog, on_load_package,
        *, get_model=None, get_model_source=None, get_temporal_model=None,
        get_active_strategy=None, before_file_dialog=None,
    ):
        self.tk = tk
        self.ttk = ttk
        self.messagebox = messagebox
        self.filedialog = filedialog
        self.simpledialog = simpledialog
        self.before_file_dialog = before_file_dialog
        self.on_load_package = on_load_package
        self.get_model = get_model
        self.get_model_source = get_model_source
        self.get_temporal_model = get_temporal_model
        self.get_active_strategy = get_active_strategy
        self.roots = []
        self.active_root = None
        self.documents = {}
        self.states_by_tab = {}
        self.path_by_iid = {}
        self.kind_by_iid = {}
        self.root_iid_by_path = {}
        self.root_node_paths = {}
        self.checked_paths = set()
        self._last_editor_tab = None
        self._tab_switching = False
        self.status_var = tk.StringVar(value="No workspace selected. Add one or more local game-data folders.")
        self.path_var = tk.StringVar(value="No workspace selected")
        self.active_model_var = tk.StringVar(value="No active Signal Catch model is loaded.")
        self.details_var = tk.StringVar(
            value="Select Analyze data to summarize this root, or Inspect / verify to check a selected file or model ZIP."
        )
        self.query_var = tk.StringVar(value="")
        self.filter_var = tk.StringVar(value="All files")
        self.sort_var = tk.StringVar(value="Name")
        self.scope_var = tk.StringVar(value="Current root")
        self.selection_mode_var = tk.BooleanVar(value=False)
        self.action_hint_var = tk.StringVar(value="Add a root or select a file or folder to enable workspace actions.")
        self._build(parent)
        self.file_drop_target = NativeFileDropTarget(
            self.tree, self.handle_drop, on_error=self._set_status,
        )
        self.update_active_model()
        self._update_controls()

    def _build(self, parent):
        ttk = self.ttk
        tk = self.tk
        shell = ttk.Frame(parent, style="Panel.TFrame")
        self.shell = shell
        shell.pack(fill="both", expand=True, pady=(10, 0))
        shell.columnconfigure(0, weight=1)

        header = ttk.Frame(shell, style="Raised.TFrame", padding=(10, 8))
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="SELECTED WORKSPACE PATH", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8),
        )
        self.path_entry = ttk.Entry(header, textvariable=self.path_var, state="readonly")
        self.path_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(header, text="Add game folder…", command=self.add_root_dialog).grid(row=0, column=2, padx=3)
        ttk.Button(header, text="Close selected root", command=self.close_root).grid(row=0, column=3, padx=3)
        ttk.Button(header, text="Refresh", command=self.refresh_tree).grid(row=0, column=4, padx=3)

        search = ttk.Frame(shell, style="Panel.TFrame")
        search.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(search, text="Search name/path").pack(side="left", padx=(0, 5))
        self.search_entry = ttk.Entry(search, textvariable=self.query_var, width=30)
        self.search_entry.pack(side="left", padx=(0, 5))
        ttk.Label(search, text="Scope").pack(side="left", padx=(4, 4))
        self.scope_box = ttk.Combobox(
            search, textvariable=self.scope_var, values=("Current root", "All open roots"),
            width=17, state="readonly",
        )
        self.scope_box.pack(side="left", padx=(0, 6))
        ttk.Label(search, text="Type").pack(side="left", padx=(4, 4))
        self.filter_box = ttk.Combobox(
            search, textvariable=self.filter_var,
            values=("All files", "JSON", "JSONL", "Learning ZIP", "Folders"),
            width=15, state="readonly",
        )
        self.filter_box.pack(side="left", padx=(0, 6))
        ttk.Label(search, text="Sort").pack(side="left", padx=(4, 4))
        self.sort_box = ttk.Combobox(
            search, textvariable=self.sort_var, values=("Name", "Type", "Size", "Modified"),
            width=12, state="readonly",
        )
        self.sort_box.pack(side="left", padx=(0, 6))
        ttk.Button(search, text="Apply", command=self.refresh_tree).pack(side="left", padx=4)
        ttk.Checkbutton(
            search, text="Select items", variable=self.selection_mode_var,
            command=self._toggle_selection_mode,
        ).pack(side="left", padx=(8, 3))
        self.toggle_row_button = ttk.Button(
            search, text="Toggle selected row", command=self.toggle_selected_for_batch,
        )
        self.toggle_row_button.pack(side="left", padx=3)
        ttk.Label(search, text="Names and paths only; no file contents are searched.",
                  style="Muted.TLabel").pack(side="left", padx=(10, 0))

        toolbar_one = ttk.Frame(shell, style="Panel.TFrame")
        toolbar_one.grid(row=2, column=0, sticky="ew", pady=(0, 3))
        self.buttons = {}
        self.action_buttons = {}
        for text, command, ready in (
            ("New JSON/JSONL…", self.create_file, lambda root, doc, selected: root is not None),
            ("New folder…", self.create_folder, lambda root, doc, selected: root is not None),
            ("Open selected", self.open_selected, lambda root, doc, selected: bool(selected and not selected[2])),
            ("Save", self.save_current, lambda root, doc, selected: doc),
            ("Reload", self.reload_current, lambda root, doc, selected: doc),
            ("Validate", self.validate_current, lambda root, doc, selected: doc),
            ("Format", self.format_current, lambda root, doc, selected: doc),
            ("Undo edit", self.undo_current, lambda root, doc, selected: doc),
            ("Redo edit", self.redo_current, lambda root, doc, selected: doc),
            ("Close tab", self.close_current_tab, lambda root, doc, selected: doc),
        ):
            button = ttk.Button(toolbar_one, text=text, command=command)
            button.pack(side="left", padx=(0, 4), pady=2)
            self.buttons[button] = ready
            self.action_buttons[text] = button
        toolbar_two = ttk.Frame(shell, style="Panel.TFrame")
        toolbar_two.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        for text, command, ready in (
            ("Rename…", self.rename_selected, lambda root, doc, selected: bool(selected and selected[1] != root)),
            ("Move…", self.move_selected, lambda root, doc, selected: bool(selected and selected[1] != root)),
            ("Import file…", self.import_file_dialog, lambda root, doc, selected: root is not None),
            ("Import folder…", self.import_folder_dialog, lambda root, doc, selected: root is not None),
            ("Compare draft", self.compare_current, lambda root, doc, selected: doc),
        ):
            button = ttk.Button(toolbar_two, text=text, command=command)
            button.pack(side="left", padx=(0, 4), pady=2)
            self.buttons[button] = ready
            self.action_buttons[text] = button
        toolbar_three = ttk.Frame(shell, style="Panel.TFrame")
        toolbar_three.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        for text, command, ready in (
            ("Export file…", self.export_file_dialog, lambda root, doc, selected: bool(selected and not selected[2])),
            ("Export folder…", self.export_folder_dialog, lambda root, doc, selected: bool(selected and selected[2] and selected[1] != root)),
            ("Delete to recovery…", self.delete_selected, lambda root, doc, selected: bool(selected and selected[1] != root)),
            ("Undo delete", self.undo_delete, lambda root, doc, selected: self._has_undo(root)),
            ("Recycle bin…", self.open_recycle_bin, lambda root, doc, selected: root is not None),
            ("Analyze data", self.analyze_workspace, lambda root, doc, selected: root is not None),
            ("Inspect / verify", self.inspect_selected, lambda root, doc, selected: bool(selected and not selected[2])),
        ):
            button = ttk.Button(toolbar_three, text=text, command=command)
            button.pack(side="left", padx=(0, 4), pady=2)
            self.buttons[button] = ready
            self.action_buttons[text] = button
        self.batch_menu = tk.Menu(toolbar_three, tearoff=0)
        for label, command in (
            ("Move selected…", self.move_selected),
            ("Export selected…", self.export_selected),
            ("Delete selected to recovery…", self.delete_selected),
        ):
            self.batch_menu.add_command(label=label, command=command, state="disabled")
        self.batch_button = ttk.Menubutton(toolbar_three, text="Batch actions ▾", menu=self.batch_menu)
        self.batch_button.pack(side="left", padx=(0, 4), pady=2)
        ttk.Label(toolbar_three, textvariable=self.action_hint_var, style="Muted.TLabel").pack(side="right", padx=(8, 0))

        self.panes = ttk.Panedwindow(shell, orient="horizontal")
        self.panes.grid(row=5, column=0, sticky="nsew", pady=(0, 6))
        shell.rowconfigure(5, weight=1)
        tree_frame = ttk.Frame(self.panes, style="Raised.TFrame", padding=6)
        editor_frame = ttk.Frame(self.panes, style="Raised.TFrame", padding=6)
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        editor_frame.rowconfigure(1, weight=1)
        editor_frame.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame, columns=("select", "kind", "size", "modified"),
            show=("tree", "headings"), selectmode="extended",
        )
        self.tree.heading("select", text="Select")
        self.tree.heading("#0", text="Game / folder / file")
        self.tree.heading("kind", text="Type")
        self.tree.heading("size", text="Size")
        self.tree.heading("modified", text="Modified")
        self.tree.column("select", width=54, minwidth=48, stretch=False, anchor="center")
        self.tree.column("#0", width=250, minwidth=140, stretch=True)
        self.tree.column("kind", width=100, minwidth=75, stretch=False)
        self.tree.column("size", width=90, minwidth=65, stretch=False, anchor="e")
        self.tree.column("modified", width=150, minwidth=110, stretch=False)
        tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._tree_selection_changed)
        self.tree.bind("<Double-1>", lambda _event: self.open_selected())
        self.tree.bind("<Button-3>", self._show_context_menu)
        self.tree.bind("<Button-1>", self._toggle_tree_checkbox, add="+")
        ttk.Label(tree_frame, text="ACTIVE MODEL", style="Section.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(7, 1),
        )
        ttk.Label(tree_frame, textvariable=self.active_model_var, wraplength=320,
                  justify="left", style="Muted.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(0, 5),
        )
        details_frame = ttk.Frame(tree_frame, style="Panel.TFrame")
        details_frame.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(0, 3))
        details_frame.rowconfigure(0, weight=1)
        details_frame.columnconfigure(0, weight=1)
        self.details_text = tk.Text(
            details_frame, height=7, wrap="word", state="disabled", takefocus=True,
        )
        details_scroll = ttk.Scrollbar(
            details_frame, orient="vertical", command=self.details_text.yview,
        )
        self.details_text.configure(yscrollcommand=details_scroll.set)
        self.details_text.grid(row=0, column=0, sticky="nsew")
        details_scroll.grid(row=0, column=1, sticky="ns")
        self.details_text.bind("<KeyPress>", self._details_keypress)
        self.details_text.bind("<MouseWheel>", self._details_mousewheel)
        self.details_text.bind("<Button-4>", lambda _event: self._details_scroll(-1))
        self.details_text.bind("<Button-5>", lambda _event: self._details_scroll(1))
        self._set_details(self.details_var.get())
        ttk.Label(
            tree_frame,
            text="Drop local JSON, JSONL, validated learning ZIP files, or folders here to copy. Import file/folder remains available as a manual alternative.",
            wraplength=320, justify="left", style="Muted.TLabel",
        ).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(2, 2))
        self.panes.add(tree_frame, weight=1)
        self.panes.add(editor_frame, weight=4)

        self.editor_path_var = tk.StringVar(value="Open a JSON or JSONL file from a selected root.")
        ttk.Label(editor_frame, textvariable=self.editor_path_var, style="Section.TLabel").grid(
            row=0, column=0, sticky="ew", pady=(0, 5),
        )
        self.editor_tabs = ttk.Notebook(editor_frame)
        self.editor_tabs.grid(row=1, column=0, sticky="nsew")
        self.editor_tabs.bind("<<NotebookTabChanged>>", self._editor_tab_changed)
        self._show_empty_editor()

        ttk.Label(shell, textvariable=self.status_var, wraplength=1120, justify="left").grid(
            row=6, column=0, sticky="ew", pady=(0, 2),
        )

    def _show_empty_editor(self):
        if self.editor_tabs.tabs():
            return
        frame = self.ttk.Frame(self.editor_tabs, style="Panel.TFrame", padding=16)
        self.ttk.Label(
            frame,
            text="Select a JSON or JSONL file to edit. Malformed text stays visible and can be saved after review. Learning ZIP files use the validated package loader.",
            wraplength=800, justify="left",
        ).pack(anchor="w")
        self.editor_tabs.add(frame, text="No file open")
        self.empty_tab_id = str(frame)

    def _set_details(self, text):
        """Update the bounded read-only details view without changing workspace data."""
        self.details_var.set(text)
        view = getattr(self, "details_text", None)
        if view is not None:
            view.configure(state="normal")
            view.delete("1.0", "end")
            view.insert("1.0", text)
            view.configure(state="disabled")

    def _details_scroll(self, units):
        """Scroll the read-only details view by one line or page."""
        view = getattr(self, "details_text", None)
        if view is not None:
            view.yview_scroll(units, "units")
        return "break"

    def _details_mousewheel(self, event):
        """Translate platform mouse-wheel events to bounded text scrolling."""
        delta = getattr(event, "delta", 0)
        if delta:
            self._details_scroll(-1 if delta > 0 else 1)
        return "break"

    def _details_keypress(self, event):
        """Keep the report read-only while supporting keyboard navigation."""
        view = getattr(self, "details_text", None)
        if view is None:
            return "break"
        keysym = event.keysym
        if keysym in ("Up", "Down"):
            self._details_scroll(-1 if keysym == "Up" else 1)
        elif keysym in ("Prior", "Next"):
            self._details_scroll(-6 if keysym == "Prior" else 6)
        elif keysym == "Home":
            view.yview_moveto(0)
        elif keysym == "End":
            view.yview_moveto(1)
        elif event.state & 0x4 and keysym.lower() in ("c", "a"):
            return None
        elif keysym == "Tab":
            focus_target = view.tk_focusPrev() if event.state & 0x1 else view.tk_focusNext()
            if focus_target is not view:
                focus_target.focus_set()
            return "break"
        return "break"

    def _remove_empty_editor(self):
        empty = getattr(self, "empty_tab_id", None)
        if empty and empty in self.editor_tabs.tabs():
            self.editor_tabs.forget(empty)
        self.empty_tab_id = None

    def _key(self, path):
        return os.path.normcase(str(path))

    def _selected_view(self):
        selected = self._selected_views()
        return selected[0] if selected else None

    def _selected_views(self):
        if self.selection_mode_var.get():
            # Selection mode uses checkboxes as the sole batch-target source.
            # Tree focus is independent and must never silently add an item.
            return tuple(
                view for view in self.path_by_iid.values()
                if view[1] != view[0]
                and (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
                in self.checked_paths
            )
        iids = self.tree.selection()
        return tuple(self.path_by_iid[iid] for iid in iids if iid in self.path_by_iid)

    def _toggle_selection_mode(self):
        if self.selection_mode_var.get():
            self._set_status("Select items mode is on. Use row checkboxes or Toggle selected row; batch actions stay within one root.")
        else:
            self.checked_paths.clear()
            self.refresh_tree()
            self._set_status("Select items mode is off; checked items were cleared from selection only.")
        self._update_controls()

    def _toggle_tree_checkbox(self, event):
        if not self.selection_mode_var.get():
            return None
        iid = self.tree.identify_row(event.y)
        if not iid or self.tree.identify_column(event.x) != "#1":
            return None
        view = self.path_by_iid.get(iid)
        if view is None or view[1] == view[0]:
            return "break"
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
        if key in self.checked_paths:
            self.checked_paths.remove(key)
        else:
            self.checked_paths.add(key)
        self._render_checkbox(iid, view)
        self._update_controls()
        return "break"

    def toggle_selected_for_batch(self):
        if not self.selection_mode_var.get():
            self._set_status("Turn on Select items before toggling a checkbox.")
            return
        selection = self.tree.selection()
        if not selection:
            self._set_status("Select a file or folder row, then use Toggle selected row.")
            return
        iid = selection[0]
        view = self.path_by_iid.get(iid)
        if view is None or view[1] == view[0]:
            self._set_status("Workspace roots cannot be included in batch selection.")
            return
        key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
        if key in self.checked_paths:
            self.checked_paths.remove(key)
        else:
            self.checked_paths.add(key)
        self._render_checkbox(iid, view)
        self._update_controls()

    def _render_checkbox(self, iid, view):
        values = list(self.tree.item(iid, "values"))
        key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
        values[0] = "[x]" if key in self.checked_paths else "[ ]"
        self.tree.item(iid, values=tuple(values))

    def _batch_selection(self):
        selected = self._selected_views()
        if len(selected) < 2:
            raise workspace.WorkspaceError("Select at least two files or folders for a batch action")
        roots = {item[0] for item in selected}
        if len(roots) != 1:
            raise workspace.WorkspaceError("Batch actions require items from one selected root")
        root = selected[0][0]
        paths = tuple(item[1] for item in selected)
        if any(path == root for path in paths):
            raise workspace.WorkspaceError("A workspace root cannot be included in a batch action")
        for path in paths:
            if any(parent in paths for parent in path.parents if parent != root):
                raise workspace.WorkspaceError("Select a folder or its children, not both")
        return root, paths

    def _target_folder(self):
        selected = self._selected_view()
        if selected is None:
            return self.active_root
        root, path, is_directory = selected
        return path if is_directory else path.parent

    def _selected_root_and_entry(self):
        selected = self._selected_view()
        if selected is None:
            if self.active_root is None:
                raise workspace.WorkspaceError("Add or select a workspace folder first")
            return self.active_root, self.active_root, True
        return selected

    def _set_active_root(self, root):
        self.active_root = root
        self.path_var.set(str(root) if root else "No workspace selected")
        self._update_controls()

    def _tree_selection_changed(self, _event=None):
        views = self._selected_views()
        selected = views[0] if views else None
        if selected is None:
            self._set_details("Select Analyze data to summarize this root, or Inspect / verify to check a selected file or model ZIP.")
            self._update_controls()
            return
        selected_root = selected[0]
        root_changed = selected_root != self.active_root
        self._set_active_root(selected_root)
        if root_changed and self.scope_var.get() == "Current root":
            self.refresh_tree(select_root=selected_root)
        if len(views) > 1:
            self._set_details(f"{len(views)} items selected. Batch actions require one root and do not allow selecting a folder together with its children.")
        elif selected[1] == selected_root:
            self._set_details("Workspace root selected. Choose Analyze data for bounded read-only statistics.")
        elif selected[2]:
            self._set_details(f"Folder selected: {selected[1].name}. Folder transfers validate every nested path and refuse links, secrets, unsupported files, and overwrites.")
        elif selected[1].suffix.casefold() == ".zip":
            self._set_details("Learning ZIP selected. Choose Inspect / verify to validate its contents and view the model metadata without loading it.")
        else:
            self._set_details(f"{selected[1].suffix.lstrip('.').upper()} selected. Choose Inspect / verify to check its current bytes and syntax.")

    def _show_context_menu(self, event):
        if self.selection_mode_var.get():
            self._set_status(
                "Select items mode uses checked rows with the visible batch buttons; context actions are paused to avoid acting on a different focused row."
            )
            return "break"
        iid = self.tree.identify_row(event.y)
        if not iid:
            selected = self.tree.selection()
            if selected:
                self.tree.selection_remove(*selected)
            self._tree_selection_changed()
            return "break"

        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self._tree_selection_changed()
        if not self.tree.exists(iid):
            return "break"

        menu = self.tk.Menu(self.tree, tearoff=0)
        self.context_menu = menu
        groups = (
            ("Open selected",),
            ("New JSON/JSONL…", "New folder…"),
            ("Rename…", "Move…"),
            ("Import file…", "Import folder…", "Export file…", "Export folder…"),
            ("Delete to recovery…", "Undo delete"),
        )
        for group_index, labels in enumerate(groups):
            if group_index:
                menu.add_separator()
            for label in labels:
                button = self.action_buttons[label]
                menu.add_command(
                    label=label,
                    command=button.invoke,
                    state=button.cget("state"),
                )
        menu.tk_popup(event.x_root, event.y_root)
        menu.grab_release()
        return "break"

    def _editor_tab_changed(self, _event=None):
        if self._tab_switching:
            return
        selected_tab = self.editor_tabs.select()
        previous_tab = self._last_editor_tab
        previous_state = self.states_by_tab.get(previous_tab)
        if (selected_tab != previous_tab and previous_state is not None
                and self._is_dirty(previous_state)):
            answer = self.messagebox.askyesnocancel(
                "Unsaved learning data",
                "Switch editor tabs? Yes saves this file; No keeps its unsaved draft in the current tab; Cancel stays here.",
                parent=self._parent(),
            )
            if answer is None:
                self._restore_editor_tab(previous_tab)
                return
            if answer and not self._save_state(previous_state):
                self._restore_editor_tab(previous_tab)
                return
        self._last_editor_tab = selected_tab
        state = self._current_state()
        if state:
            self.editor_path_var.set(str(state["document"].path))
            root_changed = state["document"].root != self.active_root
            self._set_active_root(state["document"].root)
            if root_changed and self.scope_var.get() == "Current root":
                self.refresh_tree(select_root=state["document"].root)
                for iid, entry in self.path_by_iid.items():
                    if entry[0] == state["document"].root and entry[1] == state["document"].path:
                        self.tree.selection_set(iid)
                        self.tree.see(iid)
                        break
        elif not self.documents:
            self.editor_path_var.set("Open a JSON or JSONL file from a selected root.")
        self._update_controls()

    def _restore_editor_tab(self, tab):
        self._tab_switching = True
        try:
            if tab in self.editor_tabs.tabs():
                self.editor_tabs.select(tab)
        finally:
            self._tab_switching = False
        self._last_editor_tab = tab
        self._editor_tab_changed()

    def _current_state(self):
        selected = self.editor_tabs.select()
        return self.states_by_tab.get(selected)

    def _update_controls(self):
        root_path = self.active_root
        state = self._current_state()
        has_doc = state is not None
        enabled = "normal"
        disabled = "disabled"
        selected_views = self._selected_views()
        selected = selected_views[0] if selected_views else None
        for button, ready in getattr(self, "buttons", {}).items():
            button.configure(state=enabled if ready(root_path, has_doc, selected) else disabled)
        if len(selected_views) > 1:
            for label in ("Open selected", "Rename…", "Export file…", "Export folder…"):
                button = getattr(self, "action_buttons", {}).get(label)
                if button is not None:
                    button.configure(state=disabled)
        batch_enabled = self._batch_selection_ready(selected_views)
        if hasattr(self, "batch_button"):
            self.batch_button.configure(state=enabled if batch_enabled else disabled)
        if hasattr(self, "batch_menu"):
            for index in range(3):
                self.batch_menu.entryconfigure(index, state=enabled if batch_enabled else disabled)
        if hasattr(self, "toggle_row_button"):
            self.toggle_row_button.configure(
                state=enabled if self.selection_mode_var.get() and bool(self.tree.selection()) else disabled,
            )
        if has_doc:
            self.editor_path_var.set(str(state["document"].path))
        if root_path is None:
            self.action_hint_var.set("Add or select an explicitly chosen workspace root.")
        elif len(selected_views) > 1:
            self.action_hint_var.set(
                f"{len(selected_views)} selected · batch move, export, and recoverable delete require one root and non-overlapping paths."
            )
        elif selected is None:
            self.action_hint_var.set(
                "New/Import apply to this root; select a JSON/JSONL/ZIP or folder for other file actions."
            )
        elif selected[1] == root_path:
            self.action_hint_var.set(
                "Root selected. New/Import apply here; select a nested item to Rename/Move/Delete/Export."
            )
        else:
            self.action_hint_var.set("File changes are backed up; external edits and name conflicts are never overwritten.")

    def _batch_selection_ready(self, selected):
        if len(selected) < 2 or len({item[0] for item in selected}) != 1:
            return False
        root = selected[0][0]
        paths = tuple(item[1] for item in selected)
        if any(path == root for path in paths):
            return False
        return not any(
            parent in paths
            for path in paths
            for parent in path.parents
            if parent != root
        )

    def _has_undo(self, root):
        if root is None:
            return False
        try:
            return workspace.has_recoverable_deletions(root)
        except (OSError, ValueError):
            return False

    def add_root_dialog(self):
        if not self._before_file_dialog():
            return
        path = self.filedialog.askdirectory(title="Select a local game or learning-data folder", mustexist=True)
        if not path:
            return
        try:
            root = workspace.normalize_root(path)
        except (OSError, ValueError) as error:
            self._set_status(str(error))
            return
        if root not in self.roots:
            self.roots.append(root)
        self._set_active_root(root)
        self.refresh_tree(select_root=root)
        self._set_status(f"Workspace added for this session only: {root}")

    def close_root(self):
        if self.active_root is None:
            return
        root = self.active_root
        states = [state for state in self.documents.values() if state["document"].root == root]
        if not self._resolve_unsaved(states, "Close this selected root?" ):
            return
        for state in tuple(states):
            self._close_state_now(state)
        self.roots.remove(root)
        root_key = os.path.normcase(str(root))
        self.checked_paths = {key for key in self.checked_paths if key[0] != root_key}
        self._set_active_root(self.roots[-1] if self.roots else None)
        self.refresh_tree(select_root=self.active_root)
        self._set_status("The root was closed for this session; no files were removed.")

    def refresh_tree(self, select_root=None):
        previous = self._selected_view()
        previous_path = previous[1] if previous else None
        if select_root is not None and previous is not None and previous[0] != select_root:
            previous_path = None
        self.tree.delete(*self.tree.get_children(""))
        self.path_by_iid.clear()
        self.kind_by_iid.clear()
        self.root_iid_by_path.clear()
        query = self.query_var.get()
        filter_kind = {
            "All files": "all", "JSON": "json", "JSONL": "jsonl",
            "Learning ZIP": "zip", "Folders": "folders",
        }.get(self.filter_var.get(), "all")
        sort_by = self.sort_var.get().casefold()
        roots_to_scan = self.roots
        if self.scope_var.get() == "Current root" and self.active_root in self.roots:
            roots_to_scan = [self.active_root]
        skipped = 0
        skipped_sensitive = 0
        truncated_roots = []
        selected_iid = None
        for index, root in enumerate(self.roots):
            root_iid = f"root:{index}"
            self.root_iid_by_path[self._key(root)] = root_iid
            self.path_by_iid[root_iid] = (root, root, True)
            self.kind_by_iid[root_iid] = "root"
            root_label = root.name or "Workspace"
            self.tree.insert("", "end", iid=root_iid, text=f"{root_label} — {root}",
                             values=("", "Selected root", "", ""), open=True)
            if root not in roots_to_scan:
                continue
            try:
                listing = workspace.scan_workspace(
                    root, query=query, filter_kind=filter_kind, sort_by=sort_by, limit=5_000,
                )
            except (OSError, ValueError) as error:
                skipped += 1
                continue
            skipped += listing.skipped_links
            skipped_sensitive += listing.skipped_sensitive
            if listing.truncated:
                truncated_roots.append(root.name)
            grouped = {}
            for entry in listing.entries:
                parent = PurePosixPath(entry.relative).parent.as_posix()
                parent = "" if parent == "." else parent
                grouped.setdefault(parent, []).append(entry)

            pending = deque([("", root_iid)])
            while pending:
                parent_relative, parent_iid = pending.popleft()
                children = workspace.sort_entries(tuple(grouped.get(parent_relative, ())), sort_by)
                for entry in children:
                    iid = f"{index}|{entry.relative}"
                    kind = "Folder" if entry.is_directory else (
                        "Learning ZIP" if entry.path.suffix.casefold() == ".zip"
                        else entry.path.suffix.lstrip(".").upper() or "File"
                    )
                    size = "" if entry.is_directory else f"{entry.size:,} B"
                    try:
                        modified = datetime.fromtimestamp(entry.modified_ns / 1_000_000_000).astimezone().strftime("%Y-%m-%d %H:%M")
                    except (OSError, OverflowError, ValueError):
                        modified = "Unavailable"
                    checked_key = (os.path.normcase(str(root)), os.path.normcase(str(entry.path)))
                    checked = "[x]" if checked_key in self.checked_paths else "[ ]"
                    self.tree.insert(parent_iid, "end", iid=iid, text=entry.path.name,
                                     values=(checked, kind, size, modified))
                    self.path_by_iid[iid] = (root, entry.path, entry.is_directory)
                    self.kind_by_iid[iid] = kind
                    if entry.is_directory:
                        pending.append((entry.relative, iid))
                    if previous_path and entry.path == previous_path:
                        selected_iid = iid

            if select_root == root and selected_iid is None:
                selected_iid = root_iid
        if selected_iid and selected_iid in self.tree.get_children(""):
            self.tree.selection_set(selected_iid)
        elif selected_iid and self.tree.exists(selected_iid):
            self.tree.selection_set(selected_iid)
            self.tree.see(selected_iid)
        elif self.active_root in self.roots:
            self.tree.selection_set(self.root_iid_by_path[self._key(self.active_root)])
        if truncated_roots or skipped or skipped_sensitive:
            details = []
            if skipped:
                details.append(f"Skipped {skipped} inaccessible or linked entries")
            if skipped_sensitive:
                details.append(f"Skipped {skipped_sensitive} protected secret or credential paths")
            if truncated_roots:
                details.append("Scan limit reached for " + ", ".join(truncated_roots))
            self._set_status("; ".join(details) + ".")
        if hasattr(self, "toggle_row_button"):
            state = "normal" if self.selection_mode_var.get() and self.tree.selection() else "disabled"
            self.toggle_row_button.configure(state=state)
        self._update_controls()

    def _selected_path(self):
        selected = self._selected_view()
        if selected is None:
            raise workspace.WorkspaceError("Select a file or folder first")
        return selected

    def open_selected(self):
        try:
            root, path, is_directory = self._selected_path()
            if is_directory:
                return
            suffix = path.suffix.casefold()
            if suffix == ".zip":
                self.on_load_package(path)
                return
            if suffix not in workspace.EDITABLE_SUFFIXES:
                raise workspace.WorkspaceError("Open is available for JSON/JSONL and validated learning ZIP files")
            key = self._key(path)
            if key in self.documents:
                state = self.documents[key]
                self.editor_tabs.select(state["tab"])
                return
            document = workspace.open_document(root, path)
            self._create_editor(document)
            self._set_status(f"Opened {document.path}; original text was not changed.")
        except (OSError, ValueError, UnicodeError) as error:
            self._set_status(str(error))

    def _create_editor(self, document):
        self._remove_empty_editor()
        tk, ttk = self.tk, self.ttk
        frame = ttk.Frame(self.editor_tabs, style="Panel.TFrame", padding=4)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)
        numbers = tk.Text(frame, width=5, padx=4, state="disabled", wrap="none",
                          bg="#0D1112", fg="#70868A", relief="flat", takefocus=0)
        editor = tk.Text(frame, undo=True, wrap="none", font=("Consolas", 10),
                         bg="#111516", fg="#E8F0F1", insertbackground="#FFFFFF",
                         selectbackground="#176B73", relief="flat", padx=8, pady=6)
        y_scroll = ttk.Scrollbar(frame, orient="vertical", command=editor.yview)
        x_scroll = ttk.Scrollbar(frame, orient="horizontal", command=editor.xview)
        editor.configure(xscrollcommand=x_scroll.set)

        def update_scroll(first, last):
            y_scroll.set(first, last)
            numbers.yview_moveto(first)

        editor.configure(yscrollcommand=update_scroll)
        numbers.grid(row=0, column=0, sticky="ns")
        editor.grid(row=0, column=1, sticky="nsew")
        y_scroll.grid(row=0, column=2, sticky="ns")
        x_scroll.grid(row=1, column=1, sticky="ew")
        validation_var = tk.StringVar(value="Loaded without changing the source file.")
        ttk.Label(frame, textvariable=validation_var, wraplength=900,
                  justify="left").grid(row=2, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        editor.insert("1.0", document.text)
        editor.edit_modified(False)
        state = {"document": document, "editor": editor, "numbers": numbers,
                 "frame": frame, "validation": validation_var, "dirty": False, "tab": str(frame)}
        self.states_by_tab[state["tab"]] = state
        self.documents[self._key(document.path)] = state

        def update_numbers(*_args):
            count = max(1, int(editor.index("end-1c").split(".")[0]))
            numbers.configure(state="normal")
            numbers.delete("1.0", "end")
            numbers.insert("1.0", "\n".join(str(index) for index in range(1, count + 1)))
            numbers.configure(state="disabled")
            numbers.yview_moveto(editor.yview()[0])

        def changed(_event=None):
            editor.edit_modified(False)
            self._sync_dirty(state)
            update_numbers()

        editor.bind("<<Modified>>", changed)
        editor.bind("<KeyRelease>", update_numbers)
        editor.bind("<ButtonRelease-1>", update_numbers)
        update_numbers()
        relative_name = document.path.relative_to(document.root).as_posix()
        tab_title = f"{document.root} · {relative_name}"
        self.editor_tabs.add(frame, text=tab_title)
        self.editor_tabs.select(frame)
        self._sync_dirty(state)
        self._update_controls()

    def _editor_text(self, state):
        return state["editor"].get("1.0", "end-1c")

    def _sync_dirty(self, state):
        state["dirty"] = self._editor_text(state) != state["document"].text
        doc = state["document"]
        relative_name = doc.path.relative_to(doc.root).as_posix()
        title = f"{doc.root} · {relative_name}" + ("  * Unsaved" if state["dirty"] else "")
        self.editor_tabs.tab(state["tab"], text=title)
        self._update_controls()

    def _replace_editor_text(self, state, value):
        editor = state["editor"]
        editor.delete("1.0", "end")
        editor.insert("1.0", value)
        editor.edit_modified(False)
        self._sync_dirty(state)

    def _save_state(self, state):
        try:
            saved = workspace.save_document(
                state["document"].root, state["document"], self._editor_text(state),
            )
        except (OSError, ValueError) as error:
            self._set_status(f"Save failed; your editor text is still open. {error}")
            return False
        state["document"] = saved
        self._sync_dirty(state)
        state["validation"].set(
            f"Saved with a recoverable backup: {saved.backup_path}" if saved.backup_path
            else "No file change was needed."
        )
        self._set_status(f"Saved {saved.path}; previous bytes are in the selected root's recovery folder.")
        return True

    def save_current(self):
        state = self._current_state()
        if state:
            self._save_state(state)

    def undo_current(self):
        self._apply_editor_history("edit_undo", "Undo")

    def redo_current(self):
        self._apply_editor_history("edit_redo", "Redo")

    def _apply_editor_history(self, method, label):
        state = self._current_state()
        if state is None:
            return
        try:
            getattr(state["editor"], method)()
        except (AttributeError, getattr(self.tk, "TclError", Exception)):
            self._set_status(f"No {label.lower()} edit is available in this tab.")
            return
        self._sync_dirty(state)
        self._set_status(f"{label} applied to the current editor buffer; use Save to write it.")

    def _resolve_unsaved(self, states, message):
        dirty = [state for state in states if self._is_dirty(state)]
        if not dirty:
            return True
        answer = self.messagebox.askyesnocancel(
            "Unsaved learning data",
            f"{message}\n\nYes: save all {len(dirty)} edited file(s).\nNo: discard unsaved text and continue.\nCancel: keep editing.",
            parent=self._parent(),
        )
        if answer is None:
            return False
        if answer:
            for state in dirty:
                if not self._save_state(state):
                    return False
        else:
            for state in dirty:
                self._replace_editor_text(state, state["document"].text)
        return True

    def _parent(self):
        return self.shell.winfo_toplevel()

    def _before_file_dialog(self):
        callback = getattr(self, "before_file_dialog", None)
        if callback is None:
            return True
        try:
            if callback() is False:
                return False
        except Exception as error:
            self._set_status(
                "The file dialog was not opened because capture could not be safely paused. "
                + str(error)
            )
            return False
        return True

    def _is_dirty(self, state):
        return self._editor_text(state) != state["document"].text

    def confirm_pending_changes(self):
        return self._resolve_unsaved(tuple(self.documents.values()), "Leave the Learning data page or close ShadowPlayer?")

    def _current_path_for_state(self, state):
        try:
            current = workspace.open_document(state["document"].root, state["document"].path)
        except (OSError, ValueError) as error:
            self._set_status(f"The file could not be checked; your editor text remains open. {error}")
            return False
        if current.snapshot != state["document"].snapshot:
            self._set_status(f"External change detected for {current.path}; resolve it before replacing or moving the file.")
            return False
        return True

    def _close_state_now(self, state):
        self.documents.pop(self._key(state["document"].path), None)
        self.states_by_tab.pop(state["tab"], None)
        if state["tab"] in self.editor_tabs.tabs():
            self.editor_tabs.forget(state["tab"])
        self._show_empty_editor()
        self._update_controls()

    def close_current_tab(self):
        state = self._current_state()
        if not state:
            return
        if not self._resolve_unsaved((state,), "Close this editor tab?"):
            return
        self._close_state_now(state)
        self._last_editor_tab = self.editor_tabs.select()
        self._set_status("Editor tab closed.")

    def reload_current(self):
        state = self._current_state()
        if not state:
            return
        if self._is_dirty(state):
            answer = self.messagebox.askyesnocancel(
                "Reload file",
                "Reload the file from disk? Yes saves first, No discards unsaved text, Cancel keeps the editor open.",
                parent=self._parent(),
            )
            if answer is None:
                return
            if answer and not self._save_state(state):
                return
        try:
            reloaded = workspace.open_document(state["document"].root, state["document"].path)
        except (OSError, ValueError) as error:
            self._set_status(f"Reload failed; the current editor text remains open. {error}")
            return
        state["document"] = reloaded
        self._replace_editor_text(state, reloaded.text)
        state["validation"].set("Reloaded after validation-free text read; use Validate to inspect syntax.")
        self._set_status(f"Reloaded {reloaded.path} from disk.")

    def validate_current(self):
        state = self._current_state()
        if not state:
            return
        issues = workspace.validate_document_text(
            self._editor_text(state), state["document"].path.suffix,
        )
        if issues:
            detail = "; ".join(
                f"line {issue.line}, column {issue.column}: {issue.message}"
                for issue in issues[:10]
            )
            if len(issues) > 10:
                detail += f"; {len(issues) - 10} more errors"
            state["validation"].set("Invalid text — " + detail)
            self._set_status(state["validation"].get())
        else:
            state["validation"].set("Valid JSON." if state["document"].path.suffix.casefold() == ".json"
                                     else "Every nonblank JSONL line is valid.")
            self._set_status(state["validation"].get())

    def format_current(self):
        state = self._current_state()
        if not state:
            return
        try:
            original = self._editor_text(state)
            formatted = workspace.format_document_text(original, state["document"].path.suffix)
        except (OSError, ValueError) as error:
            self._set_status(f"Format was not applied; the editor text is unchanged. {error}")
            return
        self._replace_editor_text(state, formatted)
        issues = workspace.validate_document_text(formatted, state["document"].path.suffix)
        state["validation"].set(
            f"Formatted valid rows; kept {len(issues)} malformed line(s) unchanged."
            if issues else "Formatted in the editor buffer; Save to write the file."
        )

    def compare_current(self):
        state = self._current_state()
        if state is None:
            return
        document = state["document"]
        try:
            saved = workspace.open_document(document.root, document.path)
        except (OSError, ValueError) as error:
            self._set_status(f"Could not compare the draft with the current file; editor text is unchanged. {error}")
            return
        diff = workspace.diff_text(
            saved.text, self._editor_text(state),
            before_label=f"disk/{document.path.name}", after_label=f"draft/{document.path.name}",
        )
        if not diff:
            self.messagebox.showinfo("Compare draft", "The current editor buffer matches its saved version.", parent=self._parent())
            return
        dialog = self.tk.Toplevel(self._parent())
        dialog.title("Draft differences — current file to editor")
        dialog.transient(self._parent())
        dialog.geometry("900x600")
        view = self.tk.Text(dialog, wrap="none", font=("Consolas", 10), undo=False)
        scroll_y = self.ttk.Scrollbar(dialog, orient="vertical", command=view.yview)
        scroll_x = self.ttk.Scrollbar(dialog, orient="horizontal", command=view.xview)
        view.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        view.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        dialog.rowconfigure(0, weight=1)
        dialog.columnconfigure(0, weight=1)
        view.insert("1.0", diff)
        view.configure(state="disabled")
        ttk = self.ttk
        ttk.Button(dialog, text="Close", command=dialog.destroy).grid(row=2, column=1, sticky="e", padx=6, pady=6)

    def inspect_selected(self):
        selected = self._selected_view()
        if selected is None or selected[2]:
            self._set_status("Select a JSON, JSONL, or learning ZIP file to inspect.")
            return
        root, path, _is_directory = selected
        try:
            report = workspace.check_file_integrity(root, path)
        except (OSError, ValueError, UnicodeError) as error:
            self._set_status(f"Integrity inspection failed without changing the file. {error}")
            return
        state = self.documents.get(self._key(path))
        external_change = bool(
            state and state["document"].snapshot.sha256 != report["sha256"]
        )
        lines = [
            f"{report['format']} · {report['size_bytes']:,} bytes",
            f"SHA-256: {report['sha256']}",
            "Format/schema check: " + ("valid" if report["valid"] else "invalid"),
        ]
        if report["format"] == "JSONL":
            lines.append(f"Nonblank rows: {report['record_count']:,}")
        elif report["format"] == "JSON":
            lines.append(f"JSON values/array records: {report['record_count']:,}")
        if report["model"]:
            model = report["model"]
            actions = model["action_counts"]
            lines.extend((
                f"Model data: {model['algorithm']} · v{model['package_version']} package · "
                f"{model['sample_count']:,} Signal Catch sample(s) · "
                f"actions left/neutral/right: {actions[-1]}/{actions[0]}/{actions[1]}",
                "Teach quality: " + workspace.format_quality_summary(model.get("teach_quality")),
                "The ZIP was inspected without replacing the active in-memory model.",
            ))
            version = model.get("package_version")
            if model.get("visual_example_count", 0):
                visual_actions = model["visual_action_counts"]
                if version == 7:
                    visual_unit_name = "independent visual project(s)"
                else:
                    visual_unit_name = "packaged visual dataset(s)"
                lines.append(
                    "Visual teaching data only: "
                    f"{model['visual_example_count']:,} example(s) across "
                    f"{model['visual_project_count']:,} {visual_unit_name}, "
                    f"{model['visual_label_count']:,} confirmed label(s); actions "
                    f"left/neutral/right/unlabeled: "
                    f"{visual_actions['left']}/{visual_actions['neutral']}/"
                    f"{visual_actions['right']}/{visual_actions['unlabeled']}. "
                    "Inspection did not fit or activate a visual model."
                )
                for project_index, project in enumerate(
                        model.get("visual_project_counts", ()), start=1):
                    unit_name = "Visual project" if version == 7 else "Packaged visual dataset"
                    lines.append(
                        f"{unit_name} {project_index}: "
                        f"{project['examples']:,} example(s), "
                        f"{project['labels']:,} confirmed label(s)."
                    )
                if version == 6:
                    lines.append(
                        "Import may separate a v6 dataset into region projects by normalized region."
                    )
            if model.get("continuous_action_min") is not None:
                lines.append(
                    "Continuous action range retained: "
                    f"{model['continuous_action_min']:+.3f} to {model['continuous_action_max']:+.3f}."
                )
            lines.append(
                f"Temporal policy: {model['temporal_status']} · "
                f"{model['temporal_sample_count']:,} mapped demonstration row(s)."
            )
            visual_count = model.get("visual_example_count", 0)
            if version in (6, 7):
                source_counts = model.get("sample_source_counts") or {}
                if model.get("sample_count", 0) and source_counts:
                    ai_rows = source_counts.get("reviewed_ai_annotation", 0)
                    lines.append(
                        f"PlayStyle row provenance is present; {ai_rows:,} explicitly reviewed AI label(s)."
                    )
                elif visual_count:
                    lines.append(
                        "Visual example rows carry their own input-source labels; "
                        "the PlayStyle source category does not describe those rows."
                    )
                elif model.get("sample_count", 0):
                    lines.append("PlayStyle per-row provenance is unavailable.")
                if model.get("sample_count", 0):
                    lines.append(f"PlayStyle source category: {model['source_category']}.")
                lines.append(
                    f"Export scope: {model['consent_scope']}. "
                    "PlayStyle sample times are relative seconds; visual times are relative milliseconds within each segment. "
                    "Neither stores wall-clock timestamps."
                )
            else:
                if model.get("sample_source_counts") is not None:
                    ai_rows = model["sample_source_counts"].get("reviewed_ai_annotation", 0)
                    lines.append(
                        f"Per-row provenance is present; {ai_rows:,} explicitly reviewed AI label(s)."
                    )
                lines.append(
                    f"Source category: {model['source_category']} · export scope: {model['consent_scope']} · "
                    "sample times are relative elapsed seconds, not wall-clock timestamps."
                )
        if external_change:
            lines.append("Disk SHA-256 differs from the open editor snapshot; reload or compare before saving.")
        if report["issues"]:
            lines.append("Issues: " + "; ".join(report["issues"][:8]))
        else:
            lines.append("Content hash and supported data format checks completed; SHA-256 does not prove authorship.")
        self._set_details("\n".join(lines))
        self._set_status(f"Inspected {path.name} without changing it.")

    def analyze_workspace(self):
        if self.active_root is None:
            self._set_status("Select a workspace root first.")
            return
        try:
            summary = workspace.summarize_workspace(self.active_root)
        except (OSError, ValueError) as error:
            self._set_status(f"Workspace analysis stopped without writing files. {error}")
            return
        counts = summary["model_action_counts"]
        lines = [
            f"Learning data: {summary['files_scanned']} files · {summary['bytes_scanned']:,} bytes scanned",
            f"JSON: {summary['valid_json_files']} valid / {summary['invalid_json_files']} invalid",
            f"JSONL: {summary['jsonl_records']} nonblank rows / {summary['jsonl_invalid_lines']} invalid rows",
            f"Learning ZIPs: {summary['valid_models']} valid / {summary['invalid_models']} invalid · {summary['model_samples']} model samples",
            f"ZIP action rows left/neutral/right: {counts[-1]}/{counts[0]}/{counts[1]}",
            f"Visual teaching data: {summary['visual_examples']} example(s), {summary['visual_labels']} dataset/project-scoped confirmed label entries across {summary['visual_datasets']} packaged v6 dataset(s) and {summary['visual_projects']} v7 project(s); counted separately from Signal Catch samples.",
            f"Skipped: {summary['skipped_files']} by analysis bounds · {summary['skipped_sensitive']} sensitive paths · {summary['skipped_links']} links",
        ]
        if summary["model_continuous_action_min"] is not None:
            lines.append(
                "Continuous action range across scanned ZIPs: "
                f"{summary['model_continuous_action_min']:+.3f} to "
                f"{summary['model_continuous_action_max']:+.3f}."
            )
        if summary["truncated"]:
            lines.append("Statistics reached a file, byte, or tree-scan limit; displayed totals are partial.")
        lines.append(self._active_model_description())
        self._set_details("\n".join(lines))
        self._set_status("Read-only workspace statistics calculated; files and model state were not changed.")

    def _active_model_description(self):
        model = self.get_model() if self.get_model is not None else None
        if model is None or not getattr(model, "sample_count", 0):
            return "Active model: none · Train a varied in-app Teach sample set or load a validated learning ZIP."
        readiness = "ready" if getattr(model, "ready", False) else "not trained / insufficient action diversity"
        source = self.get_model_source() if self.get_model_source is not None else None
        source_label = Path(source).name if source else "in-memory Teach session"
        samples = (
            model.trained_samples() if getattr(model, "ready", False)
            else model.recorded_samples()
        )
        action_summary = workspace.summarize_model_actions(samples)
        actions = action_summary["action_counts"]
        temporal_model = self.get_temporal_model() if self.get_temporal_model is not None else None
        strategy = self.get_active_strategy() if self.get_active_strategy is not None else "PlayStyle"
        if strategy == "Temporal" and temporal_model is None:
            algorithm = "unavailable (Temporal is selected; no fallback is used)"
        else:
            algorithm = workspace.model_algorithm(
                model, samples, temporal_model if strategy == "Temporal" else None,
            )
        optional_temporal = ""
        if temporal_model is not None and strategy != "Temporal":
            temporal_name = temporal_model.to_dict().get("algorithm", "unknown")
            optional_temporal = f" · opt-in Temporal {temporal_name} is loaded but not selected"
        continuous = ""
        if action_summary["continuous_action_min"] is not None:
            continuous = (
                f" · continuous action range {action_summary['continuous_action_min']:+.3f}"
                f" to {action_summary['continuous_action_max']:+.3f}"
            )
        return (
            f"Active strategy: {strategy} · algorithm {algorithm} · {model.sample_count} samples · "
            f"{readiness} · source {source_label} · left/neutral/right "
            f"{actions[-1]}/{actions[0]}/{actions[1]}{continuous}{optional_temporal} · "
            "sample times are relative elapsed seconds; no wall-clock timestamp is stored."
        )

    def update_active_model(self):
        self.active_model_var.set(self._active_model_description())

    def create_file(self):
        folder = self._target_folder()
        if folder is None:
            return
        name = self.simpledialog.askstring("New data file", "Enter a .json or .jsonl file name:", parent=self._parent())
        if name is None:
            return
        try:
            path = workspace.create_file(self.active_root, folder, name, "")
            self.refresh_tree(select_root=self.active_root)
            self._open_path(self.active_root, path)
            self._set_status(f"Created {path} without replacing existing files.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def create_folder(self):
        folder = self._target_folder()
        if folder is None:
            return
        name = self.simpledialog.askstring("New folder", "Enter a folder name:", parent=self._parent())
        if name is None:
            return
        try:
            path = workspace.create_folder(self.active_root, folder, name)
            self.refresh_tree()
            self._set_status(f"Created folder {path}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def _open_path(self, root, path):
        key = self._key(path)
        if key in self.documents:
            self.editor_tabs.select(self.documents[key]["tab"])
            return
        document = workspace.open_document(root, path)
        self._create_editor(document)

    def _open_selected_for_action(self):
        try:
            root, path, is_directory = self._selected_path()
            if is_directory:
                return None
            return root, path
        except (OSError, ValueError) as error:
            self._set_status(str(error))
            return None

    def _affected_states(self, root, path):
        return [state for state in self.documents.values()
                if state["document"].root == root
                and (state["document"].path == path or path in state["document"].path.parents)]

    def open_file_from_tree(self):
        opened = self._open_selected_for_action()
        if opened:
            root, path = opened
            self._open_path(root, path)

    def _rebase_states(self, source, destination, states):
        for state in states:
            old_path = state["document"].path
            relative = old_path.relative_to(source)
            new_path = destination / relative
            new_document = workspace.open_document(state["document"].root, new_path)
            self.documents.pop(self._key(old_path), None)
            state["document"] = new_document
            self.documents[self._key(new_path)] = state
            self.editor_path_var.set(str(new_path))
            self._sync_dirty(state)

    def _check_relocation_states(self, states):
        dirty = [state for state in states if self._is_dirty(state)]
        if dirty:
            answer = self.messagebox.askyesnocancel(
                "Unsaved data before move",
                "Move or rename these open files? Yes saves first; No keeps the unsaved text open at the new path; Cancel stops the operation.",
                parent=self._parent(),
            )
            if answer is None:
                return False
            if answer:
                for state in dirty:
                    if not self._save_state(state):
                        return False
        return all(self._current_path_for_state(state) for state in states)

    def rename_selected(self):
        try:
            root, source, is_directory = self._selected_path()
            if source == root:
                raise workspace.WorkspaceError("A selected root cannot be renamed here")
            new_name = self.simpledialog.askstring("Rename item", "Enter the new name:", initialvalue=source.name,
                                                   parent=self._parent())
            if new_name is None:
                return
            states = self._affected_states(root, source)
            if states and Path(new_name).suffix.casefold() not in workspace.EDITABLE_SUFFIXES:
                raise workspace.WorkspaceError("An open editor tab can only be renamed to .json or .jsonl")
            if not self._check_relocation_states(states):
                return
            target_preview = source.parent / new_name
            if not self.messagebox.askyesno(
                "Confirm rename", f"Rename:\n{source}\n\nTo:\n{target_preview}\n\nExisting items are never overwritten.",
                parent=self._parent(),
            ):
                return
            target = workspace.rename_entry(root, source, new_name)
            self._rebase_states(source, target, states)
            self.refresh_tree()
            self._set_status(f"Renamed to {target}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def move_selected(self):
        try:
            views = self._selected_views()
            if not views:
                raise workspace.WorkspaceError("Select one or more files or folders to move")
            root = views[0][0]
            paths = tuple(view[1] for view in views)
            if any(view[0] != root for view in views) or any(path == root for path in paths):
                raise workspace.WorkspaceError("Move selected items from one workspace root; roots cannot be moved")
            if not self._before_file_dialog():
                return
            destination = self.filedialog.askdirectory(
                parent=self._parent(), title="Choose a destination inside the selected root",
                initialdir=str(root), mustexist=True,
            )
            if not destination:
                return
            destination = workspace.resolve_in_root(root, destination)
            plan = workspace.plan_move_entries(root, paths, destination)
            states_by_source = [(source, self._affected_states(root, source)) for source in paths]
            states = list({id(state): state for _source, affected in states_by_source for state in affected}.values())
            if not self._check_relocation_states(states):
                return
            targets = "\n".join(f"{source}  →  {target}" for source, target in plan[:8])
            if len(plan) > 8:
                targets += f"\n…and {len(plan) - 8} more item(s)"
            if not self.messagebox.askyesno(
                "Confirm move", f"Move {len(paths)} item(s) within the selected root?\n\n{targets}\n\nExisting items are never overwritten. A failed batch is rolled back.",
                parent=self._parent(),
            ):
                return
            moved = workspace.move_entries(root, paths, destination)
            for source, target, affected in zip(paths, moved, (item[1] for item in states_by_source)):
                self._rebase_states(source, target, affected)
            self.checked_paths.clear()
            self.refresh_tree(select_root=root)
            self._set_status(f"Moved {len(moved)} item(s). Existing paths were not overwritten.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def delete_selected(self):
        try:
            views = self._selected_views()
            if not views:
                raise workspace.WorkspaceError("Select one or more files or folders to move to recovery")
            root = views[0][0]
            paths = workspace.plan_trash_entries(root, tuple(view[1] for view in views))
            if any(view[0] != root or view[1] == root for view in views):
                raise workspace.WorkspaceError("Delete selected items from one workspace root; roots cannot be deleted")
            states = list({
                id(state): state
                for path in paths
                for state in self._affected_states(root, path)
            }.values())
            if not all(self._current_path_for_state(state) for state in states):
                return
            preview = "\n".join(str(path) for path in paths[:8])
            if len(paths) > 8:
                preview += f"\n…and {len(paths) - 8} more item(s)"
            if not self.messagebox.askyesno(
                "Move to recoverable workspace trash?",
                f"Move {len(paths)} item(s) to the recovery folder? Nothing is permanently deleted.\n\n{preview}\n\nA failed batch is rolled back. Use Recycle bin to restore individual items or Undo delete for the latest batch.",
                parent=self._parent(),
            ):
                return
            if not self._resolve_unsaved(
                states,
                "Save edited files into recovery first, or discard their unsaved text and recover the last saved versions?",
            ):
                return
            if not all(self._current_path_for_state(state) for state in states):
                return
            trashed = workspace.trash_entries(root, paths)
            self.checked_paths.clear()
            for state in tuple(states):
                self._close_state_now(state)
            self.refresh_tree(select_root=root)
            self._set_status(f"Moved {len(trashed)} item(s) to recoverable workspace trash; no data was permanently deleted.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def undo_delete(self):
        if self.active_root is None:
            return
        try:
            restored = workspace.undo_last_delete(self.active_root)
            self.refresh_tree(select_root=self.active_root)
            self._set_status(f"Restored {restored}; no existing path was overwritten.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def open_recycle_bin(self):
        if self.active_root is None:
            self._set_status("Select a workspace root first.")
            return
        root = self.active_root
        dialog = self.tk.Toplevel(self._parent())
        dialog.title(f"Recycle bin — {root.name}")
        dialog.transient(self._parent())
        dialog.geometry("760x420")
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        columns = ("kind", "deleted")
        tree = self.ttk.Treeview(dialog, columns=columns, show=("tree", "headings"), selectmode="browse")
        tree.heading("#0", text="Original path")
        tree.heading("kind", text="Item")
        tree.heading("deleted", text="Moved to recovery")
        tree.column("#0", width=390, stretch=True)
        tree.column("kind", width=100, stretch=False)
        tree.column("deleted", width=190, stretch=False)
        tree.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        scroll = self.ttk.Scrollbar(dialog, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=1, sticky="ns", pady=8)
        feedback = self.tk.StringVar(value="Items are recoverable. This view has no permanent-delete action.")
        self.ttk.Label(dialog, textvariable=feedback, wraplength=700, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=8,
        )
        items_by_id = {}

        def refresh_items():
            tree.delete(*tree.get_children(""))
            items_by_id.clear()
            try:
                items = workspace.list_recoverable_deletions(root)
            except (OSError, ValueError) as error:
                feedback.set(f"Could not read recovery metadata. {error}")
                return
            for index, item in enumerate(items):
                iid = f"recovery-{index}"
                try:
                    moved_at = datetime.fromtimestamp(item["deleted_ns"] / 1_000_000_000).astimezone().strftime("%Y-%m-%d %H:%M:%S")
                except (OSError, OverflowError, ValueError):
                    moved_at = "Unavailable"
                tree.insert("", "end", iid=iid, text=item["relative_path"],
                            values=("Folder" if item["is_directory"] else "File", moved_at))
                items_by_id[iid] = item
            feedback.set(f"{len(items)} recoverable item(s). Restore is explicit; files are never overwritten.")

        def restore_selected():
            selected = tree.selection()
            if not selected or selected[0] not in items_by_id:
                feedback.set("Select a recovery item to restore.")
                return
            item = items_by_id[selected[0]]
            try:
                restored = workspace.restore_recoverable_item(
                    root, item["bucket_id"], item["relative_path"],
                )
            except (OSError, ValueError) as error:
                feedback.set(f"Restore stopped; the recovery item remains available. {error}")
                return
            refresh_items()
            self.refresh_tree(select_root=root)
            feedback.set(f"Restored {restored}; no existing path was overwritten.")

        actions = self.ttk.Frame(dialog, style="Panel.TFrame")
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=8)
        self.ttk.Button(actions, text="Restore selected", command=restore_selected).pack(side="left")
        self.ttk.Button(actions, text="Close", command=dialog.destroy).pack(side="right")
        refresh_items()

    def export_selected(self):
        try:
            views = self._selected_views()
            if not views:
                raise workspace.WorkspaceError("Select one or more files or folders to export")
            root = views[0][0]
            if any(view[0] != root or view[1] == root for view in views):
                raise workspace.WorkspaceError("Export selected items from one workspace root")
            paths = tuple(view[1] for view in views)
            if not self._before_file_dialog():
                return
            destination = self.filedialog.askdirectory(
                parent=self._parent(), title="Choose an empty local folder for exported copies",
                mustexist=True,
            )
            if not destination:
                return
            plan = workspace.plan_export_entries(root, paths, destination)
            preview = "\n".join(str(plan.destination / item.name) for item in plan.items[:8])
            if len(plan.items) > 8:
                preview += f"\n…and {len(plan.items) - 8} more item(s)"
            if not self.messagebox.askyesno(
                "Confirm batch export",
                f"Copy {len(plan.items)} item(s) to this local folder?\n\n{preview}\n\nExisting items are never overwritten; a failed batch is rolled back.",
                parent=self._parent(),
            ):
                return
            exported = workspace.execute_export_plan(plan)
            self._set_status(f"Exported {len(exported)} item(s) as copies. Workspace originals were unchanged.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def import_file_dialog(self):
        try:
            root, folder = self.active_root, self._target_folder()
            if root is None or folder is None:
                raise workspace.WorkspaceError("Select a workspace root first")
            if not self._before_file_dialog():
                return
            source = self.filedialog.askopenfilename(
                parent=self._parent(), title="Import a copy into the selected workspace",
                filetypes=(("Learning data and package files", "*.json *.jsonl *.zip"), ("All files", "*.*")),
            )
            if not source:
                return
            plan = workspace.plan_import_entries(root, (source,), folder)
            target_preview = plan.destination / plan.items[0].name
            if not self.messagebox.askyesno(
                "Confirm import", f"Copy from:\n{source}\n\nInto:\n{target_preview}\n\nExisting files are never overwritten.",
                parent=self._parent(),
            ):
                self._set_status("Import cancelled; the source and workspace were unchanged.")
                return
            target = workspace.execute_import_plan(plan)[0]
            self.refresh_tree()
            self._set_status(f"Imported a copy to {target}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def import_folder_dialog(self):
        try:
            root, folder = self.active_root, self._target_folder()
            if root is None or folder is None:
                raise workspace.WorkspaceError("Select a workspace root first")
            if not self._before_file_dialog():
                return
            source = self.filedialog.askdirectory(parent=self._parent(), title="Choose a folder to copy", mustexist=True)
            if not source:
                return
            plan = workspace.plan_import_entries(root, (source,), folder)
            target_preview = plan.destination / plan.items[0].name
            if not self.messagebox.askyesno(
                "Confirm folder import", f"Copy folder from:\n{source}\n\nInto:\n{folder}\n\nDestination:\n{target_preview}\n\nExisting items are never overwritten.",
                parent=self._parent(),
            ):
                self._set_status("Folder import cancelled; the source and workspace were unchanged.")
                return
            target = workspace.execute_import_plan(plan)[0]
            self.refresh_tree()
            self._set_status(f"Imported folder copy to {target}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def handle_drop(self, paths):
        """Preview and copy native Explorer drops into the selected workspace folder."""
        try:
            root = self.active_root
            folder = self._target_folder()
            if root is None or folder is None:
                raise workspace.WorkspaceError("Select an explicitly chosen workspace root before dropping files")
            plan = workspace.plan_import_entries(root, paths, folder)
            targets = "\n".join(str(plan.destination / item.name) for item in plan.items[:8])
            if len(plan.items) > 8:
                targets += f"\n…and {len(plan.items) - 8} more item(s)"
            approved = self.messagebox.askyesno(
                "Copy local files into workspace?",
                f"Copy {len(plan.items)} local item(s) into:\n{plan.destination}\n\n{targets}\n\nOnly UTF-8 JSON/JSONL and validated ShadowPlayer learning ZIPs are accepted. Folder imports reject secrets, links, unsupported files, and conflicts. Sources are never moved. A failed batch is rolled back.",
                parent=self._parent(),
            )
            if not approved:
                self._set_status("Drop cancelled; sources and workspace files were unchanged.")
                return False
            imported = workspace.execute_import_plan(plan)
            self.refresh_tree(select_root=root)
            self._set_status(f"Copied {len(imported)} dropped item(s) into {plan.destination}; source files remain in place.")
            return True
        except (OSError, ValueError, TypeError) as error:
            self._set_status(f"Drop rejected; no workspace files were changed. {error}")
            return False

    def export_file_dialog(self):
        try:
            root, source, is_directory = self._selected_path()
            if is_directory:
                raise workspace.WorkspaceError("Select a file to export")
            if not self._before_file_dialog():
                return
            destination = self.filedialog.asksaveasfilename(
                parent=self._parent(), title="Export a copy outside this workspace",
                initialfile=source.name, confirmoverwrite=False,
            )
            if not destination:
                return
            if not self.messagebox.askyesno(
                "Confirm export", f"Copy from:\n{source}\n\nTo:\n{destination}\n\nThe destination will not be overwritten.",
                parent=self._parent(),
            ):
                return
            result = workspace.export_file(root, source, destination)
            self._set_status(f"Exported a copy to {result}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def export_folder_dialog(self):
        try:
            root, source, is_directory = self._selected_path()
            if not is_directory or source == root:
                raise workspace.WorkspaceError("Select a folder inside the workspace to export")
            if not self._before_file_dialog():
                return
            destination = self.filedialog.askdirectory(parent=self._parent(), title="Choose an export parent folder",
                                                       mustexist=True)
            if not destination:
                return
            target_preview = Path(destination) / source.name
            if not self.messagebox.askyesno(
                "Confirm folder export", f"Copy folder from:\n{source}\n\nTo:\n{target_preview}\n\nExisting items are never overwritten.",
                parent=self._parent(),
            ):
                return
            result = workspace.export_folder(root, source, destination)
            self._set_status(f"Exported a folder copy to {result}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def _set_status(self, message):
        self.status_var.set(message)
