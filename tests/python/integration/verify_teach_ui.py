"""Verify one synthetic Signal Catch Teach-to-Imitate ZIP roundtrip in Tk.

This check is inert when imported. It uses the real app shell, embedded Teach
and Imitate controls, bound Tk key handlers, PlayStyle training, and learning
ZIP export/load code. Only window enumeration, physical device input, canvas
capture, synthetic Tk decision events, file dialogs, and provider transports are
replaced. Synthetic notice events are test inputs and do not represent human
consent; the optional remember setting stays off.
After the hosted guard, focus is requested once for each mapped, viewable
test-owned Tk main root. The check sends no system keyboard or pointer input.
Reachability checks cover mapped widgets inside the Tk ancestor client-area
hierarchy. Calling invoke() does not establish monitor visibility or physical
clickability.

Signature: OpenAI-Codex_qa_teach_flow
Signature: OpenAI-Codex_SourceCode01
Signature: OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from functools import wraps
from io import BytesIO, StringIO
import gc
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from threading import Event, Lock, get_ident
from zipfile import ZipFile


UI_TIMEOUT_MS = 80_000
TOTAL_TIMEOUT_SECONDS = 190.0
POLL_INTERVAL_MS = 5
TRAIN_RIGHT_ROWS = 20
TRAIN_LEFT_ROWS = 6
EXPECTED_DX = 30.0
EXPECTED_DY = 105.0
TEACH_COMPLETE_STATUS = (
    "Round complete. The score shows catches for this round. "
    "PlayStyle is ready. Open Imitate to try it."
)
SHELL_PAGE_IDS = {
    "Home": "home", "Game Monitor": "monitor", "Teach · Signal Catch": "teach",
    "Imitate · Signal Catch": "imitate", "AI assist": "ai_assist",
    "Learning data": "learning_data",
}
SHELL_NAV_LABELS = ("Home", "Game Monitor", "Teach", "Imitate", "AI assist", "Learning data")


class _CheckFailure(RuntimeError):
    def __init__(self, stage: str, code: str, line: int) -> None:
        super().__init__(code)
        self.stage = stage
        self.code = code
        self.line = line


def _check(condition: bool, stage: str, code: str) -> None:
    if condition is not True:
        raise _CheckFailure(stage, code, sys._getframe(1).f_lineno)


# OpenAI-Codex_SourceCode05: observe file I/O and validation without giving the worker Tk state.
class _ZipReloadProbe:
    def __init__(self, path, deadline, read_project, read_archive, build_preview):
        self._path = path
        self._deadline = deadline
        self._ui_thread = get_ident()
        self._read_project = read_project
        self._read_archive = read_archive
        self._build_preview = build_preview
        self._lock = Lock()
        self._entered = Event()
        self._release = Event()
        self._closed = Event()
        self._reads = 0
        self._previews = 0
        self._preview_built = False
        self._reader_thread = None
        self._archive_started = False
        self._archive_complete = False
        self._result = None
        self._failure_code = None
        self._heartbeat_seen = False

    def _note_failure(self, code):
        with self._lock:
            if self._failure_code is None:
                self._failure_code = code

    def _reject(self, code):
        self._note_failure(code)
        raise ValueError(code)

    def read(self, path):
        with self._lock:
            self._reads += 1
            first_read = self._reads == 1
        if not first_read:
            self._reject("ZIP_READER_CALLED_MORE_THAN_ONCE")
        if get_ident() == self._ui_thread:
            self._reject("ZIP_READER_ON_UI_THREAD")
        if Path(path) != self._path:
            self._reject("ZIP_READER_PATH_MISMATCH")
        self._entered.set()
        if (not self._release.wait(max(0.0, self._deadline - time.monotonic()))
                or time.monotonic() >= self._deadline):
            self._reject("ZIP_READ_HEARTBEAT_TIMEOUT")
        if self._closed.is_set():
            self._reject("ZIP_READ_PROBE_CLOSED")
        with self._lock:
            self._reader_thread = get_ident()
        try:
            result = self._read_project(path)
        except Exception:
            self._note_failure("ZIP_READ_PROJECT_FAILED")
            raise
        with self._lock:
            if self._archive_complete:
                self._result = result
                return result
        self._reject("ZIP_ARCHIVE_READ_NOT_OBSERVED")

    def read_archive(self, path):
        if get_ident() != self._reader_thread:
            self._reject("ZIP_ARCHIVE_READ_OUTSIDE_WORKER")
        if Path(path) != self._path:
            self._reject("ZIP_ARCHIVE_READ_PATH_MISMATCH")
        with self._lock:
            first_archive_read = not self._archive_started
            self._archive_started = True
        if not first_archive_read:
            self._reject("ZIP_ARCHIVE_READ_MORE_THAN_ONCE")
        try:
            data = self._read_archive(path)
        except Exception:
            self._note_failure("ZIP_ARCHIVE_READ_FAILED")
            raise
        with self._lock:
            self._archive_complete = True
        return data

    def preview(self, review, *args, **kwargs):
        if get_ident() != self._ui_thread:
            self._reject("ZIP_PREVIEW_OFF_UI_THREAD")
        with self._lock:
            self._previews += 1
            same_read = (self._reads == 1 and self._previews == 1
                         and self._result is not None and review is self._result)
        if not self._heartbeat_seen or not same_read:
            self._reject("ZIP_PREVIEW_NOT_FROM_SINGLE_READ")
        try:
            preview = self._build_preview(review, *args, **kwargs)
        except Exception:
            self._note_failure("ZIP_PREVIEW_BUILD_FAILED")
            raise
        with self._lock:
            self._preview_built = True
        return preview

    def heartbeat(self, preview_exists):
        _check(get_ident() == self._ui_thread, "RELOAD", "ZIP_HEARTBEAT_OFF_UI_THREAD")
        if preview_exists:
            self.require_review()
        elif self._entered.is_set() and not self._release.is_set():
            self._heartbeat_seen = True
            self._release.set()

    def diagnostic_code(self, decision, *, timed_out, chooser_calls, dialog_phase):
        """Identify the first missing checkpoint without exposing any fixture data."""
        with self._lock:
            if self._failure_code is not None:
                detail = self._failure_code
            elif chooser_calls == 0:
                detail = "CHOOSER_NOT_USED"
            elif chooser_calls != 1:
                detail = "CHOOSER_COUNT"
            elif not self._entered.is_set():
                detail = "READ_NOT_ENTERED"
            elif not self._heartbeat_seen:
                detail = "HEARTBEAT_MISSING"
            elif self._reader_thread is None:
                detail = "WORKER_NOT_RESUMED"
            elif not self._archive_started:
                detail = "ARCHIVE_READ_NOT_ENTERED"
            elif not self._archive_complete:
                detail = "ARCHIVE_READ_PENDING"
            elif self._result is None:
                detail = "VALIDATION_PENDING"
            elif self._previews == 0:
                detail = "PREVIEW_NOT_STARTED"
            elif not self._preview_built:
                detail = "PREVIEW_NOT_BUILT"
            else:
                detail = dialog_phase
        action = "CANCEL" if decision == "cancel" else "CONFIRM"
        outcome = "WAIT" if timed_out else "RETURN"
        return f"RELOAD_{action}_{outcome}_{detail}"

    def require_review(self):
        with self._lock:
            failure_code = self._failure_code
            observed_once = self._reads == 1 and self._previews == 1 and self._result is not None
            preview_built = self._preview_built
        _check(failure_code is None, "RELOAD", failure_code or "ZIP_READ_FAILED")
        _check(self._heartbeat_seen, "RELOAD", "ZIP_READ_HEARTBEAT_NOT_OBSERVED")
        _check(observed_once, "RELOAD", "ZIP_SINGLE_READ_PREVIEW_NOT_OBSERVED")
        _check(preview_built, "RELOAD", "ZIP_PREVIEW_BUILD_NOT_OBSERVED")

    def close(self):
        self._closed.set()
        self._release.set()


def _last_traceback_line(tb) -> int:
    line = 0
    while tb is not None:
        line = tb.tb_lineno
        tb = tb.tb_next
    return line


def _remember_failure(state: dict, failure: _CheckFailure) -> None:
    if state["failure"] is None:
        state["failure"] = failure


def _destroy_after_failure(root) -> None:
    try:
        root.after_idle(root.destroy)
    except Exception:
        pass


def _emit_failure(stage: str, code: str, line: int) -> int:
    print(f"TEACH_UI_FAILED stage={stage} code={code} line={line}", file=sys.stderr)
    return 1


def _validate_host() -> tuple[Path, Path]:
    _check(sys.platform == "win32", "HOST", "WINDOWS_REQUIRED")
    _check(len(sys.argv) == 1, "HOST", "ARGUMENTS_NOT_ALLOWED")
    _check(sys.flags.isolated == 1, "HOST", "ISOLATED_MODE_REQUIRED")
    _check(sys.flags.dont_write_bytecode == 1, "HOST", "NO_BYTECODE_MODE_REQUIRED")

    expected = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Windows",
        "SHADOWPLAYER_HOSTED_UI": "1",
    }
    for name, value in expected.items():
        _check(os.environ.get(name) == value, "HOST", "RUNNER_IDENTITY_MISMATCH")

    runner_temp_value = os.environ.get("RUNNER_TEMP")
    _check(isinstance(runner_temp_value, str) and bool(runner_temp_value),
           "HOST", "RUNNER_TEMP_REQUIRED")
    runner_temp = Path(runner_temp_value).resolve()
    _check(runner_temp.is_dir(), "HOST", "RUNNER_TEMP_UNAVAILABLE")
    workspace_value = os.environ.get("GITHUB_WORKSPACE")
    _check(isinstance(workspace_value, str) and bool(workspace_value),
           "HOST", "GITHUB_WORKSPACE_REQUIRED")
    try:
        source_root = Path(workspace_value).resolve(strict=True)
        script_path = Path(__file__).resolve(strict=True)
        expected_script = (
            source_root / "tests" / "python" / "integration" / "verify_teach_ui.py"
        ).resolve(strict=True)
        source_python = (source_root / "src" / "python").resolve(strict=True)
        app_entry = (
            source_python / "shadowplayer_worker" / "app" / "scope_preview.py"
        ).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise _CheckFailure(
            "HOST", "SOURCE_CHECKOUT_UNAVAILABLE", sys._getframe().f_lineno,
        ) from None
    _check(source_root.is_dir()
           and script_path.parents[3] == source_root
           and script_path == expected_script
           and source_python.is_dir()
           and app_entry.is_file(),
           "HOST", "SOURCE_CHECKOUT_UNAVAILABLE")
    return runner_temp, source_root


class _LinuxWallTimeout(BaseException):
    pass


def _verify_local_xvfb(display_name: str, authority: Path) -> None:
    """Check the process serving this local display before making any X11 request."""
    import re
    import socket
    import stat
    import struct

    display = re.fullmatch(r":([0-9]{1,5})(?:\.0)?", display_name)
    _check(display is not None, "X11", "LOCAL_DISPLAY_REQUIRED")
    try:
        info = authority.lstat()
        parent = authority.parent.lstat()
        private_parent = (stat.S_ISDIR(parent.st_mode) and parent.st_uid == os.getuid()
                          and parent.st_mode & 0o077 == 0)
        _check(authority.is_absolute() and authority.resolve(strict=True) == authority
               and stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
               and info.st_mode & 0o022 == 0
               and (info.st_mode & 0o077 == 0 or private_parent),
               "X11", "XAUTHORITY_NOT_PRIVATE")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(2)
            connection.connect(f"/tmp/.X11-unix/X{display.group(1)}")
            credentials = connection.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"),
            )
        pid, uid, _gid = struct.unpack("3i", credentials)
        _check(pid > 0 and uid == os.getuid(), "X11", "DISPLAY_PEER_NOT_OWNED")
        process = Path("/proc") / str(pid)
        _check(Path(os.readlink(process / "exe")) == Path("/usr/bin/Xvfb"),
               "X11", "XVFB_PROCESS_REQUIRED")
        with (process / "cmdline").open("rb") as arguments:
            raw = arguments.read(4097)
        _check(0 < len(raw) <= 4096 and raw.endswith(b"\0"), "X11", "XVFB_ARGUMENTS_INVALID")
        argv = raw[:-1].split(b"\0")
        pairs = tuple(zip(argv, argv[1:]))
        _check(os.fsencode(":" + display.group(1)) in argv
               and (b"-auth", os.fsencode(authority)) in pairs
               and (b"-nolisten", b"tcp") in pairs,
               "X11", "XVFB_ARGUMENTS_MISMATCH")
    except (OSError, ValueError, struct.error):
        raise _CheckFailure("X11", "XVFB_IDENTITY_UNAVAILABLE", sys._getframe().f_lineno) from None


def _validate_linux_host():
    _check(sys.platform == "linux" and sys.implementation.name == "cpython",
           "HOST", "LINUX_CPYTHON_REQUIRED")
    _check(len(sys.argv) == 1, "HOST", "ARGUMENTS_NOT_ALLOWED")
    _check(sys.flags.isolated == 1, "HOST", "ISOLATED_MODE_REQUIRED")
    _check(sys.flags.dont_write_bytecode == 1, "HOST", "NO_BYTECODE_MODE_REQUIRED")
    _check(os.environ.get("GITHUB_ACTIONS") == "true"
           and os.environ.get("GITHUB_REPOSITORY") == "KingsleyHK0323/ShadowPlayer"
           and os.environ.get("GITHUB_REF") == "refs/heads/Source_Code"
           and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
           and os.environ.get("RUNNER_OS") == "Linux"
           and os.environ.get("SHADOWPLAYER_HOSTED_UI") == "1",
           "HOST", "RUNNER_IDENTITY_MISMATCH")
    checkout = os.environ.get("GITHUB_WORKSPACE")
    _check(bool(checkout), "HOST", "GITHUB_WORKSPACE_REQUIRED")
    source = Path(checkout).resolve(strict=True)
    script = Path(__file__).resolve(strict=True)
    helpers = source / "tests" / "python" / "integration"
    helper = helpers / "verify_linux_shell.py"
    _check(script == helpers / "verify_teach_ui.py"
           and helper.is_file() and helper.resolve(strict=True) == helper,
           "HOST", "SOURCE_CHECKOUT_UNAVAILABLE")
    sys.path.insert(0, str(helpers))
    import verify_linux_shell as hosted_linux

    try:
        source_root, runner_temp = hosted_linux._validate_host()
        _check(source_root == source, "HOST", "SOURCE_CHECKOUT_UNAVAILABLE")
        _verify_local_xvfb(os.environ["DISPLAY"], Path(os.environ["XAUTHORITY"]))
        hosted_linux._verify_openbox(os.environ["DISPLAY"])
    except hosted_linux._CheckFailure as error:
        raise _CheckFailure(error.stage, error.code, error.line) from None
    return runner_temp, source_root, hosted_linux


def _install_linux_sandbox(hosted_linux, sandbox, runner_temp) -> None:
    _check(sandbox.parent == runner_temp and not sandbox.is_symlink(),
           "ISOLATION", "SANDBOX_OUTSIDE_RUNNER_TEMP")
    try:
        hosted_linux._install_private_environment(sandbox, runner_temp)
    except hosted_linux._CheckFailure as error:
        raise _CheckFailure(error.stage, error.code, error.line) from None
    for variable, relative in (
        ("HOME", "home"), ("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"),
        ("XDG_STATE_HOME", "state"), ("TMPDIR", "tmp"),
    ):
        path = sandbox / relative
        _check(os.environ.get(variable) == str(path) and path.is_dir()
               and path.resolve(strict=True) == path and path.stat().st_mode & 0o077 == 0,
               "ISOLATION", "PRIVATE_HOME_OR_XDG_INVALID")


def _widgets(root):
    pending = [root]
    while pending:
        parent = pending.pop()
        try:
            children = parent.winfo_children()
        except Exception:
            children = ()
        pending.extend(children)
        yield from children


def _buttons(root, label: str, *, include_unmapped: bool = False):
    from verify_shell_common import _caption_matches, displayed_text

    result = []
    top = root.winfo_toplevel()
    for widget in _widgets(root):
        try:
            visible_or_scoped = (
                widget.winfo_ismapped() == 1
                or (include_unmapped and widget.winfo_exists() == 1)
            )
            if (widget.winfo_class() in ("Button", "TButton")
                    and widget.winfo_toplevel() is top
                    and visible_or_scoped
                    and _caption_matches(displayed_text(widget), label)):
                result.append(widget)
        except Exception:
            continue
    return result

def _button(root, label: str, stage: str, code: str):
    from tkinter import TclError

    top_level = root is root.winfo_toplevel()
    if top_level and label in SHELL_NAV_LABELS:
        from verify_shell_common import navigation, open_navigation

        try:
            button = navigation(root, (label,))[label]
            open_navigation(root, button)
        except (AssertionError, KeyError, TclError) as error:
            raise _CheckFailure(
                stage, code + "_NAVIGATION_UNAVAILABLE", _last_traceback_line(error.__traceback__),
            ) from None
        matches = [button]
    else:
        matches = _buttons(root, label, include_unmapped=not top_level)
    _check(len(matches) == 1, stage, code + "_NOT_UNIQUE")
    button = matches[0]
    top = button.winfo_toplevel()
    _scroll_widget_into_view(top, button)
    _check(button.winfo_exists() == 1 and button.winfo_ismapped() == 1,
           stage, code + "_NOT_REACHABLE")
    _check(_reachable_in_root(top, button), stage, code + "_NOT_REACHABLE")
    _check(str(button.cget("state")) != "disabled", stage, code + "_DISABLED")
    return button


def _reachable_in_root(root, widget) -> bool:
    """Require the target bounds to fit inside every mapped ancestor client area."""
    try:
        if (root.winfo_ismapped() != 1 or root.winfo_viewable() != 1
                or widget.winfo_ismapped() != 1):
            return False
        target_left = widget.winfo_rootx()
        target_top = widget.winfo_rooty()
        target_right = target_left + widget.winfo_width()
        target_bottom = target_top + widget.winfo_height()
        if target_right <= target_left or target_bottom <= target_top:
            return False
        child = widget
        while child is not root:
            parent = child.master
            if (parent is None or parent.winfo_ismapped() != 1
                    or parent.winfo_viewable() != 1):
                return False
            parent_left = parent.winfo_rootx()
            parent_top = parent.winfo_rooty()
            parent_right = parent_left + parent.winfo_width()
            parent_bottom = parent_top + parent.winfo_height()
            if (parent_right <= parent_left or parent_bottom <= parent_top
                    or target_left < parent_left or target_top < parent_top
                    or target_right > parent_right or target_bottom > parent_bottom):
                return False
            child = parent
        return True
    except Exception:
        return False


def _scroll_widget_into_view(root, widget) -> None:
    """Use ancestor Canvas views to reveal a target before reachability checks."""
    canvases = []
    ancestor = widget.master
    while ancestor is not None and ancestor is not root:
        try:
            if ancestor.winfo_class() == "Canvas":
                canvases.append(ancestor)
        except Exception:
            pass
        ancestor = getattr(ancestor, "master", None)

    for canvas in canvases:
        try:
            root.update_idletasks()
            if (canvas.winfo_ismapped() != 1 or canvas.winfo_viewable() != 1
                    or canvas.winfo_width() <= 1 or canvas.winfo_height() <= 1):
                continue
            target_left = canvas.canvasx(widget.winfo_rootx() - canvas.winfo_rootx())
            target_top = canvas.canvasy(widget.winfo_rooty() - canvas.winfo_rooty())
            target_right = target_left + widget.winfo_width()
            target_bottom = target_top + widget.winfo_height()
            view_left = canvas.canvasx(0)
            view_top = canvas.canvasy(0)
            view_right = canvas.canvasx(canvas.winfo_width())
            view_bottom = canvas.canvasy(canvas.winfo_height())
            view_width = view_right - view_left
            view_height = view_bottom - view_top
            if (view_width <= 1 or view_height <= 1
                    or target_right - target_left > view_width
                    or target_bottom - target_top > view_height):
                continue

            raw_region = str(canvas.cget("scrollregion")).split()
            if len(raw_region) == 4:
                region = tuple(float(value) for value in raw_region)
            else:
                bounds = canvas.bbox("all")
                if bounds is None:
                    continue
                region = tuple(float(value) for value in bounds)
            region_left, region_top, region_right, region_bottom = region
            region_width = region_right - region_left
            region_height = region_bottom - region_top
            if region_width <= 0 or region_height <= 0:
                continue

            new_left = view_left
            if target_left < view_left:
                new_left = target_left
            elif target_right > view_right:
                new_left = target_right - view_width
            new_top = view_top
            if target_top < view_top:
                new_top = target_top
            elif target_bottom > view_bottom:
                new_top = target_bottom - view_height
            new_left = min(max(region_left, new_left), max(region_left, region_right - view_width))
            new_top = min(max(region_top, new_top), max(region_top, region_bottom - view_height))
            canvas.xview_moveto(min(1.0, max(0.0, (new_left - region_left) / region_width)))
            canvas.yview_moveto(min(1.0, max(0.0, (new_top - region_top) / region_height)))
            root.update_idletasks()
        except Exception:
            continue

def _page_from_title(root, shell, title: str, stage: str):
    """Verify the actual shell selection and find the heading inside that page only."""
    from tkinter import TclError

    from verify_shell_common import SELECTED_STYLE, _caption_matches, displayed_text

    page_id = SHELL_PAGE_IDS[title]
    _check(shell is not None and shell.root is root, stage, "PAGE_SHELL_OWNERSHIP")
    expected_pages = set(SHELL_PAGE_IDS.values())
    _check(set(shell.page_frames) == expected_pages and set(shell.nav_buttons) == expected_pages,
           stage, "PAGE_REGISTRY_MISMATCH")
    _check([key for key, button in shell.nav_buttons.items()
            if str(button.cget("style")) == SELECTED_STYLE] == [page_id],
           stage, "PAGE_NAV_SELECTION_MISMATCH")

    viewport = shell.host
    hosts = {}
    for key, content in shell.page_frames.items():
        host = content
        while host is not None and host.master is not viewport:
            host = host.master
        _check(host is not None and host.winfo_toplevel() is root
               and host.winfo_class() == "TFrame", stage, "PAGE_HOST_OWNERSHIP")
        hosts[key] = host
    _check(len(set(hosts.values())) == len(expected_pages)
           and set(hosts.values()) == set(viewport.winfo_children()),
           stage, "PAGE_HOST_REGISTRY_MISMATCH")
    _check([key for key, host in hosts.items() if host.winfo_ismapped() == 1] == [page_id],
           stage, "PAGE_HOST_MAPPING_MISMATCH")
    _check(_reachable_in_root(root, hosts[page_id]), stage, "PAGE_HOST_NOT_REACHABLE")

    page = shell.page_frames[page_id]
    _check(page.winfo_ismapped() == 1 and page.winfo_viewable() == 1,
           stage, "PAGE_CONTENT_NOT_VIEWABLE")
    try:
        headings = [
            widget for widget in _widgets(page)
            if widget.winfo_class() == "TLabel" and widget.winfo_toplevel() is root
            # OpenAI-Codex_SourceCode05: this page registers its existing heading.
            and str(widget.cget("style")) == "ContentHeading.Title.TLabel"
            and widget.winfo_ismapped() == 1 and widget.winfo_viewable() == 1
            and _caption_matches(displayed_text(widget), title)
        ]
    except TclError as error:
        raise _CheckFailure(
            stage, "PAGE_HEADING_READ_FAILED", _last_traceback_line(error.__traceback__),
        ) from None
    _check(bool(headings), stage, "PAGE_HEADING_MISSING")
    _check(len(headings) == 1, stage, "PAGE_HEADING_AMBIGUOUS")
    return page


def _require_active_navigation(root, label: str, stage: str, code: str):
    from verify_shell_common import SELECTED_STYLE

    button = _button(root, label, stage, code)
    _check(str(button.cget("style")) == SELECTED_STYLE,
           stage, code + "_NOT_ACTIVE")
    return button



def _embedded_status_text(root, controller, stage: str) -> str:
    # visual_play.main creates its status Label immediately after the mode heading.
    mode_titles = {
        "Teach": "Teach · Signal Catch",
        "Imitation": "Imitate · Signal Catch",
    }
    title = mode_titles.get(getattr(controller, "mode", None))
    _check(title is not None, stage, "EMBEDDED_STATUS_MODE_UNKNOWN")
    children = list(controller.widget.winfo_children())
    title_matches = []
    for index, widget in enumerate(children):
        try:
            if widget.winfo_class() != "Label":
                continue
            variable_name = str(widget.cget("textvariable"))
            if variable_name and str(root.getvar(variable_name)) == title:
                title_matches.append(index)
        except Exception:
            continue
    _check(len(title_matches) == 1, stage, "EMBEDDED_MODE_TITLE_NOT_UNIQUE")
    status_index = title_matches[0] + 1
    _check(status_index < len(children), stage, "EMBEDDED_STATUS_WIDGET_MISSING")
    status_widget = children[status_index]
    _check(status_widget.winfo_class() == "Label",
           stage, "EMBEDDED_STATUS_WIDGET_MISMATCH")
    status_variable = str(status_widget.cget("textvariable"))
    _check(bool(status_variable), stage, "EMBEDDED_STATUS_VARIABLE_MISSING")
    return str(root.getvar(status_variable))

def _canvas_for_page(page, controller, stage: str):
    _check(controller is not None and controller.widget in tuple(_widgets(page)),
           stage, "SIGNAL_CATCH_CONTROLLER_OUTSIDE_PAGE")
    matches = []
    for widget in _widgets(page):
        try:
            if (widget.winfo_class() == "Canvas"
                    and int(widget.cget("width")) == 480
                    and int(widget.cget("height")) == 300
                    and widget.winfo_toplevel() is page.winfo_toplevel()):
                matches.append(widget)
        except Exception:
            continue
    _check(len(matches) == 1, stage, "SIGNAL_CATCH_CANVAS_NOT_UNIQUE")
    canvas = matches[0]
    _check(canvas in tuple(_widgets(controller.widget)), stage, "SIGNAL_CATCH_CANVAS_OUTSIDE_CONTROLLER")
    _check(canvas.winfo_ismapped() == 1, stage, "SIGNAL_CATCH_CANVAS_NOT_REACHABLE")
    _check((canvas.winfo_width(), canvas.winfo_height()) == (480, 300),
           stage, "SIGNAL_CATCH_CANVAS_GEOMETRY_MISMATCH")
    _check(bool(canvas.bind("<KeyPress>")) and bool(canvas.bind("<KeyRelease>")),
           stage, "KEY_HANDLERS_NOT_BOUND")
    return canvas


def _find_notice_checkbox(root, label: str):
    matches = []
    for widget in _widgets(root):
        try:
            if (widget.winfo_class() == "TCheckbutton"
                    and str(widget.cget("text")) == label):
                matches.append(widget)
        except Exception:
            continue
    _check(len(matches) == 1, "NOTICE", "NOTICE_CHECKBOX_NOT_UNIQUE")
    return matches[0]


def _widget_variable_value(root, widget) -> bool:
    name = str(widget.cget("variable"))
    _check(bool(name), "NOTICE", "NOTICE_VARIABLE_MISSING")
    value = root.getvar(name)
    if type(value) is bool:
        return value
    serialized = str(value)
    _check(serialized in ("0", "1"), "NOTICE", "NOTICE_VARIABLE_INVALID")
    return serialized == "1"


# OpenAI-Codex_SourceCode01
def _canvas_clipping_code(root, canvas) -> str:
    """Report the first clipping ancestor without names or absolute coordinates."""
    from tkinter import TclError

    prefix = "SIGNAL_CATCH_CANVAS_CLIPPED"
    kinds = {"Canvas": "C", "TFrame": "F", "Frame": "F"}
    try:
        left, top = canvas.winfo_rootx(), canvas.winfo_rooty()
        right = left + canvas.winfo_width()
        bottom = top + canvas.winfo_height()
        ancestor = canvas.master
        for depth in range(1, 25):
            if ancestor is None:
                break
            kind = "R" if ancestor is root else kinds.get(ancestor.winfo_class(), "O")
            if ancestor.winfo_ismapped() != 1 or ancestor.winfo_viewable() != 1:
                return f"{prefix}_A{depth}_{kind}_UNMAPPED"
            x, y = ancestor.winfo_rootx(), ancestor.winfo_rooty()
            width, height = ancestor.winfo_width(), ancestor.winfo_height()
            clipped = (x - left, y - top, right - x - width, bottom - y - height)
            if min(width, height) <= 0 or any(pixels > 0 for pixels in clipped):
                dimensions = f"{min(9999, max(0, width))}x{min(9999, max(0, height))}"
                edges = "_".join(str(min(9999, max(0, pixels))) for pixels in clipped)
                return f"{prefix}_A{depth}_{kind}_{dimensions}_{edges}"
            if ancestor is root:
                break
            ancestor = ancestor.master
    except (AttributeError, TclError, TypeError, ValueError):
        pass
    return f"{prefix}_GEOMETRY_UNAVAILABLE"


def _check_focused_canvas_is_visible(root, canvas, stage: str) -> None:
    _check(root.focus_get() is canvas, stage, "SIGNAL_CATCH_CANVAS_LOST_FOCUS")
    if not _reachable_in_root(root, canvas):
        raise _CheckFailure(stage, _canvas_clipping_code(root, canvas), sys._getframe().f_lineno)


def _key(canvas, key: str, pressed: bool) -> None:
    event = "<KeyPress>" if pressed else "<KeyRelease>"
    canvas.event_generate(event, keysym=key)


def _pad_left(canvas, visual_play) -> float:
    matches = []
    for item in canvas.find_all():
        try:
            if (canvas.type(item) == "rectangle"
                    and str(canvas.itemcget(item, "fill")).casefold()
                    == str(visual_play.PAD).casefold()):
                matches.append(item)
        except Exception:
            continue
    _check(len(matches) == 1, "IMITATE", "PAD_NOT_UNIQUE")
    coords = canvas.coords(matches[0])
    _check(len(coords) == 4, "IMITATE", "PAD_COORDINATES_INVALID")
    return float(coords[0])


def _safe_child_path(parent: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(parent.resolve())
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _run_ui(runner_temp: Path, source_root: Path, *, linux=False, review_fixture=None, review_deadline=None):
    if review_fixture is not None:
        _check(review_deadline is not None and time.monotonic() < review_deadline,
               "TEACH_REVIEW", "NO_REMAINING_HOSTED_BUDGET")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    source_python = source_root / "src" / "python"
    entry = source_python / "shadowplayer_worker" / "app" / "scope_preview.py"
    _check(entry.is_file(), "IMPORT", "APP_ENTRY_MISSING")
    sys.path.insert(0, str(source_python))

    import tkinter as tk
    from tkinter import filedialog, messagebox
    from unittest.mock import patch

    from PIL import Image, ImageDraw
    from shadowplayer_worker.app import desktop_shell, privacy_notice_ui, scope_preview
    from shadowplayer_worker.devices import input_devices, window_action_win32
    from shadowplayer_worker.learning import learning_package
    from shadowplayer_worker.practice import visual_play
    from shadowplayer_worker.privacy import privacy_notice
    from shadowplayer_worker.providers import ai_assist, ollama_local

    if linux:
        from shadowplayer_worker.devices import linux_inputs, linux_windows, linux_xi2, window_action_linux
        native_linux_factory = linux_windows.LinuxWindows
        original_registered_tk = scope_preview._RegisteredTkModule.Tk

    state = {
        "failure": None,
        "launch_number": 0,
        "active_root": None,
        "destroyed_roots": [],
        "notice_acceptances": [],
        "notice_decisions": [],
        "notice_path": None,
        "preferences_path": None,
        "temporary_root": None,
        "zip_path": None,
        "controllers": {},
        "desktop_shells": {},
        "input_sessions": [],
        "pointer_bridge_native_attempts": 0,
        "pointer_session_attempts": 0,
        "capture_requests": 0,
        "save_dialog_calls": 0,
        "load_dialog_calls": 0,
        "confirmation_titles": [],
        "close_prompt_phases": [],
        "export_preview_seen": False,
        "export_rows": None,
        "export_sha256": None,
        "export_bytes": None,
        "archive_model": None,
        "model_before_restart": None,
        "rows_before_restart": None,
        "imitation_actions": [],
        "phase": None,
        "phase_steps": 0,
        "clear_stop_wait": 0,
        "replacement_frames_left": None,
        "deadline": 0.0,
        "overall_deadline": 0.0,
        "owned_linux_roots": [],
        "linux_registrations": {},
        "linux_backends": [],
        "linux_canvas_requests": 0,
        "linux_scroll_verified": False,
        "onboarding_started": None,
        "first_imitation_ms": None,
        "review_case": 0,
        "review_start_confirmations": 0,
    }

    class _SyntheticClock:
        def __init__(self) -> None:
            self.value = 0.0

        def monotonic(self) -> float:
            self.value += 0.003
            return self.value

    clock = _SyntheticClock()

    class _KeyboardOnlySession:
        def __init__(self):
            self.enabled_sources = {input_devices.SOURCE_KEYBOARD}
            self.unavailable_sources = frozenset()
            self.active = False
            self.last_control_values = ()
            self.last_control_value = 0.0
            self.last_control_at = 0.0
            self.last_pointer_conflict = False
            self.pointer_revision = 0
            self.bindings = {}
            self.status = {}
            self.selected_sources_are_unavailable = False
            self.poll_count = 0
            state["input_sessions"].append(self)

        @property
        def keyboard_enabled(self) -> bool:
            return input_devices.SOURCE_KEYBOARD in self.enabled_sources

        def poll(self, *, focused, canvas_handle, paddle_x, canvas_width):
            self.poll_count += 1
            if focused is not True:
                raise RuntimeError("Synthetic input was polled without canvas focus")
            _check(self.enabled_sources == {input_devices.SOURCE_KEYBOARD},
                   "ISOLATION", "NON_KEYBOARD_SESSION_POLL")
            return None

        def stop(self):
            self.active = False

        def configure(self, selected, bindings):
            _check(set(selected) == {input_devices.SOURCE_KEYBOARD},
                   "ISOLATION", "NON_KEYBOARD_SESSION_SELECTED")
            self.enabled_sources = {input_devices.SOURCE_KEYBOARD}
            self.bindings = dict(bindings)
            self.selected_sources_are_unavailable = False

        def _reject_pointer(self, *_args, **_kwargs):
            state["pointer_session_attempts"] += 1
            _check(False, "ISOLATION", "KEYBOARD_SESSION_POINTER_CALLBACK_ATTEMPTED")

        cancel_shared_pointer = _reject_pointer
        record_shared_pointer = _reject_pointer
        receive_pointer = _reject_pointer

    class _SyntheticPointerBridge:
        def __init__(self, *_args, **_kwargs):
            pass

        @property
        def attached(self):
            return False

        def install(self, *_args, **_kwargs):
            state["pointer_bridge_native_attempts"] += 1
            _remember_failure(
                state, _CheckFailure(
                    "ISOLATION", "NATIVE_POINTER_BRIDGE_ATTEMPTED",
                    sys._getframe(1).f_lineno,
                ),
            )
            raise RuntimeError("Native pointer bridge is disabled in this check")

        def uninstall(self):
            state["pointer_bridge_native_attempts"] += 1
            _remember_failure(
                state, _CheckFailure(
                    "ISOLATION", "NATIVE_POINTER_BRIDGE_ATTEMPTED",
                    sys._getframe(1).f_lineno,
                ),
            )
            raise RuntimeError("Native pointer bridge is disabled in this check")

    class _BlockedNativeDevice:
        def __init__(self, *_args, **_kwargs):
            _remember_failure(
                state, _CheckFailure(
                    "ISOLATION", "PHYSICAL_DEVICE_API_ATTEMPTED",
                    sys._getframe(1).f_lineno,
                ),
            )
            raise RuntimeError("Physical device APIs are disabled in this check")

    def _synthetic_frame():
        frame = Image.new("RGB", (480, 300), "#000000")
        painter = ImageDraw.Draw(frame)
        painter.ellipse((261, 159, 278, 176), fill=visual_play.SIGNAL)
        painter.rectangle((208, 268, 271, 277), fill=visual_play.PAD)
        return frame

    class _SyntheticCanvasCaptureWorker:
        def __init__(self, *, capture=None):
            self._linux_backend = getattr(capture, "__self__", None) if linux else None
            if linux:
                _check(type(self._linux_backend) is _OwnedLinuxWindowApi
                       and getattr(capture, "__func__", None) is _OwnedLinuxWindowApi.capture_canvas,
                       "ISOLATION", "LINUX_CANVAS_CAPTURE_ADAPTER_MISMATCH")
            else:
                _check(capture is None, "ISOLATION", "UNEXPECTED_CANVAS_CAPTURE_ADAPTER")
            self._generation = 0
            self._result = None
            self._closed = False

        @property
        def generation(self):
            return self._generation

        @property
        def busy(self):
            return False

        def request(self, window_handle, expected_size=None):
            _check(not self._closed, "CAPTURE", "CANVAS_CAPTURE_CLOSED")
            if linux:
                _check(expected_size == (480, 300), "ISOLATION", "LINUX_CAPTURE_SIZE_MISMATCH")
            else:
                _check(expected_size is None, "ISOLATION", "UNEXPECTED_CAPTURE_SIZE")
            _check(type(window_handle) is int and window_handle > 0,
                   "CAPTURE", "CANVAS_HANDLE_NOT_BOUND")
            if linux:
                self._linux_backend.verify_owned_canvas(window_handle)
                state["linux_canvas_requests"] += 1
            if self._result is not None:
                return False
            if state["replacement_frames_left"] == 0:
                # Accept the request without exposing a frame until the fixture releases it.
                self._result = (self._generation, None, None, None)
            else:
                self._result = (
                    self._generation, _synthetic_frame(), clock.monotonic(), None,
                )
            state["capture_requests"] += 1
            return True

        def poll(self):
            # OpenAI-Codex_SourceCode05: gate delivery only during the two replacement rounds.
            budget = state["replacement_frames_left"]
            if self._result is None or budget == 0:
                return None
            result = self._result
            if result[2] is None:
                _check(budget == 1, "CAPTURE", "DEFERRED_REPLACEMENT_FRAME_NOT_RELEASED")
                result = (result[0], _synthetic_frame(), clock.monotonic(), None)
            if budget is not None:
                state["replacement_frames_left"] = budget - 1
                state["replacement_frame_at"] = result[2]
            self._result = None
            return result

        def invalidate(self):
            self._generation += 1
            if self._result is not None:
                self._close_frame(self._result[1])
                self._result = None

        # OpenAI-Codex_SourceCode04: release pending synthetic frames on canvas destruction.
        def close(self):
            if not self._closed:
                self._closed = True
                self.invalidate()

        @staticmethod
        def _close_frame(frame):
            if frame is not None:
                frame.close()

    class _NoWindowApi:
        def targets(self):
            return ()

        def __getattr__(self, _name):
            _remember_failure(
                state, _CheckFailure("ISOLATION", "EXTERNAL_WINDOW_API_ATTEMPTED",
                                     sys._getframe(1).f_lineno),
            )
            raise RuntimeError("External window APIs are unavailable in this check")

    class _OwnedLinuxWindowApi(_NoWindowApi):
        """Allow only the production registration of tracked, synthetic Tk roots."""

        def __init__(self):
            self._registration_api = native_linux_factory()
            state["linux_backends"].append(self)

        def register_application_window(self, root):
            _check(root in state["owned_linux_roots"]
                   and root not in state["linux_registrations"]
                   and root.winfo_ismapped() == 1 and root.winfo_viewable() == 1,
                   "X11", "OWNED_TK_REGISTRATION_TARGET_INVALID")
            result = self._registration_api.register_application_window(root)
            _check(result is True, "X11", "OWNED_TK_REGISTRATION_FAILED")
            state["linux_registrations"][root] = self
            return True

        def region_available(self):
            return False

        def capture_canvas(self, *_args, **_kwargs):
            # The production wiring passes this callback to the synthetic worker.
            # A call into the native capture adapter would violate this test boundary.
            return self.__getattr__("capture_canvas")

        def verify_owned_canvas(self, handle):
            root = state["active_root"]
            _check(state["linux_registrations"].get(root) is self,
                   "CAPTURE", "CANVAS_ROOT_NOT_REGISTERED")
            canvases = [
                widget
                for controller in state["controllers"].values()
                if controller.widget.winfo_toplevel() is root
                for widget in _widgets(controller.widget)
                if widget.winfo_class() == "Canvas"
                and int(widget.cget("width")) == 480 and int(widget.cget("height")) == 300
                and widget.winfo_ismapped() == 1 and widget.winfo_viewable() == 1
                and widget.winfo_id() == handle
            ]
            _check(len(canvases) == 1, "CAPTURE", "CANVAS_OUTSIDE_OWNED_SIGNAL_CATCH")

        def close(self):
            self._registration_api.close()

    def _track_linux_root(adapter, *args, **kwargs):
        root = original_registered_tk(adapter, *args, **kwargs)
        state["owned_linux_roots"].append(root)
        return root

    def _synthetic_xi2_api(*, expected_root_xid):
        matches = [root for root in state["linux_registrations"]
                   if root not in state["destroyed_roots"]
                   and root.winfo_exists() == 1 and root.winfo_id() == expected_root_xid]
        _check(len(matches) == 1, "INPUT", "XI2_ROOT_NOT_REGISTERED")
        return object()

    class _BlockedActionAdapter:
        def __init__(self, selected_window_api):
            if linux:
                _check(type(selected_window_api) is _OwnedLinuxWindowApi,
                       "ISOLATION", "LINUX_WINDOW_ACTION_ADAPTER_MISMATCH")
            self._selected_window_api = selected_window_api

        def _deny(self, *_args, **_kwargs):
            _remember_failure(
                state, _CheckFailure("ISOLATION", "WINDOW_ACTION_ATTEMPTED",
                                     sys._getframe(1).f_lineno),
            )
            return False

        _application_is_foreground = _deny
        _target_is_current = _deny
        _target_scope_is_uncovered = _deny
        _request_target_foreground = _deny
        _target_is_foreground = _deny
        _post_direction = _deny

    class _BlockedTransport:
        def __init__(self, *_args, **_kwargs):
            _remember_failure(
                state, _CheckFailure("ISOLATION", "PROVIDER_TRANSPORT_ATTEMPTED",
                                     sys._getframe(1).f_lineno),
            )
            raise RuntimeError("Provider transports are disabled in this check")

    isolated_root = state["temporary_root"]
    notice_path = state["notice_path"]
    preferences_path = state["preferences_path"]
    zip_path = state["zip_path"]

    original_notice_decision = privacy_notice.complete_notice_decision
    original_embedded_main = visual_play.main
    original_shell_init = desktop_shell.DesktopShell.__init__
    original_mainloop = tk.Tk.mainloop

    @wraps(original_shell_init)
    def _record_desktop_shell(shell, root, *args, **kwargs):
        original_shell_init(shell, root, *args, **kwargs)
        _check(root not in state["desktop_shells"], "STARTUP", "DUPLICATE_ROOT_DESKTOP_SHELL")
        state["desktop_shells"][root] = shell

    def _page(root, title: str, stage: str):
        return _page_from_title(root, state["desktop_shells"].get(root), title, stage)

    def _page_button(root, page_title: str, label: str, stage: str, code: str):
        button = _button(_page(root, page_title, stage), label, stage, code)
        _check(_reachable_in_root(root, button), stage, code + "_NOT_REACHABLE")
        return button

    def _record_notice_decision(path, accepted, remember, version=privacy_notice.NOTICE_VERSION):
        state["notice_decisions"].append((accepted, remember))
        _check(path == notice_path and accepted is True and remember is False,
               "NOTICE", "NONPERSISTENT_ACCEPTANCE_MISMATCH")
        return original_notice_decision(path, accepted, remember, version)

    @wraps(original_embedded_main)
    def _record_embedded_controller(parent=None, policy=None, **kwargs):
        if review_fixture is not None and kwargs.get("embedded_mode") == "Teach":
            on_finished = kwargs.get("supplement_finished")
            _check(callable(on_finished), "TEACH_REVIEW", "SUPPLEMENT_COMPLETION_CALLBACK_MISSING")

            def record_supplement(outcome):
                try:
                    accepted = on_finished(outcome)
                    _check(accepted is True and "review_outcome" not in state,
                           "TEACH_REVIEW", "SUPPLEMENT_RESULT_NOT_ACCEPTED_ONCE")
                except _CheckFailure as failure:
                    _remember_failure(state, failure)
                    raise
                except Exception as error:
                    failure = _CheckFailure(
                        "TEACH_REVIEW", "SUPPLEMENT_CALLBACK_EXCEPTION",
                        _last_traceback_line(error.__traceback__),
                    )
                    _remember_failure(state, failure)
                    raise failure from None
                state["review_outcome"] = outcome
                return accepted

            kwargs["supplement_finished"] = record_supplement
        result = original_embedded_main(parent, policy=policy, **kwargs)
        state["controllers"][kwargs.get("embedded_mode")] = result
        return result

    def _report_callback_exception(root, _exc_type, exc_value, tb):
        failure = exc_value if isinstance(exc_value, _CheckFailure) else _CheckFailure(
            "CALLBACK", "TK_CALLBACK_EXCEPTION", _last_traceback_line(tb),
        )
        _remember_failure(state, failure)
        _destroy_after_failure(root)

    def _notice_driver(root):
        try:
            if state["failure"] is not None:
                _destroy_after_failure(root)
                return
            if time.monotonic() >= state["overall_deadline"]:
                raise _CheckFailure("MAINLOOP", "HOSTED_UI_TIMEOUT", sys._getframe().f_lineno)
            if root.winfo_exists() != 1:
                raise _CheckFailure("NOTICE", "NOTICE_ROOT_DISAPPEARED", sys._getframe().f_lineno)
            root.update_idletasks()
            agree = _find_notice_checkbox(
                root, "I have read and agree to the linked terms and privacy notice",
            )
            remember = _find_notice_checkbox(root, "Remember this decision on this device")
            continue_matches = _buttons(root, "Continue")
            _check(len(continue_matches) <= 1, "NOTICE", "CONTINUE_NOT_UNIQUE")
            if linux:
                _scroll_widget_into_view(root, agree)
                _scroll_widget_into_view(root, remember)
            controls_reachable = (
                root.winfo_ismapped() == 1
                and _reachable_in_root(root, agree)
                and _reachable_in_root(root, remember)
                and len(continue_matches) == 1
                and _reachable_in_root(root, continue_matches[0])
            )
            if not controls_reachable:
                attempts = state.get("notice_map_attempts", 0) + 1
                _check(attempts <= 100, "NOTICE", "NOTICE_CONTROLS_NOT_REACHABLE")
                state["notice_map_attempts"] = attempts
                root.after(POLL_INTERVAL_MS, lambda: _notice_driver(root))
                return
            _check(_widget_variable_value(root, agree) is False,
                   "NOTICE", "AGREEMENT_NOT_EXPLICIT")
            _check(_widget_variable_value(root, remember) is False,
                   "NOTICE", "REMEMBER_DEFAULT_NOT_CLEAR")
            agree.invoke()
            root.update_idletasks()
            _check(_widget_variable_value(root, agree) is True,
                   "NOTICE", "AGREEMENT_NOT_SELECTED")
            _check(_widget_variable_value(root, remember) is False,
                   "NOTICE", "REMEMBER_OPTION_CHANGED")
            continue_button = _button(root, "Continue", "NOTICE", "CONTINUE")
            _check(_reachable_in_root(root, continue_button),
                   "NOTICE", "CONTINUE_NOT_REACHABLE")
            _check(str(continue_button.cget("state")) == "normal",
                   "NOTICE", "CONTINUE_DID_NOT_ENABLE")
            state["notice_acceptances"].append((True, False))
            continue_button.invoke()
        except _CheckFailure as error:
            _remember_failure(state, error)
            _destroy_after_failure(root)
        except Exception as error:
            _remember_failure(
                state,
                _CheckFailure("NOTICE", "NOTICE_DRIVER_EXCEPTION",
                              _last_traceback_line(error.__traceback__)),
            )
            _destroy_after_failure(root)

    def _is_notice_root(root) -> bool:
        try:
            return any(
                widget.winfo_class() == "TCheckbutton"
                and str(widget.cget("text"))
                == "I have read and agree to the linked terms and privacy notice"
                for widget in _widgets(root)
            )
        except Exception:
            return False

    def _close_root(root, stage: str) -> None:
        command = root.protocol("WM_DELETE_WINDOW")
        _check(isinstance(command, str) and bool(command), stage, "CLOSE_PROTOCOL_MISSING")
        root.tk.call(command)

    # OpenAI-Codex_SourceCode05: drive the registered close callback with owned Tk roots only.
    def _check_cancelled_close(root, phase):
        _check(state["failure"] is None and state["close_prompt_phases"] == [phase]
               and state["active_root"] is root and root not in state["destroyed_roots"]
               and root.winfo_exists() == 1 and root.winfo_viewable() == 1,
               "SHUTDOWN", "CANCELLED_CLOSE_DID_NOT_KEEP_MAIN_WINDOW")
        _require_active_navigation(root, "Teach", "SHUTDOWN", "CANCELLED_CLOSE_TEACH_PAGE")
        _check(state["notice_acceptances"] == [(True, False)]
               and state["notice_decisions"] == [(True, False)]
               and not notice_path.exists() and not preferences_path.exists(),
               "SHUTDOWN", "CANCELLED_CLOSE_CHANGED_NOTICE_OR_PREFERENCES")

    def _check_completed_close(root, expected_prompts):
        _check(state["failure"] is None and state["close_prompt_phases"] == expected_prompts
               and root in state["destroyed_roots"],
               "SHUTDOWN", "CONFIRMED_CLOSE_DID_NOT_DESTROY_MAIN_WINDOW")


    def _teaching_policy() :
        controller = state["controllers"].get("Teach")
        _check(controller is not None, "TEACH", "TEACH_CONTROLLER_MISSING")
        return controller.policy

    def _verify_linux_canvas_view(root, canvas, stage, *, demonstrate_scroll=False):
        if not linux:
            return

        def center_is_visible():
            x = canvas.winfo_rootx() + canvas.winfo_width() // 2
            y = canvas.winfo_rooty() + canvas.winfo_height() // 2
            widget = canvas
            while widget is not None:
                if (widget.winfo_viewable() != 1
                        or not widget.winfo_rootx() <= x < widget.winfo_rootx() + widget.winfo_width()
                        or not widget.winfo_rooty() <= y < widget.winfo_rooty() + widget.winfo_height()):
                    return False
                if widget is root:
                    return True
                widget = widget.master
            return False

        if demonstrate_scroll and not state["linux_scroll_verified"]:
            ancestor = canvas.master
            while ancestor is not root and ancestor is not None:
                if ancestor.winfo_class() == "Canvas":
                    original_view = ancestor.yview()[0]
                    for edge in (1.0, 0.0):
                        ancestor.yview_moveto(edge)
                        root.update_idletasks()
                        if center_is_visible():
                            continue
                        hidden_view = ancestor.yview()[0]
                        # Exercise the bound focus-reveal handler on the already
                        # focused canvas without moving the top-level focus.
                        canvas.event_generate("<FocusIn>", when="now")
                        root.update_idletasks()
                        if (center_is_visible()
                                and abs(ancestor.yview()[0] - hidden_view) > 1e-6):
                            state["linux_scroll_verified"] = True
                            return
                    ancestor.yview_moveto(original_view)
                    root.update_idletasks()
                ancestor = ancestor.master
            raise _CheckFailure(stage, "LINUX_FOCUS_SCROLL_NOT_VERIFIED", sys._getframe().f_lineno)
        canvas.event_generate("<FocusIn>", when="now")
        root.update_idletasks()
        _check(center_is_visible(), stage, "LINUX_SIGNAL_CATCH_CENTER_CLIPPED")

    def _start_teach(root, *, stage: str) -> None:
        _check(root.winfo_ismapped() == 1, stage, "APP_ROOT_NOT_MAPPED")
        focused = root.focus_get()
        _check(focused is not None and focused.winfo_toplevel() is root,
               stage, "APP_ROOT_NOT_FOCUSED")
        _require_active_navigation(root, "Home", stage, "HOME_PAGE")
        try_button = _page_button(
            root, "Home", "Try Signal Catch", stage, "TRY_SIGNAL_CATCH",
        )
        try_button.invoke()
        root.update_idletasks()
        _require_active_navigation(root, "Teach", stage, "TEACH_PAGE")
        teach_page = _page(root, "Teach · Signal Catch", stage)
        focused = root.focus_get()
        _check(focused is not None and focused.winfo_toplevel() is root,
               stage, "APP_ROOT_LOST_FOCUS_BEFORE_START_TEACH")
        canvas = _canvas_for_page(teach_page, state["controllers"].get("Teach"), stage)
        start_button = _page_button(
            root, "Teach · Signal Catch", "Start Teach", stage, "START_TEACH",
        )
        start_button.invoke()
        root.update_idletasks()
        _check(state["input_sessions"]
               and all(session.keyboard_enabled for session in state["input_sessions"]),
               "INPUT", "KEYBOARD_SOURCE_NOT_AVAILABLE_AT_TEACH_START")
        _check(root.focus_get() is canvas, stage, "TEACH_CANVAS_NOT_FOCUSED")
        if linux:
            _verify_linux_canvas_view(root, canvas, stage, demonstrate_scroll=True)
            _send_teach_key(root, canvas, "Right", True)
        else:
            canvas.event_generate("<KeyPress>", keysym="Right")
        _check(state["failure"] is None, stage, "RIGHT_KEY_CALLBACK_FAILED")
        state["training_canvas"] = canvas
        state["training_action_phase"] = "right"
        state["phase_steps"] = 0

    def _send_teach_key(root, canvas, key, pressed):
        if linux:
            backend = state["linux_registrations"].get(root)
            _check(type(backend) is _OwnedLinuxWindowApi and root.focus_get() is canvas,
                   "INPUT", "LINUX_SYNTHETIC_KEY_TARGET_NOT_FOCUSED")
            backend.verify_owned_canvas(canvas.winfo_id())
        _key(canvas, key, pressed)

    def _check_trained_policy(stage: str):
        controller = state["controllers"].get("Teach")
        _check(controller is not None, stage, "TEACH_CONTROLLER_MISSING")
        policy = controller.policy
        _check(policy.ready is True and policy.sample_count >= policy.MIN_SAMPLES,
               stage, "TEACH_MODEL_NOT_READY")
        rows = tuple(policy.recorded_samples())
        _check(len(rows) == policy.sample_count and len(rows) >= TRAIN_RIGHT_ROWS + TRAIN_LEFT_ROWS,
               stage, "TEACH_ROW_COUNT_MISMATCH")
        right_count = sum(row[3] == 1 for row in rows)
        left_count = sum(row[3] == -1 for row in rows)
        _check(right_count >= TRAIN_RIGHT_ROWS and left_count >= TRAIN_LEFT_ROWS,
               stage, "BOUND_KEY_LABELS_NOT_RECORDED")
        _check(all(abs(row[1] - EXPECTED_DX) < 1e-9
                   and abs(row[2] - EXPECTED_DY) < 1e-9 for row in rows),
               stage, "SYNTHETIC_OBSERVATIONS_MISMATCH")
        _check(policy.train() is True and policy.ready is True,
               stage, "MODEL_RETRAIN_FAILED")
        prediction, reason = policy.predict_supported_with_reason(EXPECTED_DX, EXPECTED_DY)
        _check(prediction == 1 and reason == "supported",
               stage, "SUPPORTED_TRAINED_PREDICTION_MISMATCH")
        return policy, rows, prediction

    def _check_preserved_teach_model(controller):
        policy = state["model_before_restart"]
        rows = state["export_rows"]
        _check(controller is not None and controller.policy is policy
               and policy.sample_count == len(rows) and policy.ready is True
               and tuple(policy.recorded_samples()) == rows
               and tuple(policy.trained_samples()) == rows
               and policy.predict_supported_with_reason(EXPECTED_DX, EXPECTED_DY)
               == (state["trained_prediction"], "supported"),
               "CLEAR", "PENDING_REPLACEMENT_CHANGED_OLD_MODEL")

    def _start_teach_replacement(root, controller, *, focused_canvas=None):
        teach_page = _page(root, "Teach · Signal Catch", "CLEAR")
        _check_preserved_teach_model(controller)
        start_button = _page_button(
            root, "Teach · Signal Catch", "Start Teach", "CLEAR", "START_TEACH",
        )
        title = "Replace Signal Catch demonstration"
        prior_prompts = state["confirmation_titles"].count(title)
        if focused_canvas is not None:
            _check(root.focus_get() is focused_canvas, "CLEAR", "REPLACEMENT_DID_NOT_KEEP_CANVAS_FOCUS")
        start_button.invoke()
        root.update_idletasks()
        _check(state["failure"] is None, "CLEAR", "REPLACEMENT_CONFIRMATION_FAILED")
        _check(state["confirmation_titles"].count(title) == prior_prompts + 1,
               "CLEAR", "REPLACEMENT_CONFIRMATION_NOT_SHOWN")
        canvas = _canvas_for_page(teach_page, controller, "CLEAR")
        _check(root.focus_get() is canvas, "CLEAR", "NEW_TEACH_ROUND_DID_NOT_FOCUS_CANVAS")
        if focused_canvas is not None:
            _check(canvas is focused_canvas, "CLEAR", "REPLACEMENT_CHANGED_FOCUSED_CANVAS")
        _check_preserved_teach_model(controller)
        return canvas

    def _stop_teach_replacement(root, controller):
        stop_button = _page_button(
            root, "Teach · Signal Catch", "Stop and clear session", "CLEAR", "STOP_TEACH",
        )
        stop_button.invoke()
        root.update_idletasks()
        _check(_embedded_status_text(root, controller, "CLEAR") == "Stopped",
               "CLEAR", "TEACH_SESSION_DID_NOT_STOP")


    def _begin_imitation(root, stage: str, *, navigate_from_teach: bool = True):
        if navigate_from_teach:
            _require_active_navigation(root, "Teach", stage, "TEACH_PAGE")
            open_button = _page_button(
                root, "Teach · Signal Catch", "Open Imitate", stage, "OPEN_IMITATE",
            )
            teach = state["controllers"].get("Teach")
            _check(teach is not None, stage, "TEACH_CONTROLLER_MISSING")
            policy = teach.policy
            recorded, trained = tuple(policy.recorded_samples()), tuple(policy.trained_samples())
            dialogs = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
            _check(root.grab_current() is None, stage, "OPEN_IMITATE_DIALOG_ALREADY_OPEN")
            from unittest.mock import patch
            from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

            # OpenAI-Codex_SourceCode05: observe the existing handoff without moving focus.
            with patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start_round:
                open_button.invoke()
                root.update_idletasks()
                deadline = min(state["deadline"], state["overall_deadline"], time.monotonic() + 0.5)
                ready = tk.BooleanVar(master=root, value=False)
                timer = None

                def selected_strategy():
                    focused = root.focus_displayof()
                    if (focused is not None and focused.winfo_toplevel() is root
                            and focused.winfo_class() == "TRadiobutton"
                            and focused.instate(("selected", "!disabled"))
                            and str(focused.cget("text")) == "PlayStyle (position model)"
                            and _reachable_in_root(root, focused)):
                        return focused
                    return None

                def observe_strategy():
                    nonlocal timer
                    timer = None
                    if (selected_strategy() is not None or time.monotonic() >= deadline
                            or state["failure"] is not None):
                        ready.set(True)
                    else:
                        timer = root.after(POLL_INTERVAL_MS, observe_strategy)

                def stop_on_destroy(event):
                    if event.widget is root:
                        ready.set(True)

                binding = root.bind("<Destroy>", stop_on_destroy, add="+")
                try:
                    if selected_strategy() is None and time.monotonic() < deadline:
                        timer = root.after(0, observe_strategy)
                        root.wait_variable(ready)
                finally:
                    if timer is not None:
                        try:
                            root.after_cancel(timer)
                        except tk.TclError:
                            pass
                    try:
                        root.unbind("<Destroy>", binding)
                    except tk.TclError:
                        pass
                    del observe_strategy
                _check(time.monotonic() < deadline and selected_strategy() is not None,
                       stage, "OPEN_IMITATE_STRATEGY_FOCUS")
                _check(not start_round.called and root.grab_current() is None
                       and {item for item in root.winfo_children() if item.winfo_toplevel() is item} == dialogs,
                       stage, "OPEN_IMITATE_STARTED_ACTIVITY")
                imitate = state["controllers"].get("Imitation")
                _check(imitate is not None and imitate.policy is policy and teach.policy is policy
                       and tuple(policy.recorded_samples()) == recorded and tuple(policy.trained_samples()) == trained,
                       stage, "OPEN_IMITATE_CHANGED_MODEL")
        _require_active_navigation(root, "Imitate", stage, "IMITATE_PAGE")
        page = _page(root, "Imitate · Signal Catch", stage)
        imitate_controller = state["controllers"].get("Imitation")
        canvas = _canvas_for_page(page, imitate_controller, stage)
        _check(imitate_controller is not None and imitate_controller.policy.ready is True,
               stage, "IMITATE_CONTROLLER_MODEL_NOT_READY")
        prediction, reason = imitate_controller.policy.predict_supported_with_reason(
            EXPECTED_DX, EXPECTED_DY,
        )
        _check(prediction == 1 and reason == "supported",
               stage, "IMITATE_CONTROLLER_PREDICTION_MISMATCH")
        start_button = _page_button(
            root, "Imitate · Signal Catch", "Start Imitate", stage, "START_IMITATE",
        )
        _check(root.focus_get() is not canvas,
               stage, "IMITATE_CANVAS_UNEXPECTEDLY_FOCUSED")
        start_button.invoke()
        root.update_idletasks()
        _check(root.focus_get() is canvas, stage, "IMITATE_CANVAS_NOT_FOCUSED")
        if linux:
            _verify_linux_canvas_view(root, canvas, stage)
            _check(root.focus_get() is canvas, stage, "IMITATE_CANVAS_LOST_FOCUS")
        state["imitation_canvas"] = canvas
        state["imitation_initial_pad_left"] = _pad_left(canvas, visual_play)
        state["imitation_steps"] = 0

    def _stop_imitation(root, stage: str):
        _require_active_navigation(root, "Imitate", stage, "IMITATE_PAGE")
        canvas = state["imitation_canvas"]
        final_left = _pad_left(canvas, visual_play)
        _check(final_left > state["imitation_initial_pad_left"] + 0.01,
               stage, "SUPPORTED_ACTION_DID_NOT_MOVE_PAD_RIGHT")
        stop_button = _page_button(
            root, "Imitate · Signal Catch", "Stop and clear session", stage, "STOP_IMITATE",
        )
        stop_button.invoke()
        root.update_idletasks()
        _check(_embedded_status_text(
            root, state["controllers"].get("Imitation"), stage,
        ) == "Stopped", stage, "IMITATION_STOP_STATUS_NOT_SET")
        state["imitation_actions"].append(final_left)

    # OpenAI-Codex_SourceCode01: Test ownership and uniqueness before waiting for X11 child mapping.
    def _zip_preview_controls(dialog, stage):
        controls = {}
        for label, code in (
            ("Cancel", "PREVIEW_CANCEL"),
            ("Confirm", "PREVIEW_CONFIRM"),
            ("Show SHA-256 details", "PREVIEW_DETAILS"),
        ):
            matches = _buttons(dialog, label, include_unmapped=True)
            _check(bool(matches), stage, code + "_MISSING")
            _check(len(matches) == 1, stage, code + "_NOT_UNIQUE")
            controls[code] = matches[0]
        return controls

    def _archive_hash_rows(archive_bytes):
        with ZipFile(BytesIO(archive_bytes)) as archive:
            entry_rows = []
            for entry in archive.infolist():
                data = archive.read(entry)
                entry_rows.append(
                    f"{entry.filename}: {len(data):,} bytes · SHA-256 {hashlib.sha256(data).hexdigest()}"
                )
        return (
            f"Archive: {len(archive_bytes):,} bytes · SHA-256 {hashlib.sha256(archive_bytes).hexdigest()}",
            *entry_rows,
        )

    def _read_reload_zip():
        _check(_safe_child_path(isolated_root, zip_path) and zip_path.is_file(),
               "RELOAD", "ZIP_SOURCE_OUTSIDE_RUNNER_TEMP")
        return zip_path.read_bytes()

    def _review_zip_dialog(dialog, decision: str, controls, stage, *, load_archive=None):
        from verify_shell_common import displayed_text

        cancel = controls["PREVIEW_CANCEL"]
        confirm = controls["PREVIEW_CONFIRM"]
        toggle = controls["PREVIEW_DETAILS"]
        _check(all(button.winfo_toplevel() is dialog for button in controls.values()),
               stage, "PREVIEW_CONTROL_OWNERSHIP")
        for code, button in controls.items():
            _check(button.winfo_exists() == 1 and button.winfo_ismapped() == 1
                   and button.winfo_viewable() == 1 and _reachable_in_root(dialog, button),
                   stage, code + "_NOT_REACHABLE")
            _check(str(button.cget("state")) != "disabled", stage, code + "_DISABLED")
        _check(str(cancel.cget("default")) == "active"
               and str(confirm.cget("default")) != "active"
               and dialog.focus_lastfor() is cancel and dialog.focus_get() is cancel,
               stage, "PREVIEW_CANCEL_NOT_DEFAULT")

        texts = [widget for widget in _widgets(dialog)
                 if isinstance(widget, tk.Text) and widget.winfo_toplevel() is dialog]
        visible = [widget for widget in texts if widget.winfo_viewable()]
        _check(len(texts) == 2 and len(visible) == 1
               and all(str(widget.cget("state")) == "disabled" for widget in texts),
               stage, "PREVIEW_DETAILS_NOT_COLLAPSED")
        summary = visible[0].get("1.0", "end-1c")
        details = next(widget for widget in texts if widget is not visible[0])
        if load_archive is None:
            _check(summary.startswith(f"Destination: {zip_path.name} (.zip)\n")
                   and "manual_keyboard" in summary
                   and "format: v4" in summary.casefold()
                   and "demonstration row" in summary.casefold(),
                   "EXPORT", "EXPORT_PREVIEW_CONTENT_MISMATCH")
            _check(_safe_child_path(isolated_root, zip_path) and not os.path.lexists(zip_path),
                   "EXPORT", "ZIP_WRITTEN_BEFORE_PREVIEW_DECISION")
        else:
            _check(zip_path.name in summary
                   and f"PlayStyle: {len(state['export_rows'])} sample(s)." in summary,
                   "RELOAD", "RELOAD_PREVIEW_CONTENT_MISMATCH")
            parent_paths = (str(zip_path.parent).casefold(), zip_path.parent.as_posix().casefold())
            _check(all(parent not in summary.casefold() for parent in parent_paths)
                   and re.search(r"[/\\]" + re.escape(zip_path.name), summary, re.IGNORECASE) is None
                   and re.search(r"\bsha[- ]?256\b|[0-9a-f]{64}", summary, re.IGNORECASE) is None,
                   "RELOAD", "RELOAD_SUMMARY_CONTAINS_PATH_OR_HASH")
            _check(_read_reload_zip() == load_archive, "RELOAD", "ZIP_CHANGED_BEFORE_RELOAD_DECISION")
        if decision == "cancel":
            cancel.invoke()
            return ()
        if decision == "escape":
            _check(dialog.focus_get() is cancel and str(dialog) in cancel.bindtags()
                   and bool(dialog.bind("<Escape>")),
                   stage, "PREVIEW_ESCAPE_BINDING_NOT_REACHABLE")
            _key(cancel, "Escape", True)
            return ()
        _check(decision == "confirm", stage, "UNEXPECTED_PREVIEW_DECISION")

        toggle.invoke()
        dialog.update_idletasks()
        _check(details.winfo_viewable() == 1
               and displayed_text(toggle) == "Hide SHA-256 details",
               stage, "PREVIEW_DETAILS_NOT_EXPANDED")
        hash_rows = tuple(details.get("1.0", "end-1c").splitlines())
        _check(len(hash_rows) > 1 and hash_rows[0].startswith("Archive: ")
               and all(re.fullmatch(r".+: [0-9][0-9,]* bytes · SHA-256 [0-9a-f]{64}", row)
                       for row in hash_rows),
               stage, "PREVIEW_HASH_ROWS_INVALID")
        if load_archive is None:
            _check(_safe_child_path(isolated_root, zip_path) and not zip_path.exists(),
                   "EXPORT", "ZIP_WRITTEN_BEFORE_CONFIRMATION")
        else:
            expected_hashes = _archive_hash_rows(load_archive)
            _check(hash_rows[0] == expected_hashes[0] and sorted(hash_rows) == sorted(expected_hashes),
                   "RELOAD", "RELOAD_PREVIEW_HASHES_DIFFER_FROM_ZIP")
            _check(_reachable_in_root(dialog, toggle), "RELOAD", "PREVIEW_DETAILS_HIDE_NOT_REACHABLE")
            toggle.invoke()
            dialog.update_idletasks()
            _check(details.winfo_viewable() == 0 and visible[0].winfo_viewable() == 1
                   and displayed_text(toggle) == "Show SHA-256 details",
                   "RELOAD", "PREVIEW_DETAILS_NOT_RECOLLAPSED")
            _check(_read_reload_zip() == load_archive, "RELOAD", "ZIP_CHANGED_BEFORE_RELOAD_CONFIRM")
        _check(dialog.grab_current() is dialog and _reachable_in_root(dialog, confirm),
               stage, "PREVIEW_CONFIRM_NOT_REACHABLE")
        confirm.invoke()
        return hash_rows

    def _wait_for_reload_focus(root, deadline):
        # OpenAI-Codex_SourceCode05: allow the window manager to return focus after Cancel.
        stage = "RELOAD"

        def root_is_current():
            return state["active_root"] is root and root.winfo_exists() == 1

        def root_has_focus():
            if root.winfo_viewable() != 1 or root.grab_current() is not None:
                return False
            focused = root.focus_displayof()
            return focused is not None and focused.winfo_toplevel() is root and focused.winfo_viewable() == 1

        _check(root_is_current(), stage, "RELOAD_ROOT_CHANGED_BEFORE_READ")
        if not root_has_focus() and time.monotonic() < deadline:
            ready = tk.BooleanVar(master=root, value=False)
            timer = None
            observing = True

            def observe_focus():
                nonlocal timer
                if not observing:
                    return
                timer = None
                if (state["failure"] is None and root_is_current()
                        and time.monotonic() < deadline and not root_has_focus()):
                    timer = root.after(POLL_INTERVAL_MS, observe_focus)
                else:
                    ready.set(True)

            def stop_on_destroy(event):
                if observing and event.widget is root:
                    ready.set(True)

            binding = root.bind("<Destroy>", stop_on_destroy, add="+")
            try:
                timer = root.after(0, observe_focus)
                root.wait_variable(ready)
            finally:
                observing = False
                if timer is not None:
                    try:
                        root.after_cancel(timer)
                    except tk.TclError:
                        pass
                try:
                    root.unbind("<Destroy>", binding)
                except tk.TclError:
                    pass
                # The timer callback closes over itself and the Tk variable.
                del observe_focus
        _check(state["failure"] is None, stage, "RELOAD_ROOT_CALLBACK_FAILED")
        _check(root_is_current(), stage, "RELOAD_ROOT_CHANGED_BEFORE_READ")
        _check(time.monotonic() < deadline and root_has_focus(), stage, "RELOAD_ROOT_FOCUS_TIMEOUT")

    def _run_zip_preview(root, button, decision, *, load_archive=None):
        if load_archive is None:
            stage, title, dialog_counter = "EXPORT", "Review local export", "save_dialog_calls"
        else:
            stage, title, dialog_counter = "RELOAD", "Replace local learning data", "load_dialog_calls"
        existing_children = set(root.winfo_children())
        dialogs_before = state[dialog_counter]
        dismissed = False
        review_deadline = min(state["deadline"], state["overall_deadline"], time.monotonic() + 8.0)
        read_probe = None
        if load_archive is not None:
            _check(_safe_child_path(isolated_root, zip_path) and zip_path.is_file(),
                   "RELOAD", "ZIP_SOURCE_OUTSIDE_RUNNER_TEMP")
            read_probe = _ZipReloadProbe(
                zip_path, review_deadline, learning_package.load_learning_project_review,
                learning_package._read_learning_project_file,
                scope_preview.learning_zip_import_preview,
            )
        review_timer = None
        review_active = False
        reviewed_hashes = ()
        preview_timeout = f"{stage}_PREVIEW_TIMEOUT"
        wait_code = preview_timeout
        dialog_phase = "DIALOG_NOT_SEEN"

        def reload_diagnostic(timed_out):
            return read_probe.diagnostic_code(
                decision, timed_out=timed_out,
                chooser_calls=state[dialog_counter] - dialogs_before,
                dialog_phase=dialog_phase,
            )

        def retry_review(code, phase):
            nonlocal review_timer, wait_code, dialog_phase
            wait_code = code
            dialog_phase = phase
            review_timer = root.after(POLL_INTERVAL_MS, review_when_ready)

        def review_when_ready():
            nonlocal review_timer, reviewed_hashes, dismissed
            review_timer = None
            if not review_active:
                return
            try:
                if state["failure"] is not None:
                    _destroy_after_failure(root)
                    return
                _check(state["active_root"] is root, stage, f"{stage}_PREVIEW_ROOT_CHANGED")
                if time.monotonic() >= review_deadline:
                    code = wait_code if read_probe is None else reload_diagnostic(timed_out=True)
                    _check(False, stage, code)
                previews = [
                    widget for widget in root.winfo_children()
                    if widget not in existing_children and isinstance(widget, tk.Toplevel)
                    and widget.master is root and widget.title() == title
                    and str(widget.transient()) == str(root)
                ]
                _check(len(previews) <= 1, stage, f"{stage}_PREVIEW_NOT_UNIQUE")
                if read_probe is not None:
                    read_probe.heartbeat(bool(previews))
                dialog = previews[0] if previews else None
                if dialog is None:
                    retry_review(preview_timeout, "DIALOG_NOT_SEEN")
                    return
                if not dialog.winfo_viewable():
                    retry_review(preview_timeout, "DIALOG_NOT_MAPPED")
                    return
                if root.grab_current() is not dialog:
                    retry_review(preview_timeout, "DIALOG_GRAB_MISSING")
                    return

                controls = _zip_preview_controls(dialog, stage)
                for code, button in controls.items():
                    if button.winfo_ismapped() != 1 or button.winfo_viewable() != 1:
                        retry_review(code + "_MAP_TIMEOUT", code + "_NOT_MAPPED")
                        return
                if dialog.focus_get() is not controls["PREVIEW_CANCEL"]:
                    retry_review("PREVIEW_CANCEL_FOCUS_TIMEOUT", "CANCEL_FOCUS_MISSING")
                    return

                reviewed_hashes = _review_zip_dialog(
                    dialog, decision, controls, stage, load_archive=load_archive,
                )
                _check(dialog.winfo_exists() == 0, stage, f"{stage}_PREVIEW_NOT_DISMISSED")
                dismissed = True
                state["confirmation_titles"].append(title)
                if stage == "EXPORT" and decision == "confirm":
                    state["export_preview_seen"] = True
            except _CheckFailure as error:
                _remember_failure(state, error)
                _destroy_after_failure(root)
            except Exception as error:
                _remember_failure(state, _CheckFailure(
                    stage, f"{stage}_PREVIEW_DRIVER_EXCEPTION", _last_traceback_line(error.__traceback__),
                ))
                _destroy_after_failure(root)

        # Tk services the same callback during the product read and preview waits.
        with ExitStack() as read_hooks:
            if read_probe is not None:
                _wait_for_reload_focus(root, review_deadline)
                _require_active_navigation(root, "Learning data", "RELOAD", "LEARNING_DATA_PAGE")
                _check(button.winfo_exists() == 1 and button.winfo_toplevel() is root
                       and button.winfo_viewable() == 1 and not button.instate(("disabled",)),
                       "RELOAD", "ZIP_LOAD_CONTROL_CHANGED_WHILE_WAITING")
                read_hooks.enter_context(patch.object(learning_package, "load_learning_project_review",
                                                      new=read_probe.read))
                read_hooks.enter_context(patch.object(learning_package, "_read_learning_project_file",
                                                      new=read_probe.read_archive))
                read_hooks.enter_context(patch.object(scope_preview, "learning_zip_import_preview",
                                                      new=read_probe.preview))
                read_hooks.callback(read_probe.close)
            # OpenAI-Codex_SourceCode01: an obsolete callback must not observe a later modal.
            review_active = True
            try:
                review_timer = root.after(0, review_when_ready)
                button.invoke()
            finally:
                review_active = False
                if review_timer is not None:
                    try:
                        root.after_cancel(review_timer)
                    except tk.TclError:
                        pass
                # Break the two callbacks' cycle after disarming and removing the timer.
                del review_when_ready
        if read_probe is not None and state["failure"] is None:
            if not dismissed or state[dialog_counter] != dialogs_before + 1:
                _check(False, stage, reload_diagnostic(timed_out=False))
            read_probe.require_review()
        _check(state["failure"] is None, stage, f"{stage}_CALLBACK_FAILED")
        _check(state[dialog_counter] == dialogs_before + 1, stage,
               "SAVE_DIALOG_NOT_USED" if stage == "EXPORT" else "ZIP_LOAD_DIALOG_NOT_USED")
        _check(dismissed and root.winfo_exists() == 1 and root.grab_current() is None,
               stage, f"{stage}_PREVIEW_GRAB_NOT_RELEASED")
        return reviewed_hashes

    def _reviewed_numeric_rows(page, stage="EXPORT"):
        columns = ("sample", "source", "ai_mode", "strategy", "time", "dx", "dy", "action")
        tables = [
            widget for widget in _widgets(page)
            if widget.winfo_class() == "Treeview"
            and tuple(widget.tk.splitlist(widget.cget("columns"))) == columns
        ]
        _check(len(tables) == 1, stage, "NUMERIC_REVIEW_TABLE_NOT_UNIQUE")
        table = tables[0]
        return tuple((iid, tuple(table.item(iid, "values"))) for iid in table.get_children(""))

    def _export_learning_zip(root):
        # OpenAI-Codex_SourceCode01: start from the other saved Learning data tab.
        from verify_shell_common import _caption_matches, displayed_text

        _require_active_navigation(root, "Teach", "EXPORT", "TEACH_PAGE")
        _button(root, "Learning data", "EXPORT", "LEARNING_NAV_SEED").invoke()
        root.update_idletasks()
        learning_page = _page(root, "Learning data", "EXPORT")
        notebook_tabs = []
        for widget in _widgets(learning_page):
            if widget.winfo_class() != "TNotebook" or widget.winfo_toplevel() is not root:
                continue
            tabs = tuple(widget.tabs())
            labels = tuple(widget.tab(tab, "text") for tab in tabs)
            if (len(tabs) == 2 and _caption_matches(labels[0], "Learning data workspace")
                    and _caption_matches(labels[1], "Visual teaching projects")):
                notebook_tabs.append((widget, *tabs))
        _check(len(notebook_tabs) == 1, "EXPORT", "LEARNING_PAGE_TABS_NOT_UNIQUE")
        notebook, workspace_tab, visual_tab = notebook_tabs[0]
        notebook.select(visual_tab)
        root.update_idletasks()
        _check(notebook.select() == visual_tab, "EXPORT", "VISUAL_TEACHING_TAB_NOT_SELECTED")
        _button(root, "Teach", "EXPORT", "TEACH_NAV_RETURN").invoke()
        root.update_idletasks()
        _require_active_navigation(root, "Teach", "EXPORT", "TEACH_PAGE")
        _check(notebook.select() == visual_tab, "EXPORT", "VISUAL_TEACHING_TAB_NOT_RETAINED")

        open_button = _page_button(
            root, "Teach · Signal Catch", "Open Learning data",
            "EXPORT", "OPEN_LEARNING_DATA",
        )
        open_button.invoke()
        root.update_idletasks()
        _require_active_navigation(root, "Learning data", "EXPORT", "LEARNING_DATA_PAGE")
        learning_page = _page(root, "Learning data", "EXPORT")
        _check(notebook.select() == workspace_tab, "EXPORT", "LEARNING_WORKSPACE_TAB_NOT_SELECTED")

        for label, expected in (
            ("Learning data", True), ("Model (included in learning ZIP)", True),
            ("AI operation / review log", False),
        ):
            choices = [
                widget for widget in _widgets(learning_page)
                if widget.winfo_class() == "TCheckbutton" and widget.winfo_toplevel() is root
                and widget.winfo_ismapped() == 1 and _caption_matches(displayed_text(widget), label)
            ]
            _check(len(choices) == 1, "EXPORT", "LEARNING_EXPORT_CHOICE_NOT_UNIQUE")
            _check(choices[0].instate(("selected",)) is expected,
                   "EXPORT", "LEARNING_EXPORT_SELECTION_MISMATCH")
        controller = state["controllers"]["Teach"]
        policy = controller.policy
        model_before = scope_preview.learning_model_row_snapshot(policy)
        teach_status = _embedded_status_text(root, controller, "EXPORT")
        review_before = _reviewed_numeric_rows(learning_page)
        _check(bool(review_before) and len(review_before) == len(model_before[2]),
               "EXPORT", "NUMERIC_REVIEW_ROWS_NOT_READY")
        existing_outputs = set(isolated_root.iterdir())

        for decision in ("cancel", "escape"):
            export_button = _page_button(
                root, "Learning data", "Export selected…", "EXPORT", "EXPORT_SELECTED",
            )
            _run_zip_preview(root, export_button, decision)
            _check(not os.path.lexists(zip_path) and set(isolated_root.iterdir()) == existing_outputs,
                   "EXPORT", "CANCELLED_EXPORT_CHANGED_OUTPUT_FILES")
            _check(not state["export_preview_seen"]
                   and state["controllers"]["Teach"] is controller and controller.policy is policy
                   and scope_preview.learning_model_row_snapshot(policy) == model_before
                   and policy.predict_supported_with_reason(EXPECTED_DX, EXPECTED_DY)
                       == (state["trained_prediction"], "supported")
                   and _embedded_status_text(root, controller, "EXPORT") == teach_status
                   and _reviewed_numeric_rows(learning_page) == review_before,
                   "EXPORT", "CANCELLED_EXPORT_CHANGED_RECORDING")
            _require_active_navigation(root, "Learning data", "EXPORT", "LEARNING_DATA_PAGE")

        export_button = _page_button(
            root, "Learning data", "Export selected…", "EXPORT", "EXPORT_SELECTED",
        )
        reviewed_hashes = _run_zip_preview(root, export_button, "confirm")
        _check(state["save_dialog_calls"] == 3
               and state["confirmation_titles"].count("Review local export") == 3,
               "EXPORT", "CANCEL_ESCAPE_CONFIRM_SEQUENCE_INCOMPLETE")
        _check(zip_path.is_file() and zip_path.stat().st_size > 0,
               "EXPORT", "LEARNING_ZIP_NOT_WRITTEN")
        _check(state["export_preview_seen"] is True,
               "EXPORT", "LEARNING_PREVIEW_NOT_REVIEWED")
        package_model = learning_package.load_package(zip_path)
        _check(package_model.ready is True, "EXPORT", "EXPORTED_MODEL_NOT_READY")
        _check(getattr(package_model, "package_version", None) == 4,
               "EXPORT", "SINGLE_KEYBOARD_EXPORT_NOT_V4")
        expected_rows = tuple(state["rows_before_restart"])
        package_rows = tuple(package_model.trained_samples())
        _check(package_rows == expected_rows,
               "EXPORT", "EXPORTED_NUMERIC_ROWS_CHANGED")
        archive_bytes = zip_path.read_bytes()
        _check(bool(archive_bytes), "EXPORT", "LEARNING_ZIP_EMPTY")
        state["export_sha256"] = hashlib.sha256(archive_bytes).hexdigest()
        _check(sorted(reviewed_hashes) == sorted(_archive_hash_rows(archive_bytes)),
               "EXPORT", "WRITTEN_ZIP_HASHES_DIFFER_FROM_REVIEW")
        state["archive_model"] = package_model
        state["export_rows"] = package_rows
        state["export_bytes"] = archive_bytes

    # OpenAI-Codex_SourceCode01
    review_cases = ((720, 540, 2.0), (1024, 600, 1.25))

    def _review_window(owner, title):
        matches = [item for item in owner.winfo_children()
                   if isinstance(item, tk.Toplevel) and item.master is owner
                   and item.title() == title and str(item.transient()) == str(owner)]
        _check(len(matches) == 1, "TEACH_REVIEW", "OWNED_DIALOG_NOT_UNIQUE")
        return matches[0]

    def _review_widget(dialog, name, kind):
        matches = [item for item in _widgets(dialog) if item.winfo_toplevel() is dialog
                   and item.winfo_name() == name and item.winfo_class() == kind]
        _check(len(matches) == 1, "TEACH_REVIEW", "OWNED_CONTROL_NOT_UNIQUE")
        return matches[0]

    def _review_rows(tree):
        return tuple((iid, tuple(tree.item(iid, "values"))) for iid in tree.get_children(""))

    def _fit_review_window(dialog, width, height):
        max_width, max_height = dialog.maxsize()
        target = (min(width, max_width), min(height, max_height))
        _check(target[0] >= 420 and target[1] >= 360,
               "TEACH_REVIEW", "WORK_AREA_TOO_SMALL")
        dialog.geometry(f"{target[0]}x{target[1]}")
        deadline = min(state["deadline"], state["overall_deadline"], time.monotonic() + 3)
        while time.monotonic() < deadline:
            dialog.update()
            if (dialog.winfo_viewable() == 1 and dialog.winfo_ismapped() == 1
                    and (dialog.winfo_width(), dialog.winfo_height()) == target):
                dialog.update_idletasks()
                return
        _check(False, "TEACH_REVIEW", "DIALOG_CLIENT_SIZE_MISMATCH")

    def _tab_in_review(dialog, target):
        deadline = min(state["deadline"], state["overall_deadline"], time.monotonic() + 3)
        seen = set()
        previous = dialog.focus_get()
        while time.monotonic() < deadline:
            _check(previous is not None and previous.winfo_toplevel() is dialog,
                   "TEACH_REVIEW", "TAB_FOCUS_LEFT_DIALOG")
            previous.event_generate("<KeyPress-Tab>", when="tail")
            dialog.update()
            current = dialog.focus_get()
            _check(current is not None and current is not previous
                   and current.winfo_toplevel() is dialog and current.winfo_viewable() == 1,
                   "TEACH_REVIEW", "TAB_FOCUS_DID_NOT_MOVE")
            if current is target:
                return
            _check(current not in seen, "TEACH_REVIEW", "TAB_TARGET_NOT_REACHED")
            seen.add(current)
            previous = current
        _check(False, "TEACH_REVIEW", "TAB_TARGET_TIMEOUT")

    # OpenAI-Codex_SourceCode01: exercise the real review viewport within the existing focus flow.
    def _start_review_viewport_probe(review, table, close, colors):
        viewports = [item for item in _widgets(review) if isinstance(item, tk.Canvas)
                     and item.winfo_toplevel() is review and table in _widgets(item)]
        _check(len(viewports) == 1, "TEACH_REVIEW", "REVIEW_VIEWPORT_NOT_UNIQUE")
        viewport = viewports[0]
        original_y = viewport.yview()[0]
        _tab_in_review(review, viewport)
        _check(review.focus_get() is viewport and _reachable_in_root(review, viewport)
               and viewport.tk.getboolean(viewport.cget("takefocus")),
               "TEACH_REVIEW", "REVIEW_VIEWPORT_NOT_FOCUSABLE")
        _check(viewport.winfo_pixels(viewport.cget("highlightthickness")) == 2
               and viewport.winfo_rgb(viewport.cget("highlightcolor")) == viewport.winfo_rgb(colors["focus"])
               and viewport.winfo_rgb(viewport.cget("highlightbackground")) == viewport.winfo_rgb(colors["border"]),
               "TEACH_REVIEW", "REVIEW_VIEWPORT_FOCUS_RING_MISMATCH")

        viewport.yview_moveto(0)
        top, bottom = viewport.yview()
        _check(top < 1e-6 and bottom < 1.0 - 1e-6,
               "TEACH_REVIEW", "REVIEW_VIEWPORT_NOT_SCROLLABLE")
        deadline = min(state["deadline"], state["overall_deadline"], time.monotonic() + 3)
        state["review_viewport_probe"] = (viewport, close, original_y, top, deadline)
        state["phase"] = "review_viewport_down"
        viewport.event_generate("<KeyPress-Next>", when="tail")

    def _review_scroll(tree, axis):
        bars = [item for item in tree.master.winfo_children() if item.winfo_class() == "TScrollbar"
                and str(item.cget("orient")) == ("horizontal" if axis == "x" else "vertical")]
        _check(len(bars) == 1 and _reachable_in_root(tree.winfo_toplevel(), bars[0]),
               "TEACH_REVIEW", "SCROLLBAR_NOT_REACHABLE")
        view = tree.xview if axis == "x" else tree.yview
        before = view()[0]
        bars[0].tk.call(str(bars[0].cget("command")), "scroll", 2, "units")
        tree.update_idletasks()
        _check(view()[0] > before and abs(float(bars[0].get()[0]) - view()[0]) < 1e-6,
               "TEACH_REVIEW", "SCROLLBAR_DID_NOT_MOVE_TABLE")

    def _check_review_model():
        teach = state["controllers"]["Teach"]
        imitate = state["controllers"]["Imitation"]
        policy = state["review_policy"]
        _check(teach.policy is policy and imitate.policy is policy and policy.ready is True
               and scope_preview.learning_model_row_snapshot(policy) == state["review_model_snapshot"]
               and policy.predict_supported_with_reason(EXPECTED_DX, EXPECTED_DY)
               == state["review_model_prediction"],
               "TEACH_REVIEW", "CANCELLATION_CHANGED_LEARNING")
        _check(_read_reload_zip() == review_fixture[0]
               and set(isolated_root.iterdir()) == state["review_outputs"],
               "TEACH_REVIEW", "CANCELLATION_CHANGED_FILES")

    def _check_comparison_layout(review, comparison, tree, case_index):
        strategy = _review_widget(comparison, "teach_comparison_strategy", "TCombobox")
        finder = _review_widget(comparison, "teach_comparison_timing", "TButton")
        cancel = _review_widget(comparison, "teach_comparison_close", "TButton")
        _check(all(_reachable_in_root(comparison, widget) for widget in (tree, strategy, finder, cancel))
               and strategy.current() == 0,
               "TEACH_REVIEW", "COMPARISON_CONTROLS_NOT_REACHABLE")
        columns = tuple(tree.tk.splitlist(tree.cget("columns")))
        first_row = tree.get_children("")[0]
        _review_scroll(tree, "y")
        tree.yview_moveto(0)
        for index in (1, 2, 0):
            _review_scroll(tree, "x")
            strategy.current(index)
            strategy.event_generate("<<ComboboxSelected>>", when="now")
            comparison.update_idletasks()
            display = tuple(tree.tk.splitlist(tree.cget("displaycolumns")))
            prefix = ("play", "temporal", "rule")[index]
            expected = ("row", "demonstrated", f"{prefix}_prediction", f"{prefix}_match")
            _check(display[:4] == expected and len(display) == len(columns)
                   and set(display) == set(columns) and tree.xview()[0] < 1e-6,
                   "TEACH_REVIEW", "STRATEGY_COLUMNS_OR_SCROLL_MISMATCH")
            for column in expected:
                box = tree.bbox(first_row, column)
                _check(bool(box) and box[0] >= 0 and box[1] > 0
                       and box[0] + box[2] <= tree.winfo_width()
                       and box[1] + box[3] <= tree.winfo_height()
                       and bool(tree.set(first_row, column)),
                       "TEACH_REVIEW", "PRIMARY_CELL_NOT_VISIBLE")
        _check(int(tree.set(first_row, "row")) == 1, "TEACH_REVIEW", "FIRST_ROW_NUMBER_MISMATCH")

        # The exported fixture contains PlayStyle and no temporal model. Confirm the real
        # timing command reports that limitation instead of treating it as a scored result.
        strategy.current(1)
        strategy.event_generate("<<ComboboxSelected>>", when="now")
        finder.invoke()
        statuses = [item for item in _widgets(comparison) if item.winfo_toplevel() is comparison
                    and item.winfo_class() == "TLabel" and str(item.cget("text")).startswith(
                        "This strategy is unavailable."
                    )]
        _check(len(statuses) == 1 and _reachable_in_root(comparison, statuses[0]),
               "TEACH_REVIEW", "TIMING_COMMAND_RESULT_NOT_VISIBLE")

        strategy.focus_set()
        comparison.update_idletasks()
        _tab_in_review(comparison, cancel)
        _check(comparison.focus_get() is cancel and _reachable_in_root(comparison, cancel),
               "TEACH_REVIEW", "CANCEL_NOT_REACHED_BY_TAB")
        if case_index == 0:
            cancel.invoke()
        else:
            _check(bool(comparison.bind("<Escape>")) and str(comparison) in cancel.bindtags(),
                   "TEACH_REVIEW", "COMPARISON_ESCAPE_BINDING_MISSING")
            _key(cancel, "Escape", True)
        _check(comparison.winfo_exists() == 0 and review.winfo_exists() == 1,
               "TEACH_REVIEW", "COMPARISON_CANCEL_DID_NOT_KEEP_REVIEW")

    def _drive_review(root) -> bool:
        from shadowplayer_worker.app import desktop_theme, display_language
        stage = "TEACH_REVIEW"
        phase = state["phase"]
        if phase == "review_load":
            _button(root, "Learning data", stage, "OPEN_LEARNING").invoke()
            root.update_idletasks()
            _require_active_navigation(root, "Learning data", stage, "LEARNING_PAGE")
            load = _page_button(root, "Learning data", "Load local learning ZIP…", stage, "LOAD_FIXTURE")
            _run_zip_preview(root, load, "confirm", load_archive=review_fixture[0])
            policy = state["controllers"]["Teach"].policy
            _check(policy.ready is True and tuple(policy.trained_samples()) == review_fixture[1]
                   and state["controllers"]["Imitation"].policy is policy,
                   stage, "REVIEW_FIXTURE_NOT_LOADED")
            state["review_policy"] = policy
            state["review_model_snapshot"] = scope_preview.learning_model_row_snapshot(policy)
            state["review_model_prediction"] = policy.predict_supported_with_reason(EXPECTED_DX, EXPECTED_DY)
            state["review_outputs"] = set(isolated_root.iterdir())
            state["review_base_scaling"] = float(root.tk.call("tk", "scaling"))
            state["review_locale"] = display_language.current()
            _button(root, "Teach", stage, "OPEN_TEACH").invoke()
            root.update_idletasks()
            _require_active_navigation(root, "Teach", stage, "TEACH_PAGE")
            start = _page_button(
                root, "Teach · Signal Catch", "Start supplementary Teach…", stage, "START_SUPPLEMENT",
            )
            state["phase"] = "review_start_focus"
            start.invoke()
            controller = state["controllers"]["Teach"]
            state["review_canvas"] = _canvas_for_page(_page(root, "Teach · Signal Catch", stage), controller, stage)
            _check(state["review_start_confirmations"] == 1 and controller.supplement_active,
                   stage, "SUPPLEMENT_NOT_STARTED")
            state["review_focus_deadline"] = time.monotonic() + 3
        elif phase == "review_start_focus":
            canvas = state["review_canvas"]
            _check(state["controllers"]["Teach"].supplement_active, stage, "SUPPLEMENT_NOT_STARTED")
            if (root.focus_get() is not canvas or not _reachable_in_root(root, canvas)) and (
                    time.monotonic() < state["review_focus_deadline"]):
                return False
            _check_focused_canvas_is_visible(root, canvas, stage)
            state["review_initial_requests"] = state["capture_requests"]
            state["phase"] = "review_record"
            _send_teach_key(root, canvas, "Right", True)
        elif phase == "review_record":
            outcome = state.get("review_outcome")
            if outcome is None:
                canvas = state["review_canvas"]
                _check(root.focus_get() is canvas and state["controllers"]["Teach"].supplement_active,
                       stage, "SUPPLEMENT_LOST_FOCUS")
                if (not state.get("review_left_sent")
                        and state["capture_requests"] - state["review_initial_requests"] >= 12):
                    _send_teach_key(root, canvas, "Right", False)
                    _send_teach_key(root, canvas, "Left", True)
                    state["review_left_sent"] = True
            else:
                _check(outcome.completed is True and state.get("review_left_sent") is True
                       and len(outcome.rows) >= 12
                       and {-1, 1}.issubset({row[3] for row in outcome.rows})
                       and set(outcome.sample_sources) == {"manual_keyboard"},
                       stage, "COMPLETED_TWO_DIRECTION_SUPPLEMENT_REQUIRED")
                _check_review_model()
                state["phase"] = "review_open"
        elif phase == "review_open":
            index = state["review_case"]
            if index < len(review_cases):
                scale = state["review_base_scaling"] * review_cases[index][2]
                root.tk.call("tk", "scaling", scale)
                applied = float(root.tk.call("tk", "scaling"))
                _check(abs(applied - scale) <= max(0.02, scale * 0.01),
                       stage, "REVIEW_DISPLAY_SCALING_MISMATCH")
                desktop_theme.apply_desktop_theme(root, locale=state["review_locale"])
                root.update_idletasks()
            pending = _page_button(root, "Teach · Signal Catch", "Review pending round…", stage, "OPEN_PENDING")
            pending.invoke()
            state["review_dialog"] = _review_window(root, "Review supplementary Teach round")
            state["phase"] = "review_pending"
        elif phase == "review_pending":
            review = state["review_dialog"]
            if not review.winfo_viewable():
                return False
            index = state["review_case"]
            if not state.get("review_fitted"):
                _fit_review_window(review, *review_cases[min(index, len(review_cases) - 1)][:2])
                state["review_fitted"] = True
            table = _review_widget(review, "teach_review_rows", "Treeview")
            rows = _review_rows(table)
            if len(rows) < len(state["review_outcome"].rows):
                return False
            _check(len(rows) == len(state["review_outcome"].rows), stage, "PENDING_ROW_COUNT_MISMATCH")
            _check(rows == state.setdefault("review_rows", rows), stage, "PENDING_ROWS_CHANGED")
            close = _button(review, "Close", stage, "CLOSE_PENDING")
            focus = review.focus_get()
            if focus is None or focus.winfo_toplevel() is not review:
                return False
            _check(focus is close, stage, "PENDING_CLOSE_NOT_FOCUSED")
            if index == len(review_cases):
                close.invoke()
                _check(review.winfo_exists() == 0, stage, "PENDING_CLOSE_DID_NOT_DISMISS")
                _check_review_model()
                state["phase"] = "review_main_close"
                return False
            _start_review_viewport_probe(review, table, close, desktop_theme.COLORS)
        elif phase in ("review_viewport_down", "review_viewport_up"):
            review = state["review_dialog"]
            viewport, close, original_y, top, deadline = state["review_viewport_probe"]
            _check(review.winfo_exists() == 1 and viewport.winfo_exists() == 1
                   and review.focus_get() is viewport and _reachable_in_root(review, viewport),
                   stage, "REVIEW_VIEWPORT_LOST_KEYBOARD_FOCUS")
            first = viewport.yview()[0]
            if phase == "review_viewport_down":
                _check(time.monotonic() < deadline, stage, "REVIEW_PAGE_DOWN_DID_NOT_SCROLL")
                if first <= top + 1e-6:
                    return False
                state["phase"] = "review_viewport_up"
                viewport.event_generate("<KeyPress-Prior>", when="tail")
                return False
            _check(time.monotonic() < deadline, stage, "REVIEW_PAGE_UP_DID_NOT_SCROLL")
            if abs(first - top) > 1e-6:
                return False
            viewport.yview_moveto(original_y)
            _tab_in_review(review, close)
            _check(review.focus_get() is close and _reachable_in_root(review, close),
                   stage, "PENDING_CLOSE_FOCUS_NOT_RESTORED")
            state.pop("review_viewport_probe")

            compare_button = _button(review, "Compare with existing model…", stage, "OPEN_COMPARISON")
            _tab_in_review(review, compare_button)
            _check(_reachable_in_root(review, compare_button), stage, "COMPARISON_BUTTON_NOT_REACHED_BY_TAB")
            state["review_compare_opener"] = compare_button
            compare_button.invoke()
            state["comparison_dialog"] = _review_window(review, "Compare pending Teach round")
            state["phase"] = "review_compare"
        elif phase == "review_main_close":
            if not state["close_prompt_phases"]:
                state["phase"] = "review_close_cancel"
                _close_root(root, "SHUTDOWN")
                _check_cancelled_close(root, "review_close_cancel")
                _check_review_model()
                state["review_fitted"] = False
                state["phase"] = "review_open"
                return False
            _check_cancelled_close(root, "review_close_cancel")
            _check_review_model()
            root.tk.call("tk", "scaling", state["review_base_scaling"])
            desktop_theme.apply_desktop_theme(root, locale=state["review_locale"])
            state["phase"] = "review_close"
            _close_root(root, "SHUTDOWN")
            _check_completed_close(root, ["review_close_cancel", "review_close"])
            _check(_read_reload_zip() == review_fixture[0]
                   and set(isolated_root.iterdir()) == state["review_outputs"],
                   "SHUTDOWN", "REVIEW_CLOSE_CHANGED_FILES")
            return True
        elif phase == "review_compare":
            review, comparison = state["review_dialog"], state["comparison_dialog"]
            if not comparison.winfo_viewable():
                return False
            focus = comparison.focus_get()
            if focus is None or focus.winfo_toplevel() is not comparison:
                return False
            index = state["review_case"]
            tree = _review_widget(comparison, "teach_comparison_rows", "Treeview")
            if len(tree.get_children("")) < len(state["review_outcome"].rows):
                return False
            complete = f"Comparison complete: {len(state['review_outcome'].rows)} pending rows."
            if not any(item.winfo_toplevel() is comparison and item.winfo_class() == "TLabel"
                       and str(item.cget("text")).startswith(complete) for item in _widgets(comparison)):
                return False
            _fit_review_window(comparison, *review_cases[index][:2])
            _check_comparison_layout(review, comparison, tree, index)
            state["review_focus_deadline"] = time.monotonic() + 3
            state["phase"] = "review_dismiss"
        elif phase == "review_dismiss":
            review = state["review_dialog"]
            opener = state["review_compare_opener"]
            _check(review.winfo_exists() == 1 and opener.winfo_exists() == 1
                   and opener.winfo_toplevel() is review, stage, "COMPARISON_OPENER_NOT_AVAILABLE")
            if review.focus_get() is not opener:
                _check(time.monotonic() < state["review_focus_deadline"],
                       stage, "COMPARISON_OPENER_FOCUS_NOT_RESTORED")
                return False
            _check(_reachable_in_root(review, opener), stage, "COMPARISON_OPENER_NOT_REACHABLE")
            state["review_close_button"] = _button(review, "Close", stage, "CLOSE_PENDING_AFTER_COMPARISON")
            state["review_tab_from"] = opener
            state["review_tab_seen"] = {opener}
            state["review_focus_deadline"] = time.monotonic() + 3
            state["phase"] = "review_dismiss_tab"
            opener.event_generate("<KeyPress-Tab>", when="tail")
        elif phase == "review_dismiss_tab":
            review = state["review_dialog"]
            _check(review.winfo_exists() == 1, stage, "PENDING_CLOSED_BEFORE_ESCAPE")
            _check(time.monotonic() < state["review_focus_deadline"], stage, "PENDING_CLOSE_TAB_TIMEOUT")
            focus = review.focus_get()
            if focus is None or focus is state["review_tab_from"]:
                return False
            _check(focus.winfo_toplevel() is review and focus.winfo_viewable() == 1,
                   stage, "PENDING_TAB_FOCUS_LEFT_DIALOG")
            close = state["review_close_button"]
            if focus is not close:
                _check(focus not in state["review_tab_seen"], stage, "PENDING_CLOSE_NOT_REACHED_BY_TAB")
                state["review_tab_seen"].add(focus)
                state["review_tab_from"] = focus
                focus.event_generate("<KeyPress-Tab>", when="tail")
                return False
            _check(_reachable_in_root(review, close), stage, "PENDING_CLOSE_NOT_REACHABLE")
            _check(review.focus_get() is close and str(review) in close.bindtags()
                   and bool(review.bind("<Escape>")), stage, "PENDING_ESCAPE_BINDING_MISSING")
            _key(close, "Escape", True)
            _check(review.winfo_exists() == 0, stage, "PENDING_ESCAPE_DID_NOT_DISMISS")
            _check_review_model()
            state["review_case"] += 1
            state["review_fitted"] = False
            state["phase"] = "review_open"
        else:
            _check(False, stage, "UNKNOWN_REVIEW_PHASE")
        return False

    def _drive_app(root, launch_number: int) -> None:
        try:
            if state["failure"] is not None:
                _destroy_after_failure(root)
                return
            state["phase_steps"] += 1
            if time.monotonic() >= state["overall_deadline"]:
                raise _CheckFailure("MAINLOOP", "HOSTED_UI_TIMEOUT", sys._getframe().f_lineno)
            if state["phase_steps"] > 18_000 or time.monotonic() > state["deadline"]:
                raise _CheckFailure("MAINLOOP", "UI_DRIVER_TIMEOUT", sys._getframe().f_lineno)

            root.update_idletasks()
            if root.winfo_ismapped() != 1 or root.winfo_viewable() != 1:
                attempts = state.get("app_map_wait_attempts", 0) + 1
                _check(attempts <= 100, "STARTUP", "APP_ROOT_NOT_MAPPED_OR_VIEWABLE")
                state["app_map_wait_attempts"] = attempts
                root.after(POLL_INTERVAL_MS, lambda: _drive_app(root, launch_number))
                return

            if state.get("startup_focus_verified") is not True:
                if state.get("app_focus_requested") is not True:
                    state["app_focus_requested"] = True
                    root.focus_force()
                    root.after(POLL_INTERVAL_MS, lambda: _drive_app(root, launch_number))
                    return
                focused = root.focus_get()
                if focused is None or focused.winfo_toplevel() is not root:
                    attempts = state.get("app_focus_wait_attempts", 0) + 1
                    _check(attempts <= 100, "STARTUP", "APP_ROOT_FOCUS_TIMEOUT")
                    state["app_focus_wait_attempts"] = attempts
                    root.after(POLL_INTERVAL_MS, lambda: _drive_app(root, launch_number))
                    return
                state["startup_focus_verified"] = True

            if review_fixture is not None:
                if _drive_review(root):
                    return
            elif launch_number == 1:
                phase = state["phase"]
                if phase == "first_start":
                    focused = root.focus_get()
                    if focused is None or focused.winfo_toplevel() is not root:
                        attempts = state.get("teach_focus_wait_attempts", 0) + 1
                        _check(attempts <= 100, "TEACH", "APP_ROOT_NOT_FOCUSED")
                        state["teach_focus_wait_attempts"] = attempts
                    else:
                        from verify_shell_common import check_home_steps

                        # OpenAI-Codex_SourceCode01: time the same owned Home flow on both hosts.
                        state["onboarding_started"] = time.monotonic()
                        try:
                            check_home_steps(root, SHELL_NAV_LABELS)
                        except AssertionError as error:
                            raise _CheckFailure(
                                "HOME", "HOME_NAVIGATION_STEPS_FAILED",
                                _last_traceback_line(error.__traceback__),
                            ) from None
                        _start_teach(root, stage="TEACH")
                        state["phase"] = "train_right"
                elif phase in ("train_right", "train_left", "train_tail"):
                    if state["phase_steps"] == 1:
                        _check_focused_canvas_is_visible(root, state["training_canvas"], "TEACH")
                    policy = _teaching_policy()
                    count = policy.sample_count
                    if phase == "train_right" and count >= TRAIN_RIGHT_ROWS:
                        canvas = state["training_canvas"]
                        _send_teach_key(root, canvas, "Right", False)
                        _send_teach_key(root, canvas, "Left", True)
                        state["training_action_phase"] = "left"
                        state["phase"] = "train_left"
                    elif phase == "train_left" and count >= TRAIN_RIGHT_ROWS + TRAIN_LEFT_ROWS:
                        canvas = state["training_canvas"]
                        _send_teach_key(root, canvas, "Left", False)
                        _send_teach_key(root, canvas, "Right", True)
                        state["training_action_phase"] = "right"
                        state["phase"] = "train_tail"
                    if (policy.ready and _embedded_status_text(
                            root, state["controllers"].get("Teach"), "TEACH",
                    ) == TEACH_COMPLETE_STATUS):
                        _check(state["phase"] == "train_tail",
                               "TEACH", "ROUND_FINISHED_BEFORE_LABEL_DIVERSITY")
                        canvas = state["training_canvas"]
                        _send_teach_key(root, canvas, "Right", False)
                        policy, rows, prediction = _check_trained_policy("TEACH")
                        teach_controller = state["controllers"].get("Teach")
                        _check(teach_controller is not None and teach_controller.policy is policy,
                               "TEACH", "TRAINED_CONTROLLER_CHANGED")
                        _require_active_navigation(root, "Teach", "TEACH", "TEACH_PAGE")
                        stop_button = _page_button(
                            root, "Teach · Signal Catch", "Stop and clear session",
                            "TEACH", "STOP_TRAINED_ROUND",
                        )
                        stop_button.invoke()
                        root.update_idletasks()
                        _check(_embedded_status_text(
                            root, teach_controller, "TEACH",
                        ) == TEACH_COMPLETE_STATUS,
                               "TEACH", "COMPLETED_ROUND_STATUS_NOT_RETAINED_AFTER_STOP")
                        _check(policy.ready is True and tuple(policy.trained_samples()) == rows,
                               "TEACH", "STOP_CHANGED_TRAINED_MODEL")
                        state["model_before_restart"] = policy
                        state["rows_before_restart"] = tuple(policy.trained_samples())
                        state["trained_prediction"] = prediction
                        state["phase"] = "first_imitate_start"
                    elif state["phase_steps"] > 15_000:
                        raise _CheckFailure("TEACH", "ROUND_DID_NOT_TRAIN", sys._getframe().f_lineno)
                elif phase == "first_imitate_start":
                    # OpenAI-Codex_SourceCode05: Home should offer the ready model without starting it.
                    from verify_shell_common import visible_home_primary_action
                    home_nav = _button(root, "Home", "TEACH", "HOME_NAV")
                    home_nav.invoke()
                    root.update_idletasks()
                    _require_active_navigation(root, "Home", "TEACH", "HOME_PAGE")
                    from tkinter import filedialog
                    from unittest.mock import patch
                    from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

                    try:
                        home_action = visible_home_primary_action(root, "Open Imitate")
                    except AssertionError:
                        raise _CheckFailure("TEACH", "HOME_READY_ACTION_NOT_UNIQUE", sys._getframe().f_lineno) from None
                    _scroll_widget_into_view(root, home_action)
                    _check(home_action.winfo_toplevel() is root and home_action.instate(("!disabled",))
                           and _reachable_in_root(root, home_action),
                           "TEACH", "HOME_READY_ACTION_UNAVAILABLE")
                    policy = state["model_before_restart"]
                    trained_rows = state["rows_before_restart"]
                    recorded_rows = tuple(policy.recorded_samples())
                    dialogs = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
                    confirmations = tuple(state["confirmation_titles"])
                    _check(root.grab_current() is None, "TEACH", "HOME_DIALOG_ALREADY_OPEN")
                    # OpenAI-Codex_SourceCode05: Home navigation must not start either round.
                    with (
                        patch.object(filedialog.Open, "show", return_value="") as open_file,
                        patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start_round,
                    ):
                        home_action.invoke()
                        root.update_idletasks()
                        _require_active_navigation(root, "Imitate", "TEACH", "HOME_IMITATE_PAGE")
                        _page(root, "Imitate · Signal Catch", "TEACH")
                        _check(not start_round.called and not open_file.called,
                               "TEACH", "HOME_IMITATE_STARTED_ACTIVITY")
                        _check(root.grab_current() is None
                               and {item for item in root.winfo_children() if item.winfo_toplevel() is item} == dialogs
                               and tuple(state["confirmation_titles"]) == confirmations,
                               "TEACH", "HOME_IMITATE_OPENED_DIALOG")
                        teach_controller = state["controllers"].get("Teach")
                        imitate_controller = state["controllers"].get("Imitation")
                        _check(teach_controller is not None and teach_controller.policy is policy
                               and imitate_controller is not None and imitate_controller.policy is policy
                               and policy.ready is True and tuple(policy.recorded_samples()) == recorded_rows
                               and tuple(policy.trained_samples()) == trained_rows,
                               "TEACH", "HOME_IMITATE_CHANGED_MODEL")
                        open_teach = _page_button(
                            root, "Imitate · Signal Catch", "Open Teach", "TEACH", "HOME_RETURN_TEACH",
                        )
                        open_teach.invoke()
                        root.update_idletasks()
                        _require_active_navigation(root, "Teach", "TEACH", "HOME_RETURN_TEACH_PAGE")
                        _check(not start_round.called and not open_file.called and root.grab_current() is None
                               and {item for item in root.winfo_children() if item.winfo_toplevel() is item} == dialogs
                               and tuple(state["confirmation_titles"]) == confirmations,
                               "TEACH", "HOME_RETURN_TEACH_STARTED_ACTIVITY")
                    _check(teach_controller.policy is policy and policy.ready is True
                           and tuple(policy.recorded_samples()) == recorded_rows
                           and tuple(policy.trained_samples()) == trained_rows,
                           "TEACH", "HOME_RETURN_TEACH_CHANGED_MODEL")
                    _begin_imitation(root, "IMITATE")
                    state["phase"] = "first_imitate_wait"
                elif phase == "first_imitate_wait":
                    if state["imitation_steps"] == 0:
                        _check_focused_canvas_is_visible(root, state["imitation_canvas"], "IMITATE")
                    state["imitation_steps"] += 1
                    current_left = _pad_left(state["imitation_canvas"], visual_play)
                    if current_left > state["imitation_initial_pad_left"] + 0.01:
                        _stop_imitation(root, "IMITATE")
                        state["first_imitation_ms"] = round(
                            (time.monotonic() - state["onboarding_started"]) * 1000,
                        )
                        _require_active_navigation(root, "Imitate", "CLEAR", "IMITATE_PAGE")
                        open_teach = _page_button(
                            root, "Imitate · Signal Catch", "Open Teach", "CLEAR", "OPEN_TEACH",
                        )
                        open_teach.invoke()
                        root.update_idletasks()
                        _require_active_navigation(root, "Teach", "CLEAR", "TEACH_PAGE")
                        _page(root, "Teach · Signal Catch", "CLEAR")
                        controller = state["controllers"].get("Teach")
                        _check(controller is not None and controller.policy.ready is True
                               and tuple(controller.policy.trained_samples())
                               == tuple(state["rows_before_restart"]),
                               "EXPORT", "TRAINED_MODEL_CHANGED_BEFORE_EXPORT")
                        state["phase"] = "first_export"
                    elif state["imitation_steps"] > 2_000:
                        raise _CheckFailure("IMITATE", "SUPPORTED_ACTION_NOT_OBSERVED",
                                            sys._getframe().f_lineno)
                elif phase == "first_export":
                    controller = state["controllers"].get("Teach")
                    _check(controller is not None and controller.policy.ready is True,
                           "EXPORT", "MODEL_NOT_READY_AT_EXPORT")
                    _export_learning_zip(root)
                    _check(not notice_path.exists(), "NOTICE", "NOTICE_DECISION_WAS_PERSISTED")
                    _check(not preferences_path.exists(), "PREFERENCES", "UNCONSENTED_PREFERENCES_WERE_SAVED")
                    state["phase"] = "first_clear"
                elif phase == "first_clear":
                    nav_button = _button(root, "Teach", "CLEAR", "GLOBAL_TEACH_NAV")
                    _check(_reachable_in_root(root, nav_button),
                           "CLEAR", "GLOBAL_TEACH_NAV_NOT_REACHABLE")
                    nav_button.invoke()
                    root.update_idletasks()
                    _require_active_navigation(root, "Teach", "CLEAR", "TEACH_PAGE")
                    # OpenAI-Codex_SourceCode05: start with a requested frame held by the fake.
                    controller = state["controllers"].get("Teach")
                    state["replacement_frames_left"] = 0
                    state["replacement_capture_count"] = state["capture_requests"]
                    state["replacement_canvas"] = _start_teach_replacement(root, controller)
                    state["phase"] = "first_stop_pending"
                elif phase == "first_stop_pending":
                    controller = state["controllers"].get("Teach")
                    _check_preserved_teach_model(controller)
                    if state["capture_requests"] > state["replacement_capture_count"]:
                        _check(state["replacement_frames_left"] == 0
                               and state["capture_requests"] == state["replacement_capture_count"] + 1,
                               "CLEAR", "PENDING_REPLACEMENT_CAPTURE_MISMATCH")
                        _stop_teach_replacement(root, controller)
                        _check_preserved_teach_model(controller)
                        state["replacement_capture_count"] = state["capture_requests"]
                        state["phase"] = "first_replace"
                elif phase == "first_replace":
                    controller = state["controllers"].get("Teach")
                    _check(state["capture_requests"] == state["replacement_capture_count"]
                           and _embedded_status_text(root, controller, "CLEAR") == "Stopped",
                           "CLEAR", "PENDING_TEACH_SESSION_RESUMED")
                    _require_active_navigation(root, "Teach", "CLEAR", "REPLACEMENT_TEACH_PAGE")
                    _start_teach_replacement(root, controller, focused_canvas=state["replacement_canvas"])
                    # OpenAI-Codex_SourceCode05: allow the app's own idle layout and reveal to finish.
                    state["replacement_layout_settled"] = False
                    state["phase"] = "first_replace_visible"
                    root.after_idle(state.__setitem__, "replacement_layout_settled", True)
                elif phase == "first_replace_visible":
                    _check(state["replacement_layout_settled"] is True,
                           "CLEAR", "REPLACEMENT_LAYOUT_NOT_SETTLED")
                    canvas = state["replacement_canvas"]
                    _check_focused_canvas_is_visible(root, canvas, "CLEAR")
                    _check_preserved_teach_model(state["controllers"].get("Teach"))
                    _check(state["replacement_frames_left"] == 0,
                           "CLEAR", "REPLACEMENT_FRAME_WAS_NOT_HELD")
                    if linux:
                        _verify_linux_canvas_view(root, canvas, "CLEAR")
                        _check_focused_canvas_is_visible(root, canvas, "CLEAR")
                    before_key = clock.value
                    _send_teach_key(root, canvas, "Left", True)
                    _check(state["failure"] is None and clock.value > before_key,
                           "CLEAR", "REPLACEMENT_KEY_CALLBACK_FAILED")
                    state["replacement_key_at"] = clock.value
                    state["replacement_frames_left"] = 1
                    state["phase"] = "first_replace_wait"
                elif phase == "first_replace_wait":
                    if state["replacement_frames_left"] == 0:
                        controller = state["controllers"].get("Teach")
                        policy = state["model_before_restart"]
                        _check(controller is not None and controller.policy is policy
                               and policy.sample_count == 1 and policy.ready is False
                               and policy.predict_supported_with_reason(EXPECTED_DX, EXPECTED_DY)
                               == (None, "untrained"),
                               "CLEAR", "FIRST_SAMPLE_DID_NOT_REPLACE_TRAINED_MODEL")
                        rows = tuple(policy.recorded_samples())
                        _check(len(rows) == 1 and rows[0][0] == 0.0
                               and state["replacement_frame_at"] > state["replacement_key_at"]
                               and abs(rows[0][1] - EXPECTED_DX) < 1e-9
                               and abs(rows[0][2] - EXPECTED_DY) < 1e-9
                               and type(rows[0][3]) is int and rows[0][3] == -1,
                               "CLEAR", "REPLACEMENT_ROW_NOT_FROM_FOCUSED_LEFT_INPUT")
                        _send_teach_key(root, state["replacement_canvas"], "Left", False)
                        _stop_teach_replacement(root, controller)
                        _check(controller.policy is policy and policy.sample_count == 1
                               and policy.ready is False
                               and tuple(policy.recorded_samples()) == rows,
                               "CLEAR", "STOP_CHANGED_REPLACEMENT_MODEL")
                        state["replacement_rows"] = rows
                        state["replacement_capture_count"] = state["capture_requests"]
                        state["replacement_frames_left"] = None
                        state["clear_stop_wait"] = 0
                        state["phase"] = "first_stop_wait"
                elif phase == "first_stop_wait":
                    state["clear_stop_wait"] += 1
                    if state["clear_stop_wait"] >= 8:
                        controller = state["controllers"].get("Teach")
                        policy = state["model_before_restart"]
                        _check(controller is not None and controller.policy is policy
                               and policy.sample_count == 1 and policy.ready is False
                               and tuple(policy.recorded_samples()) == state["replacement_rows"]
                               and state["capture_requests"] == state["replacement_capture_count"]
                               and _embedded_status_text(root, controller, "CLEAR") == "Stopped",
                               "CLEAR", "TEACH_SESSION_RESUMED_AFTER_STOP")
                        archive_bytes = zip_path.read_bytes()
                        _check(hashlib.sha256(archive_bytes).hexdigest() == state["export_sha256"],
                               "CLEAR", "EXPORTED_ZIP_CHANGED_AFTER_CLEAR")
                        state["replacement_close_model"] = scope_preview.learning_model_row_snapshot(policy)
                        state["replacement_close_outputs"] = set(isolated_root.iterdir())
                        state["phase"] = "first_close_cancel"
                        _close_root(root, "SHUTDOWN")
                        _check_cancelled_close(root, "first_close_cancel")
                        state["phase"] = "first_close_discard"
                elif phase == "first_close_discard":
                    _check_cancelled_close(root, "first_close_cancel")
                    controller = state["controllers"].get("Teach")
                    policy = state["model_before_restart"]
                    _check(controller is not None and controller.policy is policy
                           and scope_preview.learning_model_row_snapshot(policy) == state["replacement_close_model"]
                           and state["capture_requests"] == state["replacement_capture_count"]
                           and _embedded_status_text(root, controller, "CLEAR") == "Stopped",
                           "SHUTDOWN", "CANCELLED_CLOSE_CHANGED_REPLACEMENT_MODEL")
                    _check(_read_reload_zip() == state["export_bytes"]
                           and set(isolated_root.iterdir()) == state["replacement_close_outputs"],
                           "SHUTDOWN", "CANCELLED_CLOSE_CHANGED_EXPORTED_FILES")
                    state["phase"] = "first_close"
                    _close_root(root, "SHUTDOWN")
                    _check_completed_close(root, ["first_close_cancel", "first_close"])
                    _check(_read_reload_zip() == state["export_bytes"]
                           and set(isolated_root.iterdir()) == state["replacement_close_outputs"],
                           "SHUTDOWN", "CONFIRMED_CLOSE_CHANGED_EXPORTED_FILES")
                    return
                else:
                    raise _CheckFailure("DRIVER", "UNKNOWN_FIRST_LAUNCH_PHASE",
                                        sys._getframe().f_lineno)
            else:
                phase = state["phase"]
                if phase == "second_load":
                    archive_bytes = _read_reload_zip()
                    _check(hashlib.sha256(archive_bytes).hexdigest() == state["export_sha256"],
                           "RELOAD", "RELOAD_ZIP_DIFFERS_FROM_EXPORTED_BYTES")
                    reloaded_controller = state["controllers"].get("Teach")
                    imitate_controller = state["controllers"].get("Imitation")
                    _check(reloaded_controller is not None and imitate_controller is not None,
                           "RELOAD", "FRESH_CONTROLLERS_MISSING")
                    _check(reloaded_controller.policy is not state["model_before_restart"]
                           and reloaded_controller.policy.sample_count == 0
                           and reloaded_controller.policy.ready is False,
                           "RELOAD", "RESTART_DID_NOT_CLEAR_IN_MEMORY_MODEL")
                    learning_nav = _button(root, "Learning data", "RELOAD", "GLOBAL_LEARNING_DATA_NAV")
                    _check(_reachable_in_root(root, learning_nav),
                           "RELOAD", "GLOBAL_LEARNING_DATA_NAV_NOT_REACHABLE")
                    learning_nav.invoke()
                    root.update_idletasks()
                    _require_active_navigation(root, "Learning data", "RELOAD", "LEARNING_DATA_PAGE")
                    load_button = _page_button(
                        root, "Learning data", "Load local learning ZIP…", "RELOAD", "LOAD_ZIP",
                    )
                    learning_page = _page(root, "Learning data", "RELOAD")
                    fresh_teach_policy, fresh_imitate_policy = (
                        reloaded_controller.policy, imitate_controller.policy,
                    )
                    teach_model_before = scope_preview.learning_model_row_snapshot(fresh_teach_policy)
                    imitate_model_before = scope_preview.learning_model_row_snapshot(fresh_imitate_policy)
                    reviewed_rows_before = _reviewed_numeric_rows(learning_page, "RELOAD")
                    existing_outputs = set(isolated_root.iterdir())

                    _run_zip_preview(root, load_button, "cancel", load_archive=archive_bytes)
                    _require_active_navigation(root, "Learning data", "RELOAD", "LEARNING_DATA_PAGE")
                    _check(state["controllers"].get("Teach") is reloaded_controller
                           and state["controllers"].get("Imitation") is imitate_controller
                           and reloaded_controller.policy is fresh_teach_policy
                           and imitate_controller.policy is fresh_imitate_policy
                           and scope_preview.learning_model_row_snapshot(fresh_teach_policy) == teach_model_before
                           and scope_preview.learning_model_row_snapshot(fresh_imitate_policy) == imitate_model_before
                           and _reviewed_numeric_rows(learning_page, "RELOAD") == reviewed_rows_before,
                           "RELOAD", "CANCELLED_RELOAD_CHANGED_LEARNING_STATE")
                    _check(_read_reload_zip() == archive_bytes
                           and set(isolated_root.iterdir()) == existing_outputs,
                           "RELOAD", "CANCELLED_RELOAD_CHANGED_FILES")

                    load_button = _page_button(
                        root, "Learning data", "Load local learning ZIP…", "RELOAD", "LOAD_ZIP",
                    )
                    _run_zip_preview(root, load_button, "confirm", load_archive=archive_bytes)
                    _check(state["failure"] is None,
                           "RELOAD", "LEARNING_ZIP_CONFIRMATION_FAILED")
                    _check(state["confirmation_titles"].count("Replace local learning data") == 2
                           and state["load_dialog_calls"] == 2,
                           "RELOAD", "RELOAD_CANCEL_CONFIRM_SEQUENCE_INCOMPLETE")
                    _check(_read_reload_zip() == archive_bytes
                           and set(isolated_root.iterdir()) == existing_outputs,
                           "RELOAD", "CONFIRMED_RELOAD_CHANGED_FILES")
                    reloaded = reloaded_controller.policy
                    _check(reloaded is not state["model_before_restart"]
                           and reloaded.ready is True,
                           "RELOAD", "ZIP_DID_NOT_CREATE_READY_MODEL")
                    reloaded_rows = tuple(reloaded.trained_samples())
                    _check(reloaded_rows == state["export_rows"],
                           "RELOAD", "RELOADED_ROWS_DIFFER_FROM_EXPORTED_ROWS")
                    reloaded_prediction, reason = reloaded.predict_supported_with_reason(
                        EXPECTED_DX, EXPECTED_DY,
                    )
                    _check((reloaded_prediction, reason)
                           == (state["trained_prediction"], "supported"),
                           "RELOAD", "RELOADED_PREDICTION_CHANGED")
                    _check(imitate_controller.policy is reloaded,
                           "RELOAD", "IMITATE_CONTROLLER_NOT_REPLACED")
                    state["reloaded_policy"] = reloaded
                    imitate_page_button = _button(root, "Imitate", "RELOAD", "OPEN_IMITATE_PAGE")
                    _check(_reachable_in_root(root, imitate_page_button),
                           "RELOAD", "IMITATE_PAGE_BUTTON_CLIPPED")
                    imitate_page_button.invoke()
                    root.update_idletasks()
                    _require_active_navigation(root, "Imitate", "RELOAD", "IMITATE_PAGE")
                    _begin_imitation(root, "RELOAD_IMITATE", navigate_from_teach=False)
                    state["phase"] = "second_imitate_wait"
                elif phase == "second_imitate_wait":
                    if state["imitation_steps"] == 0:
                        _check_focused_canvas_is_visible(
                            root, state["imitation_canvas"], "RELOAD_IMITATE",
                        )
                    state["imitation_steps"] += 1
                    current_left = _pad_left(state["imitation_canvas"], visual_play)
                    if current_left > state["imitation_initial_pad_left"] + 0.01:
                        _stop_imitation(root, "RELOAD_IMITATE")
                        _check(not notice_path.exists(),
                               "NOTICE", "NOTICE_DECISION_WAS_PERSISTED_AFTER_RESTART")
                        _check(not preferences_path.exists(),
                               "PREFERENCES", "PREFERENCES_WRITTEN_WITHOUT_CONSENT")
                        state["phase"] = "second_close"
                        _close_root(root, "SHUTDOWN")
                        _check_completed_close(root, ["first_close_cancel", "first_close"])
                        return
                    if state["imitation_steps"] > 2_000:
                        raise _CheckFailure("RELOAD_IMITATE", "RELOADED_ACTION_NOT_OBSERVED",
                                            sys._getframe().f_lineno)
                else:
                    raise _CheckFailure("DRIVER", "UNKNOWN_SECOND_LAUNCH_PHASE",
                                        sys._getframe().f_lineno)

            root.after(POLL_INTERVAL_MS, lambda: _drive_app(root, launch_number))
        except _CheckFailure as error:
            _remember_failure(state, error)
            _destroy_after_failure(root)
        except Exception as error:
            _remember_failure(
                state,
                _CheckFailure("DRIVER", "UNEXPECTED_DRIVER_EXCEPTION",
                              _last_traceback_line(error.__traceback__)),
            )
            _destroy_after_failure(root)

    def _controlled_mainloop(root, n=0):
        state["active_root"] = root
        root.bind(
            "<Destroy>",
            lambda event: state["destroyed_roots"].append(root)
            if event.widget is root else None,
            add="+",
        )
        root.report_callback_exception = (
            lambda exc_type, exc_value, tb: _report_callback_exception(
                root, exc_type, exc_value, tb,
            )
        )
        if _is_notice_root(root):
            state["notice_map_attempts"] = 0
            root.after(0, lambda: _notice_driver(root))
            root.after(
                UI_TIMEOUT_MS,
                lambda: (_remember_failure(
                    state, _CheckFailure("NOTICE", "NOTICE_UI_TIMEOUT",
                                         sys._getframe().f_lineno),
                ), _destroy_after_failure(root)),
            )
        else:
            launch_number = state["launch_number"]
            state["deadline"] = time.monotonic() + UI_TIMEOUT_MS / 1000
            state["phase_steps"] = 0
            if review_fixture is not None:
                state["phase"] = "review_load"
            else:
                state["phase"] = "first_start" if launch_number == 1 else "second_load"
            state["app_map_wait_attempts"] = 0
            state["app_focus_wait_attempts"] = 0
            state["app_focus_requested"] = False
            state["startup_focus_verified"] = False
            state["teach_focus_wait_attempts"] = 0
            root.after(0, lambda: _drive_app(root, launch_number))
            root.after(
                UI_TIMEOUT_MS,
                lambda: (_remember_failure(
                    state, _CheckFailure("MAINLOOP", "APP_UI_TIMEOUT",
                                         sys._getframe().f_lineno),
                ), _destroy_after_failure(root)),
            )
        return original_mainloop(root, n)

    def _askokcancel(title, message, **kwargs):
        phase = state["phase"]
        if phase in ("first_close_cancel", "first_close", "review_close_cancel", "review_close"):
            first_round = phase in ("first_close_cancel", "first_close")
            cancel_phase = "first_close_cancel" if first_round else "review_close_cancel"
            expected_prior = [] if phase == cancel_phase else [cancel_phase]
            details = (
                ("Samples in the unsaved demonstration — 1",
                 "This demonstration is not trained yet. Return to Teach to review it.")
                if first_round else ("A Teach round is waiting for review.",)
            )
            expected_body = "\n".join((
                "Closing ShadowPlayer will discard the following data.",
                *details,
                "Choose Cancel to keep working or OK to discard and close.",
            ))
            _check(state["close_prompt_phases"] == expected_prior
                   and title == "Unsaved learning data" and message == expected_body
                   and kwargs.get("parent") is state["active_root"]
                   and kwargs.get("default") == "cancel",
                   "SHUTDOWN", "UNSAVED_CLOSE_PROMPT_CONTRACT_MISMATCH")
            state["close_prompt_phases"].append(phase)
            return phase != cancel_phase
        _check(phase != "second_close", "SHUTDOWN", "UNCHANGED_LOADED_MODEL_PROMPTED_ON_CLOSE")
        if review_fixture is not None:
            _check(title == "Start a supplementary Teach round"
                   and state["phase"] == "review_start_focus"
                   and kwargs.get("parent") is state["active_root"]
                   and state["review_start_confirmations"] == 0,
                   "TEACH_REVIEW", "UNEXPECTED_SUPPLEMENT_CONFIRMATION")
            state["review_start_confirmations"] += 1
            return True
        if title != "Replace Signal Catch demonstration":
            _remember_failure(
                state, _CheckFailure("CONFIRMATION", "UNEXPECTED_CONFIRMATION", sys._getframe().f_lineno),
            )
            return False
        _check(state["phase"] in ("first_clear", "first_replace")
               and kwargs.get("parent") is state["active_root"]
               and kwargs.get("default") == "cancel",
               "CLEAR", "REPLACEMENT_CONFIRMATION_CONTRACT_MISMATCH")
        _check_preserved_teach_model(state["controllers"].get("Teach"))
        expected_count = len(state["export_rows"])
        _check(message == (
            "When this Teach round records its first sample, it will replace the current "
            f"{expected_count} in-memory samples and model. Export the learning ZIP first if you want to keep them."
        ), "CLEAR", "REPLACEMENT_CONFIRMATION_TEXT_MISMATCH")
        state["confirmation_titles"].append(title)
        return True

    def _deny_unexpected_messagebox(*_args, **_kwargs):
        failure = _CheckFailure("CONFIRMATION", "UNEXPECTED_NATIVE_MESSAGEBOX", sys._getframe(1).f_lineno)
        _remember_failure(state, failure)
        raise failure


    def _deny_browser_open(*_args, **_kwargs):
        _remember_failure(
            state,
            _CheckFailure("ISOLATION", "EXTERNAL_BROWSER_ATTEMPTED", sys._getframe(1).f_lineno),
        )
        return False

    def _save_dialog(**kwargs):
        if kwargs.get("title") != "Export selected learning data":
            _remember_failure(
                state, _CheckFailure("EXPORT", "UNEXPECTED_SAVE_DIALOG", sys._getframe(1).f_lineno),
            )
            return ""
        _check(_safe_child_path(isolated_root, zip_path),
               "EXPORT", "ZIP_DESTINATION_OUTSIDE_RUNNER_TEMP")
        _check(not zip_path.exists(), "EXPORT", "ZIP_DESTINATION_ALREADY_EXISTS")
        state["save_dialog_calls"] += 1
        return str(zip_path)

    def _load_dialog(**kwargs):
        if kwargs.get("title") != "Load local learning ZIP":
            _remember_failure(
                state, _CheckFailure("RELOAD", "UNEXPECTED_OPEN_DIALOG", sys._getframe(1).f_lineno),
            )
            return ""
        _check(zip_path.is_file() and _safe_child_path(isolated_root, zip_path),
               "RELOAD", "ZIP_SOURCE_OUTSIDE_RUNNER_TEMP")
        state["load_dialog_calls"] += 1
        return str(zip_path)

    with tempfile.TemporaryDirectory(
        prefix="shadowplayer-teach-ui-", dir=str(runner_temp),
    ) as temporary_directory:
        isolated_root = Path(temporary_directory).resolve()
        _check(_safe_child_path(runner_temp, isolated_root),
               "ISOLATION", "TEMPORARY_DIRECTORY_OUTSIDE_RUNNER_TEMP")
        notice_path = isolated_root / "notice-acceptance.json"
        preferences_path = isolated_root / "app-preferences.json"
        zip_path = isolated_root / "signal-catch-learning.zip"
        state["temporary_root"] = isolated_root
        state["notice_path"] = notice_path
        state["preferences_path"] = preferences_path
        state["zip_path"] = zip_path
        state["phase"] = "first_start"
        state["overall_deadline"] = (
            time.monotonic() + TOTAL_TIMEOUT_SECONDS if review_fixture is None else review_deadline
        )

        if notice_path.exists() or preferences_path.exists() or zip_path.exists():
            raise _CheckFailure("ISOLATION", "TEMPORARY_FIXTURE_NOT_EMPTY", sys._getframe().f_lineno)
        if review_fixture is not None:
            archive, exported_rows = review_fixture
            _check(type(archive) is bytes and bool(archive) and bool(exported_rows)
                   and _safe_child_path(isolated_root, zip_path),
                   "TEACH_REVIEW", "REVIEW_ARCHIVE_FIXTURE_INVALID")
            with zip_path.open("xb") as stream:
                stream.write(archive)
            state["export_rows"] = exported_rows

        def _preference_path(*args, **_kwargs):
            if linux and args:
                _check(args == (os.environ["XDG_CONFIG_HOME"],),
                       "ISOLATION", "LINUX_PREFERENCES_CONFIG_PATH_MISMATCH")
            return str(preferences_path)

        def _notice_path(*args, **_kwargs):
            if linux:
                _check(args == (os.environ["XDG_CONFIG_HOME"],),
                       "ISOLATION", "LINUX_NOTICE_CONFIG_PATH_MISMATCH")
            return notice_path

        if linux:
            linux_patchers = (
                patch.object(linux_windows, "LinuxWindows", _OwnedLinuxWindowApi),
                patch.object(scope_preview._RegisteredTkModule, "Tk", _track_linux_root),
                patch.object(window_action_linux, "LinuxWindowActionAdapter", _BlockedActionAdapter),
                patch.object(linux_inputs, "LinuxJoystickBackend", _BlockedNativeDevice),
                patch.object(linux_inputs, "LinuxCanvasPointerBridge", _SyntheticPointerBridge),
                patch.object(linux_xi2, "LinuxXI2CanvasApi", side_effect=_synthetic_xi2_api),
            )
        else:
            linux_patchers = ()

        patchers = (
            patch.object(scope_preview, "Windows", _NoWindowApi),
            patch.object(scope_preview, "app_preferences_path", side_effect=_preference_path),
            patch.object(privacy_notice, "notice_acceptance_path", side_effect=_notice_path),
            patch.object(privacy_notice, "complete_notice_decision", side_effect=_record_notice_decision),
            patch.object(window_action_win32, "Win32WindowActionAdapter", _BlockedActionAdapter),
            patch.object(input_devices, "InputDeviceSession", _KeyboardOnlySession),
            patch.object(input_devices, "Win32CanvasPointerBridge", _SyntheticPointerBridge),
            patch.object(input_devices, "WinMMJoystickApi", _BlockedNativeDevice),
            patch.object(input_devices, "WinMMJoystickBackend", _BlockedNativeDevice),
            patch.object(visual_play, "CanvasCaptureWorker", _SyntheticCanvasCaptureWorker),
            patch.object(visual_play, "time", clock),
            patch.object(visual_play, "main", new=_record_embedded_controller),
            patch.object(desktop_shell.DesktopShell, "__init__", new=_record_desktop_shell),
            patch.object(tk.Tk, "mainloop", _controlled_mainloop),
            patch.object(messagebox, "askokcancel", side_effect=_askokcancel),
            *(patch.object(messagebox, method, side_effect=_deny_unexpected_messagebox)
              for method in ("askyesno", "askyesnocancel", "askquestion", "askretrycancel",
                             "showinfo", "showwarning", "showerror")),
            patch.object(filedialog, "asksaveasfilename", side_effect=_save_dialog),
            patch.object(filedialog, "askopenfilename", side_effect=_load_dialog),
            patch.object(scope_preview.webbrowser, "open", side_effect=_deny_browser_open),
            patch.object(ai_assist, "MultimodalClient", _BlockedTransport),
            patch.object(ollama_local, "OllamaLocalClient", _BlockedTransport),
            patch.object(scope_preview, "OllamaLocalClient", _BlockedTransport),
        )

        try:
            with ExitStack() as stack:
                from verify_shell_common import declined_update_checks

                stack.enter_context(declined_update_checks())
                for patcher in (*patchers, *linux_patchers):
                    stack.enter_context(patcher)

                def close_linux_backends():
                    for backend in reversed(state["linux_backends"]):
                        backend.close()

                if linux:
                    stack.callback(close_linux_backends)

                _check(scope_preview.app_preferences_path() == str(preferences_path),
                       "ISOLATION", "PREFERENCES_PATH_NOT_REDIRECTED")
                initial_preferences = scope_preview.load_app_preferences(preferences_path)
                _check(initial_preferences.get("storage_consent") is False,
                       "PREFERENCES", "STORAGE_CONSENT_NOT_DISABLED")

                if review_fixture is not None:
                    state["launch_number"] = 3
                    try:
                        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                            app_result = scope_preview.main([])
                    except SystemExit as error:
                        if state["failure"] is not None:
                            raise state["failure"] from None
                        raise _CheckFailure("TEACH_REVIEW", "APP_SYSTEM_EXIT",
                                            _last_traceback_line(error.__traceback__)) from None
                    if state["failure"] is not None:
                        raise state["failure"]
                    _check(app_result is None and state["phase"] == "review_close"
                           and state["review_case"] == len(review_cases)
                           and state["review_start_confirmations"] == 1 and state["load_dialog_calls"] == 1
                           and state["notice_acceptances"] == [(True, False)]
                           and state["notice_decisions"] == [(True, False)]
                           and len(state["desktop_shells"]) == 1
                           and all(root in state["destroyed_roots"] for root in state["desktop_shells"]),
                           "TEACH_REVIEW", "REVIEW_SESSION_DID_NOT_FINISH")
                    _check(state["capture_requests"] >= 12 and state["pointer_session_attempts"] == 0
                           and state["pointer_bridge_native_attempts"] == 0
                           and not notice_path.exists() and not preferences_path.exists(),
                           "TEACH_REVIEW", "REVIEW_SESSION_ISOLATION_FAILED")
                    if linux:
                        roots = state["owned_linux_roots"]
                        _check(len(roots) == 2 and len(state["linux_backends"]) == 1
                               and set(roots) == set(state["linux_registrations"])
                               and set(roots) == set(state["destroyed_roots"])
                               and state["linux_canvas_requests"] == state["capture_requests"],
                               "TEACH_REVIEW", "LINUX_REVIEW_CANVAS_NOT_OWNED")
                    return

                state["launch_number"] = 1
                try:
                    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                        app_result = scope_preview.main([])
                except SystemExit as error:
                    raise _CheckFailure(
                        "STARTUP", "APP_SYSTEM_EXIT",
                        _last_traceback_line(error.__traceback__),
                    ) from None
                if state["failure"] is not None:
                    raise state["failure"]
                _check(app_result is None, "STARTUP", "FIRST_APP_RETURNED_EARLY")
                _check(state["phase"] == "first_close",
                       "SHUTDOWN", "FIRST_APP_FLOW_INCOMPLETE")
                _check(not notice_path.exists() and not preferences_path.exists(),
                       "CONSENT", "UNREMEMBERED_DECISIONS_WERE_SAVED")
                _check(scope_preview.load_app_preferences(preferences_path).get("storage_consent") is False,
                       "PREFERENCES", "RESTART_PREFERENCE_STORAGE_NOT_DISABLED")

                try:
                    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                        # The hosted launches share an interpreter. Collect retired Tk cycles
                        # on their owner after the first close and before the next app starts.
                        _check(time.monotonic() < state["overall_deadline"],
                               "SHUTDOWN", "RESTART_CLEANUP_TIMEOUT")
                        gc.collect()
                        _check(time.monotonic() < state["overall_deadline"],
                               "SHUTDOWN", "RESTART_CLEANUP_TIMEOUT")
                        state["launch_number"] = 2
                        app_result = scope_preview.main([])
                except SystemExit as error:
                    raise _CheckFailure(
                        "STARTUP", "APP_SYSTEM_EXIT",
                        _last_traceback_line(error.__traceback__),
                    ) from None
                if state["failure"] is not None:
                    raise state["failure"]
                _check(app_result is None, "STARTUP", "SECOND_APP_RETURNED_EARLY")
                _check(state["phase"] == "second_close",
                       "SHUTDOWN", "SECOND_APP_FLOW_INCOMPLETE")
                _check(state["notice_acceptances"] == [(True, False)] * 2
                       and state["notice_decisions"] == [(True, False)] * 2,
                       "NOTICE", "NOTICE_WAS_NOT_RESHOWN_WITHOUT_REMEMBERING")
                _check(state["load_dialog_calls"] == 2,
                       "RELOAD", "ZIP_LOAD_DIALOG_NOT_USED")
                _check(state["capture_requests"] >= 24,
                       "CAPTURE", "SYNTHETIC_FRAMES_NOT_CONSUMED")
                _check(len(state["input_sessions"]) >= 4
                       and all(session.keyboard_enabled for session in state["input_sessions"]),
                       "INPUT", "KEYBOARD_SOURCE_NOT_AVAILABLE")
                _check(state["pointer_bridge_native_attempts"] == 0,
                       "ISOLATION", "NATIVE_POINTER_BRIDGE_ATTEMPTED")
                _check(state["pointer_session_attempts"] == 0,
                       "ISOLATION", "KEYBOARD_SESSION_POINTER_CALLBACK_ATTEMPTED")
                _check(state["imitation_actions"] and len(state["imitation_actions"]) == 2,
                       "IMITATE", "BOTH_IMITATION_ROUNDS_NOT_OBSERVED")
                _check(not preferences_path.exists() and not notice_path.exists(),
                       "CONSENT", "LOCAL_SETTINGS_WERE_PERSISTED_WITHOUT_CONSENT")
                _check(len(state["desktop_shells"]) == 2
                       and all(root in state["destroyed_roots"] for root in state["desktop_shells"]),
                       "SHUTDOWN", "DESKTOP_SHELLS_NOT_CLOSED_AND_REOPENED")
                if linux:
                    roots = state["owned_linux_roots"]
                    _check(len(roots) == 4 and len(state["linux_backends"]) == 2
                           and set(roots) == set(state["linux_registrations"])
                           and set(roots) == set(state["destroyed_roots"]),
                           "SHUTDOWN", "LINUX_OWNED_ROOTS_NOT_CLOSED_AND_REOPENED")
                    _check(state["linux_canvas_requests"] == state["capture_requests"]
                           and state["linux_scroll_verified"] is True,
                           "CAPTURE", "LINUX_OWNED_CANVAS_NOT_VERIFIED")
                    _check(type(state["first_imitation_ms"]) is int and state["first_imitation_ms"] > 0,
                           "IMITATE", "LINUX_SYNTHETIC_TIMING_NOT_RECORDED")
                return (state["first_imitation_ms"], (state["export_bytes"], state["export_rows"]),
                        state["overall_deadline"])
        except _CheckFailure:
            raise
        except Exception as error:
            raise _CheckFailure(
                "HARNESS", "UNEXPECTED_HARNESS_EXCEPTION",
                _last_traceback_line(error.__traceback__),
            ) from error


def _run_hosted_linux() -> tuple[int, int]:
    import signal

    def timeout(_signum, _frame):
        raise _LinuxWallTimeout()

    previous = signal.signal(signal.SIGALRM, timeout)
    wall_deadline = time.monotonic() + TOTAL_TIMEOUT_SECONDS
    signal.setitimer(signal.ITIMER_REAL, TOTAL_TIMEOUT_SECONDS)
    try:
        runner_temp, source_root, helpers = _validate_linux_host()
        with tempfile.TemporaryDirectory(prefix="shadowplayer-linux-teach-", dir=runner_temp) as directory:
            sandbox = Path(directory).resolve(strict=True)
            _install_linux_sandbox(helpers, sandbox, runner_temp)
            started = time.monotonic()
            first_imitation_ms, fixture, deadline = _run_ui(runner_temp, source_root, linux=True)
            elapsed_ms = round((time.monotonic() - started) * 1000)
            _run_ui(runner_temp, source_root, linux=True, review_fixture=fixture,
                    review_deadline=min(deadline, wall_deadline))
            return first_imitation_ms, elapsed_ms
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def main() -> int:
    linux = sys.platform == "linux"
    try:
        if linux:
            first_imitation_ms, elapsed_ms = _run_hosted_linux()
        else:
            runner_temp, source_root = _validate_host()
            # Like the Linux measurement, include both launches and the full ZIP round trip.
            started = time.monotonic()
            first_imitation_ms, fixture, deadline = _run_ui(runner_temp, source_root)
            elapsed_ms = round((time.monotonic() - started) * 1000)
            _check(type(first_imitation_ms) is int and 0 < first_imitation_ms <= elapsed_ms < 300_000,
                   "TIMING", "WINDOWS_SYNTHETIC_TIMING_INVALID")
            _run_ui(runner_temp, source_root, review_fixture=fixture,
                    review_deadline=min(deadline, started + TOTAL_TIMEOUT_SECONDS))
    except _LinuxWallTimeout:
        return _emit_failure("WALL", "HOSTED_UI_TIMEOUT", 0)
    except _CheckFailure as error:
        return _emit_failure(error.stage, error.code, error.line)
    except Exception as error:
        return _emit_failure(
            "HARNESS", "UNEXPECTED_EXCEPTION", _last_traceback_line(error.__traceback__),
        )

    print("TEACH_REVIEW_LAYOUT_OK synthetic=1 cases=2 cancellation_preserved=1")
    if linux:
        print(
            "LINUX_TEACH_UI_OK synthetic=1 owned_canvas=1 zip_roundtrip=1 "
            f"first_imitation_ms={first_imitation_ms} roundtrip_ms={elapsed_ms}",
        )
    else:
        print(
            "TEACH_UI_TIMING synthetic=1 zip_roundtrip=1 "
            f"first_imitation_ms={first_imitation_ms} roundtrip_ms={elapsed_ms}",
        )
        print("TEACH_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# Signature: OpenAI-Codex_SourceCode02
# Signature: OpenAI-Codex_SourceCode04
