"""Bounded, form-based editor for app-owned SQLite learning data. OpenAI-Codex."""

from __future__ import annotations

from pathlib import Path

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app.learning_workspace_ui import (
    _bind_workspace_focus, _confirm_final_removal, _fit_label, _workspace_dialog_text,
    _workspace_error_text, _workspace_label, _wrap_controls,
)

# OpenAI-Codex_SourceCode04
from shadowplayer_worker.workspace import learning_workspace as workspace
from shadowplayer_worker.workspace import learning_workspace_store as store
from shadowplayer_worker.workspace import learning_workspace_steps as steps


class _ConfirmationFailed(RuntimeError):
    """A confirmation dialog failed before any database operation began."""


class LearningDatabaseEditor:
    """Display validated rows and edit them only through bounded field forms."""

    PAGE_SIZE = 100
    PAYLOAD_PREVIEW_CHARS = 180

    def __init__(self, owner, root, path, document, on_step):
        self.owner = owner
        self._closed = False
        self.root = root
        self.path = Path(path)
        self.document = document
        self.on_step = on_step
        self.page = 0
        self._row_dialog = None
        self._row_close_guard = None
        self._row_draft_fields = None
        self._row_draft_baseline = None
        self.frame = owner.ttk.Frame(owner.editor_tabs, style="Panel.TFrame", padding=6)
        self.frame.rowconfigure(6, weight=3)
        self.frame.rowconfigure(8, weight=2)
        self.frame.columnconfigure(0, weight=1)
        self.status_var = owner.tk.StringVar(value="Database opened after version, size, path, and sidecar validation.")
        self.context_var = owner.tk.StringVar(
            value=f"Game: {owner._root_display_label(root)} · Database: {self.path.relative_to(self.root).as_posix()}"
        )
        self._build()
        relative = self.path.relative_to(self.root).as_posix()
        owner.editor_tabs.add(self.frame, text="Database")
        self.tab = str(self.frame)
        self.refresh_game_label()
        self.refresh_rows()

    def _build(self):
        ttk = self.owner.ttk
        actions = ttk.Frame(self.frame, style="Panel.TFrame")
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 3))
        _wrap_controls(actions, (
            ttk.Button(actions, text="Add row…", command=self.add_row),
            ttk.Button(actions, text="Edit row…", command=self.edit_row),
            ttk.Button(actions, text="Delete row…", command=self.delete_row),
            ttk.Button(actions, text="Reload", command=self.reload),
            ttk.Button(actions, text="Import JSON/JSONL…", command=self.import_json),
            ttk.Button(actions, text="Export JSONL…", command=self.export_jsonl),
            ttk.Button(actions, text="Close tab", command=self.close),
        ))
        context = ttk.Label(
            self.frame, textvariable=self.context_var, wraplength=400, justify="left",
        )
        context.grid(row=4, column=0, sticky="ew", pady=(1, 3))
        _fit_label(context)
        pager = ttk.Frame(self.frame, style="Panel.TFrame")
        pager.grid(row=5, column=0, sticky="ew", pady=(0, 4))
        self.previous_button = ttk.Button(pager, text="Previous", command=self.previous_page)
        self.page_var = self.owner.tk.StringVar(value="Page 1")
        page_label = ttk.Label(pager, textvariable=self.page_var, style="Muted.TLabel")
        self.next_button = ttk.Button(pager, text="Next", command=self.next_page)
        _wrap_controls(pager, (self.previous_button, page_label, self.next_button))
        self.tree = ttk.Treeview(
            self.frame,
            columns=("row_id", "label", "kind", "payload"),
            show="headings",
            style="Workspace.Treeview",
            selectmode="browse",
            height=12,
        )
        self.tree.heading("row_id", text="ID")
        self.tree.heading("label", text="Label")
        self.tree.heading("kind", text="Kind")
        self.tree.heading("payload", text="Payload preview")
        self.tree.column("row_id", width=70, minwidth=55, stretch=False, anchor="e")
        self.tree.column("label", width=180, minwidth=100, stretch=True)
        self.tree.column("kind", width=110, minwidth=70, stretch=False)
        self.tree.column("payload", width=420, minwidth=120, stretch=True)
        scroll = self.owner.ttk.Scrollbar(self.frame, orient="vertical", command=self.tree.yview)
        h_scroll = self.owner.ttk.Scrollbar(self.frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=h_scroll.set)
        self.tree.grid(row=6, column=0, sticky="nsew")
        scroll.grid(row=6, column=1, sticky="ns")
        h_scroll.grid(row=7, column=0, sticky="ew")
        _bind_workspace_focus(self.tree)
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)
        details = ttk.Frame(self.frame, style="Panel.TFrame")
        details.grid(row=8, column=0, sticky="nsew", pady=(5, 0))
        details.columnconfigure(0, weight=1)
        details.rowconfigure(0, weight=1)
        self.details = self.owner.tk.Text(details, height=6, wrap="word", state="disabled")
        details_scroll = ttk.Scrollbar(details, orient="vertical", command=self.details.yview)
        self.details.configure(yscrollcommand=details_scroll.set)
        self.details.grid(row=0, column=0, sticky="nsew")
        details_scroll.grid(row=0, column=1, sticky="ns")
        _fit_label(ttk.Label(
            self.frame, textvariable=self.status_var, justify="left",
        )).grid(row=9, column=0, sticky="ew", pady=(4, 0))
        _bind_workspace_focus(self.frame)

    def refresh_game_label(self):
        relative = self.path.relative_to(self.root).as_posix()
        game_label = self.owner._root_display_label(self.root)
        self.context_var.set(f"Game: {game_label} · Database: {relative}")
        if self.tab in self.owner.editor_tabs.tabs():
            self.owner.editor_tabs.tab(
                self.tab, text=f"Database · {game_label} · {relative}",
            )

    def _current_document(self):
        self.owner._register_current_root(self.root)
        current = store.open_database(self.root, self.path)
        if current.snapshot != self.document.snapshot or current.rows != self.document.rows:
            raise workspace.WorkspaceConflict(
                "The database changed outside ShadowPlayer. Reload it before editing."
            )
        return self.document

    def _assert_view_current(self, document_token, tab_token, page_token, row_token=None):
        if (self.document is not document_token
                or self.tab != tab_token
                or tab_token not in self.owner.editor_tabs.tabs()
                or self.owner.editor_tabs.select() != tab_token
                or self.page != page_token):
            raise workspace.WorkspaceConflict(
                "This database view changed during confirmation. Review the current page and try again."
            )
        if row_token is not None:
            current_row = next(
                (row for row in document_token.rows if row.id == row_token.id), None,
            )
            if current_row != row_token:
                raise workspace.WorkspaceConflict(
                    "This database row changed while the form was open. Reload before editing."
                )
        self._current_document()
        return document_token

    def _ask_confirmation(self, title, message, *, parent=None, default=None):
        try:
            return self.owner.messagebox.askyesno(
                title, message, parent=parent or self.owner._parent(),
                **({"default": default} if default is not None else {}),
            ) is True
        except Exception as error:
            raise _ConfirmationFailed from error

    def _selection(self):
        selection = self.tree.selection()
        if not selection:
            raise workspace.WorkspaceError("Select one database row first")
        row_id = int(selection[0])
        row = next((item for item in self.document.rows if item.id == row_id), None)
        if row is None:
            raise workspace.WorkspaceConflict("The selected database row is no longer available")
        return row

    def _show_details(self, text):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def _selection_changed(self, _event=None):
        if self._closed:
            return
        try:
            row = self._selection()
        except (ValueError, TypeError):
            self._show_details(
                f"{self.context_var.get()}\nNo row selected. Select a row to review its current values."
            )
            return
        self._show_details(
            f"Row {row.id}\nLabel: {row.label}\nKind: {row.kind}\nPayload:\n{row.payload}"
        )

    def refresh_rows(self):
        if self._closed:
            return
        rows = self.document.rows
        page_count = max(1, (len(rows) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page = min(max(0, self.page), page_count - 1)
        start = self.page * self.PAGE_SIZE
        visible = rows[start:start + self.PAGE_SIZE]
        self.tree.delete(*self.tree.get_children(""))
        for row in visible:
            preview = row.payload.replace("\r", " ").replace("\n", " ")
            if len(preview) > self.PAYLOAD_PREVIEW_CHARS:
                preview = preview[:self.PAYLOAD_PREVIEW_CHARS] + "…"
            self.tree.insert("", "end", iid=str(row.id), values=(row.id, row.label, row.kind, preview))
        self.page_var.set(language.text("Page {0} · {1} row(s)").format(
            f"{self.page + 1}/{page_count}", f"{len(rows):,}",
        ))
        self.previous_button.configure(state="normal" if self.page > 0 else "disabled")
        self.next_button.configure(state="normal" if self.page + 1 < page_count else "disabled")
        self._show_details(
            f"{self.context_var.get()}\n"
            + ("No rows yet. Add a row or import JSON/JSONL from this game folder."
               if not visible else "No row selected. Select a row to review its current values.")
        )

    def previous_page(self):
        if self.page > 0:
            self.page -= 1
            self.refresh_rows()

    def next_page(self):
        if (self.page + 1) * self.PAGE_SIZE < len(self.document.rows):
            self.page += 1
            self.refresh_rows()

    def reload(self):
        try:
            self.owner._register_current_root(self.root)
            fresh = store.open_database(self.root, self.path)
        except (OSError, ValueError) as error:
            self.status_var.set(language.text("Reload failed; the current view remains open. {0}").format(
                _workspace_error_text(str(error)),
            ))
            return False
        changed = fresh.snapshot != self.document.snapshot
        self.document = fresh
        self.page = 0
        self.refresh_rows()
        self.status_var.set(
            "Database reloaded after validation." if changed
            else language.text("No external database change was found; the current rows remain unchanged.")
        )
        return True

    def _record_database_step(self, action, previous, current, *, count=1):
        if current.rows == previous.rows:
            self.status_var.set(language.text("No database values changed; no backup or Step was created."))
            return False
        relative = self.path.relative_to(self.root).as_posix()
        before = steps.StepSnapshot(
            "sqlite_row", True, len(previous.rows), size_bytes=previous.snapshot.size,
            paths=(relative,), changed=False,
        )
        after = steps.StepSnapshot(
            "sqlite_row", True, len(current.rows), size_bytes=current.snapshot.size,
            paths=(relative,), changed=True,
        )
        changed_count = abs(len(current.rows) - len(previous.rows))
        self.on_step(action, relative, before, after, "saved", changed_count or count)
        self.document = current
        self.refresh_rows()
        self.tree.selection_remove(*self.tree.selection())
        self._show_details(
            f"{self.context_var.get()}\n{action.replace('_', ' ').capitalize()} saved. "
            "Select a row to review its current values."
        )
        self.status_var.set(
            f"{action.replace('_', ' ').capitalize()} completed. The previous database bytes are in its recovery copy."
        )
        return True

    def _record_row_step(self, action, previous, current, old_row, new_row):
        if current.rows == previous.rows:
            self.status_var.set(language.text("No database values changed; no backup or Step was created."))
            return False
        before, after = steps.row_snapshots(old_row, new_row)
        self.on_step(
            action, self.path.relative_to(self.root).as_posix(),
            before, after, "saved", 1,
        )
        self.document = current
        self.refresh_rows()
        self.tree.selection_remove(*self.tree.selection())
        self._show_details(
            f"{self.context_var.get()}\n{action.replace('_', ' ').capitalize()} saved. "
            "Select a row to review its current values."
        )
        self.status_var.set(
            f"{action.replace('_', ' ').capitalize()} completed. The previous database bytes are in its recovery copy."
        )
        return True

    # OpenAI-Codex_SourceCode04: Ask before dropping an edited SQLite form.
    def confirm_row_form_close(self):
        return self._row_close_guard is None or self._row_close_guard()

    # OpenAI-Codex_SourceCode02: Read the exact active draft without retaining its fields.
    def _row_form_snapshot(self):
        dialog = self._row_dialog
        return dialog, self._row_draft_fields() if dialog is not None else None

    # OpenAI-Codex_SourceCode03
    def has_unsaved_row_draft(self) -> bool:
        """Check this editor's active row form on the Tk thread."""
        dialog = self._row_dialog
        if dialog is None:
            return False
        baseline = self._row_draft_baseline
        reader = self._row_draft_fields
        if baseline is None or baseline[0] is not dialog or baseline[1] is not reader:
            return True
        try:
            if not dialog.winfo_exists():
                return True
            current = reader()
            return (
                self._row_dialog is not dialog or self._row_draft_fields is not reader
                or self._row_draft_baseline is not baseline or current != baseline[2]
            )
        except Exception:
            # Unreadable values cannot establish that it is safe to discard the form.
            return True

    def _dismiss_row_form(self):
        dialog = self._row_dialog
        self._row_dialog = None
        self._row_close_guard = None
        self._row_draft_fields = None
        self._row_draft_baseline = None
        if dialog is not None:
            dialog.destroy()

    def request_close_row_form(self):
        if not self.confirm_row_form_close():
            return False
        self._dismiss_row_form()
        return True

    def _row_form(self, row=None):
        if self._row_dialog is not None:
            self._row_dialog.lift()
            return
        document_token = self.document
        tab_token = self.tab
        page_token = self.page
        row_token = row
        try:
            self._assert_view_current(document_token, tab_token, page_token, row_token)
        except (OSError, ValueError):
            self.status_var.set(_workspace_label("The database could not be checked. Review the current page and try again."))
            return
        dialog = self.owner.tk.Toplevel(self.owner._parent())
        dialog.title("Edit learning-data row" if row else "Add learning-data row")
        dialog.transient(self.owner._parent())
        dialog.columnconfigure(1, weight=1)
        self.owner.ttk.Label(dialog, text="Label").grid(row=0, column=0, sticky="w", padx=8, pady=5)
        label_text = self.owner.tk.StringVar(value=row.label if row else "")
        label = self.owner.ttk.Entry(dialog, name="row_label", width=32, textvariable=label_text)
        label.grid(row=0, column=1, sticky="ew", padx=8, pady=5)
        self.owner.ttk.Label(dialog, text="Type / category").grid(row=1, column=0, sticky="w", padx=8, pady=5)
        kind_text = self.owner.tk.StringVar(value=row.kind if row else "")
        kind = self.owner.ttk.Entry(dialog, name="row_kind", width=32, textvariable=kind_text)
        kind.grid(row=1, column=1, sticky="ew", padx=8, pady=5)
        self.owner.ttk.Label(
            dialog, text="Data (JSON) · structured learning values",
        ).grid(row=2, column=0, sticky="nw", padx=8, pady=5)
        payload = self.owner.tk.Text(dialog, name="row_payload", width=42, height=10, wrap="none")
        payload.grid(row=2, column=1, sticky="nsew", padx=8, pady=5)
        y_scroll = self.owner.ttk.Scrollbar(dialog, orient="vertical", command=payload.yview)
        x_scroll = self.owner.ttk.Scrollbar(dialog, orient="horizontal", command=payload.xview)
        payload.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        y_scroll.grid(row=2, column=2, sticky="ns")
        x_scroll.grid(row=3, column=1, sticky="ew")
        dialog.rowconfigure(2, weight=1)
        if row:
            payload.insert("1.0", row.payload)
        else:
            payload.insert("1.0", "{}")

        status = self.owner.ttk.Label(dialog, name="row_form_status", wraplength=480, justify="left")
        status.grid(row=4, column=0, columnspan=3, sticky="ew", padx=8, pady=(4, 0))
        message = None
        message_args = ()
        saving_or_confirming = False

        def render_status(code):
            text = "" if message is None else _workspace_label(message, code).format(*message_args)
            status.configure(text=text)

        status._shadowplayer_refresh_choice_labels = render_status

        def show_status(key, *args):
            nonlocal message, message_args
            message, message_args = key, args
            render_status(language.current())
            self.status_var.set(_workspace_label(key).format(*args))

        def fields():
            return label.get(), kind.get(), payload.get("1.0", "end-1c")

        initial = fields()
        initial_payload_end = payload.index("end-1c")
        payload.edit_modified(False)
        dirty_status = self.owner.ttk.Label(dialog, name="row_dirty_status", text="")
        dirty_status.grid(row=6, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 4))
        dirty_check = None
        dirty = False

        # OpenAI-Codex_SourceCode04: coalesce edits before reading a potentially large payload.
        def render_dirty(code):
            dirty_status.configure(text=_workspace_label("Unsaved row changes", code) if dirty else "")

        dirty_status._shadowplayer_refresh_choice_labels = render_dirty

        def refresh_dirty():
            nonlocal dirty_check, dirty
            dirty_check = None
            if self._row_dialog is not dialog:
                return
            changed = ((label.get(), kind.get()) != initial[:2]
                       or payload.index("end-1c") != initial_payload_end
                       or payload.get("1.0", "end-1c") != initial[2])
            if changed != dirty:
                dirty = changed
                render_dirty(language.current())

        def schedule_dirty_check(*_args):
            nonlocal dirty_check
            if self._row_dialog is not dialog:
                return
            if dirty_check is not None:
                dialog.after_cancel(dirty_check)
            dirty_check = dialog.after(150, refresh_dirty)

        def on_payload_modified(_event):
            if payload.edit_modified():
                payload.edit_modified(False)
                schedule_dirty_check()

        def confirm_close():
            nonlocal saving_or_confirming
            if saving_or_confirming:
                return False
            draft = fields()
            if draft == initial:
                return True
            saving_or_confirming = True
            try:
                approved = self._ask_confirmation(
                    _workspace_label("Discard unsaved row changes?"),
                    _workspace_label("Choose No to keep editing this SQLite row."),
                    parent=dialog, default="no",
                )
            except _ConfirmationFailed:
                show_status("Discard confirmation failed. Your draft is still open.")
                return False
            finally:
                saving_or_confirming = False
            return approved and self._row_dialog is dialog and fields() == draft

        def check_current():
            try:
                self._assert_view_current(document_token, tab_token, page_token, row_token)
            except (OSError, ValueError):
                show_status("This database view changed during confirmation. Review the current page and try again.")
                return False
            return True

        def save():
            nonlocal saving_or_confirming
            if saving_or_confirming or self._row_dialog is not dialog:
                return
            saving_or_confirming = True
            try:
                save_draft()
            finally:
                saving_or_confirming = False

        def save_draft():
            draft = fields()
            raw_label, raw_kind, raw_payload = draft
            try:
                store._text_field(raw_label, name="Label", maximum=store.MAX_LABEL_CHARS)
            except ValueError:
                show_status("Enter a label with 1 to {0} printable characters.", store.MAX_LABEL_CHARS)
                return
            try:
                store._text_field(raw_kind, name="Kind", maximum=store.MAX_KIND_CHARS)
            except ValueError:
                show_status("Enter a type or category with 1 to {0} printable characters.", store.MAX_KIND_CHARS)
                return
            try:
                value = store._parse_json(raw_payload)
                store._canonical_json(value)
            except (TypeError, ValueError) as error:
                if str(error) == "JSON nesting is too deep":
                    show_status("JSON data exceeds the 64-level nesting limit. Your draft is still open.")
                elif str(error) == "A record payload exceeds the database size limit":
                    show_status("JSON data exceeds the 4 MiB database limit. Your draft is still open.")
                else:
                    show_status("Enter valid JSON data within the database size limit. Your draft is still open.")
                return
            if not check_current():
                return
            try:
                game = self.owner._root_display_label(self.root)
                database = self.path.relative_to(self.root).as_posix()
                if row is None:
                    preview = _workspace_dialog_text(
                        "Game: {0}\nDatabase: {1}\nFields changed: Label, Type / category, Data (JSON).\n\nOnly this selected game database will change.",
                        game, database,
                    )
                else:
                    changed_fields = []
                    if raw_label.strip() != row.label:
                        changed_fields.append(language.text("Label"))
                    if raw_kind.strip() != row.kind:
                        changed_fields.append(language.text("Type / category"))
                    if value != store._parse_json(row.payload):
                        changed_fields.append(language.text("Data (JSON)"))
                    separator = "、" if language.current().startswith("zh-") else ", "
                    fields_summary = (
                        language.text("Fields changed: {0}").format(separator.join(changed_fields))
                        if changed_fields else language.text("Fields changed: none")
                    )
                    preview = _workspace_dialog_text(
                        "Game: {0}\nDatabase: {1}\nRow ID: {2}\n{3}\n\nOnly this selected game database will change.",
                        game, database, row.id, fields_summary,
                    )
                try:
                    confirmed = self._ask_confirmation(
                        "Confirm database change", preview, parent=dialog,
                    )
                except _ConfirmationFailed:
                    show_status("Row change confirmation failed. Your draft is still open.")
                    return
                if not confirmed:
                    show_status("Row change cancelled. Your draft is still open.")
                    return
                if self._row_dialog is not dialog or fields() != draft:
                    show_status("The draft changed during confirmation. Review it and try again.")
                    return
                if not check_current():
                    return
                previous = document_token
                if row_token is None:
                    updated = store.insert_record(
                        previous, label=raw_label, kind=raw_kind, payload=value,
                    )
                    new_row = updated.rows[-1] if len(updated.rows) > len(previous.rows) else None
                    action = "database_row_insert"
                else:
                    updated = store.update_record(
                        previous, row_token.id, label=raw_label, kind=raw_kind, payload=value,
                    )
                    new_row = next((item for item in updated.rows if item.id == row_token.id), None)
                    action = "database_row_update"
            except (OSError, ValueError, TypeError):
                show_status("The database row could not be saved. Your draft is still open.")
                return

            if updated.rows == previous.rows:
                show_status("No database values changed; no backup or Step was created.")
                return
            self._dismiss_row_form()
            self._record_row_step(action, previous, updated, row_token, new_row)

        def on_escape(_event):
            self.request_close_row_form()
            return "break"

        def on_destroy(event):
            nonlocal dirty_check
            if event.widget is not dialog:
                return
            if dirty_check is not None:
                dialog.after_cancel(dirty_check)
                dirty_check = None
            label_text.trace_remove("write", label_trace)
            kind_text.trace_remove("write", kind_trace)
            if self._row_dialog is dialog:
                self._row_dialog = None
                self._row_close_guard = None
                self._row_draft_fields = None
                self._row_draft_baseline = None

        def on_map(event):
            if event.widget is dialog:
                dialog.grab_set()
                label.focus_set()

        self._row_dialog = dialog
        self._row_close_guard = confirm_close
        self._row_draft_fields = fields
        self._row_draft_baseline = (dialog, fields, initial)
        label_trace = label_text.trace_add("write", schedule_dirty_check)
        kind_trace = kind_text.trace_add("write", schedule_dirty_check)
        payload.bind("<<Modified>>", on_payload_modified, add="+")
        dialog.protocol("WM_DELETE_WINDOW", self.request_close_row_form)
        dialog.bind("<Escape>", on_escape)
        dialog.bind("<Destroy>", on_destroy, add="+")
        dialog.bind("<Map>", on_map, add="+")
        actions = self.owner.ttk.Frame(dialog, style="Panel.TFrame")
        actions.grid(row=5, column=0, columnspan=3, sticky="ew", padx=8, pady=8)
        self.owner.ttk.Button(actions, text="Confirm and save", command=save).pack(side="left")
        self.owner.ttk.Button(actions, text="Cancel", command=self.request_close_row_form).pack(side="right")

    def add_row(self):
        self._row_form()

    def edit_row(self):
        try:
            row = self._selection()
            self._row_form(row)
        except (OSError, ValueError, TypeError) as error:
            self.status_var.set(_workspace_error_text(str(error)))

    def delete_row(self):
        try:
            row = self._selection()
            document_token = self.document
            tab_token = self.tab
            page_token = self.page
            self._assert_view_current(document_token, tab_token, page_token, row)
            try:
                confirmed = self._ask_confirmation(
                    "Confirm row removal",
                    _workspace_dialog_text(
                        "Game: {0}\nDatabase: {1}\n{2}",
                        self.owner._root_display_label(self.root),
                        self.path.relative_to(self.root).as_posix(),
                        language.text("Remove row ID {0} ({1})? The previous database bytes remain recoverable.").format(
                            row.id, row.label,
                        ),
                    ),
                    default="no",
                )
            except _ConfirmationFailed:
                self.status_var.set(
                    "Row removal confirmation failed; the database and Steps were unchanged."
                )
                return
            if not confirmed or not _confirm_final_removal(self.owner.messagebox, self.owner._parent()):
                self.status_var.set("Row removal cancelled; the database and Steps were unchanged.")
                return
            self._assert_view_current(document_token, tab_token, page_token, row)
            if self._selection() != row:
                raise workspace.WorkspaceConflict("The selected database row changed during confirmation")
            previous = document_token
            updated = store.delete_record(previous, row.id)
            self._record_row_step("database_row_delete", previous, updated, row, None)
        except (OSError, ValueError, TypeError) as error:
            self.status_var.set(language.text("Row removal failed; no Step was added. {0}").format(
                _workspace_error_text(str(error)),
            ))

    def _preview_import_count(self, path):
        source = workspace.open_document(self.root, path)
        data, snapshot = workspace._read_stable(source.path)
        if snapshot != source.snapshot:
            raise workspace.WorkspaceConflict("The source changed during import preview")
        suffix = source.path.suffix.casefold()
        if suffix not in (".json", ".jsonl"):
            raise workspace.WorkspaceError("Choose a JSON or JSONL file from this game folder")
        values = store._import_values(data, suffix)
        for index, value in enumerate(values, start=1):
            store._record_from_import(value, index, suffix)
        return source, len(values), data

    def import_json(self):
        if not self.owner._before_file_dialog():
            return
        source_path = self.owner.filedialog.askopenfilename(
            parent=self.owner._parent(), title="Choose JSON/JSONL from this game folder",
            initialdir=str(self.root), filetypes=(("JSON and JSONL", "*.json *.jsonl"),),
        )
        if not source_path:
            return
        try:
            self.owner._assert_import_sources_are_not_other_games(self.root, (source_path,))
            source, count, preview_bytes = self._preview_import_count(source_path)
            document_token = self.document
            snapshot_token = self.document.snapshot
            page_token = self.page
            self._current_document()
            try:
                confirmed = self._ask_confirmation(
                    "Confirm database import",
                    _workspace_dialog_text(
                        "Preview: add {0} row(s) from {1}\ninto {2}. The source stays unchanged; this is one operation and one Step.",
                        f"{count:,}", source.path.relative_to(self.root).as_posix(),
                        self.path.relative_to(self.root).as_posix(),
                    ),
                )
            except _ConfirmationFailed:
                self.status_var.set("Import confirmation failed; the source, database, and Steps were unchanged.")
                return
            if not confirmed:
                self.status_var.set("Import cancelled; the source, database, and Steps were unchanged.")
                return
            if (self.document is not document_token or self.document.snapshot != snapshot_token
                    or self.page != page_token or self.owner.editor_tabs.select() != self.tab
                    or self.tab not in self.owner.editor_tabs.tabs()):
                raise workspace.WorkspaceConflict(
                    "The database view changed during confirmation; reload and review the import preview."
                )
            current_source = workspace.open_document(self.root, source.path)
            current_bytes, current_snapshot = workspace._read_stable(source.path)
            if (current_source.snapshot != source.snapshot or current_snapshot != source.snapshot
                    or current_bytes != preview_bytes):
                raise workspace.WorkspaceConflict(
                    "The JSON/JSONL source changed during confirmation; preview it again before importing."
                )
            self._current_document()
            self.owner._assert_import_sources_are_not_other_games(
                self.root, (source.path,),
            )
            self.owner._register_current_root(self.root)
            previous = self.document
            updated = store.import_json_records(
                previous, source.path, expected_source_snapshot=source.snapshot,
            )
            self._record_database_step("database_import_json", previous, updated, count=count)
        except (OSError, ValueError, TypeError, UnicodeError) as error:
            self.status_var.set(language.text("Import failed; the source and database were preserved. {0}").format(
                _workspace_error_text(str(error)),
            ))

    def export_jsonl(self):
        if not self.document.rows:
            self.status_var.set("This database has no rows to export; no file or Step was created.")
            return
        if not self.owner._before_file_dialog():
            return
        destination = self.owner.filedialog.asksaveasfilename(
            parent=self.owner._parent(), title="Export a database copy as JSONL",
            initialfile=self.path.stem + ".jsonl", defaultextension=".jsonl",
            filetypes=(("JSON Lines", "*.jsonl"),), confirmoverwrite=False,
        )
        if not destination:
            return
        try:
            document_token = self.document
            tab_token = self.tab
            page_token = self.page
            self._assert_view_current(document_token, tab_token, page_token)
            self.owner._assert_export_destination_is_not_other_game(
                self.root, destination, directory=False,
            )
            try:
                confirmed = self._ask_confirmation(
                    "Confirm database export",
                    _workspace_dialog_text(
                        "Export {0} row(s) from {1}\nGame: {2}\nto this exact external destination?\n{3}\n\nExisting files are never overwritten.",
                        f"{len(self.document.rows):,}", self.path.relative_to(self.root).as_posix(),
                        self.owner._root_display_label(self.root), destination,
                    ),
                )
            except _ConfirmationFailed:
                self.status_var.set("Export confirmation failed; no file or Step was created.")
                return
            if not confirmed:
                self.status_var.set("Export cancelled; no file or Step was created.")
                return
            self._assert_view_current(document_token, tab_token, page_token)
            self.owner._assert_export_destination_is_not_other_game(
                self.root, destination, directory=False,
            )
            previous = document_token
            result = store.export_database_jsonl(
                previous, destination, registered=tuple(self.owner.roots),
            )
            before, after = steps.path_snapshots(((None, str(result)),))
            self.on_step(
                "database_export_jsonl", self.path.relative_to(self.root).as_posix(),
                before, after, "saved", len(previous.rows),
            )
            self.status_var.set(
                "Database exported as an external JSONL copy. The selected game data was unchanged."
            )
        except (OSError, ValueError, TypeError) as error:
            self.status_var.set(language.text("Export failed; the database and existing files were preserved. {0}").format(
                _workspace_error_text(str(error)),
            ))

    # OpenAI-Codex_SourceCode04: Release the owned frame only after draft approval.
    def close(self):
        if self._closed:
            return True
        if not self.request_close_row_form():
            return False
        self._closed = True
        if self.tab in self.owner.editor_tabs.tabs():
            self.owner.editor_tabs.forget(self.tab)
        key = self.owner._key(self.path)
        if self.owner.database_panels.get(key) is self:
            self.owner.database_panels.pop(key)
        if self.frame.winfo_exists():
            self.frame.destroy()
        self.owner._last_editor_tab = self.owner.editor_tabs.select()
        self.owner._editor_tab_changed()
        return True
# Signature: OpenAI-Codex_SourceCode04
