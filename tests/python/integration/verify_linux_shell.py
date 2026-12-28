"""Hosted Linux Tk smoke for the real ShadowPlayer source app.

This check is inert when imported and runs only on the owned GitHub-hosted
Linux Xvfb/Openbox job. The main smoke simulates notice acceptance in memory.
A separate startup check drives the real notice and cancels it. Neither path
persists a notice decision. The only pixels
read are from the app-owned 480x300 Signal Catch canvas under the registered
ShadowPlayer X11 client. External window enumeration and action dispatch are
guarded so this check cannot inspect or control another window.

OpenAI-Codex_linux_launch_qa
OpenAI-Codex_SourceCode02
"""

from __future__ import annotations

from contextlib import ExitStack
from enum import Enum
import os
from pathlib import Path
import signal
import sys
import tempfile
from time import monotonic
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch


EXPECTED_PAGE_LABELS = (
    "Home",
    "Game Monitor",
    "Teach",
    "Imitate",
    "AI assist",
    "Learning data",
)
UNAUTHORIZED_AI_ACTIONS = (
    "AI review selected scope…",
    "Read selected region (vision)…",
    "Accept training label…",
    "Reject suggestion…",
)
UI_TIMEOUT_MS = 20_000
WALL_TIMEOUT_SECONDS = 45


class _CheckFailure(RuntimeError):
    def __init__(self, stage: str, code: str, line: int) -> None:
        super().__init__(code)
        self.stage = stage
        self.code = code
        self.line = line


# OpenAI-Codex_SourceCode05
class _CallbackPhase(Enum):
    STARTUP = "STARTUP"
    NOTICE_XDG = "NOTICE_XDG"
    HOME = "HOME"
    HOME_STEPS = "HOME_STEPS"
    SETTINGS_LAYOUT = "SETTINGS_LAYOUT"
    UPDATE_REFUSAL = "UPDATE_REFUSAL"
    UPDATE_CHOICES = "UPDATE_CHOICES"
    MONITOR = "MONITOR"
    TEACH = "TEACH"
    IMITATE = "IMITATE"
    AI_ASSIST = "AI_ASSIST"
    AI_REQUEST_REVIEW = "AI_REQUEST_REVIEW"
    LEARNING_DATA = "LEARNING_DATA"
    HOME_RETURN = "HOME_RETURN"
    SHUTDOWN = "SHUTDOWN"


_CALLBACK_MODULES = {
    "__main__": "verify_linux_shell",
    "verify_linux_shell": "verify_linux_shell",
    "verify_shell_common": "verify_shell_common",
    "tkinter": "tkinter",
    "tkinter.ttk": "ttk",
    "shadowplayer_worker.app.desktop_shell": "desktop_shell",
    "shadowplayer_worker.app.display_language_ui": "display_language_ui",
    "shadowplayer_worker.app.learning_workspace_ui": "learning_workspace_ui",
    "shadowplayer_worker.app.privacy_notice_ui": "privacy_notice_ui",
    "shadowplayer_worker.app.scope_preview": "scope_preview",
    "shadowplayer_worker.app.update_ui": "update_ui",
    "shadowplayer_worker.practice.visual_play": "visual_play",
}
_CALLBACK_EXCEPTION_KINDS = (
    (_CheckFailure, "CheckFailure"),
    (AssertionError, "AssertionError"),
    (AttributeError, "AttributeError"),
    (IndexError, "IndexError"),
    (KeyError, "KeyError"),
    (NameError, "NameError"),
    (OSError, "OSError"),
    (RuntimeError, "RuntimeError"),
    (TypeError, "TypeError"),
    (ValueError, "ValueError"),
    (tk.TclError, "TclError"),
)


def _leaf_traceback(tb):
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    return tb


class _CallbackFailure(_CheckFailure):
    def __init__(self, exc_type, trace, phase: _CallbackPhase) -> None:
        trace = _leaf_traceback(trace)
        line = 0 if trace is None else trace.tb_lineno
        module_name = None if trace is None else trace.tb_frame.f_globals.get("__name__")
        super().__init__("CALLBACK", "TK_CALLBACK_EXCEPTION", line)
        self.module = _CALLBACK_MODULES.get(module_name, "other") if type(module_name) is str else "other"
        self.exception_kind = next(
            (label for kind, label in _CALLBACK_EXCEPTION_KINDS if exc_type is kind), "other",
        )
        self.phase = phase.value


class _DriverFailure(_CheckFailure):
    def __init__(self, error: Exception, phase: _CallbackPhase) -> None:
        origin = error.__traceback__
        leaf = _leaf_traceback(origin)
        inner_line = 0 if leaf is None else leaf.tb_lineno
        module_name = None if leaf is None else leaf.tb_frame.f_globals.get("__name__")
        super().__init__("DRIVER", "UNEXPECTED_DRIVER_EXCEPTION", inner_line)
        self.caller_line = 0 if origin is None else origin.tb_lineno
        self.module = _CALLBACK_MODULES.get(module_name, "other") if type(module_name) is str else "other"
        self.exception_kind = next(
            (label for kind, label in _CALLBACK_EXCEPTION_KINDS if type(error) is kind), "other",
        )
        self.phase = phase.value

    def diagnostic_fields(self) -> str:
        return (
            f" module={self.module} exception_kind={self.exception_kind} phase={self.phase}"
            f" caller_line={self.caller_line} inner_line={self.line}"
        )


class _WallTimeout(BaseException):
    pass


def _require(condition: bool, stage: str, code: str) -> None:
    if condition is not True:
        raise _CheckFailure(stage, code, sys._getframe(1).f_lineno)


def _last_traceback_line(tb) -> int:
    line = 0
    while tb is not None:
        line = tb.tb_lineno
        tb = tb.tb_next
    return line


# OpenAI-Codex_SourceCode03: read only the registered Openbox client on the existing X11 connection.
def _check_openbox_size_limits(words):
    _require(bool(words) and 0 <= words[0] < 1 << 32, "X11", "OPENBOX_FRAME_HINTS_INVALID")
    flags = words[0]

    def size_at(offset):
        size = words[offset:offset + 2]
        _require(len(size) == 2 and all(0 <= extent < 1 << 31 for extent in size),
                 "X11", "OPENBOX_FRAME_HINTS_INVALID")
        return size

    minimum = size_at(5) if flags & (1 << 4) else (0, 0)  # PMinSize
    if minimum == (0, 0) and flags & (1 << 8):  # PBaseSize substitutes for an unset minimum.
        minimum = size_at(15)
    if flags & (1 << 5):  # PMaxSize: an unadvertised maximum does not cap resizing.
        maximum = size_at(7)
        _require(max(1, minimum[0]) < maximum[0], "X11", "OPENBOX_FRAME_WIDTH_LOCKED")
        _require(max(1, minimum[1]) < maximum[1], "X11", "OPENBOX_FRAME_HEIGHT_LOCKED")


# OpenAI-Codex_SourceCode05: read the close protocol from the owned X11 client.
def _check_openbox_close_protocol(client, window):
    stage = "X11"
    try:
        protocols = client._display.intern_atom("WM_PROTOCOLS", only_if_exists=True)
        delete_window = client._display.intern_atom("WM_DELETE_WINDOW", only_if_exists=True)
        _require(bool(protocols and delete_window), stage, "OPENBOX_CLOSE_PROTOCOL_MISSING")
        atom_type = client._Xatom.ATOM
        advertised = window.get_property(protocols, atom_type, 0, 16)
        _require(advertised is not None, stage, "OPENBOX_CLOSE_PROTOCOL_MISSING")
        _require(advertised.property_type == atom_type and advertised.format == 32
                 and advertised.bytes_after == 0 and len(advertised.value) <= 16,
                 stage, "OPENBOX_CLOSE_PROTOCOL_INVALID")
        _require(delete_window in advertised.value, stage, "OPENBOX_CLOSE_PROTOCOL_MISSING")
    except _CheckFailure:
        raise
    except Exception as error:
        raise _CheckFailure(stage, "OPENBOX_CLOSE_PROTOCOL_QUERY_FAILED",
                            _last_traceback_line(error.__traceback__)) from None


def _check_openbox_shell_frame(root, api, tk_xid, client_xid, *, check_close_protocol=False):
    stage = "X11"
    _require(root.winfo_id() == tk_xid and type(client_xid) is int
             and 0 < client_xid < 1 << 32,
             stage, "OPENBOX_FRAME_IDENTITY_INVALID")
    try:
        client = api._get_client()
        _require(client_xid in client._registered_application_windows
                 and client._application_window_is_current(client_xid) is True,
                 stage, "OPENBOX_FRAME_IDENTITY_INVALID")
        window = client._window(client_xid)
        atoms = client._Xatom
        # Bound the read to the ICCCM structure. Missing fields are ignored unless advertised.
        hints = window.get_property(atoms.WM_NORMAL_HINTS, atoms.WM_SIZE_HINTS, 0, 18)
        if hints is not None:
            _require(hints.property_type == atoms.WM_SIZE_HINTS and hints.format == 32,
                     stage, "OPENBOX_FRAME_HINTS_INVALID")
            _check_openbox_size_limits(tuple(hints.value))
        if check_close_protocol:
            _check_openbox_close_protocol(client, window)
        _require(root.winfo_id() == tk_xid
                 and client._application_window_is_current(client_xid) is True,
                 stage, "OPENBOX_FRAME_IDENTITY_CHANGED")
    except _CheckFailure:
        raise
    except Exception as error:
        raise _CheckFailure(stage, "OPENBOX_FRAME_HINTS_UNAVAILABLE",
                            _last_traceback_line(error.__traceback__)) from None


def _validate_host() -> tuple[Path, Path]:
    _require(sys.platform == "linux", "HOST", "LINUX_REQUIRED")
    _require(sys.implementation.name == "cpython", "HOST", "CPYTHON_REQUIRED")
    _require(sys.flags.dont_write_bytecode == 1, "HOST", "PYTHON_B_REQUIRED")
    _require(len(sys.argv) == 1, "HOST", "ARGUMENTS_NOT_ALLOWED")

    expected = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Linux",
    }
    for name, value in expected.items():
        _require(os.environ.get(name) == value, "HOST", "RUNNER_IDENTITY_MISMATCH")

    _require(not os.environ.get("WAYLAND_DISPLAY"), "HOST", "X11_XVFB_REQUIRED")
    display_name = os.environ.get("DISPLAY")
    xauthority = os.environ.get("XAUTHORITY")
    _require(type(display_name) is str and bool(display_name), "HOST", "DISPLAY_REQUIRED")
    _require(type(xauthority) is str and bool(xauthority), "HOST", "XAUTHORITY_REQUIRED")
    _require(Path(xauthority).is_file(), "HOST", "XAUTHORITY_UNAVAILABLE")

    runner_temp_value = os.environ.get("RUNNER_TEMP")
    _require(type(runner_temp_value) is str and bool(runner_temp_value),
             "HOST", "RUNNER_TEMP_REQUIRED")
    runner_temp = Path(runner_temp_value)
    _require(runner_temp.is_absolute() and runner_temp.is_dir() and not runner_temp.is_symlink(),
             "HOST", "RUNNER_TEMP_UNAVAILABLE")
    runner_temp = runner_temp.resolve(strict=True)

    source_root = Path(__file__).resolve().parents[3]
    _require(Path.cwd().resolve() == source_root, "SOURCE", "SOURCE_ROOT_REQUIRED")
    app_entry = source_root / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
    _require(app_entry.is_file(), "SOURCE", "APP_ENTRY_UNAVAILABLE")
    return source_root, runner_temp


def _verify_openbox(display_name: str) -> None:
    try:
        from Xlib import X, display as xdisplay
        connection = xdisplay.Display(display_name)
    except Exception as error:
        raise _CheckFailure("X11", "DISPLAY_CONNECTION_FAILED",
                            _last_traceback_line(error.__traceback__)) from None

    try:
        root = connection.screen().root
        check_atom = connection.intern_atom("_NET_SUPPORTING_WM_CHECK", only_if_exists=True)
        _require(bool(check_atom), "X11", "OPENBOX_EWMH_MISSING")
        root_value = root.get_full_property(check_atom, X.AnyPropertyType)
        _require(root_value is not None and len(root_value.value) == 1,
                 "X11", "OPENBOX_NOT_READY")
        wm_id = int(root_value.value[0])
        wm_window = connection.create_resource_object("window", wm_id)
        wm_value = wm_window.get_full_property(check_atom, X.AnyPropertyType)
        _require(wm_value is not None and len(wm_value.value) == 1
                 and int(wm_value.value[0]) == wm_id,
                 "X11", "OPENBOX_IDENTITY_INVALID")

        name_atom = connection.intern_atom("_NET_WM_NAME", only_if_exists=True)
        name_property = (
            wm_window.get_full_property(name_atom, X.AnyPropertyType)
            if name_atom else None
        )
        name_value = getattr(name_property, "value", b"") if name_property else b""
        if isinstance(name_value, str):
            wm_name = name_value
        else:
            wm_name = bytes(name_value).decode("utf-8", "replace")
        _require("openbox" in wm_name.casefold(), "X11", "OPENBOX_REQUIRED")
    finally:
        connection.close()


def _install_private_environment(sandbox_root: Path, runner_temp: Path) -> None:
    names = (
        "GITHUB_ACTIONS", "GITHUB_REPOSITORY", "RUNNER_ENVIRONMENT", "RUNNER_OS",
        "RUNNER_TEMP", "DISPLAY", "XAUTHORITY", "GITHUB_REF",
        "TCL_LIBRARY", "TK_LIBRARY", "LD_LIBRARY_PATH", "LANG", "LC_ALL",
    )
    allowed = {name: os.environ[name] for name in names if name in os.environ}
    home = sandbox_root / "home"
    config = sandbox_root / "config"
    data = sandbox_root / "data"
    state = sandbox_root / "state"
    temporary = sandbox_root / "tmp"
    for directory in (home, config, data, state, temporary):
        directory.mkdir(mode=0o700, exist_ok=False)

    os.environ.clear()
    os.environ.update(allowed)
    os.environ.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(config),
        "XDG_DATA_HOME": str(data),
        "XDG_STATE_HOME": str(state),
        "TMPDIR": str(temporary),
        "TEMP": str(temporary),
        "TMP": str(temporary),
        "PYTHONPATH": "src/python",
        "PYTHONDONTWRITEBYTECODE": "1",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    })
    for name in ("GITHUB_TOKEN", "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"):
        _require(name not in os.environ, "ISOLATION", "SECRET_ENV_NOT_SCRUBBED")
    _require(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) == runner_temp,
             "ISOLATION", "RUNNER_TEMP_CHANGED")


def _widgets(root):
    pending = [root]
    while pending:
        parent = pending.pop()
        children = parent.winfo_children()
        pending.extend(children)
        yield from children


def _owned_canvas_viewports(root, page, canvas):
    """Find the owned canvas ancestors, including the desktop scroll page."""
    widget = canvas.master
    viewports = []
    depth = 0
    page_seen = canvas is page
    while widget is not None and widget is not root and depth < 32:
        depth += 1
        if widget is page:
            page_seen = True
        if widget.winfo_class() == "Canvas":
            viewports.append(widget)
        widget = widget.master
    return viewports, depth, page_seen and widget is root


def _canvas_evidence(root, canvas, viewports, depth, owned):
    """Only bounded counts and booleans may be included in diagnostics."""
    def fits(widget, container):
        if container is None:
            return False
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        left, top = container.winfo_rootx(), container.winfo_rooty()
        return (left <= x and top <= y
                and x + widget.winfo_width() <= left + container.winfo_width()
                and y + widget.winfo_height() <= top + container.winfo_height())

    x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
    in_screen = (0 <= x and 0 <= y
                 and x + canvas.winfo_width() <= root.winfo_screenwidth()
                 and y + canvas.winfo_height() <= root.winfo_screenheight())
    return {
        "depth": min(depth, 32), "owned": owned, "viewports": len(viewports),
        "mapped": canvas.winfo_ismapped() == 1,
        "viewable": canvas.winfo_viewable() == 1,
        "viewport_viewable": bool(viewports) and all(view.winfo_viewable() == 1 for view in viewports),
        "size": (canvas.winfo_width(), canvas.winfo_height()) == (480, 300),
        "in_viewport": bool(viewports) and all(fits(canvas, view) for view in viewports),
        "in_root": fits(canvas, root),
        "same_root": canvas.winfo_toplevel() is root, "in_screen": in_screen,
    }


def _reveal_owned_canvas(root, page, canvas):
    """Reveal the real Teach canvas once, then let Tk process exposure events."""
    viewports, depth, owned = _owned_canvas_viewports(root, page, canvas)
    if owned:
        for viewport in viewports:
            root.update_idletasks()
            bounds = viewport.bbox("all")
            if bounds is None:
                continue
            width = max(1, bounds[2] - bounds[0])
            height = max(1, bounds[3] - bounds[1])
            left, top = viewport.winfo_rootx(), viewport.winfo_rooty()
            right = left + viewport.winfo_width()
            bottom = top + viewport.winfo_height()
            x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
            x_end, y_end = x + canvas.winfo_width(), y + canvas.winfo_height()
            dx = x - left if x < left else max(0, x_end - right)
            dy = y - top if y < top else max(0, y_end - bottom)
            if dx:
                viewport.xview_moveto(min(1.0, max(0.0, viewport.xview()[0] + dx / width)))
            if dy:
                viewport.yview_moveto(min(1.0, max(0.0, viewport.yview()[0] + dy / height)))
    root.update_idletasks()
    root.update()
    canvas.update_idletasks()
    return _canvas_evidence(root, canvas, viewports, depth, owned)


def _canvas_diagnostic(evidence, *, captured=False):
    fields = ("depth", "owned", "viewports", "mapped", "viewable", "viewport_viewable",
              "size", "in_viewport", "in_root", "in_screen", "same_root")
    counts = " ".join(f"{key}={int(evidence[key])}" for key in fields)
    print(f"LINUX_SHELL_CANVAS_DIAGNOSTIC {counts} captured={int(captured)}",
          file=sys.stderr)


def _require_opening_canvas_pixels(image, marker_bounds):
    """Check the actual idle scene using the same RGB markers as the app."""
    _require(image.mode == "RGB", "CANVAS", "OWNED_CANVAS_NOT_RGB")
    try:
        signal_box, paddle_box = marker_bounds(image)
    except ValueError:
        raise _CheckFailure("CANVAS", "OPENING_MARKERS_NOT_RECOGNIZED",
                            sys._getframe().f_lineno) from None
    for box, (expected_x, expected_y), code in (
        (signal_box, (80, 18), "OPENING_SIGNAL_POSITION_MISMATCH"),
        (paddle_box, (240, 273), "OPENING_PADDLE_POSITION_MISMATCH"),
    ):
        left, top, right, bottom = box  # The observer returns half-open bounds.
        _require(abs((left + right) / 2 - expected_x) <= 2
                 and abs((top + bottom) / 2 - expected_y) <= 2, "CANVAS", code)


def _buttons(root, label: str):
    return [
        widget for widget in _widgets(root)
        if widget.winfo_class() in {"TButton", "Button"}
        and str(widget.cget("text")) == label
    ]


# These are the exact page headings, which may differ from navigation labels.
PAGE_HEADINGS = {
    "Game Monitor": ("MONITOR", "Game Monitor"),
    "Teach": ("TEACH", "Teach · Signal Catch"),
    "Imitate": ("IMITATE", "Imitate · Signal Catch"),
    "AI assist": ("AI", "AI assist"),
    "Learning data": ("LEARNING", "Learning data"),
}


def _page_from_title(root, title: str):
    def unique_heading(page_label):
        code, heading = PAGE_HEADINGS[page_label]
        matches = [
            widget for widget in _widgets(root)
            if widget.winfo_class() == "TLabel"
            # OpenAI-Codex_SourceCode05: this page registers its existing heading.
            and str(widget.cget("style")) == "ContentHeading.Title.TLabel"
            and str(widget.cget("text")) == heading
        ]
        if len(matches) != 1:
            print(
                f"LINUX_SHELL_PAGE_TITLE_COUNT page={code} count={len(matches)}",
                file=sys.stderr,
            )
        _require(len(matches) == 1, "NAVIGATION", "PAGE_TITLE_NOT_UNIQUE")
        return matches[0]

    # Monitor is a direct page while Teach is inside a scroll viewport.
    # Their first shared ancestor is the shell's page host.
    def ancestors(widget):
        chain = []
        for _ in range(32):
            if widget is None:
                break
            chain.append(widget)
            if widget is root:
                break
            widget = widget.master
        return chain

    teach = unique_heading("Teach")
    monitor = unique_heading("Game Monitor")
    monitor_chain = ancestors(monitor)
    host = next((item for item in ancestors(teach)
                 if any(item is other for other in monitor_chain)), None)
    _require(host is not None and host is not root, "NAVIGATION", "PAGE_HOST_NOT_FOUND")
    heading = teach if title == "Teach" else monitor if title == "Game Monitor" else unique_heading(title)
    page = next((item for item in ancestors(heading) if item.master is host), None)
    _require(page is not None and page is not root
             and page.winfo_class() == "TFrame" and page.winfo_manager() == "grid",
             "NAVIGATION", "PAGE_FRAME_NOT_FOUND")
    return page


def _callback_value(root, expected: str) -> bool:
    for widget in _widgets(root):
        try:
            variable_name = widget.cget("textvariable")
            if variable_name and str(root.getvar(variable_name)) == expected:
                return True
        except (tk.TclError, TypeError, ValueError):
            continue
    return False


def _check_linux_update_choices(root, reveal):
    """Use the desktop's manual update entry without allowing a worker."""
    from shadowplayer_worker.app import desktop_shell, update_ui

    for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
        with patch("tkinter.messagebox.askyesno", return_value=False) as prompt, \
                patch.object(update_ui, "Thread", side_effect=AssertionError("Unexpected update worker")) as worker:
            dialog = desktop_shell.open_update_settings(root, platform=sys.platform, language=code)
            _require(dialog is not None, "UPDATE", "MANUAL_DIALOG_MISSING")
            try:
                root.update_idletasks()
                root.update()
                _require(not prompt.called and not worker.called,
                         "UPDATE", "MANUAL_CHECK_STARTED_WITHOUT_ACTION")
                radios = [item for item in _widgets(dialog) if item.winfo_class() == "TRadiobutton"]
                _require(tuple(str(item.cget("value")) for item in radios) == ("deb", "tar"),
                         "UPDATE", "LINUX_PACKAGE_CHOICES_MISMATCH")
                _require(tuple(str(item.cget("text")) for item in radios) == tuple(
                    update_ui.translate(key, code)
                    for key in ("Debian package (DEB)", "Linux archive (tar.gz)")
                ), "UPDATE", "LINUX_PACKAGE_LABELS_MISMATCH")
                variable = str(radios[0].cget("variable"))
                _require(str(dialog.getvar(variable)) == "deb", "UPDATE", "DEB_NOT_DEFAULT")
                reveal(dialog, radios[1])
                radios[1].invoke()
                _require(str(dialog.getvar(variable)) == "tar", "UPDATE", "TAR_NOT_SELECTED")
                checks = _buttons(dialog, update_ui.translate("Check selected package", code))
                _require(len(checks) == 1, "UPDATE", "PACKAGE_CHECK_BUTTON_NOT_UNIQUE")
                reveal(dialog, checks[0])
                checks[0].invoke()
                _require(prompt.call_count == 1 and prompt.call_args.kwargs.get("default") == "no"
                         and not worker.called, "UPDATE", "PACKAGE_CHECK_REFUSAL_FAILED")
                _require(dialog.winfo_exists() == 0, "UPDATE", "DECLINED_DIALOG_OPEN")
            finally:
                if dialog.winfo_exists():
                    dialog.destroy()


def _run_ui(source_root: Path, runner_temp: Path, sandbox_root: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_shell_common import (
        SELECTED_STYLE, ShellCheckFailure, check_ai_request_review, check_home_steps,
        check_shell_layout, check_update_refusal, declined_update_checks, displayed_text,
        check_located_action_review,
        check_search_area_picker,
        navigation as shell_navigation, open_navigation, reveal,
    )

    _install_private_environment(sandbox_root, runner_temp)
    sys.path.insert(0, str(source_root / "src" / "python"))
    from shadowplayer_worker.app import privacy_notice_ui, scope_preview
    from shadowplayer_worker.devices import input_devices, linux_windows, window_action_linux
    from shadowplayer_worker.practice import visual_play
    from shadowplayer_worker.privacy import privacy_notice
    from shadowplayer_worker.providers import ai_assist, ollama_local

    # OpenAI-Codex_SourceCode03: the synthetic review uses only the real preparer.
    review_client_type = ai_assist.MultimodalClient

    state = {
        "root": None,
        "ui_deadline": 0.0,
        "root_destroyed": False,
        "driver_started": False,
        "driver_finished": False,
        "failure": None,
        "callback_phase": _CallbackPhase.STARTUP,
        "page_trace": [],
        "api": None,
        "registration": [],
        "tk_registration": [],
        "canvas_callbacks": [],
        "allowed_canvas_xids": set(),
        "canvas_results": [],
        "window_list_requests": 0,
        "external_identify_attempts": 0,
        "forbidden_scope_reads": 0,
        "forbidden_action_attempts": 0,
        "device_session_constructions": 0,
        "device_operations": [],
        "notice_ui_calls": 0,
        "notice_paths": [],
        "notice_decisions": [],
        "preference_paths": [],
        "provider_attempts": 0,
    }

    class _InertInputDeviceSession:
        """In-memory keyboard-only state with every native device operation denied."""

        def __init__(self, *args, **kwargs) -> None:
            state["device_session_constructions"] += 1
            self.enabled_sources = frozenset((input_devices.SOURCE_KEYBOARD,))
            self.bindings = {
                source: input_devices.JoystickBinding(source)
                for source in input_devices.JOYSTICK_SOURCES
            }
            self.pointer_bridge = None
            self.active = False
            self.status = {}
            self.unavailable_sources = frozenset()
            self.last_control_sources = frozenset()
            self.last_control_values = ()
            self.last_pointer_conflict = False
            self.last_joystick_conflict = False
            self.last_control_value = None
            self.last_control_at = 0.0
            self.pointer_revision = 0

        @property
        def keyboard_enabled(self):
            return input_devices.SOURCE_KEYBOARD in self.enabled_sources

        @property
        def selected_sources_are_unavailable(self):
            return False

        @property
        def only_selected_joystick_sources_unavailable(self):
            return False

        def _deny(self, operation: str):
            state["device_operations"].append(operation)
            raise RuntimeError("Synthetic shell smoke denies all native input devices")

        def configure(self, *args, **kwargs):
            self._deny("configure")

        def poll(self, *args, **kwargs):
            self._deny("poll")

        def receive_pointer(self, *args, **kwargs):
            self._deny("receive_pointer")

        def record_shared_pointer(self, *args, **kwargs):
            self._deny("record_shared_pointer")

        def clear_pointer(self):
            return None

        def stop(self):
            self.active = False
            self.last_control_sources = frozenset()
            self.last_control_values = ()
            self.last_pointer_conflict = False
            self.last_joystick_conflict = False
            self.last_control_value = None
            self.unavailable_sources = frozenset()
            self.status = {}

        def __getattr__(self, name):
            self._deny(name)

    class _BlockedActionAdapter:
        def __init__(self, selected_window_api) -> None:
            self._selected_window_api = selected_window_api

        def _deny(self, *args, **kwargs):
            state["forbidden_action_attempts"] += 1
            return False

        _application_is_foreground = _deny
        _target_is_current = _deny
        _target_scope_is_uncovered = _deny
        _request_target_foreground = _deny
        _target_is_foreground = _deny
        _post_direction = _deny

    class _BlockedProviderTransport:
        def __init__(self, *args, **kwargs) -> None:
            state["provider_attempts"] += 1
            raise RuntimeError("Synthetic shell smoke denies provider transport")

    original_register = linux_windows.LinuxWindows.register_application_window
    original_tk_register = scope_preview._RegisteredTkModule.register_tk_window

    def observe_tk_register(adapter, window, expected_title):
        result = original_tk_register(adapter, window, expected_title)
        state["tk_registration"].append((result is True, adapter.last_registration_reason))
        return result

    original_capture = linux_windows.LinuxWindows.capture_canvas
    original_identify = linux_windows.LinuxWindows.identify

    def observe_register(api, window):
        xid = int(window.winfo_id())
        item = {
            "xid": xid,
            "title": str(window.title()),
            "class_name": str(window.winfo_class()),
            "mapped": window.winfo_ismapped() == 1,
            "viewable": window.winfo_viewable() == 1,
        }
        state["api"] = api
        state["root_xid"] = xid
        result = original_register(api, window)
        item["api_result"] = result is True
        try:
            client = api._get_client()
            current_ids = tuple(
                registered_xid
                for registered_xid in client._registered_application_windows
                if client._application_window_is_current(registered_xid) is True
            )
            item["native_pid"] = (
                client._window_pid(client._window(current_ids[0]))
                if len(current_ids) == 1 else None
            )
            item["native_current"] = len(current_ids) == 1
            item["registered"] = len(current_ids) == 1
            item["client_xid"] = current_ids[0] if len(current_ids) == 1 else None
        except Exception:
            item["client_xid"] = None
            item["native_pid"] = None
            item["native_current"] = False
            item["registered"] = False
        state["registration"].append(item)
        return result

    def observe_capture(api, xid, size):
        if xid not in state["allowed_canvas_xids"] or size != (480, 300):
            state["forbidden_scope_reads"] += 1
            return None
        image = original_capture(api, xid, size)
        state["canvas_results"].append(
            None if image is None else tuple(image.size),
        )
        return image

    def deny_targets(_api):
        state["window_list_requests"] += 1
        return ()

    def guard_identify(api, xid):
        if type(xid) is int and xid == state.get("root_xid"):
            return original_identify(api, xid)
        state["external_identify_attempts"] += 1
        return None

    def deny_scope_read(*args, **kwargs):
        state["forbidden_scope_reads"] += 1
        raise PermissionError("Synthetic shell smoke denies external display reads")

    def fake_notice_ui(*args, **kwargs):
        state["notice_ui_calls"] += 1
        return True, False

    def fake_notice_completion(path, accepted, remember):
        state["notice_decisions"].append((Path(path) if path is not None else None,
                                          accepted, remember))
        return None

    original_notice = privacy_notice_ui.run_startup_notice
    original_notice_is_current = privacy_notice.notice_is_current
    original_notice_path = privacy_notice.notice_acceptance_path
    original_preferences_path = scope_preview.app_preferences_path

    def observe_notice_path(*args, **kwargs):
        path = original_notice_path(*args, **kwargs)
        state["notice_paths"].append(Path(path) if path is not None else None)
        return path

    def observe_preferences_path(*args, **kwargs):
        path = original_preferences_path(*args, **kwargs)
        state["preference_paths"].append(Path(path) if path is not None else None)
        return path

    original_play_main = visual_play.main

    def observe_play_main(*args, **kwargs):
        state["canvas_callbacks"].append(
            (kwargs.get("embedded_mode"), kwargs.get("canvas_capture")),
        )
        return original_play_main(*args, **kwargs)

    def record_callback_exception(root, exc_type, _exc_value, tb) -> None:
        state["failure"] = _CallbackFailure(exc_type, tb, state["callback_phase"])
        owner = state["root"] if state["root"] is not None else root
        try:
            owner.after_idle(owner.destroy)
        except tk.TclError:
            pass

    def selected_pages(navigation):
        return tuple(
            label for label, button in navigation.items()
            if str(button.cget("style")) == SELECTED_STYLE
        )

    def drive(root) -> None:
        state["driver_started"] = True
        state["root"] = root

        def destroy_after_failure() -> None:
            try:
                root.after_idle(root.destroy)
            except tk.TclError:
                pass

        try:
            root.update_idletasks()
            _require(root.winfo_exists() == 1, "STARTUP", "ROOT_NOT_CREATED")
            _require(root.winfo_ismapped() == 1 and root.winfo_viewable() == 1,
                     "STARTUP", "MAIN_WINDOW_NOT_VISIBLE")
            _require(root.title() == "ShadowPlayer", "STARTUP", "MAIN_WINDOW_TITLE_MISMATCH")
            _require(tuple(scope_preview.APP_PAGE_LABELS.values()) == EXPECTED_PAGE_LABELS,
                     "NAVIGATION", "PAGE_LABEL_SET_CHANGED")
            attempts = state["tk_registration"]
            if len(attempts) != 1 or len(state["registration"]) != 1:
                print(
                    f"LINUX_SHELL_REGISTRATION_COUNTS tk={len(attempts)} native={len(state['registration'])}",
                    file=sys.stderr,
                )
            _require(len(attempts) == 1, "X11",
                     "TK_REGISTRATION_MISSING" if not attempts else "TK_REGISTRATION_MULTIPLE")
            reason_codes = {
                "invalid_title": "TK_INVALID_TITLE",
                "title_mismatch": "TK_TITLE_MISMATCH",
                "tk_class_mismatch": "TK_CLASS_MISMATCH",
                "map_timeout": "TK_MAP_TIMEOUT",
                "native_rejected": "NATIVE_REGISTRATION_REJECTED",
                "registration_error": "TK_REGISTRATION_ERROR",
            }
            _require(attempts[0][0] is True and attempts[0][1] == "registered",
                     "X11", reason_codes.get(attempts[0][1], "TK_REGISTRATION_UNEXPECTED"))
            _require(len(state["registration"]) == 1, "X11",
                     "WINDOW_REGISTRATION_MISSING" if not state["registration"]
                     else "WINDOW_REGISTRATION_MULTIPLE")
            registration = state["registration"][0]
            _require(
                registration["title"] == "ShadowPlayer"
                and registration["class_name"] == "Shadowplayer"
                and registration["mapped"] is True
                and registration["viewable"] is True
                and registration["api_result"] is True
                and registration["native_pid"] == os.getpid()
                and registration["native_current"] is True
                and registration["registered"] is True,
                "X11", "NATIVE_WINDOW_REGISTRATION_FAILED",
            )

            state["callback_phase"] = _CallbackPhase.HOME
            navigation = shell_navigation(root, EXPECTED_PAGE_LABELS)
            _require(selected_pages(navigation) == ("Home",),
                     "NAVIGATION", "HOME_NOT_SELECTED")
            state["page_trace"].append("Home")
            state["callback_phase"] = _CallbackPhase.HOME_STEPS
            check_home_steps(root, EXPECTED_PAGE_LABELS)
            state["callback_phase"] = _CallbackPhase.SETTINGS_LAYOUT
            _check_openbox_shell_frame(root, state["api"], registration["xid"], registration["client_xid"])
            check_shell_layout(root, EXPECTED_PAGE_LABELS, "Settings")
            _check_openbox_shell_frame(
                root, state["api"], registration["xid"], registration["client_xid"], check_close_protocol=True,
            )
            state["callback_phase"] = _CallbackPhase.UPDATE_REFUSAL
            check_update_refusal(root)
            state["callback_phase"] = _CallbackPhase.UPDATE_CHOICES
            _check_linux_update_choices(root, reveal)

            page_phases = {
                "Game Monitor": _CallbackPhase.MONITOR,
                "Teach": _CallbackPhase.TEACH,
                "Imitate": _CallbackPhase.IMITATE,
                "AI assist": _CallbackPhase.AI_ASSIST,
                "Learning data": _CallbackPhase.LEARNING_DATA,
            }
            for label in EXPECTED_PAGE_LABELS[1:]:
                state["callback_phase"] = page_phases[label]
                open_navigation(root, navigation[label])
                reveal(root, navigation[label])
                navigation[label].invoke()
                root.update_idletasks()
                root.update()
                _require(state["failure"] is None, "NAVIGATION", "CALLBACK_REPORTED_ERROR")
                _require(selected_pages(navigation) == (label,),
                         "NAVIGATION", "PAGE_SELECTION_MISMATCH")
                state["page_trace"].append(label)

                if label == "Game Monitor":
                    monitor_page = _page_from_title(root, "Game Monitor")
                    allow_matches = _buttons(monitor_page, "Allow selected window")
                    _require(len(allow_matches) == 1, "MONITOR", "ALLOW_BUTTON_NOT_UNIQUE")
                    _require(str(allow_matches[0].cget("state")) == "disabled",
                             "MONITOR", "ALLOW_ENABLED_WITHOUT_SELECTED_WINDOW")
                    _require(state["window_list_requests"] >= 1,
                             "ISOLATION", "EMPTY_WINDOW_LIST_NOT_GUARDED")
                    # OpenAI-Codex_SourceCode05
                    def check_picker_callbacks():
                        _require(state["failure"] is None, "MONITOR", "SEARCH_PICKER_CALLBACK")

                    try:
                        check_search_area_picker(root, check_budget=check_picker_callbacks)
                    except ShellCheckFailure as error:
                        raise _CheckFailure(
                            error.stage, error.code, _last_traceback_line(error.__traceback__),
                        ) from None

                    def check_review_callbacks():
                        _require(state["failure"] is None, "MONITOR", "LOCATED_HOST_CALLBACK")
                        _require(selected_pages(navigation) == ("Game Monitor",), "MONITOR", "LOCATED_HOST_PAGE")

                    def review_remaining_ms():
                        wall_remaining, _interval = signal.getitimer(signal.ITIMER_REAL)
                        ui_remaining = state["ui_deadline"] - monotonic()
                        return int(1000 * min(wall_remaining, ui_remaining))

                    from verify_retained_signal import check_retained_signal

                    try:
                        check_retained_signal(
                            root, linux_windows.LinuxWindows, check_budget=check_review_callbacks,
                        )
                    except ShellCheckFailure as error:
                        raise _CheckFailure(
                            error.stage, error.code, _last_traceback_line(error.__traceback__),
                        ) from None
                    state["retained_signal_checked"] = True

                    check_located_action_review(
                        root, check_budget=check_review_callbacks,
                        remaining_ms=review_remaining_ms, require=_require,
                    )

                if label == "Imitate":
                    imitate_page = _page_from_title(root, "Imitate")
                    start_matches = _buttons(imitate_page, "Start Imitate")
                    _require(len(start_matches) == 1, "IMITATE", "START_BUTTON_NOT_UNIQUE")
                    _require(str(start_matches[0].cget("state")) == "disabled",
                             "IMITATE", "IMITATE_ENABLED_WITHOUT_READY_POLICY")

                if label == "AI assist":
                    ai_page = _page_from_title(root, "AI assist")
                    for action_label in UNAUTHORIZED_AI_ACTIONS:
                        action_matches = _buttons(ai_page, action_label)
                        _require(len(action_matches) == 1,
                                 "AI_SCOPE", "UNAUTHORIZED_ACTION_NOT_UNIQUE")
                        _require(str(action_matches[0].cget("state")) == "disabled",
                                 "AI_SCOPE", "UNAUTHORIZED_ACTION_ENABLED")
                    _require(_callback_value(
                        ai_page,
                        "No selected scope. Return to Game Monitor and explicitly allow one window or choose one display region.",
                    ),
                        "AI_SCOPE", "NO_SCOPE_STATE_NOT_VISIBLE",
                    )
                    state["callback_phase"] = _CallbackPhase.AI_REQUEST_REVIEW
                    try:
                        check_ai_request_review(root, review_client_type)
                    except ShellCheckFailure as error:
                        raise _CheckFailure(
                            error.stage, error.code, _last_traceback_line(error.__traceback__),
                        ) from None

                if label == "Teach":
                    teach_page = _page_from_title(root, "Teach")
                    teach_canvases = [
                        widget for widget in _widgets(teach_page)
                        if widget.winfo_class() == "Canvas"
                        and widget.winfo_pixels(str(widget.cget("width"))) == 480
                        and widget.winfo_pixels(str(widget.cget("height"))) == 300
                        and widget.winfo_toplevel() is root
                    ]
                    _require(len(teach_canvases) == 1,
                             "CANVAS", "OWNED_TEACH_CANVAS_NOT_UNIQUE")
                    callbacks = [
                        callback for mode, callback in state["canvas_callbacks"]
                        if mode == "Teach"
                    ]
                    _require(len(callbacks) == 1 and callable(callbacks[0]),
                             "CANVAS", "TEACH_CAPTURE_CALLBACK_MISSING")
                    callback = callbacks[0]
                    _require(
                        getattr(callback, "__self__", None) is state["api"]
                        and getattr(callback, "__func__", None) is observe_capture,
                        "CANVAS", "TEACH_CAPTURE_CALLBACK_NOT_LINUX_API",
                    )
                    canvas = teach_canvases[0]
                    evidence = _reveal_owned_canvas(root, teach_page, canvas)
                    visible = all(evidence[key] for key in (
                        "owned", "viewports", "mapped", "viewable", "viewport_viewable",
                        "size", "in_viewport", "in_root", "in_screen", "same_root",
                    ))
                    if not visible:
                        _canvas_diagnostic(evidence)
                    _require(visible, "CANVAS", "OWNED_TEACH_CANVAS_NOT_VISIBLE")
                    canvas_xid = int(canvas.winfo_id())
                    _require(canvas_xid > 0, "CANVAS", "OWNED_CANVAS_XID_INVALID")
                    state["allowed_canvas_xids"].add(canvas_xid)
                    try:
                        image = callback(canvas_xid, (480, 300))
                    except Exception:
                        _canvas_diagnostic(evidence)
                        raise _CheckFailure("CANVAS", "OWNED_CANVAS_CAPTURE_EXCEPTION",
                                            sys._getframe().f_lineno) from None
                    try:
                        valid_image = image is not None and image.size == (480, 300)
                        if not valid_image:
                            _canvas_diagnostic(evidence, captured=image is not None)
                        _require(valid_image, "CANVAS", "OWNED_CANVAS_CAPTURE_FAILED")
                        _require_opening_canvas_pixels(image, visual_play.marker_bounds)
                    finally:
                        if image is not None:
                            image.close()
                    _require(state["canvas_results"] == [(480, 300)],
                             "CANVAS", "CANVAS_CAPTURE_RESULT_MISMATCH")

                if label == "Learning data":
                    learning_page = _page_from_title(root, "Learning data")
                    expected_tabs = ("Learning data workspace", "Visual teaching projects")
                    notebooks = [
                        widget for widget in _widgets(learning_page)
                        if widget.winfo_class() == "TNotebook"
                        and tuple(str(widget.tab(index, "text"))
                                  for index in range(widget.index("end"))) == expected_tabs
                    ]
                    _require(len(notebooks) == 1,
                             "LEARNING_DATA", "WORKSPACE_NOTEBOOK_NOT_UNIQUE")
                    notebook = notebooks[0]
                    tab_labels = tuple(
                        str(notebook.tab(index, "text"))
                        for index in range(notebook.index("end"))
                    )
                    _require(tab_labels == (
                        "Learning data workspace", "Visual teaching projects",
                    ), "LEARNING_DATA", "WORKSPACE_TABS_MISMATCH")
                    notebook.select(1)
                    root.update_idletasks()
                    _require(str(notebook.tab(notebook.select(), "text"))
                             == "Visual teaching projects",
                             "LEARNING_DATA", "VISUAL_PROJECT_TAB_NOT_SELECTED")
                    visual_tab = notebook.nametowidget(notebook.select())
                    _require(visual_tab.master is notebook,
                             "LEARNING_DATA", "VISUAL_PROJECT_TAB_NOT_OWNED")
                    create_matches = _buttons(visual_tab, "New region project")
                    _require(len(create_matches) == 1,
                             "LEARNING_DATA", "NEW_PROJECT_BUTTON_NOT_UNIQUE")
                    _require(str(create_matches[0].cget("state")) == "normal",
                             "LEARNING_DATA", "NEW_PROJECT_BUTTON_NOT_ENABLED")
                    reveal(root, create_matches[0])
                    create_matches[0].invoke()
                    root.update_idletasks()
                    combo_matches = [
                        widget for widget in _widgets(visual_tab)
                        if widget.winfo_class() == "TCombobox"
                    ]
                    _require(len(combo_matches) == 1,
                             "LEARNING_DATA", "PROJECT_SELECTOR_NOT_UNIQUE")
                    project_names = tuple(root.tk.splitlist(combo_matches[0].cget("values")))
                    _require(project_names == ("Visual project 1", "Visual project 2")
                             and combo_matches[0].get() == "Visual project 2",
                             "LEARNING_DATA", "IN_MEMORY_PROJECT_FLOW_FAILED")
                    _require(_callback_value(
                        learning_page,
                        "New in-memory visual project created. No view, input, or teaching permission was restored.",
                    ), "LEARNING_DATA", "IN_MEMORY_PROJECT_STATUS_MISSING")

            state["callback_phase"] = _CallbackPhase.HOME_RETURN
            open_navigation(root, navigation["Home"])
            reveal(root, navigation["Home"])
            navigation["Home"].invoke()
            root.update_idletasks()
            _require(state["failure"] is None, "NAVIGATION", "RETURN_CALLBACK_ERROR")
            _require(selected_pages(navigation) == ("Home",),
                     "NAVIGATION", "HOME_RETURN_FAILED")
            state["page_trace"].append("Home")
            _require(tuple(state["page_trace"]) == EXPECTED_PAGE_LABELS + ("Home",),
                     "NAVIGATION", "PAGE_SEQUENCE_INCOMPLETE")

            _require(len(state["canvas_callbacks"]) == 2
                     and {mode for mode, _callback in state["canvas_callbacks"]}
                     == {"Teach", "Imitation"},
                     "CANVAS", "EMBEDDED_CAPTURE_BINDINGS_INCOMPLETE")
            for _mode, callback in state["canvas_callbacks"]:
                _require(
                    getattr(callback, "__self__", None) is state["api"]
                    and getattr(callback, "__func__", None) is observe_capture,
                    "CANVAS", "EMBEDDED_CAPTURE_CALLBACK_NOT_LINUX_API",
                )
            _require(state.get("retained_signal_checked") is True,
                     "MONITOR", "RETAINED_NOT_CHECKED")
            _require(state["external_identify_attempts"] == 0,
                     "ISOLATION", "EXTERNAL_WINDOW_IDENTITY_READ_ATTEMPTED")
            _require(state["forbidden_scope_reads"] == 0,
                     "ISOLATION", "UNAUTHORIZED_SCOPE_READ_ATTEMPTED")
            _require(state["forbidden_action_attempts"] == 0,
                     "ISOLATION", "WINDOW_ACTION_ATTEMPTED")
            _require(state["device_operations"] == [],
                     "ISOLATION", "NATIVE_INPUT_DEVICE_OPERATION_ATTEMPTED")
            _require(state["provider_attempts"] == 0,
                     "ISOLATION", "AI_PROVIDER_TRANSPORT_ATTEMPTED")
            _require(state["notice_ui_calls"] == 1
                     and len(state["notice_decisions"]) == 1,
                     "NOTICE", "SIMULATED_NOTICE_DECISION_MISSING")
            notice_path, accepted, remember = state["notice_decisions"][0]
            _require(accepted is True and remember is False,
                     "NOTICE", "NOTICE_SIMULATION_SCOPE_MISMATCH")
            _require(notice_path is not None and not notice_path.exists(),
                     "NOTICE", "SIMULATED_DECISION_WAS_PERSISTED")
            _require(state["notice_paths"] == [notice_path],
                     "NOTICE", "NOTICE_PATH_MISMATCH")
            _require(state["preference_paths"] and all(
                path is not None and path.resolve().is_relative_to(sandbox_root)
                for path in state["preference_paths"]
            ), "ISOLATION", "PREFERENCE_PATH_ESCAPED_SANDBOX")

            state["callback_phase"] = _CallbackPhase.SHUTDOWN
            close_command = root.protocol("WM_DELETE_WINDOW")
            _require(type(close_command) is str and bool(close_command),
                     "SHUTDOWN", "CLOSE_PROTOCOL_MISSING")
            root.tk.call(close_command)
            _require(state["root_destroyed"] is True,
                     "SHUTDOWN", "CONTROLLED_CLOSE_FAILED")
            state["driver_finished"] = True
        except _CheckFailure as error:
            if state["failure"] is None:
                state["failure"] = error
            destroy_after_failure()
        except Exception as error:
            if state["failure"] is None:
                state["failure"] = _DriverFailure(error, state["callback_phase"])
            destroy_after_failure()

    def timeout(root) -> None:
        if state["driver_finished"]:
            return
        if state["failure"] is None:
            state["failure"] = _CheckFailure(
                "MAINLOOP", "UI_TIMEOUT", sys._getframe().f_lineno,
            )
        try:
            root.after_idle(root.destroy)
        except tk.TclError:
            pass

    def controlled_mainloop(root, n=0):
        state["root"] = root
        root.bind(
            "<Destroy>",
            lambda event: state.__setitem__("root_destroyed", True)
            if event.widget is root else None,
            add="+",
        )
        root.after(0, lambda: drive(root))
        state["ui_deadline"] = monotonic() + UI_TIMEOUT_MS / 1000
        root.after(UI_TIMEOUT_MS, lambda: timeout(root))
        return original_mainloop(root, n)

    def check_relative_xdg_notice() -> None:
        """Drive the real notice with local storage unavailable and cancel startup."""
        import webbrowser

        from shadowplayer_worker.app import desktop_shell, display_language
        from shadowplayer_worker.privacy import linux_storage

        stage = "NOTICE_XDG"
        relative_config = "relative/shadowplayer"
        windows = []
        destroyed = []
        callback_failures = []
        original_tk_init = tk.Tk.__init__
        backend_type = linux_windows.LinuxWindows
        backend = backend_type()

        def init_notice_root(window, *args, **kwargs):
            _require(not windows, stage, "APP_CREATED_ROOT_AFTER_CANCEL")
            original_tk_init(window, *args, **kwargs)
            windows.append(window)
            window.bind("<Destroy>", lambda event: destroyed.append(window)
                        if event.widget is window else None, add="+")

        # Match the Windows verifier's ordered visible labels without using the app's translator.
        language_choices = (
            ("en-GB", "English (UK)"),
            ("en-US", "English (US)"),
            ("zh-HK", "繁體中文（香港）"),
            ("zh-TW", "繁體中文（台灣）"),
            ("zh-CN", "简体中文"),
        )
        english = (
            "Display language",
            "Storage is unavailable. Your choice and display language apply only to this session.",
            "Remember this decision on this device",
            "I have read and agree to the linked terms and privacy notice",
            "Terms of use", "Privacy", "Continue", "Cancel",
        )
        expected_controls = {
            "en-GB": english,
            "en-US": english,
            "zh-HK": (
                "顯示語言", "儲存功能無法使用。你的選擇和顯示語言只適用於本次工作階段。",
                "在此裝置記住此決定", "我已閱讀並同意連結中的條款及私隱告知",
                "使用條款", "私隱", "繼續", "取消",
            ),
            "zh-TW": (
                "顯示語言", "儲存功能無法使用。你的選擇和顯示語言只適用於本次工作階段。",
                "在此裝置記住此決定", "我已閱讀並同意連結中的條款及隱私告知",
                "使用條款", "隱私", "繼續", "取消",
            ),
            "zh-CN": (
                "显示语言", "存储功能无法使用。你的选择和显示语言仅适用于本次会话。",
                "在此设备记住此决定", "我已阅读并同意链接中的条款和隐私告知",
                "使用条款", "隐私", "继续", "取消",
            ),
        }

        def check_notice_controls(window, language_code):
            (language_label, disclosure, remember_label, consent_label,
             terms_label, privacy_label, continue_label, cancel_label) = expected_controls[language_code]
            separator = " " if language_code.startswith("en-") else ""

            def find_control(widget_class, label, failure):
                matches = [
                    widget for widget in _widgets(window)
                    if widget.winfo_class() == widget_class
                    and separator.join(displayed_text(widget).split()) == label
                ]
                _require(len(matches) == 1, stage, failure)
                reveal(window, matches[0])
                _require(matches[0].winfo_viewable() == 1, stage, failure)
                return matches[0]

            find_control("TLabel", language_label, "DISPLAY_LANGUAGE_LABEL_MISSING")
            find_control("TLabel", disclosure, "STORAGE_DISCLOSURE_MISSING")
            terms = find_control("TButton", terms_label, "TERMS_LINK_NOT_VISIBLE")
            privacy = find_control("TButton", privacy_label, "PRIVACY_LINK_NOT_VISIBLE")
            _require(terms is not privacy and terms.instate(("!disabled",))
                     and privacy.instate(("!disabled",)), stage, "LEGAL_LINKS_NOT_SEPARATE")
            remember = find_control("TCheckbutton", remember_label, "REMEMBER_NOT_VISIBLE")
            consent = find_control("TCheckbutton", consent_label, "SESSION_CONSENT_NOT_VISIBLE")
            proceed = find_control("TButton", continue_label, "CONTINUE_NOT_VISIBLE")
            cancel = find_control("TButton", cancel_label, "CANCEL_NOT_VISIBLE")
            _require(remember.instate(("disabled", "!selected")), stage, "REMEMBER_NOT_DISABLED")
            _require(consent.instate(("!disabled", "!selected")), stage, "SESSION_CONSENT_NOT_AVAILABLE")
            variables = tuple(str(control.cget("variable")) for control in (consent, remember))
            _require(all(variables) and len(set(variables)) == 2
                     and not any(window.tk.getboolean(window.getvar(name)) for name in variables),
                     stage, "CONSENT_AND_STORAGE_NOT_SEPARATE")
            _require(proceed.instate(("disabled",)), stage, "CONTINUE_WITHOUT_CONSENT")
            _require(cancel.instate(("!disabled",)), stage, "CANCEL_NOT_AVAILABLE")
            return cancel

        def drive_notice(window, _depth=0):
            # Replace only the loop driver. Use the actual Tk widgets and product callbacks.
            window.update()
            _require(os.environ.get("XDG_CONFIG_HOME") == relative_config, stage, "XDG_INPUT_CHANGED")
            _require(window.winfo_viewable() == 1, stage, "NOTICE_NOT_VISIBLE")
            combos = [
                widget for widget in _widgets(window)
                if widget.winfo_class() == "TCombobox"
                and widget.winfo_name() == "display_language"
            ]
            _require(len(combos) == 1, stage, "LANGUAGE_CHOICE_NOT_UNIQUE")
            combo = combos[0]
            _require(display_language.current() == "en-US", stage, "INITIAL_LANGUAGE_CHANGED")
            check_notice_controls(window, "en-US")
            expected_names = tuple(name for _, name in language_choices)
            _require(tuple(combo.tk.splitlist(combo.cget("values"))) == expected_names,
                     stage, "NOTICE_LANGUAGE_LABELS_ORDER")
            _require(combo.instate(("readonly", "!disabled")), stage, "NOTICE_LANGUAGE_NOT_AVAILABLE")

            def select_language(code, name):
                reveal(window, combo)
                combo.current(expected_names.index(name))
                combo.event_generate("<<ComboboxSelected>>")
                window.update_idletasks()
                _require(not callback_failures, stage, "NOTICE_LANGUAGE_CALLBACK_FAILED")
                _require(display_language.current() == code and combo.get() == name,
                         stage, "LANGUAGE_NOT_APPLIED")
                return check_notice_controls(window, code)

            for code, name in language_choices:
                select_language(code, name)
            select_language("zh-HK", "繁體中文（香港）").invoke()

        def report_notice_exception(_window, _exc_type, _exc_value, trace):
            callback_failures.append(_last_traceback_line(trace))

        def check_notice_state(path):
            _require(path is None, stage, "NOTICE_FELL_BACK_TO_STORAGE")
            return original_notice_is_current(path)

        forbidden = (
            (linux_storage, "require_local_path"),
            (privacy_notice, "notice_acceptance_path"),
            (privacy_notice, "complete_notice_decision"),
            (scope_preview, "app_preferences_path"),
            (scope_preview, "load_saved_display_language"),
            (scope_preview, "save_app_preferences"),
            (desktop_shell, "load_update_permission"),
            (desktop_shell, "start_update_check"),
            (webbrowser, "open"),
        )
        try:
            with ExitStack() as stack:
                stack.enter_context(patch.dict(os.environ, {"XDG_CONFIG_HOME": relative_config}))
                stack.enter_context(patch.multiple(
                    display_language,
                    _CURRENT_LANGUAGE=display_language.current(),
                    _SELECTION_SERIAL=display_language.selection_serial(),
                ))
                stack.enter_context(patch.object(linux_windows, "LinuxWindows", return_value=backend))
                # Keep the ordinary native registration checks and isolate their observer state.
                stack.enter_context(patch.object(backend_type, "register_application_window", original_register))
                stack.enter_context(patch.object(
                    scope_preview._RegisteredTkModule, "register_tk_window", original_tk_register,
                ))
                stack.enter_context(patch.object(tk.Tk, "__init__", init_notice_root))
                stack.enter_context(patch.object(tk.Tk, "mainloop", drive_notice))
                stack.enter_context(patch.object(tk.Tk, "report_callback_exception", report_notice_exception))
                notice = stack.enter_context(patch.object(
                    privacy_notice_ui, "run_startup_notice", wraps=original_notice,
                ))
                stack.enter_context(patch.object(
                    privacy_notice, "notice_is_current", side_effect=check_notice_state,
                ))
                blocked = [
                    stack.enter_context(patch.object(module, name, side_effect=_CheckFailure(
                        stage, "UNEXPECTED_STORAGE_OR_UPDATE_CALL", sys._getframe().f_lineno,
                    )))
                    for module, name in forbidden
                ]
                try:
                    result = scope_preview.main([])
                except (OSError, ValueError) as error:
                    raise _CheckFailure(stage, "NOTICE_STARTUP_EXCEPTION",
                                        _last_traceback_line(error.__traceback__)) from None
                _require(not any(operation.called for operation in blocked),
                         stage, "STORAGE_OR_UPDATE_CALL_WAS_CAUGHT")
                _require(not callback_failures, stage, "NOTICE_CALLBACK_FAILED")
                _require(type(result) is int and result == 0, stage, "CANCEL_DID_NOT_STOP_STARTUP")
                _require(notice.call_count == 1 and len(windows) == 1 and destroyed == windows,
                         stage, "CANCEL_DID_NOT_DESTROY_NOTICE")
                _require(notice.call_args.kwargs.get("storage_available") is False,
                         stage, "NOTICE_NOT_TOLD_STORAGE_IS_UNAVAILABLE")
        finally:
            try:
                for window in windows:
                    if window not in destroyed:
                        window.destroy()
            finally:
                backend.close()

    original_mainloop = tk.Tk.mainloop
    patchers = (
        patch.object(input_devices, "InputDeviceSession", _InertInputDeviceSession),
        patch.object(window_action_linux, "LinuxWindowActionAdapter", _BlockedActionAdapter),
        patch.object(ai_assist, "MultimodalClient", _BlockedProviderTransport),
        patch.object(ollama_local, "OllamaLocalClient", _BlockedProviderTransport),
        patch.object(privacy_notice, "notice_is_current", return_value=False),
        patch.object(privacy_notice, "notice_acceptance_path", side_effect=observe_notice_path),
        patch.object(privacy_notice, "complete_notice_decision", side_effect=fake_notice_completion),
        patch.object(privacy_notice_ui, "run_startup_notice", side_effect=fake_notice_ui),
        patch.object(scope_preview, "app_preferences_path", side_effect=observe_preferences_path),
        patch.object(scope_preview._RegisteredTkModule, "register_tk_window", observe_tk_register),
        patch.object(linux_windows.LinuxWindows, "register_application_window", observe_register),
        patch.object(linux_windows.LinuxWindows, "capture_canvas", observe_capture),
        patch.object(linux_windows.LinuxWindows, "targets", deny_targets),
        patch.object(linux_windows.LinuxWindows, "identify", guard_identify),
        patch.object(linux_windows.LinuxWindows, "capture_region", deny_scope_read),
        patch.object(linux_windows.LinuxWindows, "render", deny_scope_read),
        patch.object(linux_windows.LinuxWindows, "scope_uncovered", deny_scope_read),
        patch.object(linux_windows.LinuxWindows, "request_foreground", deny_scope_read),
        patch.object(linux_windows.LinuxWindows, "send_direction_event", deny_scope_read),
        patch.object(visual_play, "main", observe_play_main),
        patch.object(tk.Tk, "report_callback_exception", record_callback_exception),
        patch.object(tk.Tk, "mainloop", controlled_mainloop),
    )

    old_alarm_handler = signal.getsignal(signal.SIGALRM)

    def wall_timeout(_signum, _frame):
        raise _WallTimeout()

    try:
        with ExitStack() as stack:
            stack.enter_context(declined_update_checks())
            for patcher in patchers:
                stack.enter_context(patcher)
            signal.signal(signal.SIGALRM, wall_timeout)
            signal.setitimer(signal.ITIMER_REAL, WALL_TIMEOUT_SECONDS)
            try:
                state["callback_phase"] = _CallbackPhase.NOTICE_XDG
                check_relative_xdg_notice()
                state["callback_phase"] = _CallbackPhase.STARTUP
                result = scope_preview.main([])
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, old_alarm_handler)
        _require(result is None, "STARTUP", "APP_RETURNED_EARLY")
    except _WallTimeout:
        raise
    except _CheckFailure:
        raise
    except SystemExit as error:
        raise _CheckFailure("STARTUP", "APP_EXITED_BEFORE_SMOKE",
                            _last_traceback_line(error.__traceback__)) from None
    except Exception as error:
        raise _CheckFailure("STARTUP", "APP_STARTUP_EXCEPTION",
                            _last_traceback_line(error.__traceback__)) from None
    finally:
        if state["api"] is not None:
            try:
                state["api"].close()
            except Exception:
                pass

    if state["failure"] is not None:
        raise state["failure"]
    _require(state["driver_started"] is True, "STARTUP", "UI_DRIVER_NOT_RUN")
    _require(state["driver_finished"] is True, "SHUTDOWN", "UI_DRIVER_DID_NOT_FINISH")


def main() -> int:
    try:
        source_root, runner_temp = _validate_host()
        _verify_openbox(os.environ["DISPLAY"])
        with tempfile.TemporaryDirectory(
            prefix="shadowplayer-linux-shell-", dir=str(runner_temp),
        ) as temporary_directory:
            sandbox_root = Path(temporary_directory).resolve(strict=True)
            _require(sandbox_root.parent == runner_temp,
                     "ISOLATION", "SANDBOX_OUTSIDE_RUNNER_TEMP")
            _run_ui(source_root, runner_temp, sandbox_root)
    except _WallTimeout:
        print("LINUX_SHELL_UI_FAILED stage=WALL code=WALL_TIMEOUT", file=sys.stderr)
        return 1
    except _CheckFailure as error:
        failure_context = ""
        if isinstance(error, _CallbackFailure):
            failure_context = (
                f" module={error.module} exception_kind={error.exception_kind} phase={error.phase}"
            )
        elif isinstance(error, _DriverFailure):
            failure_context = error.diagnostic_fields()
        print(
            f"LINUX_SHELL_UI_FAILED stage={error.stage} code={error.code} line={error.line}"
            f"{failure_context}",
            file=sys.stderr,
        )
        return 1
    except Exception as error:
        line = _last_traceback_line(error.__traceback__)
        print(f"LINUX_SHELL_UI_FAILED stage=HARNESS code=UNEXPECTED_EXCEPTION line={line}",
              file=sys.stderr)
        return 1

    print("RETAINED_SIGNAL_UI_OK synthetic=1")
    print(
        "LINUX_SHELL_UI_OK simulated_notice=1 window_registration=1 owned_canvas=1 "
        "pages=6 learning_route=1 external_window_reads=0 input_actions=0",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# Signature: OpenAI-Codex_linux_launch_qa

# Signature: OpenAI-Codex_SourceCode05
