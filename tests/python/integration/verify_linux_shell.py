"""Hosted Linux Tk smoke for the real ShadowPlayer source app.

This check is inert when imported and runs only on the owned GitHub-hosted
Linux Xvfb/Openbox job. The startup notice decision is simulated in memory;
it is not a real user's acceptance and is never persisted. The only pixels
read are from the app-owned 480x300 Signal Catch canvas under the registered
ShadowPlayer X11 client. External window enumeration and action dispatch are
guarded so this check cannot inspect or control another window.

OpenAI-Codex_linux_launch_qa
OpenAI-Codex_SourceCode02
"""

from __future__ import annotations

from contextlib import ExitStack
import os
from pathlib import Path
import signal
import sys
import tempfile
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


def _owned_canvas_viewport(page, canvas):
    """Find the page's scroll viewport without inspecting other windows."""
    widget = canvas.master
    viewport = None
    depth = 0
    while widget is not None and widget is not page and depth < 32:
        depth += 1
        if viewport is None and widget.winfo_class() == "Canvas":
            viewport = widget
        widget = widget.master
    return viewport, depth, widget is page


def _canvas_evidence(root, canvas, viewport, depth, owned):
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
        "depth": min(depth, 32), "owned": owned, "viewport": viewport is not None,
        "mapped": canvas.winfo_ismapped() == 1,
        "viewable": canvas.winfo_viewable() == 1,
        "viewport_viewable": viewport is not None and viewport.winfo_viewable() == 1,
        "size": (canvas.winfo_width(), canvas.winfo_height()) == (480, 300),
        "in_viewport": fits(canvas, viewport), "in_root": fits(canvas, root),
        "same_root": canvas.winfo_toplevel() is root, "in_screen": in_screen,
    }


def _reveal_owned_canvas(root, page, canvas):
    """Reveal the real Teach canvas once, then let Tk process exposure events."""
    viewport, depth, owned = _owned_canvas_viewport(page, canvas)
    root.update_idletasks()
    if owned and viewport is not None:
        bounds = viewport.bbox("all")
        if bounds is not None:
            width = max(1, bounds[2] - bounds[0])
            height = max(1, bounds[3] - bounds[1])
            left, top = viewport.winfo_rootx(), viewport.winfo_rooty()
            right = left + viewport.winfo_width()
            bottom = top + viewport.winfo_height()
            x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
            x_end, y_end = x + canvas.winfo_width(), y + canvas.winfo_height()
            dx = x - left if x < left else max(0, x_end - right)
            dy = y - top if y < top else max(0, y_end - bottom)
            viewport.xview_moveto(min(1.0, max(0.0, viewport.xview()[0] + dx / width)))
            viewport.yview_moveto(min(1.0, max(0.0, viewport.yview()[0] + dy / height)))
    root.update_idletasks()
    root.update()
    canvas.update_idletasks()
    return _canvas_evidence(root, canvas, viewport, depth, owned)


def _canvas_diagnostic(evidence, *, captured=False):
    fields = ("depth", "owned", "viewport", "mapped", "viewable", "viewport_viewable",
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
            and str(widget.cget("style")) == "Title.TLabel"
            and str(widget.cget("text")) == heading
        ]
        if len(matches) != 1:
            print(
                f"LINUX_SHELL_PAGE_TITLE_COUNT page={code} count={len(matches)}",
                file=sys.stderr,
            )
        _require(len(matches) == 1, "NAVIGATION", "PAGE_TITLE_NOT_UNIQUE")
        return matches[0]

    # The Teach header is inside its shell and page, under the shared page host.
    # Resolve the actual page frame even when a heading is inside a scroll canvas.
    anchor = unique_heading("Teach")
    host = anchor.master.master.master.master
    heading = anchor if title == "Teach" else unique_heading(title)
    page = heading
    while page is not root and page is not None and page.master is not host:
        page = page.master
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


def _run_ui(source_root: Path, runner_temp: Path, sandbox_root: Path) -> None:
    _install_private_environment(sandbox_root, runner_temp)
    sys.path.insert(0, str(source_root / "src" / "python"))
    from shadowplayer_worker.app import privacy_notice_ui, scope_preview
    from shadowplayer_worker.devices import input_devices, linux_windows, window_action_linux
    from shadowplayer_worker.practice import visual_play
    from shadowplayer_worker.privacy import privacy_notice
    from shadowplayer_worker.providers import ai_assist, ollama_local

    state = {
        "root": None,
        "root_destroyed": False,
        "driver_started": False,
        "driver_finished": False,
        "failure": None,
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
        except Exception:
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
        state["failure"] = _CheckFailure(
            "CALLBACK", "TK_CALLBACK_EXCEPTION", _last_traceback_line(tb),
        )
        owner = state["root"] if state["root"] is not None else root
        try:
            owner.after_idle(owner.destroy)
        except tk.TclError:
            pass

    def selected_pages(navigation):
        return tuple(
            label for label, button in navigation.items()
            if str(button.cget("style")) == "Accent.TButton"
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

            navigation = {}
            for label in EXPECTED_PAGE_LABELS:
                matches = _buttons(root, label)
                _require(len(matches) == 1, "NAVIGATION", "NAV_BUTTON_NOT_UNIQUE")
                navigation[label] = matches[0]
            _require(selected_pages(navigation) == ("Home",),
                     "NAVIGATION", "HOME_NOT_SELECTED")
            state["page_trace"].append("Home")

            for label in EXPECTED_PAGE_LABELS[1:]:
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
                        "owned", "viewport", "mapped", "viewable", "viewport_viewable",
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
                state["failure"] = _CheckFailure(
                    "DRIVER", "UNEXPECTED_DRIVER_EXCEPTION",
                    _last_traceback_line(error.__traceback__),
                )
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
        root.after(UI_TIMEOUT_MS, lambda: timeout(root))
        return original_mainloop(root, n)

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
            for patcher in patchers:
                stack.enter_context(patcher)
            signal.signal(signal.SIGALRM, wall_timeout)
            signal.setitimer(signal.ITIMER_REAL, WALL_TIMEOUT_SECONDS)
            try:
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
        print(
            f"LINUX_SHELL_UI_FAILED stage={error.stage} code={error.code} line={error.line}",
            file=sys.stderr,
        )
        return 1
    except Exception as error:
        line = _last_traceback_line(error.__traceback__)
        print(f"LINUX_SHELL_UI_FAILED stage=HARNESS code=UNEXPECTED_EXCEPTION line={line}",
              file=sys.stderr)
        return 1

    print(
        "LINUX_SHELL_UI_OK simulated_notice=1 window_registration=1 owned_canvas=1 "
        "pages=6 learning_route=1 external_window_reads=0 input_actions=0",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# Signature: OpenAI-Codex_linux_launch_qa

# Signature: OpenAI-Codex_SourceCode05
