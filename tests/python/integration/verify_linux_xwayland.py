"""Exercise the desktop shell on the dedicated hosted Sway XWayland display.

The workflow owns the compositor and the temporary profile. This probe uses
only its own Tk window and sends no native input. OpenAI-Codex_SourceCode04
"""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import FrameType, ModuleType, TracebackType


_OUTPUT = "HEADLESS-1"
# Tk title-cases the app name before publishing WM_CLASS. Use that exact class.
_WINDOW_CLASS = "Shadowplayerhostedxwayland"
_MODE = (1920, 1080)
_CASES = (("1.25", 1.25, (1536, 864)), ("1.5", 1.5, (1280, 720)))
_WORKSPACE = Path(__file__).resolve().parents[3]
_SWAYMSG = "/usr/bin/swaymsg"
_IPC_LIMIT = 256 * 1024
_IPC_TIMEOUT = 3
_WAIT_SECONDS = 5
_TOTAL_SECONDS = 55
_PAGE_IDS = ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")


class _Failure(Exception):
    pass


class _TkPhase(Enum):
    INIT = "INIT"
    MAP = "MAP"
    RAISE = "RAISE"
    NAV = "NAV"
    TAB = "TAB"
    SETTINGS = "SETTINGS"
    VERIFY = "VERIFY"
    CLOSE = "CLOSE"


# OpenAI-Codex_SourceCode04: hold only the first fixed diagnostic, never its traceback.
class _TkCallbackErrors:
    def __init__(self):
        self.phase = _TkPhase.INIT
        self._code = None
        self._exiting = False

    def _phase_name(self):
        return self.phase.value if isinstance(self.phase, _TkPhase) else "INIT"

    def record(self, _kind, error, trace):
        if self._code is None:
            module, line = _tk_callback_origin(trace)
            self._code = f"TKCB_{self._phase_name()}_{module}_{_unexpected_probe_category(error)}_L{line}"

    def stop(self, signum, frame):
        """Exit the disposable probe before a Tk callback can swallow the deadline."""
        if self._exiting:
            return
        self._exiting = True
        code = self._code
        if code is None:
            if signum == signal.SIGALRM:
                if isinstance(frame, FrameType):
                    module, line = _known_frame_origin(_interrupted_frames(frame))
                    code = f"PROBE_TIMEOUT_{self._phase_name()}_{module}_L{line}"
                else:
                    code = "PROBE_TIMEOUT"
            else:
                code = "PROBE_CANCELLED"
        try:
            os.write(2, f"LINUX_XWAYLAND_UI_FAILED code={code}\n".encode("ascii"))
        finally:
            os._exit(1)

    def check(self):
        if self._code is not None:
            raise _Failure(self._code)


def _require(condition, code):
    if not condition:
        raise _Failure(code)


def _absolute_directory(value, code):
    path = Path(value)
    try:
        _require(path.is_absolute() and path.resolve(strict=True) == path
                 and stat.S_ISDIR(path.lstat().st_mode), code)
    except (OSError, RuntimeError, ValueError):
        raise _Failure(code) from None
    return path


def _owned_socket(path, code):
    try:
        info = path.lstat()
    except OSError:
        raise _Failure(code) from None
    _require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid(), code)


def _check_host():
    env = os.environ
    expected = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Linux",
    }
    _require(sys.platform == "linux" and sys.implementation.name == "cpython"
             and sys.version_info[:3] == (3, 14, 11) and sys.flags.dont_write_bytecode
             and os.uname().machine == "x86_64"
             and all(env.get(key) == value for key, value in expected.items()), "HOST_IDENTITY")
    _require(Path.cwd() == _WORKSPACE and env.get("GITHUB_WORKSPACE") == str(_WORKSPACE)
             and env.get("PYTHONPATH") == str(_WORKSPACE / "src" / "python")
             and re.fullmatch(r"[0-9a-f]{40}", env.get("GITHUB_SHA", "")), "WORKSPACE_IDENTITY")
    run = env.get("GITHUB_RUN_ID", "")
    attempt = env.get("GITHUB_RUN_ATTEMPT", "")
    _require(re.fullmatch(r"[1-9][0-9]{0,19}", run)
             and re.fullmatch(r"[1-9][0-9]{0,7}", attempt), "RUN_IDENTITY")
    runner_temp = _absolute_directory(env.get("RUNNER_TEMP", ""), "RUNNER_TEMP")
    venv = runner_temp / f"shadowplayer-linux-venv-{run}-{attempt}"
    _require(Path(sys.prefix) == venv and sys.prefix != sys.base_prefix
             and Path(sys.executable) == venv / "bin" / "python", "VENV_IDENTITY")

    runtime = _absolute_directory(env.get("XDG_RUNTIME_DIR", ""), "RUNTIME_DIRECTORY")
    profile = _absolute_directory(env.get("HOME", ""), "HOME_DIRECTORY")
    _require(runtime != profile and all(
        directory != runner_temp and directory.is_relative_to(runner_temp)
        and directory.stat().st_uid == os.getuid()
        for directory in (runtime, profile)
    ), "ISOLATION_PATH")
    _require(stat.S_IMODE(runtime.stat().st_mode) == 0o700
             and not profile.stat().st_mode & 0o022, "ISOLATION_PERMISSIONS")

    wayland = env.get("WAYLAND_DISPLAY", "")
    local_display = env.get("DISPLAY", "")
    _require(re.fullmatch(r"wayland-[0-9]{1,6}", wayland)
             and re.fullmatch(r":[0-9]{1,6}(?:\.0)?", local_display), "DISPLAY_IDENTITY")
    _owned_socket(runtime / wayland, "WAYLAND_SOCKET")
    sway_socket = Path(env.get("SWAYSOCK", ""))
    _require(sway_socket.parent == runtime
             and re.fullmatch(rf"sway-ipc\.{os.getuid()}\.[1-9][0-9]*\.sock", sway_socket.name),
             "SWAY_SOCKET_PATH")
    _owned_socket(sway_socket, "SWAY_SOCKET")
    return sway_socket


def _ipc(sway_socket, message_type, payload=None):
    args = [_SWAYMSG, "-r", "-s", str(sway_socket), "-t", message_type]
    if payload is not None:
        args.append(payload)
    _owned_socket(sway_socket, "SWAY_SOCKET")
    try:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=False, timeout=_IPC_TIMEOUT, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        raise _Failure("SWAY_IPC_TIMEOUT") from None
    except OSError:
        raise _Failure("SWAY_IPC_UNAVAILABLE") from None
    _require(result.returncode == 0 and 0 < len(result.stdout) <= _IPC_LIMIT, "SWAY_IPC_FAILED")
    try:
        return json.loads(result.stdout.decode("utf-8", errors="strict"))
    except (UnicodeError, ValueError, RecursionError):
        raise _Failure("SWAY_IPC_DATA") from None


def _set_output(sway_socket, command):
    reply = _ipc(sway_socket, "command", command)
    _require(isinstance(reply, list) and len(reply) == 1 and isinstance(reply[0], dict)
             and reply[0].get("success") is True, "OUTPUT_COMMAND_REJECTED")


def _only_output(sway_socket):
    outputs = _ipc(sway_socket, "get_outputs")
    _require(isinstance(outputs, list) and len(outputs) == 1 and isinstance(outputs[0], dict)
             and outputs[0].get("name") == _OUTPUT and outputs[0].get("active") is True,
             "OUTPUT_NOT_ISOLATED")
    return outputs[0]


def _dimensions(rect):
    if isinstance(rect, dict):
        pair = rect.get("width"), rect.get("height")
        if all(type(value) is int and value > 0 for value in pair):
            return pair
    return None


def _views(sway_socket):
    tree = _ipc(sway_socket, "get_tree")
    pending = [(tree, None)]
    views = []
    visited = 0
    while pending:
        node, output = pending.pop()
        visited += 1
        _require(isinstance(node, dict) and visited <= 128, "SWAY_TREE_SHAPE")
        if node.get("type") == "output":
            output = (node.get("name"), node.get("rect"))
        if node.get("shell") is not None or type(node.get("window")) is int or node.get("app_id") is not None:
            views.append((output, node))
        children = node.get("nodes"), node.get("floating_nodes")
        _require(all(isinstance(group, list) and len(group) <= 128 for group in children), "SWAY_TREE_SHAPE")
        for group in children:
            pending.extend((child, output) for child in group)
    return views


def _tk_wrapper(connection, root, title, *, viewable_state, expected_xid=None):
    # Tk's public window is the child. "wm frame" can return that same child
    # until Tk learns of a WM reparent, so it cannot identify the X11 client.
    screen_root = connection.screen().root.id
    inner = connection.create_resource_object("window", root.winfo_id())
    tree = inner.query_tree()
    _require(tree.root.id == screen_root, "XWAYLAND_VIEW_X11_ROOT")
    wrapper = tree.parent
    if not wrapper or wrapper.id == screen_root:
        return None
    _require(0 < wrapper.id < 2**32 and wrapper.id != inner.id, "XWAYLAND_VIEW_WRAPPER_XID")
    _require(expected_xid is None or wrapper.id == expected_xid, "XWAYLAND_VIEW_WRAPPER_CHANGED")
    attributes = wrapper.get_attributes()
    _require(not attributes.override_redirect, "XWAYLAND_VIEW_OVERRIDE_REDIRECT")
    wm_class = wrapper.get_wm_class()
    wm_title = wrapper.get_wm_name()
    if wm_class is not None:
        _require(isinstance(wm_class, tuple) and len(wm_class) == 2
                 and isinstance(wm_class[0], str) and bool(wm_class[0])
                 and wm_class[1] == _WINDOW_CLASS,
                 "XWAYLAND_VIEW_WM_CLASS")
    if wm_title not in (None, ""):
        _require(wm_title == title, "XWAYLAND_VIEW_WM_TITLE")
    ready = attributes.map_state == viewable_state and wm_class is not None and wm_title == title
    return inner, wrapper, ready


def _owned_x11_windows(connection, root, title, expected_xid):
    from Xlib import X, Xatom, error
    from Xlib.ext import res

    try:
        windows = _tk_wrapper(connection, root, title, viewable_state=X.IsViewable,
                              expected_xid=expected_xid)
        if windows is None:
            return None
        inner, wrapper, ready = windows
        atom = connection.intern_atom("_NET_WM_PID", only_if_exists=True)
        prop = wrapper.get_full_property(atom, X.AnyPropertyType) if atom else None
        if prop is not None:
            _require(prop.property_type == Xatom.CARDINAL and prop.format == 32
                     and tuple(prop.value) == (os.getpid(),), "XWAYLAND_VIEW_WM_PID")
        # WM hints can be absent. Ask X-Resource only for the owner of this
        # exact wrapper, never for a list of clients or their metadata.
        _require(connection.has_extension(res.extname), "XWAYLAND_VIEW_XRES_UNAVAILABLE")
        mask = res.LocalClientPIDMask
        reply = connection.res_query_client_ids([{"client": wrapper.id, "mask": mask}])
        _require(len(reply.ids) == 1 and reply.ids[0].spec.mask == mask
                 and tuple(reply.ids[0].value) == (os.getpid(),), "XWAYLAND_VIEW_XRES_PID")
        return (inner, wrapper) if ready else None
    except error.BadWindow:
        return None


@dataclass(frozen=True)
class _ClientGeometry:
    root_size: tuple[int, int]
    wrapper: tuple[int, int, int, int]
    inner: tuple[int, int, int, int]
    tk_size: tuple[int, int]


def _read_client_geometry(connection, root, inner, wrapper):
    from Xlib import error

    try:
        screen_root = connection.screen().root
        screen_geometry = screen_root.get_geometry()
        rects = []
        for owned in (wrapper, inner):
            geometry = owned.get_geometry()
            origin = screen_root.translate_coords(owned, 0, 0)
            _require(geometry.root.id == screen_root.id, "XWAYLAND_VIEW_DRAWABLE_ROOT")
            _require(origin.same_screen, "XWAYLAND_VIEW_TRANSLATE_SCREEN")
            rects.append((origin.x, origin.y, geometry.width, geometry.height))
        return _ClientGeometry(
            (screen_geometry.width, screen_geometry.height),
            rects[0], rects[1], (root.winfo_width(), root.winfo_height()),
        )
    except error.BadWindow:
        return None


def _rect_inside(rect, bounds):
    x, y, width, height = rect
    left, top, available_width, available_height = bounds
    return (width > 0 and height > 0 and left <= x and top <= y
            and x + width <= left + available_width and y + height <= top + available_height)


def _settling_or_fail(code, settling):
    _require(settling, code)
    return code


def _verify_owned_view(sway_socket, read_owned_client, title, logical, *,
                       expected_xid=None, settling=False):
    views = _views(sway_socket)
    if not views:
        read_owned_client()
        return _settling_or_fail("XWAYLAND_VIEW_NOT_ACTIVE", settling)
    _require(len(views) == 1, "SWAY_FOREIGN_VIEW")
    output, view = views[0]
    _require(view.get("shell") == "xwayland", "XWAYLAND_VIEW_SWAY_SHELL")
    xid = view.get("window")
    name = view.get("name")
    _require(name in (None, "", title), "XWAYLAND_VIEW_SWAY_TITLE")
    pid = view.get("pid")
    _require(pid is None or (type(pid) is int and pid in (0, os.getpid())), "XWAYLAND_VIEW_SWAY_PID")
    xid_published = xid is not None and not (type(xid) is int and xid == 0)
    if xid_published:
        _require(type(xid) is int and 0 < xid < 2**32, "XWAYLAND_VIEW_SWAY_XID")
        _require(expected_xid is None or xid == expected_xid, "XWAYLAND_VIEW_SWAY_XID_CHANGED")
    owned_xid, client = read_owned_client()
    if xid_published and owned_xid is not None:
        _require(xid == owned_xid, "XWAYLAND_VIEW_XID_MISMATCH")
    if owned_xid is None:
        return _settling_or_fail("XWAYLAND_VIEW_X11_UNPUBLISHED", settling)
    if not xid_published:
        return _settling_or_fail("XWAYLAND_VIEW_SWAY_XID_MISSING", settling)
    if name != title:
        return _settling_or_fail("XWAYLAND_VIEW_SWAY_TITLE_MISSING", settling)

    _require(output is not None and output[0] == _OUTPUT, "XWAYLAND_VIEW_OUTPUT")
    rect = view.get("rect")
    desktop = output[1]
    dimensions = _dimensions(rect)
    if dimensions is None or _dimensions(desktop) != logical:
        return _settling_or_fail("XWAYLAND_VIEW_OUTPUT", settling)
    positions = (desktop.get("x"), desktop.get("y"), rect.get("x"), rect.get("y"))
    _require(all(type(position) is int for position in positions), "XWAYLAND_VIEW_GEOMETRY")
    left, top, x, y = positions
    if (view.get("focused") is not True or view.get("visible") is not True
            or not _rect_inside((x, y, *dimensions), (left, top, *logical))):
        return _settling_or_fail("XWAYLAND_VIEW_NOT_ACTIVE", settling)

    # Sway's outer rect includes decorations. Its window_rect dimensions
    # describe the client area sent in the XWayland configure request.
    content_size = _dimensions(view.get("window_rect"))
    if (client is None or content_size is None or client.wrapper[2:] != content_size
            or client.inner[2:] != client.tk_size
            or not _rect_inside(client.inner, client.wrapper)
            or not _rect_inside(client.wrapper, (0, 0, *client.root_size))):
        return _settling_or_fail("XWAYLAND_VIEW_GEOMETRY", settling)
    return None


def _await(condition, code, *, pump=None):
    deadline = time.monotonic() + _WAIT_SECONDS
    while time.monotonic() < deadline:
        if pump is not None:
            pump()
        if time.monotonic() >= deadline:
            break
        ready = condition()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if ready:
            return
        time.sleep(min(0.05, remaining))
    raise _Failure(code() if callable(code) else code)


def _check_button_bounds(root, widget, style):
    from verify_shell_common import _canvas_inset, _inside, displayed_text

    text_lines = displayed_text(widget).split("\n")
    font = style.lookup(widget.cget("style") or "TButton", "font") or "TkDefaultFont"
    text_width = max(int(root.tk.call("font", "measure", font, text)) for text in text_lines)
    line_height = int(root.tk.call("font", "metrics", font, "-linespace"))
    _require(widget.winfo_width() >= max(widget.winfo_reqwidth(), text_width)
             and widget.winfo_height() >= max(widget.winfo_reqheight(), line_height * len(text_lines)),
             "CONTROL_TEXT_CLIPPED")
    parent = widget
    while parent is not root:
        parent = parent.master
        _require(parent is not None, "CONTROL_OWNERSHIP")
        inset = _canvas_inset(parent) if parent.winfo_class() == "Canvas" else 0
        _require(_inside(widget, parent, inset=inset), "CONTROL_OUTSIDE_VIEWPORT")


def _add_page_content(shell, labels):
    """Give every fixture page visible content and one keyboard destination."""
    from tkinter import ttk

    content = {}
    for page, caption in labels.items():
        frame = shell.page_frames[page]
        label = ttk.Label(frame, text=caption, style="Section.TLabel", takefocus=False)
        label.pack(anchor="w", padx=8, pady=(8, 4))
        entry = ttk.Entry(frame, width=16, takefocus=True)
        entry.pack(anchor="w", padx=8, pady=(0, 8))
        content[page] = (label, entry)
    return content


def _check_page_state(root, shell, content, page, expected_focus, events, expected_events):
    _require(events == expected_events, "PAGE_EVENT")
    _require([key for key, item in shell.nav_buttons.items()
              if str(item.cget("style")) == "SelectedNav.TButton"] == [page], "PAGE_STYLE")
    _require([key for key, frame in shell.page_frames.items()
              if frame.winfo_viewable()] == [page], "PAGE_FRAME")
    _require(all(bool(item.winfo_viewable()) == (key == page)
                 for key, widgets in content.items() for item in widgets), "PAGE_FRAME")
    _require(root.focus_get() is expected_focus, "PAGE_FOCUS")


def _check_page_content_bounds(root, widgets):
    from verify_shell_common import _canvas_inset, _inside

    for widget in widgets:
        _require(widget.winfo_width() >= widget.winfo_reqwidth()
                 and widget.winfo_height() >= widget.winfo_reqheight(), "PAGE_FRAME")
        parent = widget
        while parent is not root:
            parent = parent.master
            _require(parent is not None, "PAGE_FRAME")
            inset = _canvas_inset(parent) if parent.winfo_class() == "Canvas" else 0
            _require(_inside(widget, parent, inset=inset), "PAGE_FRAME")


def _tab_into_page(root, content, page, tab_traversal, pump):
    entry = content[page][1]
    inactive_entries = {widgets[1] for key, widgets in content.items() if key != page}

    def check_focus(widget):
        _require(widget not in inactive_entries, "PAGE_STATE")

    try:
        tab_traversal(root, stop_at=entry, on_focus=check_focus)
    except AssertionError:
        raise _Failure("PAGE_FOCUS") from None
    pump()
    _require(root.focus_get() is entry, "PAGE_FOCUS")
    return entry


def _exercise_pages(root, shell, labels, content, events, pump, callbacks):
    from tkinter import ttk
    from shadowplayer_worker.app.desktop_shell import shell_text
    from verify_shell_common import (
        ShellCheckFailure, _button_padding, _check_navigation_icon_sizes, _tab_traversal, button,
    )

    code = "en-US"
    nav = shell.nav_buttons
    _require(tuple(nav) == _PAGE_IDS and tuple(shell.page_frames) == _PAGE_IDS
             and tuple(content) == _PAGE_IDS, "PAGE_IDENTITY")

    def control(parent, caption, *, direct=False):
        try:
            return button(parent, shell_text(caption, code), direct=direct, allow_wrap=True)
        except AssertionError:
            raise _Failure("CONTROL_CAPTION") from None

    callbacks.phase = _TkPhase.NAV
    if not nav["home"].winfo_viewable():
        control(root, "Expand navigation").invoke()
        pump()
    settings = control(nav["home"].master, "Settings", direct=True)
    style = ttk.Style(root)

    def reach(widget):
        _require(widget.winfo_viewable() and not widget.instate(("disabled",)), "CONTROL_NOT_AVAILABLE")
        if root.focus_get() is not widget:
            callbacks.phase = _TkPhase.TAB
            try:
                _tab_traversal(root, stop_at=widget)
            except AssertionError:
                raise _Failure("TAB_UNREACHABLE") from None
        pump()
        _require(root.focus_get() is widget, "CONTROL_FOCUS")
        _check_button_bounds(root, widget, style)

    events.clear()
    for index, (page, label) in enumerate(labels.items(), start=1):
        callbacks.phase = _TkPhase.NAV
        widget = control(nav["home"].master, label, direct=True)
        _require(widget is nav[page], "PAGE_CONTROL_IDENTITY")
        reach(widget)
        callbacks.phase = _TkPhase.NAV
        widget.invoke()
        pump()
        callbacks.phase = _TkPhase.VERIFY
        expected_events = list(_PAGE_IDS[:index])
        _check_page_state(root, shell, content, page, widget, events, expected_events)
        # OpenAI-Codex_SourceCode03: check the newly selected style and the other buttons
        # after Tk has laid them out. Sway's output scale is separate from Tk's pixel scale.
        try:
            dpi_factor = max(0.75, root.winfo_fpixels("1i") / 96.0)
            padding = _button_padding(root, style)
            _check_navigation_icon_sizes(root, nav, dpi_factor, style, padding)
        except ShellCheckFailure as error:
            safe_codes = (
                "ICON_COMPOUND_OR_STATE", "ICON_IMAGE_REUSED",
                "ICON_SCALE_MISMATCH", "ICON_OR_CAPTION_CLIPPED",
            )
            failure_code = error.code
            if type(failure_code) is str and failure_code in safe_codes:
                raise _Failure(failure_code) from None
            raise _Failure("PROBE_ERROR") from None
        except Exception:
            raise _Failure("PROBE_ERROR") from None
        _check_button_bounds(root, widget, style)
        _check_page_content_bounds(root, content[page])
        callbacks.phase = _TkPhase.TAB
        entry = _tab_into_page(root, content, page, _tab_traversal, pump)
        callbacks.phase = _TkPhase.VERIFY
        _check_page_state(root, shell, content, page, entry, events, expected_events)

    callbacks.phase = _TkPhase.SETTINGS
    reach(settings)
    callbacks.phase = _TkPhase.SETTINGS
    settings.invoke()
    pump()
    callbacks.phase = _TkPhase.VERIFY
    _check_page_state(root, shell, content, _PAGE_IDS[-1], settings, events, [*_PAGE_IDS, "settings"])


def _run(sway_socket, callbacks):
    _only_output(sway_socket)
    _require(not _views(sway_socket), "SWAY_NOT_EMPTY")
    _set_output(sway_socket, "output HEADLESS-1 mode --custom 1920x1080")

    import tkinter as tk
    from Xlib import display, error
    from shadowplayer_worker.app import desktop_theme, display_language
    from shadowplayer_worker.app.desktop_shell import DesktopShell
    from shadowplayer_worker.app.scope_preview import APP_PAGE_LABELS

    _require(tuple(APP_PAGE_LABELS) == _PAGE_IDS, "PAGE_LABEL_CONTRACT")
    title = "ShadowPlayer hosted XWayland " + secrets.token_hex(8)
    try:
        root = tk.Tk(className=_WINDOW_CLASS)
    except tk.TclError:
        raise _Failure("TK_DISPLAY_UNAVAILABLE") from None
    connection = None
    try:
        root.report_callback_exception = callbacks.record
        root.withdraw()
        _require(root.winfo_class() == _WINDOW_CLASS, "XWAYLAND_VIEW_TK_CLASS")
        root.title(title)
        expected_display = os.environ["DISPLAY"]
        try:
            connection = display.Display(expected_display)
        except (error.DisplayError, OSError):
            raise _Failure("DISPLAY_IDENTITY") from None
        screen_name = f"{expected_display.split('.')[0]}.{connection.get_default_screen()}"
        _require(root.tk.call("tk", "windowingsystem") == "x11"
                 and root.winfo_screen() == screen_name, "DISPLAY_IDENTITY")

        owned_xid = None

        def read_owned_client():
            nonlocal owned_xid
            windows = _owned_x11_windows(connection, root, title, owned_xid)
            if windows is None:
                return None, None
            inner, wrapper = windows
            owned_xid = wrapper.id
            return owned_xid, _read_client_geometry(connection, root, inner, wrapper)

        root.geometry("1024x640")

        def pump():
            root.update()
            callbacks.check()

        display_language.select("en-US")
        desktop_theme.apply_desktop_theme(root, locale="en-US")
        events = []

        def on_page(page):
            events.append(page)
            shell.raise_page(page)

        def forbidden_profile():
            raise _Failure("UNEXPECTED_PROFILE_CALLBACK")

        shell = DesktopShell(
            root, APP_PAGE_LABELS, on_page=on_page,
            on_settings=lambda: events.append("settings"), on_profile=forbidden_profile,
        )
        content = _add_page_content(shell, APP_PAGE_LABELS)
        callbacks.check()
        mapped = False
        for request, scale, logical in _CASES:
            callbacks.phase = _TkPhase.MAP
            _set_output(sway_socket, f"output HEADLESS-1 scale {request}")

            def output_ready():
                output = _only_output(sway_socket)
                return (_dimensions(output.get("current_mode")) == _MODE
                        and _dimensions(output.get("rect")) == logical
                        and output.get("scale") == scale)

            failure_code = "OUTPUT_SCALE_OR_GEOMETRY"

            def view_ready():
                nonlocal mapped, failure_code
                output_matches = output_ready()
                if not mapped:
                    if not output_matches:
                        return False
                    root.deiconify()
                    mapped = True
                pending = _verify_owned_view(
                    sway_socket, read_owned_client, title, logical,
                    expected_xid=owned_xid, settling=True,
                )
                failure_code = ("OUTPUT_SCALE_OR_GEOMETRY" if not output_matches else
                                pending or "XWAYLAND_VIEW_NOT_ACTIVE")
                return output_matches and pending is None and root.winfo_viewable()

            _await(view_ready, lambda: failure_code, pump=pump)
            callbacks.phase = _TkPhase.RAISE
            shell.raise_page("home")
            pump()
            _exercise_pages(root, shell, APP_PAGE_LABELS, content, events, pump, callbacks)
            callbacks.phase = _TkPhase.VERIFY
            _require(output_ready() and root.winfo_viewable(), "OUTPUT_OR_FOCUS_CHANGED")
            _verify_owned_view(sway_socket, read_owned_client, title, logical, expected_xid=owned_xid)
    finally:
        callbacks.phase = _TkPhase.CLOSE
        try:
            try:
                root.destroy()
            finally:
                if connection is not None:
                    connection.close()
        finally:
            # A later focus, geometry or teardown failure must not hide a callback.
            callbacks.check()


def _known_frame_origin(frames):
    """Use the innermost recognized frame, without reporting unknown sources."""
    owners = [(globals(), "PROBE")]
    for name, category in (
        ("shadowplayer_worker.app.desktop_shell", "SHELL"),
        ("shadowplayer_worker.app.navigation_icons", "ICONS"),
        ("shadowplayer_worker.app.desktop_theme", "THEME"),
        ("verify_shell_common", "COMMON"),
        ("tkinter", "TK"), ("tkinter.ttk", "TK"), ("tkinter.font", "TK"),
    ):
        module = sys.modules.get(name)
        if isinstance(module, ModuleType):
            owners.append((vars(module), category))

    for frame, line in frames:
        for namespace, category in owners:
            if frame.f_globals is namespace:
                return category, line if type(line) is int and 1 <= line <= 9999 else 0
    return "OTHER", 0


def _tk_callback_origin(trace):
    frames = []
    while isinstance(trace, TracebackType):
        frames.append((trace.tb_frame, trace.tb_lineno))
        trace = trace.tb_next
    return _known_frame_origin(reversed(frames))


def _interrupted_frames(frame):
    while isinstance(frame, FrameType):
        yield frame, frame.f_lineno
        frame = frame.f_back


def _unexpected_probe_category(error):
    tcl_error = getattr(sys.modules.get("_tkinter"), "TclError", None)
    if isinstance(tcl_error, type) and isinstance(error, tcl_error):
        return "TCL"
    x11_errors = sys.modules.get("Xlib.error")
    for name in ("XError", "DisplayError", "ConnectionClosedError", "XauthError",
                 "XNoAuthError", "ResourceIDError"):
        error_type = getattr(x11_errors, name, None)
        if isinstance(error_type, type) and isinstance(error, error_type):
            return "X11"
    for error_type, category in (
        (ImportError, "IMPORT"), (NameError, "NAME"), (AttributeError, "ATTR"),
        (TypeError, "TYPE"), (ValueError, "VALUE"), (KeyError, "KEY"),
        (IndexError, "INDEX"), (OSError, "OS"), (AssertionError, "ASSERT"),
    ):
        if isinstance(error, error_type):
            return category
    return "OTHER"


def _unexpected_probe_code(error):
    """Report a fixed category and only the deepest line in this entry point."""
    line = 0
    filename = _unexpected_probe_code.__code__.co_filename
    trace = error.__traceback__
    while trace is not None:
        frame = trace.tb_frame
        if frame.f_globals is globals() and frame.f_code.co_filename == filename:
            number = trace.tb_lineno
            line = number if 1 <= number <= 9999 else 0
        trace = trace.tb_next
    return f"PROBE_{_unexpected_probe_category(error)}_L{line}"


def main():
    try:
        _require(len(sys.argv) == 1, "UNEXPECTED_ARGUMENT")
        sway_socket = _check_host()
        callbacks = _TkCallbackErrors()
        previous_alarm = signal.signal(signal.SIGALRM, callbacks.stop)
        try:
            previous_term = signal.signal(signal.SIGTERM, callbacks.stop)
            try:
                signal.alarm(_TOTAL_SECONDS)
                _run(sway_socket, callbacks)
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGTERM, previous_term)
        finally:
            signal.signal(signal.SIGALRM, previous_alarm)
    except _Failure as error:
        print(f"LINUX_XWAYLAND_UI_FAILED code={error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("LINUX_XWAYLAND_UI_FAILED code=PROBE_CANCELLED", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"LINUX_XWAYLAND_UI_FAILED code={_unexpected_probe_code(error)}", file=sys.stderr)
        return 1
    print("LINUX_XWAYLAND_UI_OK scales=125,150 logical_sizes=1536x864,1280x720 pages=6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
