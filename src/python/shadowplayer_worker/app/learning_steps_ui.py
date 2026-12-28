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
        "create_game_folder": "Created game folder",
        "edit_draft": "Edited draft",
        "create_database": "Created SQLite database",
        "connect_game_folder": "Connected game folder",
    }

    def __init__(self, owner, root, game_id, history):
        self.owner = owner
        self._closed = False
        self._display_code = language.current()
        self._displayed_step_number = None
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
            self.frame, text=language.text("Steps · {0}", self._display_code).format(owner._root_display_label(root)),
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
        self.tree._shadowplayer_refresh_choice_labels = self._refresh_language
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
    def _snapshot_lines(snapshot, code=None):
        kind_labels = {
            "json_text": "JSON document",
            "jsonl_text": "JSONL document",
            "sqlite_row": "SQLite row or rows",
            "database": "Database rows",
            "file": "File",
            "paths": "Workspace paths",
        }
        def translate(key):
            return language.text(key, code)

        kind = translate(kind_labels.get(snapshot.kind, "Learning data"))
        presence = translate("present" if snapshot.present else "absent")
        lines = [translate("Content: {0} · {1} item(s)").format(kind, presence, f"{snapshot.count:,}")]
        metric_labels = {
            "size_bytes": "Size",
            "line_count": "Line count",
            "valid_count": "Valid rows",
            "invalid_count": "Invalid rows",
        }
        for name, label in metric_labels.items():
            value = getattr(snapshot, name)
            if value is not None:
                suffix = " " + translate("bytes") if name == "size_bytes" else ""
                lines.append(f"{translate(label)}: {value:,}{suffix}")
        # Paths, values, and their kinds are user data and never translation keys.
        for value in snapshot.values:
            lines.append(f"{value.path}: {value.value!r} ({value.kind})")
        for path in snapshot.hidden_paths:
            lines.append(translate("{0}: changed; value hidden").format(path))
        if snapshot.paths:
            paths = ", ".join(path if path is not None else f"[{translate('absent')}]" for path in snapshot.paths)
            lines.append(translate("Paths: {0}").format(paths))
        if snapshot.omitted_count:
            lines.append(translate("{0} additional detail(s) omitted").format(snapshot.omitted_count))
        return lines

    def _action_label(self, action, code=None):
        label = self.ACTION_LABELS.get(action)
        # Unknown identifiers must never be passed to the translation API.
        return language.text(label, code) if label is not None else action.replace("_", " ").capitalize()

    def _row_values(self, step, code=None):
        scope = {"draft": "Draft", "saved": "Saved"}.get(step.scope)
        return (step.time, self._action_label(step.action, code), step.target,
                language.text(scope, code) if scope is not None else step.scope, step.count)

    def _format_step(self, step, code=None):
        def translate(key):
            return language.text(key, code)

        scope = {"draft": "Unsaved draft at that time",
                 "saved": "Saved to game data at that time"}.get(step.scope)
        scope_label = translate(scope) if scope is not None else step.scope
        lines = [
            translate("Step {0} · {1}").format(step.number, self._action_label(step.action, code)),
            translate("Time: {0} (UTC)").format(step.time),
            translate("Game: {0}").format(self.owner._root_display_label(self.root)),
            translate("Change type: {0} · affected items {1}").format(scope_label, f"{step.count:,}"),
            translate("Target: {0}").format(step.target),
            "",
            translate("Before"),
            *self._snapshot_lines(step.before, code),
            "",
            translate("After"),
            *self._snapshot_lines(step.after, code),
        ]
        return "\n".join(lines)

    def _set_history_status(self, count, code=None):
        self.status_var.set(language.text(
            "{0} Step(s) shown · maximum {1} across open games. JSONL detail scans stop at 4,096 lines and path detail is capped at 64 entries. Session history clears when this game closes.",
            code,
        ).format(f"{count:,}", f"{self.history.max_steps:,}"))

    # OpenAI-Codex_SourceCode01: Remove only the evicted row and any detail it still displays.
    def _discard_step_row(self, number):
        item = str(number)
        present = self.tree.exists(item)
        displayed = self._displayed_step_number == number
        if not present and not displayed:
            return False
        selected = present and item in self.tree.selection()
        if present:
            self.tree.delete(item)
        if selected or displayed:
            self._show_details("")
        return True

    def discard_evicted(self, number):
        if self._closed or not self._discard_step_row(number):
            return
        scope = {"Draft": "draft", "Saved": "saved"}.get(self.scope_var.get())
        history = self.history.for_game(self.game_id, scope=scope)
        if not history:
            self._show_details(language.text(
                "No successful changes are recorded for this game in the current session.",
                self._display_code,
            ))
        self._set_history_status(len(history), self._display_code)

    # OpenAI-Codex_SourceCode01: Refresh only app-owned labels; retain selection and scroll.
    def _refresh_language(self, code):
        if self._closed or code == self._display_code:
            return
        self._display_code = code
        history = self.history.for_game(self.game_id, scope={"Draft": "draft", "Saved": "saved"}.get(self.scope_var.get()))
        by_id = {str(step.number): step for step in history}
        for item in self.tree.get_children(""):
            step = by_id.get(item)
            if step is None:
                self._discard_step_row(int(item))
                continue
            values = self._row_values(step, code)
            if tuple(map(str, self.tree.item(item, "values"))) != tuple(map(str, values)):
                self.tree.item(item, values=values)
        self._set_history_status(len(history), code)
        self.refresh_game_label(code)
        x_position, y_position = self.details.xview()[0], self.details.yview()[0]
        self._show_selection(by_id, code, force=True)
        self.details.xview_moveto(x_position)
        self.details.yview_moveto(y_position)

    def refresh(self):
        if self._closed:
            return
        code = language.current()
        self._display_code = code
        scope = {"Draft": "draft", "Saved": "saved"}.get(self.scope_var.get())
        history = self.history.for_game(self.game_id, scope=scope)
        self.tree.delete(*self.tree.get_children(""))
        for step in history:
            self.tree.insert(
                "", "end", iid=str(step.number), values=self._row_values(step, code),
            )
        if history:
            self.tree.selection_set(str(history[-1].number))
            self.tree.see(str(history[-1].number))
            self._show_step(history[-1], code)
        else:
            self._show_details(language.text(
                "No successful changes are recorded for this game in the current session.", code,
            ))
        self._set_history_status(len(history), code)

    def _show_details(self, text):
        self._displayed_step_number = None
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def refresh_game_label(self, code=None):
        if self._closed:
            return
        game_label = self.owner._root_display_label(self.root)
        if self.tab in self.owner.editor_tabs.tabs():
            self.owner.editor_tabs.tab(self.tab, text=language.text("Steps · {0}", code).format(game_label))

    def _show_step(self, step, code=None):
        self._show_details(self._format_step(step, code))
        self._displayed_step_number = step.number

    def _show_selection(self, by_id, code=None, *, force=False):
        selected = self.tree.selection()
        step = by_id.get(selected[0]) if selected else None
        if step is not None:
            if force or self._displayed_step_number != step.number:
                self._show_step(step, code)
        elif force or self._displayed_step_number is not None:
            self._show_details("" if by_id else language.text(
                "No successful changes are recorded for this game in the current session.", code,
            ))

    def _selection_changed(self, _event=None):
        if self._closed:
            return
        scope = {"Draft": "draft", "Saved": "saved"}.get(self.scope_var.get())
        by_id = {str(step.number): step for step in self.history.for_game(self.game_id, scope=scope)}
        self._show_selection(by_id, self._display_code)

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
