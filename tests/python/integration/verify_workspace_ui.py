"""Hosted Windows and Linux acceptance for the real learning workspace widgets.

OpenAI-Codex
OpenAI-Codex_SourceCode01
OpenAI-Codex_SourceCode02
OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

from collections import deque
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch


class VerificationFailure(AssertionError):
    """A fixed, non-sensitive acceptance marker failed."""

    def __init__(self, marker: str, line: int | None = None) -> None:
        super().__init__(marker)
        self.marker = marker
        self.line = line if line is not None else sys._getframe(1).f_lineno


def require(condition: bool, marker: str) -> None:
    if not condition:
        raise VerificationFailure(marker, sys._getframe(1).f_lineno)


def verify_hosted_gate() -> str:
    if sys.platform != "win32":
        raise VerificationFailure("hosted_windows_required")
    expected = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "SHADOWPLAYER_HOSTED_UI": "1",
    }
    for name, value in expected.items():
        if os.environ.get(name) != value:
            raise VerificationFailure("hosted_environment_not_authorized")
    runner_temp = os.environ.get("RUNNER_TEMP")
    if not runner_temp or not Path(runner_temp).is_dir():
        raise VerificationFailure("runner_temp_unavailable")
    return runner_temp


class _LinuxWorkspaceTimeout(BaseException):
    """End a stalled Linux acceptance run even during a Tk callback."""


def run_hosted_linux_workspace() -> None:
    import signal

    require(sys.platform == "linux" and sys.implementation.name == "cpython",
            "hosted_linux_cpython_required")
    require(len(sys.argv) == 1 and sys.flags.isolated == 1
            and sys.flags.dont_write_bytecode == 1,
            "hosted_linux_isolated_no_bytecode_required")
    expected = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Linux",
        "SHADOWPLAYER_HOSTED_UI": "1",
    }
    require(all(os.environ.get(name) == value for name, value in expected.items()),
            "hosted_environment_not_authorized")

    checkout = os.environ.get("GITHUB_WORKSPACE")
    require(bool(checkout) and Path(checkout).is_absolute(), "hosted_linux_checkout_required")
    source = Path(checkout).resolve(strict=True)
    helpers = source / "tests" / "python" / "integration"
    require(Path.cwd().resolve(strict=True) == source
            and Path(__file__).resolve(strict=True) == helpers / "verify_workspace_ui.py",
            "hosted_linux_checkout_mismatch")
    for filename in ("verify_linux_shell.py", "verify_teach_ui.py"):
        helper = helpers / filename
        require(helper.is_file() and helper.resolve(strict=True) == helper,
                "hosted_linux_helper_unavailable")
    sys.path.insert(0, str(helpers))

    import verify_linux_shell as hosted_linux
    import verify_teach_ui as hosted_teach

    def timeout(_signal, _frame):
        raise _LinuxWorkspaceTimeout()

    previous = signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, hosted_teach.TOTAL_TIMEOUT_SECONDS)
    try:
        source_root, runner_temp = hosted_linux._validate_host()
        require(source_root == source, "hosted_linux_checkout_mismatch")
        display = os.environ["DISPLAY"]
        hosted_teach._verify_local_xvfb(display, Path(os.environ["XAUTHORITY"]))
        hosted_linux._verify_openbox(display)

        with tempfile.TemporaryDirectory(
            prefix="shadowplayer-linux-workspace-", dir=runner_temp,
        ) as directory:
            sandbox = Path(directory)
            require(sandbox.parent == runner_temp and sandbox.resolve(strict=True) == sandbox,
                    "hosted_linux_sandbox_outside_runner_temp")
            hosted_teach._install_linux_sandbox(hosted_linux, sandbox, runner_temp)
            run_hosted_ui_acceptance(str(sandbox))
    except (hosted_linux._CheckFailure, hosted_teach._CheckFailure) as error:
        raise VerificationFailure(f"linux_{error.code.lower()}", error.line) from None
    except _LinuxWorkspaceTimeout:
        raise VerificationFailure("hosted_linux_workspace_timeout") from None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class ControlledDialogs:
    """Return only preloaded synthetic answers and record unexpected requests."""

    def __init__(self) -> None:
        self.directories: deque[tuple[str, str]] = deque()
        self.strings: deque[tuple[str, str | None]] = deque()
        self.open_files: deque[tuple[str, str]] = deque()
        self.confirmations: deque[tuple[str, tuple[bool, str | None]]] = deque()
        self.unsaved_answers: deque[tuple[str, bool | None]] = deque()
        self.unexpected: list[str] = []

    def _take(self, values: deque, title: str | None, marker: str):
        if not values:
            self.unexpected.append(marker)
            raise VerificationFailure(marker)
        expected_title, answer = values.popleft()
        if expected_title != title:
            self.unexpected.append(marker)
            raise VerificationFailure(marker)
        return answer

    def expect_directory(self, title: str, answer: str) -> None:
        self.directories.append((title, answer))

    def expect_string(self, title: str, answer: str | None) -> None:
        self.strings.append((title, answer))

    def expect_open_file(self, title: str, answer: str) -> None:
        self.open_files.append((title, answer))

    def expect_confirmation(self, title: str, answer: bool, *, default: str | None = None) -> None:
        self.confirmations.append((title, (answer, default)))

    def expect_unsaved_answer(self, title: str, answer: bool | None) -> None:
        self.unsaved_answers.append((title, answer))

    def askdirectory(self, **_kwargs):
        return self._take(
            self.directories, _kwargs.get("title"), "unexpected_folder_dialog",
        )

    def askstring(self, title, *_args, **_kwargs):
        return self._take(self.strings, title, "unexpected_text_dialog")

    def askopenfilename(self, **_kwargs):
        return self._take(
            self.open_files, _kwargs.get("title"), "unexpected_open_file_dialog",
        )

    def askyesno(self, title, *_args, **kwargs):
        answer, default = self._take(self.confirmations, title, "unexpected_confirmation_dialog")
        if default is not None and kwargs.get("default") != default:
            self.unexpected.append("unexpected_confirmation_default")
            raise VerificationFailure("unexpected_confirmation_default")
        return answer

    def askyesnocancel(self, title, *_args, **_kwargs):
        return self._take(self.unsaved_answers, title, "unexpected_unsaved_dialog")

    def check_consumed(self) -> None:
        require(
            not (
                self.directories or self.strings or self.open_files
                or self.confirmations or self.unsaved_answers or self.unexpected
            ),
            "dialog_expectations_not_consumed",
        )


class NoNativeDropTarget:
    """Keep the hosted test independent of native Explorer drag-and-drop input."""

    available = False

    def __init__(self, *_args, **_kwargs) -> None:
        pass

    def detach(self) -> None:
        pass


def pump(root, milliseconds: int = 25) -> None:
    deadline = time.monotonic() + milliseconds / 1000
    while True:
        root.update()
        if time.monotonic() >= deadline:
            break
        time.sleep(0.01)
    root.update()


def wait_until(root, predicate, marker: str, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return
        time.sleep(0.01)
    root.update()
    require(predicate(), marker)


def walk_widgets(parent):
    yield parent
    for child in parent.winfo_children():
        yield from walk_widgets(child)


def find_button(parent, text: str, *, stage: str):
    toplevel = parent.winfo_toplevel()
    matches = [
        widget for widget in walk_widgets(parent)
        if widget.winfo_class() == "TButton" and widget.cget("text") == text
        and widget.winfo_toplevel() is toplevel and widget.winfo_viewable()
    ]
    if len(matches) != 1:
        reason = "ambiguous" if matches else "absent"
        raise VerificationFailure(f"{stage}_button_{reason}", sys._getframe(1).f_lineno)
    return matches[0]


# OpenAI-Codex_SourceCode04: reveal controls through the workspace viewport.
def click(button, root, marker: str = "ui_button_unreachable") -> None:
    from shadowplayer_worker.app.learning_workspace_ui import _reveal_workspace_control
    _reveal_workspace_control(button)
    root.update_idletasks()
    root.update()
    require(button.winfo_exists(), marker)
    require(button.winfo_viewable(), marker)
    toplevel = button.winfo_toplevel()
    require(toplevel.winfo_exists() and toplevel.winfo_viewable(), marker)
    x = button.winfo_rootx()
    y = button.winfo_rooty()
    width = button.winfo_width()
    height = button.winfo_height()
    require(width > 0 and height > 0, marker)
    require(
        x >= 0 and y >= 0
        and x + width <= toplevel.winfo_screenwidth()
        and y + height <= toplevel.winfo_screenheight(),
        marker,
    )
    ancestor = button.master
    while ancestor is not None:
        require(ancestor.winfo_exists() and ancestor.winfo_viewable(), marker)
        left = ancestor.winfo_rootx()
        top = ancestor.winfo_rooty()
        right = left + ancestor.winfo_width()
        bottom = top + ancestor.winfo_height()
        require(
            x >= left and y >= top and x + width <= right and y + height <= bottom,
            marker,
        )
        if str(ancestor) == str(toplevel):
            break
        ancestor = ancestor.master
    require(str(ancestor) == str(toplevel), marker)
    require(button.cget("state") != "disabled", marker)
    button.invoke()
    pump(root)


def select_root(panel, root_path: Path, root) -> None:
    iid = panel.root_iid_by_path.get(panel._key(root_path))
    require(iid is not None, "workspace_root_row_missing")
    panel.tree.selection_set(iid)
    panel.tree.event_generate("<<TreeviewSelect>>")
    pump(root)
    require(panel.active_root == root_path, "workspace_root_selection_failed")


def select_file(panel, root_path: Path, file_path: Path, root, stage_code: str) -> None:
    matches = [
        iid for iid, view in panel.path_by_iid.items()
        if view[0] == root_path and view[1] == file_path and not view[2]
    ]
    require(len(matches) == 1, stage_code)
    panel.tree.selection_set(matches[0])
    panel.tree.event_generate("<<TreeviewSelect>>")
    pump(root)
    require(panel.active_root == root_path, "workspace_file_root_selection_failed")


def create_editor_file(panel, dialogs, root, name: str) -> Path:
    dialogs.expect_string("New data file", name)
    click(panel.action_buttons["New JSON/JSONL…"], root, "new_json_jsonl_button_unreachable")
    candidate = panel.active_root / name
    require(candidate.is_file(), "jsonl_file_not_created")
    return candidate


def verify_workspace_keyboard_navigation(root, panel, first_root: Path, second_root: Path) -> None:
    # OpenAI-Codex_SourceCode05: send Tk key events within the synthetic workspace window.
    tree = panel.tree
    first_iid = panel.root_iid_by_path[panel._key(first_root)]
    second_iid = panel.root_iid_by_path[panel._key(second_root)]
    require(tree.winfo_viewable() and tree.focus() == second_iid and bool(tree.bbox(second_iid))
            and tree.selection() == (second_iid,), "workspace_new_root_item_focus_missing")
    tree.focus_force()
    wait_until(root, lambda: root.focus_get() is tree, "workspace_tree_keyboard_focus_missing")
    tree.event_generate("<KeyPress-Up>", when="tail")
    wait_until(root, lambda: tree.focus() == first_iid and tree.selection() == (first_iid,)
               and panel.active_root == first_root, "workspace_tree_keyboard_up_failed")

    # OpenAI-Codex_SourceCode03: let Tab reach the toggle and the report from the real tree focus.
    toggle = panel._details_toggle
    view = panel.details_text
    require(not panel._details_open and not view.winfo_viewable(),
            "workspace_keyboard_details_initially_open")
    visited = set()
    for _ in walk_widgets(root):
        focused = root.focus_get()
        if focused is toggle:
            break
        require(focused is not None and focused.winfo_toplevel() is root and focused not in visited,
                "workspace_keyboard_details_toggle_not_reached")
        visited.add(focused)
        focused.event_generate("<KeyPress-Tab>", when="tail")
        wait_until(root, lambda: root.focus_get() is not focused, "workspace_keyboard_details_tab_stalled")
    require(root.focus_get() is toggle, "workspace_keyboard_details_toggle_not_reached")

    click(toggle, root, "workspace_keyboard_details_toggle_unreachable")
    require(panel._details_open and view.winfo_viewable(), "workspace_keyboard_details_not_expanded")
    require(str(view.cget("state")) == "disabled", "workspace_keyboard_details_not_read_only")
    # OpenAI-Codex_SourceCode03: report an unintended wrapper stop separately.
    previous = view.tk_focusPrev()
    require(previous is not panel._details_frame, "workspace_keyboard_details_wrapper_took_focus")
    require(previous is toggle, "workspace_keyboard_details_previous_control_missing")
    require(toggle.tk_focusNext() is view, "workspace_keyboard_details_next_from_toggle_missing")
    require(root.focus_get() is toggle, "workspace_keyboard_details_toggle_lost_focus")

    toggle.event_generate("<KeyPress-Tab>", when="tail")
    wait_until(root, lambda: root.focus_get() is view, "workspace_keyboard_details_focus_missing")
    key = "ISO_Left_Tab" if view.tk.call("tk", "windowingsystem") == "x11" else "Tab"
    view.event_generate(f"<KeyPress-{key}>", state=0x1, when="tail")
    wait_until(root, lambda: root.focus_get() is toggle, "workspace_keyboard_details_reverse_tab_failed")

    toggle.event_generate("<KeyPress-Tab>", when="tail")
    wait_until(root, lambda: root.focus_get() is view, "workspace_keyboard_details_focus_missing")
    following = view.tk_focusNext()
    require(following is not None and following not in (toggle, view)
            and following.winfo_toplevel() is root and following.winfo_viewable(),
            "workspace_keyboard_details_following_control_missing")
    view.event_generate("<KeyPress-Tab>", when="tail")
    wait_until(root, lambda: root.focus_get() is following, "workspace_keyboard_details_forward_tab_failed")

    click(toggle, root, "workspace_keyboard_details_toggle_unreachable")
    require(not panel._details_open and not view.winfo_viewable(),
            "workspace_keyboard_details_not_collapsed")

def open_row_form(root, panel, action: str):
    existing = {
        str(widget) for widget in root.winfo_children()
        if widget.winfo_class() == "Toplevel"
    }
    stage = {"Add row…": "sqlite_add", "Edit row…": "sqlite_edit"}[action]
    click(find_button(panel.frame, action, stage=stage), root, f"{stage}_button_unreachable")
    tops = [
        widget for widget in root.winfo_children()
        if widget.winfo_class() == "Toplevel" and str(widget) not in existing
    ]
    require(len(tops) == 1, "database_form_window_missing_or_ambiguous")
    dialog = tops[0]
    require(dialog is panel._row_dialog and dialog.winfo_viewable(),
            "database_form_window_not_current_or_visible")
    entries = [widget for widget in walk_widgets(dialog) if widget.winfo_class() == "TEntry"]
    texts = [widget for widget in walk_widgets(dialog) if widget.winfo_class() == "Text"]
    require(len(entries) == 2 and len(texts) == 1, "database_form_controls_missing")
    return dialog, entries, texts[0]


def fill_row_form(dialog, entries, payload_widget, label: str, kind: str, payload: str) -> None:
    for entry, value in zip(entries, (label, kind), strict=True):
        entry.delete(0, "end")
        entry.insert(0, value)
    payload_widget.delete("1.0", "end")
    payload_widget.insert("1.0", payload)


def row_form_values(dialog, entries, payload) -> tuple[str, ...]:
    require(dialog.winfo_exists() and dialog.winfo_viewable(), "sqlite_draft_form_not_visible")
    return tuple(entry.get() for entry in entries) + (payload.get("1.0", "end-1c"),)


def request_row_form_close(root, dialog, payload, method: str) -> None:
    if method == "escape":
        payload.focus_force()
        wait_until(root, lambda: payload.focus_get() is payload, "sqlite_draft_escape_focus_missing")
        payload.event_generate("<Escape>", when="tail")
    elif method == "window-manager":
        command = dialog.protocol("WM_DELETE_WINDOW")
        require(bool(command), "sqlite_draft_close_protocol_missing")
        dialog.tk.call(command)
    elif method == "cancel":
        click(find_button(dialog, "Cancel", stage="sqlite_draft_cancel"), root,
              "sqlite_draft_cancel_button_unreachable")
        return
    pump(root)


def verify_row_draft_close(
    root, dialogs, dialog, entries, payload, *, discard_via: str, unchanged,
) -> None:
    original_draft = row_form_values(dialog, entries, payload)
    for method in ("escape", "window-manager", "cancel"):
        dialogs.expect_confirmation("Discard unsaved row changes?", False, default="no")
        request_row_form_close(root, dialog, payload, method)
        require(not dialogs.confirmations, "sqlite_draft_keep_confirmation_not_shown")
        require(
            row_form_values(dialog, entries, payload) == original_draft and unchanged(),
            "sqlite_draft_keep_changed_form_disk_or_steps",
        )
    dialogs.expect_confirmation("Discard unsaved row changes?", True, default="no")
    request_row_form_close(root, dialog, payload, discard_via)
    require(
        not dialogs.confirmations and not dialog.winfo_exists() and unchanged(),
        "sqlite_draft_discard_changed_disk_or_steps",
    )


# OpenAI-Codex_SourceCode04
def verify_sqlite_pending_app_close(root, panel, database_panel, dialogs, unchanged) -> None:
    """Check the real row indicator and leave the approved draft open until actual close."""
    require(
        all(not panel._is_dirty(state) for state in panel.documents.values())
        and all(editor._row_dialog is None for editor in panel.database_panels.values()),
        "sqlite_pending_close_fixture_not_clean",
    )
    document = database_panel.document
    row = document.rows[0]
    database_panel.tree.selection_set(str(row.id))
    dialog, entries, payload = open_row_form(root, database_panel, "Edit row…")
    indicator = dialog.children.get("row_dirty_status")
    require(indicator is not None and indicator.winfo_class() == "TLabel"
            and str(indicator.cget("text")) == "",
            "sqlite_dirty_indicator_not_empty_at_open")
    original = row_form_values(dialog, entries, payload)
    require(original == (row.label, row.kind, row.payload), "sqlite_dirty_fixture_row_mismatch")

    def shows_unsaved_row() -> bool:
        return (
            indicator.winfo_viewable() == 1
            and str(indicator.cget("text")) == "Unsaved row changes"
            and indicator.winfo_width() > 1 and indicator.winfo_height() > 1
            and 0 <= indicator.winfo_x()
            and indicator.winfo_x() + indicator.winfo_width() <= dialog.winfo_width()
            and 0 <= indicator.winfo_y()
            and indicator.winfo_y() + indicator.winfo_height() <= dialog.winfo_height()
        )

    fill_row_form(dialog, entries, payload, "Synthetic draft", "draft", '{"temporary":true}')
    wait_until(root, shows_unsaved_row, "sqlite_dirty_indicator_not_visible_after_edit")
    fill_row_form(dialog, entries, payload, *original)
    wait_until(root, lambda: str(indicator.cget("text")) == "",
               "sqlite_dirty_indicator_not_cleared_after_restore")
    require(row_form_values(dialog, entries, payload) == original, "sqlite_dirty_restore_changed_fields")

    draft = (row.label, row.kind, '{"pending_close":true}')
    fill_row_form(dialog, entries, payload, *draft)
    wait_until(root, shows_unsaved_row, "sqlite_dirty_indicator_not_visible_after_reedit")
    dialogs.expect_confirmation("Discard unsaved row changes?", True, default="no")
    require(panel.confirm_pending_close() is True, "sqlite_pending_close_not_approved")
    require(not dialogs.confirmations and not dialogs.unsaved_answers,
            "sqlite_pending_close_confirmation_not_consumed")
    require(
        root.winfo_exists() and database_panel._row_dialog is dialog
        and row_form_values(dialog, entries, payload) == draft and shows_unsaved_row()
        and database_panel.document is document and unchanged(),
        "sqlite_pending_close_changed_draft_disk_or_steps",
    )

    # The earlier approval was only for application close. Form Cancel must ask again.
    dialogs.expect_confirmation("Discard unsaved row changes?", True, default="no")
    request_row_form_close(root, dialog, payload, "cancel")
    require(
        not dialogs.confirmations and not dialog.winfo_exists()
        and database_panel._row_dialog is None and unchanged(),
        "sqlite_pending_close_form_cancel_changed_disk_or_steps",
    )


def rows_in_steps_view(view) -> tuple[tuple, ...]:
    return tuple(
        view.tree.item(iid, "values")
        for iid in view.tree.get_children("")
    )


def verify_folder_recovery(root, panel, dialogs, game_root, game_id, history) -> None:
    """Exercise both destructive prompts against files owned by the hosted fixture."""
    from shadowplayer_worker.workspace import learning_workspace

    folder = game_root / "synthetic-recovery-folder"
    nested = folder / "nested"
    nested.mkdir(parents=True)
    child = nested / "sample.json"
    original = b'{"recovery_fixture":true}\n'
    with child.open("xb") as stream:
        stream.write(original)
    panel.refresh_tree(select_root=game_root)
    pump(root)
    if not panel.tree.winfo_viewable():
        click(panel._tree_view_button, root, "recovery_tree_button_unreachable")
    matches = [
        iid for iid, view in panel.path_by_iid.items()
        if view[0] == game_root and view[1] == folder and view[2]
    ]
    require(len(matches) == 1, "recovery_folder_row_not_unique")
    iid = matches[0]
    panel.tree.see(iid)
    panel.tree.selection_set(iid)
    panel.tree.event_generate("<<TreeviewSelect>>")
    pump(root)
    require(panel.tree.winfo_viewable() and bool(panel.tree.bbox(iid)),
            "recovery_folder_row_not_visible")
    require(panel.active_root == game_root, "recovery_folder_root_not_selected")

    button = panel.action_buttons["Delete to recovery…"]
    if not button.winfo_viewable():
        click(panel._more_actions_button, root, "recovery_more_actions_unreachable")
    steps_before = tuple(history.for_game(game_id))
    recovery_before = learning_workspace.list_recoverable_deletions(game_root)
    for accept_first, failure in (
        (False, "recovery_first_refusal_changed_data_or_steps"),
        (True, "recovery_second_refusal_changed_data_or_steps"),
    ):
        dialogs.expect_confirmation("Move to recoverable workspace trash?", accept_first, default="no")
        if accept_first:
            dialogs.expect_confirmation("Confirm removal again", False, default="no")
        click(button, root, "recovery_delete_button_unreachable")
        require(not dialogs.confirmations, "recovery_refusal_prompts_not_consumed")
        require(
            folder.is_dir() and child.is_file() and child.read_bytes() == original
            and tuple(history.for_game(game_id)) == steps_before
            and learning_workspace.list_recoverable_deletions(game_root) == recovery_before,
            failure,
        )

    dialogs.expect_confirmation("Move to recoverable workspace trash?", True, default="no")
    dialogs.expect_confirmation("Confirm removal again", True, default="no")
    click(button, root, "recovery_delete_button_unreachable")
    require(not dialogs.confirmations, "recovery_acceptance_prompts_not_consumed")
    new_steps = tuple(history.for_game(game_id))[len(steps_before):]
    recovery_after = learning_workspace.list_recoverable_deletions(game_root)
    new_items = [item for item in recovery_after if item not in recovery_before]
    require(
        not folder.exists() and len(new_steps) == 1 and new_steps[0].action == "move_to_recovery"
        and len(new_items) == 1 and new_items[0]["relative_path"] == folder.name,
        "recovery_acceptance_not_saved_or_recorded",
    )

    click(panel.action_buttons["Undo delete"], root, "recovery_undo_button_unreachable")
    require(
        child.is_file() and child.read_bytes() == original
        and learning_workspace.list_recoverable_deletions(game_root) == recovery_before
        and tuple(step.action for step in history.for_game(game_id)[len(steps_before):])
        == ("move_to_recovery", "undo_recovery_batch"),
        "recovery_undo_did_not_restore_data_or_steps",
    )


def verify_workspace_zip_inspection(root, host, fixture_parent: Path) -> None:
    # OpenAI-Codex_SourceCode05: exercise the real Inspect action on one disposable v4 ZIP.
    import tkinter as tk
    from tkinter import ttk

    from shadowplayer_worker.app import learning_workspace_ui
    from shadowplayer_worker.learning.learning_package import prepare_package_preview, save_package_preview
    from shadowplayer_worker.learning.play_style import PlayStyle

    game_root = fixture_parent / "zip-inspection-fixture"
    game_root.mkdir()
    zip_path = game_root / "synthetic-inspection.zip"
    actions = tuple(index % 3 - 1 for index in range(PlayStyle.MIN_SAMPLES))
    archived_model = PlayStyle()
    active_model = PlayStyle()
    for index, action in enumerate(actions):
        archived_model.record(index / 10, action * 12, 80, action)
        active_model.record(index / 10, action * 16, 100, action)
    active_model.record(len(actions) / 10, 0, 100, 0)
    require(archived_model.train() and active_model.train(), "workspace_zip_fixture_training_failed")
    active_samples = active_model.trained_samples()
    exported = prepare_package_preview(
        archived_model, source_category="built_in_practice", consent_scope="this_local_export_only",
    )
    save_package_preview(exported, zip_path)
    with zip_path.open("rb") as stream:
        archive = stream.read(exported.size_bytes + 1)
    require(archive == exported.data, "workspace_zip_fixture_export_mismatch")
    sha256 = hashlib.sha256(archive).hexdigest()

    dialogs = ControlledDialogs()
    load_attempts = 0

    def reject_package_open(_path):
        nonlocal load_attempts
        load_attempts += 1
        raise VerificationFailure("workspace_zip_inspection_called_open")

    with patch.object(learning_workspace_ui, "NativeFileDropTarget", NoNativeDropTarget):
        panel = learning_workspace_ui.LearningWorkspacePanel(
            host, tk, ttk, dialogs, dialogs, dialogs, reject_package_open,
            get_model=lambda: active_model, get_model_source=lambda: "synthetic-active-session",
        )
    pump(root)
    dialogs.expect_directory("Select a local game or learning-data folder", str(game_root))
    click(find_button(panel.path_entry.master, "Add game folder…", stage="workspace_zip_add_root"),
          root, "workspace_zip_add_root_unreachable")
    rows = [iid for iid, view in panel.path_by_iid.items() if view == (game_root, zip_path, False)]
    require(len(rows) == 1 and panel.tree.winfo_viewable(), "workspace_zip_row_not_visible")
    iid = rows[0]
    panel.tree.see(iid)
    pump(root)
    bounds = panel.tree.bbox(iid, "#0")
    require(bool(bounds), "workspace_zip_row_not_mapped")
    left, top, width, height = bounds
    x = left + width // 2
    y = top + height // 2
    require(width > 0 and height > 0 and 0 <= x < panel.tree.winfo_width()
            and 0 <= y < panel.tree.winfo_height(), "workspace_zip_row_clipped")
    panel.tree.event_generate("<ButtonPress-1>", x=x, y=y)
    panel.tree.event_generate("<ButtonRelease-1>", x=x, y=y)
    pump(root)
    require(panel.tree.selection() == (iid,) and panel.active_root == game_root
            and panel.tree.item(iid, "text") == zip_path.name, "workspace_zip_fixture_not_selected")

    active_summary = panel.active_model_var.get()
    require("synthetic-active-session" in active_summary, "workspace_zip_active_model_missing")
    tabs_before = panel.editor_tabs.tabs()
    files_before = set(game_root.iterdir())
    metadata = zip_path.stat()
    click(find_button(panel.shell, "Show more actions", stage="workspace_zip_more_actions"),
          root, "workspace_zip_more_actions_unreachable")
    click(find_button(panel.shell, "Inspect / verify", stage="workspace_zip_inspect"),
          root, "workspace_zip_inspect_unreachable")
    if not panel.details_text.winfo_viewable():
        click(find_button(panel.shell, "Show details", stage="workspace_zip_show_details"),
              root, "workspace_zip_show_details_unreachable")

    counts = "/".join(str(actions.count(action)) for action in (-1, 0, 1))
    details = panel.details_text
    summary = details.get("1.0", "end-1c").splitlines()
    require(details.winfo_viewable() and str(details.cget("state")) == "disabled",
            "workspace_zip_details_not_visible_readonly")
    require(
        f"ZIP · {len(archive):,} bytes" in summary
        and f"SHA-256: {sha256}" in summary
        and "Format/schema check: valid" in summary
        and (f"Model data: signal-catch-knn-v1 · v4 package · {len(actions)} Signal Catch sample(s) · "
             f"actions left/neutral/right: {counts}") in summary
        and "The ZIP was inspected without replacing the active in-memory model." in summary
        and panel.status_var.get() == "Inspected Learning ZIP without changing it.",
        "workspace_zip_inspection_summary_mismatch",
    )
    after = zip_path.lstat()
    require(after.st_size == metadata.st_size and after.st_mtime_ns == metadata.st_mtime_ns
            and after.st_ino == metadata.st_ino and after.st_mode == metadata.st_mode
            and not zip_path.is_symlink() and set(game_root.iterdir()) == files_before,
            "workspace_zip_inspection_changed_files")
    with zip_path.open("rb") as stream:
        require(stream.read(len(archive) + 1) == archive, "workspace_zip_inspection_changed_bytes")
    require(load_attempts == 0 and panel.get_model() is active_model
            and active_model.trained_samples() == active_samples
            and panel.active_model_var.get() == active_summary and panel.editor_tabs.tabs() == tabs_before
            and panel.tree.selection() == (iid,) and panel.active_root == game_root
            and panel.step_history is None, "workspace_zip_inspection_changed_model_or_workspace")
    dialogs.check_consumed()


def run_hosted_ui_acceptance(runner_temp: str) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    source_root = repo_root / "src" / "python"
    require(source_root.is_dir(), "source_import_root_missing")
    sys.path.insert(0, str(source_root))

    import tkinter as tk
    from tkinter import ttk

    from shadowplayer_worker.app import learning_workspace_ui
    from shadowplayer_worker.workspace import learning_workspace_store

    temporary = tempfile.TemporaryDirectory(
        prefix="shadowplayer-workspace-ui-", dir=runner_temp,
    )
    root = None
    callback_errors: list[tuple[str, int]] = []
    try:
        base = Path(temporary.name)
        parent_a = base / "parents" / "alpha"
        parent_b = base / "parents" / "beta"
        game_folder_name = "遊戲資料 - Δ"
        parent_a.mkdir(parents=True)
        parent_b.mkdir(parents=True)
        dialogs = ControlledDialogs()

        root = tk.Tk()
        root.title("ShadowPlayer synthetic workspace acceptance")
        screen_width = max(900, root.winfo_screenwidth())
        screen_height = max(650, root.winfo_screenheight())
        root.geometry(f"{min(1280, screen_width)}x{min(820, screen_height)}+0+0")
        def record_callback_exception(exception_type, _value, traceback) -> None:
            line = 0
            while traceback is not None:
                line = traceback.tb_lineno
                traceback = traceback.tb_next
            callback_errors.append((exception_type.__name__, line))

        root.report_callback_exception = record_callback_exception
        host = ttk.Frame(root)
        host.pack(fill="both", expand=True)
        root.update_idletasks()
        root.update()

        original_drop_target = learning_workspace_ui.NativeFileDropTarget
        learning_workspace_ui.NativeFileDropTarget = NoNativeDropTarget
        try:
            panel = learning_workspace_ui.LearningWorkspacePanel(
                host, tk, ttk, dialogs, dialogs, dialogs,
                lambda _path: (_ for _ in ()).throw(
                    VerificationFailure("unexpected_learning_zip_callback")
                ),
            )
        finally:
            learning_workspace_ui.NativeFileDropTarget = original_drop_target
        pump(root, 50)
        require(root.winfo_viewable() and panel.shell.winfo_viewable(), "workspace_ui_not_visible")
        if not panel._narrow_layout:
            tree_width = panel._tree_frame.winfo_width()
            editor_width = panel._editor_frame.winfo_width()
            require(abs(tree_width / (tree_width + editor_width) - 0.38) < 0.03,
                    "workspace_split_ratio_changed")
        click(panel._more_actions_button, root, "workspace_more_actions_unreachable")
        require(panel._extra_actions.winfo_viewable(), "workspace_more_actions_hidden")
        click(panel._more_actions_button, root, "workspace_more_actions_unreachable")
        require(not panel._extra_actions.winfo_viewable(), "workspace_more_actions_not_collapsed")

        parent_dialog = "Choose a parent folder for the new game-data folder"
        dialogs.expect_directory(parent_dialog, str(parent_a))
        dialogs.expect_string("Create game folder", game_folder_name)
        click(find_button(panel.path_entry.master, "Create game folder…", stage="workspace_create_first_root"),
              root, "workspace_create_first_root_button_unreachable")
        root_a = panel.active_root
        require(root_a == parent_a / game_folder_name, "first_game_root_not_created")

        dialogs.expect_directory(parent_dialog, str(parent_b))
        dialogs.expect_string("Create game folder", game_folder_name)
        click(find_button(panel.path_entry.master, "Create game folder…", stage="workspace_create_second_root"),
              root, "workspace_create_second_root_button_unreachable")
        root_b = panel.active_root
        require(root_b == parent_b / game_folder_name, "second_game_root_not_created")
        require(root_a != root_b and len(panel.roots) == 2, "game_roots_not_independent")
        label_a = panel.tree.item(panel.root_iid_by_path[panel._key(root_a)], "text")
        label_b = panel.tree.item(panel.root_iid_by_path[panel._key(root_b)], "text")
        require(label_a != label_b, "same_named_game_roots_not_disambiguated")
        verify_workspace_keyboard_navigation(root, panel, root_a, root_b)

        select_root(panel, root_a, root)
        history = panel.step_history
        require(history is not None, "step_history_not_initialized")
        game_a = learning_workspace_store.game_identity(root_a)
        game_b = learning_workspace_store.game_identity(root_b)
        require(game_a != game_b, "game_identities_collide")

        before_cancel = len(history.for_game(game_a))
        dialogs.expect_string("New data file", None)
        click(
            panel.action_buttons["New JSON/JSONL…"], root,
            "new_json_jsonl_button_unreachable",
        )
        require(
            len(history.for_game(game_a)) == before_cancel
            and not tuple(root_a.glob("*.jsonl")),
            "cancelled_jsonl_creation_changed_workspace",
        )

        file_a = create_editor_file(panel, dialogs, root, "events.jsonl")
        state_a = panel.documents[panel._key(file_a)]
        click(panel.action_buttons["Steps"], root, "steps_button_unreachable")
        view_a = panel.step_views[game_a]
        require(panel.editor_tabs.select() == view_a.tab, "steps_view_not_opened")
        panel.editor_tabs.select(state_a["tab"])
        pump(root)
        first_text = '{"game":"alpha","score":1}\n'
        state_a["editor"].insert("1.0", first_text)
        wait_until(
            root, lambda: bool(history.for_game(game_a, scope="draft")),
            "jsonl_draft_step_not_recorded",
        )
        require(file_a.read_bytes() == b"", "draft_edit_reached_disk_before_save")
        original_geometry = root.geometry()
        try:
            canvas = panel.shell._workspace_scroll_canvas
            character_width = int(canvas.tk.call("font", "measure", "TkDefaultFont", "M"))
            narrow_width = min(480, max(200, learning_workspace_ui._workspace_split_threshold(character_width) - 32))
            root.geometry(f"{narrow_width}x{root.winfo_height()}+0+0")
            pump(root, 50)
            require(panel._narrow_layout, "workspace_narrow_layout_missing")
            click(panel._tree_view_button, root, "workspace_tree_switch_unreachable")
            require(panel._tree_frame.winfo_viewable()
                    and not panel._editor_frame.winfo_viewable(),
                    "workspace_tree_switch_failed")
            click(panel._editor_view_button, root, "workspace_editor_switch_unreachable")
            require(panel._editor_frame.winfo_viewable()
                    and not panel._tree_frame.winfo_viewable(),
                    "workspace_editor_switch_failed")
            require(panel._editor_text(state_a) == first_text
                    and panel._is_dirty(state_a) and file_a.read_bytes() == b"",
                    "workspace_pane_switch_lost_draft")
        finally:
            root.geometry(original_geometry)
            pump(root, 50)
        dialogs.expect_unsaved_answer("Unsaved learning data", False)
        panel.editor_tabs.select(view_a.tab)
        pump(root)
        draft_rows = rows_in_steps_view(view_a)
        require(
            any(row[1] == "edit_draft" and row[3] == "draft" for row in draft_rows),
            "draft_step_not_visible",
        )
        panel.editor_tabs.select(state_a["tab"])
        pump(root)
        click(panel.action_buttons["Save"], root, "save_button_unreachable")
        require(file_a.read_bytes() == first_text.encode("utf-8"), "jsonl_save_not_written")
        saved_steps = [
            step for step in history.for_game(game_a)
            if step.action == "save_text" and step.scope == "saved"
        ]
        require(len(saved_steps) == 1, "successful_save_step_missing")
        step_count_after_save = len(history.for_game(game_a))
        click(panel.action_buttons["Save"], root, "save_button_unreachable")
        require(
            len(history.for_game(game_a)) == step_count_after_save,
            "no_op_jsonl_save_created_step",
        )

        second_text = '{"game":"alpha","score":2}\n'
        state_a["editor"].delete("1.0", "end")
        state_a["editor"].insert("1.0", second_text)
        wait_until(
            root,
            lambda: len(history.for_game(game_a, scope="draft")) >= 2,
            "second_jsonl_draft_step_not_recorded",
        )
        bytes_before_failed_save = file_a.read_bytes()
        save_document = learning_workspace_ui.workspace.save_document

        def fail_synthetic_save(*_args, **_kwargs):
            raise OSError("synthetic_save_failure")

        learning_workspace_ui.workspace.save_document = fail_synthetic_save
        try:
            click(panel.action_buttons["Save"], root, "save_button_unreachable")
        finally:
            learning_workspace_ui.workspace.save_document = save_document
        require(file_a.read_bytes() == bytes_before_failed_save, "failed_save_changed_disk")
        require(
            len([
                step for step in history.for_game(game_a)
                if step.action == "save_text" and step.scope == "saved"
            ]) == 1,
            "failed_save_created_successful_write_step",
        )
        require("Save failed" in panel.status_var.get(), "failed_save_not_reported")

        dialogs.expect_unsaved_answer("Unsaved learning data", False)
        file_json = create_editor_file(panel, dialogs, root, "profile.json")
        state_json = panel.documents[panel._key(file_json)]
        profile_text = '{"profile":{"score":3}}\n'
        state_json["editor"].insert("1.0", profile_text)
        wait_until(
            root,
            lambda: len(history.for_game(game_a, scope="draft")) >= 3,
            "json_draft_step_not_recorded",
        )
        profile_bytes_before_validation = file_json.read_bytes()
        require(state_json["dirty"], "json_validation_fixture_is_not_dirty")
        click(panel._more_actions_button, root, "json_validation_actions_unreachable")
        validate = panel.action_buttons["Validate"]
        click(validate, root, "json_validate_button_unreachable")
        require(
            state_json["dirty"] and state_json["validation"].get() == "Valid JSON."
            and panel.status_var.get() == "Valid JSON.",
            "dirty_json_validation_not_shown",
        )
        validation_stale = "Text changed. Validate again to check syntax."
        malformed_profile = '{"profile":'
        profile_editor = state_json["editor"]
        profile_editor.delete("1.0", "end")
        profile_editor.insert("1.0", malformed_profile)
        wait_until(
            root,
            lambda: state_json["dirty"] and state_json["validation"].get() == validation_stale
            and panel.status_var.get() == validation_stale,
            "dirty_json_kept_stale_validation",
        )
        require(
            profile_editor.get("1.0", "end-1c") == malformed_profile
            and file_json.read_bytes() == profile_bytes_before_validation,
            "json_validation_changed_draft_or_disk",
        )
        click(validate, root, "json_revalidate_button_unreachable")
        require(
            state_json["validation"].get().startswith("Invalid text"),
            "changed_json_validation_did_not_recheck_draft",
        )
        profile_editor.delete("1.0", "end")
        profile_editor.insert("1.0", profile_text)
        click(panel._more_actions_button, root, "json_validation_actions_unreachable")
        click(panel.action_buttons["Save"], root, "save_button_unreachable")
        require(file_json.read_bytes() == profile_text.encode("utf-8"), "json_save_not_written")
        require(
            sum(
                step.action == "save_text" and step.scope == "saved"
                for step in history.for_game(game_a)
            ) == 2,
            "json_save_step_missing",
        )

        select_root(panel, root_b, root)
        file_b = create_editor_file(panel, dialogs, root, "events.jsonl")
        state_b = panel.documents[panel._key(file_b)]
        second_game_text = '{"game":"beta","score":9}\n'
        state_b["editor"].insert("1.0", second_game_text)
        wait_until(
            root, lambda: bool(history.for_game(game_b, scope="draft")),
            "second_game_draft_step_not_recorded",
        )
        click(panel.action_buttons["Save"], root, "save_button_unreachable")
        require(file_b.read_bytes() == second_game_text.encode("utf-8"), "second_game_save_failed")
        require(
            file_a.read_bytes() == b'{"game":"alpha","score":1}\n',
            "one_game_write_changed_the_other_game",
        )
        require(
            not dialogs.unsaved_answers,
            "dirty_editor_switch_did_not_use_expected_cancel_answer",
        )

        workspace = learning_workspace_ui.workspace
        real_iterdir = Path.iterdir

        def fail_synthetic_root_listing(directory):
            if directory == root_a:
                raise OSError("synthetic_root_scan_detail")
            return real_iterdir(directory)

        original_scope = panel.scope_var.get()
        # The open Steps tab has its own Refresh action under the same workspace shell.
        require(view_a.tab in panel.editor_tabs.tabs(), "workspace_scan_steps_tab_missing")
        scope_refresh = find_button(panel.path_entry.master, "Refresh", stage="workspace_scan_refresh")
        panel.scope_var.set("All open roots")
        try:
            with patch.object(Path, "iterdir", fail_synthetic_root_listing):
                try:
                    workspace.scan_workspace(root_a)
                except workspace.WorkspaceError as error:
                    require(
                        str(error) == "This workspace folder could not be read. Refresh to try again.",
                        "root_scan_error_exposed_unexpected_detail",
                    )
                else:
                    require(False, "root_listing_failure_was_treated_as_a_partial_scan")
                click(scope_refresh, root, "workspace_scan_error_refresh_unreachable")
                scanned_files = {
                    (game_root, file_path)
                    for game_root, file_path, is_directory in panel.path_by_iid.values()
                    if not is_directory
                }
                root_a_row = panel.root_iid_by_path.get(panel._key(root_a))
                root_b_row = panel.root_iid_by_path.get(panel._key(root_b))
                require(
                    root_a_row is not None and root_b_row is not None
                    and (root_a, file_a) not in scanned_files
                    and (root_b, file_b) in scanned_files,
                    "root_scan_error_hid_healthy_workspace_or_exposed_failed_entries",
                )
                require(
                    panel.tree.item(root_a_row, "values")[1] == "Unreadable root"
                    and panel.tree.item(root_b_row, "values")[1] == "Selected root",
                    "root_scan_error_not_distinguished_in_tree",
                )
                select_root(panel, root_a, root)
                require(
                    panel.details_var.get() == "This workspace folder could not be read. Refresh to try again.",
                    "root_scan_error_not_safely_reported",
                )
        finally:
            panel.scope_var.set(original_scope)

        click(scope_refresh, root, "workspace_scan_recovery_refresh_unreachable")
        root_a_row = panel.root_iid_by_path[panel._key(root_a)]
        require(
            panel.active_root == root_a
            and panel.tree.item(root_a_row, "values")[1] == "Selected root"
            and panel.details_var.get() != "This workspace folder could not be read. Refresh to try again."
            and (root_a, file_a, False) in panel.path_by_iid.values(),
            "workspace_root_scan_did_not_recover",
        )
        dialogs.expect_string("Create SQLite database", "training.sqlite3")
        click(
            panel.action_buttons["Create SQLite database…"], root,
            "sqlite_create_button_unreachable",
        )
        database_path = root_a / "training.sqlite3"
        require(database_path.is_file(), "sqlite_database_not_created")
        database_key = panel._key(database_path)
        database_panel = panel.database_panels.get(database_key)
        require(database_panel is not None, "sqlite_editor_not_opened")
        require(type(database_panel.document.rows) is tuple, "sqlite_document_contract_invalid")

        initial_history_count = len(history.for_game(game_a))
        initial_database_bytes = database_path.read_bytes()
        dialog, entries, payload = open_row_form(root, database_panel, "Add row…")
        fill_row_form(dialog, entries, payload, "cancelled", "synthetic", '{"value":0}')
        dialogs.expect_confirmation("Confirm database change", False)
        click(
            find_button(dialog, "Confirm and save", stage="sqlite_insert_refusal"), root,
            "sqlite_confirm_button_unreachable",
        )
        require(
            len(database_panel.document.rows) == 0
            and len(history.for_game(game_a)) == initial_history_count,
            "cancelled_sqlite_insert_changed_data_or_steps",
        )
        verify_row_draft_close(
            root, dialogs, dialog, entries, payload,
            discard_via="escape",
            unchanged=lambda: database_path.read_bytes() == initial_database_bytes
            and not database_panel.document.rows
            and len(history.for_game(game_a)) == initial_history_count,
        )

        dialog, entries, payload = open_row_form(root, database_panel, "Add row…")
        fill_row_form(dialog, entries, payload, "invalid", "synthetic", "{invalid")
        form_status = dialog.nametowidget("row_form_status")
        require(not form_status.cget("text"), "sqlite_form_started_with_a_stale_error")
        database_bytes_before_invalid = database_path.read_bytes()
        click(
            find_button(dialog, "Confirm and save", stage="sqlite_invalid_confirm"), root,
            "sqlite_confirm_button_unreachable",
        )
        require(
            database_path.read_bytes() == database_bytes_before_invalid
            and len(database_panel.document.rows) == 0
            and len(history.for_game(game_a)) == initial_history_count,
            "invalid_sqlite_form_changed_data_or_steps",
        )
        require(
            row_form_values(dialog, entries, payload) == ("invalid", "synthetic", "{invalid"),
            "invalid_sqlite_form_lost_entered_values",
        )
        form_error = "Enter valid JSON data within the database size limit. Your draft is still open."
        require(
            form_status.winfo_viewable() and form_status.cget("text") == form_error
            and database_panel.status_var.get() == form_error,
            "invalid_sqlite_form_error_not_visible",
        )
        dialogs.expect_confirmation("Discard unsaved row changes?", True, default="no")
        click(find_button(dialog, "Cancel", stage="sqlite_invalid_cancel"), root,
              "sqlite_invalid_cancel_button_unreachable")
        require(
            not dialogs.confirmations and not dialog.winfo_exists()
            and database_path.read_bytes() == database_bytes_before_invalid
            and not database_panel.document.rows
            and len(history.for_game(game_a)) == initial_history_count,
            "invalid_sqlite_form_discard_changed_disk_or_steps",
        )

        dialog, entries, payload = open_row_form(root, database_panel, "Add row…")
        fill_row_form(dialog, entries, payload, "synthetic row", "sample", '{"value":1}')
        dialogs.expect_confirmation("Confirm database change", True)
        click(
            find_button(dialog, "Confirm and save", stage="sqlite_insert_acceptance"), root,
            "sqlite_confirm_button_unreachable",
        )
        require(
            len(database_panel.document.rows) == 1
            and database_panel.document.rows[0].label == "synthetic row",
            "sqlite_insert_not_visible",
        )
        require(
            sum(step.action == "database_row_insert" for step in history.for_game(game_a)) == 1,
            "sqlite_insert_step_missing_or_duplicated",
        )

        row = database_panel.document.rows[0]
        database_panel.tree.selection_set(str(row.id))
        dialog, entries, payload = open_row_form(root, database_panel, "Edit row…")
        fill_row_form(dialog, entries, payload, row.label, row.kind, row.payload)
        count_before_noop_edit = len(history.for_game(game_a))
        dialogs.expect_confirmation("Confirm database change", True)
        click(
            find_button(dialog, "Confirm and save", stage="sqlite_noop_confirm"), root,
            "sqlite_confirm_button_unreachable",
        )
        require(
            len(history.for_game(game_a)) == count_before_noop_edit,
            "no_op_sqlite_edit_created_step",
        )
        click(find_button(dialog, "Cancel", stage="sqlite_noop_cancel"), root,
              "sqlite_noop_cancel_button_unreachable")

        row = database_panel.document.rows[0]
        database_panel.tree.selection_set(str(row.id))
        dialog, entries, payload = open_row_form(root, database_panel, "Edit row…")
        fill_row_form(dialog, entries, payload, row.label, row.kind, '{"value":2}')
        rows_before_draft_update = database_panel.document.rows
        bytes_before_draft_update = database_path.read_bytes()
        steps_before_draft_update = len(history.for_game(game_a))
        verify_row_draft_close(
            root, dialogs, dialog, entries, payload,
            discard_via="window-manager",
            unchanged=lambda: database_path.read_bytes() == bytes_before_draft_update
            and database_panel.document.rows == rows_before_draft_update
            and len(history.for_game(game_a)) == steps_before_draft_update,
        )
        database_panel.tree.selection_set(str(row.id))
        dialog, entries, payload = open_row_form(root, database_panel, "Edit row…")
        require(
            row_form_values(dialog, entries, payload) == (row.label, row.kind, row.payload),
            "sqlite_discarded_update_reappeared",
        )
        fill_row_form(dialog, entries, payload, row.label, row.kind, '{"value":2}')
        dialogs.expect_confirmation("Confirm database change", True)
        click(
            find_button(dialog, "Confirm and save", stage="sqlite_update_confirm"), root,
            "sqlite_confirm_button_unreachable",
        )
        require(
            json.loads(database_panel.document.rows[0].payload) == {"value": 2}
            and sum(step.action == "database_row_update" for step in history.for_game(game_a)) == 1,
            "sqlite_update_not_saved_or_recorded",
        )

        row = database_panel.document.rows[0]
        database_bytes_before_cancelled_delete = database_path.read_bytes()
        rows_before_cancelled_delete = database_panel.document.rows
        steps_before_cancelled_delete = tuple(history.for_game(game_a))
        for accept_first, stage, failure in (
            (False, "sqlite_delete_refusal", "cancelled_sqlite_delete_changed_data_or_steps"),
            (True, "sqlite_delete_final_refusal", "sqlite_final_refusal_changed_data_or_steps"),
        ):
            database_panel.tree.selection_set(str(row.id))
            dialogs.expect_confirmation("Confirm row removal", accept_first, default="no")
            if accept_first:
                dialogs.expect_confirmation("Confirm removal again", False, default="no")
            click(
                find_button(database_panel.frame, "Delete row…", stage=stage), root,
                "sqlite_delete_button_unreachable",
            )
            require(not dialogs.confirmations, "sqlite_delete_refusal_prompts_not_consumed")
            require(
                database_path.read_bytes() == database_bytes_before_cancelled_delete
                and len(database_panel.document.rows) == 1
                and database_panel.document.rows == rows_before_cancelled_delete
                and tuple(history.for_game(game_a)) == steps_before_cancelled_delete,
                failure,
            )
        database_panel.tree.selection_set(str(row.id))
        dialogs.expect_confirmation("Confirm row removal", True, default="no")
        dialogs.expect_confirmation("Confirm removal again", True, default="no")
        click(
            find_button(database_panel.frame, "Delete row…", stage="sqlite_delete_acceptance"), root,
            "sqlite_delete_button_unreachable",
        )
        require(
            not database_panel.document.rows
            and sum(step.action == "database_row_delete" for step in history.for_game(game_a)) == 1
            and database_path.read_bytes() != database_bytes_before_cancelled_delete
            and not dialogs.confirmations,
            "sqlite_delete_not_saved_or_recorded",
        )

        bulk_path = root_a / "bulk.jsonl"
        bulk_text = "".join(
            json.dumps({"value": index}, separators=(",", ":")) + "\n"
            for index in range(101)
        )
        bulk_path.write_text(bulk_text, encoding="utf-8", newline="\n")
        bulk_bytes = bulk_path.read_bytes()
        import_title = "Choose JSON/JSONL from this game folder"
        dialogs.expect_open_file(import_title, str(bulk_path))
        dialogs.expect_confirmation("Confirm database import", False)
        click(
            find_button(database_panel.frame, "Import JSON/JSONL…", stage="sqlite_import_refusal"), root,
            "sqlite_import_button_unreachable",
        )
        require(
            not database_panel.document.rows
            and bulk_path.read_bytes() == bulk_bytes
            and sum(step.action == "database_import_json" for step in history.for_game(game_a)) == 0,
            "cancelled_sqlite_import_changed_data_or_steps",
        )
        dialogs.expect_open_file(import_title, str(bulk_path))
        dialogs.expect_confirmation("Confirm database import", True)
        click(
            find_button(database_panel.frame, "Import JSON/JSONL…", stage="sqlite_import_acceptance"), root,
            "sqlite_import_button_unreachable",
        )
        require(
            len(database_panel.document.rows) == 101
            and bulk_path.read_bytes() == bulk_bytes
            and sum(step.action == "database_import_json" for step in history.for_game(game_a)) == 1,
            "sqlite_import_not_saved_or_recorded",
        )

        click(database_panel.next_button, root)
        page_two_children = database_panel.tree.get_children("")
        last_imported_row = database_panel.document.rows[-1]
        require(
            database_panel.page == 1
            and len(database_panel.document.rows) == 101
            and len(page_two_children) == 1
            and last_imported_row.label == "Imported record 101"
            and last_imported_row.kind == "jsonl"
            and last_imported_row.payload == '{"value":100}'
            and tuple(database_panel.tree.item(page_two_children[0], "values")) == (
                str(last_imported_row.id), "Imported record 101", "jsonl", '{"value":100}',
            )
            and database_panel.page_var.get() == "Page 2/2 · 101 row(s)",
            "sqlite_next_page_not_visible",
        )
        click(database_panel.previous_button, root)
        require(database_panel.page == 0, "sqlite_previous_page_failed")
        click(find_button(database_panel.frame, "Reload", stage="sqlite_reload"), root,
              "sqlite_reload_button_unreachable")
        first_imported_row = database_panel.document.rows[0]
        first_page_children = database_panel.tree.get_children("")
        require(
            len(database_panel.document.rows) == 101
            and database_panel.page == 0
            and len(first_page_children) == 100
            and first_imported_row.label == "Imported record 1"
            and first_imported_row.kind == "jsonl"
            and first_imported_row.payload == '{"value":0}'
            and tuple(database_panel.tree.item(first_page_children[0], "values")) == (
                str(first_imported_row.id), "Imported record 1", "jsonl", '{"value":0}',
            )
            and database_panel.document.rows[-1].label == "Imported record 101"
            and database_panel.document.rows[-1].payload == '{"value":100}'
            and database_panel.page_var.get() == "Page 1/2 · 101 row(s)",
            "sqlite_reload_failed",
        )

        click(find_button(database_panel.frame, "Close tab", stage="sqlite_close_tab"), root,
              "sqlite_close_tab_button_unreachable")
        require(database_key not in panel.database_panels, "sqlite_tab_did_not_close")
        select_root(panel, root_a, root)
        require(panel.active_root == root_a, "sqlite_reopen_game_root_not_active")
        select_file(panel, root_a, database_path, root, "workspace_sqlite_reopen_row_missing_or_ambiguous")
        click(
            panel.action_buttons["Open selected database"], root,
            "sqlite_open_button_unreachable",
        )
        reopened = panel.database_panels.get(database_key)
        require(
            reopened is not None
            and len(reopened.document.rows) == 101
            and reopened.page == 0
            and len(reopened.tree.get_children("")) == 100
            and reopened.document.rows[0].label == "Imported record 1"
            and reopened.document.rows[0].kind == "jsonl"
            and reopened.document.rows[0].payload == '{"value":0}'
            and reopened.document.rows[-1].label == "Imported record 101"
            and reopened.document.rows[-1].payload == '{"value":100}'
            and reopened.page_var.get() == "Page 1/2 · 101 row(s)",
            "sqlite_reopen_did_not_restore_rows",
        )
        require(
            not (root_b / "training.sqlite3").exists()
            and not (root_b / "bulk.jsonl").exists(),
            "sqlite_data_crossed_game_roots",
        )

        select_root(panel, root_a, root)
        click(panel.action_buttons["Steps"], root, "steps_button_unreachable")
        visible_a = rows_in_steps_view(panel.step_views[game_a])
        require(
            any(row[1] == "save_text" and row[3] == "saved" for row in visible_a)
            and any(row[1] == "edit_draft" and row[3] == "draft" for row in visible_a),
            "json_draft_and_saved_steps_not_visible",
        )
        select_root(panel, root_b, root)
        click(panel.action_buttons["Steps"], root, "steps_button_unreachable")
        visible_b = rows_in_steps_view(panel.step_views[game_b])
        require(bool(visible_b), "second_game_steps_not_visible")
        require(
            all(step.game_id == game_b for step in history.for_game(game_b))
            and not any(step.action.startswith("database_") for step in history.for_game(game_b)),
            "steps_crossed_game_roots",
        )
        require(
            sum(step.action == "save_text" and step.scope == "saved"
                for step in history.for_game(game_a)) == 2,
            "failed_or_no_op_json_save_created_write_step",
        )
        require(
            not (
                dialogs.directories or dialogs.strings or dialogs.open_files
                or dialogs.confirmations or dialogs.unsaved_answers
            ),
            "dialog_answers_not_consumed",
        )

        # OpenAI-Codex_SourceCode03: verify an explicitly reconnected Unicode workspace session.
        panel.file_drop_target.detach()
        panel.shell.destroy()
        root.update_idletasks()
        original_drop_target = learning_workspace_ui.NativeFileDropTarget
        learning_workspace_ui.NativeFileDropTarget = NoNativeDropTarget
        try:
            panel = learning_workspace_ui.LearningWorkspacePanel(
                host, tk, ttk, dialogs, dialogs, dialogs,
                lambda _path: (_ for _ in ()).throw(
                    VerificationFailure("unexpected_learning_zip_callback")
                ),
            )
        finally:
            learning_workspace_ui.NativeFileDropTarget = original_drop_target
        pump(root, 50)
        require(panel.shell.winfo_viewable(), "fresh_workspace_panel_not_visible")

        add_root_title = "Select a local game or learning-data folder"
        dialogs.expect_directory(add_root_title, str(root_a))
        click(find_button(panel.path_entry.master, "Add game folder…", stage="workspace_reconnect_first_root"),
              root, "workspace_reconnect_first_root_button_unreachable")
        require(panel.active_root == root_a, "unicode_game_root_not_reconnected")
        dialogs.expect_directory(add_root_title, str(root_b))
        click(find_button(panel.path_entry.master, "Add game folder…", stage="workspace_reconnect_second_root"),
              root, "workspace_reconnect_second_root_button_unreachable")
        require(
            panel.active_root == root_b and len(panel.roots) == 2
            and learning_workspace_store.game_identity(root_a) == game_a
            and learning_workspace_store.game_identity(root_b) == game_b,
            "reconnected_game_roots_not_independent",
        )

        select_root(panel, root_a, root)
        select_file(panel, root_a, file_a, root, "workspace_reconnect_root_a_jsonl_row_missing_or_ambiguous")
        click(panel.action_buttons["Open selected"], root, "open_jsonl_button_unreachable")
        reopened_jsonl = panel.documents[panel._key(file_a)]
        require(
            reopened_jsonl["editor"].get("1.0", "end-1c") == first_text,
            "reconnected_jsonl_contents_not_restored",
        )
        select_file(panel, root_a, file_json, root, "workspace_reconnect_root_a_json_row_missing_or_ambiguous")
        click(panel.action_buttons["Open selected"], root, "open_json_button_unreachable")
        reopened_json = panel.documents[panel._key(file_json)]
        require(
            reopened_json["editor"].get("1.0", "end-1c") == profile_text,
            "reconnected_json_contents_not_restored",
        )

        select_root(panel, root_b, root)
        select_file(panel, root_b, file_b, root, "workspace_reconnect_root_b_jsonl_row_missing_or_ambiguous")
        click(panel.action_buttons["Open selected"], root, "open_other_game_jsonl_unreachable")
        reopened_other_game = panel.documents[panel._key(file_b)]
        require(
            reopened_other_game["editor"].get("1.0", "end-1c") == second_game_text,
            "other_game_jsonl_contents_changed_after_reconnect",
        )

        select_root(panel, root_a, root)
        select_file(panel, root_a, database_path, root, "workspace_reconnect_root_a_sqlite_row_missing_or_ambiguous")
        click(
            panel.action_buttons["Open selected database"], root,
            "reconnected_sqlite_open_button_unreachable",
        )
        reopened_database = panel.database_panels[database_key]
        require(
            len(reopened_database.document.rows) == 101
            and reopened_database.document.rows[0].label == "Imported record 1"
            and reopened_database.document.rows[0].payload == '{"value":0}'
            and reopened_database.document.rows[-1].label == "Imported record 101"
            and reopened_database.document.rows[-1].payload == '{"value":100}',
            "reconnected_sqlite_contents_not_restored",
        )
        files_before_pending_close = {
            path: path.read_bytes() for path in (database_path, file_a, file_json, file_b)
        }
        verify_sqlite_pending_app_close(
            root, panel, reopened_database, dialogs,
            unchanged=lambda: panel.step_history is None and all(
                path.read_bytes() == saved for path, saved in files_before_pending_close.items()
            ),
        )
        click(find_button(reopened_database.frame, "Close tab", stage="sqlite_reconnected_close_tab"), root,
              "sqlite_reconnected_close_tab_button_unreachable")
        require(
            panel.step_history is None,
            "opening_reconnected_workspace_created_a_step",
        )

        select_root(panel, root_a, root)
        select_file(panel, root_a, file_json, root, "workspace_reconnect_root_a_json_after_sqlite_close_row_missing_or_ambiguous")
        click(panel.action_buttons["Open selected"], root, "reconnected_json_reopen_button_unreachable")
        reopened_json = panel.documents[panel._key(file_json)]
        edited_profile_text = '{"profile":{"score":4,"note":"reopened"}}\n'
        reopened_json["editor"].delete("1.0", "end")
        reopened_json["editor"].insert("1.0", edited_profile_text)
        wait_until(
            root,
            lambda: panel.step_history is not None
            and bool(panel.step_history.for_game(game_a, scope="draft")),
            "reconnected_json_draft_step_missing",
        )
        click(panel.action_buttons["Save"], root, "reconnected_json_save_button_unreachable")
        require(
            file_json.read_bytes() == edited_profile_text.encode("utf-8"),
            "reconnected_json_edit_not_saved",
        )
        fresh_history = panel.step_history
        require(fresh_history is not None, "reconnected_workspace_history_missing_after_save")
        saved_reconnect_step_count = len(fresh_history.for_game(game_a))
        require(
            sum(
                step.action == "save_text" and step.scope == "saved"
                for step in fresh_history.for_game(game_a)
            ) == 1,
            "reconnected_json_save_step_missing",
        )
        click(panel.action_buttons["Close tab"], root, "reconnected_json_close_button_unreachable")
        select_root(panel, root_a, root)
        select_file(panel, root_a, file_json, root, "workspace_reconnect_root_a_saved_json_after_close_row_missing_or_ambiguous")
        click(panel.action_buttons["Open selected"], root, "saved_json_reopen_button_unreachable")
        reopened_json = panel.documents[panel._key(file_json)]
        require(
            reopened_json["editor"].get("1.0", "end-1c") == edited_profile_text
            and len(fresh_history.for_game(game_a)) == saved_reconnect_step_count,
            "saved_json_reopen_changed_contents_or_added_step",
        )
        require(
            file_a.read_bytes() == first_text.encode("utf-8")
            and file_b.read_bytes() == second_game_text.encode("utf-8")
            and not (root_b / "training.sqlite3").exists()
            and not (root_b / "bulk.jsonl").exists()
            and not (root_b / "profile.json").exists(),
            "reconnected_game_data_crossed_roots",
        )
        verify_folder_recovery(root, panel, dialogs, root_a, game_a, fresh_history)
        require(
            not (
                dialogs.directories or dialogs.strings or dialogs.open_files
                or dialogs.confirmations or dialogs.unsaved_answers
            ),
            "reconnect_dialog_answers_not_consumed",
        )
        if callback_errors:
            raise VerificationFailure("tk_callback_exception", callback_errors[0][1])
        dialogs.check_consumed()
        panel.file_drop_target.detach()
        panel.shell.destroy()
        root.update_idletasks()
        verify_workspace_zip_inspection(root, host, base)
        if callback_errors:
            raise VerificationFailure("tk_callback_exception", callback_errors[0][1])
    finally:
        try:
            if root is not None:
                root.destroy()
        finally:
            temporary.cleanup()


def main() -> int:
    try:
        if sys.platform == "linux":
            run_hosted_linux_workspace()
        else:
            runner_temp = verify_hosted_gate()
            run_hosted_ui_acceptance(runner_temp)
    except VerificationFailure as error:
        print(f"WORKSPACE_UI_FAIL:{error.marker}:line={error.line}", file=sys.stderr)
        return 1
    except Exception as error:
        traceback = error.__traceback__
        line = 0
        while traceback is not None:
            line = traceback.tb_lineno
            traceback = traceback.tb_next
        print(f"WORKSPACE_UI_FAIL:unexpected_error:line={line}", file=sys.stderr)
        return 1
    print("WORKSPACE_UI_CHECK:roots_isolated")
    print("WORKSPACE_UI_CHECK:json_and_jsonl_draft_and_saved_steps")
    print("WORKSPACE_UI_CHECK:sqlite_crud_cancel_failure_paging_reload")
    print("WORKSPACE_UI_CHECK:unicode_workspace_session_reopen_persistence")
    print("WORKSPACE_ZIP_INSPECT_OK synthetic=1 readonly=1")
    print("WORKSPACE_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode05
