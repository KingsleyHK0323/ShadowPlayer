"""Verify the real app shell on an isolated GitHub-hosted Windows runner.

This check is inert when imported. It uses real Tk and ttk widgets while
replacing window enumeration, device input, target actions, consent storage,
settings paths, and provider transports with fail-closed test doubles.

OpenAI-Codex
OpenAI-Codex_SourceCode02
OpenAI-Codex_SourceCode04
OpenAI-Codex_SourceCode01
OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from enum import Enum
from math import ceil
import os
from pathlib import Path
import sys
import tempfile
from threading import Timer, get_ident
import time
import traceback


EXPECTED_PAGE_LABELS = (
    "Home",
    "Game Monitor",
    "Teach",
    "Imitate",
    "AI assist",
    "Learning data",
)
UNAUTHORIZED_ACTION_BUTTONS = (
    "AI review selected scope…",
    "Read selected region (vision)…",
    "Accept training label…",
    "Reject suggestion…",
)
EXPECTED_PROVIDER_LABELS = (
    "DeepSeek",
    "Anthropic",
    "OpenAI",
    "OpenRouter",
    "Kimi (Moonshot)",
    "Ollama Cloud",
    "Ollama local",
)
UI_PHASE_TIMEOUT_MS = 20_000
UI_TOTAL_TIMEOUT_MS = 90_000

# Map only fixed host codes to non-sensitive hosted-test markers.
PRACTICE_HOST_ERROR_MARKERS = {
    "spawn": "PRACTICE_CHILD_SPAWN_FAILED",
    "pipe_io": "PRACTICE_CHILD_PIPE_IO_FAILED",
    "pipe_eof": "PRACTICE_CHILD_PIPE_EOF",
    "protocol": "PRACTICE_CHILD_PROTOCOL_FAILED",
    "identity": "PRACTICE_CHILD_IDENTITY_FAILED",
    "launch_timeout": "PRACTICE_CHILD_LAUNCH_TIMEOUT",
    "child_protocol_error": "PRACTICE_TARGET_PROTOCOL_ERROR",
    "child_window_error": "PRACTICE_TARGET_WINDOW_ERROR",
    "child_launch_timeout": "PRACTICE_TARGET_LAUNCH_TIMEOUT",
    "child_step_timeout": "PRACTICE_TARGET_STEP_TIMEOUT",
    "child_idle_timeout": "PRACTICE_TARGET_IDLE_TIMEOUT",
    "child_target_closed": "PRACTICE_TARGET_CLOSED",
    "unknown": "PRACTICE_CHILD_UNKNOWN_FAILURE",
}
PRACTICE_HOST_UNKNOWN_MARKER = "PRACTICE_CHILD_UNKNOWN_FAILURE"


class _CheckFailure(RuntimeError):
    def __init__(self, stage: str, code: str, line: int) -> None:
        super().__init__(code)
        self.stage = stage
        self.code = code
        self.line = line


# OpenAI-Codex_SourceCode05
class _DriverPhase(Enum):
    STARTUP = "STARTUP"
    NATIVE_CAPTURE = "NATIVE_CAPTURE"
    HOME = "HOME"
    HOME_STEPS = "HOME_STEPS"
    SETTINGS_LAYOUT = "SETTINGS_LAYOUT"
    SETTINGS_LOCALES = "SETTINGS_LOCALES"
    UPDATE_REFUSAL = "UPDATE_REFUSAL"
    MONITOR = "MONITOR"
    TEACH = "TEACH"
    IMITATE = "IMITATE"
    AI_ASSIST = "AI_ASSIST"
    AI_REQUEST_REVIEW = "AI_REQUEST_REVIEW"
    PROVIDER_DIALOG = "PROVIDER_DIALOG"
    LEARNING_DATA = "LEARNING_DATA"
    HOME_RETURN = "HOME_RETURN"
    SHUTDOWN = "SHUTDOWN"


class _UiBudget:
    """Track elapsed time even when Tk cannot dispatch a timeout callback."""

    def __init__(self, *, clock=time.monotonic):
        self._clock = clock
        now = clock()
        self._started_at = now
        self.total_deadline = now + UI_TOTAL_TIMEOUT_MS / 1000
        self.phase_window = (_DriverPhase.STARTUP, now + UI_PHASE_TIMEOUT_MS / 1000)
        self.layout_trace = None
        self._layout_failure = None
        self._settings_layout_entered = False
        self._locales_entered = False
        self._layout_elapsed = None
        self._locales_elapsed = None

    @property
    def phase(self):
        return self.phase_window[0]

    def enter(self, phase):
        now = self._clock()
        self.check_layout(now=now)
        if _DriverPhase.SETTINGS_LOCALES in (phase, self.phase):
            raise _CheckFailure(self.phase.value, "UI_LOCALES_PHASE_ORDER", sys._getframe().f_lineno)
        if phase is _DriverPhase.SETTINGS_LAYOUT:
            if self._settings_layout_entered:
                raise _CheckFailure(self.phase.value, "UI_LOCALES_PHASE_ORDER", sys._getframe().f_lineno)
            self._settings_layout_entered = True
        if self.phase is _DriverPhase.SETTINGS_LAYOUT and self._locales_entered:
            self.require_settings_locales()
            self._layout_elapsed = UI_PHASE_TIMEOUT_MS / 1000 - (self.phase_window[1] - now)
        self.phase_window = (phase, now + UI_PHASE_TIMEOUT_MS / 1000)

    # OpenAI-Codex_SourceCode02: pause the parent allocation without changing the session deadline.
    @contextmanager
    def settings_locales(self, *, on_phase_change=None):
        now = self._clock()
        self.check_layout(now=now)
        if self.phase is not _DriverPhase.SETTINGS_LAYOUT or self._locales_entered:
            raise _CheckFailure(self.phase.value, "UI_LOCALES_PHASE_ORDER", sys._getframe().f_lineno)
        self._locales_entered = True
        parent_remaining = self.phase_window[1] - now
        self.phase_window = (_DriverPhase.SETTINGS_LOCALES, now + UI_PHASE_TIMEOUT_MS / 1000)
        if on_phase_change is not None:
            on_phase_change()
        self.check_layout()

        # A body exception keeps the original failure and the child phase for diagnostics.
        yield

        finished = self._clock()
        self.check_layout(now=finished)
        child_elapsed = UI_PHASE_TIMEOUT_MS / 1000 - (self.phase_window[1] - finished)
        self.phase_window = (_DriverPhase.SETTINGS_LAYOUT, finished + parent_remaining)
        if on_phase_change is not None:
            on_phase_change()
        self.check_layout()
        self._locales_elapsed = child_elapsed

    def require_settings_locales(self):
        if self._locales_elapsed is None:
            raise _CheckFailure(self.phase.value, "UI_LOCALES_PHASE_INCOMPLETE", sys._getframe().f_lineno)

    def settings_timings_ms(self):
        now = self._clock()
        self.check_layout(now=now)
        self.require_settings_locales()
        if self._layout_elapsed is None:
            raise _CheckFailure(self.phase.value, "UI_LOCALES_PHASE_INCOMPLETE", sys._getframe().f_lineno)
        layout_ms = int(self._layout_elapsed * 1000)
        locales_ms = int(self._locales_elapsed * 1000)
        total_ms = int((now - self._started_at) * 1000)
        if (not 0 <= layout_ms < UI_PHASE_TIMEOUT_MS or not 0 <= locales_ms < UI_PHASE_TIMEOUT_MS
                or not layout_ms + locales_ms <= total_ms < UI_TOTAL_TIMEOUT_MS):
            raise _CheckFailure(self.phase.value, "UI_SETTINGS_TIMING_INVALID", sys._getframe().f_lineno)
        return layout_ms, locales_ms, total_ms

    def remaining_ms(self):
        deadline = min(self.total_deadline, self.phase_window[1])
        return max(0, ceil((deadline - self._clock()) * 1000))

    def expired(self, now=None):
        now = self._clock() if now is None else now
        phase, phase_deadline = self.phase_window
        if now >= self.total_deadline:
            return _CheckFailure(phase.value, "UI_TOTAL_TIMEOUT", sys._getframe().f_lineno)
        if now >= phase_deadline:
            return _CheckFailure(phase.value, "UI_PHASE_TIMEOUT", sys._getframe().f_lineno)
        return None

    def check(self):
        failure = self.expired()
        if failure is not None:
            raise failure

    def describe_timeout(self, failure, frame, *, remember=False):
        trace = self.layout_trace
        if (trace is None or failure.stage not in (
                _DriverPhase.SETTINGS_LAYOUT.value, _DriverPhase.SETTINGS_LOCALES.value)
                or failure.code not in ("UI_TOTAL_TIMEOUT", "UI_PHASE_TIMEOUT")):
            return failure
        if self._layout_failure is not None:
            return self._layout_failure
        detailed = _layout_timeout_failure(failure, trace.snapshot, frame)
        if remember:
            self._layout_failure = detailed
        return detailed

    def check_layout(self, *, now=None):
        failure = self.expired(now)
        if failure is not None:
            raise self.describe_timeout(failure, sys._getframe(1), remember=True)


# OpenAI-Codex_SourceCode02
_LAYOUT_TIMEOUT_MODULES = {
    "__main__": "APP",
    "verify_app_shell_ui": "APP",
    "verify_shell_common": "COMMON",
    "shadowplayer_worker.app.scope_preview": "SCOPE",
    "shadowplayer_worker.app.desktop_shell": "DESKTOP",
    "shadowplayer_worker.app.desktop_theme": "THEME",
    "shadowplayer_worker.app.display_language_ui": "LANG_UI",
    "shadowplayer_worker.app.display_language": "LANG",
    "shadowplayer_worker.app.navigation_icons": "ICONS",
}


def _layout_timeout_failure(failure, snapshot, frame):
    """Report only the innermost known source line and fixed layout counters."""
    module, line = "COMMON", snapshot.line
    for _ in range(48):
        if frame is None:
            break
        name = frame.f_globals.get("__name__")
        candidate = _LAYOUT_TIMEOUT_MODULES.get(name) if type(name) is str else None
        if candidate is not None and type(frame.f_lineno) is int and 0 < frame.f_lineno <= 1_000_000:
            module, line = candidate, frame.f_lineno
            break
        frame = frame.f_back
    code = (
        f"{failure.code}_{snapshot.step}_{module}_S{snapshot.case}_{snapshot.locale}"
        f"_N{snapshot.configure_count:03d}_D{snapshot.configure_peak:03d}"
    )
    return _CheckFailure(failure.stage, code, line)


_DRIVER_MODULES = {
    "__main__": "verify_app_shell_ui",
    "verify_app_shell_ui": "verify_app_shell_ui",
    "verify_shell_common": "verify_shell_common",
    "tkinter": "tkinter",
    "tkinter.ttk": "ttk",
    "shadowplayer_worker.app.desktop_shell": "desktop_shell",
    "shadowplayer_worker.app.display_language_ui": "display_language_ui",
    "shadowplayer_worker.app.learning_workspace_ui": "learning_workspace_ui",
    "shadowplayer_worker.app.monitor_ui": "monitor_ui",
    "shadowplayer_worker.app.scope_preview": "scope_preview",
    "shadowplayer_worker.app.training_ui": "training_ui",
    "shadowplayer_worker.app.update_ui": "update_ui",
    "shadowplayer_worker.practice.visual_play": "visual_play",
}
_DRIVER_EXCEPTION_KINDS = (
    (AssertionError, "AssertionError"),
    (AttributeError, "AttributeError"),
    (IndexError, "IndexError"),
    (KeyError, "KeyError"),
    (NameError, "NameError"),
    (OSError, "OSError"),
    (RuntimeError, "RuntimeError"),
    (TypeError, "TypeError"),
    (ValueError, "ValueError"),
)


class _DriverFailure(_CheckFailure):
    def __init__(self, error: Exception, phase: _DriverPhase, tcl_error: type[Exception]) -> None:
        origin = error.__traceback__
        leaf = origin
        while leaf is not None and leaf.tb_next is not None:
            leaf = leaf.tb_next
        inner_line = 0 if leaf is None else leaf.tb_lineno
        module_name = None if leaf is None else leaf.tb_frame.f_globals.get("__name__")
        super().__init__("DRIVER", "UNEXPECTED_DRIVER_EXCEPTION", inner_line)
        self.caller_line = 0 if origin is None else origin.tb_lineno
        self.module = _DRIVER_MODULES.get(module_name, "other") if type(module_name) is str else "other"
        self.exception_kind = next(
            (label for kind, label in (*_DRIVER_EXCEPTION_KINDS, (tcl_error, "TclError"))
             if type(error) is kind),
            "other",
        )
        self.phase = phase.value

    def diagnostic_fields(self) -> str:
        return (
            f" module={self.module} exception_kind={self.exception_kind} phase={self.phase}"
            f" caller_line={self.caller_line} inner_line={self.line}"
        )


def _check(condition: bool, stage: str, code: str) -> None:
    if condition is not True:
        raise _CheckFailure(stage, code, sys._getframe(1).f_lineno)


def _last_traceback_line(tb) -> int:
    line = 0
    while tb is not None:
        line = tb.tb_lineno
        tb = tb.tb_next
    return line


# OpenAI-Codex_SourceCode02: encode Home focus evidence in the existing bounded failure marker.
_HOME_FOCUS_TARGETS = {
    "ai_coming_soon_teach": "AI_COMING_SOON_TEACH",  # OpenAI-Codex_SourceCode03
    "ai_open_game_monitor": "AI_OPEN_GAME_MONITOR",
    "MONITOR_SOURCE_PICKER": "MONITOR_SOURCE_PICKER",
    "monitor_auto_follow": "MONITOR_AUTO_FOLLOW",  # OpenAI-Codex_SourceCode03
    "monitor_configure_ai": "MONITOR_CONFIGURE_AI",
    "historical_configure_ai": "HISTORICAL_CONFIGURE_AI",
    "learning_open_teach": "LEARNING_OPEN_TEACH",
}
_HOME_FOCUS_CODES = frozenset(("ACTION_FOCUS_MISMATCH", "ACTION_NOT_REACHED_BY_TAB", "ACTION_CLIPPED"))


def _home_steps_focus_failure(error):
    """Return a fixed Home focus failure, or leave another driver error to its existing handler."""
    stage, code, target = error.stage, error.code, error.target
    if type(stage) is not str or stage != "SHELL_EMPTY_STATE" or type(code) is not str:
        return None

    if code in _HOME_FOCUS_CODES:
        safe_target = _HOME_FOCUS_TARGETS.get(target) if type(target) is str else None
        safe_code = f"{code}_{safe_target}" if safe_target is not None else "HOME_FOCUS_UNCLASSIFIED"
    elif code == "HOME_FOCUS_NOT_RESTORED":
        safe_code = code if type(target) is str and target == "CONTROL" else "HOME_FOCUS_UNCLASSIFIED"
    else:
        return None

    line = _last_traceback_line(error.__traceback__) or sys._getframe().f_lineno
    return _CheckFailure(_DriverPhase.HOME_STEPS.value, safe_code, line)


# OpenAI-Codex_SourceCode03: inspect only the mapped root and its own Win32 wrapper.
class _Win32ShellFrameApi:
    def __init__(self):
        import ctypes as ct

        self._ct = ct
        self._native = native = ct.WinDLL("user32", use_last_error=True)
        native.GetAncestor.argtypes = [ct.c_void_p, ct.c_uint]
        native.GetAncestor.restype = ct.c_void_p
        native.GetWindowThreadProcessId.argtypes = [ct.c_void_p, ct.POINTER(ct.c_uint32)]
        native.GetWindowThreadProcessId.restype = ct.c_uint32
        native.IsWindowVisible.argtypes = [ct.c_void_p]
        native.IsWindowVisible.restype = ct.c_int
        native.GetWindowLongPtrW.argtypes = [ct.c_void_p, ct.c_int]
        native.GetWindowLongPtrW.restype = ct.c_ssize_t
        native.GetWindowTextW.argtypes = [ct.c_void_p, ct.POINTER(ct.c_wchar), ct.c_int]
        native.GetWindowTextW.restype = ct.c_int
        native.GetSystemMenu.argtypes = [ct.c_void_p, ct.c_int]
        native.GetSystemMenu.restype = ct.c_void_p
        native.GetMenuItemCount.argtypes = [ct.c_void_p]
        native.GetMenuItemCount.restype = ct.c_int

    def top_level(self, hwnd):
        return self._native.GetAncestor(hwnd, 2)  # GA_ROOT

    def process_id(self, hwnd):
        pid = self._ct.c_uint32()
        if not self._native.GetWindowThreadProcessId(hwnd, self._ct.byref(pid)):
            return None
        return pid.value

    def is_visible(self, hwnd):
        return bool(self._native.IsWindowVisible(hwnd))

    def style(self, hwnd):
        self._ct.set_last_error(0)
        value = self._native.GetWindowLongPtrW(hwnd, -16)  # GWL_STYLE
        if value == 0 and self._ct.get_last_error() != 0:
            raise OSError("The owned window style is unavailable")
        return value & 0xFFFFFFFF  # The returned style is a 32-bit DWORD.

    def has_title(self, hwnd, expected):
        # Leave room for a character beyond the expected title to reject prefixes.
        buffer = self._ct.create_unicode_buffer(len(expected) + 2)
        length = self._native.GetWindowTextW(hwnd, buffer, len(buffer))
        return length == len(expected) and buffer.value == expected

    # OpenAI-Codex_SourceCode05: query the menu without resetting or opening it.
    def has_system_menu(self, hwnd):
        menu = self._native.GetSystemMenu(hwnd, False)
        return bool(menu) and self._native.GetMenuItemCount(menu) > 0



def _check_win32_shell_frame(root, *, api=None, check_system_menu=False):
    stage = "SETTINGS_LAYOUT"
    _check(root.winfo_toplevel() is root and root.state() == "normal"
           and root.winfo_ismapped() == 1 and root.winfo_viewable() == 1,
           stage, "WIN32_FRAME_NOT_MAPPED")
    try:
        inner = root.winfo_id()
        _check(type(inner) is int and 0 < inner < 1 << 64, stage, "WIN32_FRAME_TK_HANDLE")
        if api is None:
            api = _Win32ShellFrameApi()
        pid = os.getpid()
        _check(api.process_id(inner) == pid, stage, "WIN32_FRAME_TK_OWNER")
        hwnd = api.top_level(inner)
        _check(type(hwnd) is int and 0 < hwnd < 1 << 64, stage, "WIN32_FRAME_HANDLE")
        _check(api.process_id(hwnd) == pid, stage, "WIN32_FRAME_OWNER")
        _check(api.is_visible(hwnd), stage, "WIN32_FRAME_NOT_VISIBLE")
        style = api.style(hwnd)
        _check(style & 0x40000000 == 0, stage, "WIN32_FRAME_IS_CHILD")  # WS_CHILD
        for mask, code in (
            (0x00C00000, "WIN32_FRAME_CAPTION_MISSING"),  # WS_CAPTION
            (0x00040000, "WIN32_FRAME_RESIZE_MISSING"),   # WS_THICKFRAME
            (0x00010000, "WIN32_FRAME_MAXIMIZE_MISSING"),  # WS_MAXIMIZEBOX
            (0x00080000, "WIN32_FRAME_SYSTEM_MENU_MISSING"),  # WS_SYSMENU
        ):
            _check(style & mask == mask, stage, code)
        _check(api.has_title(hwnd, "ShadowPlayer"), stage, "WIN32_FRAME_TITLE_MISMATCH")
        if check_system_menu:
            _check(api.has_system_menu(hwnd), stage, "WIN32_FRAME_SYSTEM_MENU_UNAVAILABLE")
        _check(root.winfo_id() == inner and api.process_id(inner) == pid
               and api.top_level(inner) == hwnd and api.process_id(hwnd) == pid,
               stage, "WIN32_FRAME_IDENTITY_CHANGED")
    except _CheckFailure:
        raise
    except Exception as error:
        raise _CheckFailure(stage, "WIN32_FRAME_QUERY_FAILED",
                            _last_traceback_line(error.__traceback__)) from None


def _emit_failure(stage: str, code: str, line: int, *, driver_failure: _DriverFailure | None = None) -> int:
    context = "" if driver_failure is None else driver_failure.diagnostic_fields()
    print(f"APP_SHELL_UI_FAILED stage={stage} code={code} line={line}{context}",
          file=sys.stderr, flush=True)
    return 1


def _validate_host() -> Path:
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
    return runner_temp


def _widgets(root):
    pending = [root]
    while pending:
        parent = pending.pop()
        children = parent.winfo_children()
        pending.extend(children)
        yield from children


def _buttons(root, label: str, *, mapped: bool = False):
    matches = []
    for widget in _widgets(root):
        if widget.winfo_class() != "TButton":
            continue
        if str(widget.cget("text")) != label:
            continue
        if mapped and widget.winfo_ismapped() != 1:
            continue
        matches.append(widget)
    return matches


def _labels(root, label: str):
    return [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "TLabel" and str(widget.cget("text")) == label
    ]


# OpenAI-Codex_SourceCode05: the content heading keeps the existing title semantics.
def _page_from_title(root, title: str):
    matches = [
        widget for widget in _labels(root, title)
        if str(widget.cget("style")) == "ContentHeading.Title.TLabel"
    ]
    _check(len(matches) == 1, "PAGE_SCOPE", "PAGE_TITLE_NOT_UNIQUE")
    return matches[0].master.master.master


def _action_buttons(root, label: str):
    return [
        widget for widget in _widgets(root)
        if widget.winfo_class() in {"Button", "TButton"}
        and str(widget.cget("text")) == label
    ]


def _scroll_canvas_ancestor(widget, boundary):
    parent = widget.master
    while parent is not None:
        if parent.winfo_class() == "Canvas":
            return parent
        if parent is boundary:
            return None
        parent = parent.master
    return None


def _widget_fully_visible(widget, viewport) -> bool:
    left = widget.winfo_rootx()
    top = widget.winfo_rooty()
    right = left + widget.winfo_width()
    bottom = top + widget.winfo_height()
    parent = widget
    while parent is not None:
        if parent.winfo_ismapped() != 1:
            return False
        parent_left = parent.winfo_rootx()
        parent_top = parent.winfo_rooty()
        parent_right = parent_left + parent.winfo_width()
        parent_bottom = parent_top + parent.winfo_height()
        if (left < parent_left or top < parent_top
                or right > parent_right or bottom > parent_bottom):
            return False
        if parent is viewport:
            return True
        parent = parent.master
    return False


def _scroll_control_into_view(root, viewport, control) -> None:
    root.update_idletasks()
    _check(viewport.winfo_ismapped() == 1,
           "TEACH_VIEWPORT", "SCROLL_VIEWPORT_NOT_MAPPED")
    bounds = viewport.bbox("all")
    _check(bounds is not None and len(bounds) == 4,
           "TEACH_VIEWPORT", "SCROLL_CONTENT_BOUNDS_MISSING")
    viewport_height = viewport.winfo_height()
    _check(viewport_height > 0, "TEACH_VIEWPORT", "SCROLL_VIEWPORT_HAS_NO_HEIGHT")

    target_top = viewport.canvasy(
        control.winfo_rooty() - viewport.winfo_rooty(),
    )
    target_bottom = target_top + control.winfo_height()
    visible_top = viewport.canvasy(0)
    visible_bottom = visible_top + viewport_height
    if target_top < visible_top:
        desired_top = target_top
    elif target_bottom > visible_bottom:
        desired_top = target_bottom - viewport_height
    else:
        desired_top = visible_top

    region_top = bounds[1]
    region_bottom = bounds[3]
    max_top = max(region_top, region_bottom - viewport_height)
    desired_top = max(region_top, min(max_top, desired_top))
    scroll_span = max(1, region_bottom - region_top)
    fraction = (desired_top - region_top) / scroll_span
    viewport.yview_moveto(min(1.0, max(0.0, fraction)))
    root.update_idletasks()
    _check(_widget_fully_visible(control, viewport),
           "TEACH_VIEWPORT", "TEACH_CONTROL_NOT_FULLY_VISIBLE")


def _wait_for_client_geometry(root, width: int, height: int) -> bool:
    stable_polls = 0
    for _ in range(20):
        root.update_idletasks()
        root.update()
        if (root.winfo_width(), root.winfo_height()) == (width, height):
            stable_polls += 1
            if stable_polls == 2:
                return True
        else:
            stable_polls = 0
    return False

def _check_teach_viewport(root, selected_pages) -> None:
    original_geometry = root.geometry()
    original_size = (root.winfo_width(), root.winfo_height())
    original_maxsize = root.maxsize()
    test_maxsize = (max(original_maxsize[0], 1600), max(original_maxsize[1], 900))
    original_page = selected_pages()
    _check(original_page == ("Teach",),
           "TEACH_VIEWPORT", "TEACH_PAGE_NOT_SELECTED")
    initial_page = _page_from_title(root, "Teach · Signal Catch")
    initial_start = _action_buttons(initial_page, "Start Teach")
    _check(len(initial_start) == 1,
           "TEACH_VIEWPORT", "TEACH_CONTROL_NOT_UNIQUE")
    viewport = _scroll_canvas_ancestor(initial_start[0], initial_page)
    _check(viewport is not None,
           "TEACH_VIEWPORT", "TEACH_CONTROLS_NOT_IN_ONE_SCROLL_VIEW")
    original_scroll = viewport.yview()

    try:
        root.maxsize(*test_maxsize)
        for width, height in ((1180, 760), (1600, 900)):
            root.geometry(f"{width}x{height}")
            _check(_wait_for_client_geometry(root, width, height),
                   "TEACH_VIEWPORT", "CLIENT_GEOMETRY_NOT_APPLIED")
            _check(selected_pages() == ("Teach",),
                   "TEACH_VIEWPORT", "TEACH_PAGE_CHANGED_DURING_RESIZE")

            teach_page = _page_from_title(root, "Teach · Signal Catch")
            required_labels = (
                "Start Teach",
                "Stop and clear session",
                "Start supplementary Teach…",
            )
            controls = []
            for label in required_labels:
                matches = _action_buttons(teach_page, label)
                _check(len(matches) == 1,
                       "TEACH_VIEWPORT", "TEACH_CONTROL_NOT_UNIQUE")
                controls.append(matches[0])

            _check(
                str(controls[0].cget("state")) == "normal"
                and str(controls[1].cget("state")) == "normal"
                and str(controls[2].cget("state")) in {"normal", "disabled"},
                "TEACH_VIEWPORT", "TEACH_CONTROLS_NOT_OPERABLE",
            )

            canvases = [
                _scroll_canvas_ancestor(control, teach_page)
                for control in controls
            ]
            _check(all(canvas is not None for canvas in canvases)
                   and canvases[0] is canvases[1] is canvases[2],
                   "TEACH_VIEWPORT", "TEACH_CONTROLS_NOT_IN_ONE_SCROLL_VIEW")
            current_viewport = canvases[0]
            _check(current_viewport is viewport,
                   "TEACH_VIEWPORT", "SCROLL_VIEWPORT_CHANGED")

            game_canvases = [
                widget for widget in _widgets(current_viewport)
                if widget is not current_viewport
                and widget.winfo_class() == "Canvas"
                and widget.winfo_pixels(str(widget.cget("width"))) == 480
                and widget.winfo_pixels(str(widget.cget("height"))) == 300
            ]
            _check(len(game_canvases) == 1,
                   "TEACH_VIEWPORT", "TEACH_GAME_CANVAS_NOT_UNIQUE")
            game_canvas = game_canvases[0]
            _check((game_canvas.winfo_width(), game_canvas.winfo_height()) == (480, 300),
                   "TEACH_VIEWPORT", "TEACH_GAME_CANVAS_SIZE_CHANGED")

            for control in controls:
                _scroll_control_into_view(root, current_viewport, control)
                _check(selected_pages() == ("Teach",),
                       "TEACH_VIEWPORT", "TEACH_PAGE_CHANGED_DURING_SCROLL")

    finally:
        root.maxsize(*test_maxsize)
        root.geometry(original_geometry)
        _wait_for_client_geometry(root, *original_size)
        root.maxsize(*original_maxsize)
        _wait_for_client_geometry(root, *original_size)
        if viewport is not None and original_scroll is not None:
            viewport.yview_moveto(original_scroll[0])
            root.update_idletasks()
            root.update()

    _check((root.winfo_width(), root.winfo_height()) == original_size,
           "TEACH_VIEWPORT", "CLIENT_GEOMETRY_NOT_RESTORED")
    _check(root.maxsize() == original_maxsize,
           "TEACH_VIEWPORT", "WINDOW_MAXSIZE_NOT_RESTORED")
    _check(selected_pages() == original_page == ("Teach",),
           "TEACH_VIEWPORT", "TEACH_PAGE_NOT_RESTORED")
    if viewport is not None and original_scroll is not None:
        restored_scroll = viewport.yview()
        _check(abs(restored_scroll[0] - original_scroll[0]) <= 0.01,
               "TEACH_VIEWPORT", "TEACH_SCROLL_POSITION_NOT_RESTORED")


def _widget_top_left_visible(widget, viewport) -> bool:
    left = widget.winfo_rootx()
    top = widget.winfo_rooty()
    parent = widget
    while parent is not None:
        if parent.winfo_ismapped() != 1:
            return False
        parent_left = parent.winfo_rootx()
        parent_top = parent.winfo_rooty()
        parent_right = parent_left + parent.winfo_width()
        parent_bottom = parent_top + parent.winfo_height()
        if not (parent_left <= left < parent_right
                and parent_top <= top < parent_bottom):
            return False
        if parent is viewport:
            return True
        parent = parent.master
    return False


def _monitor_focus_target_visible(widget, viewport) -> bool:
    if (widget.winfo_width() <= viewport.winfo_width()
            and widget.winfo_height() <= viewport.winfo_height()):
        return _widget_fully_visible(widget, viewport)
    return _widget_top_left_visible(widget, viewport)


def _place_monitor_scroll_edge(root, viewport, bounds, step_x, step_y,
                               right, bottom, stage):
    viewport_width = viewport.winfo_width()
    viewport_height = viewport.winfo_height()
    content_width = bounds[2] - bounds[0]
    content_height = bounds[3] - bounds[1]
    scroll_x = content_width > viewport_width + 1
    scroll_y = content_height > viewport_height + 1
    viewport.xview_moveto(1.0 if right and scroll_x else 0.0)
    viewport.yview_moveto(1.0 if bottom and scroll_y else 0.0)
    root.update_idletasks()
    root.update()

    view_left = viewport.canvasx(0)
    view_top = viewport.canvasy(0)
    if scroll_x:
        actual_edge = view_left + viewport_width if right else view_left
        expected_edge = bounds[2] if right else bounds[0]
        _check(abs(actual_edge - expected_edge) <= step_x + 1,
               stage, "HORIZONTAL_SCROLL_EDGE_NOT_REACHED")
    if scroll_y:
        actual_edge = view_top + viewport_height if bottom else view_top
        expected_edge = bounds[3] if bottom else bounds[1]
        _check(abs(actual_edge - expected_edge) <= step_y + 1,
               stage, "VERTICAL_SCROLL_EDGE_NOT_REACHED")
    return view_left, view_top


def _check_monitor_mouse_strength_controls(root, selected_pages) -> None:
    stage = "MONITOR_MOUSE_STRENGTH"
    _check(selected_pages() == ("Game Monitor",),
           stage, "MONITOR_PAGE_NOT_SELECTED")
    monitor_page = _page_from_title(root, "Game Monitor")
    strength_labels = _labels(monitor_page, "Mouse strength (%)")
    _check(len(strength_labels) == 1,
           stage, "MOUSE_STRENGTH_LABEL_NOT_UNIQUE")
    strength_label = strength_labels[0]
    row = strength_label.master
    _check(strength_label.winfo_viewable() == 1,
           stage, "MOUSE_STRENGTH_LABEL_NOT_VISIBLE")

    legend_labels = _labels(row, "Left -100 · Stop 0 · Right +100")
    _check(len(legend_labels) == 1 and legend_labels[0].winfo_viewable() == 1,
           stage, "MOUSE_STRENGTH_LEGEND_NOT_VISIBLE")
    scales = [widget for widget in _widgets(row) if widget.winfo_class() == "Scale"]
    _check(len(scales) == 1, stage, "MOUSE_STRENGTH_SCALE_NOT_UNIQUE")
    scale = scales[0]
    strength_buttons = _buttons(row, "Record strength")
    _check(len(strength_buttons) == 1,
           stage, "MOUSE_STRENGTH_BUTTON_NOT_UNIQUE")
    button = strength_buttons[0]
    _check(scale.master is row and button.master is row,
           stage, "MOUSE_STRENGTH_CONTROLS_NOT_IN_ONE_ROW")
    _check(scale.winfo_viewable() == 1 and button.winfo_viewable() == 1,
           stage, "MOUSE_STRENGTH_CONTROL_NOT_VISIBLE")
    _check(str(scale.cget("state")) == "disabled",
           stage, "MOUSE_STRENGTH_SCALE_ENABLED_WITHOUT_SCOPE")
    _check(str(button.cget("state")) == "disabled",
           stage, "MOUSE_STRENGTH_BUTTON_ENABLED_WITHOUT_SCOPE")
    _check(float(scale.cget("from")) == -100.0
           and float(scale.cget("to")) == 100.0
           and float(scale.cget("resolution")) == 1.0,
           stage, "MOUSE_STRENGTH_SCALE_RANGE_MISMATCH")
    _check(str(scale.cget("orient")) == "horizontal",
           stage, "MOUSE_STRENGTH_SCALE_ORIENTATION_MISMATCH")
    _check(str(scale.cget("showvalue")).lower() in {"1", "true"},
           stage, "MOUSE_STRENGTH_SCALE_VALUE_HIDDEN")
    strength = scale.get()
    _check(type(strength) is int and strength == 0,
           stage, "MOUSE_STRENGTH_SCALE_NOT_AT_ZERO")


def _check_monitor_mouse_click_button(root, selected_pages) -> None:
    stage = "MONITOR_MOUSE_CLICK"
    _check(selected_pages() == ("Game Monitor",),
           stage, "MONITOR_PAGE_NOT_SELECTED")
    monitor_page = _page_from_title(root, "Game Monitor")

    def displayed_button_text(widget):
        if widget.winfo_class() != "TButton":
            return None
        variable_name = str(widget.cget("textvariable"))
        if variable_name:
            return str(root.getvar(variable_name))
        return str(widget.cget("text"))

    record_matches = [
        widget for widget in _widgets(monitor_page)
        if widget.winfo_class() == "TButton"
        and displayed_button_text(widget) == "Record next preview click"
    ]
    _check(len(record_matches) == 1,
           stage, "PREVIEW_CLICK_BUTTON_NOT_UNIQUE")
    button = record_matches[0]
    _check(button.winfo_viewable() == 1,
           stage, "PREVIEW_CLICK_BUTTON_NOT_VISIBLE")
    viewport = _scroll_canvas_ancestor(button, root)
    _check(viewport is not None,
           stage, "PREVIEW_CLICK_SCROLL_VIEWPORT_NOT_FOUND")
    original_xview = viewport.xview()
    original_yview = viewport.yview()
    try:
        root.update_idletasks()
        if not _widget_fully_visible(button, viewport):
            bounds = viewport.bbox("all")
            _check(bounds is not None and len(bounds) == 4,
                   stage, "PREVIEW_CLICK_SCROLL_BOUNDS_MISSING")
            viewport_width = viewport.winfo_width()
            viewport_height = viewport.winfo_height()
            _check(viewport_width > 0 and viewport_height > 0,
                   stage, "PREVIEW_CLICK_SCROLL_VIEWPORT_EMPTY")
            target_left = viewport.canvasx(
                button.winfo_rootx() - viewport.winfo_rootx(),
            )
            target_top = viewport.canvasy(
                button.winfo_rooty() - viewport.winfo_rooty(),
            )
            target_right = target_left + button.winfo_width()
            target_bottom = target_top + button.winfo_height()
            axes = (
                (target_left, target_right, viewport.canvasx(0), viewport_width,
                 bounds[0], bounds[2], viewport.xview_moveto),
                (target_top, target_bottom, viewport.canvasy(0), viewport_height,
                 bounds[1], bounds[3], viewport.yview_moveto),
            )
            for start, end, visible_start, visible_size, region_start, region_end, move in axes:
                if visible_start <= start and end <= visible_start + visible_size:
                    continue
                first_fit = max(region_start, end - visible_size)
                last_fit = min(start, region_end - visible_size)
                if first_fit > last_fit or region_end <= region_start:
                    continue
                # Leave room on both sides for Monitor's 24-pixel scroll snapping.
                # OpenAI-Codex_SourceCode05
                desired = (first_fit + last_fit) / 2
                move((desired - region_start) / (region_end - region_start))
            root.update_idletasks()
        _check(button.winfo_viewable() == 1
               and _widget_fully_visible(button, viewport),
               stage, "PREVIEW_CLICK_BUTTON_NOT_VISIBLE_AFTER_SCROLL")
        _check(str(button.cget("state")) == "disabled",
               stage, "PREVIEW_CLICK_BUTTON_ENABLED_WITHOUT_MOUSE_SCOPE")
        cancel_matches = [
            widget for widget in _widgets(monitor_page)
            if widget.winfo_class() == "TButton"
            and displayed_button_text(widget) == "Cancel preview click"
        ]
        _check(not cancel_matches,
               stage, "PREVIEW_CLICK_BUTTON_ARMED_WITHOUT_MOUSE_SCOPE")
    finally:
        viewport.xview_moveto(original_xview[0])
        viewport.yview_moveto(original_yview[0])
        root.update_idletasks()
    restored_xview = viewport.xview()
    restored_yview = viewport.yview()
    _check(abs(restored_xview[0] - original_xview[0]) <= 0.01
           and abs(restored_yview[0] - original_yview[0]) <= 0.01,
           stage, "PREVIEW_CLICK_SCROLL_POSITION_NOT_RESTORED")


def _check_monitor_keyboard_focus(root, selected_pages, state) -> None:
    stage = "MONITOR_KEYBOARD_FOCUS"
    original_geometry = root.geometry()
    original_size = (root.winfo_width(), root.winfo_height())
    original_maxsize = root.maxsize()
    original_page = selected_pages()
    _check(original_page == ("Game Monitor",),
           stage, "MONITOR_PAGE_NOT_SELECTED")

    monitor_page = _page_from_title(root, "Game Monitor")
    confirmed_labels = _labels(monitor_page, "Confirmed label")
    _check(len(confirmed_labels) == 1,
           stage, "CONFIRMED_LABEL_NOT_UNIQUE")
    record_row = confirmed_labels[0].master
    entry_matches = [
        widget for widget in _widgets(record_row)
        if widget.master is record_row and widget.winfo_class() == "TEntry"
    ]
    _check(len(entry_matches) == 1,
           stage, "CONFIRMED_LABEL_ENTRY_NOT_UNIQUE")
    entry = entry_matches[0]

    record_matches = _action_buttons(record_row, "Record shown example")
    focus_matches = _action_buttons(record_row, "Focus preview")
    _check(len(record_matches) == 1 and len(focus_matches) == 1,
           stage, "KEYBOARD_RECORD_CONTROLS_NOT_UNIQUE")
    record_button = record_matches[0]
    focus_button = focus_matches[0]

    preview_matches = []
    for widget in _widgets(monitor_page):
        if widget.winfo_class() != "Canvas":
            continue
        try:
            requested_width = int(str(widget.cget("width")))
            requested_height = int(str(widget.cget("height")))
            takes_focus = str(widget.cget("takefocus")).strip().lower() in {"1", "true"}
        except (TypeError, ValueError):
            continue
        if (requested_width, requested_height) == (720, 420) and takes_focus:
            preview_matches.append(widget)
    _check(len(preview_matches) == 1,
           stage, "FOCUS_PREVIEW_CANVAS_NOT_UNIQUE")
    preview_canvas = preview_matches[0]

    viewport = _scroll_canvas_ancestor(entry, root)
    _check(viewport is not None
           and _scroll_canvas_ancestor(preview_canvas, root) is viewport,
           stage, "MONITOR_CONTROLS_NOT_IN_ONE_SCROLL_VIEW")
    root.update_idletasks()
    _check(viewport.winfo_ismapped() == 1,
           stage, "MONITOR_SCROLL_VIEW_NOT_MAPPED")
    original_x = viewport.xview()
    original_y = viewport.yview()
    initial_entry_text = entry.get()

    focus_script = preview_canvas.bind("<FocusIn>")
    _check(isinstance(focus_script, str) and focus_script.count("if {") >= 2,
           stage, "PREVIEW_FOCUS_HANDLER_REPLACED")
    _check(bool(preview_canvas.bind("<FocusOut>")),
           stage, "PREVIEW_FOCUS_OUT_HANDLER_MISSING")

    test_maxsize = (max(original_maxsize[0], 1600),
                    max(original_maxsize[1], 900))
    focus_out_failed = False
    active_focus_target = None
    try:
        root.maxsize(*test_maxsize)
        for width, height in ((1180, 760), (1600, 900)):
            root.geometry(f"{width}x{height}")
            _check(_wait_for_client_geometry(root, width, height),
                   stage, "CLIENT_GEOMETRY_NOT_APPLIED")
            root.update_idletasks()
            _check(selected_pages() == ("Game Monitor",),
                   stage, "MONITOR_PAGE_CHANGED_DURING_RESIZE")
            _check(entry.winfo_ismapped() == 1 and preview_canvas.winfo_ismapped() == 1,
                   stage, "FOCUS_TARGET_NOT_MAPPED")
            _check(str(record_button.cget("state")) == "disabled"
                   and str(focus_button.cget("state")) == "disabled",
                   stage, "UNAUTHORIZED_KEYBOARD_CONTROL_ENABLED")

            bounds = viewport.bbox("all")
            _check(bounds is not None and len(bounds) == 4,
                   stage, "MONITOR_SCROLL_CONTENT_BOUNDS_MISSING")
            viewport_width = viewport.winfo_width()
            viewport_height = viewport.winfo_height()
            content_width = bounds[2] - bounds[0]
            content_height = bounds[3] - bounds[1]
            _check(viewport_width > 0 and viewport_height > 0,
                   stage, "MONITOR_SCROLL_VIEW_HAS_NO_SIZE")
            _check(content_height > viewport_height + 1,
                   stage, "MONITOR_VERTICAL_SCROLL_NOT_AVAILABLE")
            try:
                step_x = viewport.winfo_pixels(str(viewport.cget("xscrollincrement")))
                step_y = viewport.winfo_pixels(str(viewport.cget("yscrollincrement")))
            except (TypeError, ValueError):
                step_x = 0
                step_y = 0
            _check(step_x > 0 and step_y > 0,
                   stage, "MONITOR_SCROLL_INCREMENT_UNAVAILABLE")

            horizontal_scrollable = content_width > viewport_width + 1
            vertical_scrollable = content_height > viewport_height + 1
            right_edges = (False, True) if horizontal_scrollable else (False,)
            bottom_edges = (False, True) if vertical_scrollable else (False,)

            for target, target_name in (
                (entry, "ENTRY"),
                (preview_canvas, "PREVIEW"),
            ):
                blocked_origin = None
                for right in right_edges:
                    for bottom in bottom_edges:
                        origin = _place_monitor_scroll_edge(
                            root, viewport, bounds, step_x, step_y,
                            right, bottom, stage,
                        )
                        if not _monitor_focus_target_visible(target, viewport):
                            blocked_origin = origin
                            break
                    if blocked_origin is not None:
                        break
                _check(blocked_origin is not None,
                       stage, f"{target_name}_NOT_OCCLUDED_AT_ANY_EDGE")

                try:
                    active_focus_target = target
                    target.event_generate("<FocusIn>", when="now")
                    root.update_idletasks()
                    root.update()
                    _check(state["failure"] is None,
                           stage, "FOCUS_IN_CALLBACK_ERROR")
                    _check(selected_pages() == ("Game Monitor",),
                           stage, "MONITOR_PAGE_CHANGED_DURING_FOCUS")
                    _check(str(record_button.cget("state")) == "disabled"
                           and str(focus_button.cget("state")) == "disabled",
                           stage, "FOCUS_CHANGED_AUTHORIZATION_STATE")
                    _check(entry.get() == initial_entry_text,
                           stage, "FOCUS_CHANGED_CONFIRMED_LABEL")
                    if target_name == "ENTRY":
                        _check(_widget_fully_visible(entry, viewport),
                               stage, "FOCUSED_ENTRY_NOT_FULLY_VISIBLE")
                    elif (preview_canvas.winfo_width() <= viewport.winfo_width()
                          and preview_canvas.winfo_height() <= viewport.winfo_height()):
                        _check(_widget_fully_visible(preview_canvas, viewport),
                               stage, "FOCUSED_PREVIEW_NOT_FULLY_VISIBLE")
                    else:
                        _check(_widget_top_left_visible(preview_canvas, viewport),
                               stage, "FOCUSED_PREVIEW_ORIGIN_NOT_VISIBLE")

                    focused_origin = (viewport.canvasx(0), viewport.canvasy(0))
                    _check(max(abs(focused_origin[0] - blocked_origin[0]),
                               abs(focused_origin[1] - blocked_origin[1])) >= 1,
                           stage, "FOCUS_DID_NOT_MOVE_OCCLUDED_TARGET")
                    stable_origin = focused_origin
                    target.event_generate("<FocusIn>", when="now")
                    root.update_idletasks()
                    root.update()
                    _check(state["failure"] is None,
                           stage, "REPEATED_FOCUS_CALLBACK_ERROR")
                    repeated_origin = (viewport.canvasx(0), viewport.canvasy(0))
                    _check(max(abs(stable_origin[0] - repeated_origin[0]),
                               abs(stable_origin[1] - repeated_origin[1])) <= 1,
                           stage, "REPEATED_FOCUS_MOVED_VISIBLE_TARGET")
                finally:
                    try:
                        target.event_generate("<FocusOut>", when="now")
                        root.update_idletasks()
                        root.update()
                    except Exception:
                        focus_out_failed = True
                    if state["failure"] is not None:
                        focus_out_failed = True
                    active_focus_target = None

                _check(state["failure"] is None,
                       stage, "FOCUS_OUT_CALLBACK_ERROR")
    finally:
        if active_focus_target is not None:
            try:
                if active_focus_target.winfo_exists():
                    active_focus_target.event_generate("<FocusOut>", when="now")
                root.update_idletasks()
                root.update()
            except Exception:
                focus_out_failed = True
        root.maxsize(*test_maxsize)
        root.geometry(original_geometry)
        _wait_for_client_geometry(root, *original_size)
        root.maxsize(*original_maxsize)
        _wait_for_client_geometry(root, *original_size)
        viewport.xview_moveto(original_x[0])
        viewport.yview_moveto(original_y[0])
        root.update_idletasks()
        root.update()

    _check(not focus_out_failed, stage, "SYNTHETIC_FOCUS_OUT_FAILED")
    _check((root.winfo_width(), root.winfo_height()) == original_size,
           stage, "CLIENT_GEOMETRY_NOT_RESTORED")
    _check(root.maxsize() == original_maxsize,
           stage, "WINDOW_MAXSIZE_NOT_RESTORED")
    _check(selected_pages() == original_page == ("Game Monitor",),
           stage, "MONITOR_PAGE_NOT_RESTORED")
    _check(entry.get() == initial_entry_text,
           stage, "CONFIRMED_LABEL_NOT_RESTORED")
    restored_x = viewport.xview()
    restored_y = viewport.yview()
    _check(abs(restored_x[0] - original_x[0]) <= 0.01
           and abs(restored_y[0] - original_y[0]) <= 0.01,
           stage, "MONITOR_SCROLL_POSITION_NOT_RESTORED")
    _check(str(record_button.cget("state")) == "disabled"
           and str(focus_button.cget("state")) == "disabled",
           stage, "UNAUTHORIZED_KEYBOARD_CONTROL_ENABLED")


# OpenAI-Codex_SourceCode04


def _grid_child(parent, widget_class: str, row: int, column: int):
    matches = []
    for widget in parent.winfo_children():
        if widget.winfo_class() != widget_class:
            continue
        info = widget.grid_info()
        try:
            child_row = int(info.get("row", -1))
            child_column = int(info.get("column", -1))
        except (TypeError, ValueError):
            continue
        if child_row == row and child_column == column:
            matches.append(widget)
    return matches


def _widget_values(widget):
    value = widget.cget("values")
    if isinstance(value, (tuple, list)):
        return tuple(str(item) for item in value)
    try:
        return tuple(widget.tk.splitlist(value))
    except Exception:
        return ()


# OpenAI-Codex_SourceCode03: verify defaults independently of the deferred dialog.
def _check_provider_default_contract(ai_assist):
    labels = ai_assist.PROVIDER_LABELS
    for label in EXPECTED_PROVIDER_LABELS:
        providers = [provider for provider, value in labels.items() if value == label]
        _check(len(providers) == 1, "PROVIDER_DEFAULTS", "PROVIDER_LABEL_NOT_UNIQUE")
        provider = providers[0]
        mode, _ = ai_assist.provider_defaults(provider)
        _check(mode == ("local" if label == "Ollama local" else "cloud"),
               "PROVIDER_DEFAULTS", "PROVIDER_CONNECTION_MODE_MISMATCH")
        model = ai_assist.default_model_selection(provider)
        if label == "OpenRouter":
            display = ai_assist.model_selection_display(provider, model)
            _check(model == "openrouter/free" and display == "Any Free model"
                   and ai_assist.model_selection_value(provider, display) == model,
                   "PROVIDER_DEFAULTS", "OPENROUTER_FREE_MODEL_ID_MISMATCH")
        else:
            _check(model == "", "PROVIDER_DEFAULTS", "UNSELECTED_PROVIDER_HAS_MODEL")


def _check_ai_coming_soon_navigation(root, navigation, state, patch):
    from shadowplayer_worker.practice.visual_play import EmbeddedPlayController
    from verify_shell_common import (
        SELECTED_STYLE, check_ai_coming_soon, check_no_ai_controls, open_navigation, reveal,
    )

    def dialogs():
        return {item for item in root.winfo_children() if item.winfo_toplevel() is item}

    def selected(label):
        return tuple(name for name, item in navigation.items()
                     if str(item.cget("style")) == SELECTED_STYLE) == (label,)

    _check(selected("AI assist"), "AI_ASSIST", "AI_PAGE_NOT_SELECTED")
    action = check_ai_coming_soon(root)
    before = dialogs()
    _check(not state["blocked_calls"] and state["config_dialog_destroyed"] is False,
           "AI_ASSIST", "AI_SIDE_EFFECT_BEFORE_NAVIGATION")
    with patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start:
        action.invoke()
        root.update()
        _check(start.call_count == 0, "AI_ASSIST", "TEACH_STARTED_AUTOMATICALLY")
    _check(selected("Teach") and dialogs() == before and state["failure"] is None
           and not state["blocked_calls"], "AI_ASSIST", "TEACH_NAVIGATION_FAILED")
    check_no_ai_controls(root)
    open_navigation(root, navigation["AI assist"])
    reveal(root, navigation["AI assist"])
    navigation["AI assist"].invoke()
    root.update()
    _check(selected("AI assist") and dialogs() == before and state["failure"] is None
           and not state["blocked_calls"], "AI_ASSIST", "AI_RETURN_FAILED")
    check_ai_coming_soon(root)
    state["ai_coming_soon_checked"] = True


def _check_ai_coming_soon_completed(state):
    _check(state.get("ai_coming_soon_checked") is True,
           "AI_ASSIST", "AI_COMING_SOON_NOT_CHECKED")
    _check(state.get("provider_defaults_checked") is True,
           "PROVIDER_DEFAULTS", "PROVIDER_DEFAULTS_NOT_CHECKED")


def _check_provider_dialog(
    root, state, ai_assist, scope_preview, ollama_local, tk, patch,
):
    dialogs = [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "Toplevel"
        and str(widget.title()) == "Configure AI provider"
    ]
    _check(len(dialogs) == 1, "PROVIDER_DIALOG", "CONFIGURE_DIALOG_NOT_UNIQUE")
    dialog = dialogs[0]

    def remember_dialog_destroy(event) -> None:
        if event.widget is dialog:
            state["config_dialog_destroyed"] = True

    dialog.bind("<Destroy>", remember_dialog_destroy, add="+")
    provider_labels = _labels(dialog, "Provider")
    model_labels = _labels(dialog, "Model")
    _check(len(provider_labels) == 1 and len(model_labels) == 1,
           "PROVIDER_DIALOG", "CONFIGURATION_LABELS_NOT_UNIQUE")
    panel = provider_labels[0].master
    _check(model_labels[0].master is panel,
           "PROVIDER_DIALOG", "MODEL_FIELD_PANEL_MISMATCH")
    provider_boxes = _grid_child(panel, "TCombobox", 1, 1)
    mode_boxes = _grid_child(panel, "TCombobox", 2, 1)
    model_panels = _grid_child(panel, "TFrame", 5, 1)
    _check(len(provider_boxes) == 1 and len(mode_boxes) == 1 and len(model_panels) == 1,
           "PROVIDER_DIALOG", "PROVIDER_FIELDS_NOT_UNIQUE")
    provider_box = provider_boxes[0]
    mode_box = mode_boxes[0]
    model_panel = model_panels[0]
    model_boxes = _grid_child(model_panel, "TCombobox", 0, 0)
    local_model_boxes = _grid_child(model_panel, "TCombobox", 3, 0)
    _check(len(model_boxes) == 1 and len(local_model_boxes) == 1,
           "PROVIDER_DIALOG", "MODEL_FIELDS_NOT_UNIQUE")
    model_box = model_boxes[0]
    local_model_box = local_model_boxes[0]
    local_status_labels = _grid_child(model_panel, "TLabel", 2, 0)
    _check(len(local_status_labels) == 1,
           "PROVIDER_DIALOG", "LOCAL_MODEL_STATUS_NOT_UNIQUE")
    local_status_variable = str(local_status_labels[0].cget("textvariable"))
    _check(bool(local_status_variable),
           "PROVIDER_DIALOG", "LOCAL_MODEL_STATUS_VARIABLE_MISSING")

    provider_values = _widget_values(provider_box)
    _check(all(label in provider_values for label in EXPECTED_PROVIDER_LABELS),
           "PROVIDER_DEFAULTS", "EXPECTED_PROVIDER_NOT_AVAILABLE")
    for label in EXPECTED_PROVIDER_LABELS:
        provider_box.set(label)
        dialog.update_idletasks()
        _check(str(provider_box.get()) == label,
               "PROVIDER_DEFAULTS", "PROVIDER_SELECTION_NOT_APPLIED")
        expected_mode = "local" if label == "Ollama local" else "cloud"
        _check(str(mode_box.get()) == expected_mode,
               "PROVIDER_DEFAULTS", "PROVIDER_CONNECTION_MODE_MISMATCH")
        if label == "OpenRouter":
            values = _widget_values(model_box)
            _check("Any Free model" in values and str(model_box.get()) == "Any Free model",
                   "PROVIDER_DEFAULTS", "OPENROUTER_FREE_MODEL_NOT_DISPLAYED")
            _check(
                ai_assist.model_selection_value("openrouter", str(model_box.get()))
                == "openrouter/free",
                "PROVIDER_DEFAULTS", "OPENROUTER_FREE_MODEL_ID_MISMATCH",
            )
        else:
            _check(str(model_box.get()) == "",
                   "PROVIDER_DEFAULTS", "UNSELECTED_PROVIDER_HAS_MODEL")
        if label == "Ollama local":
            _check(str(mode_box.get()) == "local",
                   "PROVIDER_DEFAULTS", "OLLAMA_LOCAL_MODE_MISMATCH")
            _check(str(local_model_box.cget("state")) == "disabled"
                   and not _widget_values(local_model_box),
                   "PROVIDER_DEFAULTS", "OLLAMA_LOCAL_MODEL_LIST_NOT_EMPTY_DISABLED")

    provider_box.set("Ollama local")
    dialog.update_idletasks()
    provider_before = str(provider_box.get())
    mode_before = str(mode_box.get())
    model_before = str(model_box.get())
    local_choice_before = str(local_model_box.get())
    list_buttons = _buttons(dialog, "List installed local models", mapped=True)
    _check(len(list_buttons) == 1 and str(list_buttons[0].cget("state")) == "normal",
           "PROVIDER_DIALOG", "LOCAL_MODEL_LIST_BUTTON_NOT_AVAILABLE")
    expected_diagnostic = (
        "The local connection failed during model verification. No chat request was sent."
    )
    raw_error_sentinel = "SYNTHETIC_RAW_LOCAL_FAILURE_DETAIL"
    local_calls = []

    class _SyntheticLocalVerificationFailure:
        def __init__(self):
            local_calls.append(("constructed",))

        def list_models(self, endpoint, *, is_current):
            local_calls.append(("list_models", endpoint, callable(is_current), is_current()))
            raise ollama_local.OllamaLocalError(
                raw_error_sentinel,
                code=ollama_local.OllamaLocalErrorCode.METADATA_UNAVAILABLE,
                diagnostic_reason=ollama_local.OllamaLocalDiagnosticReason.CONNECTION_FAILED,
            )

        def __getattr__(self, name):
            local_calls.append(("unexpected", name))
            raise AssertionError("Unexpected local model client operation")

    local_patch = patch.object(
        scope_preview, "OllamaLocalClient", _SyntheticLocalVerificationFailure,
    )
    completed = tk.BooleanVar(master=root, value=False)
    deadline = time.monotonic() + 5.0
    pending_poll = deadline_timer = None
    matched = False

    def wait_for_local_diagnostic():
        nonlocal pending_poll, matched
        pending_poll = None
        if state["failure"] is not None or time.monotonic() >= deadline:
            completed.set(True)
            return
        matched = str(root.getvar(local_status_variable)) == expected_diagnostic
        if matched:
            completed.set(True)
        else:
            pending_poll = root.after(10, wait_for_local_diagnostic)

    try:
        local_patch.start()
        deadline_timer = root.after(5000, lambda: completed.set(True))
        list_buttons[0].invoke()
        if not completed.get():
            pending_poll = root.after(0, wait_for_local_diagnostic)
            root.wait_variable(completed)
    finally:
        local_patch.stop()
        for timer in (pending_poll, deadline_timer):
            if timer is not None:
                root.after_cancel(timer)
    root.update_idletasks()
    _check(state["failure"] is None,
           "PROVIDER_DIALOG", "LOCAL_MODEL_FAILURE_CALLBACK_ERROR")
    _check(matched, "PROVIDER_DIALOG", "LOCAL_MODEL_FAILURE_DIAGNOSTIC_TIMEOUT")
    local_diagnostic = str(root.getvar(local_status_variable))
    _check(local_diagnostic == expected_diagnostic and raw_error_sentinel not in local_diagnostic,
           "PROVIDER_DIALOG", "LOCAL_MODEL_FAILURE_DIAGNOSTIC_UNSAFE")
    expected_endpoint = ai_assist.provider_defaults("ollama_local")[1]
    _check(
        len(local_calls) == 2
        and local_calls[0] == ("constructed",)
        and local_calls[1][0] == "list_models"
        and local_calls[1][1] == expected_endpoint
        and local_calls[1][2] is True
        and local_calls[1][3] is True,
        "PROVIDER_DIALOG", "LOCAL_MODEL_FAILURE_FAKE_CALL_MISMATCH",
    )
    use_buttons = _buttons(dialog, "Use selected local model", mapped=True)
    _check(
        str(provider_box.get()) == provider_before == "Ollama local"
        and str(mode_box.get()) == mode_before == "local"
        and str(model_box.get()) == model_before
        and str(local_model_box.get()) == local_choice_before
        and str(local_model_box.cget("state")) == "disabled"
        and not _widget_values(local_model_box)
        and len(use_buttons) == 1
        and str(use_buttons[0].cget("state")) == "disabled"
        and dialog.winfo_exists() == 1,
        "PROVIDER_DIALOG", "LOCAL_MODEL_FAILURE_CHANGED_CONFIGURATION",
    )

    close_command = dialog.protocol("WM_DELETE_WINDOW")
    _check(isinstance(close_command, str) and bool(close_command),
           "PROVIDER_DIALOG", "DIALOG_CLOSE_PROTOCOL_MISSING")
    dialog.tk.call(close_command)
    _check(state["config_dialog_destroyed"] is True,
           "PROVIDER_DIALOG", "DIALOG_DID_NOT_CLOSE_THROUGH_PROTOCOL")
    state["provider_defaults_checked"] = True


def _record_callback_error(result: dict, exc_type, exc_value, tb) -> None:
    if result["failure"] is None:
        result["failure"] = _CheckFailure(
            "CALLBACK", "TK_CALLBACK_EXCEPTION", _last_traceback_line(tb),
        )


def _remember_failure(result: dict, failure: _CheckFailure) -> None:
    if result["failure"] is None:
        result["failure"] = failure


def _verify_native_practice_capture(tk, scope_preview, practice_host, practice_target) -> None:
    import secrets
    import subprocess

    stage = "NATIVE_CAPTURE"
    host = None
    overlay = None
    images = []
    stop_requested = False
    process_exited = False
    capture_attempts = []

    def own(image):
        if callable(getattr(image, "close", None)):
            images.append(image)
        return image

    def emit_capture_diagnostics(probe_print_paths: bool = False) -> None:
        if not capture_attempts:
            return
        try:
            attempt_summary = ",".join(
                f"{attempt['label']}={attempt['status']}"
                for attempt in capture_attempts
            )
            if len(capture_attempts) < 2:
                attempt_summary += ",masked=not-reached"
            frame_summary = []
            for attempt in capture_attempts:
                frame = attempt["image"]
                if not isinstance(frame, type(expected_frame)):
                    continue
                width, height = frame.size
                mode = "RGB" if frame.mode == "RGB" else "other"
                all_black = (
                    frame.getextrema() == ((0, 0), (0, 0), (0, 0))
                    if mode == "RGB" else None
                )
                black_text = (
                    "true" if all_black is True
                    else "false" if all_black is False
                    else "not-applicable"
                )
                frame_summary.append(
                    f"{attempt['label']}={width}x{height}:{mode}:all-black={black_text}"
                )
            variant_summary = ""
            baseline = capture_attempts[0]
            baseline_image = baseline["image"]
            if (
                probe_print_paths
                and len(capture_attempts) == 1
                and baseline["label"] == "baseline"
                and baseline["status"] == "returned"
                and isinstance(baseline_image, type(expected_frame))
                and baseline_image.mode == "RGB"
                and baseline_image.getextrema() == ((0, 0), (0, 0), (0, 0))
            ):
                import ctypes as ct
                from ctypes import wintypes as wt

                def identity_is_current() -> bool:
                    try:
                        current = api.identify(handle)
                        return (
                            current is not None
                            and current.handle == handle
                            and current.pid == pid
                            and current.title == practice_host.PRACTICE_WINDOW_TITLE
                            and current.kind == practice_host.PRACTICE_WINDOW_CLASS
                            and current.size == target.size
                            and scope_preview.target_identity_matches(
                                api, target, current,
                            ) is True
                        )
                    except Exception:
                        return False

                def skipped_path(path: str) -> str:
                    return (
                        f"{path}=skipped:dispatch=not-called:"
                        "flush=not-called:calls=none"
                    )

                def probe_path(path: str) -> tuple[str, bool]:
                    facts = {
                        "calls": 0,
                        "dispatch": "not-called",
                        "flush_calls": 0,
                        "flush": "not-called",
                    }
                    if not identity_is_current():
                        return skipped_path(path), True
                    try:
                        original_print = api.PrintWindow
                        original_flush = api.GdiFlush
                        if path == "wmprintclient":
                            user32 = ct.WinDLL("user32", use_last_error=True)
                            send_printclient = user32.SendMessageTimeoutW
                            send_printclient.restype = ct.c_ssize_t
                            send_printclient.argtypes = (
                                wt.HWND, wt.UINT, ct.c_size_t, ct.c_ssize_t,
                                wt.UINT, wt.UINT, ct.POINTER(ct.c_size_t),
                            )
                    except Exception:
                        return (
                            f"{path}=error:dispatch=error:"
                            "flush=not-called:calls=none",
                            True,
                        )

                    def native_handle(value):
                        if type(value) is int:
                            return value
                        candidate = getattr(value, "value", None)
                        return candidate if type(candidate) is int else None

                    def diagnostic_print(hwnd, hdc, flags):
                        facts["calls"] += 1
                        if (
                            facts["calls"] != 1
                            or native_handle(hwnd) != handle
                            or native_handle(hdc) is None
                            or native_handle(hdc) <= 0
                            or flags != 3
                        ):
                            facts["dispatch"] = "error"
                            return False
                        try:
                            if path == "flags1":
                                result = original_print(hwnd, hdc, 1)
                            else:
                                message_result = ct.c_size_t()
                                result = send_printclient(
                                    native_handle(hwnd), 0x0318,
                                    native_handle(hdc), 0x0004,
                                    0x0002, 500, ct.byref(message_result),
                                )
                            facts["dispatch"] = "ok" if bool(result) else "failed"
                            return bool(result)
                        except Exception:
                            facts["dispatch"] = "error"
                            return False

                    def diagnostic_flush():
                        facts["flush_calls"] += 1
                        try:
                            result = original_flush()
                        except Exception:
                            facts["flush"] = "error"
                            return False
                        facts["flush"] = "ok" if bool(result) else "failed"
                        return result

                    frame = None
                    status = "error"
                    restored = True
                    try:
                        api.PrintWindow = diagnostic_print
                        api.GdiFlush = diagnostic_flush
                        frame = scope_preview.capture_masked_monitor_snapshot(
                            api, target, source_rect, (),
                        )
                        if not identity_is_current():
                            status = "skipped"
                        elif (
                            facts["calls"] != 1
                            or facts["dispatch"] != "ok"
                            or facts["flush_calls"] != 1
                            or facts["flush"] != "ok"
                            or not isinstance(frame, type(expected_frame))
                            or frame.size != expected.size
                            or frame.mode != "RGB"
                        ):
                            status = "error"
                        elif frame.getextrema() == ((0, 0), (0, 0), (0, 0)):
                            status = "black"
                        elif frame.tobytes() == expected.tobytes():
                            status = "match"
                        else:
                            status = "different"
                    except Exception:
                        status = "skipped" if not identity_is_current() else "error"
                    finally:
                        try:
                            api.PrintWindow = original_print
                        except Exception:
                            restored = False
                        try:
                            api.GdiFlush = original_flush
                        except Exception:
                            restored = False
                        if frame is not None:
                            try:
                                close = getattr(frame, "close", None)
                                if callable(close):
                                    close()
                            except Exception:
                                status = "error"
                    if not restored:
                        status = "error"
                    calls = (
                        "none" if facts["calls"] == 0
                        else "one" if facts["calls"] == 1
                        else "multiple"
                    )
                    return (
                        f"{path}={status}:dispatch={facts['dispatch']}:"
                        f"flush={facts['flush']}:calls={calls}",
                        restored,
                    )

                try:
                    flags1_result, restored = probe_path("flags1")
                    wm_result = (
                        probe_path("wmprintclient")[0]
                        if restored else skipped_path("wmprintclient")
                    )
                    variant_summary = f" variants={flags1_result},{wm_result}"
                except Exception:
                    variant_summary = (
                        " variants=flags1=error:dispatch=error:flush=not-called:calls=none,"
                        "wmprintclient=error:dispatch=error:flush=not-called:calls=none"
                    )
            print(
                "APP_SHELL_UI_CAPTURE_DIAGNOSTIC "
                f"attempts={attempt_summary} "
                f"frames={','.join(frame_summary) if frame_summary else 'none'}"
                f"{variant_summary}",
                file=sys.stderr,
            )
        except Exception:
            return

    try:
        _check(__name__ == "__main__", stage, "DIRECT_HOSTED_INVOCATION_REQUIRED")
        api = scope_preview.Windows()
        try:
            host = practice_host.PracticeHost.launch(
                secrets.token_hex(16), "dry", 0, api=api,
            )
        except Exception as error:
            try:
                host_error_code = getattr(error, "code", "unknown")
            except Exception:
                host_error_code = "unknown"
            failure_code = (
                PRACTICE_HOST_ERROR_MARKERS.get(
                    host_error_code, PRACTICE_HOST_UNKNOWN_MARKER,
                )
                if type(host_error_code) is str
                else PRACTICE_HOST_UNKNOWN_MARKER
            )
            raise _CheckFailure(
                stage, failure_code,
                _last_traceback_line(error.__traceback__),
            ) from None

        handle, pid = host.hwnd, host.pid
        _check(type(handle) is int and handle > 0,
               stage, "PRACTICE_WINDOW_HANDLE_INVALID")
        _check(type(pid) is int and pid > 0 and pid != os.getpid(),
               stage, "PRACTICE_CHILD_IDENTITY_INVALID")
        target = api.identify(handle)
        _check(
            target is not None
            and target.handle == handle
            and target.pid == pid
            and target.title == practice_host.PRACTICE_WINDOW_TITLE
            and target.kind == practice_host.PRACTICE_WINDOW_CLASS
            and target.size == practice_host.PRACTICE_CLIENT_SIZE,
            stage, "PRACTICE_WINDOW_IDENTITY_INVALID",
        )
        geometry = target.geometry
        _check(geometry is not None
               and geometry.client_size == target.size
               and type(geometry.client_origin) is tuple
               and type(geometry.client_end) is tuple
               and type(geometry.monitor_bounds) is tuple,
               stage, "PRACTICE_WINDOW_GEOMETRY_INVALID")
        left, top = geometry.client_origin
        right, bottom = geometry.client_end
        monitor_left, monitor_top, monitor_right, monitor_bottom = geometry.monitor_bounds
        _check(
            all(type(value) is int for value in (
                left, top, right, bottom,
                monitor_left, monitor_top, monitor_right, monitor_bottom,
            ))
            and left < right and top < bottom
            and monitor_left <= left and monitor_top <= top
            and right <= monitor_right and bottom <= monitor_bottom,
            stage, "PRACTICE_WINDOW_OUTSIDE_MONITOR",
        )
        _check(
            scope_preview.target_identity_matches(api, target, api.identify(handle)) is True,
            stage, "PRACTICE_WINDOW_IDENTITY_CHANGED",
        )

        width, height = target.size
        source_rect = (4, 2, width - 4, height - 2)
        crop_width = source_rect[2] - source_rect[0]
        crop_height = source_rect[3] - source_rect[1]
        initial_state = practice_target._initial_state("dry", 0)
        expected_frame = own(practice_target.render_practice_frame(initial_state))
        expected = own(expected_frame.crop(source_rect))
        _check(expected_frame.size == target.size,
               stage, "PRACTICE_REFERENCE_FRAME_SIZE_MISMATCH")
        _check(expected_frame.mode == "RGB",
               stage, "PRACTICE_REFERENCE_FRAME_MODE_MISMATCH")
        _check(expected.size == (crop_width, crop_height),
               stage, "PRACTICE_REFERENCE_CROP_SIZE_MISMATCH")
        signal_index = (initial_state.signal_x - source_rect[0], 18 - source_rect[1])
        paddle_index = (
            initial_state.paddle_center_x - source_rect[0], 273 - source_rect[1],
        )
        _check(expected.getpixel(signal_index) == practice_target.BALL_COLOR,
               stage, "PRACTICE_REFERENCE_SIGNAL_PIXEL_MISMATCH")
        _check(expected.getpixel(paddle_index) == practice_target.PADDLE_COLOR,
               stage, "PRACTICE_REFERENCE_PADDLE_PIXEL_MISMATCH")

        def capture(source, masks, rejected_code, failed_code):
            attempt = {
                "label": "baseline" if not capture_attempts else "masked",
                "status": "started",
                "image": None,
            }
            capture_attempts.append(attempt)
            try:
                frame = own(scope_preview.capture_owned_practice_frame(
                    api, host, target, is_current=lambda: host.is_alive() is True,
                    source_rect=source, masks=masks,
                ))
                attempt["status"] = "returned"
                attempt["image"] = frame
                return frame
            except ValueError as error:
                attempt["status"] = "rejected"
                raise _CheckFailure(
                    stage, rejected_code, _last_traceback_line(error.__traceback__),
                ) from None
            except Exception as error:
                attempt["status"] = "failed"
                raise _CheckFailure(
                    stage, failed_code, _last_traceback_line(error.__traceback__),
                ) from None

        reference = capture(
            source_rect, (),
            "PRACTICE_BASELINE_CAPTURE_REJECTED",
            "PRACTICE_BASELINE_CAPTURE_FAILED",
        )
        _check(isinstance(reference, type(expected_frame)),
               stage, "PRACTICE_CAPTURE_IMAGE_INVALID")
        _check(reference.size == (crop_width, crop_height),
               stage, "PRACTICE_CAPTURE_CROP_SIZE_MISMATCH")
        _check(reference.mode == "RGB",
               stage, "PRACTICE_CAPTURE_RGB_MODE_MISMATCH")
        _check(reference.getextrema() != ((0, 0), (0, 0), (0, 0)),
               stage, "PRACTICE_CAPTURE_EMPTY")
        _check(
            reference.getpixel((0, 0))
            == expected_frame.getpixel((source_rect[0], source_rect[1])),
            stage, "PRACTICE_CAPTURE_CROP_ORIGIN_PIXEL_MISMATCH",
        )
        _check(
            reference.getpixel((crop_width - 1, crop_height - 1))
            == expected_frame.getpixel((source_rect[2] - 1, source_rect[3] - 1)),
            stage, "PRACTICE_CAPTURE_CROP_END_PIXEL_MISMATCH",
        )
        _check(reference.getpixel(signal_index) == practice_target.BALL_COLOR,
               stage, "PRACTICE_CAPTURE_SIGNAL_PIXEL_MISMATCH")
        _check(reference.getpixel(paddle_index) == practice_target.PADDLE_COLOR,
               stage, "PRACTICE_CAPTURE_PADDLE_PIXEL_MISMATCH")
        _check(reference.getpixel((25, 1)) == practice_target.BACKGROUND_COLOR,
               stage, "PRACTICE_CAPTURE_BACKGROUND_PIXEL_MISMATCH")
        _check(reference.tobytes() == expected.tobytes(),
               stage, "PRACTICE_CAPTURE_PIXEL_BYTES_MISMATCH")

        mask = (0, 0, 24, 24)
        overlay_color = "#f00dc9"
        with scope_preview.thread_dpi_awareness_context(
                api.SetThreadDpiAwarenessContext) as dpi_active:
            _check(dpi_active is True, stage, "OVERLAY_DPI_CONTEXT_UNAVAILABLE")
            overlay = tk.Tk()
            overlay.withdraw()
            overlay.overrideredirect(True)
            overlay.attributes("-topmost", True)
            overlay.configure(
                background=overlay_color, borderwidth=0, highlightthickness=0,
            )
            overlay.geometry(f"{width}x{height}{left:+d}{top:+d}")
            overlay.deiconify()
            overlay.lift()
            overlay.update_idletasks()
            overlay.update()
            overlay_bounds = (
                overlay.winfo_rootx(), overlay.winfo_rooty(),
                overlay.winfo_rootx() + overlay.winfo_width(),
                overlay.winfo_rooty() + overlay.winfo_height(),
            )
            overlay_rgb = tuple(value >> 8 for value in overlay.winfo_rgb(
                overlay.cget("background"),
            ))
            _check(
                overlay.winfo_viewable() == 1
                and overlay.winfo_ismapped() == 1
                and bool(overlay.attributes("-topmost"))
                and overlay_bounds == geometry.client_origin + geometry.client_end,
                stage, "OVERLAY_GEOMETRY_NOT_VERIFIED",
            )
            _check(
                overlay_rgb == (0xF0, 0x0D, 0xC9),
                stage, "OVERLAY_COLOR_NOT_VERIFIED",
            )
            covered = capture(
                source_rect, (mask,),
                "PRACTICE_MASKED_CAPTURE_REJECTED",
                "PRACTICE_MASKED_CAPTURE_FAILED",
            )

        _check(isinstance(covered, type(expected_frame)),
               stage, "MASKED_CAPTURE_IMAGE_INVALID")
        _check(covered.size == (crop_width, crop_height),
               stage, "MASKED_CAPTURE_CROP_SIZE_MISMATCH")
        _check(covered.mode == "RGB",
               stage, "MASKED_CAPTURE_RGB_MODE_MISMATCH")
        mask_probe = own(covered.crop(mask))
        reference_top = own(reference.crop((24, 0, crop_width, 24)))
        covered_top = own(covered.crop((24, 0, crop_width, 24)))
        reference_lower = own(reference.crop((0, 24, crop_width, crop_height)))
        covered_lower = own(covered.crop((0, 24, crop_width, crop_height)))
        _check(
            mask_probe.getextrema() == ((0, 0), (0, 0), (0, 0)),
            stage, "EXCLUSION_MASK_NOT_BLACK",
        )
        _check(covered_top.tobytes() == reference_top.tobytes(),
               stage, "MASKED_CAPTURE_CHANGED_VISIBLE_TOP_PIXELS")
        _check(covered_lower.tobytes() == reference_lower.tobytes(),
               stage, "MASKED_CAPTURE_CHANGED_VISIBLE_LOWER_PIXELS")
        _check(covered.getpixel((25, 1)) == practice_target.BACKGROUND_COLOR,
               stage, "MASKED_CAPTURE_OVERLAY_PIXEL_LEAK")

        overlay.destroy()
        overlay = None
        host.stop()
        stop_requested = True
        process = host._process
        _check(process is not None, stage, "PRACTICE_PROCESS_MISSING")
        try:
            process.wait(timeout=2.0)
            process_exited = True
        except subprocess.TimeoutExpired:
            raise _CheckFailure(stage, "PRACTICE_STOP_TIMEOUT", sys._getframe().f_lineno) from None
        _check(api.identify(handle) is None, stage, "STOPPED_PRACTICE_WINDOW_STILL_VALID")
        stale_rejected = False
        stale_capture = None
        try:
            stale_capture = scope_preview.capture_owned_practice_frame(
                api, host, target, is_current=lambda: host.is_alive() is True,
                source_rect=source_rect,
            )
        except ValueError:
            stale_rejected = True
        except Exception as error:
            raise _CheckFailure(
                stage, "STOPPED_PRACTICE_CAPTURE_FAILED",
                _last_traceback_line(error.__traceback__),
            ) from None
        else:
            if stale_capture is not None:
                own(stale_capture)
        _check(stale_rejected is True, stage, "STOPPED_PRACTICE_CAPTURE_ACCEPTED")
    except _CheckFailure as error:
        emit_capture_diagnostics(
            probe_print_paths=error.code == "PRACTICE_CAPTURE_EMPTY",
        )
        raise
    except Exception as error:
        emit_capture_diagnostics()
        raise _CheckFailure(
            stage, "NATIVE_PRACTICE_CAPTURE_FAILED",
            _last_traceback_line(error.__traceback__),
        ) from None
    finally:
        cleanup_failed = False
        if overlay is not None:
            try:
                overlay.destroy()
            except Exception:
                cleanup_failed = True
        if host is not None:
            if not stop_requested:
                try:
                    host.stop()
                    stop_requested = True
                except Exception:
                    cleanup_failed = True
            process = getattr(host, "_process", None)
            if process is not None and not process_exited:
                try:
                    process.wait(timeout=2.0)
                    process_exited = True
                except Exception:
                    cleanup_failed = True
        for image in images:
            try:
                image.close()
            except Exception:
                cleanup_failed = True
        if cleanup_failed:
            raise _CheckFailure(
                "NATIVE_CLEANUP", "NATIVE_RESOURCE_CLEANUP_FAILED",
                sys._getframe().f_lineno,
            )


def _run_ui(runner_temp: Path, source_root: Path, budget: _UiBudget) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_shell_common import (
        SELECTED_STYLE, ShellCheckFailure, ShellLayoutTrace, check_ai_coming_soon, check_no_ai_controls, check_ai_request_review, check_home_steps,
        check_shell_layout, check_update_refusal, declined_update_checks,
        check_located_action_review,
        check_search_area_picker,
        navigation as shell_navigation, open_navigation, reveal,
    )

    source_python = source_root / "src" / "python"
    entry = source_python / "shadowplayer_worker" / "app" / "scope_preview.py"
    _check(entry.is_file(), "IMPORT", "APP_ENTRY_MISSING")
    sys.path.insert(0, str(source_python))

    try:
        import tkinter as tk
        from unittest.mock import patch

        from shadowplayer_worker.app import privacy_notice_ui, scope_preview
        from shadowplayer_worker.devices import input_devices, window_action_win32
        from shadowplayer_worker.privacy import privacy_notice
        from shadowplayer_worker.providers import ai_assist, ollama_local
        from shadowplayer_worker.practice import practice_host, practice_target
    except Exception as error:
        return _emit_failure("IMPORT", "APP_IMPORT_FAILED", _last_traceback_line(error.__traceback__))

    # OpenAI-Codex_SourceCode03: the synthetic review uses only the real preparer.
    review_client_type = ai_assist.MultimodalClient

    budget.enter(_DriverPhase.NATIVE_CAPTURE)
    _verify_native_practice_capture(tk, scope_preview, practice_host, practice_target)
    budget.enter(_DriverPhase.STARTUP)

    state = {
        "failure": None,
        "driver_started": False,
        "driver_finished": False,
        "root": None,
        "root_destroyed": False,
        "config_dialog_destroyed": False,
        "provider_defaults_checked": False,
        "ai_coming_soon_checked": False,
        "page_trace": [],
        "window_calls": [],
        "blocked_calls": [],
        "device_session_constructions": 0,
        "preference_paths": [],
        "notice_paths": [],
    }

    class _EmptyWindowApi:
        def targets(self):
            state["window_calls"].append("targets")
            return ()

        def __getattr__(self, name):
            state["blocked_calls"].append(f"window:{name}")
            raise RuntimeError("The hosted shell check denies external window access")

    class _BlockedTransport:
        def __init__(self, *args, **kwargs):
            state["blocked_calls"].append("provider_transport")
            raise RuntimeError("The hosted shell check denies provider transport")

    class _BlockedInputDeviceSession:
        def __init__(self):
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
            self.last_control_value = None
            self.last_control_at = 0.0
            self.pointer_revision = 0

        @property
        def keyboard_enabled(self):
            return input_devices.SOURCE_KEYBOARD in self.enabled_sources

        @property
        def selected_sources_are_unavailable(self):
            return False

        # OpenAI-Codex_SourceCode02: record fixed diagnostics for blocked input paths.
        def _deny_device_access(self, operation):
            state["blocked_calls"].append(f"device:{operation}")
            code = {
                "configure": "DEVICE_CONFIGURE_BLOCKED",
                "poll": "DEVICE_POLL_BLOCKED",
                "receive_pointer": "DEVICE_NATIVE_POINTER_BLOCKED",
                "record_shared_pointer": "DEVICE_SHARED_POINTER_RECORD_BLOCKED",
                "cancel_shared_pointer": "DEVICE_SHARED_POINTER_CANCEL_BLOCKED",
            }.get(operation, "DEVICE_UNEXPECTED_ACCESS_BLOCKED")
            failure = _CheckFailure("ISOLATION", code, sys._getframe().f_lineno)
            _remember_failure(state, failure)
            raise failure

        def configure(self, *args, **kwargs):
            self._deny_device_access("configure")

        def poll(self, *args, **kwargs):
            self._deny_device_access("poll")

        def receive_pointer(self, *args, **kwargs):
            self._deny_device_access("receive_pointer")

        def record_shared_pointer(self, *args, **kwargs):
            self._deny_device_access("record_shared_pointer")

        def cancel_shared_pointer(self):
            self._deny_device_access("cancel_shared_pointer")

        def stop(self):
            self.active = False
            self.last_control_sources = frozenset()
            self.last_control_values = ()
            self.last_pointer_conflict = False
            self.last_control_value = None
            self.unavailable_sources = frozenset()
            self.status = {}

        def __getattr__(self, name):
            self._deny_device_access(name)

    class _BlockedActionAdapter:
        def __init__(self, selected_window_api):
            self._selected_window_api = selected_window_api

        def _deny(self, *args, **kwargs):
            state["blocked_calls"].append("window_action")
            return False

        _application_is_foreground = _deny
        _target_is_current = _deny
        _target_scope_is_uncovered = _deny
        _request_target_foreground = _deny
        _target_is_foreground = _deny
        _post_direction = _deny

    isolated_settings = None
    notice_path = None

    def preference_path():
        if isolated_settings is None:
            raise RuntimeError("The hosted shell check has no isolated settings directory")
        path = isolated_settings / "preferences.json"
        state["preference_paths"].append(path)
        return str(path)

    def acceptance_path(*args, **kwargs):
        if notice_path is None:
            raise RuntimeError("The hosted shell check has no isolated notice path")
        state["notice_paths"].append(notice_path)
        return notice_path

    def forbidden_notice_write(*args, **kwargs):
        state["blocked_calls"].append("notice_write")
        raise RuntimeError("The hosted shell check never records notice consent")

    def forbidden_browser_open(*args, **kwargs):
        state["blocked_calls"].append("browser_open")
        raise RuntimeError("The hosted shell check denies external navigation")

    def destroy_after_failure(root) -> None:
        try:
            root.after_idle(root.destroy)
        except tk.TclError:
            pass

    def report_callback_exception(root, exc_type, exc_value, tb) -> None:
        _record_callback_error(state, exc_type, exc_value, tb)
        # Keep the independent timeout callbacks alive while a nested Tk wait unwinds.
        if not state["driver_started"] or state["driver_finished"]:
            owner = state["root"]
            destroy_after_failure(owner if owner is not None else root)

    phase_timer = None

    def cancel_phase_timer(root) -> None:
        nonlocal phase_timer
        token, phase_timer = phase_timer, None
        if token is not None:
            try:
                root.after_cancel(token)
            except tk.TclError:
                pass  # The root already destroyed its Tcl commands.

    def schedule_phase_timer(root) -> None:
        nonlocal phase_timer
        cancel_phase_timer(root)
        window = budget.phase_window

        def timeout():
            nonlocal phase_timer
            if window is not budget.phase_window:
                return
            phase_timer = None
            failure = budget.expired()
            if failure is None:
                schedule_phase_timer(root)
                return
            failure = budget.describe_timeout(failure, sys._getframe(1), remember=True)
            _remember_failure(state, failure)
            if not state["driver_started"]:
                destroy_after_failure(root)

        phase_timer = root.after(budget.remaining_ms(), timeout)

    def enter_phase(root, phase) -> None:
        if state["failure"] is not None:
            raise state["failure"]
        budget.enter(phase)
        schedule_phase_timer(root)

    @contextmanager
    def locales_phase(root):
        if state["failure"] is not None:
            raise state["failure"]
        with budget.settings_locales(on_phase_change=lambda: schedule_phase_timer(root)):
            yield
            if state["failure"] is not None:
                raise state["failure"]

    def drive(root) -> None:
        state["driver_started"] = True

        try:
            budget.check()
            root.update_idletasks()
            _check(root.winfo_exists() == 1, "STARTUP", "ROOT_NOT_CREATED")
            _check(tuple(scope_preview.APP_PAGE_LABELS.values()) == EXPECTED_PAGE_LABELS,
                   "NAVIGATION", "PAGE_LABEL_SET_CHANGED")

            enter_phase(root, _DriverPhase.HOME)
            navigation = shell_navigation(root, EXPECTED_PAGE_LABELS)

            def selected_pages():
                return tuple(
                    label for label, button in navigation.items()
                    if str(button.cget("style")) == SELECTED_STYLE
                )

            _check(selected_pages() == ("Home",), "NAVIGATION", "HOME_NOT_SELECTED")
            state["page_trace"].append("Home")
            enter_phase(root, _DriverPhase.HOME_STEPS)
            try:
                check_home_steps(root, EXPECTED_PAGE_LABELS, check_skip_budget=budget.check)
            except ShellCheckFailure as error:
                if error.stage == "SHELL_CONTENT_SKIP":
                    raise _CheckFailure(
                        _DriverPhase.HOME_STEPS.value, error.code, _last_traceback_line(error.__traceback__),
                    ) from None
                focus_failure = _home_steps_focus_failure(error)
                if focus_failure is None:
                    raise
                raise focus_failure from None
            budget.layout_trace = ShellLayoutTrace(budget.check_layout)
            enter_phase(root, _DriverPhase.SETTINGS_LAYOUT)
            try:
                check_shell_layout(
                    root, EXPECTED_PAGE_LABELS, "Settings", layout_trace=budget.layout_trace,
                    locales_phase=lambda: locales_phase(root),
                )
            except ShellCheckFailure as error:
                if error.stage != "SHELL_CONTENT_SKIP":
                    raise
                raise _CheckFailure(
                    _DriverPhase.SETTINGS_LAYOUT.value, error.code, _last_traceback_line(error.__traceback__),
                ) from None
            budget.check()
            budget.require_settings_locales()
            _check_win32_shell_frame(root, check_system_menu=True)
            budget.check()
            enter_phase(root, _DriverPhase.UPDATE_REFUSAL)
            check_update_refusal(root)

            page_phases = {
                "Game Monitor": _DriverPhase.MONITOR,
                "Teach": _DriverPhase.TEACH,
                "Imitate": _DriverPhase.IMITATE,
                "AI assist": _DriverPhase.AI_ASSIST,
                "Learning data": _DriverPhase.LEARNING_DATA,
            }
            for label in EXPECTED_PAGE_LABELS[1:]:
                enter_phase(root, page_phases[label])
                open_navigation(root, navigation[label])
                reveal(root, navigation[label])
                navigation[label].invoke()
                root.update_idletasks()
                _check(state["failure"] is None, "NAVIGATION", "CALLBACK_REPORTED_ERROR")
                _check(selected_pages() == (label,), "NAVIGATION", "PAGE_SELECTION_MISMATCH")
                state["page_trace"].append(label)

                if label == "Teach":
                    _check_teach_viewport(root, selected_pages)

                # OpenAI-Codex_SourceCode03: retain the non-AI page checks on both hosts.
                if label in ("Game Monitor", "Learning data"):
                    check_no_ai_controls(root)
                if label == "Game Monitor":
                    authorized_window_labels = _labels(root, "AUTHORIZED WINDOW")
                    _check(len(authorized_window_labels) == 1,
                           "REFRESH", "WINDOW_SECTION_NOT_UNIQUE")
                    window_section = authorized_window_labels[0].master
                    refresh_matches = _buttons(window_section, "Refresh list")
                    _check(len(refresh_matches) == 1, "REFRESH", "REFRESH_BUTTON_NOT_UNIQUE")
                    before = len(state["window_calls"])
                    refresh_matches[0].invoke()
                    root.update_idletasks()
                    _check(state["failure"] is None, "REFRESH", "REFRESH_CALLBACK_ERROR")
                    _check(len(state["window_calls"]) == before + 1,
                           "REFRESH", "SAFE_ENUMERATION_NOT_USED")

                    mouse_labels = _labels(root, "Record mouse example")
                    _check(len(mouse_labels) == 1,
                           "MONITOR_ACTIONS", "MOUSE_RECORD_ROW_NOT_UNIQUE")
                    mouse_row = mouse_labels[0].master
                    for action_label in ("Left", "Stop 0", "Right"):
                        action_matches = _buttons(mouse_row, action_label)
                        _check(len(action_matches) == 1,
                               "MONITOR_ACTIONS", "MOUSE_ACTION_NOT_UNIQUE")
                        _check(str(action_matches[0].cget("state")) == "disabled",
                               "MONITOR_ACTIONS", "MOUSE_ACTION_ENABLED_WITHOUT_SCOPE")

                    _check_monitor_mouse_strength_controls(root, selected_pages)
                    _check_monitor_mouse_click_button(root, selected_pages)
                    _check_monitor_keyboard_focus(root, selected_pages, state)
                    # OpenAI-Codex_SourceCode05
                    def check_picker_callbacks():
                        budget.check()
                        _check(state["failure"] is None, "MONITOR", "SEARCH_PICKER_CALLBACK")

                    try:
                        check_search_area_picker(root, check_budget=check_picker_callbacks)
                    except ShellCheckFailure as error:
                        raise _CheckFailure(
                            error.stage, error.code, _last_traceback_line(error.__traceback__),
                        ) from None

                    def check_review_budget():
                        budget.check()
                        _check(state["failure"] is None, "MONITOR", "LOCATED_HOST_CALLBACK")
                        _check(selected_pages() == ("Game Monitor",), "MONITOR", "LOCATED_HOST_PAGE")

                    from verify_retained_signal import check_retained_signal

                    try:
                        check_retained_signal(root, _EmptyWindowApi, check_budget=check_review_budget)
                    except ShellCheckFailure as error:
                        raise _CheckFailure(
                            error.stage, error.code, _last_traceback_line(error.__traceback__),
                        ) from None
                    state["retained_signal_checked"] = True

                    check_located_action_review(
                        root, check_budget=check_review_budget,
                        remaining_ms=budget.remaining_ms, require=_check,
                    )

                if label == "AI assist":
                    # OpenAI-Codex_SourceCode03: keep default data checks separate from the visible page.
                    _check_provider_default_contract(ai_assist)
                    state["provider_defaults_checked"] = True
                    try:
                        _check_ai_coming_soon_navigation(root, navigation, state, patch)
                        enter_phase(root, _DriverPhase.AI_REQUEST_REVIEW)
                        check_ai_request_review(root, review_client_type)
                    except ShellCheckFailure as error:
                        raise _CheckFailure(
                            error.stage, error.code, _last_traceback_line(error.__traceback__),
                        ) from None

            enter_phase(root, _DriverPhase.HOME_RETURN)
            open_navigation(root, navigation["Home"])
            reveal(root, navigation["Home"])
            navigation["Home"].invoke()
            root.update_idletasks()
            _check(state["failure"] is None, "NAVIGATION", "RETURN_CALLBACK_ERROR")
            _check(selected_pages() == ("Home",), "NAVIGATION", "HOME_RETURN_FAILED")
            state["page_trace"].append("Home")

            expected_trace = EXPECTED_PAGE_LABELS + ("Home",)
            _check(tuple(state["page_trace"]) == expected_trace,
                   "NAVIGATION", "PAGE_SEQUENCE_INCOMPLETE")
            _check(len(state["window_calls"]) >= 2,
                   "REFRESH", "MONITOR_REFRESH_NOT_OBSERVED")
            _check(state["device_session_constructions"] >= 1,
                   "ISOLATION", "INERT_DEVICE_SESSION_NOT_CONSTRUCTED")

            _check(not state["blocked_calls"], "ISOLATION", "BLOCKED_SIDE_EFFECT_ATTEMPTED")

            enter_phase(root, _DriverPhase.SHUTDOWN)
            close_command = root.protocol("WM_DELETE_WINDOW")
            _check(isinstance(close_command, str) and bool(close_command),
                   "SHUTDOWN", "CLOSE_PROTOCOL_MISSING")
            root.tk.call(close_command)
            _check(state["root_destroyed"] is True,
                   "SHUTDOWN", "CONTROLLED_CLOSE_FAILED")
            budget.check()
            state["driver_finished"] = True
        except _CheckFailure as error:
            _remember_failure(state, budget.describe_timeout(error, sys._getframe(), remember=True))
            destroy_after_failure(root)
        except Exception as error:
            _remember_failure(state, _DriverFailure(error, budget.phase, tk.TclError))
            destroy_after_failure(root)
        finally:
            cancel_phase_timer(root)

    original_mainloop = tk.Tk.mainloop

    def controlled_mainloop(root, n=0):
        state["root"] = root

        def remember_root_destroy(event) -> None:
            if event.widget is root:
                state["root_destroyed"] = True
                cancel_phase_timer(root)

        root.bind("<Destroy>", remember_root_destroy, add="+")
        schedule_phase_timer(root)
        driver_timer = root.after(0, lambda: drive(root))
        try:
            return original_mainloop(root, n)
        finally:
            cancel_phase_timer(root)
            if not state["driver_started"]:
                try:
                    root.after_cancel(driver_timer)
                except tk.TclError:
                    pass

    with tempfile.TemporaryDirectory(
        prefix="shadowplayer-app-shell-ui-", dir=str(runner_temp),
    ) as temporary_directory:
        isolated_settings = Path(temporary_directory)
        notice_path = isolated_settings / "notice.json"
        patchers = (
            patch.object(scope_preview, "Windows", _EmptyWindowApi),
            patch.object(window_action_win32, "Win32WindowActionAdapter", _BlockedActionAdapter),
            patch.object(input_devices, "InputDeviceSession", _BlockedInputDeviceSession),
            patch.object(scope_preview, "app_preferences_path", side_effect=preference_path),
            patch.object(scope_preview.webbrowser, "open", side_effect=forbidden_browser_open),
            patch.object(privacy_notice, "notice_acceptance_path", side_effect=acceptance_path),
            patch.object(privacy_notice, "notice_is_current", return_value=True),
            patch.object(privacy_notice, "complete_notice_decision", side_effect=forbidden_notice_write),
            patch.object(privacy_notice_ui, "run_startup_notice", side_effect=forbidden_notice_write),
            patch.object(ai_assist, "MultimodalClient", _BlockedTransport),
            patch.object(ollama_local, "OllamaLocalClient", _BlockedTransport),
            patch.object(scope_preview, "OllamaLocalClient", _BlockedTransport),
            patch.object(tk.Tk, "report_callback_exception", report_callback_exception),
            patch.object(tk.Tk, "mainloop", controlled_mainloop),
        )
        try:
            with ExitStack() as stack:
                stack.enter_context(declined_update_checks())
                for patcher in patchers:
                    stack.enter_context(patcher)
                _check(isolated_settings.parent == runner_temp,
                       "ISOLATION", "TEMPORARY_DIRECTORY_OUTSIDE_RUNNER_TEMP")
                application_result = scope_preview.main([])
                _check(application_result is None, "STARTUP", "APP_RETURNED_EARLY")
        except SystemExit as error:
            _remember_failure(
                state,
                _CheckFailure(
                    "MAIN", "APP_SYSTEM_EXIT", _last_traceback_line(error.__traceback__),
                ),
            )
        except _CheckFailure as error:
            _remember_failure(state, error)
        except Exception as error:
            _remember_failure(
                state,
                _CheckFailure(
                    "MAIN", "APP_STARTUP_EXCEPTION",
                    _last_traceback_line(error.__traceback__),
                ),
            )

        if state["failure"] is not None:
            raise state["failure"]
        _check(state["driver_started"] is True, "STARTUP", "UI_DRIVER_NOT_RUN")
        _check(state["driver_finished"] is True, "SHUTDOWN", "UI_DRIVER_DID_NOT_FINISH")
        _check_ai_coming_soon_completed(state)
        _check(len(state["preference_paths"]) >= 1,
               "ISOLATION", "PREFERENCES_PATH_NOT_REDIRECTED")
        _check(all(path.parent == isolated_settings for path in state["preference_paths"]),
               "ISOLATION", "PREFERENCES_PATH_ESCAPED_TEMP")
        _check(state["notice_paths"] and all(path == notice_path for path in state["notice_paths"]),
               "ISOLATION", "NOTICE_PATH_NOT_REDIRECTED")
        _check(not notice_path.exists(), "ISOLATION", "NOTICE_DECISION_WAS_WRITTEN")
        _check(not state["blocked_calls"], "ISOLATION", "BLOCKED_SIDE_EFFECT_ATTEMPTED")

    _check(state.get("retained_signal_checked") is True, "MONITOR", "RETAINED_NOT_CHECKED")
    return 0


def main() -> int:
    try:
        runner_temp = _validate_host()
        source_root = Path(__file__).resolve().parents[3]
        budget = _UiBudget()
        ui_thread = get_ident()

        def hard_timeout():
            # A blocked native call cannot run Tk's timers. Inspect only the known
            # source location on the UI thread, without making any Tk calls here.
            failure = _CheckFailure(budget.phase.value, "UI_TOTAL_TIMEOUT", sys._getframe().f_lineno)
            frame = sys._current_frames().get(ui_thread)
            failure = budget.describe_timeout(failure, frame)
            os._exit(_emit_failure(failure.stage, failure.code, failure.line))

        watchdog = Timer(max(0.0, budget.total_deadline - time.monotonic()), hard_timeout)
        watchdog.daemon = True
        watchdog.start()
        try:
            result = _run_ui(runner_temp, source_root, budget)
            if result != 0:
                return result
            layout_ms, locales_ms, total_ms = budget.settings_timings_ms()
        finally:
            watchdog.cancel()
    except _CheckFailure as error:
        driver_failure = error if isinstance(error, _DriverFailure) else None
        return _emit_failure(error.stage, error.code, error.line, driver_failure=driver_failure)
    except Exception as error:
        return _emit_failure("HARNESS", "UNEXPECTED_EXCEPTION", _last_traceback_line(error.__traceback__))

    print(f"APP_SHELL_UI_TIMING layout_ms={layout_ms} locales_ms={locales_ms} total_ms={total_ms}")
    print("RETAINED_SIGNAL_UI_OK synthetic=1")
    print("APP_SHELL_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
