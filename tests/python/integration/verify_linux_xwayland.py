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
from pathlib import Path


_OUTPUT = "HEADLESS-1"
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


def _verify_owned_view(sway_socket, root, title, logical):
    views = _views(sway_socket)
    if not views:
        return False
    _require(len(views) == 1, "SWAY_FOREIGN_VIEW")
    output, view = views[0]
    xid = view.get("window")
    own_ids = {root.winfo_id(), int(str(root.wm_frame()), 0)}
    _require(view.get("shell") == "xwayland" and type(xid) is int and xid > 0
             and xid in own_ids and view.get("name") == title, "XWAYLAND_VIEW_IDENTITY")
    pid = view.get("pid")
    _require(pid in (None, 0, os.getpid()), "XWAYLAND_VIEW_PID")
    rect = view.get("rect")
    dimensions = _dimensions(rect)
    _require(output is not None and output[0] == _OUTPUT and dimensions is not None,
             "XWAYLAND_VIEW_OUTPUT")
    desktop = output[1]
    if _dimensions(desktop) != logical:
        return False
    positions = (desktop.get("x"), desktop.get("y"), rect.get("x"), rect.get("y"))
    _require(all(type(position) is int for position in positions), "XWAYLAND_VIEW_GEOMETRY")
    left, top, x, y = positions
    return (view.get("focused") is True and view.get("visible") is True
            and left <= x and x + dimensions[0] <= left + logical[0]
            and top <= y and y + dimensions[1] <= top + logical[1])


def _await(condition, code, *, pump=None):
    deadline = time.monotonic() + _WAIT_SECONDS
    while time.monotonic() < deadline:
        if pump is not None:
            pump()
        if condition():
            return
        time.sleep(0.05)
    raise _Failure(code)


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


def _exercise_pages(root, shell, labels, events, pump):
    from tkinter import ttk
    from shadowplayer_worker.app.desktop_shell import shell_text
    from verify_shell_common import _tab_traversal, button

    code = "en-US"
    nav = shell.nav_buttons
    _require(tuple(nav) == _PAGE_IDS and tuple(shell.page_frames) == _PAGE_IDS, "PAGE_IDENTITY")
    def control(parent, caption, *, direct=False):
        try:
            return button(parent, shell_text(caption, code), direct=direct, allow_wrap=True)
        except AssertionError:
            raise _Failure("CONTROL_CAPTION") from None

    if not nav["home"].winfo_viewable():
        control(root, "Expand navigation").invoke()
        pump()
    settings = control(nav["home"].master, "Settings", direct=True)
    style = ttk.Style(root)

    def reach(widget):
        _require(widget.winfo_viewable() and not widget.instate(("disabled",)), "CONTROL_NOT_AVAILABLE")
        if root.focus_get() is not widget:
            try:
                _tab_traversal(root, stop_at=widget)
            except AssertionError:
                raise _Failure("TAB_UNREACHABLE") from None
        pump()
        _require(root.focus_get() is widget, "CONTROL_FOCUS")
        _check_button_bounds(root, widget, style)

    events.clear()
    for page, label in labels.items():
        widget = control(nav["home"].master, label, direct=True)
        _require(widget is nav[page], "PAGE_CONTROL_IDENTITY")
        reach(widget)
        widget.invoke()
        pump()
        _require([key for key, item in nav.items() if item.cget("style") == "SelectedNav.TButton"] == [page]
                 and [key for key, frame in shell.page_frames.items() if frame.winfo_viewable()] == [page]
                 and root.focus_get() is widget, "PAGE_SELECTION")
    reach(settings)
    settings.invoke()
    pump()
    _require(events == [*_PAGE_IDS, "settings"] and root.focus_get() is settings, "CALLBACK_SEQUENCE")


def _run(sway_socket):
    _only_output(sway_socket)
    _require(not _views(sway_socket), "SWAY_NOT_EMPTY")
    _set_output(sway_socket, "output HEADLESS-1 mode --custom 1920x1080")

    import tkinter as tk
    from shadowplayer_worker.app import desktop_theme, display_language
    from shadowplayer_worker.app.desktop_shell import DesktopShell
    from shadowplayer_worker.app.scope_preview import APP_PAGE_LABELS

    _require(tuple(APP_PAGE_LABELS) == _PAGE_IDS, "PAGE_LABEL_CONTRACT")
    title = "ShadowPlayer hosted XWayland " + secrets.token_hex(8)
    errors = []
    try:
        root = tk.Tk(className="ShadowPlayerHostedXWayland")
    except tk.TclError:
        raise _Failure("TK_DISPLAY_UNAVAILABLE") from None
    try:
        root.withdraw()
        root.title(title)
        root.geometry("1024x640")
        root.report_callback_exception = lambda *_args: errors.append(True)

        def pump():
            root.update()
            _require(not errors, "TK_CALLBACK_FAILED")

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
        for index, (request, scale, logical) in enumerate(_CASES):
            _set_output(sway_socket, f"output HEADLESS-1 scale {request}")

            def output_ready():
                output = _only_output(sway_socket)
                return (_dimensions(output.get("current_mode")) == _MODE
                        and _dimensions(output.get("rect")) == logical
                        and output.get("scale") == scale)

            _await(output_ready, "OUTPUT_SCALE_OR_GEOMETRY", pump=pump)
            if index == 0:
                root.deiconify()
            _await(lambda: root.winfo_viewable() and _verify_owned_view(sway_socket, root, title, logical),
                   "XWAYLAND_VIEW_NOT_ACTIVE", pump=pump)
            shell.raise_page("home")
            pump()
            _exercise_pages(root, shell, APP_PAGE_LABELS, events, pump)
            _require(output_ready() and _verify_owned_view(sway_socket, root, title, logical),
                     "OUTPUT_OR_FOCUS_CHANGED")
    finally:
        root.destroy()


def _end_signal(signum, _frame):
    raise _Failure("PROBE_TIMEOUT" if signum == signal.SIGALRM else "PROBE_CANCELLED")


def main():
    try:
        _require(len(sys.argv) == 1, "UNEXPECTED_ARGUMENT")
        sway_socket = _check_host()
        signal.signal(signal.SIGALRM, _end_signal)
        signal.signal(signal.SIGTERM, _end_signal)
        signal.alarm(_TOTAL_SECONDS)
        try:
            _run(sway_socket)
        finally:
            signal.alarm(0)
    except _Failure as error:
        print(f"LINUX_XWAYLAND_UI_FAILED code={error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("LINUX_XWAYLAND_UI_FAILED code=PROBE_CANCELLED", file=sys.stderr)
        return 1
    except Exception:
        print("LINUX_XWAYLAND_UI_FAILED code=PROBE_ERROR", file=sys.stderr)
        return 1
    print("LINUX_XWAYLAND_UI_OK scales=125,150 logical_sizes=1536x864,1280x720 pages=6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
