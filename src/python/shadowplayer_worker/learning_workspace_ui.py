"""Tk views for the local learning-data workspace. OpenAI-Codex."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path, PurePosixPath
from collections import deque

if __package__:
    from . import learning_workspace as workspace
else:
    import learning_workspace as workspace


class LearningWorkspacePanel:
    """Manage explicitly selected roots and keep each open text buffer independent."""

    def __init__(self, parent, tk, ttk, messagebox, filedialog, simpledialog, on_load_package):
        self.tk = tk
        self.ttk = ttk
        self.messagebox = messagebox
        self.filedialog = filedialog
        self.simpledialog = simpledialog
        self.on_load_package = on_load_package
        self.roots = []
        self.active_root = None
        self.documents = {}
        self.states_by_tab = {}
        self.path_by_iid = {}
        self.kind_by_iid = {}
        self.root_iid_by_path = {}
        self.root_node_paths = {}
        self.status_var = tk.StringVar(value="No workspace selected. Add one or more local game-data folders.")
        self.path_var = tk.StringVar(value="No workspace selected")
        self.query_var = tk.StringVar(value="")
        self.filter_var = tk.StringVar(value="All files")
        self.sort_var = tk.StringVar(value="Name")
        self.scope_var = tk.StringVar(value="Current root")
        self.action_hint_var = tk.StringVar(value="Add a root or select a file or folder to enable workspace actions.")
        self._build(parent)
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
        ):
            button = ttk.Button(toolbar_three, text=text, command=command)
            button.pack(side="left", padx=(0, 4), pady=2)
            self.buttons[button] = ready
            self.action_buttons[text] = button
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
            tree_frame, columns=("kind", "size", "modified"),
            show=("tree", "headings"), selectmode="browse",
        )
        self.tree.heading("#0", text="Game / folder / file")
        self.tree.heading("kind", text="Type")
        self.tree.heading("size", text="Size")
        self.tree.heading("modified", text="Modified")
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

    def _remove_empty_editor(self):
        empty = getattr(self, "empty_tab_id", None)
        if empty and empty in self.editor_tabs.tabs():
            self.editor_tabs.forget(empty)
        self.empty_tab_id = None

    def _key(self, path):
        return os.path.normcase(str(path))

    def _selected_view(self):
        selection = self.tree.selection()
        if not selection:
            return None
        return self.path_by_iid.get(selection[0])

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
        selected = self._selected_view()
        if selected is None:
            self._update_controls()
            return
        selected_root = selected[0]
        root_changed = selected_root != self.active_root
        self._set_active_root(selected_root)
        if root_changed and self.scope_var.get() == "Current root":
            self.refresh_tree(select_root=selected_root)

    def _show_context_menu(self, event):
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

    def _current_state(self):
        selected = self.editor_tabs.select()
        return self.states_by_tab.get(selected)

    def _update_controls(self):
        root_path = self.active_root
        state = self._current_state()
        has_doc = state is not None
        enabled = "normal"
        disabled = "disabled"
        selected = self._selected_view()
        for button, ready in getattr(self, "buttons", {}).items():
            button.configure(state=enabled if ready(root_path, has_doc, selected) else disabled)
        if has_doc:
            self.editor_path_var.set(str(state["document"].path))
        if root_path is None:
            self.action_hint_var.set("Add or select an explicitly chosen workspace root.")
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

    def _has_undo(self, root):
        if root is None:
            return False
        try:
            return workspace.has_recoverable_deletions(root)
        except (OSError, ValueError):
            return False

    def add_root_dialog(self):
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
        truncated_roots = []
        selected_iid = None
        for index, root in enumerate(self.roots):
            root_iid = f"root:{index}"
            self.root_iid_by_path[self._key(root)] = root_iid
            self.path_by_iid[root_iid] = (root, root, True)
            self.kind_by_iid[root_iid] = "root"
            root_label = root.name or "Workspace"
            self.tree.insert("", "end", iid=root_iid, text=f"{root_label} — {root}",
                             values=("Selected root", "", ""), open=True)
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
                    self.tree.insert(parent_iid, "end", iid=iid, text=entry.path.name,
                                     values=(kind, size, modified))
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
        if truncated_roots or skipped:
            details = []
            if skipped:
                details.append(f"Skipped {skipped} inaccessible or linked entries")
            if truncated_roots:
                details.append("Scan limit reached for " + ", ".join(truncated_roots))
            self._set_status("; ".join(details) + ".")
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
            root, source, is_directory = self._selected_path()
            if source == root:
                raise workspace.WorkspaceError("A selected root cannot be moved here")
            destination = self.filedialog.askdirectory(
                parent=self._parent(), title="Choose a destination inside the selected root",
                initialdir=str(root), mustexist=True,
            )
            if not destination:
                return
            destination = workspace.resolve_in_root(root, destination)
            target_preview = destination / source.name
            states = self._affected_states(root, source)
            if not self._check_relocation_states(states):
                return
            if not self.messagebox.askyesno(
                "Confirm move", f"Move:\n{source}\n\nInto:\n{destination}\n\nExisting items are never overwritten.",
                parent=self._parent(),
            ):
                return
            target = workspace.move_entry(root, source, destination)
            self._rebase_states(source, target, states)
            self.refresh_tree()
            self._set_status(f"Moved to {target}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def delete_selected(self):
        try:
            root, path, is_directory = self._selected_path()
            if path == root:
                raise workspace.WorkspaceError("A selected root cannot be deleted")
            states = self._affected_states(root, path)
            if not all(self._current_path_for_state(state) for state in states):
                return
            if not self.messagebox.askyesno(
                "Move to recoverable workspace trash?",
                f"Move this item to a recovery folder? It will not be permanently deleted.\n\n{path}\n\nUse Undo delete in this root to restore it.",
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
            trashed = workspace.trash_entry(root, path)
            for state in tuple(states):
                self._close_state_now(state)
            self.refresh_tree()
            self._set_status(f"Moved {trashed} to recoverable workspace trash. Use Undo delete to restore it.")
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

    def import_file_dialog(self):
        try:
            root, folder = self.active_root, self._target_folder()
            if root is None or folder is None:
                raise workspace.WorkspaceError("Select a workspace root first")
            source = self.filedialog.askopenfilename(
                parent=self._parent(), title="Import a copy into the selected workspace",
                filetypes=(("Learning data and package files", "*.json *.jsonl *.zip"), ("All files", "*.*")),
            )
            if not source:
                return
            target_preview = folder / Path(source).name
            if not self.messagebox.askyesno(
                "Confirm import", f"Copy from:\n{source}\n\nInto:\n{target_preview}\n\nExisting files are never overwritten.",
                parent=self._parent(),
            ):
                return
            target = workspace.import_file(root, source, folder)
            self.refresh_tree()
            self._set_status(f"Imported a copy to {target}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def import_folder_dialog(self):
        try:
            root, folder = self.active_root, self._target_folder()
            if root is None or folder is None:
                raise workspace.WorkspaceError("Select a workspace root first")
            source = self.filedialog.askdirectory(parent=self._parent(), title="Choose a folder to copy", mustexist=True)
            if not source:
                return
            target_preview = folder / Path(source).name
            if not self.messagebox.askyesno(
                "Confirm folder import", f"Copy folder from:\n{source}\n\nInto:\n{folder}\n\nDestination:\n{target_preview}\n\nExisting items are never overwritten.",
                parent=self._parent(),
            ):
                return
            target = workspace.import_folder(root, source, folder)
            self.refresh_tree()
            self._set_status(f"Imported folder copy to {target}.")
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def export_file_dialog(self):
        try:
            root, source, is_directory = self._selected_path()
            if is_directory:
                raise workspace.WorkspaceError("Select a file to export")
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
