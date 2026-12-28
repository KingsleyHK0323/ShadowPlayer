"""Read local snapshots away from Tk. OpenAI-Codex_SourceCode02."""

from pathlib import PosixPath, PurePosixPath, PureWindowsPath, WindowsPath
from threading import Lock, Thread, current_thread, main_thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from types import FunctionType

from . import display_language


class ZipReadCancelled(Exception):
    """The requester closed, cancelled, or no longer owns the result."""


class ZipReadBusy(Exception):
    """A ZIP read still owns the single worker slot."""


class ZipReadFailed(ValueError):
    """A local read could not be completed within the allowed wait."""


class WorkspaceReadTimeout(ZipReadFailed):
    """The workspace read exceeded the shared wait limit."""


_POLL_MS = 25
_SHOW_AFTER_SECONDS = 0.2
_TIMEOUT_SECONDS = 30.0
_READING_TEXT = {
    "en-US": "Verifying ZIP…",
    "en-GB": "Verifying ZIP…",
    "zh-HK": "正在核實 ZIP…",
    "zh-TW": "正在驗證 ZIP…",
    "zh-CN": "正在验证 ZIP…",
}
_DATA_TYPES = (str, bytes, int, float, bool, type(None), PosixPath, WindowsPath,
               PurePosixPath, PureWindowsPath)
_SLOT_LOCK = Lock()
_active_read = None


# OpenAI-Codex_SourceCode04: observe the slot without waiting for a worker or its lock.
def read_in_progress() -> bool:
    """Report a reserved ZIP slot, treating an in-flight slot update as busy."""
    if not _SLOT_LOCK.acquire(blocking=False):
        return True
    try:
        return _active_read is not None
    finally:
        _SLOT_LOCK.release()


class _ReadSlot:
    """The worker receives only this mailbox, a reader, and its arguments."""

    def __init__(self):
        self.started = False
        self.finished = False
        self.waiting = True
        self.accepting = True
        self.outcome = None

    def complete(self, outcome):
        global _active_read
        with _SLOT_LOCK:
            self.finished = True
            if self.accepting:
                self.outcome = outcome
            if not self.waiting:
                _active_read = None

    def result(self):
        with _SLOT_LOCK:
            return self.outcome

    def discard(self, *, leave=False):
        global _active_read
        with _SLOT_LOCK:
            self.accepting = False
            outcome, self.outcome = self.outcome, None
            if leave:
                self.waiting = False
                if not self.started or self.finished:
                    _active_read = None
        # Release a stored payload after dropping the lock.
        del outcome


def _read_worker(slot, reader, args):
    try:
        result = reader(*args)
    except BaseException:
        # Even a reader that terminates its thread must not leak a traceback.
        slot.complete((False, None))
    else:
        slot.complete((True, result))


def _is_current(parent, current):
    try:
        return bool(parent.winfo_exists()) and current() is True
    except Exception:
        return False


def _prepend_binding(window, sequence, callback, substitutions=""):
    # Existing Escape handling returns Tcl break. Run our cancellation before it.
    existing = window.bind(sequence)
    token = window.register(callback)
    binding = token + substitutions
    try:
        window.bind(sequence, binding + "\n" + existing)
    except tk.TclError:
        window.deletecommand(token)
        raise

    def remove():
        try:
            live = window.bind(sequence)
            kept = "".join(line for line in live.splitlines(keepends=True)
                           if line.rstrip("\n") != binding)
            if kept != live:
                window.bind(sequence, kept)
        except tk.TclError:
            pass  # The toplevel may already be destroyed.
        try:
            window.deletecommand(token)
        except (tk.TclError, ValueError):
            pass

    return remove


def _show_progress(window, cancel, *, workspace=False):
    grid_children = window.grid_slaves()
    packed = window.pack_slaves()
    if not grid_children and not packed and window.place_slaves():
        # This layout has no reserved strip for non-overlapping progress.
        return None
    strip = ttk.Frame(window, style="Panel.TFrame", padding=(8, 4))
    try:
        language = display_language.current()
        ttk.Button(strip, text=display_language.text("Cancel", language),
                   command=cancel).pack(side="right")
        caption = display_language.text("Analyzing workspace…", language) if workspace else _READING_TEXT[language]
        ttk.Label(strip, text=caption, style="Muted.TLabel").pack(side="left")
        if grid_children:
            columns, rows = window.grid_size()
            strip.grid(row=rows, column=0, columnspan=max(1, columns), sticky="ew")
        elif packed:
            strip.pack(side="bottom", fill="x", before=packed[0])
        else:
            strip.pack(side="bottom", fill="x")
    except Exception:
        strip.destroy()
        raise
    return strip


def _wait_for_read(parent, window, slot, reader, args, current, *, workspace=False):
    started_at = monotonic()
    deadline = started_at + _TIMEOUT_SECONDS
    show_after = started_at + _SHOW_AFTER_SECONDS
    done = tk.BooleanVar(master=window)
    parent_path, window_path = str(parent), str(window)
    status = timer = strip = None
    progress_attempted = False
    removers = []

    def cancel_poll():
        nonlocal timer
        if timer is not None:
            token, timer = timer, None
            try:
                window.after_cancel(token)
            except tk.TclError:
                pass

    def finish(reason):
        nonlocal status
        if status is None:
            status = reason
            if reason != "complete":
                slot.discard()
            cancel_poll()
            done.set(True)

    def cancel():
        finish("cancelled")

    def on_destroy(path):
        if path == parent_path or path == window_path:
            cancel()

    def poll():
        nonlocal timer, strip, progress_attempted
        timer = None
        if status is not None:
            return
        try:
            if not _is_current(parent, current):
                cancel()
            elif monotonic() >= deadline:
                finish("timeout")
            elif slot.result() is not None:
                finish("complete")
            else:
                if not progress_attempted and monotonic() >= show_after:
                    progress_attempted = True
                    # OpenAI-Codex_SourceCode04: preserve the ZIP progress callback contract.
                    strip = (_show_progress(window, cancel, workspace=True) if workspace
                             else _show_progress(window, cancel))
                timer = window.after(_POLL_MS, poll)
        except Exception:
            finish("failed")

    try:
        removers.append(_prepend_binding(window, "<Destroy>", on_destroy, " %W"))
        removers.append(_prepend_binding(window, "<Escape>", cancel))
        worker = Thread(target=_read_worker, args=(slot, reader, args), daemon=True)
        slot.started = True
        try:
            worker.start()
        except Exception:
            slot.complete((False, None))
        poll()
        if status is None:
            window.wait_variable(done)
    except Exception:
        finish("failed")
    finally:
        if status is None:
            status = "failed"  # An interrupted wait must not re-arm a late callback.
        try:
            cancel_poll()
            for remove in reversed(removers):
                remove()
            if strip is not None:
                try:
                    strip.destroy()
                except tk.TclError:
                    pass
        finally:
            # OpenAI-Codex_SourceCode02: Break the poll closure's self-reference and release
            # the Tcl variable here on the UI thread, even if a callback or traceback survives.
            poll = None
            done = None

    if status == "cancelled" or not _is_current(parent, current):
        raise ZipReadCancelled("Workspace analysis cancelled." if workspace else "ZIP read cancelled.")
    if status == "timeout" or (status == "complete" and monotonic() >= deadline):
        if workspace:
            raise WorkspaceReadTimeout("Workspace analysis timed out.")
        raise ZipReadFailed("ZIP verification timed out.")
    outcome = slot.result()
    if status != "complete" or outcome is None or outcome[0] is not True:
        raise ZipReadFailed("Workspace analysis failed." if workspace else "ZIP verification failed.")
    return outcome[1]


# OpenAI-Codex_SourceCode04: share the bounded slot without changing ZIP behaviour.
def read_zip_responsively(parent, reader, *args, current):
    """Read a local ZIP snapshot with a cancellable UI wait."""
    return _read_responsively(parent, reader, args, current=current, workspace=False)


def read_workspace_responsively(parent, reader, *args, current):
    """Read workspace statistics using the same cancellable, single-reader slot."""
    return _read_responsively(parent, reader, args, current=current, workspace=True)


def _read_responsively(parent, reader, args, *, current, workspace):
    """Wait on the UI thread; the worker receives only the reader and immutable arguments."""
    global _active_read
    if current_thread() is not main_thread():
        raise ZipReadFailed("Reads must be requested on the main thread." if workspace else
                            "ZIP reads must be requested on the main thread.")
    if (type(reader) is not FunctionType or reader.__qualname__ != reader.__name__
            or reader.__closure__ is not None or any(type(value) not in _DATA_TYPES for value in args)):
        raise ZipReadFailed("Invalid workspace reader or arguments." if workspace else
                            "Invalid ZIP reader or arguments.")
    with _SLOT_LOCK:
        if _active_read is not None:
            raise ZipReadBusy("A workspace read is already in progress." if workspace else
                              "A ZIP read is already in progress.")
        _active_read = slot = _ReadSlot()

    try:
        if not _is_current(parent, current):
            raise ZipReadCancelled("Workspace analysis cancelled." if workspace else "ZIP read cancelled.")
        try:
            window = parent.winfo_toplevel()
            if workspace:
                return _wait_for_read(parent, window, slot, reader, args, current, workspace=True)
            return _wait_for_read(parent, window, slot, reader, args, current)
        except (tk.TclError, KeyError):
            if not _is_current(parent, current):
                raise ZipReadCancelled("Workspace analysis cancelled." if workspace else "ZIP read cancelled.") from None
            raise ZipReadFailed("Workspace analysis failed." if workspace else "ZIP verification failed.") from None
    finally:
        slot.discard(leave=True)
