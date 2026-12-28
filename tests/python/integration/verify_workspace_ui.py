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
def click(button, root, marker: str = "ui_button_unreachable", *, settle=True) -> None:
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
    if settle:
        pump(root)

# OpenAI-Codex_SourceCode01: keep the manual command's scan and publication under one Tk deadline.
def click_tree_refresh(root, panel, button, marker, *, on_wait=None):
    from _tkinter import ALL_EVENTS

    require(panel.tree_refresh_in_progress is False, "workspace_tree_refresh_not_idle")
    deadline = time.monotonic() + 3.0
    expired = False

    def expire():
        nonlocal expired
        expired = True

    watchdog = root.after(3000, expire)
    try:
        click(button, root, marker, settle=False)
        require(panel.tree_refresh_in_progress is True, "workspace_tree_refresh_not_accepted")
        while panel.tree_refresh_in_progress is True and not expired and time.monotonic() < deadline:
            if on_wait is not None:
                on_wait()
            root.tk.dooneevent(ALL_EVENTS)
        require(not expired and time.monotonic() < deadline
                and panel.tree_refresh_in_progress is False, "workspace_tree_refresh_timeout")
    finally:
        if not expired:
            root.after_cancel(watchdog)


def verify_workspace_tree_refresh(root, panel, game_root, matching, excluded):
    """Drive the real Apply button and prove Tk responds during a blocked scan."""
    from threading import Event, get_ident

    from shadowplayer_worker.app import learning_workspace_ui
    from shadowplayer_worker.app.display_language import text as translate

    if not panel.tree.winfo_viewable():
        click(panel._tree_view_button, root, "workspace_refresh_tree_unreachable", settle=False)
    tree = panel.tree
    apply = find_button(panel.search_entry.master.master, "Apply", stage="workspace_scan_apply")
    before = dict(panel.path_by_iid)
    expected = (game_root, matching, False)
    excluded_view = (game_root, excluded, False)
    matches = [iid for iid, view in before.items() if view == expected]
    require(len(matches) == 1 and excluded_view in before.values(), "workspace_apply_fixture_missing")
    before_roots = tree.get_children("")
    previous_focus = root.focus_get()
    original_query = panel.query_var.get()
    tree.selection_set(matches[0])
    tree.focus(matches[0])
    tree.see(matches[0])
    tree.focus_force()
    root.update()
    require(root.focus_get() is tree and bool(tree.bbox(matches[0])), "workspace_apply_initial_focus_missing")

    scan_entered, release_scan, heartbeat_seen, scan_finished = Event(), Event(), Event(), Event()
    tk_thread = get_ident()
    real_scan = learning_workspace_ui._scan_workspace_tree
    heartbeat_id = None

    def stalled_scan(*args, **kwargs):
        require(get_ident() != tk_thread and not scan_entered.is_set(), "workspace_apply_worker_invalid")
        scan_entered.set()
        try:
            require(release_scan.wait(2.0) and heartbeat_seen.is_set(), "workspace_apply_heartbeat_missing")
            return real_scan(*args, **kwargs)
        finally:
            scan_finished.set()

    def heartbeat():
        nonlocal heartbeat_id
        heartbeat_id = None
        if (panel.tree_refresh_in_progress is True and not scan_finished.is_set()
                and panel.path_by_iid == before and tree.get_children("") == before_roots
                and tree.selection() == (matches[0],) and tree.focus() == matches[0]
                and root.focus_get() is tree):
            heartbeat_seen.set()
        release_scan.set()

    def schedule_heartbeat():
        nonlocal heartbeat_id
        if scan_entered.is_set() and not release_scan.is_set() and heartbeat_id is None:
            heartbeat_id = root.after(0, heartbeat)

    def require_matching_selection():
        selected = tuple(panel.path_by_iid.get(iid) for iid in tree.selection())
        require(panel.active_root == game_root and selected == (expected,)
                and panel.path_by_iid.get(tree.focus()) == expected and root.focus_get() is tree,
                "workspace_apply_selection_or_focus_lost")

    panel.query_var.set(matching.name)
    try:
        with patch.object(learning_workspace_ui, "_scan_workspace_tree", new=stalled_scan):
            click_tree_refresh(root, panel, apply, "workspace_scan_apply_unreachable", on_wait=schedule_heartbeat)
    finally:
        release_scan.set()
        if heartbeat_id is not None:
            root.after_cancel(heartbeat_id)
    require(heartbeat_seen.is_set() and scan_finished.is_set(), "workspace_apply_heartbeat_missing")
    require(tuple(view for view in panel.path_by_iid.values() if not view[2]) == (expected,)
            and panel.status_var.get() == translate("Workspace refreshed."),
            "workspace_apply_filtered_tree_missing")
    require_matching_selection()

    # A root-specific read error is exercised separately. A failed scan or publication
    # must leave the already published, filtered tree and its selection usable.
    filtered_paths = dict(panel.path_by_iid)
    filtered_roots = tree.get_children("")
    panel.query_var.set(original_query)
    expected_failure = translate("Workspace refresh failed. Use Refresh to try again.")
    with patch.object(learning_workspace_ui, "_scan_workspace_tree",
                      side_effect=OSError("synthetic workspace scan failure")) as failed_scan:
        click_tree_refresh(root, panel, apply, "workspace_scan_failure_apply_unreachable")
        require(failed_scan.call_count == 1 and panel.status_var.get() == expected_failure,
                "workspace_full_scan_failure_not_reported")
    require(panel.path_by_iid == filtered_paths and tree.get_children("") == filtered_roots,
            "workspace_full_scan_failure_replaced_tree")
    require_matching_selection()

    real_insert = tree.insert
    inserts = 0

    def interrupt_publication(*args, **kwargs):
        nonlocal inserts
        inserts += 1
        if inserts == 2:
            raise OSError("synthetic workspace publication failure")
        return real_insert(*args, **kwargs)

    with patch.object(tree, "insert", new=interrupt_publication):
        click_tree_refresh(root, panel, apply, "workspace_publish_failure_apply_unreachable")
        require(inserts == 2 and panel.status_var.get() == expected_failure,
                "workspace_publication_failure_not_reported")
    require(panel.path_by_iid == filtered_paths and tree.get_children("") == filtered_roots,
            "workspace_publication_failure_replaced_tree")
    require_matching_selection()

    click_tree_refresh(root, panel, apply, "workspace_scan_clear_apply_unreachable")
    require(expected in panel.path_by_iid.values() and excluded_view in panel.path_by_iid.values(),
            "workspace_apply_clear_did_not_restore_files")
    require_matching_selection()
    root_iid = panel.root_iid_by_path[panel._key(game_root)]
    tree.selection_set(root_iid)
    tree.focus(root_iid)
    tree.event_generate("<<TreeviewSelect>>")
    if previous_focus is not None and previous_focus.winfo_viewable():
        previous_focus.focus_set()
    root.update()



# OpenAI-Codex_SourceCode04: exercise pointer-driven root changes and the panel's Escape bindings.
# OpenAI-Codex_SourceCode05: keep the controlled reader free of Tk objects and closures.
_workspace_analysis_probe = None


def _read_synthetic_workspace(root_path):
    from threading import get_ident

    state = _workspace_analysis_probe
    require(state is not None and get_ident() != state.ui_thread
            and root_path == state.root_path, "workspace_analysis_reader_invalid")
    state.calls.append(root_path)
    first = len(state.calls) == 1
    try:
        if first:
            state.entered.set()
            require(state.release.wait(2.0), "workspace_analysis_reader_release_timeout")
        else:
            require(state.release.is_set(), "workspace_analysis_reader_reentered")
        result = state.real_reader(root_path)
        state.results.append(result)
        return result
    finally:
        if first:
            state.finished.set()


# OpenAI-Codex_SourceCode05: the worker receives no Tk objects.
_workspace_tab_probe = None


def _scan_synthetic_tab(roots, options, **kwargs):
    from threading import get_ident

    probe = _workspace_tab_probe
    require(probe is not None, "workspace_tab_probe_missing")
    try:
        roots = tuple(roots)
        probe.calls.append(roots)
        require(get_ident() != probe.ui_thread and roots == (probe.target_root,)
                and len(probe.calls) == 1, "workspace_tab_worker_invalid")
        probe.entered.set()
        require(probe.release.wait(2.0), "workspace_tab_release_timeout")
        return probe.real_scan(roots, options, **kwargs)
    except Exception:
        probe.failed = True
        raise
    finally:
        probe.finished.set()


def verify_workspace_open_tab_switch(root, panel, documents, history, protected):
    """Check a real Current root tab transition while its synthetic scan is parked."""
    from threading import Event, get_ident
    from types import SimpleNamespace
    import tkinter as tk

    from shadowplayer_worker.app import learning_workspace_ui

    global _workspace_tab_probe
    first, second = documents
    initial_root, _, initial_state, _, _ = second
    target_root, _, target_state, _, _ = first
    protected_root, protected_path, protected_state, protected_game, draft_text, saved_text = protected
    deadline = time.monotonic() + 3.0

    def await_tk(predicate, marker):
        done = tk.BooleanVar(master=root, value=False)
        timer = failure = None

        def poll():
            nonlocal timer, failure
            timer = None
            try:
                require(time.monotonic() < deadline, marker)
                if predicate():
                    done.set(True)
                else:
                    timer = root.after(25, poll)
            except Exception as error:
                failure = error
                done.set(True)

        def on_destroy(event):
            if event.widget is root:
                done.set(True)

        binding = root.bind("<Destroy>", on_destroy, add="+")
        timer = root.after(0, poll)
        try:
            root.wait_variable(done)
        finally:
            try:
                if timer is not None:
                    root.after_cancel(timer)
                root.unbind("<Destroy>", binding)
            except tk.TclError:
                pass
            poll = done = None
        require(root.winfo_exists(), "workspace_tab_root_destroyed")
        if failure is not None:
            raise failure

    def selected(document):
        game_root, _path, state, _game, _text = document
        return (panel._current_state() is state and panel.editor_tabs.select() == state["tab"]
                and panel.active_root == game_root and not panel.tree_refresh_in_progress)

    # OpenAI-Codex_SourceCode05: the current filter must expose both JSON and JSONL files.
    require(_workspace_tab_probe is None and panel._tree_scan_options() == ("", "all", "name", "Current root")
            and not panel.selection_mode_var.get() and selected(second) and root.grab_current() is None,
            "workspace_tab_fixture_not_ready")
    require(protected_root == target_root and protected_state is not target_state
            and protected_state["tab"] in panel.editor_tabs.tabs()
            and panel.documents.get(panel._key(protected_path)) is protected_state
            and protected_state["document"].root == protected_root
            and protected_state["document"].path == protected_path
            and panel._is_dirty(protected_state) and panel._editor_text(protected_state) == draft_text
            and protected_path.read_bytes() == saved_text.encode("utf-8"),
            "workspace_tab_dirty_fixture_missing")
    for game_root, path, state, _game, text in documents:
        require(panel.documents.get(panel._key(path)) is state and state["tab"] in panel.editor_tabs.tabs()
                and state["document"].root == game_root and state["document"].path == path
                and not panel._is_dirty(state) and panel._editor_text(state) == text
                and path.read_bytes() == text.encode("utf-8"), "workspace_tab_document_not_clean")

    def snapshot():
        tracked = tuple((_game_root, path, state, game) for _game_root, path, state, game, _text in documents)
        tracked += ((protected_root, protected_path, protected_state, protected_game),)
        return tuple(
            (id(panel.documents.get(panel._key(path))), id(state), id(state["document"]),
             panel._editor_text(state), panel._is_dirty(state), path.read_bytes(), tuple(history.for_game(game)))
            for _game_root, path, state, game in tracked
        )

    before = snapshot()
    old_paths = panel.path_by_iid
    old_selection, old_focus = panel.tree.selection(), panel.tree.focus()
    probe = SimpleNamespace(
        ui_thread=get_ident(), target_root=target_root, real_scan=learning_workspace_ui._scan_workspace_tree,
        entered=Event(), release=Event(), finished=Event(), calls=[], failed=False,
    )
    pulses = []
    pulse_timer = None
    pulse_done = Event()
    pulse_failed = False

    def pulse():
        nonlocal pulse_timer, pulse_failed
        pulse_timer = None
        try:
            pulses.append(
                panel._current_state() is initial_state and panel.active_root == initial_root
                and panel.editor_tabs.select() == initial_state["tab"]
                and panel.path_by_iid is old_paths and panel.tree.selection() == old_selection
                and panel.tree.focus() == old_focus and root.grab_current() is None
                and not probe.finished.is_set() and not probe.release.is_set() and snapshot() == before
            )
            if len(pulses) == 2:
                pulse_done.set()
            else:
                pulse_timer = root.after(25, pulse)
        except Exception:
            pulse_failed = True
            pulse_done.set()

    def committed(document):
        game_root, path, _state, _game, _text = document
        return selected(document) and panel._selected_view() == (game_root, path, False)

    completed = False
    _workspace_tab_probe = probe
    try:
        with patch.object(learning_workspace_ui, "_scan_workspace_tree", new=_scan_synthetic_tab):
            panel.editor_tabs.select(target_state["tab"])
            await_tk(lambda: probe.entered.is_set() or probe.failed, "workspace_tab_worker_not_started")
            require(probe.entered.is_set() and not probe.failed, "workspace_tab_worker_invalid")
            pulse_timer = root.after(0, pulse)
            try:
                await_tk(pulse_done.is_set, "workspace_tab_heartbeat_timeout")
                require(not pulse_failed and pulses == [True, True] and snapshot() == before
                        and probe.calls == [(target_root,)], "workspace_tab_pending_changed")
            finally:
                if pulse_timer is not None:
                    root.after_cancel(pulse_timer)
                    pulse_timer = None
                probe.release.set()
            await_tk(lambda: probe.finished.is_set() and committed(first), "workspace_tab_commit_timeout")
            require(not probe.failed and probe.calls == [(target_root,)] and snapshot() == before,
                    "workspace_tab_commit_changed_data")

        panel.editor_tabs.select(initial_state["tab"])
        await_tk(lambda: committed(second), "workspace_tab_return_timeout")
        require(snapshot() == before and panel.scope_var.get() == "Current root"
                and root.grab_current() is None, "workspace_tab_return_changed_data")
        completed = True
    finally:
        probe.release.set()
        try:
            if pulse_timer is not None:
                root.after_cancel(pulse_timer)
            if not completed and root.winfo_exists() and time.monotonic() < deadline:
                await_tk(lambda: (not probe.entered.is_set() or probe.finished.is_set())
                         and not panel.tree_refresh_in_progress, "workspace_tab_cleanup_timeout")
                if not selected(second) and initial_state["tab"] in panel.editor_tabs.tabs():
                    panel.editor_tabs.select(initial_state["tab"])
                    await_tk(lambda: selected(second), "workspace_tab_cleanup_restore_timeout")
        finally:
            _workspace_tab_probe = None


def verify_workspace_responsive_analysis(root, panel, root_path, other_root, file_path, state, history, game_id):
    """Exercise the real workspace button with a parked read and a later successful read."""
    from threading import Event, get_ident
    from types import SimpleNamespace
    import tkinter as tk

    from shadowplayer_worker.app import display_language, learning_read_ui, learning_workspace_ui

    global _workspace_analysis_probe
    workspace = learning_workspace_ui.workspace
    require(_workspace_analysis_probe is None and not learning_read_ui.read_in_progress()
            and panel.active_root == root_path and panel._is_dirty(state),
            "workspace_analysis_fixture_not_ready")
    draft = panel._editor_text(state)
    saved = file_path.read_bytes()
    entries = tuple(sorted(root_path.iterdir()))
    steps = tuple(history.for_game(game_id))
    probe = SimpleNamespace(
        ui_thread=get_ident(), root_path=root_path, real_reader=workspace.summarize_workspace,
        entered=Event(), release=Event(), finished=Event(), calls=[], results=[],
    )

    def unchanged():
        require(panel.documents.get(panel._key(file_path)) is state and panel._is_dirty(state)
                and panel._editor_text(state) == draft and file_path.read_bytes() == saved
                and tuple(sorted(root_path.iterdir())) == entries and tuple(history.for_game(game_id)) == steps,
                "workspace_analysis_changed_draft_or_files")

    def require_visible(widget, marker):
        require(widget.winfo_exists() and widget.winfo_viewable(), marker)
        top = widget.winfo_toplevel()
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        right, bottom = x + widget.winfo_width(), y + widget.winfo_height()
        require(right > x and bottom > y and top is root, marker)
        ancestor = widget.master
        while ancestor is not None:
            left, upper = ancestor.winfo_rootx(), ancestor.winfo_rooty()
            require(ancestor.winfo_viewable() and x >= left and y >= upper
                    and right <= left + ancestor.winfo_width()
                    and bottom <= upper + ancestor.winfo_height(), marker)
            if ancestor is top:
                return
            ancestor = ancestor.master
        raise VerificationFailure(marker)

    def await_tk(predicate, marker):
        # Poll through Tk so the test never blocks the UI thread or sleeps.
        done = tk.BooleanVar(master=root, value=False)
        deadline = time.monotonic() + 3.0
        pending = None
        failure = None

        def poll():
            nonlocal pending, failure
            pending = None
            try:
                if predicate():
                    done.set(True)
                elif time.monotonic() >= deadline:
                    failure = VerificationFailure(marker)
                    done.set(True)
                else:
                    pending = root.after(25, poll)
            except Exception as error:
                failure = error
                done.set(True)

        pending = root.after(0, poll)
        try:
            root.wait_variable(done)
        finally:
            try:
                if pending is not None:
                    root.after_cancel(pending)
            finally:
                # OpenAI-Codex_SourceCode03: release Tcl state on the Tk thread.
                poll = None
                done = None
        if failure is not None:
            raise failure

    def select_synthetic_root(path):
        iid = panel.root_iid_by_path.get(panel._key(path))
        require(iid is not None, "workspace_analysis_root_missing")
        panel.tree.selection_set(iid)
        panel.tree.event_generate("<<TreeviewSelect>>", when="tail")
        await_tk(lambda: panel.active_root == path and not panel.tree_refresh_in_progress,
                 "workspace_analysis_root_switch_timeout")
        require(panel.active_root == path, "workspace_analysis_root_switch_failed")

    was_open = panel._more_actions_open
    pending = None
    failure = None
    phase = "progress"
    progress_strip = progress_cancel = None
    heartbeat = Event()
    try:
        if not was_open:
            click(panel._more_actions_button, root, "workspace_analysis_more_unreachable", settle=False)
        button = panel.action_buttons["Analyze data"]
        learning_workspace_ui._reveal_workspace_control(button)
        root.update_idletasks()
        root.update()
        require_visible(button, "workspace_analysis_button_unreachable")
        require(button.instate(("!disabled",)), "workspace_analysis_button_disabled")
        button.focus_force()
        await_tk(lambda: root.focus_get() is button, "workspace_analysis_button_focus_missing")

        deadline = time.monotonic() + 3.0

        def drive():
            nonlocal pending, failure, phase, progress_strip, progress_cancel
            pending = None
            try:
                require(time.monotonic() < deadline, "workspace_analysis_progress_timeout")
                require(not probe.finished.is_set() and not probe.release.is_set(),
                        "workspace_analysis_reader_released_early")
                if probe.entered.is_set() and phase == "progress":
                    phase = "heartbeat"
                    root.after(0, heartbeat.set)
                elif phase == "heartbeat" and heartbeat.is_set():
                    caption = display_language.text("Analyzing workspace…")
                    # The status label may share this text. Progress is a direct root strip.
                    strips = [
                        child for child in root.winfo_children()
                        if child.winfo_class() == "TFrame" and child.winfo_viewable()
                        and any(label.winfo_class() == "TLabel" and label.winfo_viewable()
                                and label.cget("text") == caption for label in child.winfo_children())
                    ]
                    require(len(strips) <= 1, "workspace_analysis_ambiguous_progress")
                    if strips:
                        progress_strip = strips[0]
                        labels = [
                            label for label in progress_strip.winfo_children()
                            if label.winfo_class() == "TLabel" and label.winfo_viewable()
                            and label.cget("text") == caption
                        ]
                        require(len(labels) == 1 and progress_strip.master is root,
                                "workspace_analysis_ambiguous_progress")
                        progress_cancel = find_button(
                            progress_strip, display_language.text("Cancel"), stage="workspace_analysis_cancel",
                        )
                        require(progress_cancel.master is progress_strip, "workspace_analysis_cancel_owner")
                        require_visible(labels[0], "workspace_analysis_caption_clipped")
                        require_visible(progress_cancel, "workspace_analysis_cancel_clipped")
                        require(progress_cancel.instate(("!disabled",)) and button.winfo_viewable()
                                and learning_read_ui.read_in_progress(),
                                "workspace_analysis_progress_controls_invalid")
                        progress_cancel.focus_set()
                        phase = "focus"
                        pending = root.after(25, drive)
                        return
                elif phase == "focus":
                    require(progress_strip is not None and progress_cancel is not None
                            and progress_strip.winfo_exists() and progress_strip.winfo_viewable()
                            and progress_strip.master is root and progress_cancel.master is progress_strip,
                            "workspace_analysis_cancel_owner")
                    cancel = find_button(progress_strip, display_language.text("Cancel"),
                                         stage="workspace_analysis_cancel")
                    require(cancel is progress_cancel, "workspace_analysis_cancel_owner")
                    require_visible(cancel, "workspace_analysis_cancel_clipped")
                    if root.focus_get() is cancel:
                        require(heartbeat.is_set() and probe.calls == [root_path]
                                and learning_read_ui.read_in_progress(), "workspace_analysis_heartbeat_missing")
                        phase = "escaped"
                        cancel.event_generate("<KeyPress-Escape>", when="tail")
                        return
                pending = root.after(25, drive)
            except Exception as error:
                failure = error
                probe.release.set()

        _workspace_analysis_probe = probe
        with patch.object(workspace, "summarize_workspace", new=_read_synthetic_workspace):
            try:
                pending = root.after(0, drive)
                button.invoke()
                if failure is not None:
                    raise failure
                require(phase == "escaped" and heartbeat.is_set() and probe.entered.is_set()
                        and not probe.finished.is_set() and learning_read_ui.read_in_progress(),
                        "workspace_analysis_cancel_did_not_hold_slot")
                require(panel.status_var.get() == display_language.text("Workspace analysis cancelled."),
                        "workspace_analysis_cancel_status_missing")
                # A second request must not start another reader while the first still owns the slot.
                panel.analyze_workspace()
                require(probe.calls == [root_path] and learning_read_ui.read_in_progress()
                        and panel.status_var.get() == display_language.text(
                            "A workspace read is already in progress. Try again when it finishes."),
                        "workspace_analysis_busy_reentry")
                unchanged()
                select_synthetic_root(other_root)
                unchanged()
                current_details, current_status = panel.details_var.get(), panel.status_var.get()
                probe.release.set()
                await_tk(lambda: probe.finished.is_set() and not learning_read_ui.read_in_progress(),
                         "workspace_analysis_slot_not_released")
                # Allow the existing 25 ms poll cadence to pass without blocking Tk.
                settled = Event()
                settle_timer = root.after(50, settled.set)
                try:
                    await_tk(settled.is_set, "workspace_analysis_late_poll_timeout")
                finally:
                    root.after_cancel(settle_timer)
                require(panel.active_root == other_root and panel.details_var.get() == current_details
                        and panel.status_var.get() == current_status and len(probe.results) == 1,
                        "workspace_analysis_late_result_published")
                unchanged()
                select_synthetic_root(root_path)
                learning_workspace_ui._reveal_workspace_control(button)
                root.update_idletasks()
                require_visible(button, "workspace_analysis_retry_button_unreachable")
                require(button.instate(("!disabled",)), "workspace_analysis_retry_button_disabled")
                button.focus_set()
                await_tk(lambda: root.focus_get() is button, "workspace_analysis_retry_focus_missing")
                button.invoke()
                require(probe.calls == [root_path, root_path] and len(probe.results) == 2
                        and not learning_read_ui.read_in_progress(), "workspace_analysis_retry_incomplete")
                result = probe.results[1]
                expected = learning_workspace_ui._workspace_message((
                    "Learning data: {0} files · {1} bytes scanned",
                    result["files_scanned"], f"{result['bytes_scanned']:,}",
                ))
                require(expected in panel.details_var.get() and panel.status_var.get()
                        == "Read-only workspace statistics calculated; files and model state were not changed.",
                        "workspace_analysis_result_not_visible")
                unchanged()
            finally:
                probe.release.set()
                try:
                    if pending is not None:
                        root.after_cancel(pending)
                    await_tk(lambda: not learning_read_ui.read_in_progress(), "workspace_analysis_cleanup_timeout")
                finally:
                    # The rescheduling callback closes over itself and the workspace.
                    drive = None
                    failure = None
    finally:
        _workspace_analysis_probe = None
        if not was_open and panel._more_actions_open:
            click(panel._more_actions_button, root, "workspace_analysis_more_restore_failed", settle=False)


def verify_workspace_root_switch(root, panel, old_root, new_root, file_path, state, history, game_id):
    from threading import Event, get_ident

    from shadowplayer_worker.app import learning_workspace_ui

    tree = panel.tree
    editor = state["editor"]
    old_view = (old_root, file_path, False)
    draft = panel._editor_text(state)
    saved = file_path.read_bytes()
    steps = tuple(history.for_game(game_id))
    previous_focus = root.focus_get()
    previous_pane = panel._visible_pane
    previous_selection = tuple(panel.path_by_iid[iid] for iid in tree.selection() if iid in panel.path_by_iid)
    previous_row_focus = panel.path_by_iid.get(tree.focus())
    tk_thread = get_ident()
    real_scan = learning_workspace_ui._scan_workspace_tree
    require(panel.scope_var.get() == "Current root" and panel.active_root == old_root
            and panel._is_dirty(state), "workspace_root_switch_draft_fixture_missing")

    def reveal_tree():
        if not tree.winfo_viewable():
            click(panel._tree_view_button, root, "workspace_root_switch_tree_unreachable")

    def click_other_root():
        iid = panel.root_iid_by_path[panel._key(new_root)]
        tree.see(iid)
        root.update_idletasks()
        bounds = tree.bbox(iid, "#0")
        require(bool(bounds), "workspace_root_switch_target_not_visible")
        x, y, width, height = bounds
        point = {"x": x + width // 2, "y": y + height // 2}
        require(tree.identify_row(point["y"]) == iid, "workspace_root_switch_target_mismatch")
        tree.event_generate("<ButtonPress-1>", when="tail", **point)
        tree.event_generate("<ButtonRelease-1>", when="tail", **point)

    def require_draft_unchanged():
        require(panel.documents.get(panel._key(file_path)) is state and panel._is_dirty(state)
                and panel._editor_text(state) == draft and file_path.read_bytes() == saved
                and tuple(history.for_game(game_id)) == steps, "workspace_root_switch_changed_draft")

    def attempt(escape_from):
        reveal_tree()
        old_rows_by_path = {view: iid for iid, view in panel.path_by_iid.items()}
        require(old_view in old_rows_by_path, "workspace_root_switch_old_file_missing")
        old_iid = old_rows_by_path[old_view]
        tree.focus(old_iid)
        select_file(panel, old_root, file_path, root, "workspace_root_switch_old_file_missing")
        selected = tree.selection()
        tree.focus_force()
        wait_until(root, lambda: root.focus_get() is tree, "workspace_root_switch_focus_missing")
        old_paths = dict(panel.path_by_iid)
        old_rows = tree.get_children("")
        target_before = panel.root_iid_by_path[panel._key(new_root)]
        cancel_from_editor_pane = escape_from is editor and not editor.winfo_viewable()
        if cancel_from_editor_pane:
            # Narrow mode has separate panes. Start a manual refresh from the visible editor.
            click(panel._editor_view_button, root, "workspace_root_switch_editor_unreachable")
            refresh = find_button(panel.path_entry.master, "Refresh", stage="workspace_cancel_editor")
        expected_root = old_root if cancel_from_editor_pane else new_root
        previous_status = panel.status_var.get()
        entered, release, finished, heartbeat = Event(), Event(), Event(), Event()
        scans = []
        deadline = time.monotonic() + 3.0
        pulse = None

        def await_condition(predicate, marker):
            wait_until(root, predicate, marker, timeout=max(0.0, deadline - time.monotonic()))
            require(time.monotonic() < deadline, marker)

        def stalled_scan(roots, *args, **kwargs):
            scans.append(tuple(roots))
            require(get_ident() != tk_thread and tuple(roots) == (expected_root,),
                    "workspace_root_switch_worker_invalid")
            entered.set()
            try:
                require(release.wait(2.0), "workspace_root_switch_heartbeat_timeout")
                return real_scan(roots, *args, **kwargs)
            finally:
                finished.set()

        def require_old_tree():
            require(panel.active_root == old_root and panel.path_by_iid == old_paths
                    and tree.get_children("") == old_rows, "workspace_root_switch_published_early")

        try:
            with patch.object(learning_workspace_ui, "_scan_workspace_tree", new=stalled_scan):
                if cancel_from_editor_pane:
                    click(refresh, root, "workspace_cancel_editor_refresh_unreachable", settle=False)
                else:
                    click_other_root()
                await_condition(lambda: panel.tree_refresh_in_progress is True and entered.is_set(),
                                "workspace_root_switch_not_accepted")
                pulse = root.after(0, heartbeat.set)
                await_condition(heartbeat.is_set, "workspace_root_switch_heartbeat_missing")
                require(not finished.is_set(), "workspace_root_switch_worker_not_parked")
                require_old_tree()
                pending_status = panel.status_var.get()
                require(pending_status != previous_status, "workspace_root_switch_status_missing")

                if escape_from is not None:
                    if escape_from is tree:
                        click_other_root()
                        root.update()
                        require(scans == [(expected_root,)], "workspace_root_switch_started_twice")
                    learning_workspace_ui._reveal_workspace_control(escape_from)
                    require(escape_from.winfo_viewable(), "workspace_root_switch_escape_target_hidden")
                    escape_from.focus_force()
                    await_condition(lambda: root.focus_get() is escape_from,
                                    "workspace_root_switch_escape_target_not_focused")
                    require(not finished.is_set() and root.grab_current() is None
                            and panel.status_var.get() == pending_status,
                            "workspace_root_switch_escape_not_ready")
                    escape_from.event_generate("<KeyPress-Escape>", when="tail")
                    await_condition(lambda: panel.status_var.get() == previous_status,
                                    "workspace_root_switch_escape_not_dispatched")
                    require(panel.tree_refresh_in_progress is True, "workspace_root_switch_released_worker_early")
                    require_old_tree()

                release.set()
                await_condition(lambda: panel.tree_refresh_in_progress is False and finished.is_set(),
                                "workspace_root_switch_worker_not_released")
                require(scans == [(expected_root,)], "workspace_root_switch_started_twice")
        finally:
            release.set()
            if pulse is not None and not heartbeat.is_set():
                root.after_cancel(pulse)

        require_draft_unchanged()
        if escape_from is not None:
            require(panel.active_root == old_root and panel.path_by_iid == old_paths
                    and tree.get_children("") == old_rows and tree.selection() == selected
                    and tree.focus() == old_iid, "workspace_root_switch_escape_published_late")
        else:
            target_after = panel.root_iid_by_path[panel._key(new_root)]
            require(panel.active_root == new_root and target_after != target_before
                    and panel.path_by_iid.get(target_after) == (new_root, new_root, True)
                    and old_view not in panel.path_by_iid.values() and tree.selection() == (target_after,)
                    and tree.focus() == target_after, "workspace_root_switch_target_not_published")

    for widget in (panel.search_entry, tree, panel.filter_box, editor):
        attempt(widget)
    attempt(None)
    reveal_tree()
    select_root(panel, old_root, root)
    restored_rows = {view: iid for iid, view in panel.path_by_iid.items()}
    tree.selection_set(*(restored_rows[view] for view in previous_selection))
    tree.focus(restored_rows.get(previous_row_focus, ""))
    root.update()
    require_draft_unchanged()
    if panel._narrow_layout and previous_pane == "editor":
        click(panel._editor_view_button, root, "workspace_root_switch_editor_unreachable")
    if previous_focus is not None and previous_focus.winfo_viewable():
        previous_focus.focus_set()
        root.update_idletasks()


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
    second_iid = panel.root_iid_by_path[panel._key(second_root)]
    require(tree.winfo_viewable() and tree.focus() == second_iid and bool(tree.bbox(second_iid))
            and tree.selection() == (second_iid,), "workspace_new_root_item_focus_missing")
    tree.focus_force()
    wait_until(root, lambda: root.focus_get() is tree, "workspace_tree_keyboard_focus_missing")
    tree.event_generate("<KeyPress-Up>", when="tail")

    def first_root_selected():
        first_iid = panel.root_iid_by_path.get(panel._key(first_root))
        return (not panel.tree_refresh_in_progress and panel.active_root == first_root
                and first_iid is not None and tree.focus() == first_iid and tree.selection() == (first_iid,))

    wait_until(root, first_root_selected, "workspace_tree_keyboard_up_failed")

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

def verify_loaded_profile_editor_keyboard(root, panel, path, expected_text) -> None:
    # OpenAI-Codex_SourceCode05: exercise the reopened synthetic profile before its first edit.
    state = panel.documents[panel._key(path)]
    editor = state["editor"]
    selection = panel.tree.selection()
    editor_tabs = panel.editor_tabs.tabs()
    selected_tab = panel.editor_tabs.select()
    active_root = panel.active_root
    document = state["document"]
    draft_text, draft_timer = state["draft_step_before"], state["draft_step_after_id"]
    window_system = root.tk.call("tk", "windowingsystem")
    require((sys.platform, window_system) in (("linux", "x11"), ("win32", "win32")),
            "workspace_editor_window_system_unexpected")
    history = panel.step_history
    require(history is None and panel._current_state() is state
            and editor.winfo_toplevel() is root and editor.winfo_viewable()
            and str(editor.cget("state")) == "normal"
            and not panel._is_dirty(state) and panel._editor_text(state) == expected_text
            and bool(expected_text) and not editor.tag_ranges("sel")
            and root.grab_current() is None and panel._editor_context_menu_widget is None,
            "workspace_editor_loaded_profile_invalid")

    deadline = time.monotonic() + 3.0

    def await_condition(predicate, marker):
        wait_until(root, predicate, marker, timeout=max(0.0, deadline - time.monotonic()))

    def focus_editor():
        editor.focus_set()
        await_condition(lambda: root.focus_get() is editor, "workspace_editor_focus_missing")

    def require_clean_editor(marker):
        require(panel._current_state() is state and panel.editor_tabs.tabs() == editor_tabs
                and panel.editor_tabs.select() == selected_tab and panel.active_root == active_root
                and state["document"] is document and not panel.import_in_progress
                and state["draft_step_before"] == draft_text
                and state["draft_step_after_id"] is draft_timer
                and panel.tree.selection() == selection and panel.step_history is history
                and str(editor.cget("state")) == "normal" and not editor.tag_ranges("sel")
                and panel._editor_text(state) == expected_text and not panel._is_dirty(state),
                marker)

    focus_editor()
    require(not int(editor.tk.call(str(editor), "edit", "canundo")),
            "workspace_editor_initial_undo_stack_not_empty")
    editor.event_generate("<Control-KeyPress-z>", when="tail")
    root.update()
    require(root.focus_get() is editor, "workspace_editor_initial_undo_moved_focus")
    require_clean_editor("workspace_editor_initial_undo_changed_profile")

    reverse_key = "ISO_Left_Tab" if window_system == "x11" else "Tab"
    changed_tabs = []
    tab_binding = panel.editor_tabs.bind(
        "<<NotebookTabChanged>>", lambda _event: changed_tabs.append(True), add="+",
    )
    try:
        for target, sequence, modifiers, marker in (
            (editor.tk_focusNext(), "<KeyPress-Tab>", 0x4, "workspace_editor_ctrl_tab_failed"),
            (editor.tk_focusPrev(), f"<KeyPress-{reverse_key}>", 0x5,
             "workspace_editor_ctrl_shift_tab_failed"),
        ):
            focus_editor()
            require(target is not None and target is not editor and target.winfo_viewable()
                    and target.winfo_toplevel() is root, "workspace_editor_tab_neighbor_invalid")
            editor.event_generate(sequence, state=modifiers, when="tail")
            await_condition(lambda: root.focus_get() is target, marker)
            require(not changed_tabs, "workspace_editor_ctrl_tab_switched_notebook")
            require_clean_editor("workspace_editor_tab_changed_profile")
    finally:
        panel.editor_tabs.unbind("<<NotebookTabChanged>>", tab_binding)

    focus_editor()
    menu = None
    callback_names = ()

    def inspect_editor_menu(candidate):
        require(isinstance(candidate, panel.tk.Menu) and candidate.master.winfo_toplevel() is root
                and panel._editor_context_menu_widget is candidate,
                "workspace_editor_keyboard_menu_wrong_owner")
        last_entry = candidate.index("end")
        require(last_entry is not None, "workspace_editor_keyboard_menu_empty")
        commands = {
            str(candidate.entrycget(index, "label")): index
            for index in range(last_entry + 1)
            if candidate.type(index) == "command"
        }
        require(set(commands) == {"Undo", "Redo", "Cut", "Copy", "Paste", "Select all"}
                and all(str(candidate.entrycget(commands[name], "state")) == "disabled"
                        for name in ("Undo", "Redo", "Cut", "Copy")),
                "workspace_editor_keyboard_menu_commands_invalid")
        require_clean_editor("workspace_editor_menu_changed_profile")
        return tuple(candidate._tclCommands or ())

    def menu_posted():
        active = panel._editor_context_menu_widget
        return active is not None and active.winfo_exists() and active.winfo_ismapped()

    def menu_dismissed():
        return (panel._editor_context_menu_widget is None and not menu.winfo_exists()
                and root.focus_get() is editor and root.grab_current() is None)

    try:
        if window_system == "win32":
            # Native tracking is modal. Substitute its no-command return for this editor only.
            from types import SimpleNamespace

            menu_type = panel.tk.Menu
            actual_bind = menu_type.bind
            unmap_callbacks = {}

            def remember_unmap(candidate, sequence=None, func=None, add=None):
                if sequence == "<Unmap>" and callable(func):
                    unmap_callbacks.setdefault(candidate, []).append(func)
                return actual_bind(candidate, sequence, func, add)

            def return_from_native_popup(candidate, *_args, **_kwargs):
                nonlocal menu, callback_names
                require(menu is None and candidate.winfo_exists() and not candidate.winfo_ismapped(),
                        "workspace_editor_native_popup_sequence_invalid")
                menu = candidate
                callback_names = inspect_editor_menu(menu)
                require(root.focus_get() in (editor, menu) and root.grab_current() in (None, menu),
                        "workspace_editor_keyboard_menu_focus_invalid")
                for callback in unmap_callbacks.get(menu, ()):
                    callback(SimpleNamespace(widget=menu))

            with (
                patch.object(menu_type, "bind", new=remember_unmap),
                patch.object(menu_type, "tk_popup", new=return_from_native_popup),
            ):
                editor.event_generate("<Shift-KeyPress-F10>", when="tail")
                await_condition(lambda: menu is not None, "workspace_editor_native_popup_not_called")
                await_condition(menu_dismissed, "workspace_editor_native_menu_focus_not_restored")
        else:
            editor.event_generate("<Shift-KeyPress-F10>", when="tail")
            await_condition(menu_posted, "workspace_editor_keyboard_menu_not_posted")
            menu = panel._editor_context_menu_widget
            callback_names = inspect_editor_menu(menu)
            focused = root.focus_get()
            require(focused in (editor, menu), "workspace_editor_keyboard_menu_focus_invalid")
            focused.event_generate("<KeyPress-Escape>", when="tail")
            await_condition(menu_dismissed, "workspace_editor_menu_escape_did_not_restore_focus")
        require(not any(menu.tk.call("info", "commands", name)
                        for name in (str(menu), *callback_names)),
                "workspace_editor_menu_leaked_commands")
        require_clean_editor("workspace_editor_menu_dismissal_changed_profile")
        require(path.read_bytes() == expected_text.encode("utf-8"),
                "workspace_editor_keyboard_changed_profile_file")
    finally:
        active = panel._editor_context_menu_widget
        if (isinstance(active, panel.tk.Menu) and active.winfo_exists()
                and active.master.winfo_toplevel() is root):
            if active.winfo_ismapped():
                active.tk.call("tk::MenuUnpost", str(active))
            active.destroy()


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
# OpenAI-Codex_SourceCode05: inspect only the synthetic workspace's existing tabs.
def snapshot_workspace_tab(panel, tab):
    notebook = panel.editor_tabs
    tabs = notebook.tabs()
    require(tab in tabs, "workspace_lifetime_tab_missing")
    return {
        "tab": tab,
        "widgets": tuple(walk_widgets(notebook.nametowidget(tab))),
        "other_tabs": tuple(item for item in tabs if item != tab),
        "documents": {
            key: (state, state["document"], panel._editor_text(state), panel._is_dirty(state))
            for key, state in panel.documents.items() if state["tab"] != tab
        },
        "databases": {key: view for key, view in panel.database_panels.items() if view.tab != tab},
        "steps": {key: view for key, view in panel.step_views.items() if view.tab != tab},
    }


def require_workspace_tab_released(panel, snapshot):
    notebook = panel.editor_tabs
    require(all(not widget.winfo_exists() for widget in snapshot["widgets"]),
            "workspace_lifetime_widgets_survived")
    tabs = notebook.tabs()
    if snapshot["other_tabs"]:
        require(tabs == snapshot["other_tabs"], "workspace_lifetime_other_tabs_changed")
    else:
        require(len(tabs) == 1 and tabs[0] == panel.empty_tab_id
                and tabs[0] != snapshot["tab"], "workspace_lifetime_empty_tab_missing")
    require({str(child) for child in notebook.winfo_children()} == set(tabs),
            "workspace_lifetime_hidden_tabs_remain")
    require(set(panel.documents) == set(snapshot["documents"])
            and set(panel.database_panels) == set(snapshot["databases"])
            and set(panel.step_views) == set(snapshot["steps"]), "workspace_lifetime_owners_changed")
    for key, (state, document, text, dirty) in snapshot["documents"].items():
        require(panel.documents[key] is state and state["document"] is document
                and panel._editor_text(state) == text and panel._is_dirty(state) == dirty,
                "workspace_lifetime_other_draft_changed")
    require(all(panel.database_panels[key] is view for key, view in snapshot["databases"].items())
            and all(panel.step_views[key] is view for key, view in snapshot["steps"].items()),
            "workspace_lifetime_other_views_changed")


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


# OpenAI-Codex_SourceCode04: verify displayed labels against each original Step by its row ID.
def require_step_labels(view, history, game_id, expected, marker) -> None:
    rows = {
        iid: view.tree.item(iid, "values") for iid in view.tree.get_children("")
    }
    steps = tuple(history.for_game(game_id))
    for action, (scope, action_label, scope_label) in expected.items():
        matching = tuple(step for step in steps if step.action == action)
        require(bool(matching), marker)
        for step in matching:
            row = rows.get(str(step.number))
            require(step.scope == scope and row is not None
                    and row[1] == action_label and row[3] == scope_label, marker)


# OpenAI-Codex_SourceCode04: exercise the installed root language controller on an open Steps view.
def verify_steps_language_switch(root, view, history, game_id) -> None:
    from shadowplayer_worker.app import display_language, display_language_ui

    original_code = display_language.current()
    original_scope = view.scope_box.current()
    original_selection = view.tree.selection()
    controller = display_language_ui.install(root)
    try:
        display_language.select("en-US")
        controller.refresh()
        view.scope_box.current(1)
        view.scope_box.event_generate("<<ComboboxSelected>>")
        pump(root)
        require(view.scope_var.get() == "Draft", "steps_language_draft_filter_missing")
        drafts = tuple(history.for_game(game_id, scope="draft"))
        edited = next((step for step in drafts if step.action == "edit_draft"), None)
        require(edited is not None, "steps_language_edited_fixture_missing")
        iid = str(edited.number)
        require(iid in view.tree.get_children(""), "steps_language_row_missing")
        view.tree.selection_set(iid)
        view.tree.event_generate("<<TreeviewSelect>>")
        pump(root)
        original_rows = {
            row_id: tuple(view.tree.item(row_id, "values"))
            for row_id in view.tree.get_children("")
        }
        original_history = tuple(history.for_game(game_id))
        require(original_rows[iid][1] == "Edited draft" and original_rows[iid][3] == "Draft",
                "steps_language_english_labels_missing")

        for code in ("zh-TW", original_code):
            display_language.select(code)
            controller.refresh()
            pump(root)
            expected_action = display_language.text("Edited draft", code)
            expected_scope = display_language.text("Draft", code)
            if code == "zh-TW":
                require(expected_action != "Edited draft" and expected_scope == "\u8349\u7a3f",
                        "steps_language_translation_missing")
            rows = {
                row_id: tuple(view.tree.item(row_id, "values"))
                for row_id in view.tree.get_children("")
            }
            require(view.scope_var.get() == "Draft" and view.tree.selection() == (iid,)
                    and set(rows) == set(original_rows)
                    and rows[iid][1] == expected_action and rows[iid][3] == expected_scope
                    and all((row[0], row[2], row[4]) ==
                            (original_rows[key][0], original_rows[key][2], original_rows[key][4])
                            for key, row in rows.items())
                    and tuple(history.for_game(game_id)) == original_history
                    and edited.target in view.details.get("1.0", "end"),
                    "steps_language_changed_selection_filter_or_content")
    finally:
        display_language.select(original_code)
        controller.refresh()
        view.scope_box.current(original_scope)
        view.scope_box.event_generate("<<ComboboxSelected>>")
        pump(root)
        if original_selection and original_selection[0] in view.tree.get_children(""):
            view.tree.selection_set(original_selection[0])
            view.tree.event_generate("<<TreeviewSelect>>")
            pump(root)


def rows_in_steps_view(view) -> tuple[tuple, ...]:
    return tuple(
        view.tree.item(iid, "values")
        for iid in view.tree.get_children("")
    )


def verify_narrow_workspace_dialog(
    root, panel, action, title, *, content_class, action_labels, inspect_content,
) -> None:
    """Use the real dialog and leave it from its content with Escape."""
    existing = set(root.winfo_children())
    button = panel.action_buttons[action]
    reveal_actions = not button.winfo_viewable()
    if reveal_actions:
        click(panel._more_actions_button, root, "workspace_narrow_actions_unreachable")

    def opened():
        return [
            widget for widget in root.winfo_children()
            if widget not in existing and widget.winfo_class() == "Toplevel"
            and widget.title() == title
        ]

    try:
        click(button, root, "workspace_narrow_dialog_button_unreachable")
        wait_until(root, lambda: len(opened()) == 1 and opened()[0].winfo_viewable(),
                   "workspace_narrow_dialog_not_visible")
        dialog = opened()[0]
        dialog.geometry("352x336+24+36")
        wait_until(root, lambda: (dialog.winfo_width(), dialog.winfo_height()) == (352, 336),
                   "workspace_narrow_dialog_geometry_mismatch")
        controls = [
            find_button(dialog, label, stage="workspace_narrow_dialog_action")
            for label in action_labels
        ]
        for control in controls:
            x, y = control.winfo_rootx(), control.winfo_rooty()
            width, height = control.winfo_width(), control.winfo_height()
            require(control.instate(("!disabled",)) and width > 1 and height > 1
                    and 0 <= x and 0 <= y and x + width <= dialog.winfo_screenwidth()
                    and y + height <= dialog.winfo_screenheight(),
                    "workspace_narrow_dialog_action_unreachable")
            ancestor = control.master
            while ancestor is not None:
                left, top = ancestor.winfo_rootx(), ancestor.winfo_rooty()
                require(ancestor.winfo_viewable() and left <= x and top <= y
                        and x + width <= left + ancestor.winfo_width()
                        and y + height <= top + ancestor.winfo_height(),
                        "workspace_narrow_dialog_action_clipped")
                if ancestor is dialog:
                    break
                ancestor = ancestor.master
            require(ancestor is dialog, "workspace_narrow_dialog_action_outside_owner")

        content = [
            widget for widget in walk_widgets(dialog)
            if widget.winfo_class() == content_class and widget.winfo_viewable()
            and widget.winfo_toplevel() is dialog
        ]
        require(len(content) == 1, "workspace_narrow_dialog_content_missing")
        view = content[0]
        inspect_content(view)
        view.focus_force()
        wait_until(root, lambda: root.focus_get() is view, "workspace_narrow_dialog_keyboard_focus")
        view.event_generate("<KeyPress-Escape>", when="tail")
        wait_until(root, lambda: not dialog.winfo_exists(), "workspace_narrow_dialog_escape_failed")
        require(root.winfo_viewable(), "workspace_narrow_dialog_closed_owner")
    finally:
        for dialog in opened():
            dialog.destroy()
        if reveal_actions and panel._extra_actions.winfo_viewable():
            panel._more_actions_button.invoke()
            pump(root)


def verify_narrow_draft_compare(root, panel, state, path, draft, history, game_id) -> None:
    before = path.read_bytes()
    steps = tuple(history.for_game(game_id))

    def inspect_diff(view):
        lines = view.get("1.0", "end-1c").splitlines()
        require(str(view.cget("state")) == "disabled"
                and lines[:2] == [f"--- disk/{path.name}", f"+++ draft/{path.name}"]
                and f"+{draft.rstrip()}" in lines,
                "workspace_narrow_compare_draft_mismatch")

    verify_narrow_workspace_dialog(
        root, panel, "Compare draft", "Draft differences — current file to editor",
        content_class="Text", action_labels=("Close",), inspect_content=inspect_diff,
    )
    require(panel._current_state() is state and panel._is_dirty(state)
            and panel._editor_text(state) == draft and path.read_bytes() == before
            and tuple(history.for_game(game_id)) == steps, "workspace_narrow_compare_draft_changed")


def verify_multiselect_context_dismissal(root, panel, game_root, paths, history, game_id) -> None:
    # OpenAI-Codex_SourceCode05: exercise real Tk menus without entering a Win32 native menu loop.
    window_system = root.tk.call("tk", "windowingsystem")
    require((sys.platform, window_system) in (("linux", "x11"), ("win32", "win32")),
            "workspace_context_window_system_unexpected")
    tree = panel.tree
    if not tree.winfo_viewable():
        click(panel._tree_view_button, root, "workspace_context_tree_unreachable")
    iids = []
    for path in paths:
        matches = [iid for iid, view in panel.path_by_iid.items() if view == (game_root, path, False)]
        require(len(matches) == 1, "workspace_context_fixture_row_missing")
        iids.append(matches[0])

    pointer_row, focused_row = iids
    tree.selection_set(*iids)
    tree.focus(focused_row)
    for iid in iids:
        tree.see(iid)
    tree.focus_force()
    wait_until(root, lambda: root.focus_get() is tree, "workspace_context_tree_focus_missing")
    selected = tree.selection()
    require(set(selected) == set(iids) and tree.focus() == focused_row
            and not panel.selection_mode_var.get() and panel.active_root == game_root,
            "workspace_context_multiselect_missing")

    def unchanged():
        return (tree.selection() == selected and tree.focus() == focused_row
                and panel.active_root == game_root)

    def workspace_state():
        return panel.editor_tabs.tabs(), panel.editor_tabs.select(), tuple(history.for_game(game_id))

    def menu_gone(menu):
        return not menu.winfo_exists() and not menu.tk.call("info", "commands", str(menu))

    def menus_under_tree():
        children = tree.tk.splitlist(tree.tk.call("winfo", "children", str(tree)))
        return {str(child) for child in children if tree.tk.call("winfo", "class", child) == "Menu"}

    def current_menu_is(menu):
        return (getattr(panel, "context_menu", None) is menu
                and getattr(panel, "_context_menu_widget", None) is menu)

    def require_dismissed(menu):
        wait_until(
            root, lambda: menu_gone(menu) and current_menu_is(None)
            and root.focus_get() is tree, "workspace_context_escape_did_not_restore_focus",
        )
        require(menus_under_tree() == initial_menus, "workspace_context_menu_leaked")

    before = workspace_state()
    initial_menus = menus_under_tree()
    hashes = tuple(hashlib.sha256(path.read_bytes()).hexdigest() for path in paths)
    bounds = tree.bbox(pointer_row, "#0")
    require(bool(bounds), "workspace_context_pointer_row_not_visible")
    left, top, width, height = bounds
    x = max(0, left) + 4
    y = top + height // 2
    require(left <= x < left + width and x < tree.winfo_width() and 0 <= y < tree.winfo_height()
            and tree.identify_row(y) == pointer_row, "workspace_context_pointer_row_clipped")

    invocations = (
        ("<Button-3>", {"x": x, "y": y, "rootx": tree.winfo_rootx() + x, "rooty": tree.winfo_rooty() + y}),
        ("<Shift-KeyPress-F10>", {}),
    )
    from types import SimpleNamespace

    menu_type = panel.tk.Menu
    actual_bind = menu_type.bind
    actual_dispatch = panel._invoke_deferred_context_action
    bindings = {}
    posted = []
    select_command = False

    def remember_binding(menu, sequence=None, func=None, add=None):
        if menu.master is tree and sequence in ("<Unmap>", "<Destroy>") and callable(func):
            bindings.setdefault(menu, {})[sequence] = func
        return actual_bind(menu, sequence, func, add)

    def replay_old_bindings(old, current):
        require(menu_gone(old) and current_menu_is(current) and unchanged(),
                "workspace_context_reopened_menu_invalid")
        require(set(bindings.get(old, ())) == {"<Unmap>", "<Destroy>"},
                "workspace_context_lifecycle_bindings_missing")
        event = SimpleNamespace(widget=old)
        for callback in bindings[old].values():
            tree.after_idle(callback, event)
        root.update_idletasks()
        require(menu_gone(old) and current.winfo_exists() and current_menu_is(current) and unchanged(),
                "workspace_context_late_callback_changed_workspace")

    def dispatch_selected(menu, *args):
        require(select_command and menu is posted[-1] and current_menu_is(menu),
                "workspace_context_action_dispatched")
        return actual_dispatch(menu, *args)

    def simulate_native_return(menu, _x, _y):
        previous = posted[-1] if posted else None
        posted.append(menu)
        require(menu.master is tree and current_menu_is(menu) and unchanged()
                and menu.winfo_exists() and not menu.winfo_ismapped(),
                "workspace_context_native_menu_invalid")
        if previous is not None:
            replay_old_bindings(previous, menu)
        unmap = bindings.get(menu, {}).get("<Unmap>")
        require(callable(unmap), "workspace_context_lifecycle_bindings_missing")
        unmap(SimpleNamespace(widget=menu))
        root.update_idletasks()
        require(menu.winfo_exists() and current_menu_is(menu) and unchanged(),
                "workspace_context_native_menu_retired_during_dispatch")
        if select_command:
            require(menu.entrycget(0, "label") == "Open selected",
                    "workspace_context_native_open_command_missing")
            menu.invoke(0)

    with (
        patch.object(menu_type, "bind", new=remember_binding),
        patch.object(panel, "_invoke_deferred_context_action", side_effect=dispatch_selected) as dispatch,
    ):
        if window_system == "x11":
            for sequence, options in invocations:
                menu = None

                def is_posted():
                    candidate = getattr(panel, "context_menu", None)
                    return (candidate is not None and candidate.winfo_exists()
                            and candidate.winfo_ismapped())

                try:
                    tree.event_generate(sequence, when="tail", **options)
                    wait_until(root, is_posted, "workspace_context_menu_not_posted")
                    menu = panel.context_menu
                    require(unchanged() and current_menu_is(menu) and menu.winfo_parent() == str(tree),
                            "workspace_context_menu_changed_selection")
                    wait_until(root, lambda: root.focus_get() is menu, "workspace_context_menu_focus_missing")
                    if posted:
                        replay_old_bindings(posted[-1], menu)
                        require(menu.winfo_ismapped() and root.focus_get() is menu,
                                "workspace_context_late_callback_unposted_menu")
                    posted.append(menu)
                    menu.event_generate("<KeyPress-Escape>", when="tail")
                    require_dismissed(menu)
                    require(unchanged() and dispatch.call_count == 0 and workspace_state() == before,
                            "workspace_context_dismissal_changed_workspace")
                finally:
                    cleanup = menu if menu is not None else getattr(panel, "context_menu", None)
                    if cleanup is not None and cleanup.winfo_exists():
                        if cleanup.winfo_ismapped():
                            cleanup.tk.call("tk::MenuUnpost", str(cleanup))
                        cleanup.destroy()
        else:
            # Model return and command delivery while using actual Tk widgets and bindings.
            with patch.object(menu_type, "tk_popup", new=simulate_native_return):
                for count, (sequence, options) in enumerate(invocations, start=1):
                    tree.event_generate(sequence, when="now", **options)
                    require(len(posted) == count and current_menu_is(posted[-1])
                            and posted[-1].winfo_exists() and unchanged(),
                            "workspace_context_native_disposal_not_deferred")
                require_dismissed(posted[-1])
                require(all(menu_gone(menu) for menu in posted) and unchanged()
                        and dispatch.call_count == 0 and workspace_state() == before,
                        "workspace_context_dismissal_changed_workspace")

                select_command = True
                button = panel.action_buttons["Open selected"]

                def observe_open():
                    require(tree.selection() == (pointer_row,) and tree.focus() == pointer_row
                            and panel.active_root == game_root and posted[-1].winfo_exists(),
                            "workspace_context_native_selected_target_mismatch")

                with patch.object(button, "invoke", side_effect=observe_open) as open_selected:
                    sequence, options = invocations[0]
                    tree.event_generate(sequence, when="now", **options)
                    require(len(posted) == 3 and open_selected.call_count == 1 and dispatch.call_count == 1,
                            "workspace_context_native_command_not_dispatched_once")
                require_dismissed(posted[-1])
                tree.selection_set(*selected)
                tree.focus(focused_row)
                pump(root)
                require(unchanged() and workspace_state() == before, "workspace_context_native_open_changed_data")

    require(tuple(hashlib.sha256(path.read_bytes()).hexdigest() for path in paths) == hashes,
            "workspace_context_dismissal_changed_file_bytes")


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

    def inspect_recovery(tree):
        require(folder.name in tuple(tree.item(iid, "text") for iid in tree.get_children("")),
                "workspace_narrow_recycle_item_missing")

    verify_narrow_workspace_dialog(
        root, panel, "Recycle bin…", f"Recycle bin — {game_root.name}",
        content_class="Treeview", action_labels=("Restore selected", "Close"),
        inspect_content=inspect_recovery,
    )
    require(not folder.exists() and tuple(history.for_game(game_id)) == steps_before + new_steps
            and learning_workspace.list_recoverable_deletions(game_root) == recovery_after,
            "workspace_narrow_recycle_close_changed_data")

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


def verify_workspace_responsive_import(root, fixture_parent: Path) -> None:
    """Verify the shared import dialog with an actual Tk main thread and file workers."""
    # OpenAI-Codex_SourceCode05
    from threading import Event, get_ident
    import tkinter as tk
    from tkinter import ttk

    from shadowplayer_worker.app import learning_import_ui, learning_workspace_ui
    from shadowplayer_worker.app.locale_import import text as import_text
    from shadowplayer_worker.workspace import learning_workspace as workspace
    from shadowplayer_worker.workspace.learning_workspace_store import game_identity

    fixture = fixture_parent.resolve(strict=True) / "responsive-import"
    fixture.mkdir()
    source_root = fixture / "sources"
    source_root.mkdir()
    (source_root / "examples").mkdir()
    payloads = {
        "sample.json": b'{"sample":1}\n',
        "rows.jsonl": b'{"sample":2}\n',
        "examples/extra.json": b'{"sample":3}\n',
    }
    for relative, payload in payloads.items():
        with (source_root / relative).open("xb") as stream:
            stream.write(payload)

    game_root = fixture / "workspace"
    game_root.mkdir()
    cancelled_folder = game_root / "cancelled"
    approved_folder = game_root / "approved"
    for folder in (cancelled_folder, approved_folder):
        folder.mkdir()
    sources = tuple(source_root / name for name in ("sample.json", "rows.jsonl", "examples"))
    expected_tree = {
        "examples": None,
        **{relative: hashlib.sha256(payload).hexdigest() for relative, payload in payloads.items()},
    }

    def snapshot(folder):
        entries = {}
        for path in folder.rglob("*"):
            require(not path.is_symlink(), "workspace_import_fixture_link")
            relative = path.relative_to(folder).as_posix()
            entries[relative] = None if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
        return entries

    owner = tk.Toplevel(root)
    owner.title("ShadowPlayer synthetic import acceptance")
    owner.geometry(f"{min(900, root.winfo_screenwidth() - 40)}x"
                   f"{min(640, root.winfo_screenheight() - 80)}+18+18")
    host = ttk.Frame(owner)
    host.pack(fill="both", expand=True)
    dialogs = ControlledDialogs()
    panel = None
    main_thread = get_ident()
    game_id = game_identity(game_root)
    real_plan = workspace.plan_import_entries
    real_commit = workspace.execute_import_plan

    pause_calls = []

    def pause_before_dialog():
        pause_calls.append(True)
        return True

    def forbid_package_load(_path):
        raise VerificationFailure("workspace_import_called_package_load")

    def steps():
        return () if panel.step_history is None else tuple(panel.step_history.for_game(game_id))

    def dialog_window():
        window = owner.children.get("learning_import_dialog")
        return window if window is not None and window.winfo_exists() else None

    def select_destination(folder):
        matches = [iid for iid, view in panel.path_by_iid.items() if view == (game_root, folder, True)]
        require(len(matches) == 1, "workspace_import_destination_row_missing")
        iid = matches[0]
        panel.tree.see(iid)
        panel.tree.selection_set(iid)
        panel.tree.event_generate("<<TreeviewSelect>>")
        pump(root)
        require(panel.tree.winfo_viewable() and bool(panel.tree.bbox(iid))
                and panel._target_folder() == folder, "workspace_import_destination_not_selected")

    def run_attempt(destination, *, approve):
        select_destination(destination)
        before = steps()
        initial_pauses = len(pause_calls)
        plan_ready, release_plan, plan_finished = Event(), Event(), Event()
        commit_ready, release_commit = Event(), Event()
        callback_failure = None
        phase = "preflight"
        pending = None
        deadline = time.monotonic() + 3.0
        waiting_for = "workspace_import_dialog_phase_timeout"
        expected_summary = [
            import_text("Destination: {0}", destination),
            import_text("Items: {0} · Files: {1} · Bytes: {2}",
                        len(sources), len(payloads), sum(map(len, payloads.values()))),
            import_text("Sources stay in place. Existing items will not be overwritten."),
            *(import_text("Source: {0}\nCopy to: {1}", source, destination / source.name)
              for source in sources),
        ]

        def plan_import(*args, **kwargs):
            require(get_ident() != main_thread, "workspace_import_preflight_on_tk_thread")
            plan = real_plan(*args, **kwargs)
            if not plan_ready.is_set():
                plan_ready.set()
                try:
                    require(release_plan.wait(2.0), "workspace_import_preflight_heartbeat_missing")
                finally:
                    plan_finished.set()
            return plan

        def commit_import(plan):
            require(get_ident() != main_thread, "workspace_import_commit_on_tk_thread")
            require(approve and plan.destination == destination and not commit_ready.is_set(),
                    "workspace_import_unapproved_or_duplicate_commit")
            commit_ready.set()
            require(release_commit.wait(2.0), "workspace_import_commit_heartbeat_missing")
            if phase != "copied":
                raise workspace.WorkspaceConflict("The hosted copy check stopped before releasing the copy.")
            return real_commit(plan)

        def review_ready(dialog, summary, scrollbar, cancel):
            # OpenAI-Codex_SourceCode02: Tk can map the summary after enabling the review button.
            nonlocal waiting_for
            require(str(summary.cget("state")) == "disabled", "workspace_import_review_summary_editable")
            require(bool(summary.cget("yscrollcommand")), "workspace_import_review_scroll_not_connected")
            sections = summary.get("1.0", "end-1c").split("\n\n")
            require(sections[:1] == expected_summary[:1], "workspace_import_review_destination_mismatch")
            require(sections[1:2] == expected_summary[1:2], "workspace_import_review_counts_mismatch")
            require(sections[2:3] == expected_summary[2:3], "workspace_import_review_notice_mismatch")
            require(sections[3:] == expected_summary[3:], "workspace_import_review_sources_mismatch")
            if not summary.winfo_viewable():
                waiting_for = "workspace_import_review_summary_not_visible"
            elif not scrollbar.winfo_viewable():
                waiting_for = "workspace_import_review_scroll_not_visible"
            elif dialog.focus_get() is not cancel:
                waiting_for = "workspace_import_review_cancel_focus_missing"
            else:
                return True
            return False

        def drive():
            nonlocal pending, phase, callback_failure, waiting_for
            pending = None
            try:
                require(time.monotonic() < deadline, waiting_for)
                dialog = dialog_window()
                if dialog is None or not dialog.winfo_viewable():
                    waiting_for = "workspace_import_dialog_not_visible"
                else:
                    body = dialog.children["body"]
                    actions = body.children["actions"]
                    confirm, cancel = actions.children["confirm"], actions.children["cancel"]
                    status, progress = body.children["status"], body.children["progress"]
                    if phase == "preflight":
                        if not plan_ready.is_set():
                            waiting_for = "workspace_import_preflight_worker_not_ready"
                        elif not progress.winfo_viewable():
                            waiting_for = "workspace_import_preflight_progress_not_visible"
                        elif dialog.focus_get() is not cancel:
                            waiting_for = "workspace_import_preflight_cancel_focus_missing"
                        else:
                            require(str(status.cget("text")) == import_text("Checking items to import…"),
                                    "workspace_import_preflight_status_mismatch")
                            require(not plan_finished.is_set() and not commit_ready.is_set(),
                                    "workspace_import_preflight_worker_released_early")
                            require(confirm.instate(("disabled",)) and cancel.instate(("!disabled",))
                                    and str(cancel.cget("default")) == "active",
                                    "workspace_import_preflight_controls_invalid")
                            require(dialog.grab_current() is dialog, "workspace_import_preflight_grab_missing")
                            if not approve:
                                phase = "cancelled"
                                cancel.event_generate("<KeyPress-Escape>", when="tail")
                                return
                            phase = "review"
                            waiting_for = "workspace_import_review_confirm_not_ready"
                            release_plan.set()
                    elif phase == "review":
                        require(not commit_ready.is_set(), "workspace_import_review_copy_started_early")
                        if not confirm.winfo_viewable() or not confirm.instate(("!disabled",)):
                            waiting_for = "workspace_import_review_confirm_not_ready"
                        elif review_ready(dialog, body.children["summary"], body.children["summary_scroll"], cancel):
                            require(str(status.cget("text")) == import_text("Review the copies before importing."),
                                    "workspace_import_review_status_mismatch")
                            require(not snapshot(destination), "workspace_import_review_destination_changed")
                            require(steps() == before, "workspace_import_review_steps_changed")
                            phase = "commit"
                            waiting_for = "workspace_import_commit_worker_not_ready"
                            confirm.invoke()
                    elif phase == "commit":
                        if not commit_ready.is_set():
                            waiting_for = "workspace_import_commit_worker_not_ready"
                        elif not progress.winfo_viewable():
                            waiting_for = "workspace_import_copy_progress_not_visible"
                        else:
                            require(str(status.cget("text")) == import_text("Copying reviewed items…"),
                                    "workspace_import_copy_status_mismatch")
                            require(confirm.instate(("disabled",)) and cancel.instate(("disabled",)),
                                    "workspace_import_copy_controls_invalid")
                            require(panel.import_in_progress, "workspace_import_copy_context_missing")
                            require(not snapshot(destination), "workspace_import_copy_destination_changed")
                            require(steps() == before, "workspace_import_copy_steps_changed")
                            close = dialog.protocol("WM_DELETE_WINDOW")
                            require(bool(close), "workspace_import_copy_close_handler_missing")
                            dialog.tk.call(close)
                            require(dialog_window() is dialog and panel.import_in_progress
                                    and not release_commit.is_set(), "workspace_import_closed_during_copy")
                            phase = "copied"
                            release_commit.set()
                            return
                pending = owner.after(10, drive)
            except Exception as error:
                callback_failure = error
                release_plan.set()
                release_commit.set()
                try:
                    dialog = dialog_window()
                    if dialog is not None:
                        dialog.destroy()
                except tk.TclError:
                    pass  # An already destroyed dialog cannot supersede the driver failure.

        try:
            with (
                patch.object(workspace, "plan_import_entries", new=plan_import),
                patch.object(workspace, "execute_import_plan", new=commit_import),
            ):
                pending = owner.after(0, drive)
                result = panel.handle_drop(sources)
                cancelled_while_held = plan_ready.is_set() and not plan_finished.is_set()
                outcome_status = panel.status_var.get()
                if not approve and callback_failure is None:
                    require(result is False and cancelled_while_held
                            and learning_import_ui.import_in_progress() is True
                            and not panel.import_in_progress and dialog_window() is None,
                            "workspace_import_retry_slot_not_held")
                    pause_count = len(pause_calls)
                    with patch.object(
                        dialogs, "askopenfilenames", create=True,
                        side_effect=VerificationFailure("workspace_import_retry_opened_chooser"),
                    ) as chooser:
                        panel.import_file_dialog()
                    require(chooser.call_count == 0 and len(pause_calls) == pause_count
                            and learning_import_ui.import_in_progress() is True and not commit_ready.is_set()
                            and dialog_window() is None and steps() == before
                            and not snapshot(destination) and snapshot(source_root) == expected_tree
                            and panel.status_var.get()
                            == import_text("Another learning import is in progress. Wait for it to finish."),
                            "workspace_import_retry_changed_state")
        finally:
            release_plan.set()
            release_commit.set()
            try:
                if pending is not None:
                    owner.after_cancel(pending)
                wait_until(root, lambda: learning_import_ui.import_in_progress() is False,
                           "workspace_import_worker_not_released")
            finally:
                if callback_failure is not None:
                    raise callback_failure
        require(dialog_window() is None and not panel.import_in_progress and result is approve
                and len(pause_calls) == initial_pauses + 1,
                "workspace_import_outcome_mismatch")
        if approve:
            new_steps = steps()[len(before):]
            require(phase == "copied" and commit_ready.is_set() and len(new_steps) == 1
                    and new_steps[0].action == "import_items" and new_steps[0].scope == "saved"
                    and new_steps[0].target == destination.relative_to(game_root).as_posix()
                    and new_steps[0].count == len(sources), "workspace_import_step_mismatch")
        else:
            require(phase == "cancelled" and cancelled_while_held and not commit_ready.is_set()
                    and not snapshot(destination) and steps() == before
                    and outcome_status
                    == import_text("Import cancelled; sources and workspace files were unchanged."),
                    "workspace_import_escape_changed_data_or_steps")

    try:
        with patch.object(learning_workspace_ui, "NativeFileDropTarget", NoNativeDropTarget):
            panel = learning_workspace_ui.LearningWorkspacePanel(
                host, tk, ttk, dialogs, dialogs, dialogs, forbid_package_load,
                before_file_dialog=pause_before_dialog,
            )
        pump(root)
        owner.focus_force()

        def owner_has_focus():
            focused = owner.focus_displayof()
            return focused is not None and focused.winfo_toplevel() is owner

        wait_until(root, owner_has_focus, "workspace_import_host_focus_missing")
        dialogs.expect_directory("Select a local game or learning-data folder", str(game_root))
        click(find_button(panel.path_entry.master, "Add game folder…", stage="workspace_import_add_root"),
              root, "workspace_import_add_root_unreachable")
        if not panel.tree.winfo_viewable():
            click(panel._tree_view_button, root, "workspace_import_tree_unreachable")

        run_attempt(cancelled_folder, approve=False)
        run_attempt(approved_folder, approve=True)
        require(snapshot(source_root) == expected_tree and snapshot(approved_folder) == expected_tree
                and not snapshot(cancelled_folder), "workspace_import_copied_or_source_hashes_mismatch")
        published = {view[1] for view in panel.path_by_iid.values() if view[0] == game_root}
        require(panel.active_root == game_root and panel._target_folder() == approved_folder
                and panel._selected_views() == ((game_root, approved_folder, True),)
                and {approved_folder / relative for relative in expected_tree} <= published
                and not any(cancelled_folder in path.parents for path in published)
                and panel.status_var.get() == import_text(
                    "Imported {0} item(s) into {1}; sources remain in place.", len(sources), approved_folder,
                ), "workspace_import_tree_publication_mismatch")
        dialogs.check_consumed()
        verify_workspace_responsive_export(
            root, owner, panel, dialogs, game_root, approved_folder / "sample.json", fixture,
        )
    finally:
        if panel is not None:
            panel.file_drop_target.detach()
        owner.destroy()


# OpenAI-Codex_SourceCode02
def verify_workspace_responsive_export(root, owner, panel, dialogs, game_root, source, fixture) -> None:
    """Check a single-file export through the real workspace and transfer dialog."""
    from _tkinter import ALL_EVENTS
    from threading import Event, get_ident
    import tkinter as tk

    from shadowplayer_worker.app import display_language, learning_import_ui
    from shadowplayer_worker.app.locale_import import text as transfer_text
    from shadowplayer_worker.workspace import learning_workspace as workspace
    from shadowplayer_worker.workspace.learning_workspace_store import game_identity

    saved = source.read_bytes()
    source_stat = source.stat()
    source_identity = (source_stat.st_dev, source_stat.st_ino, source_stat.st_mtime_ns)
    draft = '{"sample":"unsaved"}\n'
    exports = fixture / "exports"
    exports.mkdir()
    chosen = exports / "reviewed-copy.json"
    occupied = exports / "existing-copy.json"
    other_bytes = b'{"existing":"keep"}\n'
    game_id = game_identity(game_root)
    ui_thread = get_ident()
    real_plan = workspace.plan_export_file
    real_commit = workspace.execute_export_plan

    def steps():
        return tuple(panel.step_history.for_game(game_id))

    def dialog_window():
        window = owner.children.get("learning_export_dialog")
        return window if window is not None and window.winfo_exists() else None

    matches = [iid for iid, view in panel.path_by_iid.items() if view == (game_root, source, False)]
    require(len(matches) == 1, "workspace_export_source_row_missing")
    iid, = matches
    panel.tree.see(iid)
    panel.tree.selection_set(iid)
    panel.tree.event_generate("<<TreeviewSelect>>")
    root.update()
    require(panel.active_root == game_root and panel._selected_views() == ((game_root, source, False),),
            "workspace_export_source_not_selected")
    click(panel.action_buttons["Open selected"], root, "workspace_export_open_unreachable", settle=False)
    root.update_idletasks()
    state = panel.documents[panel._key(source)]
    editor = state["editor"]
    require(editor.winfo_viewable() and panel._current_state() is state, "workspace_export_editor_not_visible")
    history_before_edit = steps()
    editor.delete("1.0", "end")
    editor.insert("1.0", draft)

    # Wait for the real debounced draft Step before measuring export Steps.
    draft_deadline = time.monotonic() + 3.0
    expired = False

    def expire():
        nonlocal expired
        expired = True

    timer = owner.after(3000, expire)
    try:
        while not expired and time.monotonic() < draft_deadline:
            if any(step.action == "edit_draft" and step.scope == "draft"
                   for step in steps()[len(history_before_edit):]):
                break
            root.tk.dooneevent(ALL_EVENTS)
        else:
            raise VerificationFailure("workspace_export_draft_step_not_recorded")
    finally:
        if not expired:
            owner.after_cancel(timer)

    if not panel.tree.winfo_viewable():
        click(panel._tree_view_button, root, "workspace_export_tree_unreachable", settle=False)
    if not panel._extra_actions.winfo_viewable():
        click(panel._more_actions_button, root, "workspace_export_actions_unreachable", settle=False)
    export_button = panel.action_buttons["Export file…"]

    def require_preserved_draft():
        current_stat = source.stat()
        require((current_stat.st_dev, current_stat.st_ino, current_stat.st_mtime_ns) == source_identity,
                "workspace_export_saved_source_replaced_or_modified")
        require(panel.documents[panel._key(source)] is state and panel._is_dirty(state)
                and panel._editor_text(state) == draft
                and source.read_bytes() == saved, "workspace_export_source_or_draft_changed")

    def run_attempt(mode, target):
        before = steps()
        require_preserved_draft()
        planned, release_plan = Event(), Event()
        copying, release_copy = Event(), Event()
        refused_existing = Event()
        phase = "preflight"
        pending = None
        watchdog = None
        callback_failure = None
        chooser_count = 0
        deadline = time.monotonic() + 3.0
        waiting_for = "workspace_export_dialog_not_visible"
        notice = [
            transfer_text("Only saved versions on disk are exported."),
            transfer_text("This selection contains unsaved changes. Your drafts will stay open and will not be exported."),
        ]
        review_text = "\n\n".join((
            transfer_text("Destination: {0}", target.parent),
            transfer_text("Items: {0} · Files: {1} · Bytes: {2}", 1, 1, len(saved)),
            transfer_text("Sources stay in place. Existing items will not be overwritten."),
            transfer_text("Source: {0}\nCopy to: {1}", source, target),
        ))

        def preflight(game, item, output):
            require(get_ident() != ui_thread, "workspace_export_preflight_on_tk_thread")
            require(not planned.is_set() and (Path(game), Path(item), Path(output)) == (game_root, source, target),
                    "workspace_export_preflight_path_or_count")
            planned.set()
            require(release_plan.wait(2.0), "workspace_export_preflight_heartbeat_missing")
            require(phase in ("review", "refused"), "workspace_export_preflight_released_early")
            try:
                plan = real_plan(game, item, output)
            except FileExistsError:
                refused_existing.set()
                raise
            require(plan.targets == (target,) and len(plan.items) == 1 and plan.items[0].source == source,
                    "workspace_export_plan_target_mismatch")
            return plan

        def commit(plan):
            require(get_ident() != ui_thread, "workspace_export_commit_on_tk_thread")
            require(mode == "approve" and phase == "copy" and not copying.is_set() and plan.targets == (target,),
                    "workspace_export_unapproved_or_duplicate_commit")
            copying.set()
            require(release_copy.wait(2.0), "workspace_export_copy_heartbeat_missing")
            require(phase == "copied", "workspace_export_copy_released_early")
            return real_commit(plan)

        def fail(error):
            nonlocal callback_failure
            if callback_failure is None:
                callback_failure = error
            release_plan.set()
            release_copy.set()
            try:
                dialog = dialog_window()
                if dialog is not None:
                    dialog.destroy()
            except tk.TclError:
                pass

        def drive():
            nonlocal pending, phase, waiting_for
            pending = None
            try:
                require(time.monotonic() < deadline, waiting_for)
                dialog = dialog_window()
                if dialog is not None and dialog.winfo_viewable():
                    body = dialog.children["body"]
                    actions = body.children["actions"]
                    confirm, cancel = actions.children["confirm"], actions.children["cancel"]
                    status, progress = body.children["status"], body.children["progress"]
                    if phase == "preflight":
                        waiting_for = "workspace_export_preflight_not_visible"
                        if (planned.is_set() and progress.winfo_viewable() and cancel.winfo_viewable()
                                and dialog.focus_get() is cancel and dialog.grab_current() is dialog):
                            require(confirm.instate(("disabled",)) and cancel.instate(("!disabled",))
                                    and str(cancel.cget("default")) == "active",
                                    "workspace_export_preflight_controls_invalid")
                            require(str(status.cget("text")).splitlines()
                                    == [transfer_text("Checking items to export…"), *notice],
                                    "workspace_export_preflight_notice_mismatch")
                            phase = "refused" if mode == "occupied" else "review"
                            waiting_for = "workspace_export_review_not_visible"
                            release_plan.set()
                            if mode == "occupied":
                                waiting_for = "workspace_export_refusal_not_completed"
                                return
                    elif phase == "review":
                        summary = body.children["summary"]
                        scrollbar = body.children["summary_scroll"]
                        require(not copying.is_set() and not target.exists() and steps() == before,
                                "workspace_export_mutated_before_approval")
                        if (confirm.winfo_viewable() and confirm.instate(("!disabled",))
                                and summary.winfo_viewable() and scrollbar.winfo_viewable()
                                and cancel.winfo_viewable() and dialog.focus_get() is cancel):
                            require(dialog.grab_current() is dialog and cancel.instate(("!disabled",))
                                    and str(cancel.cget("default")) == "active",
                                    "workspace_export_review_cancel_not_default")
                            require(str(summary.cget("state")) == "disabled" and bool(summary.cget("yscrollcommand"))
                                    and summary.get("1.0", "end-1c") == review_text,
                                    "workspace_export_review_summary_mismatch")
                            require(str(status.cget("text")).splitlines()
                                    == [transfer_text("Review the copies before exporting."), *notice],
                                    "workspace_export_review_notice_mismatch")
                            if mode == "cancel":
                                phase = "cancelled"
                                waiting_for = "workspace_export_cancel_not_completed"
                                cancel.event_generate("<KeyPress-Escape>", when="tail")
                                return
                            phase = "copy"
                            waiting_for = "workspace_export_copy_not_visible"
                            confirm.invoke()
                    elif phase == "copy" and copying.is_set() and progress.winfo_viewable():
                        require(confirm.instate(("disabled",)) and cancel.instate(("disabled",))
                                and dialog.grab_current() is dialog, "workspace_export_copy_controls_invalid")
                        require(str(status.cget("text")).splitlines()
                                == [transfer_text("Copying reviewed items…"), *notice],
                                "workspace_export_copy_notice_mismatch")
                        require(not target.exists() and steps() == before and not release_copy.is_set(),
                                "workspace_export_copy_released_or_recorded_early")
                        phase = "copied"
                        waiting_for = "workspace_export_copy_not_completed"
                        release_copy.set()
                        return
                pending = owner.after(10, drive)
            except Exception as error:
                fail(error)

        def choose_destination(**options):
            nonlocal chooser_count, pending, watchdog
            chooser_count += 1
            require(chooser_count == 1 and options.get("parent") is owner
                    and options.get("title") == display_language.text("Export a copy outside this workspace")
                    and options.get("initialfile") == source.name and options.get("confirmoverwrite") is False,
                    "workspace_export_file_chooser_mismatch")
            pending = owner.after(0, drive)
            milliseconds = max(1, int((deadline - time.monotonic()) * 1000))
            watchdog = owner.after(milliseconds, lambda: fail(VerificationFailure(waiting_for)))
            return str(target)

        try:
            with (
                patch.object(dialogs, "asksaveasfilename", new=choose_destination, create=True),
                patch.object(workspace, "plan_export_file", new=preflight),
                patch.object(workspace, "execute_export_plan", new=commit),
            ):
                click(export_button, root, "workspace_export_button_unreachable", settle=False)
        finally:
            release_plan.set()
            release_copy.set()
            for timer_token in (pending, watchdog):
                if timer_token is not None:
                    owner.after_cancel(timer_token)
            if callback_failure is not None:
                raise callback_failure

        require(time.monotonic() < deadline, "workspace_export_outcome_timeout")
        require(chooser_count == 1 and planned.is_set() and dialog_window() is None
                and not panel.import_in_progress and not learning_import_ui.import_in_progress(),
                "workspace_export_outcome_incomplete")
        require_preserved_draft()
        if mode == "approve":
            require(phase == "copied" and copying.is_set() and target.is_file() and target.read_bytes() == saved,
                    "workspace_export_saved_bytes_mismatch")
            require(panel.status_var.get() == display_language.text(
                "Exported {0} item(s) as copies. Workspace originals were unchanged."
            ).format(1), "workspace_export_saved_feedback_mismatch")
            after = steps()
            added = after[len(before):]
            require(after[:len(before)] == before and len(added) == 1
                    and added[0].action == "export_items" and added[0].scope == "saved"
                    and added[0].target == source.relative_to(game_root).as_posix() and added[0].count == 1,
                    "workspace_export_step_mismatch")
        else:
            require(not copying.is_set() and steps() == before, "workspace_export_refusal_changed_steps")
            if mode == "cancel":
                require(phase == "cancelled" and not target.exists(), "workspace_export_cancel_wrote_file")
                require(panel.status_var.get() == display_language.text("Export cancelled; no file or Step was created."),
                        "workspace_export_cancel_feedback_mismatch")
            else:
                require(phase == "refused" and refused_existing.is_set() and target.read_bytes() == other_bytes,
                        "workspace_export_existing_file_changed")
                require(panel.status_var.get() == display_language.text(
                    "Export could not be completed. Check the destination before trying again."
                ), "workspace_export_refusal_feedback_mismatch")

    run_attempt("cancel", chosen)
    run_attempt("approve", chosen)
    with occupied.open("xb") as stream:
        stream.write(other_bytes)
    run_attempt("occupied", occupied)
    require(set(exports.iterdir()) == {chosen, occupied} and chosen.read_bytes() == saved,
            "workspace_export_unexpected_outputs")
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

        empty_widgets = tuple(walk_widgets(panel.editor_tabs.nametowidget(panel.empty_tab_id)))
        file_a = create_editor_file(panel, dialogs, root, "events.jsonl")
        state_a = panel.documents[panel._key(file_a)]
        require(all(not widget.winfo_exists() for widget in empty_widgets),
                "workspace_lifetime_old_empty_widgets_survived")
        # Closing the last clean editor recreates one placeholder; reopening removes it.
        for _ in range(2):
            before_lifetime_steps = (tuple(history.for_game(game_a)), tuple(history.for_game(game_b)))
            closing = snapshot_workspace_tab(panel, state_a["tab"])
            click(panel.action_buttons["Close tab"], root, "workspace_lifetime_text_close_unreachable")
            require_workspace_tab_released(panel, closing)
            empty_widgets = tuple(walk_widgets(panel.editor_tabs.nametowidget(panel.empty_tab_id)))
            select_file(panel, root_a, file_a, root, "workspace_lifetime_text_row_missing")
            click(panel.action_buttons["Open selected"], root, "workspace_lifetime_text_open_unreachable")
            state_a = panel.documents[panel._key(file_a)]
            require(all(not widget.winfo_exists() for widget in empty_widgets)
                    and {str(child) for child in panel.editor_tabs.winfo_children()}
                    == set(panel.editor_tabs.tabs()), "workspace_lifetime_empty_widgets_survived")
            require(panel._editor_text(state_a) == "" and not panel._is_dirty(state_a)
                    and file_a.read_bytes() == b""
                    and before_lifetime_steps == (tuple(history.for_game(game_a)), tuple(history.for_game(game_b))),
                    "workspace_lifetime_reopen_changed_data")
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
        verify_workspace_responsive_analysis(root, panel, root_a, root_b, file_a, state_a, history, game_a)
        verify_workspace_root_switch(root, panel, root_a, root_b, file_a, state_a, history, game_a)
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
            verify_narrow_draft_compare(root, panel, state_a, file_a, first_text, history, game_a)
        finally:
            root.geometry(original_geometry)
            pump(root, 50)
        dialogs.expect_unsaved_answer("Unsaved learning data", False)
        panel.editor_tabs.select(view_a.tab)
        pump(root)
        require_step_labels(view_a, history, game_a, {
            "edit_draft": ("draft", "Edited draft", "Draft"),
        }, "draft_step_not_visible")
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

        # Cancel must retain the same dirty editor, its text, and its on-disk version.
        require(panel._current_state() is state_a and panel._is_dirty(state_a),
                "workspace_lifetime_dirty_fixture_missing")
        dirty_widgets = tuple(walk_widgets(panel.editor_tabs.nametowidget(state_a["tab"])))
        before_cancel_steps = (tuple(history.for_game(game_a)), tuple(history.for_game(game_b)))
        dialogs.expect_unsaved_answer("Unsaved learning data", None)
        click(panel.action_buttons["Close tab"], root, "workspace_lifetime_cancel_close_unreachable")
        require(panel._current_state() is state_a and state_a["tab"] in panel.editor_tabs.tabs()
                and all(widget.winfo_exists() for widget in dirty_widgets)
                and panel._editor_text(state_a) == second_text and panel._is_dirty(state_a)
                and file_a.read_bytes() == bytes_before_failed_save
                and before_cancel_steps == (tuple(history.for_game(game_a)), tuple(history.for_game(game_b))),
                "workspace_lifetime_cancel_changed_draft")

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

        # OpenAI-Codex_SourceCode05: switch the already-open documents without selecting tree roots.
        verify_workspace_open_tab_switch(
            root, panel, ((root_a, file_json, state_json, game_a, profile_text),
                          (root_b, file_b, state_b, game_b, second_game_text)), history,
            (root_a, file_a, state_a, game_a, second_text, first_text),
        )

        workspace = learning_workspace_ui.workspace
        # OpenAI-Codex_SourceCode03: Fail only the workspace enumeration boundary.
        real_scan_directory = workspace._scan_directory

        def fail_synthetic_root_listing(directory):
            if directory == root_a:
                raise OSError("synthetic_root_scan_detail")
            return real_scan_directory(directory)

        original_scope = panel.scope_var.get()
        # The open Steps tab has its own Refresh action under the same workspace shell.
        require(view_a.tab in panel.editor_tabs.tabs(), "workspace_scan_steps_tab_missing")
        scope_refresh = find_button(panel.path_entry.master, "Refresh", stage="workspace_scan_refresh")
        panel.scope_var.set("All open roots")
        try:
            with patch.object(workspace, "_scan_directory", fail_synthetic_root_listing):
                try:
                    workspace.scan_workspace(root_a)
                except workspace.WorkspaceError as error:
                    require(
                        str(error) == "This workspace folder could not be read. Refresh to try again.",
                        "root_scan_error_exposed_unexpected_detail",
                    )
                else:
                    require(False, "root_listing_failure_was_treated_as_a_partial_scan")
                click_tree_refresh(root, panel, scope_refresh, "workspace_scan_error_refresh_unreachable")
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

        click_tree_refresh(root, panel, scope_refresh, "workspace_scan_recovery_refresh_unreachable")
        root_a_row = panel.root_iid_by_path[panel._key(root_a)]
        require(
            panel.active_root == root_a
            and panel.tree.item(root_a_row, "values")[1] == "Selected root"
            and panel.details_var.get() != "This workspace folder could not be read. Refresh to try again."
            and (root_a, file_a, False) in panel.path_by_iid.values(),
            "workspace_root_scan_did_not_recover",
        )
        verify_workspace_tree_refresh(root, panel, root_a, file_json, file_a)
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
        # OpenAI-Codex_SourceCode05: confirm the refusal came from both expected dialogs.
        require(not (dialogs.open_files or dialogs.confirmations or dialogs.unexpected),
                "sqlite_import_refusal_prompts_not_consumed")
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
        require(not (dialogs.open_files or dialogs.confirmations or dialogs.unexpected),
                "sqlite_import_acceptance_prompts_not_consumed")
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

        closing_database = snapshot_workspace_tab(panel, database_panel.tab)
        before_database_close_steps = (tuple(history.for_game(game_a)), tuple(history.for_game(game_b)))
        database_before_close = database_path.read_bytes()
        click(find_button(database_panel.frame, "Close tab", stage="sqlite_close_tab"), root,
              "sqlite_close_tab_button_unreachable")
        require(database_key not in panel.database_panels, "sqlite_tab_did_not_close")
        require_workspace_tab_released(panel, closing_database)
        require(database_path.read_bytes() == database_before_close
                and before_database_close_steps == (tuple(history.for_game(game_a)), tuple(history.for_game(game_b))),
                "workspace_lifetime_database_close_changed_data")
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
        require_step_labels(panel.step_views[game_a], history, game_a, {
            "save_text": ("saved", "Saved learning-data file", "Saved"),
            "edit_draft": ("draft", "Edited draft", "Draft"),
        }, "json_draft_and_saved_steps_not_visible")
        current_steps = panel.step_views[game_a]
        verify_steps_language_switch(root, current_steps, history, game_a)
        closing_steps = snapshot_workspace_tab(panel, current_steps.tab)
        before_steps_close = (tuple(history.for_game(game_a)), tuple(history.for_game(game_b)))
        click(find_button(current_steps.frame, "Close Steps", stage="workspace_lifetime_steps_close"), root,
              "workspace_lifetime_steps_close_unreachable")
        require_workspace_tab_released(panel, closing_steps)
        require(before_steps_close == (tuple(history.for_game(game_a)), tuple(history.for_game(game_b))),
                "workspace_lifetime_steps_close_changed_history")
        select_root(panel, root_a, root)
        click(panel.action_buttons["Steps"], root, "workspace_lifetime_steps_reopen_unreachable")
        require(rows_in_steps_view(panel.step_views[game_a]) == visible_a
                and before_steps_close == (tuple(history.for_game(game_a)), tuple(history.for_game(game_b))),
                "workspace_lifetime_steps_reopen_changed_history")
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
        verify_loaded_profile_editor_keyboard(root, panel, file_json, profile_text)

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
        closing_json = snapshot_workspace_tab(panel, reopened_json["tab"])
        click(panel.action_buttons["Close tab"], root, "reconnected_json_close_button_unreachable")
        require_workspace_tab_released(panel, closing_json)
        require(file_json.read_bytes() == edited_profile_text.encode("utf-8")
                and len(fresh_history.for_game(game_a)) == saved_reconnect_step_count,
                "workspace_lifetime_saved_close_changed_data")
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
        verify_multiselect_context_dismissal(root, panel, root_a, (file_a, file_json), fresh_history, game_a)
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
        verify_workspace_responsive_import(root, base)
        if callback_errors:
            raise VerificationFailure("tk_callback_exception", callback_errors[0][1])
    finally:
        try:
            if root is not None:
                root.destroy()
        finally:
            temporary.cleanup()


def _run_workspace_with_unraisable_guard() -> None:
    # OpenAI-Codex_SourceCode03: observe only this acceptance run and retain no exception objects.
    import gc

    failures = []
    previous_hook = sys.unraisablehook

    def record_unraisable(event):
        name = getattr(event.object, "__qualname__", "")
        failures.append("tk_variable" if name == "Variable.__del__" else "other")
        previous_hook(event)

    sys.unraisablehook = record_unraisable
    try:
        try:
            if sys.platform == "linux":
                run_hosted_linux_workspace()
            else:
                runner_temp = verify_hosted_gate()
                run_hosted_ui_acceptance(runner_temp)
        finally:
            # The workspace and its Tk root have been torn down on the main thread.
            gc.collect()
        require(not failures, "workspace_tk_variable_unraisable" if "tk_variable" in failures
                else "workspace_unraisable")
    finally:
        sys.unraisablehook = previous_hook


def main() -> int:
    try:
        _run_workspace_with_unraisable_guard()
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
    print("WORKSPACE_UI_CHECK:background_import_cancel_and_commit")
    print("WORKSPACE_EXPORT_UI_OK")
    print("WORKSPACE_TREE_REFRESH_UI_OK synthetic=1")
    print("WORKSPACE_ANALYSIS_UI_OK synthetic=1")
    print("WORKSPACE_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode05
