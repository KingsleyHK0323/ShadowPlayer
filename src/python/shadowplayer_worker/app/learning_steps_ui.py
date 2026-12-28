"""Scrollable in-memory Step history view for one selected game. OpenAI-Codex."""

from __future__ import annotations

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app.display_choices import bind_display_choices
from shadowplayer_worker.workspace import learning_workspace_steps as step_model


class LearningStepsView:
    """Show a bounded game's ordered history and safe before/after summaries."""

    ACTION_LABELS = {
        "database_row_insert": "Added database row",
        "database_row_update": "Updated database row",
        "database_row_delete": "Removed database row",
        "database_import_json": "Imported JSON or JSONL records",
        "database_export_jsonl": "Exported JSONL copy",
        "save_text": "Saved learning-data file",
        "format_draft": "Formatted draft",
        "undo_draft": "Undid draft edit",
        "redo_draft": "Redid draft edit",
        "rename_item": "Renamed workspace item",
        "move_items": "Moved workspace items",
        "import_items": "Imported copies",
        "export_items": "Exported copies",
        "move_to_recovery": "Moved items to recovery",
        "restore_recovery_item": "Restored recovery item",
        "undo_recovery_batch": "Restored recovery batch",
        "create_file": "Created learning-data file",
        "create_folder": "Created folder",
        "create_database": "Created SQLite database",
        "connect_game_folder": "Connected game folder",
    }

    def __init__(self, owner, root, game_id, history):
        self.owner = owner
        self._closed = False
        self.root = root
        self.game_id = game_id
        self.history = history
        self.scope_var = owner.tk.StringVar(value="All Steps")
        self.frame = owner.ttk.Frame(owner.editor_tabs, style="Panel.TFrame", padding=6)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(1, weight=3)
        self.frame.rowconfigure(3, weight=2)
        self._build()
        owner.editor_tabs.add(
            self.frame, text=f"Steps · {owner._root_display_label(root)}",
        )
        self.tab = str(self.frame)
        self.refresh()

    def _build(self):
        ttk = self.owner.ttk
        toolbar = ttk.Frame(self.frame, style="Panel.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        ttk.Label(toolbar, text="Show").pack(side="left", padx=(0, 4))
        self.scope_box = ttk.Combobox(
            toolbar, textvariable=self.scope_var, values=("All Steps", "Draft", "Saved"),
            state="readonly", width=12,
        )
        self.scope_box.pack(side="left", padx=(0, 5))
        bind_display_choices(self.scope_box, self.scope_var)
        scope_selected = lambda _event: self.refresh()
        try:
            self.scope_box.bind("<<ComboboxSelected>>", scope_selected, add="+")
        except TypeError:
            self.scope_box.bind("<<ComboboxSelected>>", scope_selected)
        ttk.Button(toolbar, text="Refresh", command=self.refresh).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Close Steps", command=self.close).pack(side="right", padx=3)
        self.tree = ttk.Treeview(
            self.frame,
            columns=("time", "action", "target", "scope", "count"),
            show="headings", selectmode="browse", height=9,
        )
        for name, title, width in (
            ("time", "Time (UTC)", 175), ("action", "Step", 170),
            ("target", "Game data target", 280), ("scope", "Draft / saved", 90),
            ("count", "Items", 70),
        ):
            self.tree.heading(name, text=title)
            self.tree.column(name, width=width, minwidth=70, stretch=name == "target")
        y_scroll = ttk.Scrollbar(self.frame, orient="vertical", command=self.tree.yview)
        x_scroll = ttk.Scrollbar(self.frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        x_scroll.grid(row=2, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)
        self.details = self.owner.tk.Text(self.frame, wrap="word", state="disabled", height=8)
        detail_scroll = ttk.Scrollbar(self.frame, orient="vertical", command=self.details.yview)
        self.details.configure(yscrollcommand=detail_scroll.set)
        self.details.grid(row=3, column=0, sticky="nsew", pady=(5, 0))
        detail_scroll.grid(row=3, column=1, sticky="ns", pady=(5, 0))
        self.status_var = self.owner.tk.StringVar(value="Steps are held in memory for this open game only.")
        ttk.Label(self.frame, textvariable=self.status_var, wraplength=900, justify="left").grid(
            row=4, column=0, sticky="ew", pady=(4, 0),
        )

    @staticmethod
    def _snapshot_lines(snapshot):
        kind_labels = {
            "json_text": "JSON document",
            "jsonl_text": "JSONL document",
            "sqlite_row": "SQLite row or rows",
            "database": "Database rows",
            "file": "File",
            "paths": "Workspace paths",
        }
        lines = [
            f"Content: {kind_labels.get(snapshot.kind, 'Learning data')} · "
            f"{'present' if snapshot.present else 'absent'} · {snapshot.count:,} item(s)"
        ]
        metric_labels = {
            "size_bytes": "Size",
            "line_count": "Line count",
            "valid_count": "Valid rows",
            "invalid_count": "Invalid rows",
        }
        for name, label in metric_labels.items():
            value = getattr(snapshot, name)
            if value is not None:
                lines.append(f"{label}: {value:,}" + (" bytes" if name == "size_bytes" else ""))
        for value in snapshot.values:
            lines.append(f"{value.path}: {value.value!r} ({value.kind})")
        for path in snapshot.hidden_paths:
            lines.append(f"{path}: changed; value hidden")
        if snapshot.paths:
            lines.append("Paths: " + ", ".join(path if path is not None else "[absent]" for path in snapshot.paths))
        if snapshot.omitted_count:
            lines.append(f"{snapshot.omitted_count} additional detail(s) omitted")
        return lines

    def _format_step(self, step):
        action = self.ACTION_LABELS.get(
            step.action,
            step.action.replace("_", " ").capitalize(),
        )
        scope_label = (
            "Unsaved draft at that time" if step.scope == "draft"
            else "Saved to game data at that time"
        )
        lines = [
            f"Step {step.number} · {action}",
            f"Time: {step.time} (UTC)",
            f"Game: {self.owner._root_display_label(self.root)}",
            f"Change type: {scope_label} · affected items {step.count:,}",
            f"Target: {step.target}",
            "",
            "Before",
            *self._snapshot_lines(step.before),
            "",
            "After",
            *self._snapshot_lines(step.after),
        ]
        return "\n".join(lines)

    def refresh(self):
        if self._closed:
            return
        scope = {"Draft": "draft", "Saved": "saved"}.get(self.scope_var.get())
        history = self.history.for_game(self.game_id, scope=scope)
        self.tree.delete(*self.tree.get_children(""))
        for step in history:
            self.tree.insert(
                "", "end", iid=str(step.number),
                values=(step.time, step.action, step.target, step.scope, step.count),
            )
        if history:
            self.tree.selection_set(str(history[-1].number))
            self.tree.see(str(history[-1].number))
            self._show_step(history[-1])
        else:
            self._show_details("No successful changes are recorded for this game in the current session.")
        self.status_var.set(language.text(
            "{0} Step(s) shown · maximum {1} across open games. JSONL detail scans stop at 4,096 lines and path detail is capped at 64 entries. Session history clears when this game closes."
        ).format(f"{len(history):,}", f"{self.history.max_steps:,}"))

    def _show_details(self, text):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def refresh_game_label(self):
        game_label = self.owner._root_display_label(self.root)
        if self.tab in self.owner.editor_tabs.tabs():
            self.owner.editor_tabs.tab(self.tab, text=f"Steps · {game_label}")

    def _show_step(self, step):
        self._show_details(self._format_step(step))

    def _selection_changed(self, _event=None):
        if self._closed:
            return
        selected = self.tree.selection()
        if not selected:
            return
        number = int(selected[0])
        scope = {"Draft": "draft", "Saved": "saved"}.get(self.scope_var.get())
        step = next((item for item in self.history.for_game(self.game_id, scope=scope)
                     if item.number == number), None)
        if step is not None:
            self._show_step(step)

    # OpenAI-Codex_SourceCode04: Close only this view, retaining the session history.
    def close(self):
        if self._closed:
            return
        self._closed = True
        if self.tab in self.owner.editor_tabs.tabs():
            self.owner.editor_tabs.forget(self.tab)
        if self.owner.step_views.get(self.game_id) is self:
            self.owner.step_views.pop(self.game_id)
        if self.frame.winfo_exists():
            self.frame.destroy()
        self.owner._last_editor_tab = self.owner.editor_tabs.select()
        self.owner._editor_tab_changed()
