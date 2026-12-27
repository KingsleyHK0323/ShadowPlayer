"""Copy reviewed workspace imports while Tk stays responsive. OpenAI-Codex_SourceCode04."""

from concurrent.futures import Future
from pathlib import Path
from threading import Lock, Thread, current_thread, main_thread
import tkinter as tk
from tkinter import ttk

from shadowplayer_worker.workspace.learning_workspace import (
    WorkspaceConflict,
    WorkspaceError,
    WorkspaceTransferPlan,
)

from .locale_import import text
from .review_layout import bind_review_text_tab


class ImportBusy(ValueError):
    """An import still owns the worker slot."""


class ImportCommittedWarning(ValueError):
    """The copies were saved, but the history or view needs attention."""

    def __init__(self, targets: tuple[Path, ...]) -> None:
        self.targets = targets
        super().__init__(text("Import copies are saved. Review history and refresh the workspace."))


_IMPORT_SLOT = Lock()
_POLL_MS = 25
_BATCH_MS = 1


def import_in_progress() -> bool:
    """Check whether the import slot is busy without reserving it."""
    return _IMPORT_SLOT.locked()


def _run_worker(result, work, arguments):
    try:
        value = work(*arguments)
    except BaseException as error:
        result.set_exception(error)
    else:
        result.set_result(value)


def _start_work(work, *arguments, durable=False):
    result = Future()
    worker = Thread(target=_run_worker, args=(result, work, arguments), daemon=not durable)
    try:
        worker.start()
    except RuntimeError:
        raise WorkspaceError(text("The import worker could not start.")) from None
    return result


def _pump_pending_commit(owner, pending):
    """Keep a live Tk interpreter responsive after the import dialog stops waiting."""
    # OpenAI-Codex_SourceCode02: The owner's root outlives a destroyed child dialog.
    root = owner._root()
    timer = None

    def wake():
        nonlocal timer
        timer = None

    try:
        while not pending.done() and root.winfo_exists():
            if timer is None:
                timer = root.after(_POLL_MS, wake)
            # Process one event. The timer bounds the wait even when Tk is idle.
            root.tk.dooneevent(0)
    except tk.TclError:
        # Tcl may shut down while dispatching an event. The worker still owns the write.
        pass
    finally:
        if timer is not None:
            try:
                root.after_cancel(timer)
            except tk.TclError:
                pass


def _require_context(current):
    if current() is not True:
        raise WorkspaceConflict(text("The import destination or view changed. Start the import again."))


def _preview(plan):
    sections = [
        text("Destination: {0}", plan.destination),
        text("Items: {0} · Files: {1} · Bytes: {2}", len(plan.items), plan.total_files, plan.total_bytes),
        text("Sources stay in place. Existing items will not be overwritten."),
    ]
    sections.extend(
        text("Source: {0}\nCopy to: {1}", item.source, plan.destination / item.name)
        for item in plan.items
    )
    return "\n\n".join(sections)


class _ImportDialog:
    def __init__(self, parent):
        self.owner = parent.winfo_toplevel()
        self.window = tk.Toplevel(self.owner, name="learning_import_dialog")
        self.closed = False
        self.cancelled = False
        self.approved = False
        self.can_cancel = True
        self._signal = None
        self._status_width = 0
        try:
            self._build()
        except BaseException:
            self.close()
            raise

    def _build(self):
        window = self.window
        window.title(text("Import learning data"))
        window.transient(self.owner)
        width = max(1, window.winfo_screenwidth() - 40)
        height = max(1, window.winfo_screenheight() - 80)
        window.geometry(f"{min(680, width)}x{min(450, height)}")
        window.minsize(min(360, width), min(240, height))
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        body = ttk.Frame(window, name="body", padding=10)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        self.status = ttk.Label(body, name="status", anchor="w")
        self.status.grid(row=0, column=0, columnspan=2, sticky="ew")
        body.bind("<Configure>", self._wrap_status, add="+")
        self.progress = ttk.Progressbar(body, name="progress", mode="indeterminate")
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", pady=6)
        self.progress.grid_remove()

        self.summary = tk.Text(body, name="summary", width=1, height=1, wrap="word", takefocus=True)
        self.scrollbar = ttk.Scrollbar(body, name="summary_scroll", command=self.summary.yview)
        self.summary.configure(yscrollcommand=self.scrollbar.set)
        self.summary.grid(row=2, column=0, sticky="nsew")
        self.scrollbar.grid(row=2, column=1, sticky="ns")
        self.summary.grid_remove()
        self.scrollbar.grid_remove()
        bind_review_text_tab(self.summary)

        actions = ttk.Frame(body, name="actions")
        actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(8, 0))
        self.confirm = ttk.Button(actions, name="confirm", text=text("Copy items"), command=self._approve,
                                  state="disabled")
        self.cancel = ttk.Button(actions, name="cancel", text=text("Cancel"), command=self._cancel,
                                 default="active")
        self.confirm.pack(side="left", padx=(0, 6))
        self.cancel.pack(side="left")
        for button in (self.confirm, self.cancel):
            button.bind("<Return>", self._invoke_focused, add="+")
        window.protocol("WM_DELETE_WINDOW", self._cancel)
        window.bind("<Escape>", self._cancel)
        window.bind("<Destroy>", self._on_destroy, add="+")
        window.wait_visibility()
        if not self.closed and not self.cancelled:
            window.grab_set()
            self.cancel.focus_set()

    def _wrap_status(self, event):
        width = max(1, event.width - 20)
        if width != self._status_width:
            self._status_width = width
            self.status.configure(wraplength=width)

    @staticmethod
    def _invoke_focused(event):
        event.widget.invoke()
        return "break"

    def _on_destroy(self, event):
        if event.widget is self.window:
            self.closed = True
            self._wake()

    def _wake(self):
        if self._signal is not None:
            self._signal.set(True)

    def _cancel(self, _event=None):
        if self.can_cancel:
            self.cancelled = True
            self._wake()
        return "break"

    def _approve(self):
        # OpenAI-Codex_SourceCode02: Let the poll recheck context and complete the review wait.
        self.approved = True

    def progress_phase(self, status, *, cancellable=False):
        self.can_cancel = cancellable
        self.confirm.configure(state="disabled")
        self.cancel.configure(state="normal" if cancellable else "disabled")
        self.status.configure(text=text(status))
        self.progress.grid()
        self.progress.start(80)

    def review(self, plan):
        self.progress.stop()
        self.progress.grid_remove()
        self.status.configure(text=text("Review the copies before importing."))
        self.summary.insert("1.0", _preview(plan))
        self.summary.configure(state="disabled")
        self.summary.grid()
        self.scrollbar.grid()
        self.confirm.configure(state="normal")
        self.cancel.focus_set()

    def wait(self, ready, *, current=None, interval=_POLL_MS):
        """Pump Tk events and propagate errors from scheduled checks."""
        signal = tk.BooleanVar(master=self.owner, value=False)
        self._signal = signal
        timer = None
        complete = False
        failure = None

        def poll():
            nonlocal timer, complete, failure
            timer = None
            try:
                if self.closed or self.cancelled:
                    self._wake()
                    return
                if current is not None:
                    _require_context(current)
                complete = ready() is True
                if not complete:
                    timer = self.owner.after(interval, poll)
                    return
            except BaseException as error:
                failure = error
            self._wake()

        try:
            if not self.closed and not self.cancelled:
                timer = self.owner.after(0, poll)
                self.owner.wait_variable(signal)
        finally:
            self._signal = None
            if timer is not None:
                try:
                    self.owner.after_cancel(timer)
                except tk.TclError:
                    pass
        if failure is not None:
            raise failure
        return complete and not (self.closed or self.cancelled)

    def close(self):
        try:
            if not self.closed:
                self.window.destroy()
        except tk.TclError:
            pass


def run_import_dialog(
    parent, *, preflight, confirm_context, commit, on_committed, scan, publish, current,
) -> tuple[Path, ...] | None:
    """Review a planned import and wait for its outcome on the main thread.

    The three worker callbacks are trusted file and data functions. Bind their
    inputs before calling and keep all Tk objects and access on the main thread.
    Each step from the publish iterator must do one bounded batch of Tk work.
    """
    if current_thread() is not main_thread():
        raise WorkspaceError(text("Workspace imports must start on the main thread."))
    if not _IMPORT_SLOT.acquire(blocking=False):
        raise ImportBusy(text("A workspace import is already in progress."))

    dialog = pending = None
    try:
        _require_context(current)
        dialog = _ImportDialog(parent)
        if dialog.closed or dialog.cancelled:
            return None
        _require_context(current)
        dialog.progress_phase("Checking items to import…", cancellable=True)
        pending = _start_work(preflight)
        if not dialog.wait(pending.done, current=current):
            return None
        plan = pending.result()
        if not isinstance(plan, WorkspaceTransferPlan) or not plan.items:
            raise WorkspaceError(text("No valid items are available to import."))
        _require_context(current)
        dialog.review(plan)
        if not dialog.wait(lambda: dialog.approved, current=current):
            return None
        _require_context(current)
        if confirm_context(plan) is not True:
            raise WorkspaceConflict(text("The import destination or view changed. Start the import again."))
        if dialog.closed or dialog.cancelled:
            return None
        dialog.progress_phase("Copying reviewed items…")
        _require_context(current)
        expected_targets = tuple(plan.destination / item.name for item in plan.items)

        pending = _start_work(commit, plan, durable=True)
        try:
            wait_completed = dialog.wait(pending.done) and pending.done()
        except BaseException:
            wait_completed = False
        if not pending.done():
            _pump_pending_commit(dialog.owner, pending)
        # With Tk gone, wait for the durable write's actual outcome without dispatching UI events.
        targets = pending.result()
        if (type(targets) is not tuple or not targets
                or any(not isinstance(path, Path) for path in targets) or targets != expected_targets):
            raise WorkspaceError(text(
                "The import result could not be verified. Check the destination before importing again."
            ))

        try:
            on_committed(plan, targets)
            if not wait_completed:
                raise ImportCommittedWarning(targets)
            _require_context(current)
            dialog.progress_phase("Refreshing the workspace…")
            pending = _start_work(scan)
            if not dialog.wait(pending.done, current=current):
                raise ImportCommittedWarning(targets)
            result = pending.result()
            _require_context(current)
            batches = publish(result)

            def next_batch():
                try:
                    next(batches)
                except StopIteration:
                    return True
                return False

            if not dialog.wait(next_batch, current=current, interval=_BATCH_MS):
                raise ImportCommittedWarning(targets)
            _require_context(current)
            dialog.close()
            dialog = None
        except ImportCommittedWarning:
            raise
        except BaseException:
            raise ImportCommittedWarning(targets) from None
        return targets
    finally:
        try:
            if dialog is not None:
                try:
                    dialog.close()
                except Exception:
                    pass
        finally:
            if pending is None or pending.done():
                _IMPORT_SLOT.release()
            else:
                pending.add_done_callback(lambda _result: _IMPORT_SLOT.release())
