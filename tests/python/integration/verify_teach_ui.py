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
"""

from __future__ import annotations

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from functools import wraps
from io import StringIO
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import time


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


class _CheckFailure(RuntimeError):
    def __init__(self, stage: str, code: str, line: int) -> None:
        super().__init__(code)
        self.stage = stage
        self.code = code
        self.line = line


def _check(condition: bool, stage: str, code: str) -> None:
    if condition is not True:
        raise _CheckFailure(stage, code, sys._getframe(1).f_lineno)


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
    result = []
    for widget in _widgets(root):
        try:
            visible_or_scoped = (
                widget.winfo_ismapped() == 1
                or (include_unmapped and widget.winfo_exists() == 1)
            )
            if (widget.winfo_class() in ("Button", "TButton")
                    and str(widget.cget("text")) == label
                    and visible_or_scoped):
                result.append(widget)
        except Exception:
            continue
    return result

def _button(root, label: str, stage: str, code: str):
    matches = _buttons(root, label)
    if root is not root.winfo_toplevel():
        matches = _buttons(root, label, include_unmapped=True)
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

def _page_from_title(root, title: str):
    matches = []
    for widget in _widgets(root):
        try:
            if (widget.winfo_class() == "TLabel"
                    and str(widget.cget("text")) == title
                    and str(widget.cget("style")) == "Title.TLabel"
                    and widget.winfo_ismapped() == 1):
                matches.append(widget)
        except Exception:
            continue
    _check(len(matches) == 1, "PAGE", "PAGE_TITLE_NOT_UNIQUE")
    page = matches[0].master.master.master
    _check(page.winfo_ismapped() == 1, "PAGE", "PAGE_NOT_MAPPED")
    return page


def _require_active_navigation(root, label: str, stage: str, code: str):
    button = _button(root, label, stage, code)
    _check(str(button.cget("style")) == "Accent.TButton",
           stage, code + "_NOT_ACTIVE")
    return button


def _page_button(root, page_title: str, label: str, stage: str, code: str):
    page = _page_from_title(root, page_title)
    button = _button(page, label, stage, code)
    _check(_reachable_in_root(root, button), stage, code + "_NOT_REACHABLE")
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

def _canvas_for_page(page):
    matches = []
    for widget in _widgets(page):
        try:
            if (widget.winfo_class() == "Canvas"
                    and int(widget.cget("width")) == 480
                    and int(widget.cget("height")) == 300):
                matches.append(widget)
        except Exception:
            continue
    _check(len(matches) == 1, "CANVAS", "SIGNAL_CATCH_CANVAS_NOT_UNIQUE")
    canvas = matches[0]
    _check(canvas.winfo_ismapped() == 1 and canvas.winfo_width() >= 480
           and canvas.winfo_height() >= 300,
           "CANVAS", "SIGNAL_CATCH_CANVAS_NOT_REACHABLE")
    _check(bool(canvas.bind("<KeyPress>")) and bool(canvas.bind("<KeyRelease>")),
           "CANVAS", "KEY_HANDLERS_NOT_BOUND")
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


def _page_has_canvas(root, title: str):
    page = _page_from_title(root, title)
    canvas = _canvas_for_page(page)
    _check(_reachable_in_root(root, canvas), "CANVAS", "SIGNAL_CATCH_CANVAS_CLIPPED")
    return page, canvas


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


def _run_ui(runner_temp: Path, source_root: Path) -> None:
    source_python = source_root / "src" / "python"
    entry = source_python / "shadowplayer_worker" / "app" / "scope_preview.py"
    _check(entry.is_file(), "IMPORT", "APP_ENTRY_MISSING")
    sys.path.insert(0, str(source_python))

    import tkinter as tk
    from tkinter import filedialog, messagebox
    from unittest.mock import patch

    from PIL import Image, ImageDraw
    from shadowplayer_worker.app import privacy_notice_ui, scope_preview
    from shadowplayer_worker.devices import input_devices, window_action_win32
    from shadowplayer_worker.learning import learning_package
    from shadowplayer_worker.practice import visual_play
    from shadowplayer_worker.privacy import privacy_notice
    from shadowplayer_worker.providers import ai_assist, ollama_local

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
        "input_sessions": [],
        "pointer_bridge_native_attempts": 0,
        "capture_requests": 0,
        "save_dialog_calls": 0,
        "load_dialog_calls": 0,
        "confirmation_titles": [],
        "export_preview_seen": False,
        "export_rows": None,
        "export_sha256": None,
        "archive_model": None,
        "model_before_restart": None,
        "rows_before_restart": None,
        "imitation_actions": [],
        "phase": None,
        "phase_steps": 0,
        "clear_stop_wait": 0,
        "deadline": 0.0,
        "overall_deadline": 0.0,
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
            self.enabled_sources = {"Keyboard"}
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
            return "Keyboard" in self.enabled_sources

        def poll(self, *, focused, canvas_handle, paddle_x, canvas_width):
            self.poll_count += 1
            if focused is not True:
                raise RuntimeError("Synthetic input was polled without canvas focus")
            return None

        def stop(self):
            self.active = False

        def configure(self, selected, bindings):
            self.enabled_sources = set(selected)
            self.bindings = dict(bindings)
            self.selected_sources_are_unavailable = False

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
            _check(capture is None, "ISOLATION", "UNEXPECTED_CANVAS_CAPTURE_ADAPTER")
            self._generation = 0
            self._result = None

        @property
        def generation(self):
            return self._generation

        @property
        def busy(self):
            return False

        def request(self, window_handle, expected_size=None):
            _check(expected_size is None, "ISOLATION", "UNEXPECTED_CAPTURE_SIZE")
            _check(type(window_handle) is int and window_handle > 0,
                   "CAPTURE", "CANVAS_HANDLE_NOT_BOUND")
            if self._result is not None:
                return False
            self._result = (
                self._generation, _synthetic_frame(), clock.monotonic(), None,
            )
            state["capture_requests"] += 1
            return True

        def poll(self):
            result = self._result
            self._result = None
            return result

        def invalidate(self):
            self._generation += 1
            if self._result is not None:
                self._close_frame(self._result[1])
                self._result = None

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

    class _BlockedActionAdapter:
        def __init__(self, selected_window_api):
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
    original_mainloop = tk.Tk.mainloop

    def _record_notice_decision(path, accepted, remember, version=privacy_notice.NOTICE_VERSION):
        state["notice_decisions"].append((accepted, remember))
        _check(path == notice_path and accepted is True and remember is False,
               "NOTICE", "NONPERSISTENT_ACCEPTANCE_MISMATCH")
        return original_notice_decision(path, accepted, remember, version)

    @wraps(original_embedded_main)
    def _record_embedded_controller(parent=None, policy=None, **kwargs):
        result = original_embedded_main(parent, policy=policy, **kwargs)
        state["controllers"][kwargs.get("embedded_mode")] = result
        return result

    def _report_callback_exception(root, exc_type, exc_value, tb):
        _remember_failure(
            state,
            _CheckFailure("CALLBACK", "TK_CALLBACK_EXCEPTION", _last_traceback_line(tb)),
        )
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

    def _teaching_policy() :
        controller = state["controllers"].get("Teach")
        _check(controller is not None, "TEACH", "TEACH_CONTROLLER_MISSING")
        return controller.policy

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
        teach_page = _page_from_title(root, "Teach · Signal Catch")
        _check(_reachable_in_root(root, teach_page), stage, "TEACH_PAGE_NOT_REACHABLE")
        focused = root.focus_get()
        _check(focused is not None and focused.winfo_toplevel() is root,
               stage, "APP_ROOT_LOST_FOCUS_BEFORE_START_TEACH")
        canvas = _canvas_for_page(teach_page)
        start_button = _page_button(
            root, "Teach · Signal Catch", "Start Teach", stage, "START_TEACH",
        )
        start_button.invoke()
        root.update_idletasks()
        _check(state["input_sessions"]
               and all(session.keyboard_enabled for session in state["input_sessions"]),
               "INPUT", "KEYBOARD_SOURCE_NOT_AVAILABLE_AT_TEACH_START")
        _check(root.focus_get() is canvas, stage, "TEACH_CANVAS_NOT_FOCUSED")
        canvas.event_generate("<KeyPress>", keysym="Right")
        _check(state["failure"] is None, stage, "RIGHT_KEY_CALLBACK_FAILED")
        state["training_canvas"] = canvas
        state["training_action_phase"] = "right"
        state["phase_steps"] = 0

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

    def _begin_imitation(root, stage: str, *, navigate_from_teach: bool = True):
        if navigate_from_teach:
            _require_active_navigation(root, "Teach", stage, "TEACH_PAGE")
            open_button = _page_button(
                root, "Teach · Signal Catch", "Open Imitate", stage, "OPEN_IMITATE",
            )
            open_button.invoke()
            root.update_idletasks()
        _require_active_navigation(root, "Imitate", stage, "IMITATE_PAGE")
        page = _page_from_title(root, "Imitate · Signal Catch")
        canvas = _canvas_for_page(page)
        imitate_controller = state["controllers"].get("Imitation")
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

    def _export_learning_zip(root):
        _require_active_navigation(root, "Teach", "EXPORT", "TEACH_PAGE")
        open_button = _page_button(
            root, "Teach · Signal Catch", "Open Learning data",
            "EXPORT", "OPEN_LEARNING_DATA",
        )
        open_button.invoke()
        root.update_idletasks()
        _require_active_navigation(root, "Learning data", "EXPORT", "LEARNING_DATA_PAGE")
        export_button = _page_button(
            root, "Learning data", "Export selected…", "EXPORT", "EXPORT_SELECTED",
        )
        export_button.invoke()
        _check(state["failure"] is None, "EXPORT", "EXPORT_CALLBACK_FAILED")
        _check(state["save_dialog_calls"] == 1,
               "EXPORT", "SAVE_DIALOG_NOT_USED")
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
        state["archive_model"] = package_model
        state["export_rows"] = package_rows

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

            if launch_number == 1:
                phase = state["phase"]
                if phase == "first_start":
                    focused = root.focus_get()
                    if focused is None or focused.winfo_toplevel() is not root:
                        attempts = state.get("teach_focus_wait_attempts", 0) + 1
                        _check(attempts <= 100, "TEACH", "APP_ROOT_NOT_FOCUSED")
                        state["teach_focus_wait_attempts"] = attempts
                    else:
                        _start_teach(root, stage="TEACH")
                        state["phase"] = "train_right"
                elif phase in ("train_right", "train_left", "train_tail"):
                    policy = _teaching_policy()
                    count = policy.sample_count
                    if phase == "train_right" and count >= TRAIN_RIGHT_ROWS:
                        canvas = state["training_canvas"]
                        _key(canvas, "Right", False)
                        _key(canvas, "Left", True)
                        state["training_action_phase"] = "left"
                        state["phase"] = "train_left"
                    elif phase == "train_left" and count >= TRAIN_RIGHT_ROWS + TRAIN_LEFT_ROWS:
                        canvas = state["training_canvas"]
                        _key(canvas, "Left", False)
                        _key(canvas, "Right", True)
                        state["training_action_phase"] = "right"
                        state["phase"] = "train_tail"
                    if (policy.ready and _embedded_status_text(
                            root, state["controllers"].get("Teach"), "TEACH",
                    ) == TEACH_COMPLETE_STATUS):
                        _check(state["phase"] == "train_tail",
                               "TEACH", "ROUND_FINISHED_BEFORE_LABEL_DIVERSITY")
                        canvas = state["training_canvas"]
                        _key(canvas, "Right", False)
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
                    _begin_imitation(root, "IMITATE")
                    state["phase"] = "first_imitate_wait"
                elif phase == "first_imitate_wait":
                    state["imitation_steps"] += 1
                    current_left = _pad_left(state["imitation_canvas"], visual_play)
                    if current_left > state["imitation_initial_pad_left"] + 0.01:
                        _stop_imitation(root, "IMITATE")
                        _require_active_navigation(root, "Imitate", "CLEAR", "IMITATE_PAGE")
                        open_teach = _page_button(
                            root, "Imitate · Signal Catch", "Open Teach", "CLEAR", "OPEN_TEACH",
                        )
                        open_teach.invoke()
                        root.update_idletasks()
                        _require_active_navigation(root, "Teach", "CLEAR", "TEACH_PAGE")
                        teach_page = _page_from_title(root, "Teach · Signal Catch")
                        _check(_reachable_in_root(root, teach_page),
                               "CLEAR", "TEACH_PAGE_NOT_REACHABLE_AFTER_IMITATE")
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
                    teach_page = _page_from_title(root, "Teach · Signal Catch")
                    _check(_reachable_in_root(root, teach_page),
                           "CLEAR", "TEACH_PAGE_NOT_REACHABLE_BEFORE_CLEAR")
                    controller = state["controllers"].get("Teach")
                    _check(controller is not None and controller.policy.ready is True
                           and tuple(controller.policy.trained_samples()) == state["export_rows"],
                           "CLEAR", "EXPORTED_MODEL_NOT_PRESENT_BEFORE_CLEAR")
                    clear_button = _page_button(
                        root, "Teach · Signal Catch", "Start Teach", "CLEAR", "START_TEACH",
                    )
                    prior_replace_prompts = state["confirmation_titles"].count(
                        "Replace Signal Catch demonstration",
                    )
                    clear_button.invoke()
                    _check(state["failure"] is None,
                           "CLEAR", "REPLACEMENT_CONFIRMATION_FAILED")
                    _check(state["confirmation_titles"].count(
                        "Replace Signal Catch demonstration",
                    ) == prior_replace_prompts + 1,
                           "CLEAR", "REPLACEMENT_CONFIRMATION_NOT_SHOWN")
                    clear_canvas = _canvas_for_page(teach_page)
                    _check(root.focus_get() is clear_canvas,
                           "CLEAR", "NEW_TEACH_ROUND_DID_NOT_FOCUS_CANVAS")
                    _check(controller.policy is state["model_before_restart"]
                           and controller.policy.sample_count == 0
                           and controller.policy.ready is False,
                           "CLEAR", "TEACH_DATA_NOT_CLEARED")
                    stop_button = _page_button(
                        root, "Teach · Signal Catch", "Stop and clear session",
                        "CLEAR", "STOP_TEACH",
                    )
                    stop_button.invoke()
                    root.update_idletasks()
                    _check(controller.policy.sample_count == 0
                           and _embedded_status_text(root, controller, "CLEAR") == "Stopped",
                           "CLEAR", "TEACH_SESSION_DID_NOT_STOP")
                    state["clear_stop_wait"] = 0
                    state["phase"] = "first_stop_wait"
                elif phase == "first_stop_wait":
                    state["clear_stop_wait"] += 1
                    if state["clear_stop_wait"] >= 8:
                        controller = state["controllers"].get("Teach")
                        _check(controller is not None and controller.policy.sample_count == 0
                               and controller.policy.ready is False
                               and _embedded_status_text(root, controller, "CLEAR") == "Stopped",
                               "CLEAR", "TEACH_SESSION_RESUMED_AFTER_STOP")
                        archive_bytes = zip_path.read_bytes()
                        _check(hashlib.sha256(archive_bytes).hexdigest() == state["export_sha256"],
                               "CLEAR", "EXPORTED_ZIP_CHANGED_AFTER_CLEAR")
                        state["phase"] = "first_close"
                        _close_root(root, "SHUTDOWN")
                        return
                else:
                    raise _CheckFailure("DRIVER", "UNKNOWN_FIRST_LAUNCH_PHASE",
                                        sys._getframe().f_lineno)
            else:
                phase = state["phase"]
                if phase == "second_load":
                    archive_bytes = zip_path.read_bytes()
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
                    load_button.invoke()
                    _check(state["failure"] is None,
                           "RELOAD", "LEARNING_ZIP_CONFIRMATION_FAILED")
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

    def _askokcancel(title, message, **_kwargs):
        allowed = {
            "Review local export",
            "Replace local learning data",
            "Replace Signal Catch demonstration",
        }
        if title not in allowed:
            _remember_failure(
                state, _CheckFailure("CONFIRMATION", "UNEXPECTED_CONFIRMATION", sys._getframe().f_lineno),
            )
            return False
        state["confirmation_titles"].append(title)
        if title == "Review local export":
            _check("manual_keyboard" in message
                   and "format: v4" in message.casefold()
                   and "demonstration row" in message.casefold(),
                   "EXPORT", "EXPORT_PREVIEW_CONTENT_MISMATCH")
            state["export_preview_seen"] = True
        return True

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
        state["overall_deadline"] = time.monotonic() + TOTAL_TIMEOUT_SECONDS

        if notice_path.exists() or preferences_path.exists() or zip_path.exists():
            raise _CheckFailure("ISOLATION", "TEMPORARY_FIXTURE_NOT_EMPTY", sys._getframe().f_lineno)

        def _preference_path(*_args, **_kwargs):
            return str(preferences_path)

        patchers = (
            patch.object(scope_preview, "Windows", _NoWindowApi),
            patch.object(scope_preview, "app_preferences_path", side_effect=_preference_path),
            patch.object(privacy_notice, "notice_acceptance_path", return_value=notice_path),
            patch.object(privacy_notice, "complete_notice_decision", side_effect=_record_notice_decision),
            patch.object(window_action_win32, "Win32WindowActionAdapter", _BlockedActionAdapter),
            patch.object(input_devices, "InputDeviceSession", _KeyboardOnlySession),
            patch.object(input_devices, "Win32CanvasPointerBridge", _SyntheticPointerBridge),
            patch.object(input_devices, "WinMMJoystickApi", _BlockedNativeDevice),
            patch.object(input_devices, "WinMMJoystickBackend", _BlockedNativeDevice),
            patch.object(visual_play, "CanvasCaptureWorker", _SyntheticCanvasCaptureWorker),
            patch.object(visual_play, "time", clock),
            patch.object(visual_play, "main", new=_record_embedded_controller),
            patch.object(tk.Tk, "mainloop", _controlled_mainloop),
            patch.object(messagebox, "askokcancel", side_effect=_askokcancel),
            patch.object(filedialog, "asksaveasfilename", side_effect=_save_dialog),
            patch.object(filedialog, "askopenfilename", side_effect=_load_dialog),
            patch.object(scope_preview.webbrowser, "open", side_effect=_deny_browser_open),
            patch.object(ai_assist, "MultimodalClient", _BlockedTransport),
            patch.object(ollama_local, "OllamaLocalClient", _BlockedTransport),
            patch.object(scope_preview, "OllamaLocalClient", _BlockedTransport),
        )

        try:
            with ExitStack() as stack:
                for patcher in patchers:
                    stack.enter_context(patcher)

                _check(scope_preview.app_preferences_path() == str(preferences_path),
                       "ISOLATION", "PREFERENCES_PATH_NOT_REDIRECTED")
                initial_preferences = scope_preview.load_app_preferences(preferences_path)
                _check(initial_preferences.get("storage_consent") is False,
                       "PREFERENCES", "STORAGE_CONSENT_NOT_DISABLED")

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

                state["launch_number"] = 2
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
                _check(app_result is None, "STARTUP", "SECOND_APP_RETURNED_EARLY")
                _check(state["phase"] == "second_close",
                       "SHUTDOWN", "SECOND_APP_FLOW_INCOMPLETE")
                _check(state["notice_acceptances"] == [(True, False)] * 2
                       and state["notice_decisions"] == [(True, False)] * 2,
                       "NOTICE", "NOTICE_WAS_NOT_RESHOWN_WITHOUT_REMEMBERING")
                _check(state["load_dialog_calls"] == 1,
                       "RELOAD", "ZIP_LOAD_DIALOG_NOT_USED")
                _check(state["capture_requests"] >= 24,
                       "CAPTURE", "SYNTHETIC_FRAMES_NOT_CONSUMED")
                _check(len(state["input_sessions"]) >= 4
                       and all(session.keyboard_enabled for session in state["input_sessions"]),
                       "INPUT", "KEYBOARD_SOURCE_NOT_AVAILABLE")
                _check(state["pointer_bridge_native_attempts"] == 0,
                       "ISOLATION", "NATIVE_POINTER_BRIDGE_ATTEMPTED")
                _check(state["imitation_actions"] and len(state["imitation_actions"]) == 2,
                       "IMITATE", "BOTH_IMITATION_ROUNDS_NOT_OBSERVED")
                _check(not preferences_path.exists() and not notice_path.exists(),
                       "CONSENT", "LOCAL_SETTINGS_WERE_PERSISTED_WITHOUT_CONSENT")
        except _CheckFailure:
            raise
        except Exception as error:
            raise _CheckFailure(
                "HARNESS", "UNEXPECTED_HARNESS_EXCEPTION",
                _last_traceback_line(error.__traceback__),
            ) from error


def main() -> int:
    try:
        runner_temp, source_root = _validate_host()
        _run_ui(runner_temp, source_root)
    except _CheckFailure as error:
        return _emit_failure(error.stage, error.code, error.line)
    except Exception as error:
        return _emit_failure(
            "HARNESS", "UNEXPECTED_EXCEPTION", _last_traceback_line(error.__traceback__),
        )

    print("TEACH_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# Signature: OpenAI-Codex_SourceCode02
