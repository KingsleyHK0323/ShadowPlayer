"""Read one local ZIP snapshot away from Tk. OpenAI-Codex_SourceCode02."""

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
    """The ZIP could not be read within the allowed wait."""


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


def _show_progress(window, cancel):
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
        ttk.Label(strip, text=_READING_TEXT[language], style="Muted.TLabel").pack(side="left")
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


def _wait_for_read(parent, window, slot, reader, args, current):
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
                    strip = _show_progress(window, cancel)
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
        raise ZipReadCancelled("ZIP read cancelled.")
    if status == "timeout" or (status == "complete" and monotonic() >= deadline):
        raise ZipReadFailed("ZIP verification timed out.")
    outcome = slot.result()
    if status != "complete" or outcome is None or outcome[0] is not True:
        raise ZipReadFailed("ZIP verification failed.")
    return outcome[1]


def read_zip_responsively(parent, reader, *args, current):
    """Return the result of a module-level, read-only reader on immutable arguments.

    Call on the main thread with a Tk widget and a pure UI validity predicate.
    The reader owns its file handles and returns only the data for review. A
    cancelled or timed-out wait does not interrupt the underlying file read.
    """
    global _active_read
    if current_thread() is not main_thread():
        raise ZipReadFailed("ZIP reads must be requested on the main thread.")
    if (type(reader) is not FunctionType or reader.__qualname__ != reader.__name__
            or reader.__closure__ is not None or any(type(value) not in _DATA_TYPES for value in args)):
        raise ZipReadFailed("Invalid ZIP reader or arguments.")
    with _SLOT_LOCK:
        if _active_read is not None:
            raise ZipReadBusy("A ZIP read is already in progress.")
        _active_read = slot = _ReadSlot()

    try:
        if not _is_current(parent, current):
            raise ZipReadCancelled("ZIP read cancelled.")
        try:
            window = parent.winfo_toplevel()
            return _wait_for_read(parent, window, slot, reader, args, current)
        except (tk.TclError, KeyError):
            if not _is_current(parent, current):
                raise ZipReadCancelled("ZIP read cancelled.") from None
            raise ZipReadFailed("ZIP verification failed.") from None
    finally:
        slot.discard(leave=True)
